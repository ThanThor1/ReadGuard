"""Trino + Iceberg (SPEC §14, M7): chạy lại đúng logic của `cg/` trên hạ tầng thật.

- `stage`: sinh lại một lần chạy (cùng cấu hình, cùng seed, dùng cache luồng nếu có) → `runs/<cfg>/seed=S/m7/stage/`:
  log hai luồng, sự kiện nghi lỗi và sự cố (đầu ra của bộ phát hiện), bảng tĩnh.
- `load_trino`: đẩy dữ liệu đã stage vào Iceberg (namespace `cg`) bằng PyIceberg, mỗi lô một snapshot, gắn tag `b<B>`:
  `dirty_lineitem_log`, `dirty_orders_log`, `suspect_events`, `incidents`, `truth_lineitem`, `truth_orders` (trạng
  thái sạch, chỉ cho demo và kiểm tra) và các bảng tĩnh. `--until B` / `--next` nạp tới lô B / thêm một lô.
- `serve_trino`: với mỗi lô B: cập nhật tăng dần `cg.revert_event_lineitem` (cùng luật `dirty_replay_lineitem`, §6.4)
  rồi ghi đè vào Iceberg, gắn tag `b<B>`; tạo view `v_*` từ SQL tham chiếu §6.1 (dialect Trino) với B cố định; chạy
  16 báo cáo trên các biến thể cần thiết; `decide_core` (gate_revert_event, tau của báo cáo); ghi
  `cg.report_results` và `cg.report_compare`; so với `results.parquet` và `trace.parquet` của lần chạy DuckDB.

Kết nối qua biến môi trường (mặc định khớp `deploy/.env.example`): CG_TRINO_HOST, CG_TRINO_PORT, CG_ICEBERG_REST,
CG_S3_ENDPOINT, CG_S3_KEY, CG_S3_SECRET; CG_M7_NS đổi namespace (test integration dùng namespace riêng).
"""

from __future__ import annotations

import json
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb
import pandas as pd
import pyarrow as pa
import sqlglot

from cg import schema as S
from cg.config import load_config
from cg.detect.base import Incident, IncidentStats
from cg.gate import deviation as dv
from cg.gate.decide import decide_core
from cg.gate.hypotheses import default_hypotheses, report_hypotheses
from cg.gate.lineage import columns_read
from cg.reports.registry import load_reports
from cg.state import reference as R
from cg.state.incremental import apply_batch
from cg.state.views import CLEAN_VARIANTS, hyp_variant, schema_of

CATALOG = "iceberg"
SUS_COLS = [
    ("table_name", "VARCHAR"),
    ("_lsn", "BIGINT"),
    ("column_name", "VARCHAR"),
    ("incident_id", "VARCHAR"),
    ("_batch_id", "INTEGER"),
]
INC_COLS = [
    ("batch", "INTEGER"),
    ("incident_id", "VARCHAR"),
    ("column_name", "VARCHAR"),
    ("drift_type", "VARCHAR"),
    ("start_batch", "INTEGER"),
    ("certainty", "VARCHAR"),
    ("params_json", "VARCHAR"),
    ("widespread", "BOOLEAN"),
    ("n_suspect_cur", "BIGINT"),
    ("residual", "BIGINT"),
    ("residual_drop", "BIGINT"),
    ("residual_event", "BIGINT"),
]
RESULT_SCHEMA = pa.schema(
    [
        ("report_id", pa.string()),
        ("batch", pa.int32()),
        ("mode", pa.string()),
        ("read_batch", pa.int32()),
        ("result_json", pa.string()),
        ("value", pa.float64()),
        ("range_min", pa.float64()),
        ("range_max", pa.float64()),
        ("max_dev", pa.float64()),
        ("label", pa.string()),
    ]
)
COMPARE_SCHEMA = pa.schema(
    [
        ("report_id", pa.string()),
        ("batch", pa.int32()),
        ("value_gate", pa.float64()),
        ("value_nothing", pa.float64()),
        ("value_cb_branch", pa.float64()),
        ("value_truth", pa.float64()),
        ("drift_start", pa.int32()),
        ("drift_end", pa.int32()),
        ("fix_batch", pa.int32()),
    ]
)
VARIANTS_SCHEMA = pa.schema(
    [
        ("report_id", pa.string()),
        ("batch", pa.int32()),
        ("variant", pa.string()),
        ("result_json", pa.string()),
    ]
)
WORKERS = int(os.environ.get("CG_TRINO_WORKERS", "4"))


def ns() -> str:
    return os.environ.get("CG_M7_NS", "cg")


def prefix() -> str:
    return f"{CATALOG}.{ns()}."


