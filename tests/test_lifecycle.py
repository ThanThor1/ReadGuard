"""Vong doi tam giu (SPEC v3 muc 11.1, buoc B8b): het han giu sau N lo, ca nhom chuyen cung luc."""

from dataclasses import replace

from memsys import MemSystem, T, make_reviewer

from contractgate import publish
from contractgate.core import decide
from contractgate.core.model import Pin, Report

GROUP = ("doanh_thu_ngay", "so_don_ngay")


def make(n=None):
    """n: han giu cho moi bao cao (None = mac dinh 10 cua reports.yaml); n nho cho test nhanh."""
    holder = {}
    s = MemSystem(publisher=lambda: publish.refresh_all(holder["s"].lake, holder["s"].state, T))
    holder["s"] = s
    if n is not None:
        s.reports = [replace(r, hold_max_batches=n) for r in s.reports]
    s.init()
    return s


def pins(s):
    return {p.report_id: p for p in s.state.list_pins()}


def seq_of(s, sid):
    return next(r["seq"] for r in s.state.list_snapshots_seen(T) if r["snapshot_id"] == sid)


def test_hold_expires_exactly_after_n_batches_whole_group():
    s = make()
    drift = s.send("unit_change")
    s.gate.check_once()
    p = pins(s)
    assert p["doanh_thu_ngay"].state == "hold" and p["doanh_thu_ngay"].reason == "luat"
    assert p["so_don_ngay"].state == "hold" and p["so_don_ngay"].reason == "nhom"
    assert p["doanh_thu_ngay"].pinned_seq == seq_of(s, drift) == p["so_don_ngay"].pinned_seq
    for i in range(1, 10):  # lo 1..9 sau drift: van giu
        s.send("normal")
        res = s.gate.check_once()
        assert res.processed[-1].expired == [], i
        assert {pins(s)[g].state for g in GROUP} == {"hold"}, i
    s.send("normal")  # lo thu 10 sau drift: het han
    res = s.gate.check_once()
    assert sorted(res.processed[-1].expired) == sorted(GROUP)
    p = pins(s)
    for g in GROUP:
        assert p[g].state == "warn" and p[g].reason == "het_han" and p[g].snapshot_id is None
    assert any(e["step"] == "B8b" and "Cảnh báo" in e["message"] for e in s.state.list_events())
    out = s.lake.read_report_result("doanh_thu_ngay")
    assert out[0]["_trang_thai"] == "Cảnh báo"
    assert out[0]["_ly_do"].startswith("Đã giữ quá 10 lô")
    assert "price của các đơn mới bị nhân 1000" in out[0]["_ly_do"]
    # So don: het han cung luc, ly do lay tu bao cao cung nhom.
    sd = s.lake.read_report_result("so_don_ngay")
    assert sd[0]["_trang_thai"] == "Cảnh báo" and "Doanh thu theo ngày" in sd[0]["_ly_do"]
    # Lo sau: khong het han lan nua.
    s.send("normal")
    assert s.gate.check_once().processed[-1].expired == []


def test_fix_before_expiry_releases_normally():
    s = make(n=4)
    rv = make_reviewer(s)
    s.send("unit_change")
    s.gate.check_once()
    for _ in range(2):
        s.send("normal")
        s.gate.check_once()
    (inc,) = s.state.list_incidents()
    assert rv.fix(inc.incident_id).ok
    res = s.gate.check_once()
    assert pins(s) == {} and res.processed[-1].expired == []
    for _ in range(3):  # qua moc N = 4 tinh tu lo drift: khong co gi het han
        s.send("normal")
        assert s.gate.check_once().processed[-1].expired == []
    out = s.lake.read_report_result("doanh_thu_ngay")
    assert out[0]["_trang_thai"] == "Bình thường" and out[0]["_ly_do"] == ""


def test_expired_pin_stays_warning_on_new_incident():
    s = make(n=2)
    s.send("unit_change")
    s.gate.check_once()
    for _ in range(2):
        s.send("normal")
        s.gate.check_once()
    assert pins(s)["doanh_thu_ngay"].reason == "het_han"
    # Drift tiep (backend chua sua): moc da kiem chua dong drift cu, khong duoc giu lai o do.
    s.send("unit_change")
    s.gate.check_once()
    p = pins(s)
    for g in GROUP:
        assert p[g].state == "warn" and p[g].reason == "het_han"
    assert len(p["doanh_thu_ngay"].incident_ids) == 2


def test_per_report_limit_and_infinite():
    # Moi bao cao N = 2, rieng nhom ban_hang_ngay N = vo han: giu toi khi co nguoi xu ly.
    s = make(n=2)
    s.reports = [
        replace(r, hold_max_batches=float("inf")) if r.report_id in GROUP else r for r in s.reports
    ]
    for r in s.reports:
        s.state.upsert_report(r)
    s.send("unit_change")
    s.gate.check_once()
    for _ in range(4):
        s.send("normal")
        s.gate.check_once()
    assert {pins(s)[g].state for g in GROUP} == {"hold"}


def test_expire_holds_pure():
    a = Report("a", "A", "SELECT 1", "hold", group_id="g", hold_max_batches=3)
    b = Report("b", "B", "SELECT 1", "warn", group_id="g")
    ps = {
        "a": Pin("a", "hold", 10, [1], pinned_seq=5, reason="luat"),
        "b": Pin("b", "hold", 10, [1], pinned_seq=5, reason="nhom"),
    }

    def limit(r):
        return r.hold_max_batches if r.hold_max_batches is not None else 10

    assert decide.expire_holds([a, b], ps, 7, limit, lambda i: True) == []
    out = decide.expire_holds([a, b], ps, 8, limit, lambda i: True)
    assert {(p.report_id, p.state, p.reason) for p in out} == {
        ("a", "warn", "het_han"),
        ("b", "warn", "het_han"),
    }
    # Ho so da xu ly (khong con cho_duyet): khong het han.
    assert decide.expire_holds([a, b], ps, 20, limit, lambda i: False) == []
