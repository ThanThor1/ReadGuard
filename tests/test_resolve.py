"""core/resolve.py (SPEC 3.2 muc 8.1): dong nghi loi (B5) va kiem lai sau khi nguon sua (B8)."""

import random

from conftest import scenario_rows

from contractgate.core.drift import detect
from contractgate.core.model import DriftLabel, DriftType, Incident
from contractgate.core.resolve import all_clean, check_rows, recheck_sql, suspect_rows

UNIT = [
    DriftLabel("price", DriftType.UNIT_CHANGE, {"k": 1000.0}),
    DriftLabel("discount", DriftType.UNIT_CHANGE, {"k": 1000.0}),
]


def _inc(drift_type, columns, row_keys, **params):
    return Incident(
        "raw.orders", 2, 1, columns, drift_type, params, {}, [], "khan", row_keys=row_keys
    )


def _scale(rows, ids, k):
    return [
        {**r, "price": r["price"] * k, "discount": r["discount"] * k} if r["order_id"] in ids else r
        for r in rows
    ]


def test_unit_change_all_rows_of_drifted_batch_are_suspect(profiles, contract):
    rows = scenario_rows("unit_change")
    labels = detect(rows, profiles, contract).labels
    assert {lb.column for lb in labels} == {"price", "discount"}
    assert suspect_rows(rows, labels, profiles, contract) == sorted(r["order_id"] for r in rows)


def test_no_false_suspect_on_normal_rows(normal_rows, profiles, contract):
    for labels in (
        UNIT,
        [DriftLabel("status", DriftType.NEW_VALUE, {"new_values": ["HOAN_MOT_PHAN"]})],
    ):
        assert suspect_rows(normal_rows, labels, profiles, contract) == []


def test_mixed_batch_only_bad_rows_in_row_keys(profiles, contract):
    clean = scenario_rows("normal")
    rng = random.Random(3)
    bad = {r["order_id"] for r in clean if rng.random() < 0.5}
    rows = _scale(clean, bad, 1000)
    assert suspect_rows(rows, UNIT, profiles, contract) == sorted(bad)
    # new_value tron: chi dong co gia tri ngoai allowed.
    nv = [{**r, "status": "HOAN_MOT_PHAN"} if r["order_id"] in bad else r for r in clean]
    labels = [DriftLabel("status", DriftType.NEW_VALUE, {"new_values": ["HOAN_MOT_PHAN"]})]
    assert suspect_rows(nv, labels, profiles, contract) == sorted(bad)


def test_divided_unit_and_null_and_structural(profiles, contract):
    clean = scenario_rows("normal")
    ids = {r["order_id"] for r in clean[:20]}
    rows = _scale(clean, ids, 0.001)
    lab = [DriftLabel("price", DriftType.UNIT_CHANGE, {"k": 0.001})]
    assert suspect_rows(rows, lab, profiles, contract) == sorted(ids)
    nulls = [{**r, "customer_email": None} if r["order_id"] in ids else r for r in clean]
    lab = [DriftLabel("customer_email", DriftType.NULL_SPIKE, {})]
    got = set(suspect_rows(nulls, lab, profiles, contract))
    assert ids <= got and len(got - ids) <= 3  # vai don sach von khong co email (~1%)
    lab = [DriftLabel(None, DriftType.STRUCTURAL, {})]
    assert suspect_rows(rows, lab, profiles, contract) == []


def test_all_clean_unit_change_modes(profiles, contract):
    clean = scenario_rows("normal")
    ids = sorted(r["order_id"] for r in clean)
    then = _scale(clean, set(ids), 1000)
    inc = _inc(DriftType.UNIT_CHANGE, ["price", "discount"], ids, k=1000.0)
    # sua: chia lai k -> sach
    fixed = _scale(then, set(ids), 1 / 1000)
    assert all_clean(inc, fixed, profiles, contract, then)
    # sua_mot_phan: nua dau da chia, nua sau van nhan 1000
    half = set(ids[: len(ids) // 2])
    part = _scale(then, half, 1 / 1000)
    chk = check_rows(inc, part, profiles, contract, then)
    assert not chk.ok and sorted(chk.dirty) == ids[len(ids) // 2 :]
    assert "vẫn lỗi" in chk.summary
    # sua_nham: chia k/10 -> van gap 10 lan
    wrong = _scale(then, set(ids), 1 / 100)
    assert not all_clean(inc, wrong, profiles, contract, then)
    # khong ai sua: dong van nhu luc loi
    assert not all_clean(inc, then, profiles, contract, then)
    # xoa het, hoac xoa mot phan + sua phan con lai
    assert all_clean(inc, [], profiles, contract, then)
    mixed = [r for r in fixed if r["order_id"] not in half]
    chk = check_rows(inc, mixed, profiles, contract, then)
    assert chk.ok and len(chk.deleted) == len(half)


def test_all_clean_new_value_null_spike(profiles, contract):
    rows = scenario_rows("normal")[:10]
    ids = [r["order_id"] for r in rows]
    inc = _inc(DriftType.NEW_VALUE, ["status"], ids, new_values=["HOAN_MOT_PHAN"])
    assert all_clean(inc, rows, profiles, contract)
    assert not all_clean(
        inc, [{**rows[0], "status": "HOAN_MOT_PHAN"}, *rows[1:]], profiles, contract
    )
    inc = _inc(DriftType.NULL_SPIKE, ["customer_email"], ids)
    filled = [{**r, "customer_email": r["customer_email"] or "a@b.vn"} for r in rows]
    assert all_clean(inc, filled, profiles, contract)
    assert not all_clean(inc, [{**filled[0], "customer_email": None}], profiles, contract)


def test_never_auto_close_empty_or_structural(profiles, contract):
    empty = _inc(DriftType.UNIT_CHANGE, ["price"], [], k=1000.0)
    chk = check_rows(empty, [], profiles, contract)
    assert not chk.ok and "không có dòng nghi lỗi" in chk.reason
    st = _inc(DriftType.STRUCTURAL, [], [1, 2])
    assert not all_clean(st, [], profiles, contract)


def test_recheck_sql(contract):
    inc = _inc(DriftType.UNIT_CHANGE, ["price", "discount"], [3, 5], k=1000.0)
    assert recheck_sql(inc, contract) == (
        "SELECT order_id, price, discount FROM orders WHERE order_id IN (3, 5)"
    )
