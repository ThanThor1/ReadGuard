"""Moi route muc 14, test bang TestClient tren he thong bo nho (khong can Docker)."""

import pytest
from fastapi.testclient import TestClient
from memsys import MemService

from contractgate.api import create_app


@pytest.fixture
def client():
    svc = MemService()
    app = create_app(svc, start_auto=False)
    c = TestClient(app)
    assert c.post("/api/reset").status_code == 200
    c.svc = svc
    return c


def test_index_and_static(client):
    r = client.get("/")
    assert r.status_code == 200 and "ContractGate" in r.text
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/style.css").status_code == 200


def test_state_shape(client):
    st = client.get("/api/state").json()
    assert st["auto"] is False and len(st["reports"]) == 5
    assert all(r["status"] == "ok" for r in st["reports"])
    assert sum(1 for s in st["timeline"] if s["is_mark"]) == 1
    assert isinstance(st["checked_snapshot"], str)  # id lon gui dang chuoi
    assert any(e["step"] == "INIT" for e in st["events"])


def test_full_flow_unit_change(client):
    assert client.post("/api/batch", json={"scenario": "bogus"}).status_code == 400
    r = client.post("/api/batch", json={"scenario": "unit_change"})
    assert r.status_code == 200 and r.json()["n_orders"] >= 100
    st = client.get("/api/state").json()
    assert st["timeline"][-1]["status"] == "chua_kiem"
    r = client.post("/api/check-step").json()
    assert r["processed"][0]["status"] == "drift"
    st = client.get("/api/state").json()
    cards = {c["report_id"]: c for c in st["reports"]}
    assert (
        cards["doanh_thu_ngay"]["status"] == "hold"
        and cards["doanh_thu_ngay"]["status_vi"] == "Tạm giữ"
    )
    assert cards["don_gia_tri_cao"]["status"] == "warn"
    assert cards["ti_le_khuyen_mai"]["status"] == "ok"
    assert cards["doanh_thu_ngay"]["prediction"]["verdict"] == "sai"
    (inc,) = st["incidents"]
    assert inc["priority"] == "khan" and inc["can_fix"]

    ex = client.get(f"/api/incidents/{inc['id']}/explain").json()
    assert len(ex["verdicts"]) == 5 and "price" in ex["evidence"]
    b = {r["key"]: (r["held"], r["false_hold"], r["missed"]) for r in ex["baselines"]["rows"]}
    assert b == {"B1": (5, 3, 0), "B4": (3, 1, 0), "ContractGate": (2, 0, 0)}
    cmp = cards["doanh_thu_ngay"]["compare"]
    assert cmp["without"]["wrong"] is True and cmp["shown"]["wrong"] is False
    assert client.get("/api/incidents/999/explain").status_code == 404

    client.post("/api/batch", json={"scenario": "normal"})
    client.post("/api/batch", json={"scenario": "normal"})
    client.post("/api/check-step")
    cards = {c["report_id"]: c for c in client.get("/api/state").json()["reports"]}
    assert cards["doanh_thu_ngay"]["missing"] == 3

    r = client.post(f"/api/incidents/{inc['id']}/fix")
    assert r.status_code == 200 and r.json()["ok"]
    assert client.post(f"/api/incidents/{inc['id']}/fix").status_code == 400
    client.post("/api/check-step")
    st = client.get("/api/state").json()
    assert all(c["status"] == "ok" for c in st["reports"])

    internals = client.get("/api/internals").json()
    assert {"state", "pins", "incidents", "iceberg_snapshots"} <= set(internals)
    assert internals["incidents"][0]["status"] == "da_sua"


def test_accept_and_drop_routes(client):
    client.post("/api/batch", json={"scenario": "new_value"})
    client.post("/api/check-step")
    inc = client.get("/api/state").json()["incidents"][0]
    assert inc["map_choices"] == ["CANCELLED", "PAID", "REFUNDED", "SHIPPED"]
    r = client.post(f"/api/incidents/{inc['id']}/accept").json()
    assert "Chủ báo cáo cần tự sửa SQL" in r["notes"][0]
    client.post("/api/batch", json={"scenario": "null_spike"})
    client.post("/api/check-step")
    inc2 = client.get("/api/state").json()["incidents"][0]
    assert (
        inc2["priority"] == "thap" and not inc2["can_fix"] and "Không sửa được" in inc2["fix_note"]
    )
    assert client.post(f"/api/incidents/{inc2['id']}/fix").status_code == 400
    r = client.post(f"/api/incidents/{inc2['id']}/drop")
    assert r.status_code == 200 and "XÓA" in r.json()["notes"][0]


def test_auto_toggle(client):
    assert client.post("/api/auto", json={"on": True}).json() == {"auto": True}
    assert client.get("/api/state").json()["auto"] is True
    client.post("/api/auto", json={"on": False})
    assert client.get("/api/state").json()["auto"] is False
