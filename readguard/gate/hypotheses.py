"""Giả thuyết: các cách hiểu thay cho giá trị nghi lỗi của một sự cố.

Mục đích: cổng không biết giá trị lỗi "đúng ra" là gì, nhưng biết một danh sách nhỏ các khả năng. Ví dụ 'X' trong
cờ trả hàng (TPC-H, ví dụ của benchmark) có thể là 'A', 'N' hay 'R' (hoặc dòng đó không nên tính); giá nhân k thì đúng ra là giá chia k (hoặc giá
thật sự đổi); k < 1 là giá bị ghi nhỏ đi, chia k là nhân lại 1/k. Chạy báo cáo dưới từng khả năng (mỗi khả năng một view, `state/views.py`) rồi so (`deviation.py`):
nếu mọi khả năng cho cùng kết quả thì báo cáo không phụ thuộc vào giá trị lỗi, cổng để chế độ pass.

    new_value    as:<v> cho mỗi v của lô 0, rồi drop
    unit         div:<k>, keep
    null_spike   p05, p95, keep
"""

from __future__ import annotations

from dataclasses import dataclass

from readguard.detect.base import Incident


@dataclass(frozen=True)
class Hypothesis:
    """Một cách hiểu giá trị nghi lỗi: thay bằng biểu thức (`replace`, `transform`), bỏ dòng (`drop`), hay giữ
    nguyên (`keep`)."""

    name: str  # vd 'as:R', 'div:1000', 'keep', 'drop', 'p05'
    kind: str  # 'replace' | 'transform' | 'drop' | 'keep'
    sql_expr: str | None  # biểu thức SQL thay cột, dùng {col} làm chỗ giữ tên cột
    is_truth: bool  # dùng khi chạy thí nghiệm "bỏ cách hiểu đúng"


def sql_str(v) -> str:
    """Hằng chuỗi SQL của một giá trị dữ liệu: dấu nháy đơn được nhân đôi, để giá trị như O'Brien không làm hỏng
    (hay chèn mã vào) câu SQL của view giả thuyết. Đúng cho cả DuckDB và Trino."""
    return "'" + str(v).replace("'", "''") + "'"


def fmt_num(x: float) -> str:
    """Số gọn cho tên và SQL của giả thuyết, ví dụ 1000.0 → "1000"."""
    return f"{float(x):g}"


def default_hypotheses(inc: Incident, true_value=None, true_factor=None) -> list[Hypothesis]:
    """Danh sách giả thuyết của một sự cố, theo kiểu drift và tham số của nó (bảng ở đầu file), đúng thứ tự.

    `true_value`, `true_factor` chỉ benchmark truyền, để đánh dấu cách hiểu đúng (`is_truth`) khi thí nghiệm "bỏ
    cách hiểu đúng"; sản phẩm không biết đáp án nên để None. `true_value` có thể là một danh sách (nghĩa hỗn hợp:
    mọi giá trị trong danh sách đều là cách hiểu đúng của một phần dòng lỗi).
    """
    if inc.drift_type == "new_value":
        truths = (
            set()
            if true_value is None
            else {str(x) for x in true_value}
            if isinstance(true_value, (list, tuple, set, frozenset))
            else {str(true_value)}
        )
        out = [
            Hypothesis(f"as:{v}", "replace", sql_str(v), str(v) in truths)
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


def describe(h: Hypothesis) -> str:
    """Mô tả một cách hiểu bằng lời cho nhãn, ví dụ `div:1000` → "các dòng nghi lỗi bị ghi dư 1.000 lần".

    Số viết kiểu Việt Nam bằng `decide._fmt` (nhập trong hàm vì `decide` nhập module này). Tên lạ thì trả nguyên tên,
    để nhãn không bao giờ hỏng vì một giả thuyết mới chưa có mô tả."""
    from readguard.gate.decide import _fmt

    def num(text: str) -> str:
        x = float(text)
        return _fmt(int(x) if x.is_integer() else x)

    name = h.name
    if name == "keep":
        return "các dòng nghi lỗi là đúng"
    if name == "drop":
        return "không tính các dòng nghi lỗi"
    if name.startswith("div:"):
        k = float(name[4:])
        if 0 < k < 1:
            return f"các dòng nghi lỗi bị ghi thiếu {num(fmt_num(1 / k))} lần"
        return f"các dòng nghi lỗi bị ghi dư {num(name[4:])} lần"
    if name.startswith("as:"):
        return f"giá trị lạ thật ra là {name[3:]}"
    if name in ("p05", "p95") and h.sql_expr is not None:
        muc, pv = ("thấp", "5%") if name == "p05" else ("cao", "95%")
        return f"ô trống nhận giá trị {muc} (phân vị {pv} = {num(h.sql_expr)})"
    return name


def report_hypotheses(inc: Incident, rep, true_value=None, true_factor=None) -> list[Hypothesis]:
    """Giả thuyết dùng cho một báo cáo: mặc định, thu hẹp bởi `hypothesis_overrides` của báo cáo (chỉ giữ tên có
    sẵn). Chủ báo cáo dùng nó để nói "với báo cáo này, 'X' chỉ có thể là A hoặc R"."""
    hs = default_hypotheses(inc, true_value, true_factor)
    keep = (rep.hypothesis_overrides or {}).get(f"{inc.table}.{inc.column}")
    if keep is None:
        return hs
    names = set(keep)
    return [h for h in hs if h.name in names]
