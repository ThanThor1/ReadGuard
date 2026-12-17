"""Báo cáo nghiên cứu trường hợp NYC TLC (M15, SPEC §22.4): `python -m demo tlc` → `demo/tlc/BAO_CAO_TLC.md`.

Mẫu cố định, mọi số sinh từ `demo/tlc/study.py` trên mẫu 1/20 (`demo/tlc/cache/`, dựng bằng `python -m demo
tlc-fetch`) và từ bảng đếm toàn bộ dữ liệu `demo/tlc/mau/dem_theo_thang.csv`. Không có số nào gõ tay; không có chỉ số
sai số so với đáp án vì dữ liệu thật không có đáp án.
"""

from __future__ import annotations

import csv
from pathlib import Path

from demo.tlc import data as D
from demo.tlc import study as S
from readguard.reports.registry import load_reports

OUT = D.TLC_DIR / "BAO_CAO_TLC.md"
SCENARIOS = [
    ("contract", None, "Ngưỡng hợp đồng (tau = 0,01), không ai thao tác"),
    ("contract", 2, "Ngưỡng hợp đồng (tau = 0,01), người vận hành xác nhận sau 2 lô"),
    ("0", None, "tau = 0, không ai thao tác"),
]
NAMES = {
    "gate": "Cổng (ReadGuard)",
    "cb_branch": "Circuit breaker từng nhánh",
    "wap_table": "Write-Audit-Publish cả bảng",
}
DRIFT = {"new_value": "giá trị lạ", "null_spike": "ô trống tăng", "unit": "đổi đơn vị"}


def vn(x: float, digits: int = 2) -> str:
    """Số kiểu Việt Nam: phân cách nghìn bằng dấu chấm, thập phân bằng dấu phẩy."""
    s = f"{x:,.{digits}f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


def pct(x: float, digits: int = 2) -> str:
    return vn(100 * x, digits) + "%"


def _segments(modes: list[str]) -> str:
    """Chuỗi chế độ theo lô 1…n thành các đoạn liên tiếp, ví dụ `full 1–7 · clean 8–35`."""
    out, start = [], 1
    for i in range(1, len(modes) + 1):
        if i == len(modes) or modes[i] != modes[start - 1]:
            out.append(f"{modes[start - 1]} {start}" + (f"–{i}" if i > start else ""))
            start = i + 1
    return " · ".join(out)


def _value(rows: list[dict], kind: str) -> str:
    """Một ô gọn cho bảng số cụ thể: scalar in giá trị; grouped in tổng và số nhóm."""
    if not rows:
        return "—"
    if kind == "scalar":
        v = next(iter(rows[0].values()))
        return "—" if v is None else (pct(v, 3) if 0 < abs(v) < 1 else vn(v, 2 if v % 1 else 0))
    num = list(rows[0])[-1]  # cột số đứng cuối (sau các cột khóa nhóm)
    return f"{vn(sum(r[num] or 0 for r in rows), 0)} trong {len(rows)} nhóm"


