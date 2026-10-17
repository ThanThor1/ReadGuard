"""Bo luat lan truyen tac dong (muc 8.2) - phan loi cua khoa luan.

Y tuong: drift chi cham cac dong cua lo moi, dong cu giu nguyen ("nguyen tac cap dong").
Ta gan cho moi nut bieu thuc mot TAC DONG, tinh tu la len goc, roi xet VI TRI bieu thuc duoc
dung (cot dau ra, bo loc, cach chia nhom) de ra ket luan Sai / Khong chac / Khong sai.

Tac dong:
    NONE      khong bi anh huong
    SCALED(k) gia tri bi nhan k tren tung dong (dong moi)
    PARTIAL   gia tri gop tu ca dong cu lan dong moi, khong con la "nhan k" deu
    CORRUPT   sai, khong biet sai bao nhieu
    UNKNOWN   khong co luat

Moi buoc lap luan duoc ghi lai thanh mot `Step(ma_luat, cau_tieng_viet)` de dung trace.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field

from sqlglot import exp

from contractgate.core import lineage
from contractgate.core.lineage import DriftTarget, QueryModel, SqlError, to_sql
from contractgate.core.model import (
    DriftLabel,
    DriftType,
    LabelGroup,
    ReportVerdict,
    Verdict,
    worst,
)

# --------------------------------------------------------------------------------------------
# Tac dong va cac buoc lap luan
# --------------------------------------------------------------------------------------------


class Kind(str, enum.Enum):
    NONE = "NONE"
    SCALED = "SCALED"
    PARTIAL = "PARTIAL"
    CORRUPT = "CORRUPT"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class Step:
    rule: str | None
    text: str


@dataclass(frozen=True)
class Impact:
    kind: Kind
    k: float | None = None
    steps: tuple[Step, ...] = ()
    # Bieu thuc khong chua cot nao (hang so): can cho U6 va U7.
    const: bool = False

    @property
    def affected(self) -> bool:
        return self.kind is not Kind.NONE

    def label(self) -> str:
        return f"SCALED({fmt_k(self.k)})" if self.kind is Kind.SCALED else self.kind.value


NONE = Impact(Kind.NONE)
CONST = Impact(Kind.NONE, const=True)


def fmt_k(k: float | None) -> str:
    if k is None:
        return "?"
    if k >= 1:
        return str(int(k)) if float(k).is_integer() else f"{k:g}"
    inv = 1 / k
    return f"1/{round(inv)}" if abs(inv - round(inv)) < 1e-9 else f"{k:g}"


def scale_words(k: float | None) -> str:
    if k is not None and k < 1:
        return f"chia {fmt_k(1 / k)}"
    return f"nhân {fmt_k(k)}"


def _merge_steps(*impacts: Impact, extra: Step | None = None) -> tuple[Step, ...]:
    out: list[Step] = []
    for imp in impacts:
        for s in imp.steps:
            if s not in out:
                out.append(s)
    if extra is not None and extra not in out:
        out.append(extra)
    return tuple(out)


def _dominant_bad(*impacts: Impact) -> Impact | None:
    """CORRUPT truoc, UNKNOWN sau: mot ve chac chan sai thi ca bieu thuc sai."""
    for kind in (Kind.CORRUPT, Kind.UNKNOWN):
        hits = [i for i in impacts if i.kind is kind]
        if hits:
            return Impact(kind, steps=_merge_steps(*impacts))
    return None


# --------------------------------------------------------------------------------------------
# Doi don vi (unit_change): dai so tac dong tren cay bieu thuc
# --------------------------------------------------------------------------------------------

NUMERIC_TYPES = {
    exp.DataType.Type.TINYINT,
    exp.DataType.Type.SMALLINT,
    exp.DataType.Type.INT,
    exp.DataType.Type.BIGINT,
    exp.DataType.Type.FLOAT,
    exp.DataType.Type.DOUBLE,
    exp.DataType.Type.DECIMAL,
}

SIMPLE_AGGS = (exp.Sum, exp.Avg, exp.Min, exp.Max)


@dataclass
class UnitPropagator:
    """Lan truyen SCALED(k) cho mot nhom cot cung bi nhan k (muc 8.2, 'nhieu nhan')."""

    model: QueryModel
    target: DriftTarget
    k: float
    aliases: dict[str, set[str]] = field(init=False)

    def __post_init__(self) -> None:
        self.aliases = lineage._alias_map(self.model.ast)

    # ---- diem vao ---------------------------------------------------------------------------
    def impact(self, e: exp.Expression, ctx: str) -> Impact:
        """ctx: 'select' | 'where' | 'having' | 'group' | 'order' - vi tri cua bieu thuc goc."""
        m = getattr(self, "_" + type(e).__name__, None)
        if m is not None:
            return m(e, ctx)
        if isinstance(e, lineage.PREDICATES):
            return self._predicate(e, ctx)
        if isinstance(e, (exp.Window,)):
            return self._opaque(e, ctx, "window function")
        if isinstance(e, lineage.NESTED_SCOPES):
            return self._opaque(e, ctx, "subquery")
        if isinstance(e, exp.AggFunc):
            return self._other_agg(e, ctx)
        if isinstance(e, exp.Binary):
            return self._generic(e, ctx, "phép toán")
        return self._generic(e, ctx, "hàm")

    # ---- la ---------------------------------------------------------------------------------
    def _Column(self, e: exp.Column, ctx: str) -> Impact:
        if isinstance(e.this, exp.Star):
            return NONE
        if lineage.is_drifted_column(e, self.target, self.aliases):
            # U1: cot c bi drift -> SCALED(k) tren cac dong moi.
            return Impact(
                Kind.SCALED,
                k=self.k,
                steps=(Step("U1", f"{e.name} của các đơn mới bị {scale_words(self.k)} (U1)"),),
            )
        return NONE

    def _Literal(self, e, ctx):
        return CONST

    def _Null(self, e, ctx):
        return CONST

    def _Boolean(self, e, ctx):
        return CONST

    def _Star(self, e, ctx):
        return NONE

    def _Paren(self, e, ctx):
        return self.impact(e.this, ctx)

    def _Neg(self, e, ctx):
        return self.impact(e.this, ctx)

    def _Abs(self, e, ctx):
        # |k*x| = k*|x| voi k > 0: giu tac dong nhu U6.
        return self.impact(e.this, ctx)

    def _Cast(self, e: exp.Cast, ctx: str) -> Impact:
        inner = self.impact(e.this, ctx)
        to = e.args.get("to")
        if not inner.affected or (to is not None and to.this in NUMERIC_TYPES):
            return inner
        return Impact(
            Kind.UNKNOWN,
            steps=_merge_steps(inner, extra=Step("G2", f"{to_sql(e)}: ép kiểu chưa có luật (G2)")),
        )

    _TryCast = _Cast

    # ---- ham lam tron: khong giu ti le (round(k*x) != k*round(x)) ---------------------------
    def _rounding(self, e: exp.Expression, ctx: str) -> Impact:
        inner = self.impact(e.this, ctx)
        if inner.kind is Kind.SCALED:
            return Impact(
                Kind.CORRUPT,
                steps=_merge_steps(
                    inner,
                    extra=Step(
                        "U6", f"{to_sql(e)}: làm tròn giá trị bị nhân k không giữ tỉ lệ (CORRUPT)"
                    ),
                ),
            )
        return inner

    _Round = _rounding
    _Floor = _rounding
    _Ceil = _rounding

    # ---- ham gop ----------------------------------------------------------------------------
    def _agg(self, e: exp.AggFunc, ctx: str) -> Impact:
        arg = e.this
        if isinstance(arg, exp.Distinct):
            inner = self._many(arg.expressions, ctx)
            if inner.affected:
                return Impact(
                    Kind.UNKNOWN,
                    steps=_merge_steps(
                        inner, extra=Step("G2", f"{to_sql(e)}: gộp DISTINCT chưa có luật (G2)")
                    ),
                )
            return NONE
        inner = self.impact(arg, ctx)
        if inner.kind is Kind.SCALED:
            # U2: gop gia tri SCALED(k) -> tron dong cu (chua drift) va dong moi (da drift).
            return Impact(
                Kind.PARTIAL,
                steps=_merge_steps(
                    inner, extra=Step("U2", f"{to_sql(e)} trộn đơn cũ và đơn mới (U2, PARTIAL)")
                ),
            )
        if inner.kind is Kind.NONE:
            if inner.steps:
                # U2b: gop tren NONE ra NONE, vd AVG(discount / price) sau khi U4 triet tieu.
                return Impact(
                    Kind.NONE,
                    steps=_merge_steps(
                        inner,
                        extra=Step(
                            "U2b", f"{to_sql(e)} gộp trên giá trị không bị ảnh hưởng (U2b, NONE)"
                        ),
                    ),
                )
            return NONE
        if inner.kind is Kind.PARTIAL:
            return Impact(Kind.PARTIAL, steps=inner.steps)
        return Impact(inner.kind, steps=inner.steps)

    _Sum = _agg
    _Avg = _agg
    _Min = _agg
    _Max = _agg

    def _Count(self, e: exp.Count, ctx: str) -> Impact:
        arg = e.this
        if isinstance(arg, exp.Distinct):
            inner = self._many(arg.expressions, ctx)
            if inner.affected:
                # COUNT(DISTINCT x) voi x bi nhan k co the gop/tach gia tri: khong co luat.
                return Impact(
                    Kind.UNKNOWN,
                    steps=_merge_steps(
                        inner, extra=Step("G2", f"{to_sql(e)}: đếm DISTINCT chưa có luật (G2)")
                    ),
                )
            return NONE
        inner = self.impact(arg, ctx) if arg is not None else NONE
        if inner.affected:
            # U3: COUNT chi dem dong (khac NULL); nhan k khong doi so dong.
            return Impact(
                Kind.NONE,
                steps=_merge_steps(
                    inner,
                    extra=Step("U3", f"{to_sql(e)} chỉ đếm dòng, không phụ thuộc giá trị (U3)"),
                ),
            )
        return NONE

    def _other_agg(self, e: exp.AggFunc, ctx: str) -> Impact:
        return self._generic(e, ctx, "hàm gộp")

    # ---- phep toan cung dong ----------------------------------------------------------------
    def _Mul(self, e: exp.Mul, ctx: str) -> Impact:
        a, b = self.impact(e.this, ctx), self.impact(e.expression, ctx)
        bad = _dominant_bad(a, b)
        if bad:
            return bad
        if Kind.PARTIAL in (a.kind, b.kind):
            return self._partial_binary(e, a, b)
        if a.kind is Kind.SCALED and b.kind is Kind.SCALED:
            return Impact(
                Kind.SCALED,
                k=a.k * b.k,
                steps=_merge_steps(
                    a, b, extra=Step("U6", f"{to_sql(e)} bị nhân {fmt_k(a.k * b.k)} (U6)")
                ),
            )
        if a.kind is Kind.SCALED or b.kind is Kind.SCALED:
            s = a if a.kind is Kind.SCALED else b
            # U6: nhan voi hang (hoac voi gia tri khong bi drift tren cung dong) giu tac dong.
            return Impact(
                Kind.SCALED,
                k=s.k,
                steps=_merge_steps(
                    a, b, extra=Step("U6", f"{to_sql(e)} giữ tác động SCALED({fmt_k(s.k)}) (U6)")
                ),
            )
        return Impact(Kind.NONE, steps=_merge_steps(a, b), const=a.const and b.const)

    def _Div(self, e: exp.Div, ctx: str) -> Impact:
        a, b = self.impact(e.this, ctx), self.impact(e.expression, ctx)
        bad = _dominant_bad(a, b)
        if bad:
            return bad
        if Kind.PARTIAL in (a.kind, b.kind):
            return self._partial_binary(e, a, b)
        if a.kind is Kind.SCALED and b.kind is Kind.SCALED:
            if a.k == b.k:
                # U4: x / y cung dong, ca hai cung nhan k -> k triet tieu.
                return Impact(
                    Kind.NONE,
                    steps=_merge_steps(
                        a,
                        b,
                        extra=Step(
                            "U4",
                            f"{to_sql(e)}: hai vế cùng bị {scale_words(a.k)} trên cùng dòng nên triệt tiêu (U4, NONE)",
                        ),
                    ),
                )
            k = a.k / b.k
            return Impact(
                Kind.SCALED,
                k=k,
                steps=_merge_steps(a, b, extra=Step("U6", f"{to_sql(e)} bị nhân {fmt_k(k)} (U6)")),
            )
        if a.kind is Kind.SCALED:
            # U6: x / hang (hoac x / y voi y khong drift) giu tac dong cua x.
            return Impact(
                Kind.SCALED,
                k=a.k,
                steps=_merge_steps(
                    a, b, extra=Step("U6", f"{to_sql(e)} giữ tác động SCALED({fmt_k(a.k)}) (U6)")
                ),
            )
        if b.kind is Kind.SCALED:
            # U6 (chieu nguoc): hang / x voi x bi nhan k -> bi nhan 1/k tren tung dong.
            k = 1 / b.k
            return Impact(
                Kind.SCALED,
                k=k,
                steps=_merge_steps(
                    a,
                    b,
                    extra=Step(
                        "U6", f"{to_sql(e)}: mẫu số bị nhân k nên kết quả bị {scale_words(k)} (U6)"
                    ),
                ),
            )
        return Impact(Kind.NONE, steps=_merge_steps(a, b), const=a.const and b.const)

    def _additive(self, e: exp.Binary, ctx: str) -> Impact:
        a, b = self.impact(e.this, ctx), self.impact(e.expression, ctx)
        bad = _dominant_bad(a, b)
        if bad:
            return bad
        if Kind.PARTIAL in (a.kind, b.kind):
            return self._partial_binary(e, a, b)
        if a.kind is Kind.SCALED and b.kind is Kind.SCALED and a.k == b.k:
            # U5: x +- y cung dong, ca hai SCALED(k) -> SCALED(k).
            return Impact(
                Kind.SCALED,
                k=a.k,
                steps=_merge_steps(
                    a,
                    b,
                    extra=Step(
                        "U5", f"{to_sql(e)}: cộng/trừ hai vế cùng bị nhân k vẫn bị nhân k (U5)"
                    ),
                ),
            )
        if a.kind is Kind.SCALED or b.kind is Kind.SCALED:
            # U5 (mot ve): k*x + y khong con ti le voi x + y -> sai khong xac dinh.
            return Impact(
                Kind.CORRUPT,
                steps=_merge_steps(
                    a,
                    b,
                    extra=Step(
                        "U5",
                        f"{to_sql(e)}: chỉ một vế bị nhân k nên kết quả sai không xác định (U5, CORRUPT)",
                    ),
                ),
            )
        return Impact(Kind.NONE, steps=_merge_steps(a, b), const=a.const and b.const)

    _Add = _additive
    _Sub = _additive

    def _partial_binary(self, e: exp.Expression, a: Impact, b: Impact) -> Impact:
        # U4b: PARTIAL khong bao gio triet tieu, vd SUM(discount) / SUM(price).
        return Impact(
            Kind.PARTIAL,
            steps=_merge_steps(
                a,
                b,
                extra=Step(
                    "U4b", f"{to_sql(e)} có vế PARTIAL nên vẫn sai, không triệt tiêu (U4b, PARTIAL)"
                ),
            ),
        )

    # ---- re nhanh ---------------------------------------------------------------------------
    def _branches(self, e: exp.Expression, branches: list[Impact]) -> Impact:
        bad = _dominant_bad(*branches)
        if bad:
            return bad
        if any(b.kind is Kind.PARTIAL for b in branches):
            return Impact(Kind.PARTIAL, steps=_merge_steps(*branches))
        scaled = [b for b in branches if b.kind is Kind.SCALED]
        # Nhanh hang (NULL, 0...) van dung khi nhan k chi neu gia tri do la 0/NULL; cac hang
        # khac khong nhan k -> tron SCALED voi NONE la CORRUPT.
        nonconst_none = [b for b in branches if b.kind is Kind.NONE and not b.const]
        if not scaled:
            return Impact(Kind.NONE, steps=_merge_steps(*branches))
        ks = {b.k for b in scaled}
        if len(ks) == 1 and not nonconst_none and self._const_branches_are_zero(e):
            return Impact(Kind.SCALED, k=scaled[0].k, steps=_merge_steps(*branches))
        return Impact(
            Kind.CORRUPT,
            steps=_merge_steps(
                *branches,
                extra=Step(
                    "U5", f"{to_sql(e)}: các nhánh lẫn giá trị bị nhân k và không bị nhân (CORRUPT)"
                ),
            ),
        )

    @staticmethod
    def _const_branches_are_zero(e: exp.Expression) -> bool:
        if isinstance(e, exp.Case):
            vals = [i.args.get("true") for i in e.args.get("ifs") or []] + [e.args.get("default")]
        elif isinstance(e, exp.Coalesce):
            vals = [e.this, *e.expressions]
        else:
            vals = []
        for v in vals:
            if v is None or isinstance(v, exp.Null):
                continue
            if isinstance(v, exp.Literal) and not v.is_string:
                if float(v.this) != 0:
                    return False
            elif not v.find(exp.Column):
                return False
        return True

    def _with_conditions(self, conds: list[Impact], result: Impact) -> Impact:
        # Dieu kien sai (U7) lam ca bieu thuc sai; dieu kien dung chi gop buoc lap luan.
        bad = _dominant_bad(*conds)
        if bad:
            return bad
        return Impact(
            result.kind, k=result.k, steps=_merge_steps(*conds, result), const=result.const
        )

    def _Case(self, e: exp.Case, ctx: str) -> Impact:
        conds, vals = [], []
        subject = self.impact(e.this, ctx) if e.this is not None else None
        for i in e.args.get("ifs") or []:
            if subject is not None:  # CASE x WHEN v ... -> so sanh x = v
                conds.append(self._compare(i, subject, self.impact(i.this, ctx), "CASE"))
            else:
                conds.append(self.impact(i.this, "case"))
            vals.append(self.impact(i.args["true"], ctx))
        default = e.args.get("default")
        vals.append(self.impact(default, ctx) if default is not None else CONST)
        return self._with_conditions(conds, self._branches(e, vals))

    def _If(self, e: exp.If, ctx: str) -> Impact:
        cond = self.impact(e.this, "case")
        t = self.impact(e.args["true"], ctx)
        f = self.impact(e.args["false"], ctx) if e.args.get("false") is not None else CONST
        return self._with_conditions([cond], self._branches(e, [t, f]))

    def _Coalesce(self, e: exp.Coalesce, ctx: str) -> Impact:
        return self._branches(e, [self.impact(x, ctx) for x in [e.this, *e.expressions]])

    # ---- vi tu so sanh ----------------------------------------------------------------------
    def _compare(self, e: exp.Expression, a: Impact, b: Impact, where: str) -> Impact:
        bad = _dominant_bad(a, b)
        if bad:
            return bad
        if Kind.PARTIAL in (a.kind, b.kind):
            # U10: so sanh PARTIAL voi hang trong HAVING -> sai.
            return Impact(
                Kind.CORRUPT,
                steps=_merge_steps(
                    a,
                    b,
                    extra=Step(
                        "U10", f"điều kiện {to_sql(e)} so sánh giá trị PARTIAL với ngưỡng (U10)"
                    ),
                ),
            )
        if a.kind is Kind.SCALED and b.kind is Kind.SCALED and a.k == b.k:
            # Hai ve cung nhan k: x > y <=> x/y > 1, giong U4 - so sanh khong doi.
            return Impact(
                Kind.NONE,
                steps=_merge_steps(
                    a,
                    b,
                    extra=Step(
                        "U4", f"{to_sql(e)}: hai vế cùng bị nhân k nên phép so sánh không đổi (U4)"
                    ),
                ),
            )
        if a.kind is Kind.SCALED or b.kind is Kind.SCALED:
            # U7: so sanh SCALED(k) voi hang (nguong) trong WHERE/HAVING/CASE -> sai.
            return Impact(
                Kind.CORRUPT,
                steps=_merge_steps(
                    a,
                    b,
                    extra=Step(
                        "U7",
                        f"điều kiện {to_sql(e)} ({where}) so sánh giá trị bị {scale_words(a.k if a.kind is Kind.SCALED else b.k)} với ngưỡng cố định (U7)",
                    ),
                ),
            )
        return Impact(Kind.NONE, steps=_merge_steps(a, b))

    def _predicate(self, e: exp.Expression, ctx: str) -> Impact:
        where = {"where": "WHERE", "having": "HAVING", "case": "CASE"}.get(ctx, ctx.upper())
        if isinstance(e, exp.Is):
            # Nhan k khong doi tinh NULL cua gia tri.
            inner = self.impact(e.this, ctx)
            bad = _dominant_bad(inner)
            return bad or Impact(Kind.NONE, steps=inner.steps)
        if isinstance(e, exp.Between):
            x = self.impact(e.this, ctx)
            lo = self._compare(e, x, self.impact(e.args["low"], ctx), where)
            hi = self._compare(e, x, self.impact(e.args["high"], ctx), where)
            return _dominant_bad(lo, hi) or Impact(Kind.NONE, steps=_merge_steps(lo, hi))
        if isinstance(e, exp.In):
            if e.args.get("query") is not None:
                return self._opaque(e, ctx, "subquery")
            x = self.impact(e.this, ctx)
            parts = [self._compare(e, x, self.impact(v, ctx), where) for v in e.expressions]
            return _dominant_bad(*parts) or Impact(Kind.NONE, steps=_merge_steps(*parts))
        return self._compare(e, self.impact(e.this, ctx), self.impact(e.expression, ctx), where)

    def _logical(self, e: exp.Expression, ctx: str) -> Impact:
        parts = [self.impact(c, ctx) for c in e.iter_expressions()]
        return _dominant_bad(*parts) or Impact(Kind.NONE, steps=_merge_steps(*parts))

    _And = _logical
    _Or = _logical
    _Not = _logical
    _Xor = _logical

    # ---- cau truc chua co luat ---------------------------------------------------------------
    def _many(self, items, ctx) -> Impact:
        imps = [self.impact(x, ctx) for x in items]
        return _dominant_bad(*imps) or (
            Impact(Kind.UNKNOWN, steps=_merge_steps(*imps))
            if any(i.affected for i in imps)
            else Impact(Kind.NONE, steps=_merge_steps(*imps))
        )

    def _opaque(self, e: exp.Expression, ctx: str, what: str) -> Impact:
        # G2: subquery / window function cham cot bi drift -> khong co luat.
        if lineage.subtree_references(e, self.model, self.target):
            return Impact(
                Kind.UNKNOWN, steps=(Step("G2", f"{to_sql(e)}: {what} chưa có luật (G2)"),)
            )
        return NONE

    def _generic(self, e: exp.Expression, ctx: str, what: str) -> Impact:
        children = [self.impact(c, ctx) for c in e.iter_expressions() if not isinstance(c, _INERT)]
        if not any(c.affected for c in children):
            return Impact(
                Kind.NONE,
                steps=_merge_steps(*children),
                const=all(c.const for c in children),
            )
        # G2: ham la (hoac phep toan khong co luat) tren gia tri bi drift.
        return Impact(
            Kind.UNKNOWN,
            steps=_merge_steps(
                *children, extra=Step("G2", f"{to_sql(e)}: {what} chưa có luật (G2)")
            ),
        )


_INERT = (exp.DataType, exp.Var, exp.Identifier)


# --------------------------------------------------------------------------------------------
# Ket luan theo vi tri (U8, U9, U7/U10 cho WHERE/HAVING)
# --------------------------------------------------------------------------------------------


@dataclass
class Finding:
    verdict: Verdict
    steps: tuple[Step, ...]


def _final(steps: tuple[Step, ...] | list[Step], verdict: Verdict) -> str:
    texts = [s.text for s in steps]
    return " → ".join([*texts, verdict.vi])


def _rule_ids(steps) -> list[str]:
    out: list[str] = []
    for s in steps:
        if s.rule and s.rule not in out:
            out.append(s.rule)
    return out


def _from_impact(imp: Impact, pos_bad: Step, pos_ok: Step | None = None) -> Finding:
    if imp.kind is Kind.UNKNOWN:
        return Finding(Verdict.KHONG_CHAC, imp.steps)
    if imp.kind in (Kind.SCALED, Kind.PARTIAL, Kind.CORRUPT):
        return Finding(Verdict.SAI, (*imp.steps, pos_bad))
    steps = imp.steps + ((pos_ok,) if pos_ok and imp.steps else ())
    return Finding(Verdict.KHONG_SAI, steps)


def _evaluate_unit(model: QueryModel, target: DriftTarget, k: float) -> list[Finding]:
    prop = UnitPropagator(model, target, k)
    findings: list[Finding] = []
    for out in model.outputs:
        if out.is_star:
            # SELECT * xuat thang cot bi drift: U1 -> U8.
            for c in sorted(target.columns):
                findings.append(
                    Finding(
                        Verdict.SAI,
                        (
                            Step("U1", f"{c} của các đơn mới bị {scale_words(k)} (U1)"),
                            Step("U8", f"cột đầu ra {c} (qua *) sai (U8)"),
                        ),
                    )
                )
            continue
        imp = prop.impact(out.expr, "select")
        # U8: cot dau ra co tac dong SCALED(k) hoac PARTIAL (hay CORRUPT) -> sai.
        findings.append(
            _from_impact(
                imp,
                Step("U8", f"cột đầu ra {out.name} sai (U8)"),
                Step(None, f"cột đầu ra {out.name} không bị ảnh hưởng"),
            )
        )
    if model.where is not None:
        imp = prop.impact(model.where, "where")
        findings.append(_from_impact(imp, Step(None, "bộ lọc WHERE chọn sai tập đơn")))
    for g in model.group_by:
        imp = prop.impact(g, "group")
        # U9: SCALED(k) trong GROUP BY -> cac nhom bi tach/doi -> sai.
        findings.append(_from_impact(imp, Step("U9", f"chia nhóm theo {to_sql(g)} bị đổi (U9)")))
    if model.having is not None:
        imp = prop.impact(model.having, "having")
        findings.append(_from_impact(imp, Step(None, "bộ lọc HAVING chọn sai nhóm")))
    if model.has_limit:
        for o in model.order_by:
            imp = prop.impact(o, "order")
            if imp.affected:
                findings.append(
                    Finding(
                        Verdict.KHONG_CHAC,
                        (
                            *imp.steps,
                            Step("G2", f"ORDER BY {to_sql(o)} kèm LIMIT chưa có luật (G2)"),
                        ),
                    )
                )
    return findings


# --------------------------------------------------------------------------------------------
# Gia tri moi (new_value) va null tang vot (null_spike): phan loai tung tham chieu theo vi tri
# --------------------------------------------------------------------------------------------


def _is_group_key(ctx: lineage.RefContext, model: QueryModel) -> bool:
    if ctx.clause == "group":
        return True
    if ctx.clause == "select" and ctx.clause_root is not None:
        return any(ctx.clause_root == g for g in model.group_by)
    return False


def _nested_finding(ctx: lineage.RefContext, leaf: Step) -> Finding | None:
    if ctx.nested:
        return Finding(
            Verdict.KHONG_CHAC,
            (leaf, Step("G2", f"{ctx.column.name} nằm trong {ctx.nested}, chưa có luật (G2)")),
        )
    if ctx.clause == "join":
        return Finding(
            Verdict.KHONG_CHAC,
            (leaf, Step("G2", f"{ctx.column.name} dùng trong điều kiện JOIN, chưa có luật (G2)")),
        )
    return None


def _evaluate_new_value(model: QueryModel, target: DriftTarget, group: LabelGroup) -> list[Finding]:
    findings: list[Finding] = []
    new_vals = group.params.get("new_values") or []
    for col in lineage.drifted_refs(model, target):
        ctx = lineage.context_of(col, model)
        leaf = Step(
            None,
            f"{col.name} của các đơn mới có giá trị lạ {', '.join(new_vals) or '(ngoài allowed)'}",
        )
        nf = _nested_finding(ctx, leaf)
        if nf:
            findings.append(nf)
            continue
        if _is_group_key(ctx, model):
            # N1: c trong GROUP BY -> xuat hien nhom moi, can nguoi xem nghia.
            findings.append(
                Finding(
                    Verdict.KHONG_CHAC,
                    (
                        leaf,
                        Step(
                            "N1",
                            f"chia nhóm theo {col.name} sinh nhóm mới, cần người xem nghĩa (N1)",
                        ),
                    ),
                )
            )
        elif ctx.predicate is not None:
            if ctx.clause == "where" and isinstance(ctx.predicate, (exp.EQ, exp.In)):
                # N2: c trong WHERE voi = hoac IN -> dong co gia tri moi bi loai/giu ngoai y muon.
                rule, text = (
                    "N2",
                    f"điều kiện {to_sql(ctx.predicate)} có thể bỏ sót giá trị mới (N2)",
                )
            else:
                rule, text = (
                    "G2",
                    f"điều kiện {to_sql(ctx.predicate)} trên giá trị mới chưa có luật (G2)",
                )
            findings.append(Finding(Verdict.KHONG_CHAC, (leaf, Step(rule, text))))
        elif (
            isinstance(ctx.aggregate, exp.Count)
            and not isinstance(ctx.aggregate.this, exp.Distinct)
            and ctx.aggregate.this is col
        ):
            findings.append(
                Finding(
                    Verdict.KHONG_SAI,
                    (
                        leaf,
                        Step(
                            None, f"{to_sql(ctx.aggregate)} không đổi vì giá trị mới vẫn khác NULL"
                        ),
                    ),
                )
            )
        elif ctx.clause == "order" and not model.has_limit:
            continue
        else:
            findings.append(
                Finding(
                    Verdict.KHONG_CHAC,
                    (
                        leaf,
                        Step(
                            "G2",
                            f"{col.name} dùng ở {ctx.clause.upper()} chưa có luật cho giá trị mới (G2)",
                        ),
                    ),
                )
            )
    if lineage.star_reads_target(model, target) and any(o.is_star for o in model.outputs):
        findings.append(
            Finding(Verdict.KHONG_CHAC, (Step("G2", "SELECT * xuất cột có giá trị mới (G2)"),))
        )
    return findings


def _evaluate_null_spike(
    model: QueryModel, target: DriftTarget, group: LabelGroup
) -> list[Finding]:
    findings: list[Finding] = []
    for col in lineage.drifted_refs(model, target):
        ctx = lineage.context_of(col, model)
        leaf = Step(None, f"{col.name} của nhiều đơn mới bị NULL")
        nf = _nested_finding(ctx, leaf)
        if nf:
            findings.append(nf)
            continue
        if ctx.predicate is not None:
            # Z2: c trong WHERE (hay moi vi tu loc) -> tap dong duoc chon doi.
            findings.append(
                Finding(
                    Verdict.SAI,
                    (
                        leaf,
                        Step("Z2", f"điều kiện {to_sql(ctx.predicate)} chọn sai tập đơn (Z2)"),
                    ),
                )
            )
        elif isinstance(ctx.aggregate, (exp.Sum, exp.Avg, exp.Count)):
            # Z1: SUM/AVG/COUNT(c) bo qua NULL -> ket qua doi.
            findings.append(
                Finding(
                    Verdict.SAI,
                    (
                        leaf,
                        Step(
                            "Z1",
                            f"{to_sql(ctx.aggregate)} bỏ qua giá trị NULL nên kết quả đổi (Z1)",
                        ),
                    ),
                )
            )
        elif ctx.clause == "order" and not model.has_limit:
            continue
        else:
            where = "GROUP BY" if _is_group_key(ctx, model) else ctx.clause.upper()
            findings.append(
                Finding(
                    Verdict.KHONG_CHAC,
                    (leaf, Step("G2", f"{col.name} dùng ở {where} chưa có luật cho NULL (G2)")),
                )
            )
    if lineage.star_reads_target(model, target) and any(o.is_star for o in model.outputs):
        findings.append(
            Finding(Verdict.KHONG_CHAC, (Step("G2", "SELECT * xuất cột bị NULL (G2)"),))
        )
    return findings


# --------------------------------------------------------------------------------------------
# Diem vao
# --------------------------------------------------------------------------------------------


def group_labels(labels: list[DriftLabel]) -> list[LabelGroup]:
    """unit_change cung k gop thanh mot nhom (lan truyen cung luc tren mot cay); con lai tach rieng."""
    groups: list[LabelGroup] = []
    by_k: dict[float, LabelGroup] = {}
    for lb in labels:
        if lb.drift_type is DriftType.UNIT_CHANGE:
            g = by_k.get(lb.k)
            if g is None:
                g = by_k[lb.k] = LabelGroup(DriftType.UNIT_CHANGE, [])
                groups.append(g)
            g.labels.append(lb)
        else:
            groups.append(LabelGroup(lb.drift_type, [lb]))
    return groups


def _verdict_from_findings(report_id: str, findings: list[Finding]) -> ReportVerdict:
    v = worst([f.verdict for f in findings])
    chosen = [f for f in findings if f.verdict is v and f.steps]
    steps: list[Step] = []
    for f in chosen:
        for s in f.steps:
            if s not in steps:
                steps.append(s)
    if not steps:
        steps = [Step(None, "không vị trí nào bị ảnh hưởng")]
    # Moi vi tri sai la mot chuoi rieng; noi cac chuoi bang "; " de trace van doc duoc.
    if len(chosen) > 1:
        chains = []
        for f in chosen:
            chain = " → ".join(s.text for s in f.steps)
            if chain not in chains:
                chains.append(chain)
        trace = "; ".join(chains) + " → " + v.vi
    else:
        trace = _final(steps, v)
    return ReportVerdict(report_id=report_id, verdict=v, rule_ids=_rule_ids(steps), trace=trace)


def evaluate_group(
    group: LabelGroup, sql: str, table: str = "orders", report_id: str = ""
) -> ReportVerdict:
    """Ket luan cho mot bao cao voi mot nhom nhan (mot ho so)."""
    try:
        model = lineage.parse(sql)
    except SqlError as e:
        return ReportVerdict(
            report_id,
            Verdict.KHONG_CHAC,
            ["G2"],
            f"không phân tích được SQL: {e} (G2) → KHÔNG CHẮC",
        )
    tname = table.split(".")[-1].lower()
    tables = {(lb.table or tname).split(".")[-1].lower() for lb in group.labels}

    if group.drift_type is DriftType.STRUCTURAL:
        if tables & model.tables():
            ev = group.labels[0].evidence
            detail = ", ".join(
                f"{k}: {', '.join(v)}"
                for k, v in (
                    ("thêm", ev.get("them")),
                    ("bớt", ev.get("bot")),
                    ("đổi kiểu", ev.get("doi_kieu")),
                )
                if v
            )
            # G3: drift cau truc -> Khong chac voi moi bao cao doc bang do.
            return ReportVerdict(
                report_id,
                Verdict.KHONG_CHAC,
                ["G3"],
                f"bảng {', '.join(sorted(tables))} đổi cấu trúc ({detail or 'cột/kiểu khác'}) (G3) → KHÔNG CHẮC",
            )
        return ReportVerdict(
            report_id,
            Verdict.KHONG_SAI,
            ["G1"],
            f"báo cáo không đọc bảng {', '.join(sorted(tables))} (G1) → KHÔNG SAI",
        )

    target = DriftTarget.multi(
        ((lb.table or tname), lb.column) for lb in group.labels if lb.column is not None
    )
    refs = lineage.references(model, target)
    if not refs:
        cols = ", ".join(sorted(target.columns))
        if group.drift_type is DriftType.NEW_VALUE:
            return ReportVerdict(
                report_id, Verdict.KHONG_SAI, ["N3"], f"báo cáo không dùng {cols} (N3) → KHÔNG SAI"
            )
        if group.drift_type is DriftType.NULL_SPIKE and _only_count_star(model):
            return ReportVerdict(
                report_id,
                Verdict.KHONG_SAI,
                ["Z3"],
                f"chỉ có COUNT(*), không dùng {cols} (Z3) → KHÔNG SAI",
            )
        return ReportVerdict(
            report_id,
            Verdict.KHONG_SAI,
            ["G1"],
            f"báo cáo không tham chiếu cột bị drift ({cols}) (G1) → KHÔNG SAI",
        )

    if model.unsupported:
        return ReportVerdict(
            report_id,
            Verdict.KHONG_CHAC,
            ["G2"],
            f"báo cáo dùng {', '.join(sorted(refs))} trong cấu trúc chưa có luật: {'; '.join(model.unsupported)} (G2) → KHÔNG CHẮC",
        )
    for cond in model.join_conditions:
        if lineage.subtree_references(cond, model, target):
            return ReportVerdict(
                report_id,
                Verdict.KHONG_CHAC,
                ["G2"],
                f"cột bị drift nằm trong điều kiện JOIN {to_sql(cond)} (G2) → KHÔNG CHẮC",
            )

    if group.drift_type is DriftType.UNIT_CHANGE:
        k = group.labels[0].k
        findings = _evaluate_unit(model, target, k)
    elif group.drift_type is DriftType.NEW_VALUE:
        findings = _evaluate_new_value(model, target, group)
    elif group.drift_type is DriftType.NULL_SPIKE:
        findings = _evaluate_null_spike(model, target, group)
    else:  # pragma: no cover - moi loai drift deu co nhanh o tren
        findings = [Finding(Verdict.KHONG_CHAC, (Step("G2", "loại drift chưa có luật (G2)"),))]
    return _verdict_from_findings(report_id, findings)


def _only_count_star(model: QueryModel) -> bool:
    return any(
        isinstance(c, exp.Count) and isinstance(c.this, exp.Star)
        for c in model.ast.find_all(exp.Count)
    )


def evaluate(
    labels: list[DriftLabel], sql: str, table: str = "orders", report_id: str = ""
) -> ReportVerdict:
    """Ket luan cuoi cho mot bao cao: xet tung nhom nhan, lay ket luan nang nhat (muc 8.2)."""
    groups = group_labels(labels)
    if not groups:
        return ReportVerdict(report_id, Verdict.KHONG_SAI, [], "không có drift → KHÔNG SAI")
    results = [evaluate_group(g, sql, table, report_id) for g in groups]
    v = worst([r.verdict for r in results])
    chosen = [r for r in results if r.verdict is v]
    rule_ids: list[str] = []
    for r in chosen:
        for rid in r.rule_ids:
            if rid not in rule_ids:
                rule_ids.append(rid)
    return ReportVerdict(report_id, v, rule_ids, " | ".join(r.trace for r in chosen))
