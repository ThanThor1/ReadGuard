"""Bang tinh huong giai doan 5 (SPEC 3.2 muc 15) tren he thong bo nho, khong can Docker.

Doi nguon do MemSystem.source_fix dong vai (cung bon che do voi pipeline/generator.apply_source_fix);
ContractGate chi duoc kiem lai dung cac dong trong row_keys (B8), khong sua du lieu.
"""

from dataclasses import replace

import psycopg
import pytest
from fastapi.testclient import TestClient
from memsys import MemService, MemSystem, MemTruth, T

from contractgate import publish
from contractgate.api import create_app
from contractgate.core.model import DriftType

GROUP = ("doanh_thu_ngay", "so_don_ngay")


@pytest.fixture(autouse=True)
def no_source_writes(monkeypatch):
    """Moi tinh huong: ContractGate khong mo ket noi nao toi Postgres (he bo nho khong can)."""

    def boom(*a, **k):
        raise AssertionError(f"ContractGate mở kết nối Postgres: {a} {k}")

    monkeypatch.setattr(psycopg, "connect", boom)


def make(n=None):
    holder = {}
    s = MemSystem(publisher=lambda: publish.refresh_all(holder["s"].lake, holder["s"].state, T))
    holder["s"] = s
    if n is not None:
        s.reports = [replace(r, hold_max_batches=n) for r in s.reports]
    s.init()
    return s


def pins(s):
    return {p.report_id: p for p in s.state.list_pins()}


def fix_params(inc):
    return {"drift_type": inc.drift_type.value, "columns": inc.columns, **inc.params}


def drift(s, scenario="unit_change", **kw):
    s.send(scenario, **kw)
    s.gate.check_once()
    return s.state.list_incidents()[-1]


def fix(s, inc, mode):
    s.source_fix(inc.row_keys, mode, fix_params(inc))
    return s.gate.check_once()


def assert_matches_truth(s, report_id):
    rep = next(r for r in s.reports if r.report_id == report_id)
    shown = s.lake.read_report_result(report_id)
    truth = MemTruth(s).run(rep.sql)
    assert len(shown) == len(truth)
    for a, b in zip(shown, truth, strict=True):
        for k, v in b.items():
            if isinstance(v, float):
                assert abs(a[k] - v) <= 1e-6 * max(abs(v), 1), (k, a[k], v)
            else:
                assert a[k] == v, (k, a[k], v)
        assert a["_trang_thai"] == "Bình thường"


def test_unit_change_sua_tu_dong_sach_bang_dap_an():
    s = make()
    inc = drift(s)
    assert set(GROUP) <= set(pins(s))
    res = fix(s, inc, "sua")
    inc = s.state.get_incident(inc.incident_id)
    assert inc.status == "tu_dong_sach" and inc.closed_at
    assert inc.fix_snapshot == res.processed[-1].snapshot_id
    assert pins(s) == {}
    assert_matches_truth(s, "doanh_thu_ngay")


def test_unit_change_xoa_tu_dong_sach():
    s = make()
    inc = drift(s)
    fix(s, inc, "xoa")
    assert s.state.get_incident(inc.incident_id).status == "tu_dong_sach"
    assert pins(s) == {}
    assert_matches_truth(s, "doanh_thu_ngay")


def test_unit_change_sua_mot_phan_van_ghim():
    s = make()
    inc = drift(s)
    base = pins(s)["doanh_thu_ngay"].snapshot_id
    res = fix(s, inc, "sua_mot_phan")
    # Phan thay doi cua snapshot sua (nua so don da chia lai) sach: B8 cu se go ghim o day.
    assert res.processed[-1].status == "clean"
    assert s.state.get_incident(inc.incident_id).status == "cho_duyet"
    p = pins(s)
    assert {p[g].state for g in GROUP} == {"hold"} and p["doanh_thu_ngay"].snapshot_id == base


def test_sua_mot_phan_roi_sua_tu_tha():
    # Kich ban muc 16 buoc 8: doi nguon sua thieu, roi sua not phan con lai.
    s = make()
    inc = drift(s)
    fix(s, inc, "sua_mot_phan")
    assert pins(s)
    fix(s, inc, "sua")
    assert s.state.get_incident(inc.incident_id).status == "tu_dong_sach"
    assert pins(s) == {} and len(s.state.list_incidents()) == 1
    assert_matches_truth(s, "doanh_thu_ngay")


def test_unit_change_sua_nham_van_ghim():
    s = make()
    inc = drift(s)
    fix(s, inc, "sua_nham")
    assert s.state.get_incident(inc.incident_id).status == "cho_duyet"
    assert inc.incident_id in pins(s)["doanh_thu_ngay"].incident_ids
    assert pins(s)["doanh_thu_ngay"].state == "hold"


def test_unit_change_chi_lo_normal_van_ghim_roi_het_han():
    s = make(n=3)
    inc = drift(s)
    for _ in range(2):
        s.send("normal")
        res = s.gate.check_once()
        assert res.processed[-1].status == "clean"
        assert {pins(s)[g].state for g in GROUP} == {"hold"}
        assert s.state.get_incident(inc.incident_id).status == "cho_duyet"
    s.send("normal")
    s.gate.check_once()
    p = pins(s)
    assert {(p[g].state, p[g].reason) for g in GROUP} == {("warn", "het_han")}
    assert s.state.get_incident(inc.incident_id).status == "cho_duyet"


