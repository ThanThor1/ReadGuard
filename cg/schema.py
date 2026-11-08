"""Từ vựng dữ liệu của ContractGate (SPEC §4): bảng, khóa chính, cột giám sát, tên bảng trạng thái.

Mọi file khác lấy tên bảng và danh sách cột từ đây, không tự viết lại. Dữ liệu thật mà sản phẩm thấy là luồng
`dirty` (`dirty_*_log`, `dirty_cur_*`); luồng `clean` chỉ có trong benchmark, làm đáp án.

Các bảng theo một bảng nguồn `<bảng>` của luồng `<luồng>`:
    <luồng>_<bảng>_log        nhật ký CDC chỉ-thêm (cột bảng + _batch_id, _lsn, _op)      ← đầu vào
    <luồng>_cur_<bảng>        ảnh hiện tại, mỗi khóa một dòng (+ cờ _sus_<cột> ở luồng bẩn)
    dirty_lastclean_lineitem  giá trị sạch gần nhất của từng cột giám sát (+ cờ _has_<cột>)
    dirty_replay_lineitem     dòng phát lại bỏ qua sự kiện gây lỗi
    suspect_events            sự kiện nghi lỗi (bộ phát hiện ghi) Thứ tự và kiểu cột lấy đúng theo bảng do
`dbgen` của DuckDB sinh ra, để mọi khung nhìn có cùng tập cột và thứ tự cột với bảng TPC-H gốc (§6.1, §10.1). Lý do
lệch §4.2 ghi ở DECISIONS.md.
"""

from __future__ import annotations

import pyarrow as pa

LINEITEM_COLS: list[tuple[str, str]] = [
    ("l_orderkey", "BIGINT"),
    ("l_partkey", "BIGINT"),
    ("l_suppkey", "BIGINT"),
    ("l_linenumber", "BIGINT"),
    ("l_quantity", "DECIMAL(15,2)"),
    ("l_extendedprice", "DECIMAL(15,2)"),
    ("l_discount", "DECIMAL(15,2)"),
    ("l_tax", "DECIMAL(15,2)"),
    ("l_returnflag", "VARCHAR"),
    ("l_linestatus", "VARCHAR"),
    ("l_shipdate", "DATE"),
    ("l_commitdate", "DATE"),
    ("l_receiptdate", "DATE"),
    ("l_shipinstruct", "VARCHAR"),
    ("l_shipmode", "VARCHAR"),
    ("l_comment", "VARCHAR"),
]

ORDERS_COLS: list[tuple[str, str]] = [
    ("o_orderkey", "BIGINT"),
    ("o_custkey", "BIGINT"),
    ("o_orderstatus", "VARCHAR"),
    ("o_totalprice", "DECIMAL(15,2)"),
    ("o_orderdate", "DATE"),
    ("o_orderpriority", "VARCHAR"),
    ("o_clerk", "VARCHAR"),
    ("o_shippriority", "INTEGER"),
    ("o_comment", "VARCHAR"),
]

COLS = {"lineitem": LINEITEM_COLS, "orders": ORDERS_COLS}
KEYS = {"lineitem": ["l_orderkey", "l_linenumber"], "orders": ["o_orderkey"]}
LOGGED_TABLES = ["orders", "lineitem"]  # thứ tự đánh _lsn ở lô 0: orders trước, lineitem sau
STATIC_TABLES = ["part", "partsupp", "supplier", "customer", "nation", "region"]

# Cột được giám sát (đã khóa, §4.1). Thứ tự này là thứ tự cột _sus_* và cột của lastclean.
MONITORED = ["l_returnflag", "l_extendedprice", "l_discount"]
MONITORED_TABLE = "lineitem"
META = [("_batch_id", "INTEGER"), ("_lsn", "BIGINT"), ("_op", "VARCHAR")]
STREAMS = ["clean", "dirty"]  # benchmark sinh cả hai; sản phẩm chỉ đọc "dirty"


# Cờ nghi lỗi do bộ phát hiện ghi (§4.3).
SUSPECT_COLS: list[tuple[str, str]] = [
    ("table_name", "VARCHAR"),
    ("_lsn", "BIGINT"),
    ("column_name", "VARCHAR"),
    ("incident_id", "VARCHAR"),
]


