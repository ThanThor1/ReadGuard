"""Thu tu bat buoc (muc 10): B5 va B6 xong TRUOC B7. Tiem loi giua chung de kiem."""

import pytest
from memsys import MemSystem, T


def _fail_on(s, method, nth=1):
    orig = getattr(s.state, method)
    calls = {"n": 0}

    def boom(*a, **k):
        calls["n"] += 1
        if calls["n"] == nth:
            raise RuntimeError(f"chết giữa chừng ở {method}")
        return orig(*a, **k)

    setattr(s.state, method, boom)
    return lambda: setattr(s.state, method, orig)


@pytest.mark.parametrize(
    "method,nth",
    [
        ("add_incident", 1),  # B5
        ("add_verdict", 3),  # B5, giua cac ket luan
        ("set_pin", 1),  # B6, ghim lan 1
        ("set_pin", 3),  # B6, buoc ghim theo nhom
        ("set_checked_snapshot", 1),  # B7
    ],
)
def test_crash_before_b7_never_moves_mark_and_no_duplicate(method, nth):
    s = MemSystem()
    base = s.init()
    s.send("unit_change")
    restore = _fail_on(s, method, nth)
    with pytest.raises(RuntimeError):
        s.gate.check_once()
    # Mot buoc truoc B7 hong -> moc KHONG tien (bao cao chi bi giu thua, khong doc snapshot sai).
    assert s.state.get_checked_snapshot(T) == base
    if method != "set_checked_snapshot":
        # B5 + B6 cung giao dich: khong de lai ho so ma chua ghim.
        assert s.state.list_incidents() == [] and s.state.list_pins() == []
    restore()
    s.gate.check_once()
    assert s.state.get_checked_snapshot(T) != base
    assert len(s.state.list_incidents()) == 1  # khong co ho so trung
    p = {x.report_id: x for x in s.state.list_pins()}
    assert set(p) == {"doanh_thu_ngay", "so_don_ngay", "don_gia_tri_cao"}
    assert p["doanh_thu_ngay"].snapshot_id == p["so_don_ngay"].snapshot_id == base
