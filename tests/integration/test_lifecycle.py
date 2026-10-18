"""Phan 2 (SPEC v3 muc 11.1, B8b) tren he thong that: het han giu sau N = 10 lo; sua truoc han thi go
ghim binh thuong."""

import pytest

pytestmark = pytest.mark.integration
GROUP = ("doanh_thu_ngay", "so_don_ngay")


def pins(svc):
    return {p.report_id: p for p in svc.state.list_pins()}


def test_unit_change_unfixed_expires_at_10th_batch_whole_group(svc):
    assert svc.gate.hold_max_default == 10
    svc.send_batch("unit_change")
    svc.gate.check_once()
    p = pins(svc)
    assert {p[g].state for g in GROUP} == {"hold"}
    pinned = p["doanh_thu_ngay"].pinned_seq
    assert p["so_don_ngay"].pinned_seq == pinned and p["so_don_ngay"].reason == "nhom"
    for i in range(1, 10):
        svc.send_batch("normal")
        res = svc.gate.check_once()
        assert res.processed[-1].expired == [], i
        assert {pins(svc)[g].state for g in GROUP} == {"hold"}, i
    svc.send_batch("normal")  # lo thu 10 sau lo drift
    res = svc.gate.check_once()
    last = res.processed[-1]
    assert last.seq - pinned == 10
    assert sorted(last.expired) == sorted(GROUP)
    p = pins(svc)
    for g in GROUP:
        assert p[g].state == "warn" and p[g].reason == "het_han"
    out = svc.adapter.read_report_result("doanh_thu_ngay")
    assert {r["_trang_thai"] for r in out} == {"Cảnh báo"}
    assert out[0]["_ly_do"].startswith("Đã giữ quá 10 lô")
    assert out[0]["_tinh_den_lo"] == last.seq  # dang hien so moi nhat (da kiem, chua sua)
    sd = svc.adapter.read_report_result("so_don_ngay")
    assert {r["_trang_thai"] for r in sd} == {"Cảnh báo"}
    # Snapshot ghim cu khong con ghim nao tro toi: tag bao ve da go.
    assert svc.adapter.protected_snapshots("raw.orders") == []


def test_fix_before_expiry_releases_whole_group(svc):
    svc.send_batch("unit_change")
    svc.gate.check_once()
    for _ in range(3):
        svc.send_batch("normal")
        svc.gate.check_once()
    (inc,) = svc.state.list_incidents()
    assert svc.reviewer.fix(inc.incident_id).ok
    res = svc.gate.check_once()
    assert res.processed[-1].expired == [] and pins(svc) == {}
    for g in GROUP:
        out = svc.adapter.read_report_result(g)
        assert {r["_trang_thai"] for r in out} == {"Bình thường"}
    assert not any(
        e["step"] == "B8b" and "Cảnh báo" in e["message"] for e in svc.state.list_events()
    )
