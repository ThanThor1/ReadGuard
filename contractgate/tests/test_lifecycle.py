"""Vòng đời tạm giữ (SPEC v3 mục 11.1, bước B8b): hết hạn giữ sau N lô, cả nhóm chuyển cùng lúc."""

from dataclasses import replace

from memsys import MemSystem, T

from contractgate import publish
from contractgate.core import decide
from contractgate.core.model import Pin, Report

GROUP = ("doanh_thu_ngay", "so_don_ngay")


def make(n=None):
    """n: hạn giữ cho mọi báo cáo (None = mặc định 10 của reports.yaml); n nhỏ cho test nhanh."""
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
    for i in range(1, 10):  # lô 1..9 sau drift: vẫn giữ
        s.send("normal")
        res = s.gate.check_once()
        assert res.processed[-1].expired == [], i
        assert {pins(s)[g].state for g in GROUP} == {"hold"}, i
    s.send("normal")  # lô thứ 10 sau drift: hết hạn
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
    # Số đơn: hết hạn cùng lúc, lý do lấy từ báo cáo cùng nhóm.
    sd = s.lake.read_report_result("so_don_ngay")
    assert sd[0]["_trang_thai"] == "Cảnh báo" and "Doanh thu theo ngày" in sd[0]["_ly_do"]
    # Lô sau: không hết hạn lần nữa.
    s.send("normal")
    assert s.gate.check_once().processed[-1].expired == []


def test_expired_pin_stays_warning_on_new_incident():
    s = make(n=2)
    s.send("unit_change")
    s.gate.check_once()
    for _ in range(2):
        s.send("normal")
        s.gate.check_once()
    assert pins(s)["doanh_thu_ngay"].reason == "het_han"
    # Drift tiếp (backend chưa sửa): mốc đã kiểm chứa dòng drift cũ, không được giữ lại ở đó.
    s.send("unit_change")
    s.gate.check_once()
    p = pins(s)
    for g in GROUP:
        assert p[g].state == "warn" and p[g].reason == "het_han"
    assert len(p["doanh_thu_ngay"].incident_ids) == 2


def test_per_report_limit_and_infinite():
    # Mọi báo cáo N = 2, riêng nhóm ban_hang_ngay N = vô hạn: giữ tới khi có người xử lý.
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
    # Hồ sơ đã xử lý (không còn cho_duyet): không hết hạn.
    assert decide.expire_holds([a, b], ps, 20, limit, lambda i: False) == []
