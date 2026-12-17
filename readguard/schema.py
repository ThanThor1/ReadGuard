"""Từ vựng dữ liệu của ReadGuard (SPEC §4, §20): bảng, khóa chính, cột giám sát, tên bảng trạng thái.

Không có tên bảng hay cột nào viết sẵn ở đây: mọi thứ lấy từ cấu hình đang dùng (`readguard/config.py`, file
`readguard.yaml`), nạp một lần mỗi tiến trình bằng `use(config)`. Mọi file khác của `readguard/` lấy tên từ module này
(`S.COLS`, `S.MONITORED_TABLE`, `S.log_table(...)`, …), không tự viết lại.

Các bảng theo một bảng nguồn `<bảng>` của luồng `<luồng>` (sản phẩm chỉ thấy luồng `dirty`; luồng `clean` là đáp án,
chỉ benchmark có):

    <luồng>_<bảng>_log        nhật ký CDC chỉ-thêm (cột bảng + _batch_id, _lsn, _op)      ← đầu vào
    <luồng>_cur_<bảng>        ảnh hiện tại, mỗi khóa một dòng (+ cờ _sus_<cột> ở bảng giám sát của luồng bẩn)
    dirty_lastclean_<T>       giá trị sạch gần nhất của từng cột giám sát (+ cờ _has_<cột>), T = bảng giám sát
    dirty_replay_<T>          dòng phát lại bỏ qua sự kiện gây lỗi
    suspect_events            sự kiện nghi lỗi (bộ phát hiện ghi)

Giới hạn hiện tại: một bảng giám sát (nhiều cột); các bảng nguồn khác chỉ được theo dõi trạng thái.
"""

from __future__ import annotations

import re

import pyarrow as pa

from readguard.config import Config, Monitor

META = [("_batch_id", "INTEGER"), ("_lsn", "BIGINT"), ("_op", "VARCHAR")]
STREAMS = ["clean", "dirty"]  # benchmark sinh cả hai; sản phẩm chỉ đọc "dirty"

# Cờ nghi lỗi do bộ phát hiện ghi (§4.3).
SUSPECT_COLS: list[tuple[str, str]] = [
    ("table_name", "VARCHAR"),
    ("_lsn", "BIGINT"),
    ("column_name", "VARCHAR"),
    ("incident_id", "VARCHAR"),
]

_cfg: Config | None = None


def use(cfg: Config) -> Config:
    """Dùng cấu hình `cfg` cho cả tiến trình (gọi một lần, trước mọi việc khác). Trả lại `cfg`."""
    global _cfg
    _cfg = cfg
    return cfg


def config() -> Config:
    """Cấu hình đang dùng; chưa nạp thì báo lỗi rõ ràng."""
    if _cfg is None:
        raise RuntimeError(
            "ReadGuard chưa có cấu hình: gọi readguard.schema.use(readguard.config.load('readguard.yaml')) trước"
        )
    return _cfg


def __getattr__(name: str):
    """Các "hằng" phụ thuộc cấu hình, đọc như thuộc tính của module (`S.COLS`, `S.MONITORED`, …)."""
    c = config() if name in _DYNAMIC else None
    if name == "COLS":
        return c.tables
    if name == "KEYS":
        return c.keys
    if name == "LOGGED_TABLES":
        return list(c.tables)
    if name == "STATIC_TABLES":
        return list(c.static_tables)
    if name == "MONITORED_TABLE":
        return c.monitored_table
    if name == "MONITORED":
        return [m.column for m in c.monitors]
    if name == "MONITORS":
        return list(c.monitors)
    if name == "LASTCLEAN":
        return f"dirty_lastclean_{c.monitored_table}"
    if name == "REPLAY":
        # v2 (C13, §6.4): dòng phát lại của khung nhìn hoàn tác theo sự kiện (revert_event); đủ cột bảng giám sát.
        return f"dirty_replay_{c.monitored_table}"
    raise AttributeError(name)


_DYNAMIC = {
    "COLS",
    "KEYS",
    "LOGGED_TABLES",
    "STATIC_TABLES",
    "MONITORED_TABLE",
    "MONITORED",
    "MONITORS",
    "LASTCLEAN",
    "REPLAY",
}


def monitor(column: str) -> Monitor:
    """Luật giám sát của một cột."""
    for m in config().monitors:
        if m.column == column:
            return m
    raise KeyError(f"{column} không phải cột giám sát")


def monitors(rule: str) -> list[Monitor]:
    """Các cột giám sát theo một luật."""
    return [m for m in config().monitors if m.rule == rule]


def names(table: str) -> list[str]:
    """Tên các cột của bảng nguồn, đúng thứ tự."""
    return [c for c, _ in config().tables[table]]


