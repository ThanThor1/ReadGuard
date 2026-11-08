"""LakehouseAdapter giả trong bộ nhớ, dùng cho test và benchmark (không cần Docker).

Mô phỏng đúng hành vi đã xác minh của Iceberg ở giai đoạn 0:
- mỗi commit sinh MỘT snapshot có parent_id; snapshot_id là số lớn ngẫu nhiên, KHÔNG tăng đều;
- tạo bảng sinh một snapshot rỗng (như Trino CREATE TABLE);
- changed_rows trả ảnh sau của dòng mới/bị đổi (như EXCEPT giữa hai phiên bản).
SQL báo cáo (dialect Trino) được dịch sang DuckDB bằng sqlglot và chạy trên bản sao tại snapshot.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import UTC, datetime

import duckdb
import sqlglot

from contractgate.core.model import SnapshotInfo


def _lit(v, duck_type: str) -> str:
    if v is None:
        return "NULL"
    if duck_type == "TIMESTAMP":
        return f"TIMESTAMP '{v.isoformat(sep=' ') if isinstance(v, datetime) else v}'"
    if duck_type in ("BIGINT", "DOUBLE"):
        return repr(float(v)) if duck_type == "DOUBLE" else str(int(v))
    return "'" + str(v).replace("'", "''") + "'"


_DUCK_TYPES = {
    "BIGINT": "BIGINT",
    "TIMESTAMP": "TIMESTAMP",
    "DOUBLE": "DOUBLE",
    "VARCHAR": "VARCHAR",
}


@dataclass
class _Table:
    key: str
    snapshots: list[SnapshotInfo] = field(default_factory=list)
    data: dict[int, dict] = field(default_factory=dict)  # snapshot_id -> {key: row}
    columns: dict[int, dict[str, str]] = field(default_factory=dict)


class MemoryLakehouse:
    def __init__(self, seed: int = 7) -> None:
        self._rng = random.Random(seed)
        self.tables: dict[str, _Table] = {}
        self.results: dict[str, list[dict]] = {}
        self.sql_runs: list[tuple[str, int]] = []  # (sql, snapshot_id) đã chạy, để test kiểm tra
        self._duck_cache: dict = {}

    # ---- thao tác của "pipeline" (không thuộc giao diện LakehouseAdapter) ------------------
    def _new_id(self) -> int:
        return self._rng.randrange(10**17, 9 * 10**18)

    def create_table(self, table: str, columns: dict[str, str], key: str = "order_id") -> int:
        t = _Table(key=key)
        self.tables[table] = t
        sid = self._new_id()
        t.snapshots.append(SnapshotInfo(sid, None, datetime.now(UTC)))
        t.data[sid] = {}
        t.columns[sid] = dict(columns)
        return sid

    def commit(
        self,
        table: str,
        upserts: list[dict] = (),
        deletes: list = (),
        columns: dict[str, str] | None = None,
    ) -> int:
        t = self.tables[table]
        parent = t.snapshots[-1].id
        rows = {k: dict(v) for k, v in t.data[parent].items()}
        for r in upserts:
            rows[r[t.key]] = dict(r)
        for k in deletes:
            rows.pop(k, None)
        sid = self._new_id()
        t.snapshots.append(SnapshotInfo(sid, parent, datetime.now(UTC)))
        t.data[sid] = rows
        t.columns[sid] = dict(columns or t.columns[parent])
        return sid

    def rows_at(self, table: str, snapshot_id: int) -> list[dict]:
        return list(self.tables[table].data[snapshot_id].values())

    def latest(self, table: str) -> int:
        return self.tables[table].snapshots[-1].id

    def drop_all(self) -> None:
        self._duck_cache.clear()
        self.tables.clear()
        self.results.clear()

    # ---- LakehouseAdapter -----------------------------------------------------------------
    def list_snapshots(self, table: str) -> list[SnapshotInfo]:
        t = self.tables.get(table)
        return list(t.snapshots) if t else []

    def changed_rows(self, table: str, prev_id: int, curr_id: int) -> list[dict]:
        t = self.tables[table]
        prev = t.data[prev_id] if prev_id is not None else {}
        out = []
        for k, row in t.data[curr_id].items():
            if prev.get(k) != row:
                out.append(dict(row))
        return out

    def deleted_keys(self, table: str, prev_id: int, curr_id: int, key: str = "order_id") -> list:
        t = self.tables[table]
        return [k for k in t.data[prev_id] if k not in t.data[curr_id]]

    def table_columns(self, table: str, snapshot_id: int) -> dict[str, str]:
        return dict(self.tables[table].columns[snapshot_id])

    def _duck(self, table: str, snapshot_id: int):
        """Kết nối DuckDB đã nạp bản sao bảng tại snapshot. Snapshot bất biến nên cache được."""
        key = (table, snapshot_id)
        con = self._duck_cache.get(key)
        if con is not None:
            return con
        t = self.tables[table]
        cols = t.columns[snapshot_id]
        name = table.split(".")[-1]
        con = duckdb.connect()
        col_sql = ", ".join(f'"{c}" {_DUCK_TYPES.get(ty.upper(), ty)}' for c, ty in cols.items())
        con.execute(f'CREATE TABLE "{name}" ({col_sql})')
        rows = list(t.data[snapshot_id].values())
        if rows:
            # Nạp bảng một câu INSERT ... VALUES dạng chuỗi: DuckDB chuyển tham số list Python rất
            # chậm (~0,1 giây/800 giá trị), còn phân tích một câu SQL vài trăm KB thì gần như tức thì.
            types = [_DUCK_TYPES.get(ty.upper(), ty) for ty in cols.values()]
            values = ",".join(
                "(" + ",".join(_lit(r.get(c), ty) for c, ty in zip(cols, types, strict=True)) + ")"
                for r in rows
            )
            con.execute(f'INSERT INTO "{name}" VALUES {values}')
        if len(self._duck_cache) > 32:
            self._duck_cache.pop(next(iter(self._duck_cache))).close()
        self._duck_cache[key] = con
        return con

    def run_sql_at(self, sql: str, table: str, snapshot_id: int) -> list[dict]:
        self.sql_runs.append((sql, snapshot_id))
        con = self._duck(table, snapshot_id)
        duck_sql = sqlglot.transpile(sql, read="trino", write="duckdb")[0]
        cur = con.execute(duck_sql)
        names = [d[0] for d in cur.description]
        return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]

    def write_report_result(self, report_id: str, rows: list[dict]) -> None:
        self.results[report_id] = [dict(r) for r in rows]

    def read_report_result(self, report_id: str) -> list[dict]:
        return [dict(r) for r in self.results.get(report_id, [])]