def vschema(variant: str) -> str:
    """Schema Trino của một biến thể: `v_full`, `v_hyp_…`; namespace khác `cg` thì thêm tiền tố."""
    s = schema_of(variant)
    return s if ns() == "cg" else f"{ns()}_{s}"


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


def m7_dir(run: Path) -> Path:
    return Path(run) / "m7"


# ---- stage: sinh lại lần chạy ---------------------------------------------------------------------------------
def stage(run: Path) -> Path:
    """Chạy lại mô phỏng của `run` (cùng cấu hình, seed; cache luồng nếu có) và lưu mọi thứ cần nạp vào Iceberg."""
    from cg.bench.sim import Simulation, stream_cache_dir
    from cg.overview import simulate_batch

    cfg = load_config(Path(run) / "config.yaml")
    seed = _seed(run)
    out = m7_dir(run) / "stage"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    sim = Simulation(cfg, seed, stream_cache=stream_cache_dir(cfg, seed))
    con = sim.con
    sus, inc = [], []
    for b in range(cfg.n_batches + 1):
        st = simulate_batch(sim, b)
        s = st.suspects.to_pandas()
        s["_batch_id"] = b
        sus.append(s)
        for i in st.incidents:
            x = st.stats[i.incident_id]
            inc.append(
                {
                    "batch": b,
                    "incident_id": i.incident_id,
                    "column_name": i.column,
                    "drift_type": i.drift_type,
                    "start_batch": i.start_batch,
                    "certainty": i.certainty,
                    "params_json": json.dumps(i.params, sort_keys=True),
                    "widespread": bool(x.widespread),
                    "n_suspect_cur": int(x.n_suspect_cur),
                    "residual": int(x.residual),
                    "residual_drop": int(x.residual_drop),
                    "residual_event": int(x.residual_event),
                }
            )
    for s_ in S.STREAMS:
        for t in S.LOGGED_TABLES:
            con.execute(
                f"COPY (SELECT * FROM {S.log_table(s_, t)} ORDER BY _lsn) "
                f"TO '{out / (S.log_table(s_, t) + '.parquet')}' (FORMAT parquet)"
            )
    for t in S.STATIC_TABLES:
        con.execute(f"COPY (SELECT * FROM main.{t}) TO '{out / (t + '.parquet')}' (FORMAT parquet)")
    pd.concat(sus, ignore_index=True).astype({"_lsn": "int64", "_batch_id": "int32"}).to_parquet(
        out / "suspect_events.parquet", index=False
    )
    pd.DataFrame(inc, columns=[c for c, _ in INC_COLS]).to_parquet(
        out / "incidents.parquet", index=False
    )
    (out / "meta.json").write_text(
        json.dumps({"n_batches": cfg.n_batches, "sf": cfg.sf}), encoding="utf-8"
    )
    con.close()
    return out


def _stage_con(st: Path):
    con = duckdb.connect()
    for p in st.glob("*.parquet"):
        con.execute(
            f"CREATE VIEW {p.stem} AS SELECT * FROM read_parquet('{p}', hive_partitioning = false)"
        )
    return con


def _arrow(con, sql: str, cols: list[tuple[str, str]]) -> pa.Table:
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        return con.execute(sql).to_arrow_table().cast(S.arrow_schema(cols))


# ---- load-trino ---------------------------------------------------------------------------------------------
def _tag(tbl, b: int) -> None:
    snap = tbl.current_snapshot()
    if snap is None:
        return
    name = f"b{b}"
    ms = tbl.manage_snapshots()
    if name in tbl.metadata.refs:
        ms = ms.remove_tag(name)
    ms.create_tag(snapshot_id=snap.snapshot_id, tag_name=name).commit()


def _tags(tbl) -> list[int]:
    return sorted(int(k[1:]) for k in tbl.metadata.refs if k[:1] == "b" and k[1:].isdigit())


def loaded_batch(cat=None) -> int:
    """Lô lớn nhất đã nạp (tag `b<B>` lớn nhất của `dirty_lineitem_log`), -1 nếu chưa nạp gì."""
    cat = cat or iceberg_catalog()
    ident = f"{ns()}.dirty_lineitem_log"
    return max(_tags(cat.load_table(ident)), default=-1) if cat.table_exists(ident) else -1


INPUT_TABLES = [
    "dirty_lineitem_log",
    "dirty_orders_log",
    "suspect_events",
    "incidents",
    "truth_lineitem",
    "truth_orders",
    *S.STATIC_TABLES,
]


