"""Giai doan 7 tren he thong that: dap an tu database `truth` (Postgres)."""

import pytest

pytestmark = pytest.mark.integration


def test_unit_change_baselines_real(svc):
    svc.send_batch("unit_change")
    svc.gate.check_once()
    (inc,) = svc.state.list_incidents()
    b = svc.baselines(inc)
    assert b["truly_wrong"] == ["doanh_thu_ngay", "don_gia_tri_cao"]
    rows = {r["key"]: (r["held"], r["false_hold"], r["missed"]) for r in b["rows"]}
    assert rows == {"B1": (5, 3, 0), "B4": (3, 1, 0), "ContractGate": (2, 0, 0)}
    cmp = svc.compare_reports()
    assert cmp["doanh_thu_ngay"]["without"]["wrong"] and not cmp["doanh_thu_ngay"]["shown"]["wrong"]
    assert not cmp["ti_le_khuyen_mai"]["without"]["wrong"]
