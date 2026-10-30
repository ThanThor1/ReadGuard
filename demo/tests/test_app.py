"""Trang Dieu khien demo (SPEC 3.3 muc 14.2) noi voi ContractGate that (trong bo nho) qua HTTP API."""

from contractgate.api import create_app as contractgate_app
from fastapi.testclient import TestClient
from memdemo import HeThongNho, MemTruth

from cgdemo import app as demo_app
from cgdemo import dieu_khien


def make():
    svc = HeThongNho()
    svc.reset()
    cg = dieu_khien.ContractGate(client=TestClient(contractgate_app(svc, start_auto=False)))
    c = TestClient(demo_app.create_app(cg, adapter=svc.adapter, dap_an=MemTruth(svc)))
    return svc, cg, c


def test_demo_page_compares_with_truth_and_baselines():
    svc, cg, c = make()
    page = c.get("/")
    assert page.status_code == 200 and "Điều khiển demo" in page.text
    assert c.get("/static/app.js").status_code == 200
    svc.send_batch("unit_change")
    cg.c.post("/api/check-step")
    d = c.get("/api/demo").json()
    assert d["contractgate"]["ok"] and d["contractgate"]["initialized"]
    cards = {r["report_id"]: r for r in d["reports"]}
    dt = cards["doanh_thu_ngay"]
    assert dt["status"] == "hold" and dt["prediction"]["verdict"] == "sai"
    assert dt["compare"]["without"]["wrong"] is True and dt["compare"]["shown"]["wrong"] is False
    (inc,) = d["incidents"]
    rows = d["baselines"][str(inc["id"])]["rows"]
    got = {r["key"]: (r["held"], r["false_hold"], r["missed"]) for r in rows}
    assert got == {"B1": (5, 3, 0), "B4": (3, 1, 0), "ContractGate": (2, 0, 0)}


def test_buttons_validate_then_act_as_outside_systems(monkeypatch):
    svc, cg, c = make()
    called = []

    def fake_fix(row_keys, mode, params):
        called.append(("fix", row_keys, mode, params))
        return {"n_updated": len(row_keys), "n_deleted": 0, "message": "ok"}

    def fake_send(scenario, ti_le_loi=1.0):
        called.append(("lo", scenario, ti_le_loi))
        return {"scenario": scenario, "n_orders": 0}

    monkeypatch.setattr(dieu_khien.nguon, "apply_source_fix", fake_fix)
    monkeypatch.setattr(dieu_khien.nguon, "send_batch", fake_send)
    assert c.post("/api/lo", json={"scenario": "bogus"}).status_code == 400
    assert c.post("/api/sua-nguon", json={"incident_id": 1, "mode": "bogus"}).status_code == 400
    assert c.post("/api/sua-nguon", json={"incident_id": 999, "mode": "sua"}).status_code == 404
    assert called == []

    svc.send_batch("unit_change")
    cg.c.post("/api/check-step")
    iid = cg.state()["incidents"][0]["id"]
    assert c.post("/api/sua-nguon", json={"incident_id": iid, "mode": "sua"}).status_code == 200
    (_, row_keys, mode, params) = called[0]
    # row_keys va tham so lay qua HTTP API cua ContractGate, khong doc so sach cua no.
    assert row_keys == svc.state.get_incident(iid).row_keys and mode == "sua"
    assert params["drift_type"] == "unit_change" and params["k"] == 1000.0
    assert c.post("/api/lo", json={"scenario": "normal", "ti_le_loi": 0.5}).status_code == 200
    assert called[1] == ("lo", "normal", 0.5)


def test_contractgate_down_page_still_answers():
    class Down(dieu_khien.ContractGate):
        def state(self):
            raise ConnectionError("không kết nối được")

    c = TestClient(demo_app.create_app(Down()))
    d = c.get("/api/demo").json()
    assert d["contractgate"]["ok"] is False and "không kết nối được" in d["contractgate"]["error"]