def load_trino(
    run: Path, until: int | None = None, next_: bool = False, reset: bool = False
) -> int:
    """Nạp các lô (đã stage) vào Iceberg tới lô `until` (mặc định lô cuối), hoặc thêm đúng một lô (`next_`)."""
    from pyiceberg.exceptions import NamespaceAlreadyExistsError

    st = m7_dir(run) / "stage"
    if reset or not (st / "meta.json").exists():
        print("load-trino: sinh lại lần chạy (stage)...", flush=True)
        stage(run)
    n = json.loads((st / "meta.json").read_text(encoding="utf-8"))["n_batches"]
    cat = iceberg_catalog()
    try:
        cat.create_namespace(ns())
    except NamespaceAlreadyExistsError:
        pass
    if reset:
        for t in INPUT_TABLES:
            if cat.table_exists(f"{ns()}.{t}"):
                cat.drop_table(f"{ns()}.{t}")
    done = loaded_batch(cat)
    target = min(n, done + 1) if next_ else (n if until is None else min(until, n))
    con = _stage_con(st)
    for b in range(done + 1, target + 1):
        t0 = time.perf_counter()
        _load_batch(cat, con, b)
        print(f"load-trino: lô {b}/{n} ({time.perf_counter() - t0:.1f}s)", flush=True)
    con.close()
    return target


def _table(cat, name: str, schema: pa.Schema):
    ident = f"{ns()}.{name}"
    if cat.table_exists(ident):
        return cat.load_table(ident)
    return cat.create_table(ident, schema=schema)


def _load_batch(cat, con, b: int) -> None:
    if b == 0:
        for t in S.STATIC_TABLES:
            tbl = con.execute(f"SELECT * FROM {t}").to_arrow_table()
            if cat.table_exists(f"{ns()}.{t}"):
                cat.drop_table(f"{ns()}.{t}")
            cat.create_table(f"{ns()}.{t}", schema=tbl.schema).append(tbl)
    tables = []
    for t in S.LOGGED_TABLES:
        cols = S.log_cols(t)
        a = _arrow(
            con,
            f"SELECT * FROM {S.log_table('dirty', t)} WHERE _batch_id = {b} ORDER BY _lsn",
            cols,
        )
        tbl = _table(cat, S.log_table("dirty", t), a.schema)
        if a.num_rows:
            tbl.append(a)
        tables.append(tbl)
    for name, cols in (("suspect_events", SUS_COLS), ("incidents", INC_COLS)):
        key = "_batch_id" if name == "suspect_events" else "batch"
        a = _arrow(
            con, f"SELECT {', '.join(c for c, _ in cols)} FROM {name} WHERE {key} = {b}", cols
        )
        tbl = _table(cat, name, a.schema)
        if a.num_rows:
            tbl.append(a)
        tables.append(tbl)
    # Trạng thái sạch ở lô b (đáp án; ContractGate không đọc): ghi đè cả bảng, mỗi lô một snapshot.
    for t in S.LOGGED_TABLES:
        a = _arrow(con, R.current_sql("clean", t, b), S.COLS[t])
        tbl = _table(cat, f"truth_{t}", a.schema)
        tbl.overwrite(a)
        tables.append(tbl)
    for tbl in tables:
        _tag(cat.load_table(tbl.name()), b)


# ---- serve-trino --------------------------------------------------------------------------------------------
class ServeState:
    """Sổ sách cục bộ của ContractGate trên Trino: trạng thái tăng dần (cur, lastclean, replay) và kết quả đã hiện,
    trong một file DuckDB, để `--next` chạy tiếp ở tiến trình khác."""

    def __init__(self, path: Path, reset: bool = False) -> None:
        if reset and path.exists():
            path.unlink()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.con = duckdb.connect(str(path))
        self.con.execute("CREATE TABLE IF NOT EXISTS served (batch INTEGER)")
        self.con.execute(
            "CREATE TABLE IF NOT EXISTS shown (report_id VARCHAR, batch INTEGER, "
            "full_json VARCHAR, cb_json VARCHAR)"
        )

    def last(self) -> int:
        v = self.con.execute("SELECT max(batch) FROM served").fetchone()[0]
        return -1 if v is None else int(v)

    def full_at(self, rid: str, b: int) -> str:
        return self.con.execute(
            "SELECT full_json FROM shown WHERE report_id = ? AND batch = ?", [rid, b]
        ).fetchone()[0]

    def cb_prev(self, rid: str, b: int) -> str | None:
        r = self.con.execute(
            "SELECT cb_json FROM shown WHERE report_id = ? AND batch = ?", [rid, b - 1]
        ).fetchone()
        return r[0] if r else None


