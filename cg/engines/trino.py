"""Trino + Iceberg (SPEC §14, M7).

- `load_trino`: dựng lại log của một lần chạy (cùng cấu hình, cùng seed nên giống hệt byte) rồi ghi
  `dirty_lineitem_log`, `dirty_orders_log`, `suspect_events` và các bảng tĩnh vào `iceberg.cg` bằng pyiceberg
  (append Arrow theo lô: mỗi lô một snapshot).
- `serve_trino`: với mỗi lô B, tạo view `iceberg.v_full.lineitem`, `iceberg.v_revert.lineitem`, … từ SQL tham
  chiếu (§6.1, dialect Trino) với B cố định, chạy 16 báo cáo trên Trino, chạy `decide`, ghi
  `iceberg.cg.report_results`, và so với kết quả DuckDB của cùng lần chạy.

Cấu hình kết nối qua biến môi trường (mặc định khớp `deploy/docker-compose.yml`): CG_TRINO_HOST, CG_TRINO_PORT,
CG_ICEBERG_REST, CG_S3_ENDPOINT, CG_S3_KEY, CG_S3_SECRET.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pandas as pd
import pyarrow as pa
import sqlglot

from cg import schema as S
from cg.config import load_config
from cg.detect.base import Incident
from cg.gate import deviation as dv
from cg.gate.decide import decide_core
from cg.gate.hypotheses import default_hypotheses
from cg.reports.registry import load_reports
from cg.state import reference as R

CATALOG = "iceberg"
NS = "cg"
PREFIX = f"{CATALOG}.{NS}."


def _env(k: str, d: str) -> str:
    return os.environ.get(k, d)


def trino_conn(schema: str | None = None):
    import trino

    return trino.dbapi.connect(
        host=_env("CG_TRINO_HOST", "localhost"),
        port=int(_env("CG_TRINO_PORT", "18080")),
        user="cg",
        catalog=CATALOG,
        schema=schema,
    )


def iceberg_catalog():
    from pyiceberg.catalog import load_catalog

    return load_catalog(
        "rest",
        type="rest",
        uri=_env("CG_ICEBERG_REST", "http://localhost:18181"),
        **{
            "s3.endpoint": _env("CG_S3_ENDPOINT", "http://localhost:19000"),
            "s3.access-key-id": _env("CG_S3_KEY", "minioadmin"),
            "s3.secret-access-key": _env("CG_S3_SECRET", "minioadmin"),
            "s3.region": "us-east-1",
            "s3.path-style-access": "true",
        },
    )


def _exec(cur, sql: str):
    cur.execute(sql)
    return cur.fetchall()


def _seed(run: Path) -> int:
    return int(Path(run).name.split("=")[1])


# ---- load-trino -------------------------------------------------------------------------------
def load_trino(run: Path) -> None:
    from pyiceberg.exceptions import NamespaceAlreadyExistsError

    from cg.bench.sim import Simulation

    cfg = load_config(Path(run) / "config.yaml")
    seed = _seed(run)
    cat = iceberg_catalog()
    try:
        cat.create_namespace(NS)
    except NamespaceAlreadyExistsError:
        pass
    sim = Simulation(cfg, seed)
    con = sim.con

    def replace(name: str, tbl: pa.Table):
        ident = f"{NS}.{name}"
        if cat.table_exists(ident):
            cat.drop_table(ident)
        return cat.create_table(ident, schema=tbl.schema)

    for t in S.STATIC_TABLES:
        tbl = con.execute(f"SELECT * FROM main.{t}").arrow()
        replace(t, tbl).append(tbl)

    logs = {t: None for t in ("lineitem", "orders")}
    sus_tbl = None
    t0 = time.perf_counter()
    for b in range(0, cfg.n_batches + 1):
        st = sim.step(b)
        for t in logs:
            tbl = con.execute(
                f"SELECT * FROM {S.log_table('dirty', t)} WHERE _batch_id = {b} ORDER BY _lsn"
            ).arrow()
            if logs[t] is None:
                logs[t] = replace(S.log_table("dirty", t), tbl)
            if tbl.num_rows:
                logs[t].append(tbl)
        if sus_tbl is None:
            sus_tbl = replace("suspect_events", st.suspects)
        if st.suspects.num_rows:
            sus_tbl.append(st.suspects)
        if b % 10 == 0:
            print(
                f"load-trino: lô {b}/{cfg.n_batches} ({time.perf_counter() - t0:.0f}s)", flush=True
            )
    con.close()


# ---- serve-trino ------------------------------------------------------------------------------
def _views(cur, b: int, incidents: list[Incident]) -> dict[str, str]:
    """Tạo schema v_* cho lô b; trả {biến thể: schema}."""
    variants = {
        "full": R.current_sql("dirty", "lineitem", b, PREFIX, "trino"),
        "revert": R.revert_sql(b, PREFIX, "trino"),
        "drop": R.drop_sql(b, PREFIX, "trino"),
    }
    for inc in incidents:
        for h in default_hypotheses(inc):
            variants[f"hyp:{h.name}"] = R.hyp_sql(
                b, inc.column, h.kind, h.sql_expr, PREFIX, "trino"
            )
    orders = R.current_sql("dirty", "orders", b, PREFIX, "trino")
    out = {}
    from cg.state.views import schema_of

    for var, sql in variants.items():
        sch = schema_of(var)
        _exec(cur, f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{sch}")
        _exec(cur, f"CREATE OR REPLACE VIEW {CATALOG}.{sch}.lineitem AS {sql}")
        _exec(cur, f"CREATE OR REPLACE VIEW {CATALOG}.{sch}.orders AS {orders}")
        for t in S.STATIC_TABLES:
            _exec(cur, f"CREATE OR REPLACE VIEW {CATALOG}.{sch}.{t} AS SELECT * FROM {PREFIX}{t}")
        out[var] = sch
    return out


def _run(sch: str, sql: str, keys) -> list[dict]:
    conn = trino_conn(sch)
    cur = conn.cursor()
    cur.execute(sqlglot.transpile(sql, read="duckdb", write="trino")[0])
    rows = cur.fetchall()
    names = [d[0] for d in cur.description]
    conn.close()
    return dv.normalize([dict(zip(names, r, strict=True)) for r in rows], keys)


def _incidents(run: Path) -> tuple[dict[int, list[Incident]], dict[int, dict]]:
    inc = pd.read_parquet(Path(run) / "incidents.parquet")
    by, stats = {}, {}
    for r in inc.itertuples(index=False):
        if not pd.isna(r.end_batch):
            continue
        i = Incident(
            r.incident_id,
            S.MONITORED_TABLE,
            r.column,
            r.drift_type,
            int(r.start_batch),
            None,
            r.certainty,
            json.loads(r.params_json),
        )
        by.setdefault(int(r.batch), []).append(i)
        stats.setdefault(int(r.batch), {})[r.incident_id] = (
            bool(r.widespread),
            int(r.n_suspect_cur),
        )
    return by, stats


def serve_trino(
    run: Path, until_batch: int, batches: list[int] | None = None, compare: bool = True
) -> dict:
    """Mỗi lô: view v_* trên Trino → 16 báo cáo → decide → iceberg.cg.report_results; so với DuckDB."""
    cfg = load_config(Path(run) / "config.yaml")
    reports = load_reports(cfg.reports)
    schema = {t: dict(S.COLS[t]) for t in S.LOGGED_TABLES}
    incs, stats = _incidents(run)
    duck = pd.read_parquet(Path(run) / "results.parquet") if compare else None
    duck_res = (
        {
            (r.report_id, int(r.batch), r.variant): json.loads(r.result_json)
            for r in duck.itertuples(index=False)
        }
        if duck is not None
        else {}
    )
    conn = trino_conn()
    cur = conn.cursor()
    rows_out, mismatches, checked = [], [], 0
    timing: dict[str, list[float]] = {"full": [], "revert": []}
    for b in batches if batches is not None else range(0, until_batch + 1):
        open_incs = incs.get(b, [])
        schemas = _views(cur, b, open_incs)
        results: dict[str, dict[str, list[dict]]] = {}
        for var in ("full", "revert"):
            t = time.perf_counter()
            results[var] = {r.id: _run(schemas[var], r.sql, r.keys) for r in reports}
            timing[var].append(time.perf_counter() - t)
        for var, sch in schemas.items():
            if var.startswith("hyp:") or var == "drop":
                results[var] = {r.id: _run(sch, r.sql, r.keys) for r in reports}
        for rep in reports:
            d = decide_core(
                rep,
                b,
                open_incs,
                lambda v, rid=rep.id, res=results: res.get(v, {}).get(rid),
                None,
                0.0,
                schema,
                stats=stats.get(b, {}),
            )
            shown = results["full"][rep.id]
            if d.mode == "clean":
                shown = results["revert"][rep.id]
            rows_out.append(
                {
                    "report_id": rep.id,
                    "batch": b,
                    "mode": d.mode,
                    "read_batch": d.read_batch,
                    "max_dev": d.max_dev,
                    "range_min": d.range_min,
                    "range_max": d.range_max,
                    "label": d.label,
                    "incidents": json.dumps(d.incidents),
                    "result_json": dv.to_json(shown),
                }
            )
            if compare:
                for var, res in results.items():
                    ref = duck_res.get((rep.id, b, var))
                    if ref is None:
                        continue
                    checked += 1
                    dev = dv.deviation_rows(res[rep.id], ref, rep.kind, rep.keys)
                    if dev > dv.EPS:
                        mismatches.append((rep.id, b, var, dev))
        print(
            f"serve-trino: lô {b}: {len(reports)} báo cáo; full {timing['full'][-1] * 1000:.0f} ms, "
            f"revert {timing['revert'][-1] * 1000:.0f} ms",
            flush=True,
        )
    conn.close()
    _write_results(rows_out)
    summary = {
        "checked": checked,
        "mismatches": mismatches,
        "ms_per_batch_full": 1000 * sum(timing["full"]) / max(1, len(timing["full"])),
        "ms_per_batch_revert": 1000 * sum(timing["revert"]) / max(1, len(timing["revert"])),
    }
    print(
        json.dumps(
            {k: (v if k != "mismatches" else v[:10]) for k, v in summary.items()},
            ensure_ascii=False,
        )
    )
    return summary


def _write_results(rows: list[dict]) -> None:
    cat = iceberg_catalog()
    tbl = pa.Table.from_pylist(
        rows,
        schema=pa.schema(
            [
                ("report_id", pa.string()),
                ("batch", pa.int64()),
                ("mode", pa.string()),
                ("read_batch", pa.int64()),
                ("max_dev", pa.float64()),
                ("range_min", pa.string()),
                ("range_max", pa.string()),
                ("label", pa.string()),
                ("incidents", pa.string()),
                ("result_json", pa.string()),
            ]
        ),
    )
    ident = f"{NS}.report_results"
    if cat.table_exists(ident):
        cat.drop_table(ident)
    cat.create_table(ident, schema=tbl.schema).append(tbl)
