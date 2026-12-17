"""`python -m demo check-trino`: nghiệm thu T2 đầy đủ (SPEC §14): ở các lô chọn trước, mọi biến thể × 16 báo cáo
trên Trino so với SQL tham chiếu chạy trên DuckDB."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from bench.config import config_reports, load_config
from bench.sim import variant_schema
from demo.load import m7_dir, stage_con
from demo.serve import same_rows
from readguard import schema as S
from readguard.detect.base import Incident
from readguard.engines.duck import run_report
from readguard.engines.trino import (
    SUS_COLS,
    WORKERS,
    create_views,
    duck_arrow,
    env,
    ns,
    prefix,
    run_sql,
    trino_conn,
    vschema,
)
from readguard.gate.hypotheses import default_hypotheses
from readguard.state import reference as R
from readguard.state.incremental import apply_batch, init_state
from readguard.state.views import hyp_variant


def _init_lot0(con, ev) -> None:
    for t, a in ev.items():
        con.register(f"_lot0_{t}", a)
    init_state(con, {t: f"_lot0_{t}" for t in ev})
    for t in ev:
        con.unregister(f"_lot0_{t}")


def check_variants(run: Path, batches: list[int]) -> dict:
    """Ở mỗi lô B trong `batches`, chạy 16 báo cáo trên **mọi** biến thể (full, truth, revert, drop, revert_event và
    giả thuyết của cột drift) trên Trino và trên DuckDB (SQL tham chiếu §6.1; revert_event dựng tăng dần trong DuckDB
    bằng `apply_batch` trên log đã stage, cùng luật `replay_event` mà test_views so với cài đặt tham chiếu Python), rồi
    so từng ô (§0.7). Cần `load-trino` và `serve-trino` đã qua B (tag `b<B>` của `revert_event_lineitem`, `truth_*`).
    Không dùng `revert_event_rows`: nó giữ cả log trong dict Python (vài GB ở SF 0.1) và đã làm máy hết RAM."""
    run = Path(run)
    cfg = load_config(run / "config.yaml")
    reports = config_reports(cfg)
    st = m7_dir(run) / "stage"
    inc_all = pd.read_parquet(st / "incidents.parquet")
    hyps = []
    for r in inc_all.drop_duplicates("column_name").itertuples():
        i = Incident(
            r.incident_id,
            S.MONITORED_TABLE,
            r.column_name,
            r.drift_type,
            int(r.start_batch),
            None,
            r.certainty,
            json.loads(r.params_json),
        )
        hyps += [(hyp_variant(i.column, h.name), i.column, h) for h in default_hypotheses(i)]
    p = prefix()
    conn = trino_conn()
    cur = conn.cursor()
    dk = stage_con(st)
    dk.execute(f"SET memory_limit = '{env('CG_DUCKDB_MEM', '2GB')}'")
    dk.execute("SET threads = 4")
    done = -1  # lô cuối đã áp vào trạng thái tăng dần của DuckDB
    cols = ", ".join(S.names("lineitem"))
    out = {"batches": {}, "mismatch": []}
    made: set[str] = set()
    pool = ThreadPoolExecutor(WORKERS)
    for b in sorted(batches):  # trạng thái tăng dần chỉ đi tới
        tv = {
            "full": R.current_sql("dirty", "lineitem", b, p, "trino"),
            "truth": f"SELECT {cols} FROM {p}truth_lineitem FOR VERSION AS OF 'b{b}'",
            "revert": R.revert_sql(b, p, "trino"),
            "drop": R.drop_sql(b, p, "trino"),
            "revert_event": f"SELECT {cols} FROM {p}revert_event_lineitem FOR VERSION AS OF 'b{b}'",
        }
        dv_ = {
            "full": R.current_sql("dirty", "lineitem", b),
            "truth": R.current_sql("clean", "lineitem", b),
            "revert": R.revert_sql(b),
            "drop": R.drop_sql(b),
        }
        for var, col, h in hyps:
            tv[var] = R.hyp_sql(b, col, h.kind, h.sql_expr, p, "trino")
            dv_[var] = R.hyp_sql(b, col, h.kind, h.sql_expr)
        truth_o = f"SELECT {S.col_list('orders')} FROM {p}truth_orders FOR VERSION AS OF 'b{b}'"
        views = {v: (sql, truth_o if v == "truth" else None) for v, sql in tv.items()}
        create_views(cur, b, views, made)
        # DuckDB: một schema mỗi biến thể, bảng tĩnh lấy từ main (stage).
        for bb in range(done + 1, b + 1):
            ev = {
                t: duck_arrow(
                    dk,
                    f"SELECT * FROM {S.log_table('dirty', t)} WHERE _batch_id = {bb} ORDER BY _lsn",
                    S.log_cols(t),
                )
                for t in S.LOGGED_TABLES
            }
            if bb == 0:
                _init_lot0(dk, ev)
            else:
                sus = duck_arrow(
                    dk,
                    f"SELECT table_name, _lsn, column_name, incident_id FROM suspect_events "
                    f"WHERE _batch_id = {bb}",
                    SUS_COLS[:4],
                )
                apply_batch(dk, "dirty", bb, ev, sus)
        done = max(done, b)
        dv_["revert_event"] = f"SELECT {cols} FROM main.{S.REPLAY}"
        for var, sql in dv_.items():
            sch = "d_" + variant_schema(var)
            o_sql = R.current_sql("clean" if var == "truth" else "dirty", "orders", b)
            dk.execute(f"CREATE SCHEMA IF NOT EXISTS {sch}")
            dk.execute(f"CREATE OR REPLACE VIEW {sch}.lineitem AS {sql}")
            dk.execute(f"CREATE OR REPLACE VIEW {sch}.orders AS {o_sql}")
        jobs = [(r, v) for r in reports for v in tv]
        res_t = list(pool.map(lambda j: run_sql(vschema(j[1]), j[0].sql, j[0].keys), jobs))
        n_bad = 0
        for (rep, var), rt in zip(jobs, res_t, strict=True):
            rd = run_report(dk, "d_" + variant_schema(var), rep.sql, rep.keys)
            if not same_rows(rt, rd):
                n_bad += 1
                out["mismatch"].append([b, rep.id, var])
        out["batches"][b] = {"n": len(jobs), "variants": sorted(tv), "mismatch": n_bad}
        print(
            f"check-trino: lô {b}: {len(jobs)} kết quả ({len(tv)} biến thể × {len(reports)} báo cáo), lệch {n_bad}",
            flush=True,
        )
    pool.shutdown()
    conn.close()
    dk.close()
    (m7_dir(run) / ns() / "check_variants.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return out
