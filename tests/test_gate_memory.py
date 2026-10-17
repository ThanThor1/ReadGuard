"""Vong kiem B1-B8 tren adapter bo nho (cung kich ban voi test integration giai doan 3)."""

from memsys import MemSystem, T

from contractgate.core.model import Verdict


def pins(sys):
    return {p.report_id: p for p in sys.state.list_pins()}


def test_mark_not_moved_before_check():
    s = MemSystem()
    base = s.init()
    s.send("unit_change")
    assert s.state.get_checked_snapshot(T) == base


def test_unit_change_matrix_and_pins_khong_nhom():
    """Cấu hình không nhóm (P3a), KHÔNG phải hành vi chính: chỉ báo cáo có kết luận Sai/Không chắc
    bị ghim. Hành vi chính (có nhóm nhất quán, SPEC v2 mục 9.1) ở tests/test_groups.py."""
    s = MemSystem(groups=False)
    base = s.init()
    snap = s.send("unit_change")
    res = s.gate.check_once()
    assert [p.status for p in res.processed] == ["drift"]
    assert s.state.get_checked_snapshot(T) == snap
    (inc,) = s.state.list_incidents()
    assert inc.drift_type.value == "unit_change" and sorted(inc.columns) == ["discount", "price"]
    assert inc.priority == "khan" and inc.status == "cho_duyet"
    v = {x.report_id: x.verdict for x in s.state.list_verdicts(inc.incident_id)}
    assert v == {
        "doanh_thu_ngay": Verdict.SAI,
        "so_don_ngay": Verdict.KHONG_SAI,
        "don_gia_tri_cao": Verdict.SAI,
        "ti_le_khuyen_mai": Verdict.KHONG_SAI,
        "don_theo_trang_thai": Verdict.KHONG_SAI,
    }
    p = pins(s)
    assert set(p) == {"doanh_thu_ngay", "don_gia_tri_cao"}
    assert p["doanh_thu_ngay"].state == "hold" and p["doanh_thu_ngay"].snapshot_id == base
    assert p["don_gia_tri_cao"].state == "warn" and p["don_gia_tri_cao"].snapshot_id is None


def test_two_more_normal_batches_keep_pin_missing_three():
    s = MemSystem()
    base = s.init()
    s.send("unit_change")
    s.gate.check_once()
    s.send("normal")
    s.send("normal")
    res = s.gate.check_once()
    assert [p.status for p in res.processed] == ["clean", "clean"]
    p = pins(s)["doanh_thu_ngay"]
    assert p.snapshot_id == base
    assert s.gate.missing_batches(p) == 3


def test_null_spike_no_pin_low_priority():
    s = MemSystem()
    s.init()
    s.send("null_spike")
    s.gate.check_once()
    assert pins(s) == {}
    (inc,) = s.state.list_incidents()
    assert inc.drift_type.value == "null_spike" and inc.priority == "thap" and inc.affected == []


def test_new_value_warns_status_report():
    s = MemSystem()
    s.init()
    s.send("new_value")
    s.gate.check_once()
    assert (
        set(pins(s)) == {"don_theo_trang_thai"} and pins(s)["don_theo_trang_thai"].state == "warn"
    )


def test_multiple_snapshots_processed_in_order_each_logged():
    s = MemSystem()
    s.init()
    a = s.send("normal")
    b = s.send("unit_change")
    res = s.gate.check_once()
    assert [p.snapshot_id for p in res.processed] == [a, b]
    steps = [e["step"] for e in s.state.list_events()]
    for st in ("B1", "B2", "B3", "B4", "B5", "B6", "B7", "B8"):
        assert st in steps
    # Ghim hold tro ve snapshot da kiem truoc b, tuc la a.
    assert pins(s)["doanh_thu_ngay"].snapshot_id == a


def test_no_new_snapshot():
    s = MemSystem()
    s.init()
    assert s.gate.check_once().message == "Không có snapshot mới"
    assert s.state.list_events()[-1]["message"] == "Không có snapshot mới"


def test_structural_drift_unsure_all():
    s = MemSystem()
    s.init()
    cols = dict(s.lake.table_columns(T, s.lake.latest(T)))
    cols["coupon"] = "VARCHAR"
    s.lake.commit(T, [], columns=cols)
    s.gate.check_once()
    (inc,) = s.state.list_incidents()
    assert inc.drift_type.value == "structural"
    assert {v.verdict for v in s.state.list_verdicts(inc.incident_id)} == {Verdict.KHONG_CHAC}
    assert len(pins(s)) == 5


def test_b8_release_only_after_fix_snapshot_clean():
    s = MemSystem()
    s.init()
    s.send("unit_change")
    s.gate.check_once()
    (inc,) = s.state.list_incidents()
    # Mo phong Sua: chia lai k o nguon, CDC tao snapshot sua.
    rows = s.lake.changed_rows(T, inc.prev_snapshot, inc.snapshot_id)
    fixed = [{**r, "price": r["price"] / 1000, "discount": r["discount"] / 1000} for r in rows]
    fix = s.lake.commit(T, fixed)
    s.state.update_incident(inc.incident_id, status="da_sua", fix_snapshot=fix)
    assert pins(s)  # chua go truoc khi kiem
    s.gate.check_once()
    assert pins(s) == {}


def test_early_release_guard_second_incident_keeps_pin():
    s = MemSystem()
    s.init()
    s.send("unit_change")
    s.gate.check_once()
    (inc1,) = s.state.list_incidents()
    s.send("unit_change")  # lo drift thu hai, chua kiem
    rows = s.lake.changed_rows(T, inc1.prev_snapshot, inc1.snapshot_id)
    fix = s.lake.commit(
        T, [{**r, "price": r["price"] / 1000, "discount": r["discount"] / 1000} for r in rows]
    )
    s.state.update_incident(inc1.incident_id, status="da_sua", fix_snapshot=fix)
    s.gate.check_once()
    p = pins(s)["doanh_thu_ngay"]
    assert inc1.incident_id not in p.incident_ids and len(p.incident_ids) == 1
