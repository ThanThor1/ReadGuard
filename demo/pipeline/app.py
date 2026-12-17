"""Ứng dụng nghiệp vụ của demo đủ đường ống (M18): `python -m demo app`.

Ứng dụng đóng vai hệ thống bán hàng ghi vào Postgres nguồn. Để demo và benchmark dùng chung một luồng dữ liệu, nó lấy
luồng CÓ LỖI mà bộ mô phỏng của benchmark sinh (`demo/load.py::stage`: cùng `Config`, cùng seed) rồi THỰC HIỆN từng sự
kiện lên Postgres theo đúng thứ tự `_lsn`: `c` → INSERT đủ dòng, `u` → UPDATE đủ cột theo khóa, `d` → DELETE theo khóa.
Lỗi vì thế nằm ngay trong Postgres, như một bản cập nhật ứng dụng ghi sai. Mỗi lô là một giao dịch, câu cuối là
`INSERT INTO batch_marker`. Lô 0 nạp bằng COPY (orders rồi lineitem, đúng thứ tự `_lsn` của bộ mô phỏng).

Đáp án (luồng sạch) không vào Postgres: ứng dụng tính giá trị đúng và giá trị "không làm gì" của các báo cáo một số,
rồi ghi riêng vào bảng Iceberg `app_reference` cho dashboard (`compare.py`). ReadGuard không đọc bảng này.

Thư mục làm việc: `demo/deploy/data/pipeline/<cấu hình>_sf<SF>/seed=<s>/` (stage của bộ mô phỏng, đáp án, thời gian).
"""

from __future__ import annotations

import dataclasses
import heapq
import json
import os
import time
from pathlib import Path

import pandas as pd
import pyarrow as pa

from bench.config import Config, dump_config, load_config
from demo import DEMO_DIR
from demo.load import m7_dir, stage, stage_con
from demo.pipeline import source as P
from readguard import schema as S
from readguard.engines.duck import run_report
from readguard.state import reference as R

CONFIG_DIR = DEMO_DIR.parent / "archive" / "2026-11-18_pilot" / "configs"


@dataclasses.dataclass(frozen=True)
class Scenario:
    """Một kịch bản lỗi chọn được trên trang điều khiển: cấu hình của bộ mô phỏng và lời giải thích cho người xem."""

    file: str  # tên file trong CONFIG_DIR
    title: str
    story: str  # chuyện gì xảy ra ở nguồn
    shows: str  # điều demo cho thấy


# Ba kịch bản của demo, mỗi kịch bản cho thấy một cách ReadGuard đối xử với báo cáo (DECISIONS.md, 2026-12-13). Mọi
# kịch bản: lỗi từ lô 10 tới lô 14, nguồn sửa ở lô 20.
SCENARIOS = {
    "gia_x1000": Scenario(
        "base_unit.yaml",
        "Giá ghi gấp 1.000 lần",
        "Hệ thống bán hàng ghi giá theo đồng thay vì nghìn đồng: giá dòng hàng to gấp 1.000 lần.",
        "Để yên báo cáo không đọc cột giá, vẫn hiện số mới khi kết quả không đổi, loại dòng nghi lỗi ở báo cáo "
        "doanh thu.",
    ),
    "gia_x2": Scenario(
        "unit__factor_2.yaml",
        "Giá bị nhân đôi",
        "Giá dòng hàng bị ghi gấp đôi. Giá gấp đôi vẫn trông như giá thật, nên bộ phát hiện chỉ thấy giá cả lô tăng "
        "bất thường mà không chỉ ra được dòng nào sai.",
        "Khi không biết dòng nào sai, báo cáo đọc cột giá tạm giữ số của lô an toàn gần nhất.",
    ),
    "gia_tri_la": Scenario(
        "base_new_value.yaml",
        "Cờ trả hàng có giá trị lạ",
        "Hàng bị trả được ghi cờ trả hàng là 'X' thay vì 'R', một giá trị chưa từng có.",
        "Chỉ báo cáo đọc cờ trả hàng bị ảnh hưởng; ReadGuard loại các dòng mang giá trị lạ, nên không có nhóm 'X' "
        "nào lọt lên báo cáo.",
    ),
}
DEFAULT_SCENARIO = "gia_x1000"
DEFAULT_CONFIG = CONFIG_DIR / SCENARIOS[DEFAULT_SCENARIO].file
DATA_DIR = Path(os.environ.get("CG_PIPELINE_DATA") or DEMO_DIR / "deploy" / "data" / "pipeline")
REFERENCE = "app_reference"
REFERENCE_SCHEMA = pa.schema(
    [
        ("report_id", pa.string()),
        ("batch", pa.int32()),
        ("value_truth", pa.float64()),
        ("value_nothing", pa.float64()),
        ("drift_start", pa.int32()),
        ("drift_end", pa.int32()),
        ("fix_batch", pa.int32()),
        # Báo cáo nhiều dòng: kết quả đúng và kết quả "không làm gì" dạng JSON (NULL với báo cáo một số)
        ("rows_truth", pa.string()),
        ("rows_nothing", pa.string()),
    ]
)
COPY_ROWS = 20_000  # số dòng đọc từ DuckDB mỗi lần khi COPY lô 0


