"""LakehouseAdapter gia trong bo nho, dung cho test va benchmark (khong can Docker).

Mo phong dung hanh vi da xac minh cua Iceberg o giai doan 0:
- moi commit sinh MOT snapshot co parent_id; snapshot_id la so lon ngau nhien, KHONG tang deu;
- tao bang sinh mot snapshot rong (nhu Trino CREATE TABLE);
- changed_rows tra anh sau cua dong moi/bi doi (nhu EXCEPT giua hai phien ban).
SQL bao cao (dialect Trino) duoc dich sang DuckDB bang sqlglot va chay tren ban sao tai snapshot.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import UTC, datetime

import duckdb
import sqlglot

from contractgate.core.model import SnapshotInfo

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
        self.sql_runs: list[tuple[str, int]] = []  # (sql, snapshot_id) da chay, de test kiem tra

    # ---- thao tac cua "pipeline" (khong thuoc giao dien LakehouseAdapter) ------------------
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

    def table_columns(self, table: str, snapshot_id: int) -> dict[str, str]:
        return dict(self.tables[table].columns[snapshot_id])

    def run_sql_at(self, sql: str, table: str, snapshot_id: int) -> list[dict]:
        self.sql_runs.append((sql, snapshot_id))
        t = self.tables[table]
        cols = t.columns[snapshot_id]
        name = table.split(".")[-1]
        con = duckdb.connect()
        try:
            col_sql = ", ".join(
                f'"{c}" {_DUCK_TYPES.get(ty.upper(), ty)}' for c, ty in cols.items()
            )
            con.execute(f'CREATE TABLE "{name}" ({col_sql})')
            rows = list(t.data[snapshot_id].values())
            if rows:
                placeholders = ", ".join("?" for _ in cols)
                con.executemany(
                    f'INSERT INTO "{name}" VALUES ({placeholders})',
                    [[r.get(c) for c in cols] for r in rows],
                )
            duck_sql = sqlglot.transpile(sql, read="trino", write="duckdb")[0]
            cur = con.execute(duck_sql)
            names = [d[0] for d in cur.description]
            return [dict(zip(names, r, strict=False)) for r in cur.fetchall()]
        finally:
            con.close()

    def write_report_result(self, report_id: str, rows: list[dict]) -> None:
        self.results[report_id] = [dict(r) for r in rows]