def col_list(table: str, alias: str = "") -> str:
    """Danh sách cột của bảng, viết tường minh cho SQL (không dùng `*`, để thứ tự cột luôn như bảng gốc)."""
    p = f"{alias}." if alias else ""
    return ", ".join(f"{p}{c}" for c in names(table))


def same_value(a, b) -> bool:
    """So sánh an toàn với NULL (§5.3): hai NULL là bằng nhau, NULL khác mọi giá trị."""
    return (a is None and b is None) or (a is not None and b is not None and a == b)


def types(table: str) -> dict[str, str]:
    """Cột → kiểu SQL của bảng nguồn."""
    return dict(config().tables[table])


def sus_col(column: str) -> str:
    """Tên cờ "sự kiện mới nhất nghi lỗi ở cột này" trong bảng hiện tại của bảng giám sát, ví dụ `_sus_status`."""
    return f"_sus_{column}"


def has_col(column: str) -> str:
    """Tên cờ "đã có giá trị sạch cho cột này" trong bảng lastclean, ví dụ `_has_status`."""
    return f"_has_{column}"


def log_table(stream: str, table: str) -> str:
    """Tên bảng nhật ký, ví dụ `dirty_orders_log`."""
    return f"{stream}_{table}_log"


def cur_table(stream: str, table: str) -> str:
    """Tên bảng ảnh hiện tại, ví dụ `dirty_cur_orders`."""
    return f"{stream}_cur_{table}"


def ddl(name: str, cols: list[tuple[str, str]]) -> str:
    """Câu `CREATE TABLE` cho bảng `name` với danh sách (cột, kiểu)."""
    body = ", ".join(f"{c} {t}" for c, t in cols)
    return f"CREATE TABLE {name} ({body})"


def log_cols(table: str) -> list[tuple[str, str]]:
    """Cột của bảng nhật ký: cột bảng nguồn + _batch_id, _lsn, _op."""
    return config().tables[table] + META


def cur_cols(stream: str, table: str) -> list[tuple[str, str]]:
    """Cột của bảng ảnh hiện tại: cột bảng nguồn, cộng cờ `_sus_*` nếu là bảng giám sát của luồng bẩn."""
    c = config()
    extra = (
        [(sus_col(m.column), "BOOLEAN") for m in c.monitors]
        if stream == "dirty" and table == c.monitored_table
        else []
    )
    return c.tables[table] + extra


def lastclean_cols() -> list[tuple[str, str]]:
    """Cột của bảng lastclean: khóa, giá trị sạch gần nhất của từng cột giám sát, cờ `_has_*`."""
    c = config()
    t = types(c.monitored_table)
    mon = [m.column for m in c.monitors]
    return (
        [(k, t[k]) for k in c.keys[c.monitored_table]]
        + [(m, t[m]) for m in mon]
        + [(has_col(m), "BOOLEAN") for m in mon]
    )


_ARROW = {
    "BIGINT": pa.int64(),
    "INTEGER": pa.int32(),
    "SMALLINT": pa.int16(),
    "DOUBLE": pa.float64(),
    "REAL": pa.float32(),
    "VARCHAR": pa.string(),
    "DATE": pa.date32(),
    "TIMESTAMP": pa.timestamp("us"),
    "BOOLEAN": pa.bool_(),
}
_DECIMAL = re.compile(r"^DECIMAL\((\d+),\s*(\d+)\)$")


def arrow_type(t: str) -> pa.DataType:
    """Kiểu Arrow của một kiểu SQL (BIGINT, INTEGER, DECIMAL(p,s), VARCHAR, DATE, TIMESTAMP, BOOLEAN, DOUBLE)."""
    m = _DECIMAL.match(t)
    if m:
        return pa.decimal128(int(m.group(1)), int(m.group(2)))
    if t not in _ARROW:
        raise ValueError(f"Kiểu cột chưa hỗ trợ: {t}")
    return _ARROW[t]


def arrow_schema(cols: list[tuple[str, str]]) -> pa.Schema:
    """Schema Arrow tương ứng danh sách (cột, kiểu SQL), để bảng Arrow khớp kiểu bảng DuckDB."""
    return pa.schema([(c, arrow_type(t)) for c, t in cols])


def sqlglot_schema(con) -> dict[str, dict[str, str]]:
    """Schema cho sqlglot.optimizer.qualify: mọi bảng mà báo cáo có thể đọc (§8.1)."""
    c = config()
    out: dict[str, dict[str, str]] = {t: dict(cols) for t, cols in c.tables.items()}
    for t in c.static_tables:
        rows = con.execute(f"DESCRIBE main.{t}").fetchall()
        out[t] = {r[0]: r[1] for r in rows}
    return out