def names(table: str) -> list[str]:
    """Tên các cột của bảng nguồn, đúng thứ tự."""
    return [c for c, _ in COLS[table]]


def col_list(table: str, alias: str = "") -> str:
    """Danh sách cột của bảng, viết tường minh cho SQL (không dùng `*`, để thứ tự cột luôn như bảng gốc)."""
    p = f"{alias}." if alias else ""
    return ", ".join(f"{p}{c}" for c in names(table))


def same_value(a, b) -> bool:
    """So sánh an toàn với NULL (§5.3): hai NULL là bằng nhau, NULL khác mọi giá trị."""
    return (a is None and b is None) or (a is not None and b is not None and a == b)


def types(table: str) -> dict[str, str]:
    """Cột → kiểu SQL của bảng nguồn."""
    return dict(COLS[table])


def sus_col(column: str) -> str:
    """Tên cờ "sự kiện mới nhất nghi lỗi ở cột này" trong `dirty_cur_lineitem`, ví dụ `_sus_l_returnflag`."""
    return f"_sus_{column}"


def has_col(column: str) -> str:
    """Tên cờ "đã có giá trị sạch cho cột này" trong `dirty_lastclean_lineitem`, ví dụ `_has_l_returnflag`."""
    return f"_has_{column}"


def log_table(stream: str, table: str) -> str:
    """Tên bảng nhật ký, ví dụ `dirty_lineitem_log`."""
    return f"{stream}_{table}_log"


def cur_table(stream: str, table: str) -> str:
    """Tên bảng ảnh hiện tại, ví dụ `dirty_cur_lineitem`."""
    return f"{stream}_cur_{table}"


LASTCLEAN = "dirty_lastclean_lineitem"
# v2 (C13, §6.4): dòng phát lại của khung nhìn hoàn tác theo sự kiện (revert_event); đủ cột lineitem.
REPLAY = "dirty_replay_lineitem"


def ddl(name: str, cols: list[tuple[str, str]]) -> str:
    """Câu `CREATE TABLE` cho bảng `name` với danh sách (cột, kiểu)."""
    body = ", ".join(f"{c} {t}" for c, t in cols)
    return f"CREATE TABLE {name} ({body})"


def log_cols(table: str) -> list[tuple[str, str]]:
    """Cột của bảng nhật ký: cột bảng nguồn + _batch_id, _lsn, _op."""
    return COLS[table] + META


def cur_cols(stream: str, table: str) -> list[tuple[str, str]]:
    """Cột của bảng ảnh hiện tại: cột bảng nguồn, cộng cờ `_sus_*` nếu là bảng giám sát của luồng bẩn."""
    extra = (
        [(sus_col(c), "BOOLEAN") for c in MONITORED]
        if stream == "dirty" and table == MONITORED_TABLE
        else []
    )
    return COLS[table] + extra


def lastclean_cols() -> list[tuple[str, str]]:
    """Cột của `dirty_lastclean_lineitem`: khóa, giá trị sạch gần nhất của từng cột giám sát, cờ `_has_*`."""
    t = types("lineitem")
    return (
        [(k, t[k]) for k in KEYS["lineitem"]]
        + [(c, t[c]) for c in MONITORED]
        + [(has_col(c), "BOOLEAN") for c in MONITORED]
    )


_ARROW = {
    "BIGINT": pa.int64(),
    "INTEGER": pa.int32(),
    "DECIMAL(15,2)": pa.decimal128(15, 2),
    "VARCHAR": pa.string(),
    "DATE": pa.date32(),
    "BOOLEAN": pa.bool_(),
}


def arrow_schema(cols: list[tuple[str, str]]) -> pa.Schema:
    """Schema Arrow tương ứng danh sách (cột, kiểu SQL), để bảng Arrow khớp kiểu bảng DuckDB."""
    return pa.schema([(c, _ARROW[t]) for c, t in cols])


def sqlglot_schema(con) -> dict[str, dict[str, str]]:
    """Schema cho sqlglot.optimizer.qualify: mọi bảng mà báo cáo có thể đọc (§8.1)."""
    out: dict[str, dict[str, str]] = {t: dict(COLS[t]) for t in LOGGED_TABLES}
    for t in STATIC_TABLES:
        rows = con.execute(f"DESCRIBE main.{t}").fetchall()
        out[t] = {r[0]: r[1] for r in rows}
    return out
