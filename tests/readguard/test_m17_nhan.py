"""M17 (SPEC §21.9): nhãn ghi rõ con số ứng với cách hiểu nào. Không cần Docker.

Kết quả của từng biến thể được dựng tay (như `test_m14_san_pham.py`), để kiểm đúng chữ của nhãn và kiểm rằng chỉ chữ
đổi: chế độ, độ lệch, khoảng giữ như trước M17.
"""

import json
import re

import pytest

from readguard.detect.base import Incident
from readguard.gate.decide import NOT_GUARANTEED, decide_core
from readguard.gate.hypotheses import Hypothesis, default_hypotheses, describe
from readguard.reports.registry import Report

SCHEMA = {
    "orders": {
        "id": "INTEGER",
        "product": "VARCHAR",
        "price": "DOUBLE",
        "qty": "INTEGER",
        "status": "VARCHAR",
    }
}
UNIT = Incident("price@5", "orders", "price", "unit", 5, None, "high", {"factor": 1000})
NEWV = Incident(
    "status@5", "orders", "status", "new_value", 5, None, "exact", {"known_values": ["A", "B"]}
)
SUM_PRICE = "SELECT SUM(price) AS v FROM orders"
# Kết quả theo biến thể: tên giả thuyết → giá trị (scalar) hoặc danh sách dòng (grouped).
FULL = 210734908
DIV = 15146692


def _dec(rep, results, tau, incidents=(UNIT,), n=319, view="revert_event"):
    def get(v):
        name = v.split(":", 2)[-1] if v.startswith("hyp:") else v
        x = results.get(name)
        if x is None:
            return None
        return x if isinstance(x, list) else [{"v": x}]

    stats = {i.incident_id: (False, n, 0) for i in incidents}
    return decide_core(
        rep, 6, list(incidents), get, None, tau, SCHEMA, stats=stats, clean_view=view
    )


def _numbers(text: str) -> list[str]:
    """Các số viết kiểu Việt Nam có trong chữ (bỏ số trong cụm "ghi dư k lần" và "phân vị")."""
    text = re.sub(r"ghi dư [\d.,]+ lần|phân vị \d+% = [\d.,]+|\d+ dòng", "", text)
    return re.findall(r"\d{1,3}(?:\.\d{3})*(?:,\d+)?", text)


def test_sum_don_vi_1000_liet_ke_tung_cach_hieu():
    """Ví dụ của yêu cầu M17: SUM(price), giá nhân 1000 ở 319 dòng, ngưỡng 0,01 → clean."""
    rep = Report("doanh_thu", "shop", "scalar", SUM_PRICE, threshold=0.01)
    d = _dec(rep, {"full": FULL, "div:1000": DIV, "keep": FULL}, 0.01)
    assert d.mode == "clean"
    assert d.label == (
        "Số trên dữ liệu hiện tại, bỏ qua các sự kiện nghi lỗi ở price (319 dòng): dòng bị cập nhật giữ giá trị trước sự kiện, dòng mới chưa được tính. "
        "Nếu không bỏ qua mà hiểu các dòng đó theo từng cách: "
        "nếu các dòng nghi lỗi bị ghi dư 1.000 lần: 15.146.692 · "
        "nếu các dòng nghi lỗi là đúng: 210.734.908."
    )
    assert "các dòng nghi lỗi bị ghi dư 1.000 lần" in d.label
    assert "các dòng nghi lỗi là đúng" in d.label
    assert _numbers(d.label) == ["15.146.692", "210.734.908"]


def test_chi_doi_chu_khong_doi_so():
    """Chế độ, độ lệch, khoảng: đúng như luật §8.4 trước M17 (tính tay)."""
    rep = Report("doanh_thu", "shop", "scalar", SUM_PRICE)
    d = _dec(rep, {"full": FULL, "div:1000": DIV, "keep": FULL}, 0.01)
    assert (d.mode, d.read_batch, d.reason, d.clean_variant) == ("clean", 6, "", "revert_event")
    assert d.max_dev == pytest.approx((FULL - DIV) / FULL)
    assert json.loads(d.range_min) == [{"v": DIV}] and json.loads(d.range_max) == [{"v": FULL}]
    assert d.range_guaranteed is True


