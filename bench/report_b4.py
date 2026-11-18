"""B4 (SPEC §24.2): bảng quy công: thành phần nào của cổng cải thiện độ đo nào, ở kiểu lỗi nào.

Chỉ đọc số đã có trong `runs/` (metrics theo seed), không chạy lại. Mỗi thành phần là một cặp chiến lược `A − B` khác
nhau đúng ở thành phần đó; hiệu theo cặp seed kèm nửa KTC 95%, như mục 2e. Mọi hiệu được in, kể cả hiệu bất lợi.
"""

from __future__ import annotations

import math

from bench.report import MAIN, Data, _dec, _table

# (tên thành phần, A, B): A = B cộng thêm đúng thành phần đó.
COMPONENTS: list[tuple[str, str, str]] = [
    ("Lineage theo bảng (thay vì một công tắc cho mọi báo cáo)", "wap_table", "cb_single"),
    ("Lineage theo cột (thay vì theo bảng)", "cb_branch", "wap_table"),
    ("Ghim về lô sạch cuối (thay vì giữ lần hiển thị trước)", "pin_only", "cb_branch"),
    ("Pin làm lối lùi (thay vì hiện số mới kèm cảnh báo)", "pin_only", "alert_only"),
    ("Phép thử độ nhạy, không khung nhìn sạch", "hyp_pin", "pin_only"),
    ("Phép thử độ nhạy, có khung nhìn sạch", MAIN, "lin_clean"),
    ("Khung nhìn sạch, không phép thử", "lin_clean", "pin_only"),
    ("Khung nhìn sạch, có phép thử", MAIN, "hyp_pin"),
    ("Hoàn tác theo sự kiện thay vì loại dòng", MAIN, "gate_drop"),
    ("Hoàn tác theo sự kiện thay vì theo cột", MAIN, "gate_revert"),
]
# Thành phần đo thêm ở tau = 0.01: ở tau = 0 phép thử độ nhạy gần như không cho pass.
TAU_EXTRA = {"Phép thử độ nhạy, không khung nhìn sạch", "Phép thử độ nhạy, có khung nhìn sạch"}
CFGS = [
    ("base_new_value", "new_value"),
    ("base_unit", "unit"),
    ("new_value__type_null_spike", "null_spike"),
    ("unit__fix_after_null", "unit, không sửa"),
]
METRICS = ["err_mean", "staleness_mean", "unnecessary_holds", "wrong_releases"]
METRIC_VI = {
    "err_mean": "sai số",
    "staleness_mean": "độ cũ",
    "unnecessary_holds": "giữ không cần thiết",
    "wrong_releases": "thả nhầm",
}


def effect(diff: float, ci: float) -> int:
    """-1 cải thiện, +1 xấu đi, 0 không đổi (KTC 95% chứa 0), None không có số. Mọi độ đo ở đây thấp hơn là tốt hơn.

    KTC không xác định (mọi seed cùng hiệu, độ lệch chuẩn 0, hoặc chỉ một seed) thì xét chính hiệu khác 0."""
    if diff != diff:
        return None
    if ci != ci or ci == 0:
        return 0 if math.isclose(diff, 0.0, abs_tol=1e-12) else (1 if diff > 0 else -1)
    if abs(diff) <= ci:
        return 0
    return 1 if diff > 0 else -1


def num(x: float, metric: str) -> str:
    """Hiệu có dấu, cùng số chữ số như mục 2e; hiệu khác 0 mà làm tròn ra 0 thì in 2 chữ số có nghĩa, để không ghi
    "-0.0000" cho một hiệu có ý nghĩa."""
    s = f"{x:+.{_dec(metric)}f}"
    if x != 0 and float(s) == 0:
        s = f"{x:+.2g}"
    return s


def _rows(components=COMPONENTS):
    """(tên hiển thị, A, B, tau) cho mọi dòng của mục 17, theo thứ tự cố định."""
    for name, a, b in components:
        yield name, a, b, 0.0
        if name in TAU_EXTRA:
            yield f"{name} (tau = 0.01)", a, b, 0.01


def summary_cell(d: Data, cid: str, a: str, b: str, tau: float) -> str:
    """Ô bảng tóm tắt: độ đo cải thiện và độ đo xấu đi (có ý nghĩa), kèm hiệu; không có thì "không đổi"."""
    better, worse = [], []
    for m in METRICS:
        _, _, dd, ci = d.paired(cid, m, a, b, tau=tau)
        e = effect(dd, ci)
        if e is None:
            continue
        text = f"{METRIC_VI[m]} {num(dd, m)}"
        if e < 0:
            better.append(text)
        elif e > 0:
            worse.append(text)
    if not better and not worse:
        return "không đổi"
    parts = []
    if better:
        parts.append("tốt hơn: " + ", ".join(better))
    if worse:
        parts.append("**xấu hơn: " + ", ".join(worse) + "**")
    return "; ".join(parts)


def _diff(d: Data, cid: str, m: str, a: str, b: str, tau: float) -> str:
    _, _, dd, ci = d.paired(cid, m, a, b, tau=tau)
    if dd != dd:
        return "—"
    k = _dec(m)
    return f"{num(dd, m)} ± {ci:.{k}f}" if ci == ci else num(dd, m)


def sec_attribution(d: Data) -> str:
    """Mục 17 của báo cáo benchmark."""
    parts = [
        "## 17. Quy công từng thành phần (B4)",
        "Thành phần nào của cổng tạo ra lợi ích nào, ở kiểu lỗi nào. Mỗi dòng là một cặp chiến lược `A − B` khác nhau "
        "đúng ở thành phần đó (SPEC §24.2); số lấy từ các lần chạy đã có, không chạy lại. Hiệu theo cặp seed, tham số "
        "replay mặc định, tau = 0 (hai dòng phép thử độ nhạy thêm tau = 0.01). Mọi độ đo thấp hơn là tốt hơn. Một "
        "hiệu **có ý nghĩa** khi KTC 95% của nó không chứa 0; ô tóm tắt chỉ ghi hiệu có ý nghĩa, phần xấu hơn in "
        "đậm. Bảng chi tiết (17.2) ghi đủ mọi hiệu kèm nửa KTC 95%.",
        "### 17.1 Tóm tắt\n\n"
        + _table(
            ["Thành phần", "A − B"] + [n for _, n in CFGS],
            [
                [name, f"`{a}` − `{b}`"] + [summary_cell(d, cid, a, b, t) for cid, _ in CFGS]
                for name, a, b, t in _rows()
            ],
        ),
    ]
    k = 1
    for cid, cname in CFGS:
        rows = [
            [name, f"`{a}` − `{b}`"] + [_diff(d, cid, m, a, b, t) for m in METRICS]
            for name, a, b, t in _rows()
        ]
        parts.append(
            f"### 17.2.{k} Chi tiết · {cname} · `{cid}` · {d.seeds_done(cid)} seed\n\n"
            + _table(["Thành phần", "A − B"] + METRICS, rows)
        )
        k += 1
    return "\n\n".join(parts)
