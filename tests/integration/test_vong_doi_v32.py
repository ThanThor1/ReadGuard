"""Bang tinh huong giai doan 5 (SPEC 3.2 muc 15) tren he thong that.

Doi nguon do pipeline/generator.apply_source_fix dong vai (ghi Postgres nguon, CDC mang sang Iceberg).
Moi test kiem them: khong co ket noi nao tu ContractGate (ngoai pipeline/) toi database nguon.
"""

import inspect

import psycopg
import pytest
from fastapi.testclient import TestClient

from contractgate.api import create_app
from contractgate.core.model import DriftType
from contractgate.pipeline import generator
from contractgate.pipeline.generator import PgConfig

from .helpers import pg

pytestmark = pytest.mark.integration
T = "raw.orders"
GROUP = ("doanh_thu_ngay", "so_don_ngay")
TRUTH_SQL = "SELECT CAST(created_at AS DATE) AS ngay, SUM(price) AS doanh_thu FROM orders GROUP BY 1 ORDER BY 1"


@pytest.fixture(autouse=True)
def source_guard(monkeypatch):
    """Ghi lai moi ket noi toi database nguon ma ngan goi co ma ContractGate ngoai pipeline/."""
    real = psycopg.connect
    seen: list[str] = []
    src = f"dbname={PgConfig().source_db}"

    def spy(conninfo="", *a, **k):
        if src in str(conninfo):
            files = [f.filename for f in inspect.stack()]
            ours = [f for f in files if "/src/contractgate/" in f]
            if ours and not any("/src/contractgate/pipeline/" in f for f in ours):
                seen.append(ours[0])
        return real(conninfo, *a, **k)

    monkeypatch.setattr(psycopg, "connect", spy)
    yield
    assert seen == [], f"ContractGate kết nối database nguồn từ: {seen}"


def pins(svc):
    return {p.report_id: p for p in svc.state.list_pins()}


def fix_params(inc):
    return {"drift_type": inc.drift_type.value, "columns": inc.columns, **inc.params}


def drift(svc, scenario="unit_change", **kw):
    svc.send_batch(scenario, **kw)
    svc.gate.check_once()
    return svc.state.list_incidents()[-1]


def fix(svc, inc, mode):
    before = svc.snapshot_ids()
    generator.apply_source_fix(inc.row_keys, mode, fix_params(inc))
    svc.wait_new_snapshot(before)
    return svc.gate.check_once()


def _close(a, b):
    return abs(a - b) <= 1e-3 * max(abs(b), 1)


def assert_revenue_matches_truth(svc):
    shown = svc.adapter.read_report_result("doanh_thu_ngay")
    truth = pg(TRUTH_SQL, "truth")
    assert len(shown) == len(truth)
    for r, (d, v) in zip(shown, truth, strict=True):
        assert r["ngay"] == d and _close(r["doanh_thu"], v)
        assert r["_trang_thai"] == "Bình thường"


def test_sua_tu_dong_sach_bang_dap_an(svc):
    inc = drift(svc)
    assert set(GROUP) <= set(pins(svc))
    fix(svc, inc, "sua")
    inc = svc.state.get_incident(inc.incident_id)
    assert inc.status == "tu_dong_sach" and inc.fix_snapshot is not None
    assert pins(svc) == {}
    assert_revenue_matches_truth(svc)


def test_xoa_tu_dong_sach(svc):
    inc = drift(svc)
    n = len(inc.row_keys)
    fix(svc, inc, "xoa")
    assert svc.state.get_incident(inc.incident_id).status == "tu_dong_sach"
    assert pins(svc) == {}
    ids = ", ".join(map(str, inc.row_keys))
    assert pg(f"SELECT COUNT(*) FROM orders WHERE order_id IN ({ids})")[0][0] == 0
    assert n > 100
    assert_revenue_matches_truth(svc)


def test_sua_mot_phan_van_ghim(svc):
    inc = drift(svc)
    res = fix(svc, inc, "sua_mot_phan")
    assert res.processed[-1].status == "clean"  # snapshot sua "sach": B8 cu se tha som o day
    assert svc.state.get_incident(inc.incident_id).status == "cho_duyet"
    assert {pins(svc)[g].state for g in GROUP} == {"hold"}


def test_sua_nham_van_ghim(svc):
    inc = drift(svc)
    fix(svc, inc, "sua_nham")
    assert svc.state.get_incident(inc.incident_id).status == "cho_duyet"
    assert pins(svc)["doanh_thu_ngay"].state == "hold"