def load(config: str | Path, sf: float | None = None) -> Config:
    cfg = load_config(config)
    return dataclasses.replace(cfg, sf=sf) if sf is not None else cfg


def scenario_of(cfg: Config) -> str | None:
    """Mã kịch bản của cấu hình (so theo `id`), None nếu là cấu hình khác."""
    return next((k for k, s in SCENARIOS.items() if Path(s.file).stem == cfg.id), None)


def scenario_cfg(key: str, sf: float | None = None) -> Config:
    return load(CONFIG_DIR / SCENARIOS[key].file, sf)


def _choice_file() -> Path:
    return DATA_DIR / ".kich_ban"


def saved_scenario() -> str | None:
    """Kịch bản chọn lần gần nhất trên trang điều khiển (giữ qua lần khởi động lại container)."""
    p = _choice_file()
    key = p.read_text(encoding="utf-8").strip() if p.exists() else None
    return key if key in SCENARIOS else None


def save_scenario(key: str) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    _choice_file().write_text(key, encoding="utf-8")


def run_dir(cfg: Config, seed: int) -> Path:
    """Thư mục làm việc của (cấu hình, SF, seed). Tên `seed=<s>` để dùng lại `demo.load.stage`."""
    return DATA_DIR / f"{cfg.id}_sf{cfg.sf:g}" / f"seed={seed}"


def ensure_stage(cfg: Config, seed: int, log=print) -> Path:
    """Sinh (một lần) luồng của bộ mô phỏng và đáp án; trả thư mục làm việc."""
    run = run_dir(cfg, seed)
    st = m7_dir(run) / "stage"
    ref = run / "reference.parquet"
    if (st / "meta.json").exists() and ref.exists():
        if (
            "rows_truth" not in pd.read_parquet(ref).columns
        ):  # đáp án sinh trước khi có báo cáo nhiều dòng
            reference(cfg, st).to_parquet(ref, index=False)
        return run
    run.mkdir(parents=True, exist_ok=True)
    dump_config(cfg, run / "config.yaml")
    log(f"app: sinh luồng của bộ mô phỏng ({cfg.id}, SF {cfg.sf:g}, seed {seed})...")
    t = time.perf_counter()
    stage(run)
    reference(cfg, st).to_parquet(run / "reference.parquet", index=False)
    log(f"app: xong stage và đáp án ({time.perf_counter() - t:.0f} s)")
    return run


def reference(cfg: Config, st: Path) -> pd.DataFrame:
    """Giá trị đúng (luồng sạch) và giá trị "không làm gì" (luồng có lỗi) của mọi báo cáo, ở mọi lô: báo cáo một số
    ở `value_*`, báo cáo nhiều dòng ở `rows_*` (JSON). Báo cáo lấy từ hợp đồng báo cáo của demo (`compare.REPORTS`,
    cũng là bộ dịch vụ ReadGuard chạy), không phải của benchmark."""
    from demo.pipeline.compare import REPORTS
    from readguard.reports.registry import load_reports

    n = json.loads((st / "meta.json").read_text(encoding="utf-8"))["n_batches"]
    reps = load_reports(REPORTS)
    con = stage_con(st)
    rows = []
    for b in range(n + 1):
        vals = {}
        for stream, schema in (("clean", "ref_truth"), ("dirty", "ref_full")):
            con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
            for t in S.LOGGED_TABLES:
                con.execute(
                    f"CREATE OR REPLACE TABLE {schema}.{t} AS {R.current_sql(stream, t, b)}"
                )
            for rep in reps:
                vals[(rep.id, stream)] = run_report(con, schema, rep.sql, rep.keys)
        for rep in reps:
            one = rep.kind == "scalar"
            t, d = vals[(rep.id, "clean")], vals[(rep.id, "dirty")]
            rows.append(
                {
                    "report_id": rep.id,
                    "batch": b,
                    "value_truth": _scalar(t) if one else None,
                    "value_nothing": _scalar(d) if one else None,
                    "drift_start": cfg.drift.start_batch,
                    "drift_end": cfg.drift.start_batch + cfg.drift.duration - 1,
                    "fix_batch": cfg.fix_batch,
                    "rows_truth": None if one else json.dumps(t, default=float),
                    "rows_nothing": None if one else json.dumps(d, default=float),
                }
            )
    con.close()
    return pd.DataFrame(rows)