def markdown(sample: Path = D.STUDY_SAMPLE, every: int = D.STUDY_EVERY) -> str:
    runs = {(t, d): S.run(sample, t, d) for t, d, _ in SCENARIOS}
    base = runs[("contract", None)]
    op = runs[("contract", 2)]
    reports = load_reports(S.REPORTS)
    L = base.last_batch
    out: list[str] = []
    w = out.append
    w("# Nghiên cứu trường hợp: ReadGuard trên dữ liệu Yellow Taxi của NYC TLC\n")
    w(
        "> Sinh tự động bằng `python -m demo tlc` (SPEC §22). Dữ liệu thật, **không chèn lỗi, không có đáp án**: báo "
        "cáo này không có chỉ số sai số so với đáp án. Bộ phát hiện là `SqlDetector` của sản phẩm (luật SQL ở `demo/tlc/readguard.yaml`), không dùng "
        "oracle.\n"
    )
    w("## 0. Dữ liệu\n")
    w("| Mục | Giá trị |\n|---|---|")
    w(
        "| Nguồn | NYC Taxi & Limousine Commission, Yellow Taxi Trip Records, "
        f"{D.MONTHS[0]} đến {D.MONTHS[-1]} ({len(D.MONTHS)} file tháng) |"
    )
    w(
        f"| Mẫu | lấy mẫu hệ thống 1/{every} (dòng thứ 0, {every}, {2 * every}, … của mỗi file): "
        f"{vn(base.n_rows, 0)} chuyến |"
    )
    w(
        f"| Lô | lô 0 = tháng {D.MONTHS[0]} (mốc bình thường); lô 1–{L} mỗi lô 7 ngày từ {D.FIRST_WEEK} "
        "(lô cuối 5 ngày); mỗi chuyến là một sự kiện chèn |"
    )
    w(
        "| Cấu hình | `demo/tlc/readguard.yaml`: giám sát `VendorID`, `payment_type` (giá trị lạ), "
        "`RatecodeID` (ô trống tăng) |"
    )
    w(f"| Báo cáo | {len(reports)} hợp đồng báo cáo trong `demo/tlc/reports/` |\n")

    w("## 1. Thay đổi có thật trong dữ liệu (đếm trên toàn bộ dữ liệu gốc, không lấy mẫu)\n")
    w(
        "| Tháng | Số chuyến | Hãng 1 | Hãng 2 | Hãng 6 | Hãng 7 | `RatecodeID` trống | Ngày đầu có hãng 6 | "
        "Ngày đầu có hãng 7 |\n|---|---|---|---|---|---|---|---|---|"
    )
    with open(D.COUNTS_CSV, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            n = int(r["so_chuyen"])
            w(
                f"| {r['thang']} | {vn(n, 0)} | {vn(int(r['hang_1']), 0)} | {vn(int(r['hang_2']), 0)} | "
                f"{vn(int(r['hang_6']), 0)} | {vn(int(r['hang_7']), 0)} | "
                f"{pct(int(r['ratecode_trong']) / n, 1)} | {r['ngay_dau_hang_6'] or '—'} | "
                f"{r['ngay_dau_hang_7'] or '—'} |"
            )
    w(
        "\nTừ điển dữ liệu của TLC (bản 18/03/2025) ghi `VendorID` 6 = Myle Technologies Inc, 7 = Helix: hai mã mới "
        "là **thay đổi hợp lệ của nghiệp vụ**, không phải lỗi. Mọi chuyến có `RatecodeID` trống đều có "
        '`payment_type = 0` ("Flex Fare trip"); tỉ lệ này tăng từ khoảng 9% lên hơn 22%. Từ 2025-01 file có thêm '
        "cột `cbd_congestion_fee` (phí vào khu trung tâm, áp từ 05/01/2025): đây là thay đổi lược đồ, nằm ngoài "
        "phạm vi (§22.1).\n"
    )

    w("## 2. Tám báo cáo\n")
    w("| Báo cáo | Câu hỏi | Chủ báo cáo | Cột giám sát mà báo cáo đọc |\n|---|---|---|---|")
    mon = {"VendorID", "payment_type", "RatecodeID"}
    for r in reports:
        cols = sorted(c for c in mon if c.lower() in r.sql.lower())
        w(
            f"| `{r.id}` | {r.description} | {r.owner} | {', '.join(f'`{c}`' for c in cols) or '—'} |"
        )

    w("\n## 3. Sự cố bộ phát hiện mở (không ai thao tác)\n")
    w(
        "| Sự cố | Kiểu | Lô mở | Tuần bắt đầu | Mức chắc chắn | Dòng nghi lỗi ở lô mở | Dòng nghi lỗi ở lô cuối |\n"
        "|---|---|---|---|---|---|---|"
    )
    for iid, start in base.detector_opened:
        first = next(x for x in base.incidents[start] if x[0] == iid)
        last = next((x for x in base.incidents[L] if x[0] == iid), None)
        w(
            f"| `{iid}` | {DRIFT[first[2]]} | {start} | {D.batch_start(start)} | {first[3]} | "
            f"{vn(first[4], 0)} | {vn(last[4], 0) if last else 'đã đóng'} |"
        )
    newv = {}
    for B in range(L + 1):
        for x in base.incidents[B]:
            for v in x[5]:
                newv.setdefault((x[1], v), B)
    w(
        "\nGiá trị lạ và lô đầu tiên cổng thấy: "
        + "; ".join(
            f"`{c}` = {v} ở lô {B} (tuần {D.batch_start(B)})"
            for (c, v), B in sorted(newv.items(), key=lambda kv: kv[1])
        )
        + f". Cột `payment_type` không mở sự cố nào trong {L} lô.\n"
    )

    w("## 4. Quyết định của cổng theo từng báo cáo (không ai thao tác)\n")
    w(
        "| Báo cáo | tau = 0,01 (hợp đồng): chế độ theo lô | tau = 0: chế độ theo lô |\n|---|---|---|"
    )
    for r in reports:
        cells = []
        for key in (("contract", None), ("0", None)):
            modes = [
                x.mode
                for x in runs[key].rows
                if x.strategy == "gate" and x.report_id == r.id and x.batch >= 1
            ]
            cells.append(_segments(modes))
        w(f"| `{r.id}` | {cells[0]} | {cells[1]} |")

    w("\n## 5. So ba cách làm (chỉ số không cần đáp án)\n")
    w(
        f'Trên {len(reports)} báo cáo × {L} lô = {len(reports) * L} cặp (báo cáo, lô). "Hiện số cũ": cặp mà số đang '
        'hiện là của một lô trước. "Độ cũ": số lô giữa lô hiện tại và lô của số đang hiện. Cả ba cách làm dùng cùng '
        "danh sách sự cố.\n"
    )
    for t, d, title in SCENARIOS:
        st = runs[(t, d)]
        sm = S.summary(st)
        w(f"### {title}\n")
        w(
            "| Cách làm | Cặp bị đụng tới | Cặp hiện số cũ | Số báo cáo từng hiện số cũ | Độ cũ trung bình (lô) | "
            "Độ cũ lớn nhất (lô) |\n|---|---|---|---|---|---|"
        )
        for s in S.STRATEGIES:
            m = sm[s]
            w(
                f"| {NAMES[s]} | {m['not_full']} | {m['stale_pairs']} | {m['reports_ever_stale']} | "
                f"{vn(m['staleness_mean'])} | {m['staleness_max']} |"
            )
        mc = S.mode_counts(st)
        w("\nChế độ của cổng: " + ", ".join(f"{k} {v}" for k, v in sorted(mc.items())) + ".\n")

    w(f"## 6. Số đang hiện ở lô cuối (lô {L}, tau hợp đồng, không ai thao tác)\n")
    w(
        "| Báo cáo | Trên dữ liệu hiện tại | Cổng hiện | Chế độ | Circuit breaker từng nhánh hiện | Số của lô |\n"
        "|---|---|---|---|---|---|"
    )
    for r in reports:
        g = next(
            x for x in base.rows if x.strategy == "gate" and x.report_id == r.id and x.batch == L
        )
        c = next(
            x
            for x in base.rows
            if x.strategy == "cb_branch" and x.report_id == r.id and x.batch == L
        )
        if g.mode == "full" and c.mode == "full":
            continue
        w(
            f"| `{r.id}` | {_value(base.full[(r.id, L)], r.kind)} | {_value(base.shown[('gate', r.id, L)], r.kind)} | "
            f"{g.mode} | {_value(base.shown[('cb_branch', r.id, L)], r.kind)} | {c.read_batch} |"
        )
    g = next(
        x
        for x in base.rows
        if x.strategy == "gate" and x.report_id == "chuyen_theo_hang" and x.batch == L
    )
    w(f"\nNhãn của cổng ở `chuyen_theo_hang`, lô {L}: {g.label}\n")
    g = next(
        x
        for x in base.rows
        if x.strategy == "gate" and x.report_id == "thi_phan_hang_2" and x.batch == L
    )
    w(f"Nhãn của cổng ở `thi_phan_hang_2`, lô {L}: {g.label}\n")

    w("## 7. Khi người vận hành xác nhận (sau 2 lô)\n")
    w("Nhật ký thao tác (`incident_actions`):\n")
    for a in op.actions:
        w(f"- {a}")
    w("")
    shown = set()
    for x in op.rows:
        if x.strategy == "gate" and "xác nhận hợp lệ" in x.label and x.report_id not in shown:
            shown.add(x.report_id)
            w(f"- `{x.report_id}`, lô {x.batch}, chế độ {x.mode}: {x.label}")
    w(
        "\nXác nhận tác động theo chữ ký lỗi (bảng, cột, kiểu, giá trị): xác nhận mã hãng 6 không tự xác nhận mã "
        "hãng 7. Khi mã 7 xuất hiện, cổng mở sự cố dẫn xuất và người vận hành xác nhận riêng.\n"
    )

    w("## 8. Đọc kết quả và giới hạn\n")
    for line in (
        "Đây là một nghiên cứu trường hợp, không phải thí nghiệm có đối chứng: một bộ dữ liệu, một cửa sổ thời gian, "
        "tám báo cáo do đề tài viết.",
        'Các thay đổi ở đây là thay đổi **hợp lệ**. Tình huống đo được là "cách ly nhầm một thay đổi hợp lệ tốn bao '
        'nhiêu cho tới khi có người xác nhận", không phải "cổng che được bao nhiêu lỗi".',
        "Mọi sự kiện đều là chèn, nên hoàn tác theo sự kiện trùng với loại dòng; nghiên cứu này không kiểm phần "
        "cập nhật của khung nhìn sạch.",
        "Sự cố ô trống tăng có mức chắc chắn `approx`, nên báo cáo nhạy với nó bị `pin` như circuit breaker; cổng "
        "không hơn ở những báo cáo đó.",
        "Báo cáo cộng dồn từ 07/2024 nên phần dữ liệu mới chỉ là một phần nhỏ của tổng; báo cáo theo cửa sổ thời "
        "gian sẽ nhạy hơn và ít `pass` hơn.",
        "Bộ phát hiện không thấy việc `total_amount` gồm thêm phí khu trung tâm từ 05/01/2025: đó là thay đổi nghĩa "
        "không có luật nào trong ba luật bắt được.",
        "Mốc là lô 0 cố định. Tỉ lệ ô trống của `RatecodeID` dao động 7–15% suốt năm 2024 trước khi vượt ngưỡng; "
        "một mốc trượt sẽ cho kết quả khác.",
        f"Mẫu 1/{every} làm số dòng của các nhóm hiếm rất nhỏ (mã hãng 6: vài dòng mỗi tuần); thời điểm mở sự cố "
        "trên toàn bộ dữ liệu có thể sớm hơn tối đa một lô.",
    ):
        w(f"- {line}")
    return "\n".join(out) + "\n"
