"""Kiểm tra cầu nối giữa đường ống thật và benchmark (M18): `python -m demo check-pipeline --config … --seed …`.

1. Nhật ký: với mỗi lô, nhật ký Iceberg do Debezium sinh phải có đúng tập sự kiện của bộ mô phỏng (op, khóa, mọi giá
   trị cột) theo đúng thứ tự. `_lsn` so theo thứ hạng trong lô (kể cả thứ tự xen giữa hai bảng), không so giá trị.
   Thêm: `_lsn` tăng ngặt qua các lô, và bảng tĩnh trùng nhau.
2. Quyết định: chế độ và `read_batch` mà dịch vụ ReadGuard ghi (`report_results`) cho mọi cặp (báo cáo, lô) phải trùng
   với ReadGuard chạy trên DuckDB (`readguard.overview.ReadGuard`, bộ phát hiện bằng luật như dịch vụ) trên nhật ký của bộ
   mô phỏng.

Kỳ vọng 0 khác biệt. Có khác biệt thì liệt kê đủ (`<thư mục làm việc>/check_pipeline.json`), không sửa cho khớp.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path

import duckdb

from bench.config import Config
from demo.load import m7_dir, stage_con
from demo.pipeline.app import run_dir
from demo.pipeline.compare import REPORTS
from readguard import schema as S
from readguard.detect.checks import SqlDetector
from readguard.engines.trino import iceberg_catalog, loaded_batch, ns
from readguard.overview import ReadGuard
from readguard.reports.registry import load_reports
from readguard.state.incremental import init_state

MAX_LIST = 200  # số khác biệt ghi chi tiết tối đa mỗi loại


def _ice(cat, name: str):
    return cat.load_table(f"{ns()}.{name}").scan().to_arrow()


def check_logs(con, cat, upto: int) -> dict:
    """So nhật ký Iceberg (đăng ký vào `con` là `ice_<bảng>`) với nhật ký của bộ mô phỏng (view `dirty_<bảng>_log`)."""
    out = {"events_sim": 0, "events_iceberg": 0, "diff": [], "n_diff": 0}
    for t in S.LOGGED_TABLES:
        log = S.log_table("dirty", t)
        con.register(f"ice_{t}", _ice(cat, log))
        cols = [*S.names(t), "_op"]
        cond = " OR ".join(f"a.{c} IS DISTINCT FROM b.{c}" for c in cols)
        rank = "row_number() OVER (PARTITION BY _batch_id ORDER BY _lsn)"
        sql = (
            f"WITH a AS (SELECT *, {rank} AS r FROM {log} WHERE _batch_id <= {upto}), "
            f"b AS (SELECT *, {rank} AS r FROM ice_{t}) "
            f"SELECT coalesce(a._batch_id, b._batch_id) AS lo, coalesce(a.r, b.r) AS hang, "
            f"a._op AS op_sim, b._op AS op_ice, {', '.join(f'a.{k}' for k in S.KEYS[t])} "
            f"FROM a FULL OUTER JOIN b ON a._batch_id = b._batch_id AND a.r = b.r "
            f"WHERE a.r IS NULL OR b.r IS NULL OR {cond} ORDER BY 1, 2"
        )
        bad = con.execute(sql).fetchall()
        n_a = con.execute(f"SELECT COUNT(*) FROM {log} WHERE _batch_id <= {upto}").fetchall()[0][0]
        n_b = con.execute(f"SELECT COUNT(*) FROM ice_{t}").fetchall()[0][0]
        out["events_sim"] += n_a
        out["events_iceberg"] += n_b
        out["n_diff"] += len(bad)
        out["diff"] += [[t, *map(str, r)] for r in bad[:MAX_LIST]]

    # Thứ tự xen giữa hai bảng trong mỗi lô: dãy (bảng, hạng trong bảng) theo _lsn phải như nhau.
    def seq(prefix: Callable[[str], str], where: str) -> str:
        parts = [
            f"SELECT _batch_id, _lsn, '{t}' AS tbl, row_number() OVER (PARTITION BY _batch_id ORDER BY _lsn) AS r "
            f"FROM {prefix(t)} {where}"
            for t in S.LOGGED_TABLES
        ]
        u = " UNION ALL ".join(parts)
        return f"SELECT _batch_id, tbl, r, row_number() OVER (PARTITION BY _batch_id ORDER BY _lsn) AS g FROM ({u})"

    inter = con.execute(
        f"SELECT count(*) FROM ({seq(lambda t: S.log_table('dirty', t), f'WHERE _batch_id <= {upto}')}) a "
        f"FULL OUTER JOIN ({seq(lambda t: f'ice_{t}', '')}) b ON a._batch_id = b._batch_id AND a.g = b.g "
        "WHERE a.g IS NULL OR b.g IS NULL OR a.tbl <> b.tbl OR a.r <> b.r"
    ).fetchall()[0][0]
    out["n_order_diff"] = int(inter)
    # _lsn của Iceberg: duy nhất và lô sau lớn hơn lô trước.
    u = " UNION ALL ".join(f"SELECT _batch_id, _lsn FROM ice_{t}" for t in S.LOGGED_TABLES)
    dup, cross = con.execute(
        f"WITH x AS ({u}), g AS (SELECT _batch_id, min(_lsn) lo, max(_lsn) hi FROM x GROUP BY 1) "
        "SELECT (SELECT count(*) - count(DISTINCT _lsn) FROM x), "
        "(SELECT count(*) FROM g g1 JOIN g g2 ON g2._batch_id = g1._batch_id + 1 WHERE g2.lo <= g1.hi)"
    ).fetchall()[0]
    out["lsn_duplicates"], out["lsn_not_increasing"] = int(dup), int(cross)
    return out


def check_static(con, cat) -> dict:
    out = {}
    for t in S.STATIC_TABLES:
        con.register(f"ice_s_{t}", _ice(cat, t))
        a = con.execute(
            f"SELECT count(*) FROM (SELECT * FROM {t} EXCEPT ALL SELECT * FROM ice_s_{t})"
        ).fetchall()[0][0]
        b = con.execute(
            f"SELECT count(*) FROM (SELECT * FROM ice_s_{t} EXCEPT ALL SELECT * FROM {t})"
        ).fetchall()[0][0]
        n = con.execute(f"SELECT count(*) FROM {t}").fetchall()[0][0]
        out[t] = {"rows": n, "only_sim": a, "only_iceberg": b}
    return out


def duck_decisions(st: Path, upto: int, log=print) -> dict[tuple[str, int], tuple[str, int]]:
    """Quyết định của ReadGuard trên DuckDB, bộ phát hiện bằng luật (như dịch vụ: không có lô sửa F), trên nhật ký
    của bộ mô phỏng. Cùng cách nạp như `readguard/engines/local_detect.py`: lô 0 dựng trạng thái từ nhật ký lô 0."""
    src = stage_con(st)
    src.execute("SELECT 1").fetchall()
    con = duckdb.connect()
    for t in S.STATIC_TABLES:
        con.register("_st", src.execute(f"SELECT * FROM {t}").to_arrow_table())
        con.execute(f"CREATE TABLE main.{t} AS SELECT * FROM _st")
        con.unregister("_st")
    for t in S.LOGGED_TABLES:
        con.execute(S.ddl(S.log_table("dirty", t), S.log_cols(t)))
    reports = load_reports(REPORTS)
    out = {}
    gate = None
    for b in range(upto + 1):
        ev = {}
        for t in S.LOGGED_TABLES:
            a = (
                src.execute(
                    f"SELECT * FROM {S.log_table('dirty', t)} WHERE _batch_id = {b} ORDER BY _lsn"
                )
                .to_arrow_table()
                .cast(S.arrow_schema(S.log_cols(t)))
            )
            con.register("_ev_new", a)
            con.execute(f"INSERT INTO {S.log_table('dirty', t)} SELECT * FROM _ev_new")
            con.unregister("_ev_new")
            ev[t] = a
        if b == 0:
            init_state(
                con, {t: f"(SELECT * FROM {S.log_table('dirty', t)})" for t in S.LOGGED_TABLES}
            )
            gate = ReadGuard(con, SqlDetector())
            st_ = gate.ingest(0, None)
        else:
            st_ = gate.ingest(b, ev)
        for rid, d in gate.decide(b, st_, reports).items():
            out[(rid, b)] = (d.mode, int(d.read_batch))
        log(f"check-pipeline: DuckDB lô {b}: {len(st_.incidents)} sự cố")
    src.close()
    con.close()
    return out


def check_pipeline(cfg: Config, seed: int, log=print) -> dict:
    run = run_dir(cfg, seed)
    st = m7_dir(run) / "stage"
    if not (st / "meta.json").exists():
        raise SystemExit(
            f"Chưa có stage ở {st}: chạy `python -m demo app` với cùng cấu hình, seed trước."
        )
    cat = iceberg_catalog()
    upto = loaded_batch(cat)
    t = time.perf_counter()
    con = stage_con(st)
    con.execute(
        "SELECT 1"
    ).fetchall()  # DuckDB 2: xong kết quả của các câu CREATE VIEW trước khi register
    logs = check_logs(con, cat, upto)
    static = check_static(con, cat)
    con.close()
    log(
        f"check-pipeline: nhật ký tới lô {upto}: {logs['events_sim']} sự kiện, khác {logs['n_diff']}"
    )
    res = (
        cat.load_table(f"{ns()}.report_results")
        .scan(selected_fields=("report_id", "batch", "mode", "read_batch"))
        .to_arrow()
        .to_pylist()
    )
    svc: dict[tuple[str, int], list] = {}
    for r in res:
        svc.setdefault((r["report_id"], int(r["batch"])), []).append(
            (r["mode"], int(r["read_batch"]))
        )
    served = max((b for _, b in svc), default=-1)
    duck = duck_decisions(st, served, log)
    dec_diff = []
    for k in sorted(set(duck) | set(svc)):
        a, b = duck.get(k), svc.get(k)
        if b is None or a is None or len(b) != 1 or b[0] != a:
            dec_diff.append([k[0], k[1], a, b])
    out = {
        "config": cfg.id,
        "sf": cfg.sf,
        "seed": seed,
        "namespace": ns(),
        "loaded_batch": upto,
        "served_batch": served,
        "logs": logs,
        "static": static,
        "pairs_compared": len(duck),
        "decision_diff": len(dec_diff),
        "decision_diff_list": dec_diff[:MAX_LIST],
        "seconds": round(time.perf_counter() - t, 1),
    }
    (run / "check_pipeline.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8"
    )
    return out
