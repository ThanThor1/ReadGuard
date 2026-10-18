"""Giai doan 3: adapter Iceberg + vong kiem B1-B8 tren he thong that."""

import pytest

from contractgate.core.model import Verdict

pytestmark = pytest.mark.integration
T = "raw.orders"


def pins(svc):
    return {p.report_id: p for p in svc.state.list_pins()}


def test_unit_change_one_check(svc):
    base = svc.state.get_checked_snapshot(T)
    snap = svc.send_batch("unit_change")["snapshot_id"]
    # Truoc check_once, moc chua doi.
    assert svc.state.get_checked_snapshot(T) == base
    assert pins(svc) == {}
    svc.gate.check_once()
    assert svc.state.get_checked_snapshot(T) == snap
    (inc,) = svc.state.list_incidents()
    assert sorted(inc.columns) == ["discount", "price"] and inc.params["k"] == 1000
    v = {x.report_id: x.verdict for x in svc.state.list_verdicts(inc.incident_id)}
    assert v == {
        "doanh_thu_ngay": Verdict.SAI,
        "so_don_ngay": Verdict.KHONG_SAI,
        "don_gia_tri_cao": Verdict.SAI,
        "ti_le_khuyen_mai": Verdict.KHONG_SAI,
        "don_theo_trang_thai": Verdict.KHONG_SAI,
    }
    p = pins(svc)
    assert p["doanh_thu_ngay"].state == "hold" and p["doanh_thu_ngay"].snapshot_id == base
    assert p["don_gia_tri_cao"].state == "warn"
    # Snapshot dang ghim duoc gan tag bao ve.
    assert base in svc.adapter.protected_snapshots(T)

    # Them 2 lo normal roi kiem: doanh_thu_ngay van ghim, thieu 3 lo.
    svc.send_batch("normal")
    svc.send_batch("normal")
    svc.gate.check_once()
    p = pins(svc)["doanh_thu_ngay"]
    assert p.snapshot_id == base
    assert svc.gate.missing_batches(p) == 3


def test_null_spike_low_priority_no_pin(svc):
    svc.send_batch("null_spike")
    svc.gate.check_once()
    assert pins(svc) == {}
    (inc,) = svc.state.list_incidents()
    assert inc.drift_type.value == "null_spike" and inc.priority == "thap"


def test_changed_rows_and_run_sql_at(svc):
    before = svc.state.get_checked_snapshot(T)
    snap = svc.send_batch("normal")["snapshot_id"]
    rows = svc.adapter.changed_rows(T, before, snap)
    assert 100 <= len(rows) <= 150 and "_cdc_ts" in rows[0]
    a = svc.adapter.run_sql_at("SELECT COUNT(*) AS n FROM orders", T, before)[0]["n"]
    b = svc.adapter.run_sql_at("SELECT COUNT(*) AS n FROM orders", T, snap)[0]["n"]
    assert b - a == len(rows)
    with_cte = "WITH x AS (SELECT price FROM orders) SELECT COUNT(*) AS n FROM x"
    assert svc.adapter.run_sql_at(with_cte, T, snap)[0]["n"] == b


def test_consistency_group_held_and_released_together(svc):
    """SPEC v2 giai doan 3: doanh_thu_ngay bi giu thi so_don_ngay (cung nhom) giu o cung snapshot."""
    base = svc.state.get_checked_snapshot(T)
    svc.send_batch("unit_change")
    svc.gate.check_once()
    p = pins(svc)
    assert p["doanh_thu_ngay"].snapshot_id == p["so_don_ngay"].snapshot_id == base
    assert p["so_don_ngay"].state == "hold"
    assert p["doanh_thu_ngay"].incident_ids == p["so_don_ngay"].incident_ids
    out = svc.adapter.read_report_result("so_don_ngay")
    assert {r["_trang_thai"] for r in out} == {"Tạm giữ"} and "theo nhóm" in out[0]["_ly_do"]
    seq = {r["snapshot_id"]: r["seq"] for r in svc.state.list_snapshots_seen(T)}
    assert {r["_tinh_den_lo"] for r in out} == {seq[base]}
    (inc,) = svc.state.list_incidents()
    svc.source_fix(inc.incident_id, "sua")
    svc.gate.check_once()
    p = pins(svc)
    assert "doanh_thu_ngay" not in p and "so_don_ngay" not in p
    last = {r["report_id"]: r for r in svc.state.list_renders()[-5:]}
    assert last["doanh_thu_ngay"]["snapshot_id"] == last["so_don_ngay"]["snapshot_id"]
