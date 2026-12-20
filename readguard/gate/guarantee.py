"""Khi nào khoảng [min, max] của các cách hiểu bảo đảm bao trọn đáp án.

Khoảng [min, max] của cổng là **khoảng độ nhạy**: min, max của báo cáo khi MỌI dòng lỗi cùng mang một cách hiểu (giả
thuyết), theo giả định "mỗi sự cố có một cách hiểu chung cho mọi dòng". Khi mỗi dòng lỗi mang một nghĩa khác
nhau, đáp án là kết quả của một cách gán **không đồng nhất**, có thể nằm ngoài khoảng (ví dụ AVG trên một nhóm).

Module này phân loại SQL bằng sqlglot: `range_guaranteed(...) = True` khi chứng minh được cực trị qua mọi cách gán
(mỗi dòng lỗi một cách hiểu trong tập giả thuyết) đạt ở cách gán đồng nhất, nên khoảng bao trọn đáp án dù nghĩa hỗn
hợp. Không chứng minh được thì `False` (thận trọng). Lập luận:

- Mọi phép tổng hợp liên quan tới cột lỗi là COUNT (không DISTINCT) hoặc SUM, đứng trần ở mệnh đề SELECT (không chia,
  không cộng trừ hai phép tổng hợp), không HAVING, không hàm cửa sổ, không LIMIT (top-k), không CTE hay truy vấn con.
- Giả thuyết kiểu **thay giá trị** (`new_value`: `as:<v>`, `drop`; `null_spike`: `p05`, `p95`, `keep` = NULL): mọi dòng
  lỗi nhận cùng một giá trị h, nên mọi biểu thức chỉ đọc cột lỗi là hàm φ(h) chung. Đóng góp của dòng r vào một ô là
  w_r · φ(h) với w_r ≥ 0 không phụ thuộc h (giả định A5), nên mọi dòng cùng xếp các giả thuyết theo một thứ tự, và cực
  trị của tổng đạt ở cách gán đồng nhất. Cột lỗi được xuất hiện ở: điều kiện WHERE (mỗi vế AND chỉ đọc cột lỗi), GROUP
  BY chỉ đọc cột lỗi, thừa số chỉ đọc cột lỗi của tích trong SUM, CASE WHEN <chỉ đọc cột lỗi> THEN <không đọc> [ELSE 0].
- Giả thuyết kiểu **biến đổi** (`unit`: `div:k`, `keep`): giá trị sau biến đổi phụ thuộc từng dòng, nên chỉ nhận cột lỗi
  là một thừa số trần của tích trong SUM (hoặc COUNT(cột)); không ở WHERE, GROUP BY, CASE. Với giá ≥ 0, mọi dòng cùng
  một chiều: k ≥ 1 thì ROUND(x/k, 2) ≤ x, k < 1 (giá ghi nhỏ đi) thì ROUND(x/k, 2) ≥ x, nên cùng thứ tự.
- Nhiều sự cố cùng lúc: không tổ hợp chéo giả thuyết, nên không bảo đảm.
"""

from __future__ import annotations

from functools import lru_cache

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import traverse_scope

from readguard.gate.lineage import _freeze

# Kiểu drift → loại giả thuyết: thay bằng một giá trị chung (replace) hay biến đổi giá trị của từng dòng (transform).
HYP_FAMILY = {"new_value": "replace", "null_spike": "replace", "unit": "transform"}


def range_guaranteed(sql: str, schema: dict, hit: list[tuple[str, str, str]]) -> bool:
    """Khoảng độ nhạy của báo cáo có bảo đảm bao trọn đáp án khi nghĩa của dòng lỗi hỗn hợp không.

    `hit` = [(bảng, cột, kiểu drift)] của các sự cố mà báo cáo đọc cột. Không có sự cố nào: không có khoảng để bảo đảm,
    trả True. Nhiều hơn một: False (không tổ hợp chéo giả thuyết)."""
    return _cached(sql, _freeze(schema), tuple(sorted(hit)))


@lru_cache(maxsize=4096)
def _cached(sql: str, frozen: tuple, hit: tuple) -> bool:
    if not hit:
        return True
    if len(hit) > 1:
        return False
    table, column, drift = hit[0]
    family = HYP_FAMILY.get(drift)
    if family is None:
        return False
    try:
        tree = qualify(
            sqlglot.parse_one(sql, dialect="duckdb"),
            schema={t: dict(c) for t, c in frozen},
            dialect="duckdb",
        )
    except Exception:  # noqa: BLE001 - không phân tích được thì không chứng minh được
        return False
    return _Check(tree, (table.lower(), column.lower()), family).ok()