def test_lo_tron_new_value_chi_dong_loi_vao_row_keys_roi_tu_tha():
    s = make()
    start = s.next_id
    sid = s.send("new_value", ti_le_loi=0.5)
    s.gate.check_once()
    (inc,) = s.state.list_incidents()
    assert inc.drift_type is DriftType.NEW_VALUE
    batch = [r for r in s.lake.rows_at(T, sid) if start <= r["order_id"] < s.next_id]
    bad = {r["order_id"] for r in batch if r["status"] == "HOAN_MOT_PHAN"}
    assert 0 < len(bad) < 0.3 * len(batch)
    assert set(inc.row_keys) == bad
    good = {r["order_id"]: r for r in batch if r["order_id"] not in bad}
    fix(s, inc, "sua")
    assert s.state.get_incident(inc.incident_id).status == "tu_dong_sach"
    assert pins(s) == {}
    now = {r["order_id"]: r for r in s.lake.rows_at(T, s.lake.latest(T))}
    assert all(now[i] == r for i, r in good.items())


def test_lo_tron_unit_change_khong_co_nhan_thi_khong_co_ho_so():
    # Gioi han 11.3 muc 2: nua lo nhan 1000 lam median lech it, bo phat hien (dong bang) bo sot.
    s = make()
    start = s.next_id
    sid = s.send("unit_change", ti_le_loi=0.5)
    res = s.gate.check_once()
    batch = [r for r in s.lake.rows_at(T, sid) if start <= r["order_id"] < s.next_id]
    scaled = sum(1 for r in batch if r["price"] > 5 * s.truth[r["order_id"]]["price"])
    assert 0.3 * len(batch) < scaled < 0.7 * len(batch)
    assert res.processed[-1].labels == [] and s.state.list_incidents() == []
    assert pins(s) == {}


def test_hai_ho_so_sua_ho_so_dau_van_ghim():
    s = make()
    inc1 = drift(s)
    inc2 = drift(s)
    assert inc1.incident_id != inc2.incident_id
    assert pins(s)["doanh_thu_ngay"].incident_ids == [inc1.incident_id, inc2.incident_id]
    fix(s, inc1, "sua")
    assert s.state.get_incident(inc1.incident_id).status == "tu_dong_sach"
    assert s.state.get_incident(inc2.incident_id).status == "cho_duyet"
    p = pins(s)
    assert p["doanh_thu_ngay"].state == "hold"
    assert p["doanh_thu_ngay"].incident_ids == [inc2.incident_id]
    fix(s, inc2, "sua")
    assert pins(s) == {}
    assert_matches_truth(s, "doanh_thu_ngay")


def test_het_han_roi_nguon_moi_sua():
    s = make(n=2)
    inc = drift(s)
    for _ in range(2):
        s.send("normal")
        s.gate.check_once()
    assert {pins(s)[g].reason for g in GROUP} == {"het_han"}
    fix(s, inc, "sua")
    assert s.state.get_incident(inc.incident_id).status == "tu_dong_sach"
    assert pins(s) == {}
    for g in GROUP:
        out = s.lake.read_report_result(g)
        assert out[0]["_trang_thai"] == "Bình thường" and out[0]["_ly_do"] == ""


# ---- Tha va Ghi chu qua API (muc 11, 14) -----------------------------------------------------


@pytest.fixture
def client():
    svc = MemService()
    c = TestClient(create_app(svc, start_auto=False))
    assert c.post("/api/reset").status_code == 200
    c.svc = svc
    return c


def _drift_api(c, scenario):
    c.post("/api/batch", json={"scenario": scenario})
    c.post("/api/check-step")
    return c.get("/api/state").json()["incidents"][0]


def test_tha_new_value_co_ghi_chu(client):
    inc = _drift_api(client, "new_value")
    iid = inc["id"]
    assert client.svc.state.list_pins()
    url = f"/api/incidents/{iid}/release"
    for body in (
        {"ghi_chu": "", "xac_nhan": True},
        {"ghi_chu": "   ", "xac_nhan": True},
        {"ghi_chu": "Đội nguồn xác nhận thêm trạng thái"},
        {"ghi_chu": "Đội nguồn xác nhận thêm trạng thái", "xac_nhan": False},
    ):
        assert client.post(url, json=body).status_code == 400, body
    assert client.svc.state.get_incident(iid).status == "cho_duyet"
    assert client.svc.state.list_pins()
    r = client.post(url, json={"ghi_chu": "Đội nguồn xác nhận thêm trạng thái", "xac_nhan": True})
    assert r.status_code == 200
    assert "HOAN_MOT_PHAN" in client.svc.allowed_values("status")
    assert client.svc.state.list_pins() == []
    got = client.svc.state.get_incident(iid)
    assert got.status == "da_tha" and got.closed_at
    notes = client.svc.state.list_notes(iid)
    assert [n["noi_dung"] for n in notes] == ["Đội nguồn xác nhận thêm trạng thái"]
    r2 = client.post(url, json={"ghi_chu": "lần hai", "xac_nhan": True})
    assert r2.status_code == 409


def test_ghi_chu_khong_doi_trang_thai_khong_go_ghim(client):
    inc = _drift_api(client, "unit_change")
    iid = inc["id"]
    before = client.svc.state.list_pins()
    r = client.post(
        f"/api/incidents/{iid}/notes",
        json={"nguoi_ghi": "Dũng", "noi_dung": "15h đã gọi đội app, bên đó xác nhận bug"},
    )
    assert r.status_code == 200
    rows = client.get("/api/internals").json()["incident_notes"]
    assert [(x["incident_id"], x["nguoi_ghi"], x["noi_dung"]) for x in rows] == [
        (iid, "Dũng", "15h đã gọi đội app, bên đó xác nhận bug")
    ]
    assert client.svc.state.get_incident(iid).status == "cho_duyet"
    assert client.svc.state.list_pins() == before
    assert client.post(f"/api/incidents/{iid}/notes", json={"noi_dung": ""}).status_code == 400
