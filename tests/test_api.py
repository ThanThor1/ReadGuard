"""Moi route muc 14, test bang TestClient tren he thong bo nho (khong can Docker).

SPEC 3.2: khong con Sua/Chap nhan/Bo (ContractGate khong ghi Postgres nguon); chi Ghi chu va Tha."""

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
    assert inc["priority"] == "khan" and inc["can_review"]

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

    # SPEC 3.2: khong co nut Sua; doi nguon sua o nguon (nut mo phong, ngoai ContractGate), B8 tu tha.
    r = client.post("/api/sim/source-fix", json={"incident_id": inc["id"], "mode": "sua"})
    assert r.status_code == 200
    client.post("/api/check-step")
    st = client.get("/api/state").json()
    assert all(c["status"] == "ok" for c in st["reports"])

    internals = client.get("/api/internals").json()
    assert {"state", "pins", "incidents", "iceberg_snapshots"} <= set(internals)
    assert internals["incidents"][0]["status"] == "tu_dong_sach"


def test_auto_toggle(client):
    assert client.post("/api/auto", json={"on": True}).json() == {"auto": True}
    assert client.get("/api/state").json()["auto"] is True
    client.post("/api/auto", json={"on": False})
    assert client.get("/api/state").json()["auto"] is False


# ---- SPEC 3.1 muc 14: khu xem / khu duyet, xac nhan truoc khi ghi Postgres nguon ----------------


def test_two_areas_served(client):
    assert client.get("/").status_code == 200
    r = client.get("/duyet")
    assert r.status_code == 200 and "Khu duyệt" in r.text
    assert client.get("/static/duyet.js").status_code == 200
    # Khu xem khong co nut Sua/Chap nhan/Bo.
    view = client.get("/").text
    assert "data-fix" not in view and "Khu cách ly" not in view
    assert client.get("/api/state").json()["khu_duyet"] is True


def test_review_area_disabled_returns_404():
    svc = MemService()
    c = TestClient(create_app(svc, start_auto=False, khu_duyet=False))
    assert c.post("/api/reset").status_code == 200
    c.post("/api/batch", json={"scenario": "unit_change"})
    c.post("/api/check-step")
    iid = c.get("/api/state").json()["incidents"][0]["id"]
    assert c.get("/duyet").status_code == 404
    for path, body in (
        ("notes", {"noi_dung": "đã gọi"}),
        ("release", {"ghi_chu": "đúng", "xac_nhan": True}),
    ):
        r = c.post(f"/api/incidents/{iid}/{path}", json=body)
        assert r.status_code == 404, path
    assert c.get("/").status_code == 200 and c.get("/api/state").json()["khu_duyet"] is False


def test_review_flag_from_env(monkeypatch):
    from contractgate.api import khu_duyet_enabled

    monkeypatch.delenv("ENABLE_KHU_DUYET", raising=False)
    assert khu_duyet_enabled()
    for v, want in (("false", False), ("0", False), ("true", True), ("TRUE", True)):
        monkeypatch.setenv("ENABLE_KHU_DUYET", v)
        assert khu_duyet_enabled() is want


# ---- SPEC 3.2 muc 14: dong nghi loi, nut mo phong doi nguon, khu duyet khong co nut sua du lieu ----


def test_review_area_shows_suspect_rows_and_no_data_write_buttons(client):
    client.post("/api/batch", json={"scenario": "unit_change"})
    client.post("/api/check-step")
    (inc,) = client.get("/api/state").json()["incidents"]
    assert inc["n_row_keys"] > 100 and len(inc["rows_preview"]) == 20
    assert set(inc["rows_preview"][0]) == {"order_id", "price", "discount"}
    assert inc["rows_preview"][0]["price"] > 10_000  # gia tri hien tai (van nhan 1000)
    page = client.get("/duyet").text + client.get("/static/duyet.js").text
    assert "Thả: dữ liệu đúng" in page and "Lưu ghi chú" in page
    assert "Chỉ bấm khi đã xác nhận với đội nguồn rằng đây không phải lỗi" in page
    for gone in ("/fix", "/drop", "/accept", "data-fix", "Chấp nhận"):
        assert gone not in page, gone
    view = client.get("/").text
    assert "Mô phỏng đội nguồn — ngoài ContractGate" in view
    assert 'data-srcfix="sua_mot_phan"' in view


def test_sim_source_fix_route(client):
    client.post("/api/batch", json={"scenario": "new_value"})
    client.post("/api/check-step")
    iid = client.get("/api/state").json()["incidents"][0]["id"]
    sim = "/api/sim/source-fix"
    assert client.post(sim, json={"incident_id": iid, "mode": "bogus"}).status_code == 400
    assert client.post(sim, json={"incident_id": 999, "mode": "sua"}).status_code == 404
    assert client.post(sim, json={"incident_id": iid, "mode": "sua_nham"}).status_code == 400
    assert client.post(sim, json={"incident_id": iid, "mode": "sua_mot_phan"}).status_code == 200
    client.post("/api/check-step")
    assert client.get("/api/state").json()["incidents"][0]["status"] == "cho_duyet"
    assert client.post(sim, json={"incident_id": iid, "mode": "sua"}).status_code == 200
    client.post("/api/check-step")
    inc = client.get("/api/state").json()["incidents"][0]
    assert (
        inc["status"] == "tu_dong_sach"
        and inc["closed_vi"] == "đã tự đóng ở lô 8: dữ liệu nguồn đã sạch"
    )
