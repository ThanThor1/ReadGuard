import pytest
from memsys import MemSystem, T, make_reviewer

from contractgate.review import ReviewError


def pins(s):
    return {p.report_id: p for p in s.state.list_pins()}


def setup(scenario):
    s = MemSystem()
    s.init()
    s.send(scenario)
    s.gate.check_once()
    (inc,) = s.state.list_incidents()
    return s, make_reviewer(s), inc


def test_fix_unit_change_then_check_releases():
    s, rv, inc = setup("unit_change")
    res = rv.fix(inc.incident_id)
    assert res.ok and res.fix_snapshot is not None and res.rows > 100
    assert s.state.get_incident(inc.incident_id).status == "da_sua"
    assert pins(s)  # chi go o B8
    s.gate.check_once()
    assert pins(s) == {}
    # Gia tri sau sua bang ban sach.
    got = s.lake.run_sql_at("SELECT SUM(price) AS t FROM orders", T, s.lake.latest(T))[0]["t"]
    want = sum(r["price"] for r in s.truth.values())
    assert abs(got - want) / want < 1e-6


def test_fix_twice_rejected():
    _s, rv, inc = setup("unit_change")
    rv.fix(inc.incident_id)
    with pytest.raises(ReviewError):
        rv.fix(inc.incident_id)


def test_null_spike_not_fixable():
    _s, rv, inc = setup("null_spike")
    with pytest.raises(ReviewError, match="Không sửa được"):
        rv.fix(inc.incident_id)


def test_new_value_fix_requires_valid_map_to():
    s, rv, inc = setup("new_value")
    with pytest.raises(ReviewError, match="Cần chọn"):
        rv.fix(inc.incident_id)
    with pytest.raises(ReviewError, match="không thuộc allowed"):
        rv.fix(inc.incident_id, map_to="XYZ")
    res = rv.fix(inc.incident_id, map_to="REFUNDED")
    assert res.ok
    s.gate.check_once()
    assert pins(s) == {}


def test_accept_new_value_adds_allowed_and_releases_now():
    s, rv, inc = setup("new_value")
    assert pins(s)
    res = rv.accept(inc.incident_id)
    assert "Chủ báo cáo cần tự sửa SQL" in res.notes[0]
    assert "HOAN_MOT_PHAN" in rv.allowed("status")
    assert pins(s) == {}
    # Lo new_value tiep theo khong con bi gan nhan.
    s.send("new_value")
    s.gate.check_once()
    assert len(s.state.list_incidents()) == 1


def test_drop_deletes_and_releases_after_check():
    s, rv, inc = setup("unit_change")
    n_before = len(s.lake.rows_at(T, s.lake.latest(T)))
    res = rv.drop(inc.incident_id)
    assert res.ok and "XÓA" in res.notes[0]
    assert len(s.lake.rows_at(T, s.lake.latest(T))) == n_before - res.rows
    s.gate.check_once()
    assert pins(s) == {}
    assert s.state.get_incident(inc.incident_id).status == "da_bo"


def test_timeout_then_late_snapshot_adopted():
    s = MemSystem()
    s.init()
    s.send("unit_change")
    s.gate.check_once()
    (inc,) = s.state.list_incidents()
    rv = make_reviewer(s, timeout_fail=True)
    res = rv.fix(inc.incident_id)
    assert not res.ok and "CDC" in res.message
    assert s.state.get_incident(inc.incident_id).status == "da_sua"
    s.gate.check_once()
    assert s.state.get_incident(inc.incident_id).fix_snapshot is not None
    assert pins(s) == {}