class _Check:
    """Kiểm một câu SELECT đã qualify theo các luật ở docstring module."""

    def __init__(self, tree: exp.Expression, target: tuple[str, str], family: str) -> None:
        self.tree = tree
        self.target = target
        self.family = family
        self.scope = None

    # -- cột lỗi ------------------------------------------------------------------------------------------------
    def _is_err(self, col: exp.Column) -> bool:
        src = self.scope.sources.get(col.table)
        return isinstance(src, exp.Table) and (src.name.lower(), col.name.lower()) == self.target

    def _touches(self, node: exp.Expression) -> bool:
        return any(self._is_err(c) for c in node.find_all(exp.Column))

    def _err_only(self, node: exp.Expression) -> bool:
        """Biểu thức chỉ đọc cột lỗi (và hằng): với giả thuyết thay giá trị, nó là hàm của h, chung cho mọi dòng."""
        cols = list(node.find_all(exp.Column))
        return bool(cols) and all(self._is_err(c) for c in cols)

    # -- kiểm ---------------------------------------------------------------------------------------------------
    def ok(self) -> bool:
        t = self.tree
        if not isinstance(t, exp.Select):
            return False
        scopes = list(traverse_scope(t))
        if len(scopes) != 1:
            return False  # CTE, truy vấn con: không chứng minh
        self.scope = scopes[0]
        if not self._touches(t):
            return True  # báo cáo không đọc cột lỗi: không bị ảnh hưởng
        if t.args.get("having") or t.args.get("limit") or t.args.get("distinct"):
            return False
        if t.find(exp.Window):
            return False
        for j in t.args.get("joins") or []:
            if self._touches(j):
                return False
        filtered = False  # WHERE hoặc GROUP BY đọc cột lỗi: mọi phép tổng hợp phải là COUNT/SUM
        where = t.args.get("where")
        if where is not None:
            for conj in where.this.flatten() if isinstance(where.this, exp.And) else [where.this]:
                if self._touches(conj):
                    if self.family != "replace" or not self._err_only(conj):
                        return False
                    filtered = True
        group = t.args.get("group")
        group_exprs = list(group.expressions) if group is not None else []
        for g in group_exprs:
            if self._touches(g):
                if self.family != "replace" or not self._err_only(g):
                    return False
                filtered = True
        for proj in t.expressions:
            e = proj.this if isinstance(proj, exp.Alias) else proj
            aggs = list(e.find_all(exp.AggFunc))
            if not aggs:
                if self._touches(e) and not any(e == g for g in group_exprs):
                    return (
                        False  # cột lỗi ở SELECT mà không phải khóa nhóm, không qua phép tổng hợp
                    )
                continue
            touching = [a for a in aggs if self._touches(a) or filtered]
            if not touching:
                continue
            if e is not touching[0] or len(aggs) != 1:
                return False  # chia, cộng trừ, làm tròn quanh phép tổng hợp: không chứng minh
            if not self._agg_ok(e):
                return False
        return True

    def _agg_ok(self, a: exp.Expression) -> bool:
        if isinstance(a, exp.Count):
            arg = a.this
            if isinstance(arg, exp.Distinct):
                return False
            if arg is None or isinstance(arg, exp.Star) or not self._touches(arg):
                return True
            if self.family == "transform":
                return isinstance(arg, exp.Column)
            return self._product_ok(arg)
        if isinstance(a, exp.Sum):
            arg = a.this
            if not self._touches(arg):
                return True
            return self._product_ok(arg)
        return False  # AVG, MIN, MAX, …

    def _factors(self, node: exp.Expression) -> list[exp.Expression]:
        node = node.unnest() if isinstance(node, exp.Paren) else node
        if isinstance(node, exp.Mul):
            return self._factors(node.this) + self._factors(node.expression)
        return [node]

    def _product_ok(self, arg: exp.Expression) -> bool:
        """Đối số của SUM/COUNT là tích các thừa số; mỗi thừa số không đọc cột lỗi, hoặc đọc theo dạng cho phép."""
        if arg.find(exp.Div):
            return False
        for f in self._factors(arg):
            if not self._touches(f):
                continue
            if self.family == "transform":
                if not isinstance(f, exp.Column):
                    return False
                continue
            if self._err_only(f) or self._gated_case(f):
                continue
            return False
        return True

    def _gated_case(self, f: exp.Expression) -> bool:
        """CASE WHEN <chỉ đọc cột lỗi> THEN <không đọc cột lỗi> [ELSE 0 | NULL] END = giá trị · [điều kiện(h)]."""
        if not isinstance(f, exp.Case) or f.this is not None:
            return False
        ifs = f.args.get("ifs") or []
        if len(ifs) != 1:
            return False
        cond, val = ifs[0].this, ifs[0].args.get("true")
        default = f.args.get("default")
        zero = (
            default is None
            or isinstance(default, exp.Null)
            or (
                isinstance(default, exp.Literal)
                and not default.is_string
                and float(default.this) == 0
            )
        )
        return zero and self._err_only(cond) and val is not None and not self._touches(val)
