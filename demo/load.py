"""`python -m demo load-trino`: đưa một lần chạy của benchmark vào Iceberg, như thể đó là dữ liệu thật (SPEC §14).

- `stage`: sinh lại lần chạy (cùng cấu hình, cùng seed, dùng cache luồng nếu có) → `<run>/m7/stage/`: log hai luồng,
  sự kiện nghi lỗi và sự cố (đầu ra của bộ phát hiện), bảng tĩnh.
- `load_trino`: đẩy dữ liệu đã stage vào namespace Iceberg bằng PyIceberg, mỗi lô một snapshot gắn tag `b<B>`: các
  bảng đầu vào của `readguard.engines.trino.TrinoGate`, cộng `truth_lineitem`, `truth_orders` (trạng thái sạch, chỉ để demo
  vẽ đáp án; ReadGuard không đọc).
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import duckdb
import pandas as pd

from bench.config import load_config
from bench.overview import simulate_batch
from bench.sim import Simulation, stream_cache_dir
from readguard import schema as S
from readguard.engines.trino import (
    INC_COLS,
    SUS_COLS,
    duck_arrow,
    iceberg_catalog,
    loaded_batch,
    ns,
    table,
    tag,
)
from readguard.state import reference as R

INPUT_TABLES = [
    "dirty_lineitem_log",
    "dirty_orders_log",
    "suspect_events",
    "incidents",
    "truth_lineitem",
    "truth_orders",
    *S.STATIC_TABLES,
]


def run_seed(run: Path) -> int:
    return int(Path(run).name.split("=")[1])


def m7_dir(run: Path) -> Path:
    """Thư mục của demo trong một lần chạy: stage, sổ sách, nhật ký."""
    return Path(run) / "m7"


def stage(run: Path) -> Path:
    """Chạy lại mô phỏng của `run` (cùng cấu hình, seed; cache luồng nếu có) và lưu mọi thứ cần nạp vào Iceberg."""
    cfg = load_config(Path(run) / "config.yaml")
    seed = run_seed(run)
    out = m7_dir(run) / "stage"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    sus, inc = [], []
    with Simulation(cfg, seed, stream_cache=stream_cache_dir(cfg, seed)) as sim:
        con = sim.con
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
            con.execute(
                f"COPY (SELECT * FROM main.{t}) TO '{out / (t + '.parquet')}' (FORMAT parquet)"
            )
    pd.concat(sus, ignore_index=True).astype({"_lsn": "int64", "_batch_id": "int32"}).to_parquet(
        out / "suspect_events.parquet", index=False
    )
    pd.DataFrame(inc, columns=[c for c, _ in INC_COLS]).to_parquet(
        out / "incidents.parquet", index=False
    )
    (out / "meta.json").write_text(
        json.dumps({"n_batches": cfg.n_batches, "sf": cfg.sf}), encoding="utf-8"
    )
    return out


def stage_con(st: Path):
    """Kết nối DuckDB với mỗi file parquet đã stage là một view."""
    con = duckdb.connect()
    for p in st.glob("*.parquet"):
        con.execute(
            f"CREATE VIEW {p.stem} AS SELECT * FROM read_parquet('{p}', hive_partitioning = false)"
        )
    return con


def load_trino(
    run: Path,
    until: int | None = None,
    next_: bool = False,
    reset: bool = False,
    logs_only: bool = False,
) -> int:
    """Nạp các lô (đã stage) vào Iceberg tới lô `until` (mặc định lô cuối), hoặc thêm đúng một lô (`next_`).

    `logs_only`: chỉ nạp nhật ký CDC và bảng tĩnh, như một hệ thống thật (SPEC §20.3): không nạp đầu ra của bộ phát
    hiện của benchmark (`suspect_events`, `incidents`) và đáp án (`truth_*`). Dùng khi dịch vụ ReadGuard chạy bộ
    phát hiện của chính nó."""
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
    con = stage_con(st)
    for b in range(done + 1, target + 1):
        t0 = time.perf_counter()
        _load_batch(cat, con, b, logs_only)
        print(f"load-trino: lô {b}/{n} ({time.perf_counter() - t0:.1f}s)", flush=True)
    con.close()
    return target


def _load_batch(cat, con, b: int, logs_only: bool = False) -> None:
    if b == 0:
        for t in S.STATIC_TABLES:
            tbl = con.execute(f"SELECT * FROM {t}").to_arrow_table()
            if cat.table_exists(f"{ns()}.{t}"):
                cat.drop_table(f"{ns()}.{t}")
            cat.create_table(f"{ns()}.{t}", schema=tbl.schema).append(tbl)
    tables = []
    for t in S.LOGGED_TABLES:
        cols = S.log_cols(t)
        a = duck_arrow(
            con,
            f"SELECT * FROM {S.log_table('dirty', t)} WHERE _batch_id = {b} ORDER BY _lsn",
            cols,
        )
        tbl = table(cat, S.log_table("dirty", t), a.schema)
        if a.num_rows:
            tbl.append(a)
        tables.append(tbl)
    for name, cols in () if logs_only else (("suspect_events", SUS_COLS), ("incidents", INC_COLS)):
        key = "_batch_id" if name == "suspect_events" else "batch"
        a = duck_arrow(
            con, f"SELECT {', '.join(c for c, _ in cols)} FROM {name} WHERE {key} = {b}", cols
        )
        tbl = table(cat, name, a.schema)
        if a.num_rows:
            tbl.append(a)
        tables.append(tbl)
    # Trạng thái sạch ở lô b (đáp án; ReadGuard không đọc): ghi đè cả bảng, mỗi lô một snapshot.
    for t in () if logs_only else S.LOGGED_TABLES:
        a = duck_arrow(con, R.current_sql("clean", t, b), S.COLS[t])
        tbl = table(cat, f"truth_{t}", a.schema)
        tbl.overwrite(a)
        tables.append(tbl)
    for tbl in tables:
        tag(cat.load_table(tbl.name()), b)
