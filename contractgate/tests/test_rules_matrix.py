"""Ma tran ket luan bat buoc - muc 8.3 cua SPEC. Phai khop 100%. KHONG sua ky vong."""

import pytest

from contractgate.core import rules
from contractgate.core.model import DriftLabel, DriftType, Verdict

S, K, U = Verdict.SAI, Verdict.KHONG_SAI, Verdict.KHONG_CHAC
REPORT_ORDER = [
    "doanh_thu_ngay",
    "so_don_ngay",
    "don_gia_tri_cao",
    "ti_le_khuyen_mai",
    "don_theo_trang_thai",
]

MATRIX = {
    "unit_change": [S, K, S, K, K],
    "new_value": [K, K, K, K, U],
    "null_spike": [K, K, K, K, K],
}


@pytest.mark.parametrize("scenario", list(MATRIX))
def test_matrix_from_detected_labels(scenario, scenario_labels, reports):
    """Nhan lay tu bo phat hien drift tren du lieu cua bo sinh, khong tu dung tay."""
    labels = scenario_labels[scenario]
    assert labels, "kich ban phai co nhan"
    by_id = {r.report_id: r for r in reports}
    got = [
        rules.evaluate(labels, by_id[rid].sql, "raw.orders", rid).verdict for rid in REPORT_ORDER
    ]
    assert got == MATRIX[scenario]


UNIT = [
    DriftLabel("price", DriftType.UNIT_CHANGE, {"k": 1000.0}),
    DriftLabel("discount", DriftType.UNIT_CHANGE, {"k": 1000.0}),
]


@pytest.mark.parametrize(
    "rid,expected", list(zip(REPORT_ORDER, MATRIX["unit_change"], strict=False))
)
def test_matrix_unit_change_hand_labels(rid, expected, reports):
    sql = {r.report_id: r.sql for r in reports}[rid]
    assert rules.evaluate(UNIT, sql).verdict is expected


def test_sum_ratio_is_wrong():
    # U2 -> PARTIAL -> U4b -> U8
    v = rules.evaluate(UNIT, "SELECT SUM(discount) / SUM(price) FROM orders")
    assert v.verdict is S
    for rid in ("U1", "U2", "U4b", "U8"):
        assert rid in v.rule_ids


def test_window_function_is_unsure():
    v = rules.evaluate(
        UNIT, "SELECT order_id, SUM(price) OVER (ORDER BY created_at) AS luy_ke FROM orders"
    )
    assert v.verdict is U and "G2" in v.rule_ids


@pytest.mark.parametrize("rid", REPORT_ORDER)
def test_structural_drift_unsure_for_all_reports(rid, reports):
    sql = {r.report_id: r.sql for r in reports}[rid]
    lb = DriftLabel(None, DriftType.STRUCTURAL, {}, {"them": ["x"], "bot": [], "doi_kieu": []})
    v = rules.evaluate([lb], sql, "raw.orders")
    assert v.verdict is U and v.rule_ids == ["G3"]


def test_trace_example_doanh_thu(reports):
    sql = {r.report_id: r.sql for r in reports}["doanh_thu_ngay"]
    v = rules.evaluate(UNIT, sql)
    assert v.trace == (
        "price của các đơn mới bị nhân 1000 (U1) → SUM(price) trộn đơn cũ và đơn mới (U2, PARTIAL)"
        " → cột đầu ra doanh_thu sai (U8) → SAI"
    )
    assert v.rule_ids == ["U1", "U2", "U8"]


def test_trace_ti_le_cancels(reports):
    sql = {r.report_id: r.sql for r in reports}["ti_le_khuyen_mai"]
    v = rules.evaluate(UNIT, sql)
    assert v.rule_ids == ["U1", "U4", "U2b"]
    assert "triệt tiêu" in v.trace and v.trace.endswith("KHÔNG SAI")


def test_trace_new_value_group_by(reports, scenario_labels):
    sql = {r.report_id: r.sql for r in reports}["don_theo_trang_thai"]
    v = rules.evaluate(scenario_labels["new_value"], sql)
    assert v.rule_ids == ["N1"] and "HOAN_MOT_PHAN" in v.trace