def test_pass_liet_ke_va_giu_hau_to_khong_bao_dam():
    """AVG chạm cột lỗi: khoảng không bảo đảm (§21.4), nhãn pass liệt kê rồi giữ nguyên hậu tố."""
    rep = Report("gia_tb", "shop", "scalar", "SELECT AVG(price) AS v FROM orders", threshold=1)
    d = _dec(rep, {"full": 1000.5, "div:1000": 1.5, "keep": 1000.5}, 1.0)
    assert d.mode == "pass" and d.range_guaranteed is False
    assert d.label == (
        "Số trên dữ liệu hiện tại, gồm cả 319 dòng nghi lỗi ở price: mọi cách hiểu các dòng đó cho kết quả lệch không quá mức cho phép. Kết quả theo từng cách hiểu: "
        "nếu các dòng nghi lỗi bị ghi dư 1.000 lần: 1,5 · nếu các dòng nghi lỗi là đúng: 1.000,5"
        + NOT_GUARANTEED
    )


def test_pass_bao_dam_khong_hau_to():
    rep = Report("doanh_thu", "shop", "scalar", SUM_PRICE, threshold=1)
    d = _dec(rep, {"full": FULL, "div:1000": DIV, "keep": FULL}, 1.0)
    assert d.mode == "pass" and d.range_guaranteed is True
    assert not d.label.endswith(NOT_GUARANTEED)
    assert d.label.endswith("nếu các dòng nghi lỗi là đúng: 210.734.908")


def test_clean_loai_dong():
    rep = Report("doanh_thu", "shop", "scalar", SUM_PRICE)
    d = _dec(rep, {"full": FULL, "div:1000": DIV, "keep": FULL}, 0.0, view="drop")
    assert d.label == (
        "Số trên dữ liệu hiện tại, loại hẳn 319 dòng nghi lỗi ở price khỏi phép tính. "
        "Nếu giữ lại và hiểu các dòng đó theo từng cách: "
        "nếu các dòng nghi lỗi bị ghi dư 1.000 lần: 15.146.692 · nếu các dòng nghi lỗi là đúng: 210.734.908."
    )


def test_gia_tri_la_them_muc_giu_nguyen():
    """new_value không có `keep`: khoảng gồm cả `full`, nên nhãn thêm mục "giữ nguyên dữ liệu hiện có"."""
    rep = Report(
        "so_don_a", "shop", "scalar", "SELECT COUNT(*) AS v FROM orders WHERE status = 'A'"
    )
    d = _dec(rep, {"full": 100, "as:A": 130, "as:B": 100, "drop": 100}, 0.0, (NEWV,), n=30)
    assert d.mode == "clean"
    assert d.label.endswith(
        "theo từng cách: nếu giá trị lạ thật ra là A: 130 · nếu giá trị lạ thật ra là B: 100 · "
        "nếu không tính các dòng nghi lỗi: 100 · nếu giữ nguyên dữ liệu hiện có: 100."
    )


def test_hypothesis_overrides_chi_liet_ke_cach_hieu_con_lai():
    rep = Report(
        "so_don_a",
        "shop",
        "scalar",
        "SELECT COUNT(*) AS v FROM orders WHERE status = 'A'",
        hypothesis_overrides={"orders.status": ["as:A"]},
    )
    d = _dec(rep, {"full": 100, "as:A": 130, "as:B": 100, "drop": 100}, 0.0, (NEWV,), n=30)
    assert d.label.endswith(
        "theo từng cách: nếu giá trị lạ thật ra là A: 130 · nếu giữ nguyên dữ liệu hiện có: 100."
    )


def test_bien_the_chua_chay_thi_bo_qua():
    rep = Report("doanh_thu", "shop", "scalar", SUM_PRICE)
    d = _dec(rep, {"full": FULL, "div:1000": DIV}, 0.0)
    assert d.label.endswith(
        "nếu các dòng nghi lỗi bị ghi dư 1.000 lần: 15.146.692 · nếu giữ nguyên dữ liệu hiện có: 210.734.908."
    )


def test_hai_su_co_co_tien_to_cot():
    rep = Report(
        "doanh_thu_a",
        "shop",
        "scalar",
        "SELECT SUM(price) AS v FROM orders WHERE status = 'A'",
    )
    res = {"full": 300, "div:1000": 3, "keep": 300, "as:A": 330, "as:B": 300, "drop": 300}
    d = _dec(rep, res, 0.0, (UNIT, NEWV))
    assert (
        "price: nếu các dòng nghi lỗi bị ghi dư 1.000 lần: 3 · price: nếu các dòng nghi lỗi là đúng: 300"
        in (d.label)
    )
    assert "status: nếu giá trị lạ thật ra là A: 330" in d.label
    assert "giữ nguyên dữ liệu hiện có" not in d.label  # đã có `keep` của price