def _init_state(con, ev: dict[str, pa.Table]) -> None:
    """Lô 0: dựng cur, lastclean, replay từ log lô 0 (cùng cách `load_initial`)."""
    for t in S.LOGGED_TABLES:
        cur = S.cur_table("dirty", t)
        con.execute(f"DROP TABLE IF EXISTS {cur}")
        con.execute(S.ddl(cur, S.cur_cols("dirty", t)))
        extra = ", " + ", ".join("false" for _ in S.MONITORED) if t == S.MONITORED_TABLE else ""
        con.register("_e0", ev[t])
        con.execute(f"INSERT INTO {cur} SELECT {', '.join(S.names(t))}{extra} FROM _e0")
        con.unregister("_e0")
    keys = ", ".join(S.KEYS["lineitem"])
    con.execute(f"DROP TABLE IF EXISTS {S.LASTCLEAN}")
    con.execute(S.ddl(S.LASTCLEAN, S.lastclean_cols()))
    con.execute(
        f"INSERT INTO {S.LASTCLEAN} SELECT {keys}, {', '.join(S.MONITORED)}, "
        f"{', '.join('true' for _ in S.MONITORED)} FROM {S.cur_table('dirty', 'lineitem')}"
    )
    con.execute(f"DROP TABLE IF EXISTS {S.REPLAY}")
    con.execute(S.ddl(S.REPLAY, S.COLS["lineitem"]))
    con.execute(
        f"INSERT INTO {S.REPLAY} SELECT {', '.join(S.names('lineitem'))} "
        f"FROM {S.cur_table('dirty', 'lineitem')}"
    )


def _scan(cat, name: str, col: str, b: int, cols: list[tuple[str, str]]) -> pa.Table:
    from pyiceberg.expressions import EqualTo

    tbl = cat.load_table(f"{ns()}.{name}")
    a = tbl.scan(row_filter=EqualTo(col, b)).to_arrow()
    a = a.select([c for c, _ in cols]).cast(S.arrow_schema(cols))
    return a.sort_by([("_lsn", "ascending")]) if "_lsn" in a.column_names else a


def _incidents_at(cat, b: int) -> tuple[list[Incident], dict]:
    a = _scan(cat, "incidents", "batch", b, INC_COLS).to_pylist()
    incs = [
        Incident(
            r["incident_id"],
            S.MONITORED_TABLE,
            r["column_name"],
            r["drift_type"],
            r["start_batch"],
            None,
            r["certainty"],
            json.loads(r["params_json"]),
        )
        for r in a
    ]
    stats = {
        r["incident_id"]: IncidentStats(
            r["widespread"],
            r["n_suspect_cur"],
            r["residual"],
            r["residual_drop"],
            r["residual_event"],
        )
        for r in a
    }
    return incs, stats


