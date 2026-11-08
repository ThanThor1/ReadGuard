"""Giai đoạn 7: đáp án thật và baseline. Số liệu unit_change phải đúng mục 12 (thuộc demo/, SPEC 3.3)."""

from memdemo import HeThongNho, MemTruth, T

from cgdemo import truth


def make(scenario):
    svc = HeThongNho()
    svc.reset()
    svc.send_batch(scenario)
    svc.gate.check_once()
    return svc


def baselines(svc, inc):
    return truth.baselines(inc, svc.adapter, MemTruth(svc), T, svc.state.list_reports())


def compare(svc):
    reports = svc.state.list_reports()
    shown = {r.report_id: svc.state.get_published(r.report_id)["snapshot_id"] for r in reports}
    return truth.compare_reports(svc.adapter, reports, shown, MemTruth(svc), T)


def test_baselines_unit_change_match_spec():
    svc = make("unit_change")
    (inc,) = svc.state.list_incidents()
    b = baselines(svc, inc)
    assert b["truly_wrong"] == ["doanh_thu_ngay", "don_gia_tri_cao"]
    rows = {r["key"]: r for r in b["rows"]}
    assert (rows["B1"]["held"], rows["B1"]["false_hold"]) == (5, 3)
    assert (rows["B4"]["held"], rows["B4"]["false_hold"]) == (3, 1)
    assert rows["B4"]["held_reports"] == ["doanh_thu_ngay", "don_gia_tri_cao", "ti_le_khuyen_mai"]
    assert (
        rows["ContractGate"]["held"],
        rows["ContractGate"]["false_hold"],
        rows["ContractGate"]["missed"],
    ) == (2, 0, 0)


def test_compare_lines():
    svc = make("unit_change")
    cmp = compare(svc)
    # Nếu không có ContractGate: doanh thu sai (nhân 1000), số đơn đúng.
    assert cmp["doanh_thu_ngay"]["without"]["wrong"] is True
    assert cmp["so_don_ngay"]["without"]["wrong"] is False
    assert cmp["ti_le_khuyen_mai"]["without"]["wrong"] is False
    # ContractGate cho xem: số cũ đúng với đáp án của cùng tập đơn.
    assert cmp["doanh_thu_ngay"]["shown"]["wrong"] is False
    # Báo cáo cảnh báo hiện số mới (sai) kèm cờ.
    assert cmp["don_gia_tri_cao"]["shown"]["wrong"] is True


def test_null_spike_nothing_truly_wrong():
    svc = make("null_spike")
    (inc,) = svc.state.list_incidents()
    b = baselines(svc, inc)
    assert b["truly_wrong"] == []
    rows = {r["key"]: r for r in b["rows"]}
    assert rows["ContractGate"]["held"] == 0 and rows["B4"]["held"] == 0 and rows["B1"]["held"] == 5


def test_differs_rules():
    a = [{"d": "2026-01-01", "v": 100.0}, {"d": "2026-01-02", "v": 50.0}]
    assert not truth.differs(list(reversed(a)), a)
    assert not truth.differs([{"d": "2026-01-01", "v": 100.05}, a[1]], a)  # < 0,1%
    assert truth.differs([{"d": "2026-01-01", "v": 100.2}, a[1]], a)  # > 0,1%
    assert truth.differs(a[:1], a)  # tập dòng khác
    assert not truth.differs([{"x": None}], [{"x": None}])


def test_memtruth_filter():
    svc = HeThongNho()
    svc.reset()
    t = MemTruth(svc)
    n_all = t.run("SELECT COUNT(*) AS n FROM orders")[0]["n"]
    assert t.run("SELECT COUNT(*) AS n FROM orders", [1, 2, 3])[0]["n"] == 3 and n_all > 500