def test_o_null_viet_trong():
    rep = Report("doanh_thu", "shop", "scalar", SUM_PRICE)
    d = _dec(rep, {"full": FULL, "div:1000": None, "keep": FULL}, 0.0)
    assert "ghi dư 1.000 lần" not in d.label  # biến thể không có kết quả thì bỏ qua
    d = _dec(rep, {"full": FULL, "div:1000": [{"v": None}], "keep": FULL}, 0.0)
    assert "nếu các dòng nghi lỗi bị ghi dư 1.000 lần: trống" in d.label


def test_grouped_giu_nhan_cu():
    rep = Report(
        "theo_sp",
        "shop",
        "grouped",
        "SELECT product, SUM(price) AS v FROM orders GROUP BY product",
        keys=("product",),
    )
    res = {
        "full": [{"product": "x", "v": FULL}],
        "div:1000": [{"product": "x", "v": DIV}],
        "keep": [{"product": "x", "v": FULL}],
    }
    d = _dec(rep, res, 0.0)
    assert d.label == (
        "Số trên dữ liệu hiện tại, bỏ qua các sự kiện nghi lỗi ở price (319 dòng): dòng bị cập nhật giữ giá trị trước sự kiện, dòng mới chưa được tính. "
        "Nếu không bỏ qua mà hiểu các dòng đó theo từng cách, kết quả nằm trong [min theo từng ô; max theo từng ô]."
    )


def test_scalar_hai_cot_so_giu_nhan_cu():
    rep = Report("hai_so", "shop", "scalar", "SELECT SUM(price) AS v, SUM(qty) AS q FROM orders")
    res = {
        "full": [{"v": FULL, "q": 5}],
        "div:1000": [{"v": DIV, "q": 5}],
        "keep": [{"v": FULL, "q": 5}],
    }
    d = _dec(rep, res, 0.0)
    assert d.label.endswith("theo từng cách, kết quả nằm trong [min theo từng ô; max theo từng ô].")


def test_tap_rong_nghia_van_liet_ke():
    """Nhánh tập giả thuyết rỗng nghĩa (§8.4): nhãn clean mới, nối lý do như trước."""
    one = Incident("price@5", "orders", "price", "unit", 5, None, "high", {"factor": 1})
    rep = Report("doanh_thu", "shop", "scalar", SUM_PRICE)
    d = _dec(rep, {"full": FULL, "div:1": FULL, "keep": FULL}, 0.0, (one,))
    assert d.mode == "clean" and d.reason == "no_alternative_hypothesis"
    assert d.label == (
        "Số trên dữ liệu hiện tại, bỏ qua các sự kiện nghi lỗi ở price (319 dòng): dòng bị cập nhật giữ giá trị trước sự kiện, dòng mới chưa được tính. "
        "Nếu không bỏ qua mà hiểu các dòng đó theo từng cách: "
        "nếu các dòng nghi lỗi bị ghi dư 1 lần: 210.734.908 · nếu các dòng nghi lỗi là đúng: 210.734.908."
        " · Không có cách hiểu thay thế (hệ số ước = 1)"
    )


def test_mo_ta_moi_loai_gia_thuyet():
    assert [describe(h) for h in default_hypotheses(UNIT)] == [
        "các dòng nghi lỗi bị ghi dư 1.000 lần",
        "các dòng nghi lỗi là đúng",
    ]
    assert [describe(h) for h in default_hypotheses(NEWV)] == [
        "giá trị lạ thật ra là A",
        "giá trị lạ thật ra là B",
        "không tính các dòng nghi lỗi",
    ]
    nulls = Incident(
        "price@5", "orders", "price", "null_spike", 5, None, "low", {"p05": 0.5, "p95": 1250}
    )
    assert [describe(h) for h in default_hypotheses(nulls)] == [
        "ô trống nhận giá trị thấp (phân vị 5% = 0,5)",
        "ô trống nhận giá trị cao (phân vị 95% = 1.250)",
        "các dòng nghi lỗi là đúng",
    ]
    assert (
        describe(Hypothesis("mul:10", "transform", "x", False)) == "mul:10"
    )  # chưa có mô tả: trả tên
