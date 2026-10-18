"""pipeline/generator.py (SPEC 3.2 muc 6.4): lo tron ti_le_loi va plan_source_fix bon che do."""

from datetime import timedelta

import pytest

from contractgate.pipeline.generator import FIRST_DAY, make_batch, plan_source_fix


def _batch(scenario, **kw):
    return make_batch(1000, FIRST_DAY + timedelta(days=5), scenario, batch_no=5, **kw)


def test_default_ti_le_loi_keeps_old_sequence():
    # Chuoi ngau nhien cu (truoc 3.2) da duoc dung de tinh moi so trong NOTES: khong duoc doi.
    for sc in ("normal", "unit_change", "new_value", "null_spike"):
        assert _batch(sc) == _batch(sc, ti_le_loi=1.0)
    src, clean = _batch("unit_change")
    assert all(s["price"] == round(c["price"] * 1000, 1) for s, c in zip(src, clean, strict=True))


def test_mixed_batch_touches_only_a_share():
    src, clean = _batch("unit_change", ti_le_loi=0.5)
    scaled = sum(s["price"] != c["price"] for s, c in zip(src, clean, strict=True))
    assert 0.35 * len(src) < scaled < 0.65 * len(src)
    src, _ = _batch("new_value", ti_le_loi=0.5)
    share = sum(r["status"] == "HOAN_MOT_PHAN" for r in src) / len(src)
    assert 0.07 < share < 0.25
    assert _batch("unit_change", ti_le_loi=0.0)[0] == _batch("normal")[0]
    with pytest.raises(ValueError):
        _batch("unit_change", ti_le_loi=1.5)


def test_plan_source_fix_modes():
    src, clean = _batch("unit_change")
    cur = {r["order_id"]: r for r in src}
    truth = {r["order_id"]: r for r in clean}
    ids = sorted(cur)
    p = {"drift_type": "unit_change", "columns": ["price", "discount"], "k": 1000.0}
    up, de = plan_source_fix(cur, truth, ids, "sua", p)
    assert de == [] and len(up) == len(ids)
    assert all(abs(r["price"] - truth[r["order_id"]]["price"]) < 1e-6 for r in up)
    up, _ = plan_source_fix(cur, truth, ids, "sua_mot_phan", p)
    assert [r["order_id"] for r in up] == ids[: len(ids) // 2]
    up, _ = plan_source_fix(cur, truth, ids, "sua_nham", p)
    assert all(abs(r["price"] - 10 * truth[r["order_id"]]["price"]) < 1e-6 for r in up)
    assert plan_source_fix(cur, truth, [*ids, 999_999], "xoa", p) == ([], ids)
    # Sua mot phan roi Sua (kich ban muc 16, buoc 8): nua da sua khong bi chia lan hai.
    half, _ = plan_source_fix(cur, truth, ids, "sua_mot_phan", p)
    after = {**cur, **{r["order_id"]: r for r in half}}
    up, _ = plan_source_fix(after, truth, ids, "sua", p)
    assert [r["order_id"] for r in up] == ids[len(ids) // 2 :]
    assert (
        plan_source_fix({**after, **{r["order_id"]: r for r in up}}, truth, ids, "sua", p)[0] == []
    )
    # new_value / null_spike: doi nguon tra ve gia tri dung cua don.
    nv, nclean = _batch("new_value")
    cur = {r["order_id"]: r for r in nv}
    truth = {r["order_id"]: r for r in nclean}
    bad = [i for i, r in cur.items() if r["status"] == "HOAN_MOT_PHAN"]
    up, _ = plan_source_fix(
        cur, truth, bad, "sua", {"drift_type": "new_value", "columns": ["status"]}
    )
    assert {r["status"] for r in up} <= {"PAID", "SHIPPED", "CANCELLED", "REFUNDED"}
    with pytest.raises(ValueError, match="đổi đơn vị"):
        plan_source_fix(
            cur, truth, bad, "sua_nham", {"drift_type": "new_value", "columns": ["status"]}
        )
    with pytest.raises(ValueError, match="Cột không hợp lệ"):
        plan_source_fix(cur, truth, bad, "sua", {"drift_type": "new_value", "columns": ["x; DROP"]})
    with pytest.raises(ValueError, match="cấu trúc"):
        plan_source_fix(cur, truth, bad, "sua", {"drift_type": "structural", "columns": []})
