from contractgate.core import decide
from contractgate.core.model import DriftLabel, DriftType, Pin, Report

UNIT = [
    DriftLabel("price", DriftType.UNIT_CHANGE, {"k": 1000.0}, {"median_moi": 300000}),
    DriftLabel("discount", DriftType.UNIT_CHANGE, {"k": 1000.0}, {"median_moi": 30000}),
]
HOLD = Report("r_hold", "x", "SELECT SUM(price) FROM orders", "hold")
WARN = Report("r_warn", "y", "SELECT SUM(price) FROM orders", "warn")
SAFE = Report("r_safe", "z", "SELECT COUNT(*) FROM orders", "hold")


def test_unit_change_same_k_is_one_incident():
    ds = decide.decide(UNIT, [HOLD, WARN, SAFE], "raw.orders")
    assert len(ds) == 1
    d = ds[0]
    assert d.group.columns == ["price", "discount"]
    assert d.affected == ["r_hold", "r_warn"] and d.priority == "khan"
    inc = decide.make_incident(d, "raw.orders", 111, 100, "t")
    assert inc.columns == ["price", "discount"] and inc.params == {"k": 1000.0}
    assert set(inc.evidence) == {"price", "discount"}


def test_null_spike_low_priority():
    lb = [DriftLabel("customer_email", DriftType.NULL_SPIKE, {"null_rate": 0.4})]
    (d,) = decide.decide(lb, [HOLD, SAFE], "raw.orders")
    assert d.affected == [] and d.priority == "thap"


def test_pin_hold_uses_checked_and_keeps_old_snapshot():
    p = decide.next_pin(None, HOLD, 1, checked_snapshot=500)
    assert p == Pin("r_hold", "hold", 500, [1])
    p2 = decide.next_pin(p, HOLD, 2, checked_snapshot=777)
    assert p2.snapshot_id == 500 and p2.incident_ids == [1, 2]


def test_pin_warn_has_no_snapshot():
    assert decide.next_pin(None, WARN, 3, 500) == Pin("r_warn", "warn", None, [3])


def test_release():
    p = Pin("r", "hold", 5, [1, 2])
    assert decide.release(p, 1) == Pin("r", "hold", 5, [2])
    assert decide.release(Pin("r", "hold", 5, [2]), 2) is None