def _scalar(rows: list[dict]) -> float | None:
    if not rows:
        return None
    v = next(iter(rows[0].values()))
    return None if v is None else float(v)


# ---- Postgres ----------------------------------------------------------------------------------------------------
def connect(pg: P.PgConfig | None = None):
    """Kết nối autocommit: mỗi lô tự mở giao dịch tường minh (`conn.transaction()`), tạo slot thì ngoài giao dịch."""
    import psycopg

    return psycopg.connect((pg or P.PgConfig()).dsn(), autocommit=True)


def _has_table(cur, name: str) -> bool:
    cur.execute("SELECT to_regclass(%s) IS NOT NULL", [f"public.{name}"])
    return bool(cur.fetchone()[0])


def done_batch(conn) -> int:
    """Lô cuối đã ghi vào Postgres (marker lớn nhất), -1 nếu chưa có."""
    with conn.cursor() as cur:
        if not _has_table(cur, P.MARKER):
            return -1
        cur.execute(f"SELECT max(batch_id) FROM {P.MARKER}")
        v = cur.fetchone()[0]
    return -1 if v is None else int(v)


def reset_source(conn) -> None:
    """Xóa sạch Postgres nguồn (bảng, publication, slot). `cdc` phải đang dừng (slot đang dùng thì không xóa được)."""
    with conn.cursor() as cur:
        for sql in P.drop_sql(S.STATIC_TABLES):
            cur.execute(sql)


def init_source(conn, cfg: Config, seed: int, st: Path) -> None:
    """Dựng Postgres nguồn nếu chưa có; có rồi thì kiểm nó đang chứa đúng lần chạy này."""
    with conn.cursor() as cur:
        if _has_table(cur, P.RUN_TABLE):
            cur.execute(f"SELECT config_id, seed, sf FROM {P.RUN_TABLE}")
            have = cur.fetchone()
            if have is None or (have[0], int(have[1]), float(have[2])) != (cfg.id, seed, cfg.sf):
                raise SystemExit(
                    f"Postgres nguồn đang chứa lần chạy {have}, khác ({cfg.id}, {seed}, {cfg.sf:g}). "
                    "Đặt lại bằng demo/deploy/duong_ong.sh reset."
                )
            return
    with conn.cursor() as cur:  # autocommit: tạo slot không chạy được trong giao dịch đã ghi
        for sql in P.create_sql():
            cur.execute(sql)
    con = stage_con(st)
    with conn.transaction(), conn.cursor() as cur:
        for t in S.STATIC_TABLES:
            cols = [(r[0], r[1]) for r in con.execute(f"DESCRIBE {t}").fetchall()]
            cur.execute(P.static_ddl(t, cols))
            _copy(cur, t, [c for c, _ in cols], con.execute(f"SELECT * FROM {t}"))
        n = json.loads((st / "meta.json").read_text(encoding="utf-8"))["n_batches"]
        cur.execute(f"INSERT INTO {P.RUN_TABLE} VALUES (%s, %s, %s, %s)", [cfg.id, seed, cfg.sf, n])
    con.close()


def _copy(cur, table: str, cols: list[str], result) -> int:
    """COPY từng khúc kết quả DuckDB `result` vào bảng Postgres; không giữ cả bảng trong bộ nhớ."""
    n = 0
    with cur.copy(f"COPY {table} ({', '.join(cols)}) FROM STDIN") as cp:
        while rows := result.fetchmany(COPY_ROWS):
            for r in rows:
                cp.write_row(r)
            n += len(rows)
    return n


def batch_events(con, b: int):
    """Sự kiện của lô b ở hai bảng, trộn theo `_lsn`: dãy (bảng, op, dòng)."""

    def one(t):
        cols = S.names(t)
        res = con.execute(
            f"SELECT {S.col_list(t)}, _lsn, _op FROM {S.log_table('dirty', t)} "
            f"WHERE _batch_id = {int(b)} ORDER BY _lsn"
        ).fetchall()
        return [(r[-2], t, r[-1], dict(zip(cols, r, strict=False))) for r in res]

    for _, t, op, row in heapq.merge(*(one(t) for t in S.LOGGED_TABLES)):
        yield t, op, row


def write_batch(conn, con, b: int) -> int:
    """Một lô = một giao dịch: thực hiện mọi sự kiện theo `_lsn`, câu cuối ghi marker. Trả số sự kiện."""
    n = 0
    with conn.transaction(), conn.cursor() as cur:
        if b == 0:
            # Lô 0 toàn sự kiện chèn; bộ mô phỏng đánh _lsn cho orders trước, lineitem sau (load_initial).
            for t in S.LOGGED_TABLES:
                n += _copy(
                    cur,
                    t,
                    S.names(t),
                    con.execute(
                        f"SELECT {S.col_list(t)} FROM {S.log_table('dirty', t)} WHERE _batch_id = 0 "
                        "ORDER BY _lsn"
                    ),
                )
        else:
            for sql, params in P.runs(batch_events(con, b)):
                cur.executemany(sql, params)
                n += len(params)
        cur.execute(f"INSERT INTO {P.MARKER} VALUES (%s, now())", [b])
    return n


