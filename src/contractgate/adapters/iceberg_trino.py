"""LakehouseAdapter cho Iceberg qua Trino (cu phap da xac minh o giai doan 0, xem NOTES.md).

- list_snapshots: bang metadata "$snapshots", di nguoc parent_id tu snapshot hien tai.
- changed_rows:   EXCEPT giua hai phien ban (table_changes cua Trino khong ho tro snapshot co delete).
- run_sql_at:     CTE trung ten `orders` boc FOR VERSION AS OF.
- write_report_result: CREATE OR REPLACE TABLE iceberg.bao_cao.<report_id> (mot commit, nguyen tu).
- protect/release_snapshot: tag Iceberg (PyIceberg) giu snapshot dang ghim khoi expire.
"""

from __future__ import annotations

import os
import re
import threading
from datetime import date, datetime
from decimal import Decimal

import trino

from contractgate.core.model import SnapshotInfo

TRINO_HOST = os.environ.get("CG_TRINO_HOST", "localhost")
TRINO_PORT = int(os.environ.get("CG_TRINO_PORT", "8080"))
CATALOG = "iceberg"
REPORT_SCHEMA = "bao_cao"
_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")


def _split(table: str) -> tuple[str, str]:
    schema, name = table.split(".")[-2:]
    return schema, name


def _sql_literal(v, typ: str) -> str:
    if v is None:
        return f"CAST(NULL AS {typ})"
    t = typ.lower()
    if t == "boolean":
        return "TRUE" if v else "FALSE"
    if t in ("bigint", "integer", "smallint", "tinyint"):
        return f"CAST({int(v)} AS {typ})"
    if t in ("double", "real") or t.startswith("decimal"):
        return f"CAST({float(v)!r} AS DOUBLE)" if t != "real" else f"CAST({float(v)!r} AS REAL)"
    if t == "date":
        return f"DATE '{v.isoformat() if isinstance(v, date) else v}'"
    if t.startswith("timestamp"):
        s = v.isoformat(sep=" ") if isinstance(v, datetime) else str(v)
        return f"CAST(TIMESTAMP '{s}' AS TIMESTAMP(6))"
    s = str(v).replace("'", "''")
    return f"CAST('{s}' AS VARCHAR)"


def _infer_type(values: list) -> str:
    for v in values:
        if v is None:
            continue
        if isinstance(v, bool):
            return "boolean"
        if isinstance(v, int):
            return "bigint"
        if isinstance(v, (float, Decimal)):
            return "double"
        if isinstance(v, datetime):
            return "timestamp(6)"
        if isinstance(v, date):
            return "date"
        return "varchar"
    return "varchar"


def _normalize_type(t: str) -> str:
    t = t.lower()
    if t.startswith("decimal"):
        return "double"
    if t.startswith("varchar") or t.startswith("char"):
        return "varchar"
    if t.startswith("timestamp"):
        return "timestamp(6)"
    return t


