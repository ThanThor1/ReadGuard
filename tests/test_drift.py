from conftest import scenario_rows

from contractgate.core.drift import MIN_ROWS, detect, detect_structural
from contractgate.core.model import DriftType


def _sig(labels):
    return sorted((lb.column, lb.drift_type.value) for lb in labels)


def test_normal_batch_has_no_label(scenario_labels):
    assert scenario_labels["normal"] == []


def test_many_normal_batches_have_no_label(profiles, contract):
    for b in range(5, 25):
        assert detect(scenario_rows("normal", b), profiles, contract).labels == [], b


def test_unit_change_on_price_and_discount(scenario_labels):
    labels = scenario_labels["unit_change"]
    assert _sig(labels) == [("discount", "unit_change"), ("price", "unit_change")]
    assert all(lb.k == 1000 for lb in labels)
    # Ti so trung vi cua mot lo dao dong quanh k; SPEC chi doi hoi nam trong +-25% cua k.
    assert all(750 <= lb.evidence["ti_so"] <= 1250 for lb in labels)


def test_new_value_on_status(scenario_labels):
    labels = scenario_labels["new_value"]
    assert _sig(labels) == [("status", "new_value")]
    assert labels[0].params["new_values"] == ["HOAN_MOT_PHAN"]
    assert 0.2 < labels[0].evidence["ti_le"] < 0.4


def test_null_spike_on_email(scenario_labels):
    labels = scenario_labels["null_spike"]
    assert _sig(labels) == [("customer_email", "null_spike")]


def test_small_batch_not_concluded(profiles, contract):
    rows = scenario_rows("unit_change")[: MIN_ROWS - 1]
    res = detect(rows, profiles, contract)
    assert res.labels == [] and res.insufficient and "Chưa đủ dữ liệu" in res.note


def test_division_detected_as_inverse_factor(profiles, contract):
    rows = scenario_rows("normal")
    for r in rows:
        r["price"] = r["price"] / 100
    labels = detect(rows, profiles, contract).labels
    assert [(lb.column, lb.k) for lb in labels] == [("price", 0.01)]


def test_ratio_outside_tolerance_is_not_unit_change(profiles, contract):
    rows = scenario_rows("normal")
    for r in rows:
        r["price"] = r["price"] * 5  # 5 khong gan 10/100/1000 trong +-25%
    assert [
        lb
        for lb in detect(rows, profiles, contract).labels
        if lb.drift_type is DriftType.UNIT_CHANGE
    ] == []


def test_accepted_value_no_longer_flagged(profiles, contract):
    from contractgate.core.profile import accept_into_profile

    rows = scenario_rows("new_value")
    p2 = dict(profiles)
    p2["status"] = accept_into_profile(profiles["status"], rows, "category", ["HOAN_MOT_PHAN"])
    assert detect(rows, p2, contract).labels == []


def test_structural():
    a = {"order_id": "bigint", "price": "double"}
    assert detect_structural(a, dict(a)) is None
    lb = detect_structural(a, {"order_id": "bigint", "price": "varchar", "x": "int"})
    assert lb.drift_type is DriftType.STRUCTURAL
    assert lb.evidence == {"them": ["x"], "bot": [], "doi_kieu": ["price"]}
