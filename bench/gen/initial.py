"""Nạp TPC-H ban đầu thành lô 0 (SPEC §5.1).

`dbgen(sf)` sinh mọi bảng vào schema `main`. `orders` và `lineitem` được chuyển thành sự kiện `'c'` với
`_batch_id = 0` ở cả hai luồng (giống hệt nhau), rồi bị xóa khỏi `main` để không báo cáo nào đọc nhầm bảng
gốc thay cho khung nhìn. Các bảng tĩnh (`part`, `partsupp`, …) nằm lại `main`.

Trạng thái của luồng bẩn (cái ReadGuard thấy) dựng bằng `readguard.state.incremental.init_state`, như ở hệ thống thật;
file này chỉ thêm phần mà benchmark có: luồng sạch (đáp án), nhật ký giả lập CDC và bảng nhãn thật.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from bench import BENCH_DIR
from readguard import schema as S
from readguard.state.incremental import init_current, init_tracking

LOT0_TABLES = ["customer", "lineitem", "nation", "orders", "part", "partsupp", "region", "supplier"]
_AUTO = object()
# Nhãn thật do bộ chèn drift ghi (§4.3, §5.3): chỉ benchmark có, ReadGuard không đọc.
TRUTH_COLS: list[tuple[str, str]] = [
    ("table_name", "VARCHAR"),
    ("_lsn", "BIGINT"),
    ("column_name", "VARCHAR"),
]


def default_cache_dir() -> Path | None:
    """Thư mục cache (§10.4): biến môi trường CG_CACHE_DIR, mặc định `bench/cache/`; rỗng hoặc `off` = tắt."""
    v = os.environ.get("CG_CACHE_DIR", str(BENCH_DIR / "cache"))
    return None if v.strip().lower() in ("", "off", "0", "none") else Path(v)


def load_lot0(con, sf: float, cache_dir=_AUTO) -> None:
    """Nạp 8 bảng TPC-H vào `main`: từ `cache/lot0_sf<sf>/<bảng>.parquet` nếu có, không thì `dbgen` rồi ghi cache.

    Ghi cache vào thư mục tạm rồi đổi tên một lần, nên nhiều tiến trình chạy song song không đọc phải cache dở.
    """
    root = default_cache_dir() if cache_dir is _AUTO else cache_dir
    d = None if root is None else Path(root) / f"lot0_sf{float(sf):g}"
    if d is not None and all((d / f"{t}.parquet").exists() for t in LOT0_TABLES):
        for t in LOT0_TABLES:
            con.execute(
                f"CREATE TABLE main.{t} AS SELECT * FROM read_parquet('{d / f'{t}.parquet'}')"
            )
        return
    con.execute("INSTALL tpch")
    con.execute("LOAD tpch")
    con.execute(f"CALL dbgen(sf={float(sf)})")
    if d is None:
        return
    d.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=d.name + ".", dir=d.parent))
    try:
        for t in LOT0_TABLES:
            con.execute(f"COPY main.{t} TO '{tmp / f'{t}.parquet'}' (FORMAT parquet)")
        os.rename(tmp, d)
    except OSError:
        shutil.rmtree(tmp, ignore_errors=True)  # tiến trình khác đã ghi xong cache này


@dataclass
class InitialInfo:
    n0: int  # số đơn ở lô 0
    max_orderkey: int
    max_lsn: int


def load_initial(con, sf: float, cache_dir=_AUTO) -> InitialInfo:
    load_lot0(con, sf, cache_dir)

    n_orders = con.execute("SELECT COUNT(*) FROM main.orders").fetchone()[0]
    order_by = {t: ", ".join(S.KEYS[t]) for t in S.LOGGED_TABLES}
    offset = {"orders": 0, "lineitem": n_orders}
    for table in S.LOGGED_TABLES:
        cols = ", ".join(S.names(table))
        for stream in S.STREAMS:
            con.execute(S.ddl(S.log_table(stream, table), S.log_cols(table)))
        con.execute(
            f"INSERT INTO {S.log_table('clean', table)} "
            f"SELECT {cols}, 0, {offset[table]} + row_number() OVER (ORDER BY {order_by[table]}), 'c' "
            f"FROM main.{table}"
        )
        con.execute(
            f"INSERT INTO {S.log_table('dirty', table)} SELECT * FROM {S.log_table('clean', table)}"
        )
        # Luồng sạch (đáp án): trạng thái hiện tại = ảnh ban đầu.
        cur = S.cur_table("clean", table)
        con.execute(S.ddl(cur, S.cur_cols("clean", table)))
        con.execute(f"INSERT INTO {cur} SELECT {cols} FROM main.{table}")
        # Luồng bẩn: trạng thái hiện tại của ReadGuard. Gọi từng bảng, xen với luồng sạch, thay vì init_state một
        # lần: thứ tự tạo bảng đổi cách DuckDB lưu dòng, làm đổi chữ số cuối của AVG trên số thực (DECISIONS.md).
        init_current(con, table, f"main.{table}")

    # Luồng bẩn: lastclean, replay, suspect_events của ReadGuard ở lô 0.
    init_tracking(con, "main.lineitem")
    con.execute(S.ddl("truth_events", TRUTH_COLS))

    max_key = con.execute("SELECT MAX(o_orderkey) FROM main.orders").fetchone()[0]
    max_lsn = con.execute(f"SELECT MAX(_lsn) FROM {S.log_table('clean', 'lineitem')}").fetchone()[0]
    con.execute("DROP TABLE main.lineitem")
    con.execute("DROP TABLE main.orders")
    return InitialInfo(n0=int(n_orders), max_orderkey=int(max_key), max_lsn=int(max_lsn))