def check_lot0_order(con) -> None:
    """COPY lô 0 theo từng bảng chỉ giữ đúng thứ tự `_lsn` khi mọi dòng orders đứng trước mọi dòng lineitem."""
    a, b = (
        con.execute(
            f"SELECT min(_lsn), max(_lsn) FROM {S.log_table('dirty', t)} WHERE _batch_id = 0"
        ).fetchall()[0]
        for t in S.LOGGED_TABLES
    )
    if not a[1] < b[0]:
        raise RuntimeError(f"Lô 0: _lsn của {S.LOGGED_TABLES} xen kẽ nhau ({a}, {b})")


def sync_reference(run: Path, upto: int) -> None:
    """Ghi các dòng đáp án của lô ≤ `upto` còn thiếu vào bảng Iceberg `app_reference` (chạy lại được)."""
    from demo.pipeline.compare import catalog
    from readguard.engines.trino import evolved_table

    tbl = evolved_table(catalog(), REFERENCE, REFERENCE_SCHEMA)
    have = tbl.scan(selected_fields=("batch",)).to_arrow().column("batch").to_pylist()
    last = max(have, default=-1)
    ref = pd.read_parquet(run / "reference.parquet")
    new = ref[(ref.batch > last) & (ref.batch <= upto)]
    if len(new):
        tbl.append(pa.Table.from_pandas(new, schema=REFERENCE_SCHEMA, preserve_index=False))


def write(
    cfg: Config,
    seed: int,
    until: int | None = None,
    next_: bool = False,
    wait: bool = False,
    log=print,
) -> int:
    """Ghi các lô còn thiếu tới `until` (mặc định lô cuối), hoặc đúng một lô (`next_`). Trả lô cuối đã ghi.

    `wait`: sau mỗi lô đợi CDC gắn tag và dịch vụ ReadGuard xử lý xong, cập nhật `report_compare`, ghi thời gian từng
    chặng vào `<thư mục làm việc>/thoi_gian.csv`."""
    run = ensure_stage(cfg, seed, log)
    st = m7_dir(run) / "stage"
    n = json.loads((st / "meta.json").read_text(encoding="utf-8"))["n_batches"]
    con = stage_con(st)
    check_lot0_order(con)
    with connect() as conn:
        init_source(conn, cfg, seed, st)
        done = done_batch(conn)
        target = min(n, done + 1) if next_ else (n if until is None else min(until, n))
        for b in range(done + 1, target + 1):
            t0 = time.perf_counter()
            k = write_batch(conn, con, b)
            t_app = time.perf_counter() - t0
            sync_reference(run, b)
            msg = f"app: lô {b}/{n}: {k} sự kiện, ghi Postgres {t_app:.1f} s"
            if wait:
                from demo.pipeline import compare

                t_cdc, t_rg = compare.wait_batch(b, t0)
                compare.update()
                _timing(run, b, k, t_app, t_cdc, t_rg)
                msg += f"; CDC gắn tag sau {t_cdc:.1f} s; ReadGuard xong sau {t_rg:.1f} s"
            log(msg)
    con.close()
    return max(done, target)


def _timing(run: Path, b: int, k: int, t_app: float, t_cdc: float, t_rg: float) -> None:
    p = run / "thoi_gian.csv"
    new = not p.exists()
    with open(p, "a", encoding="utf-8") as f:
        if new:
            f.write("batch,events,app_s,cdc_tag_s,readguard_s,ts\n")
        f.write(
            f"{b},{k},{t_app:.3f},{t_cdc:.3f},{t_rg:.3f},{time.strftime('%Y-%m-%dT%H:%M:%S')}\n"
        )


def reset(cfg: Config, seed: int, log=print) -> None:
    """Đặt lại phía ứng dụng: Postgres nguồn và mọi bảng Iceberg của namespace. `cdc`, `readguard` phải đang dừng và
    trạng thái của chúng phải được xóa riêng (`demo/deploy/duong_ong.sh reset` làm đủ các bước)."""
    from readguard.engines.trino import iceberg_catalog, ns

    with connect() as conn:
        reset_source(conn)
    cat = iceberg_catalog()
    if ns() in [x[0] for x in cat.list_namespaces()]:
        for ident in cat.list_tables(ns()):
            cat.drop_table(ident)
    (run_dir(cfg, seed) / "thoi_gian.csv").unlink(missing_ok=True)
    log(f"app: đã xóa Postgres nguồn và namespace {ns()}")
