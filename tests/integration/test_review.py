"""Giai doan 5: nguoi duyet tren he thong that (sua o Postgres nguon, CDC, kiem lai)."""

import pytest

from contractgate.review import ReviewError

from .helpers import pg

pytestmark = pytest.mark.integration
T = "raw.orders"
TRUTH_SQL = "SELECT CAST(created_at AS DATE) AS ngay, SUM(price) AS doanh_thu FROM orders GROUP BY 1 ORDER BY 1"


def pins(svc):
    return {p.report_id: p for p in svc.state.list_pins()}


def _close(a, b):
    return abs(a - b) <= 1e-3 * max(abs(b), 1)


def test_fix_unit_change_matches_truth_and_second_fix_rejected(svc):
    svc.send_batch("unit_change")
    svc.gate.check_once()
    (inc,) = svc.state.list_incidents()
    assert "doanh_thu_ngay" in pins(svc)
    res = svc.reviewer.fix(inc.incident_id)
    assert res.ok and res.fix_snapshot is not None
    assert res.sql.startswith("UPDATE orders SET price = price / 1000, discount = discount / 1000")
    with pytest.raises(ReviewError):
        svc.reviewer.fix(inc.incident_id)
    assert "doanh_thu_ngay" in pins(svc)  # chua go truoc khi kiem
    svc.gate.check_once()
    assert pins(svc) == {}
    shown = svc.adapter.read_report_result("doanh_thu_ngay")
    truth = pg(TRUTH_SQL, "truth")
    assert len(shown) == len(truth)
    for r, (d, v) in zip(shown, truth, strict=True):
        assert r["ngay"] == d and _close(r["doanh_thu"], v)
        assert r["_trang_thai"] == "Bình thường"


def test_early_release_guard(svc):
    svc.send_batch("unit_change")
    svc.gate.check_once()
    (inc1,) = svc.state.list_incidents()
    svc.send_batch("unit_change")  # lo thu hai, CHUA kiem
    svc.reviewer.fix(inc1.incident_id)
    svc.gate.check_once()
    p = pins(svc)["doanh_thu_ngay"]
    assert inc1.incident_id not in p.incident_ids and len(p.incident_ids) == 1
    inc2 = svc.state.get_incident(p.incident_ids[0])
    svc.reviewer.fix(inc2.incident_id)
    svc.gate.check_once()
    assert "doanh_thu_ngay" not in pins(svc)


def test_accept_new_value_then_drop(svc):
    svc.send_batch("new_value")
    svc.gate.check_once()
    (inc,) = svc.state.list_incidents()
    res = svc.reviewer.accept(inc.incident_id)
    assert res.ok and "HOAN_MOT_PHAN" in svc.allowed_values("status")
    assert pins(svc) == {}

    svc.send_batch("unit_change")
    svc.gate.check_once()
    inc2 = next(i for i in svc.state.list_incidents() if i.drift_type.value == "unit_change")
    ids = [r["order_id"] for r in svc.reviewer.bad_rows(inc2)]
    res = svc.reviewer.drop(inc2.incident_id)
    assert res.ok and res.rows == len(ids)
    left = pg(f"SELECT COUNT(*) FROM orders WHERE order_id IN ({', '.join(map(str, ids))})")[0][0]
    assert left == 0
    svc.gate.check_once()
    assert pins(svc) == {}
