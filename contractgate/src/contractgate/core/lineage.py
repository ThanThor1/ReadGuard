"""Phan tich cau SQL bao cao bang sqlglot: lineage cap cot (muc 8.2).

Module nay chi tra loi cau hoi "cot nao duoc dung o dau, trong cau truc nao". Viec gan tac dong
va ra ket luan nam o `rules.py`.

Pham vi duoc ho tro day du (co luat): mot khoi SELECT tren cac bang goc, co the JOIN, WHERE,
GROUP BY (ke ca so thu tu), HAVING, ORDER BY, LIMIT. Moi cau truc khac (UNION, CTE, bang dan
xuat, subquery, window) duoc danh dau de luat G2 tra "Khong chac" neu no cham cot bi drift.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

DIALECT = "trino"

# Cac nut co nghia "mot vi tu so sanh gia tri" - vi tri ma gia tri quyet dinh dong nao duoc giu.
PREDICATES = (
    exp.EQ,
    exp.NEQ,
    exp.GT,
    exp.GTE,
    exp.LT,
    exp.LTE,
    exp.Between,
    exp.In,
    exp.Like,
    exp.ILike,
    exp.Is,
    exp.NullSafeEQ,
    exp.NullSafeNEQ,
)

# Cau truc chua co luat (G2): dung cot bi drift ben trong la "Khong chac".
NESTED_SCOPES = (exp.Subquery, exp.Select, exp.Exists, exp.Union, exp.Intersect, exp.Except)


class SqlError(Exception):
    pass


def to_sql(e: exp.Expression) -> str:
    return e.sql(dialect=DIALECT)


@dataclass
class Output:
    name: str
    expr: exp.Expression | None  # None khi la `*`
    is_star: bool = False


@dataclass
class QueryModel:
    sql: str
    ast: exp.Expression
    select: exp.Select | None  # None neu goc khong phai mot SELECT don
    sources: dict[str, str] = field(default_factory=dict)  # bi danh/ten -> ten bang goc
    outputs: list[Output] = field(default_factory=list)
    where: exp.Expression | None = None
    group_by: list[exp.Expression] = field(default_factory=list)
    having: exp.Expression | None = None
    order_by: list[exp.Expression] = field(default_factory=list)
    has_limit: bool = False
    join_conditions: list[exp.Expression] = field(default_factory=list)
    # Ly do cau truc o cap cao nhat chua co luat (UNION, CTE, bang dan xuat...).
    unsupported: list[str] = field(default_factory=list)

    def tables(self) -> set[str]:
        """Moi bang goc duoc doc o bat ky dau trong cau (ke ca subquery)."""
        return {t.name.lower() for t in self.ast.find_all(exp.Table) if t.name}


def parse(sql: str) -> QueryModel:
    try:
        ast = sqlglot.parse_one(sql, read=DIALECT)
    except ParseError as e:
        raise SqlError(str(e).splitlines()[0]) from e
    if ast is None:
        raise SqlError("Câu SQL rỗng")

    model = QueryModel(sql=sql, ast=ast, select=None)
    if not isinstance(ast, exp.Select):
        model.unsupported.append(f"câu lệnh dạng {type(ast).__name__.upper()}")
        return model
    sel = ast
    model.select = sel
    if sel.args.get("with_") or sel.args.get("with"):
        model.unsupported.append("CTE (WITH)")

    from_ = sel.args.get("from_") or sel.args.get("from")
    source_nodes = []
    if from_ is not None:
        source_nodes.append(from_.this)
    for j in sel.args.get("joins") or []:
        source_nodes.append(j.this)
        if j.args.get("on") is not None:
            model.join_conditions.append(j.args["on"])
        if j.args.get("using"):
            model.unsupported.append("JOIN ... USING")
    for src in source_nodes:
        if isinstance(src, exp.Table):
            alias = src.alias_or_name.lower()
            model.sources[alias] = src.name.lower()
        else:
            model.unsupported.append(f"nguồn dữ liệu dạng {type(src).__name__} (bảng dẫn xuất)")

    for item in sel.expressions:
        if isinstance(item, exp.Star):
            model.outputs.append(Output(name="*", expr=None, is_star=True))
            continue
        if isinstance(item, exp.Column) and isinstance(item.this, exp.Star):
            model.outputs.append(Output(name=to_sql(item), expr=None, is_star=True))
            continue
        expr = item.this if isinstance(item, exp.Alias) else item
        # Cot khong co bi danh: dung chinh bieu thuc lam ten de trace doc duoc.
        name = (
            item.alias
            if isinstance(item, exp.Alias)
            else (item.name if isinstance(item, exp.Column) else to_sql(item))
        )
        model.outputs.append(Output(name=name, expr=expr))

    model.where = sel.args["where"].this if sel.args.get("where") else None
    model.having = sel.args["having"].this if sel.args.get("having") else None
    model.has_limit = sel.args.get("limit") is not None or sel.args.get("fetch") is not None
    if sel.args.get("group"):
        model.group_by = [_resolve_output_ref(model, g) for g in sel.args["group"].expressions]
    if sel.args.get("order"):
        model.order_by = [
            _resolve_output_ref(model, o.this if isinstance(o, exp.Ordered) else o)
            for o in sel.args["order"].expressions
        ]

    # JOIN kieu dau phay: dieu kien noi nam trong WHERE (cot = cot cua hai bang khac nhau).
    if model.where is not None and len(model.sources) > 1:
        for eq in model.where.find_all(exp.EQ):
            left, right = eq.this, eq.expression
            if (
                isinstance(left, exp.Column)
                and isinstance(right, exp.Column)
                and (left.table or "").lower() != (right.table or "").lower()
            ):
                model.join_conditions.append(eq)
    return model


def _resolve_output_ref(model: QueryModel, e: exp.Expression) -> exp.Expression:
    """GROUP BY 1 / ORDER BY bi_danh -> bieu thuc that cua cot dau ra tuong ung."""
    if isinstance(e, exp.Literal) and e.is_int:
        idx = int(e.this) - 1
        if 0 <= idx < len(model.outputs) and model.outputs[idx].expr is not None:
            return model.outputs[idx].expr
        return e
    if isinstance(e, exp.Column) and not e.table:
        for out in model.outputs:
            if (
                out.expr is not None
                and out.name.lower() == e.name.lower()
                and not (
                    isinstance(out.expr, exp.Column) and out.expr.name.lower() == e.name.lower()
                )
            ):
                return out.expr
    return e


def _alias_map(ast: exp.Expression) -> dict[str, set[str]]:
    """Bi danh -> cac ten bang goc ma no co the tro toi, gom moi scope trong cau."""
    m: dict[str, set[str]] = {}
    for t in ast.find_all(exp.Table):
        if t.name:
            m.setdefault(t.alias_or_name.lower(), set()).add(t.name.lower())
    return m


@dataclass
class DriftTarget:
    """Cac cap (bang, cot) dang bi drift ma ta can do anh huong.

    Thuong chi mot bang; nhieu bang khi ca nhom cot tien cua cac bang nap cung lo (vd lineitem va
    orders cua TPC-H) cung bi nhan k trong mot snapshot.
    """

    pairs: frozenset[tuple[str, str]]

    @classmethod
    def of(cls, table: str, columns) -> DriftTarget:
        t = table.split(".")[-1].lower()
        return cls(pairs=frozenset((t, c.lower()) for c in columns))

    @classmethod
    def multi(cls, pairs) -> DriftTarget:
        return cls(pairs=frozenset((t.split(".")[-1].lower(), c.lower()) for t, c in pairs))

    @property
    def tables(self) -> frozenset[str]:
        return frozenset(t for t, _ in self.pairs)

    @property
    def columns(self) -> frozenset[str]:
        return frozenset(c for _, c in self.pairs)


def is_drifted_column(col: exp.Column, target: DriftTarget, aliases: dict[str, set[str]]) -> bool:
    name = col.name.lower()
    owners = {t for t, c in target.pairs if c == name}
    if not owners:
        return False
    q = (col.table or "").lower()
    if not q:
        # Khong co ten bang: coi la cot cua bang bi drift neu bang do co mat trong cau.
        # (Lam the nay an toan: co the bao thua "Khong chac", khong bao gio bo sot.)
        return any(owners & tabs for tabs in aliases.values())
    tabs = aliases.get(q)
    if tabs is None:
        return q in owners
    return bool(owners & tabs)


def drifted_refs(model: QueryModel, target: DriftTarget) -> list[exp.Column]:
    aliases = _alias_map(model.ast)
    return [
        c
        for c in model.ast.find_all(exp.Column)
        if not isinstance(c.this, exp.Star) and is_drifted_column(c, target, aliases)
    ]


def star_reads_target(model: QueryModel, target: DriftTarget) -> bool:
    """`SELECT *` (ngoai COUNT(*)) tren bang bi drift cung la tham chieu toi cot bi drift."""
    if not (target.tables & model.tables()):
        return False
    for star in model.ast.find_all(exp.Star):
        if isinstance(star.parent, exp.Count):
            continue
        return True
    return False


def references(model: QueryModel, target: DriftTarget) -> set[str]:
    """Cac cot bi drift ma bao cao tham chieu, o bat ky menh de hay scope nao."""
    names = {c.name.lower() for c in drifted_refs(model, target)}
    if star_reads_target(model, target):
        names |= set(target.columns)
    return names


def subtree_references(e: exp.Expression, model: QueryModel, target: DriftTarget) -> bool:
    aliases = _alias_map(model.ast)
    for c in e.find_all(exp.Column):
        if not isinstance(c.this, exp.Star) and is_drifted_column(c, target, aliases):
            return True
    if target.tables & {t.name.lower() for t in e.find_all(exp.Table)}:
        for star in e.find_all(exp.Star):
            if not isinstance(star.parent, exp.Count):
                return True
    return False


@dataclass
class RefContext:
    """Vi tri cua mot tham chieu cot trong SELECT cap cao nhat."""

    column: exp.Column
    clause: str  # 'select' | 'where' | 'group' | 'having' | 'order' | 'join' | 'khac'
    nested: str | None  # ly do G2 neu nam trong subquery/window
    predicate: exp.Expression | None  # vi tu so sanh gan nhat chua cot
    aggregate: exp.Expression | None  # ham gop gan nhat chua cot
    clause_root: exp.Expression | None  # bieu thuc goc cua menh de chua cot


_CLAUSE_OF_ARG = {
    "expressions": "select",
    "where": "where",
    "group": "group",
    "having": "having",
    "order": "order",
    "joins": "join",
}


def context_of(col: exp.Column, model: QueryModel) -> RefContext:
    nested = None
    predicate = None
    aggregate = None
    node: exp.Expression = col
    clause = "khac"
    clause_root = None
    top = model.select
    while node.parent is not None:
        parent = node.parent
        if parent is top:
            clause = _CLAUSE_OF_ARG.get(node.arg_key, "khac")
            clause_root = node
            break
        if isinstance(parent, exp.Window) and nested is None:
            nested = "window function"
        if isinstance(parent, NESTED_SCOPES) and nested is None:
            nested = "subquery"
        if isinstance(parent, PREDICATES) and predicate is None:
            # `x IS NOT NULL` duoc sqlglot bieu dien la NOT(x IS NULL): lay ca cum de hien thi dung.
            predicate = parent.parent if isinstance(parent.parent, exp.Not) else parent
        if isinstance(parent, exp.AggFunc) and aggregate is None:
            aggregate = parent
        if isinstance(parent, exp.Join):
            clause = "join"
        node = parent
    # Bo lop bao (Alias, Where, Group...) de lay dung bieu thuc goc.
    if clause_root is not None and isinstance(clause_root, (exp.Alias, exp.Where, exp.Having)):
        clause_root = clause_root.this
    if clause == "khac" and top is None:
        nested = nested or "cấu trúc ngoài SELECT đơn"
    return RefContext(
        column=col,
        clause=clause,
        nested=nested,
        predicate=predicate,
        aggregate=aggregate,
        clause_root=clause_root,
    )