def _create_views(cur, b: int, variants: dict[str, str], made: set[str]) -> None:
    p = prefix()
    for var, li_sql in variants.items():
        sch = vschema(var)
        if sch not in made:
            _exec(cur, f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{sch}")
            for t in S.STATIC_TABLES:
                _exec(cur, f"CREATE OR REPLACE VIEW {CATALOG}.{sch}.{t} AS SELECT * FROM {p}{t}")
            made.add(sch)
        if var == "truth":
            o_sql = f"SELECT {', '.join(S.names('orders'))} FROM {p}truth_orders FOR VERSION AS OF 'b{b}'"
        else:
            o_sql = R.current_sql("dirty", "orders", b, p, "trino")
        _exec(cur, f"CREATE OR REPLACE VIEW {CATALOG}.{sch}.lineitem AS {li_sql}")
        _exec(cur, f"CREATE OR REPLACE VIEW {CATALOG}.{sch}.orders AS {o_sql}")


def to_trino(sql: str) -> str:
    """SQL báo cáo (dialect DuckDB) → Trino, giữ nghĩa số của DuckDB. Ngoài transpile của sqlglot còn một luật:
    `AVG(x)` → `AVG(CAST(x AS DOUBLE))`, vì DuckDB luôn trả DOUBLE còn Trino trả DECIMAL cùng scale với x
    (AVG(l_discount) ra 0.05 thay vì 0.0500817; AVG(CASE … THEN 1.0 …) ra 0.2). Xem DECISIONS.md, M7."""
    from sqlglot import exp

    tree = sqlglot.parse_one(sql, read="duckdb")
    for node in list(tree.find_all(exp.Avg)):
        node.this.replace(exp.cast(node.this.copy(), "DOUBLE"))
    return tree.sql(dialect="trino")


def run_sql(sch: str, sql: str, keys) -> list[dict]:
    conn = trino_conn(sch)
    try:
        cur = conn.cursor()
        cur.execute(to_trino(sql))
        rows = cur.fetchall()
        names = [d[0] for d in cur.description]
    finally:
        conn.close()
    return dv.normalize([dict(zip(names, r, strict=True)) for r in rows], keys)


def _scalar(rows: list[dict] | None) -> float | None:
    if not rows:
        return None
    nums = [v for v in rows[0].values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
    return float(nums[0]) if nums else None


def _same(a: list[dict], b: list[dict]) -> bool:
    """So từng ô theo §0.7: cùng số dòng, cùng cột, số bằng nhau trong dung sai, giá trị khác bằng nhau hẳn."""
    if len(a) != len(b):
        return False
    for ra, rb in zip(a, b, strict=True):
        if set(ra) != set(rb):
            return False
        for k, va in ra.items():
            vb = rb[k]
            if (
                isinstance(va, (int, float))
                and isinstance(vb, (int, float))
                and not isinstance(va, bool)
            ):
                if not dv.num_equal(float(va), float(vb)):
                    return False
            elif va != vb:
                return False
    return True


def serve_trino(
    run: Path,
    until: int | None = None,
    next_: bool = False,
    reset: bool = False,
    compare: bool = True,
    production: bool = False,
    demo_config: Path | None = None,
    clean_variants: list[str] | None = None,
) -> dict:
    """Vòng chạy của ContractGate trên Trino (xem docstring module). Trả tóm tắt (so khớp, thời gian).

    `production`: chỉ chạy những gì sản phẩm cần để quyết định và hiển thị: `full`, `revert_event` và giả thuyết; bỏ
    `revert` theo cột, `drop`, `truth`, `report_compare`, `report_variants` (chỉ phục vụ so sánh và demo).
    `demo_config`: file YAML `threshold: {report_id: tau}` đổi ngưỡng của vài báo cáo cho demo (không phải của
    benchmark); quyết định của các báo cáo đó không so với `trace.parquet` (vết tính ở tau của benchmark).
    `clean_variants`: khung nhìn sạch chạy ở chế độ không production (mặc định cả ba; demo chỉ cần `revert_event`, thêm
    `revert` khi muốn so hoàn tác theo cột). `revert_event` luôn chạy vì cổng hiển thị nó ở chế độ clean."""
    import dataclasses

    import yaml

    run = Path(run)
    cfg = load_config(run / "config.yaml")
    reports = load_reports(cfg.reports)
    overridden: set[str] = set()
    if demo_config is not None:
        thr = (yaml.safe_load(Path(demo_config).read_text(encoding="utf-8")) or {}).get(
            "threshold"
        ) or {}
        unknown = set(thr) - {r.id for r in reports}
        if unknown:
            raise ValueError(f"{demo_config}: báo cáo không có: {sorted(unknown)}")
        reports = [
            dataclasses.replace(r, threshold=float(thr[r.id])) if r.id in thr else r
            for r in reports
        ]
        overridden = set(thr)
    schema = {t: dict(S.COLS[t]) for t in S.LOGGED_TABLES}
    reads = {r.id: columns_read(r.sql, schema) for r in reports}
    true_value = cfg.drift.true_value if cfg.drift.type == "new_value" else None
    true_factor = cfg.drift.factor if cfg.drift.type == "unit" else None
    cat = iceberg_catalog()
    # Sổ sách và nhật ký theo namespace (test integration dùng namespace riêng).
    out_dir = m7_dir(run) / ns()
    state = ServeState(out_dir / "serve_state.duckdb", reset)
    if reset:
        for t in ("revert_event_lineitem", "report_results", "report_compare", "report_variants"):
            if cat.table_exists(f"{ns()}.{t}"):
                cat.drop_table(f"{ns()}.{t}")
        (out_dir / "serve_log.jsonl").unlink(missing_ok=True)
    loaded = loaded_batch(cat)
    done = state.last()
    target = min(loaded, done + 1) if next_ else (loaded if until is None else min(until, loaded))
    duck = trace = None
    if compare and (run / "results.parquet").exists():
        d = pd.read_parquet(run / "results.parquet")
        duck = {
            (r.report_id, int(r.batch), r.variant): json.loads(r.result_json)
            for r in d.itertuples()
        }
        tr = pd.read_parquet(run / "trace.parquet")
        tr = tr[tr.strategy == "gate_revert_event"]
        trace = {
            (r.report_id, int(r.batch)): (r.mode, int(r.read_batch))
            for r in tr.itertuples()
            if r.report_id not in overridden
        }
    conn = trino_conn()
    cur = conn.cursor()
    made: set[str] = set()
    pool = ThreadPoolExecutor(WORKERS)
    for b in range(done + 1, target + 1):
        rec = _serve_batch(
            b,
            cfg,
            reports,
            reads,
            schema,
            true_value,
            true_factor,
            cat,
            cur,
            state,
            made,
            pool,
            duck,
            trace,
            production,
            clean_variants,
        )
        with open(out_dir / "serve_log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(
            f"serve-trino: lô {b}: "
            + ", ".join(f"{k} {v:.0f} ms" for k, v in rec["ms"].items())
            + f"; so khớp {rec['n_checked']} kết quả, lệch {len(rec['mismatch'])}; quyết định lệch "
            f"{len(rec['decision_mismatch'])}",
            flush=True,
        )
    pool.shutdown()
    conn.close()
    state.con.close()
    out = summarize(run)
    if production and not next_ and until is None and done == -1:
        # Lần đo T4 trọn vẹn (từ lô 0 tới lô cuối): lưu riêng, các lần chạy demo không ghi đè (báo cáo mục 7b đọc).
        write_t4(run, out, cfg)
    return out


def t4_path(runs: Path, cfg_id: str) -> Path:
    return Path(runs) / "m7" / f"t4_production_{cfg_id}.json"


def write_t4(run: Path, summary: dict, cfg) -> Path:
    p = t4_path(Path(run).parents[1], cfg.id)
    p.parent.mkdir(parents=True, exist_ok=True)
    rec = {
        "config": cfg.id,
        "seed": _seed(run),
        "sf": cfg.sf,
        "namespace": ns(),
        "workers": WORKERS,
        "batches": len(summary["batches"]),
        "n_checked": summary["n_checked"],
        "mismatch": len(summary["mismatch"]),
        "decision_mismatch": len(summary["decision_mismatch"]),
        "ms_by_kind": summary["ms_by_kind"],
    }
    p.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def _serve_batch(
    b,
    cfg,
    reports,
    reads,
    schema,
    true_value,
    true_factor,
    cat,
    cur,
    state,
    made,
    pool,
    duck,
    trace,
    production=False,
    clean_variants=None,
) -> dict:
    ms: dict[str, float] = {}
    p = prefix()
    con = state.con
    # 1. Cập nhật tăng dần khung nhìn hoàn tác theo sự kiện (§6.4) rồi ghi đè bảng Iceberg, tag b<B>.
    t = time.perf_counter()
    ev = {
        tb: _scan(cat, S.log_table("dirty", tb), "_batch_id", b, S.log_cols(tb))
        for tb in S.LOGGED_TABLES
    }
    if b == 0:
        _init_state(con, ev)
    else:
        sus = _scan(cat, "suspect_events", "_batch_id", b, SUS_COLS).drop_columns(["_batch_id"])
        apply_batch(con, "dirty", b, ev, sus)
    rep_tbl = _arrow(
        con, f"SELECT {', '.join(S.names('lineitem'))} FROM {S.REPLAY}", S.COLS["lineitem"]
    )
    tbl = _table(cat, "revert_event_lineitem", rep_tbl.schema)
    tbl.overwrite(rep_tbl)
    _tag(cat.load_table(tbl.name()), b)
    ms["revert_event_update"] = (time.perf_counter() - t) * 1000

    # 2. View của lô b.
    t = time.perf_counter()
    incs, stats = _incidents_at(cat, b)
    cols = ", ".join(S.names("lineitem"))
    variants = {"full": R.current_sql("dirty", "lineitem", b, p, "trino")}
    if not production:
        variants["truth"] = f"SELECT {cols} FROM {p}truth_lineitem FOR VERSION AS OF 'b{b}'"
    cand: dict[str, list[str]] = {}
    clean_vars = (
        ["revert_event"]
        if production
        else [
            v
            for v in CLEAN_VARIANTS
            if clean_variants is None or v in clean_variants or v == "revert_event"
        ]
    )
    if b > 0 and incs:
        if "revert" in clean_vars:
            variants["revert"] = R.revert_sql(b, p, "trino")
        if "drop" in clean_vars:
            variants["drop"] = R.drop_sql(b, p, "trino")
        variants["revert_event"] = (
            f"SELECT {cols} FROM {p}revert_event_lineitem FOR VERSION AS OF 'b{b}'"
        )
        for inc in incs:
            hs = default_hypotheses(inc)
            for h in hs:
                variants[hyp_variant(inc.column, h.name)] = R.hyp_sql(
                    b, inc.column, h.kind, h.sql_expr, p, "trino"
                )
            for rep in reports:
                if (inc.table, inc.column) in reads[rep.id]:
                    cand.setdefault(rep.id, []).extend(hyp_variant(inc.column, h.name) for h in hs)
    _create_views(cur, b, variants, made)
    ms["views"] = (time.perf_counter() - t) * 1000

    # 3. Báo cáo: full và truth cho mọi báo cáo; làm sạch và giả thuyết cho báo cáo đọc cột của sự cố đang mở.
    res: dict[tuple[str, str], list[dict]] = {}

    def run_all(jobs):
        for (rid, var), rows in zip(
            jobs,
            pool.map(lambda j: run_sql(vschema(j[1]), rep_of[j[0]].sql, rep_of[j[0]].keys), jobs),
            strict=True,
        ):
            res[(rid, var)] = rows

    rep_of = {r.id: r for r in reports}
    for phase, jobs in (
        ("full", [(r.id, "full") for r in reports]),
        ("clean_views", [(rid, v) for rid in cand for v in clean_vars]),
        ("hyp", [(rid, v) for rid, vs in cand.items() for v in dict.fromkeys(vs)]),
        ("truth", [] if production else [(r.id, "truth") for r in reports]),
    ):
        if not jobs and phase == "truth":
            continue
        t = time.perf_counter()
        run_all(jobs)
        ms[phase] = (time.perf_counter() - t) * 1000

    # 4. Quyết định (gate_revert_event, tau của báo cáo) và số hiển thị; cb_branch dựng theo luật replay.
    t = time.perf_counter()
    st_event = {k: v.for_view("revert_event") for k, v in stats.items()}
    rows, comp, dec_bad = [], [], []
    shown_rows = []
    for rep in reports:
        d = decide_core(
            rep,
            b,
            incs,
            lambda v, rid=rep.id: res.get((rid, v)),
            None,
            rep.threshold,
            schema,
            stats=st_event,
            hyps=lambda i, r: report_hypotheses(i, r, true_value, true_factor),
            max_hold=None,
        )
        full_js = dv.to_json(res[(rep.id, "full")])
        if d.mode == "clean":
            shown = res[(rep.id, "revert_event")]
        elif d.mode == "pin":
            shown = json.loads(state.full_at(rep.id, d.read_batch))
        else:
            shown = res[(rep.id, "full")]
        hit = any((i.table, i.column) in reads[rep.id] for i in incs)
        prev_cb = state.cb_prev(rep.id, b)
        cb_js = prev_cb if hit and prev_cb is not None else full_js
        shown_rows.append((rep.id, b, full_js, cb_js))
        lo = hi = None
        if rep.kind == "scalar" and d.range_min:
            lo, hi = _scalar(json.loads(d.range_min)), _scalar(json.loads(d.range_max))
        rows.append(
            {
                "report_id": rep.id,
                "batch": b,
                "mode": d.mode,
                "read_batch": d.read_batch,
                "result_json": dv.to_json(shown),
                "value": _scalar(shown) if rep.kind == "scalar" else None,
                "range_min": lo,
                "range_max": hi,
                "max_dev": d.max_dev,
                "label": d.label,
            }
        )
        if rep.kind == "scalar" and not production:
            comp.append(
                {
                    "report_id": rep.id,
                    "batch": b,
                    "value_gate": _scalar(shown),
                    "value_nothing": _scalar(res[(rep.id, "full")]),
                    "value_cb_branch": _scalar(json.loads(cb_js)),
                    "value_truth": _scalar(res[(rep.id, "truth")]),
                    "drift_start": cfg.drift.start_batch,
                    "drift_end": cfg.drift.start_batch + cfg.drift.duration - 1,
                    "fix_batch": cfg.fix_batch,
                }
            )
        if trace is not None and trace.get((rep.id, b)) != (d.mode, d.read_batch):
            dec_bad.append([rep.id, b, d.mode, d.read_batch, list(trace.get((rep.id, b), ()))])
    ms["decide"] = (time.perf_counter() - t) * 1000

    t = time.perf_counter()
    _table(cat, "report_results", RESULT_SCHEMA).append(
        pa.Table.from_pylist(rows, schema=RESULT_SCHEMA)
    )
    if not production:
        _table(cat, "report_compare", COMPARE_SCHEMA).append(
            pa.Table.from_pylist(comp, schema=COMPARE_SCHEMA)
        )
        # Kết quả của mọi biến thể đã chạy (demo: so hoàn tác theo cột với theo sự kiện trên q1).
        var_rows = [
            {"report_id": rid, "batch": b, "variant": v, "result_json": dv.to_json(r)}
            for (rid, v), r in res.items()
        ]
        _table(cat, "report_variants", VARIANTS_SCHEMA).append(
            pa.Table.from_pylist(var_rows, schema=VARIANTS_SCHEMA)
        )
    ms["write"] = (time.perf_counter() - t) * 1000
    con.executemany("INSERT INTO shown VALUES (?, ?, ?, ?)", shown_rows)
    con.execute("INSERT INTO served VALUES (?)", [b])

    # 5. So với DuckDB (T2) ở mọi lô, mọi biến thể đã chạy trên Trino mà DuckDB cũng có.
    mism, n_checked = [], 0
    if duck is not None:
        for (rid, var), rows_t in res.items():
            ref = duck.get((rid, b, var))
            if ref is None:
                continue
            n_checked += 1
            if not _same(rows_t, ref):
                mism.append([rid, var])
    return {
        "batch": b,
        "ms": ms,
        "n_checked": n_checked,
        "variants": sorted({v for _, v in res}),
        "mismatch": mism,
        "decision_mismatch": dec_bad,
        "n_reports_variants": len(cand),
        "production": production,
        "incident": bool(b > 0 and incs),
    }


def summarize(run: Path) -> dict:
    p = m7_dir(run) / ns() / "serve_log.jsonl"
    recs = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []
    phases = sorted({k for r in recs for k in r["ms"]})
    ms = {}
    for ph in phases:
        v = [
            r["ms"][ph]
            for r in recs
            if ph in r["ms"] and (ph not in ("clean_views", "hyp") or r["n_reports_variants"])
        ]
        ms[ph] = {"mean": sum(v) / len(v) if v else None, "n": len(v)}
    # Tách lô có sự cố mở (chạy thêm khung nhìn sạch, giả thuyết) và lô không có; "total" là tổng mọi phần của lô.
    by_kind = {}
    for kind, sel in (("co_su_co", True), ("khong_su_co", False)):
        rs = [r for r in recs if r.get("incident", r["n_reports_variants"] > 0) == sel]
        if not rs:
            continue
        keys = sorted({k for r in rs for k in r["ms"]})
        by_kind[kind] = {
            "n": len(rs),
            **{k: sum(r["ms"].get(k, 0.0) for r in rs) / len(rs) for k in keys},
            "total": sum(sum(r["ms"].values()) for r in rs) / len(rs),
        }
    out = {
        "batches": [r["batch"] for r in recs],
        "n_checked": sum(r["n_checked"] for r in recs),
        "mismatch": [[r["batch"], *m] for r in recs for m in r["mismatch"]],
        "decision_mismatch": [m for r in recs for m in r["decision_mismatch"]],
        "ms_per_batch": ms,
        "ms_by_kind": by_kind,
        "production": any(r.get("production") for r in recs),
    }
    (m7_dir(run) / ns() / "serve_summary.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return out


# ---- T2 đầy đủ: mọi biến thể ở các lô chọn trước ------------------------------------------------------------
def check_variants(run: Path, batches: list[int]) -> dict:
    """Ở mỗi lô B trong `batches`, chạy 16 báo cáo trên **mọi** biến thể (full, truth, revert, drop, revert_event và
    giả thuyết của cột drift) trên Trino và trên DuckDB (SQL tham chiếu §6.1; revert_event dựng tăng dần trong DuckDB
    bằng `apply_batch` trên log đã stage, cùng luật `replay_event` mà test_views so với cài đặt tham chiếu Python), rồi
    so từng ô (§0.7). Cần `load-trino` và `serve-trino` đã qua B (tag `b<B>` của `revert_event_lineitem`, `truth_*`).
    Không dùng `revert_event_rows`: nó giữ cả log trong dict Python (vài GB ở SF 0.1) và đã làm máy hết RAM."""
    from cg.engines.duck import run_report

    run = Path(run)
    cfg = load_config(run / "config.yaml")
    reports = load_reports(cfg.reports)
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
    dk = _stage_con(st)
    dk.execute(f"SET memory_limit = '{_env('CG_DUCKDB_MEM', '2GB')}'")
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
        _create_views(cur, b, tv, made)
        # DuckDB: một schema mỗi biến thể, bảng tĩnh lấy từ main (stage).
        for bb in range(done + 1, b + 1):
            ev = {
                t: _arrow(
                    dk,
                    f"SELECT * FROM {S.log_table('dirty', t)} WHERE _batch_id = {bb} ORDER BY _lsn",
                    S.log_cols(t),
                )
                for t in S.LOGGED_TABLES
            }
            if bb == 0:
                _init_state(dk, ev)
            else:
                sus = _arrow(
                    dk,
                    f"SELECT table_name, _lsn, column_name, incident_id FROM suspect_events "
                    f"WHERE _batch_id = {bb}",
                    SUS_COLS[:4],
                )
                apply_batch(dk, "dirty", bb, ev, sus)
        done = max(done, b)
        dv_["revert_event"] = f"SELECT {cols} FROM main.{S.REPLAY}"
        for var, sql in dv_.items():
            sch = "d_" + schema_of(var)
            o_sql = R.current_sql("clean" if var == "truth" else "dirty", "orders", b)
            dk.execute(f"CREATE SCHEMA IF NOT EXISTS {sch}")
            dk.execute(f"CREATE OR REPLACE VIEW {sch}.lineitem AS {sql}")
            dk.execute(f"CREATE OR REPLACE VIEW {sch}.orders AS {o_sql}")
        jobs = [(r, v) for r in reports for v in tv]
        res_t = list(pool.map(lambda j: run_sql(vschema(j[1]), j[0].sql, j[0].keys), jobs))
        n_bad = 0
        for (rep, var), rt in zip(jobs, res_t, strict=True):
            rd = run_report(dk, "d_" + schema_of(var), rep.sql, rep.keys)
            if not _same(rt, rd):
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
