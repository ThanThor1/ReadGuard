"""Dữ liệu benchmark trên DuckDB trong bộ nhớ (mục 13).

- TpchLab: TPC-H SF 0,1 nạp "kiểu CDC" theo o_orderdate thành các lô (mỗi tháng một lô). Snapshot tại
  lô b = mọi lô <= b. Drift chỉ chạm các đơn của lô b (tỉ lệ f đơn, chọn theo hash cố định theo seed),
  tiêm bằng VIEW (CASE ... END) nên không chép dữ liệu.
- StructLab: 50 CSDL ngẫu nhiên nhỏ (lấy mẫu dòng thật của TPC-H SF 0,01, nối lại khóa ngoại), mỗi
  đơn có cờ `_new`; dùng để trả lời "drift CÓ THỂ đổi kết quả báo cáo không" (đáp án cấu trúc).
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import duckdb

TABLES = ("lineitem", "orders", "customer", "part", "supplier", "partsupp", "nation", "region")
NEW_TOKEN = "GIA_TRI_MOI"


@dataclass(frozen=True)
class DriftSpec:
    kind: str  # unit_change | new_value | null_spike | valid_change
    columns: tuple[tuple[str, str], ...]  # (bảng, cột)
    k: float | None = None
    fraction: float = 1.0

    @property
    def name(self) -> str:
        cols = "+".join(c for _, c in self.columns)
        k = f"_k{int(self.k)}" if self.k else ""
        return f"{self.kind}{k}_{cols}_f{int(self.fraction * 100)}"

    def signature(self) -> tuple:
        """Đáp án cấu trúc không phụ thuộc tỉ lệ f."""
        return (self.kind, self.columns, self.k)


def _drift_expr(spec: DriftSpec, table: str, col: str, cond: str, seed: int) -> str | None:
    if (table, col) not in spec.columns:
        return None
    if spec.kind == "unit_change":
        new = f"{col} * {spec.k}"
    elif spec.kind == "valid_change":
        # Tăng giá THẬT 5-20% (cả âm): không phải drift, báo cáo phải cập nhật bình thường.
        new = f"{col} * (1.05 + (hash({_key(table)}, {seed}, 7) % 151) / 1000.0)"
    elif spec.kind == "new_value":
        new = f"'{NEW_TOKEN}'"
    elif spec.kind == "null_spike":
        new = "NULL"
    else:  # pragma: no cover
        raise ValueError(spec.kind)
    return f"CASE WHEN {cond} THEN {new} ELSE {col} END AS {col}"


def _key(table: str) -> str:
    return "l_orderkey" if table == "lineitem" else "o_orderkey"


class _ViewMixin:
    con: duckdb.DuckDBPyConnection
    _cols: dict[str, list[str]]

    def run(self, schema: str, sql: str) -> list[dict]:
        self.con.execute(f"SET search_path = '{schema}'")
        cur = self.con.execute(sql)
        names = [d[0] for d in cur.description]
        return to_float([dict(zip(names, r, strict=True)) for r in cur.fetchall()])

    def columns(self, table: str) -> list[str]:
        return self._cols[table]


class TpchLab(_ViewMixin):
    def __init__(self, sf: float = 0.1) -> None:
        self.con = duckdb.connect()
        self.con.execute("INSTALL tpch; LOAD tpch")
        self.con.execute(f"CALL dbgen(sf={sf})")
        for t in TABLES:
            self.con.execute(f"ALTER TABLE {t} RENAME TO raw_{t}")
        # Lô = tháng của o_orderdate; _h = hash của đơn (chọn đơn bị drift theo seed).
        self.con.execute(
            "CREATE TABLE base_orders AS SELECT *, "
            "(year(o_orderdate) - 1992) * 12 + month(o_orderdate) - 1 AS _batch, hash(o_orderkey) AS _h "
            "FROM raw_orders"
        )
        self.con.execute(
            "CREATE TABLE base_lineitem AS SELECT l.*, o._batch, o._h FROM raw_lineitem l "
            "JOIN base_orders o ON l.l_orderkey = o.o_orderkey"
        )
        self.n_batches = self.con.execute("SELECT MAX(_batch) + 1 FROM base_orders").fetchone()[0]
        self._cols = {
            t: [r[0] for r in self.con.execute(f"DESCRIBE raw_{t}").fetchall()] for t in TABLES
        }
        self.queries = self.con.execute("SELECT query_nr, query FROM tpch_queries()").fetchall()

    def tpch_queries(self) -> list[tuple[int, str]]:
        return list(self.queries)

    def _select(self, table: str, where: str, spec: DriftSpec | None, b: int, seed: int) -> str:
        cond = f"_batch = {b} AND hash(_h, {seed}) % 1000 < {round((spec.fraction if spec else 0) * 1000)}"
        repl = []
        if spec is not None:
            for col in self._cols[table]:
                e = _drift_expr(spec, table, col, cond, seed)
                if e:
                    repl.append(e)
        rep = f" REPLACE ({', '.join(repl)})" if repl else ""
        return f"SELECT * EXCLUDE (_batch, _h){rep} FROM main.base_{table} WHERE {where}"

    def make_snapshot(
        self,
        schema: str,
        upto: int,
        spec: DriftSpec | None = None,
        b: int | None = None,
        seed: int = 0,
        exclude: dict[str, str] | None = None,
    ) -> None:
        """Schema `schema` = snapshot sau lô `upto`; spec: drift tiêm vào lô b; exclude: loại dòng vi phạm (B2)."""
        self.con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
        for t in TABLES:
            if t in ("lineitem", "orders"):
                sel = self._select(t, f"_batch <= {upto}", spec, b if b is not None else upto, seed)
                if exclude and exclude.get(t):
                    sel = f"SELECT * FROM ({sel}) WHERE NOT ({exclude[t]})"
            else:
                sel = f"SELECT * FROM main.raw_{t}"
            self.con.execute(f"CREATE OR REPLACE VIEW {schema}.{t} AS {sel}")

    def batch_rows(self, table: str, b: int, spec: DriftSpec | None, seed: int) -> list[dict]:
        """Dòng của lô b (ảnh sau, sau drift) - đầu vào của bộ phát hiện drift."""
        cur = self.con.execute(self._select(table, f"_batch = {b}", spec, b, seed))
        names = [d[0] for d in cur.description]
        return to_float([dict(zip(names, r, strict=True)) for r in cur.fetchall()])


class StructLab(_ViewMixin):
    """CSDL ngẫu nhiên nhỏ cho đáp án cấu trúc."""

    def __init__(self, n_db: int = 50, seed: int = 13, n_orders: int = 80) -> None:
        self.n_db = n_db
        self.con = duckdb.connect()
        self.con.execute("INSTALL tpch; LOAD tpch")
        src = duckdb.connect()
        src.execute("INSTALL tpch; LOAD tpch")
        src.execute("CALL dbgen(sf=0.01)")
        self._cols = {t: [r[0] for r in src.execute(f"DESCRIBE {t}").fetchall()] for t in TABLES}
        pool = {
            t: src.execute(f"SELECT * FROM {t} USING SAMPLE 400 ROWS (reservoir, 1)").fetchall()
            for t in ("customer", "part", "supplier", "orders")
        }
        nation = src.execute("SELECT * FROM nation").fetchall()
        region = src.execute("SELECT * FROM region").fetchall()
        orders_lines = {}
        okeys = [o[0] for o in pool["orders"]]
        for row in src.execute(
            f"SELECT * FROM lineitem WHERE l_orderkey IN ({', '.join(map(str, okeys))})"
        ).fetchall():
            orders_lines.setdefault(row[0], []).append(row)
        ps_cost = [
            r[0]
            for r in src.execute(
                "SELECT ps_supplycost FROM partsupp USING SAMPLE 500 ROWS"
            ).fetchall()
        ]
        src.close()
        rng = random.Random(seed)
        C = {t: {c: i for i, c in enumerate(self._cols[t])} for t in TABLES}
        for i in range(n_db):
            parts = rng.sample(pool["part"], 12)
            supps = rng.sample(pool["supplier"], 5)
            custs = rng.sample(pool["customer"], 12)
            orders = rng.sample(pool["orders"], n_orders)
            pk = [p[0] for p in parts]
            sk = [s[0] for s in supps]
            ck = [c[0] for c in custs]
            o_rows, l_rows = [], []
            for o in orders:
                o = list(o)
                o[C["orders"]["o_custkey"]] = rng.choice(ck)
                new = rng.random() < 0.5
                o_rows.append((*o, new))
                for li in orders_lines.get(o[0], [])[:4]:
                    li = list(li)
                    li[C["lineitem"]["l_partkey"]] = rng.choice(pk)
                    li[C["lineitem"]["l_suppkey"]] = rng.choice(sk)
                    l_rows.append((*li, new))
            ps_rows = [
                (p, s, rng.randint(1, 9999), rng.choice(ps_cost), "ngau nhien")
                for p in pk
                for s in sk
            ]
            sch = f"r{i}"
            self.con.execute(f"CREATE SCHEMA {sch}")
            data = {
                "lineitem": l_rows,
                "orders": o_rows,
                "customer": custs,
                "part": parts,
                "supplier": supps,
                "partsupp": ps_rows,
                "nation": nation,
                "region": region,
            }
            for t, rows in data.items():
                extra = ", _new BOOLEAN" if t in ("lineitem", "orders") else ""
                types = src_types(self._cols[t])
                cols_sql = ", ".join(f"{c} {types[c]}" for c in self._cols[t]) + extra
                self.con.execute(f"CREATE TABLE {sch}.{t} ({cols_sql})")
                if rows:
                    vals = ",".join("(" + ",".join(_lit(v) for v in r) + ")" for r in rows)
                    self.con.execute(f"INSERT INTO {sch}.{t} VALUES {vals}")

    def make_views(self, i: int, schema: str, spec: DriftSpec | None) -> None:
        self.con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
        for t in TABLES:
            base = f"r{i}.{t}"
            if t in ("lineitem", "orders"):
                repl = []
                if spec is not None:
                    for col in self._cols[t]:
                        e = _drift_expr(spec, t, col, "_new", 0)
                        if e:
                            repl.append(e)
                rep = f" REPLACE ({', '.join(repl)})" if repl else ""
                sel = f"SELECT * EXCLUDE (_new){rep} FROM {base}"
            else:
                sel = f"SELECT * FROM {base}"
            self.con.execute(f"CREATE OR REPLACE VIEW {schema}.{t} AS {sel}")


def _lit(v) -> str:
    # executemany của DuckDB chậm (~30 giây cho 50 CSDL); một câu VALUES dạng chuỗi gần như tức thì.
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float, Decimal)):
        return str(v)
    if isinstance(v, date):
        return f"DATE '{v.isoformat()}'"
    return "'" + str(v).replace("'", "''") + "'"


def to_float(rows: list[dict]) -> list[dict]:
    return [{k: (float(v) if isinstance(v, Decimal) else v) for k, v in r.items()} for r in rows]


def src_types(cols: list[str]) -> dict[str, str]:
    """Kiểu cột TPC-H theo tên (ổn định, không phụ thuộc phiên bản dbgen)."""
    out = {}
    for c in cols:
        if c.endswith(("key", "_linenumber")) or c in ("p_size", "ps_availqty", "o_shippriority"):
            out[c] = "BIGINT"
        elif c.endswith(("date",)):
            out[c] = "DATE"
        elif c in (
            "l_quantity",
            "l_extendedprice",
            "l_discount",
            "l_tax",
            "o_totalprice",
            "c_acctbal",
            "s_acctbal",
            "p_retailprice",
            "ps_supplycost",
        ):
            out[c] = "DECIMAL(15,2)"
        else:
            out[c] = "VARCHAR"
    return out
