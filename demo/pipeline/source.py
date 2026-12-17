"""Postgres nguồn (OLTP) của demo đủ đường ống (M18): kết nối, bảng, và cách biến sự kiện thành câu SQL.

Bảng nhật ký (`orders`, `lineitem`) lấy đúng tên cột, kiểu, khóa từ cấu hình ReadGuard đang dùng (`readguard.schema`,
`bench/readguard.yaml`), `REPLICA IDENTITY FULL` để sự kiện xóa của Debezium mang cả dòng. `batch_marker` đánh dấu
cuối mỗi lô: câu cuối của giao dịch lô B là `INSERT INTO batch_marker VALUES (B, now())`.

Debezium đọc qua publication `readguard_pub` và slot `readguard_slot`, cả hai do ứng dụng tạo cùng lúc với bảng, TRƯỚC
khi ghi lô 0. Nhờ vậy mọi thay đổi, kể cả lô 0, đi qua WAL theo đúng thứ tự ghi, không cần snapshot (DECISIONS.md M18).
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from readguard import schema as S

PUBLICATION = "readguard_pub"
SLOT = "readguard_slot"
MARKER = "batch_marker"
MARKER_DDL = f"CREATE TABLE {MARKER} (batch_id INTEGER PRIMARY KEY, ts TIMESTAMPTZ NOT NULL)"
# Lần chạy mà Postgres đang chứa (cấu hình, seed, SF): không thuộc publication, chỉ để ứng dụng tự kiểm.
RUN_TABLE = "app_run"
RUN_DDL = (
    f"CREATE TABLE {RUN_TABLE} (config_id VARCHAR PRIMARY KEY, seed INTEGER NOT NULL, "
    "sf DOUBLE PRECISION NOT NULL, n_batches INTEGER NOT NULL)"
)


@dataclass(frozen=True)
class PgConfig:
    """Kết nối tới Postgres nguồn, theo biến môi trường (mặc định: cổng mở trên máy của `demo/deploy`)."""

    host: str = os.environ.get("CG_PG_HOST", "127.0.0.1")
    port: int = int(os.environ.get("CG_PG_PORT", "15432"))
    user: str = os.environ.get("CG_PG_USER", "shop")
    password: str = os.environ.get("CG_PG_PASSWORD", "shop")
    dbname: str = os.environ.get("CG_PG_DB", "shop")

    def dsn(self) -> str:
        return (
            f"host={self.host} port={self.port} user={self.user} password={self.password} "
            f"dbname={self.dbname}"
        )


def table_ddl(table: str) -> str:
    """`CREATE TABLE` của một bảng nhật ký theo cấu hình: kiểu của `readguard.schema` (BIGINT, DECIMAL(15,2), VARCHAR, DATE,
    INTEGER) đều là kiểu hợp lệ của Postgres; khóa chính theo `key` của cấu hình."""
    body = ", ".join(f"{c} {t}" for c, t in S.COLS[table])
    return f"CREATE TABLE {table} ({body}, PRIMARY KEY ({', '.join(S.KEYS[table])}))"


def static_ddl(table: str, cols: list[tuple[str, str]]) -> str:
    """`CREATE TABLE` của một bảng tĩnh từ (cột, kiểu DuckDB). Bảng tĩnh không đi qua CDC."""
    return f"CREATE TABLE {table} ({', '.join(f'{c} {pg_type(t)}' for c, t in cols)})"


def pg_type(duck_type: str) -> str:
    """Kiểu DuckDB → kiểu Postgres giữ nguyên nghĩa (DuckDB đặt tên giống chuẩn SQL, trừ vài kiểu)."""
    t = duck_type.upper()
    return {"DOUBLE": "DOUBLE PRECISION", "FLOAT": "REAL", "HUGEINT": "NUMERIC(38,0)"}.get(t, t)


def create_sql() -> list[str]:
    """Mọi câu để dựng Postgres nguồn từ trống: bảng, REPLICA IDENTITY FULL, publication, slot (đúng thứ tự)."""
    out = [table_ddl(t) for t in S.LOGGED_TABLES]
    out += [f"ALTER TABLE {t} REPLICA IDENTITY FULL" for t in S.LOGGED_TABLES]
    out += [MARKER_DDL, RUN_DDL]
    tables = ", ".join([*S.LOGGED_TABLES, MARKER])
    out.append(f"CREATE PUBLICATION {PUBLICATION} FOR TABLE {tables}")
    out.append(f"SELECT pg_create_logical_replication_slot('{SLOT}', 'pgoutput')")
    return out


def drop_sql(static: list[str]) -> list[str]:
    """Xóa sạch Postgres nguồn (slot trước: slot đang được Debezium dùng thì lỗi, nên phải dừng `cdc` trước)."""
    out = [
        f"SELECT pg_drop_replication_slot(slot_name) FROM pg_replication_slots WHERE slot_name = '{SLOT}'",
        f"DROP PUBLICATION IF EXISTS {PUBLICATION}",
    ]
    out += [f"DROP TABLE IF EXISTS {t}" for t in [*S.LOGGED_TABLES, MARKER, RUN_TABLE, *static]]
    return out


def event_sql(table: str, op: str) -> str:
    """Câu SQL có tham số (`%s`, psycopg) thực hiện một sự kiện của nhật ký lên bảng nguồn.

    `c` → INSERT đủ cột; `u` → UPDATE mọi cột không phải khóa theo khóa; `d` → DELETE theo khóa. Thứ tự tham số
    là `event_params`."""
    cols, keys = S.names(table), S.KEYS[table]
    where = " AND ".join(f"{k} = %s" for k in keys)
    if op == "c":
        return f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('%s' for _ in cols)})"
    if op == "u":
        sets = ", ".join(f"{c} = %s" for c in cols if c not in keys)
        return f"UPDATE {table} SET {sets} WHERE {where}"
    if op == "d":
        return f"DELETE FROM {table} WHERE {where}"
    raise ValueError(f"_op không hợp lệ: {op!r}")


def event_params(table: str, op: str, row: dict) -> tuple:
    """Tham số của `event_sql` cho dòng `row` (ảnh sau của sự kiện; với `d` là ảnh của dòng bị xóa)."""
    cols, keys = S.names(table), S.KEYS[table]
    if op == "c":
        return tuple(row[c] for c in cols)
    if op == "u":
        return tuple(row[c] for c in cols if c not in keys) + tuple(row[k] for k in keys)
    return tuple(row[k] for k in keys)


def runs(events) -> list[tuple[str, list[tuple]]]:
    """Gom các sự kiện liên tiếp cùng (bảng, op) thành một câu `executemany`, GIỮ NGUYÊN thứ tự giữa các nhóm.

    `events`: dãy (bảng, op, dòng) đã sắp theo `_lsn`. Giữ thứ tự là điều kiện để WAL, nên Debezium, thấy sự kiện
    đúng như nhật ký của bộ mô phỏng."""
    out: list[tuple[str, list[tuple]]] = []
    for table, op, row in events:
        sql = event_sql(table, op)
        if out and out[-1][0] == sql:
            out[-1][1].append(event_params(table, op, row))
        else:
            out.append((sql, [event_params(table, op, row)]))
    return out