def test_chi_lo_normal_van_ghim_roi_het_han(svc):
    inc = drift(svc)
    for i in range(1, 10):
        svc.send_batch("normal")
        res = svc.gate.check_once()
        assert res.processed[-1].status == "clean", i
        assert {pins(svc)[g].state for g in GROUP} == {"hold"}, i
    svc.send_batch("normal")
    svc.gate.check_once()
    p = pins(svc)
    assert {(p[g].state, p[g].reason) for g in GROUP} == {("warn", "het_han")}
    assert svc.state.get_incident(inc.incident_id).status == "cho_duyet"


def test_lo_tron_new_value(svc):
    info = svc.send_batch("new_value", ti_le_loi=0.5)
    svc.gate.check_once()
    (inc,) = svc.state.list_incidents()
    assert inc.drift_type is DriftType.NEW_VALUE
    lo, hi = info["start_id"], info["start_id"] + info["n_orders"]
    batch = pg(
        f"SELECT order_id, status, price FROM orders WHERE order_id >= {lo} AND order_id < {hi}"
    )
    bad = {r[0] for r in batch if r[1] == "HOAN_MOT_PHAN"}
    assert 0 < len(bad) < 0.3 * len(batch)
    assert set(inc.row_keys) == bad
    good = {r[0]: r for r in batch if r[0] not in bad}
    fix(svc, inc, "sua")
    assert svc.state.get_incident(inc.incident_id).status == "tu_dong_sach"
    assert pins(svc) == {}
    after = pg(
        f"SELECT order_id, status, price FROM orders WHERE order_id >= {lo} AND order_id < {hi}"
    )
    assert {r[0]: r for r in after if r[0] in good} == good


def test_lo_tron_unit_change_bo_sot(svc):
    svc.send_batch("unit_change", ti_le_loi=0.5)
    res = svc.gate.check_once()
    assert res.processed[-1].labels == [] and svc.state.list_incidents() == []


def test_hai_ho_so_sua_ho_so_dau_van_ghim(svc):
    inc1 = drift(svc)
    inc2 = drift(svc)
    assert pins(svc)["doanh_thu_ngay"].incident_ids == [inc1.incident_id, inc2.incident_id]
    fix(svc, inc1, "sua")
    assert svc.state.get_incident(inc1.incident_id).status == "tu_dong_sach"
    p = pins(svc)["doanh_thu_ngay"]
    assert p.state == "hold" and p.incident_ids == [inc2.incident_id]
    fix(svc, inc2, "sua")
    assert pins(svc) == {}
    assert_revenue_matches_truth(svc)


def test_het_han_roi_nguon_moi_sua(svc):
    inc = drift(svc)
    for _ in range(10):
        svc.send_batch("normal")
        svc.gate.check_once()
    assert {pins(svc)[g].reason for g in GROUP} == {"het_han"}
    fix(svc, inc, "sua")
    assert svc.state.get_incident(inc.incident_id).status == "tu_dong_sach"
    assert pins(svc) == {}
    for g in GROUP:
        out = svc.adapter.read_report_result(g)
        assert {r["_trang_thai"] for r in out} == {"Bình thường"}
        assert {r["_ly_do"] for r in out} == {""}


def test_tha_new_value_va_ghi_chu(svc):
    c = TestClient(create_app(svc, start_auto=False))
    inc = drift(svc, "new_value")
    iid = inc.incident_id
    before = svc.state.list_pins()
    assert before
    r = c.post(
        f"/api/incidents/{iid}/notes", json={"nguoi_ghi": "Dũng", "noi_dung": "Đã gọi đội app"}
    )
    assert r.status_code == 200
    assert svc.state.get_incident(iid).status == "cho_duyet" and svc.state.list_pins() == before
    url = f"/api/incidents/{iid}/release"
    assert c.post(url, json={"ghi_chu": "", "xac_nhan": True}).status_code == 400
    assert c.post(url, json={"ghi_chu": "Đội nguồn chủ động thêm trạng thái"}).status_code == 400
    assert svc.state.list_pins() == before
    r = c.post(url, json={"ghi_chu": "Đội nguồn chủ động thêm trạng thái", "xac_nhan": True})
    assert r.status_code == 200
    assert "HOAN_MOT_PHAN" in svc.allowed_values("status")
    assert svc.state.list_pins() == []
    assert svc.state.get_incident(iid).status == "da_tha"
    assert c.post(url, json={"ghi_chu": "lần hai", "xac_nhan": True}).status_code == 409
    assert [n["noi_dung"] for n in svc.state.list_notes(iid)] == [
        "Đã gọi đội app",
        "Đội nguồn chủ động thêm trạng thái",
    ]
