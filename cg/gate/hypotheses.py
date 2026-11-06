"""Giả thuyết (SPEC §8.2): các cách hiểu thay cho giá trị nghi lỗi của một sự cố."""

from __future__ import annotations

from dataclasses import dataclass

from cg.detect.base import Incident


@dataclass(frozen=True)
class Hypothesis:
    name: str  # vd 'as:R', 'div:1000', 'keep', 'drop', 'p05'
    kind: str  # 'replace' | 'transform' | 'drop' | 'keep'
    sql_expr: str | None  # biểu thức SQL thay cột, dùng {col} làm chỗ giữ tên cột
    is_truth: bool  # dùng khi chạy thí nghiệm "bỏ cách hiểu đúng"


def fmt_num(x: float) -> str:
    return f"{float(x):g}"


def default_hypotheses(inc: Incident, true_value=None, true_factor=None) -> list[Hypothesis]:
    if inc.drift_type == "new_value":
        out = [
            Hypothesis(
                f"as:{v}", "replace", f"'{v}'", true_value is not None and str(v) == str(true_value)
            )
            for v in inc.params.get("known_values", [])
        ]
        return out + [Hypothesis("drop", "drop", None, False)]
    if inc.drift_type == "unit":
        k = fmt_num(inc.params.get("factor", 1))
        truth = true_factor is not None and fmt_num(true_factor) == k
        return [
            Hypothesis(f"div:{k}", "transform", f"ROUND({{col}}/{k}, 2)", truth),
            Hypothesis("keep", "keep", None, False),
        ]
    if inc.drift_type == "null_spike":
        return [
            Hypothesis("p05", "replace", fmt_num(inc.params["p05"]), False),
            Hypothesis("p95", "replace", fmt_num(inc.params["p95"]), False),
            Hypothesis("keep", "keep", None, False),
        ]
    raise ValueError(f"drift_type không hợp lệ: {inc.drift_type}")


def report_hypotheses(inc: Incident, rep, true_value=None, true_factor=None) -> list[Hypothesis]:
    """Giả thuyết dùng cho một báo cáo: mặc định, thu hẹp bởi `hypothesis_overrides` (chỉ giữ tên có sẵn)."""
    hs = default_hypotheses(inc, true_value, true_factor)
    keep = (rep.hypothesis_overrides or {}).get(f"{inc.table}.{inc.column}")
    if keep is None:
        return hs
    names = set(keep)
    return [h for h in hs if h.name in names]