class IcebergTrinoAdapter:
    def __init__(
        self, host: str = TRINO_HOST, port: int = TRINO_PORT, user: str = "contractgate"
    ) -> None:
        self.host, self.port, self.user = host, port, user
        self._types: dict[tuple[str, ...], list[str]] = {}
        self._local = threading.local()
        self._catalog = None

    # ---- tien ich ----------------------------------------------------------------------------
    def _conn(self):
        c = getattr(self._local, "conn", None)
        if c is None:
            c = trino.dbapi.connect(host=self.host, port=self.port, user=self.user, catalog=CATALOG)
            self._local.conn = c
        return c

    def query(self, sql: str) -> tuple[list[str], list[str], list[tuple]]:
        cur = self._conn().cursor()
        cur.execute(sql)
        rows = cur.fetchall()
        desc = cur.description or []
        return [d[0] for d in desc], [str(d[1]) for d in desc], [tuple(r) for r in rows]

    def execute(self, sql: str) -> None:
        cur = self._conn().cursor()
        cur.execute(sql)
        cur.fetchall()

    def _fq(self, table: str) -> str:
        schema, name = _split(table)
        return f"{CATALOG}.{schema}.{name}"

    def table_exists(self, table: str) -> bool:
        schema, name = _split(table)
        _, _, rows = self.query(
            f"SELECT 1 FROM {CATALOG}.information_schema.tables "
            f"WHERE table_schema = '{schema}' AND table_name = '{name}'"
        )
        return bool(rows)

    # ---- LakehouseAdapter --------------------------------------------------------------------
    def list_snapshots(self, table: str) -> list[SnapshotInfo]:
        if not self.table_exists(table):
            return []
        schema, name = _split(table)
        _, _, rows = self.query(
            f'SELECT snapshot_id, parent_id, committed_at FROM {CATALOG}.{schema}."{name}$snapshots"'
        )
        _, _, cur = self.query(
            f"SELECT snapshot_id FROM {CATALOG}.{schema}.\"{name}$refs\" WHERE name = 'main'"
        )
        by_id = {r[0]: SnapshotInfo(r[0], r[1], r[2]) for r in rows}
        if not by_id:
            return []
        head = cur[0][0] if cur else max(by_id.values(), key=lambda s: s.committed_at).id
        chain: list[SnapshotInfo] = []
        sid = head
        # Di nguoc cha tu snapshot hien tai: chi cac to tien cua nhanh main, dung thu tu cha -> con.
        while sid is not None and sid in by_id:
            chain.append(by_id[sid])
            sid = by_id[sid].parent_id
        chain.reverse()
        return chain

    def changed_rows(self, table: str, prev_id: int | None, curr_id: int) -> list[dict]:
        fq = self._fq(table)
        if prev_id is None:
            sql = f"SELECT * FROM {fq} FOR VERSION AS OF {int(curr_id)}"
        else:
            sql = (
                f"SELECT * FROM {fq} FOR VERSION AS OF {int(curr_id)} "
                f"EXCEPT SELECT * FROM {fq} FOR VERSION AS OF {int(prev_id)}"
            )
        names, _, rows = self.query(sql)
        return [dict(zip(names, r, strict=True)) for r in rows]

    def deleted_keys(self, table: str, prev_id: int, curr_id: int, key: str = "order_id") -> list:
        fq = self._fq(table)
        _, _, rows = self.query(
            f"SELECT {key} FROM {fq} FOR VERSION AS OF {int(prev_id)} "
            f"EXCEPT SELECT {key} FROM {fq} FOR VERSION AS OF {int(curr_id)}"
        )
        return [r[0] for r in rows]

    def wrap_sql(self, sql: str, table: str, snapshot_id: int) -> str:
        """CTE trung ten bang che bang goc; SQL bao cao giu nguyen (muc 7)."""
        _, name = _split(table)
        cte = f"{name} AS (SELECT * FROM {self._fq(table)} FOR VERSION AS OF {int(snapshot_id)})"
        m = re.match(r"^\s*WITH\s+", sql, flags=re.IGNORECASE)
        if m:
            return f"WITH {cte}, " + sql[m.end() :]
        return f"WITH {cte}\n{sql}"

    def run_sql_at(self, sql: str, table: str, snapshot_id: int) -> list[dict]:
        names, types, rows = self.query(self.wrap_sql(sql, table, snapshot_id))
        self._types[tuple(names)] = [_normalize_type(t) for t in types]
        return [dict(zip(names, r, strict=True)) for r in rows]

    def table_columns(self, table: str, snapshot_id: int) -> dict[str, str]:
        names, types, _ = self.query(
            f"SELECT * FROM {self._fq(table)} FOR VERSION AS OF {int(snapshot_id)} LIMIT 0"
        )
        return {n: _normalize_type(t) for n, t in zip(names, types, strict=True)}

    def write_report_result(self, report_id: str, rows: list[dict]) -> None:
        if not _IDENT.match(report_id):
            raise ValueError(f"report_id không hợp lệ: {report_id}")
        self.execute(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{REPORT_SCHEMA}")
        target = f"{CATALOG}.{REPORT_SCHEMA}.{report_id}"
        if not rows:
            raise ValueError("write_report_result cần ít nhất một dòng (kèm cột _snapshot_id)")
        names = list(rows[0].keys())
        known = self._types.get(tuple(n for n in names if not n.startswith("_")))
        types = []
        data_names = [n for n in names if not n.startswith("_")]
        for n in names:
            if known and n in data_names:
                types.append(known[data_names.index(n)])
            else:
                types.append(_infer_type([r.get(n) for r in rows]))
        values = ",\n  ".join(
            "("
            + ", ".join(_sql_literal(r.get(n), t) for n, t in zip(names, types, strict=True))
            + ")"
            for r in rows
        )
        cols = ", ".join(f'"{n}"' for n in names)
        self.execute(
            f"CREATE OR REPLACE TABLE {target} AS SELECT * FROM (VALUES\n  {values}\n) AS t({cols})"
        )

    def read_report_result(self, report_id: str) -> list[dict]:
        if not self.table_exists(f"{REPORT_SCHEMA}.{report_id}"):
            return []
        names, _, rows = self.query(f"SELECT * FROM {CATALOG}.{REPORT_SCHEMA}.{report_id}")
        return [dict(zip(names, r, strict=True)) for r in rows]

    def drop_report_tables(self) -> None:
        self.execute(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{REPORT_SCHEMA}")
        _, _, rows = self.query(
            f"SELECT table_name FROM {CATALOG}.information_schema.tables WHERE table_schema = '{REPORT_SCHEMA}'"
        )
        for (t,) in rows:
            self.execute(f"DROP TABLE IF EXISTS {CATALOG}.{REPORT_SCHEMA}.{t}")

    # ---- bao ve snapshot dang ghim (giai doan 0, viec 6) ----------------------------------
    def _iceberg_catalog(self):
        if self._catalog is None:
            from pyiceberg.catalog import load_catalog

            self._catalog = load_catalog(
                "rest",
                type="rest",
                uri=os.environ.get("CG_ICEBERG_REST", "http://localhost:8181"),
                **{
                    "s3.endpoint": os.environ.get("CG_S3_ENDPOINT", "http://localhost:9000"),
                    "s3.access-key-id": os.environ.get("CG_S3_KEY", "minioadmin"),
                    "s3.secret-access-key": os.environ.get("CG_S3_SECRET", "minioadmin"),
                    "s3.region": "us-east-1",
                    "s3.path-style-access": "true",
                },
            )
        return self._catalog

    def protect_snapshot(self, table: str, snapshot_id: int) -> None:
        schema, name = _split(table)
        tbl = self._iceberg_catalog().load_table(f"{schema}.{name}")
        tag = f"cg_pin_{snapshot_id}"
        if tag not in tbl.metadata.refs:
            tbl.manage_snapshots().create_tag(snapshot_id=snapshot_id, tag_name=tag).commit()

    def release_snapshot(self, table: str, snapshot_id: int) -> None:
        schema, name = _split(table)
        tbl = self._iceberg_catalog().load_table(f"{schema}.{name}")
        tag = f"cg_pin_{snapshot_id}"
        if tag in tbl.metadata.refs:
            tbl.manage_snapshots().remove_tag(tag).commit()

    def protected_snapshots(self, table: str) -> list[int]:
        if not self.table_exists(table):
            return []
        schema, name = _split(table)
        _, _, rows = self.query(
            f"SELECT snapshot_id FROM {CATALOG}.{schema}.\"{name}$refs\" WHERE type = 'TAG' AND name LIKE 'cg_pin_%'"
        )
        return [r[0] for r in rows]
