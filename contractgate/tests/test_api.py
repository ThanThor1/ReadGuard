"""Moi route muc 14, test bang TestClient tren he thong bo nho (khong can Docker).

SPEC 3.2: khong con Sua/Chap nhan/Bo (ContractGate khong ghi Postgres nguon); chi Ghi chu va Tha.
SPEC 3.3: khong con route demo (gui lo, mo phong doi nguon, reset); lo va doi nguon trong test do
MemService (ha tang test) dong vai."""

import pytest
from fastapi.testclient import TestClient
from memsys import MemService, T

from contractgate.api import create_app


@pytest.fixture
def client():
    svc = MemService()
    svc.reset()
    c = TestClient(create_app(svc, start_auto=False))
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
    assert st["initialized"] is True and st["table"] == T
    assert all(r["status"] == "ok" for r in st["reports"])
    assert sum(1 for s in st["timeline"] if s["is_mark"]) == 1
    assert isinstance(st["checked_snapshot"], str)  # id lon gui dang chuoi
    assert any(e["step"] == "INIT" for e in st["events"])
    assert "pipeline" not in st and "busy" not in st


def test_full_flow_unit_change(client):
    client.svc.send_batch("unit_change")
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
    assert "compare" not in cards["doanh_thu_ngay"]
    (inc,) = st["incidents"]
    assert inc["priority"] == "khan" and inc["can_review"]

    ex = client.get(f"/api/incidents/{inc['id']}/explain").json()
    assert len(ex["verdicts"]) == 5 and "price" in ex["evidence"]
    assert "baselines" not in ex  # doi chieu dap an thuoc demo/ (SPEC 3.3 muc 14.2)
    assert client.get("/api/incidents/999/explain").status_code == 404

    client.svc.send_batch("normal")
    client.svc.send_batch("normal")
    client.post("/api/check-step")
    cards = {c["report_id"]: c for c in client.get("/api/state").json()["reports"]}
    assert cards["doanh_thu_ngay"]["missing"] == 3

    # Doi nguon sua o nguon (ngoai ContractGate), B8 tu tha.
    client.svc.source_fix(inc["id"], "sua")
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


# ---- SPEC 3.3: khoi tao tu du lieu dang co, khong xoa; khong route demo -------------------------


def _rows(svc):
    return sorted(r["order_id"] for r in svc.lake.rows_at(T, svc.lake.latest(T)))


def test_first_start_learns_existing_data_without_touching_it():
    svc = MemService()
    for _ in range(5):
        svc.send_batch("normal")
    snaps, rows = svc.snapshot_ids(), _rows(svc)
    assert svc.state.get_checked_snapshot(T) is None
    latest = svc.khoi_tao()
    assert latest == snaps[-1] == svc.state.get_checked_snapshot(T)
    assert svc.snapshot_ids() == snaps and _rows(svc) == rows
    assert svc.state.get_profiles()["price"].median > 0
    # Da co moc: goi lai khong lam gi.
    assert svc.khoi_tao() == latest and len(svc.state.list_events()) == 1 + 1  # INIT + B9


def test_table_missing_then_appears():
    from memsys import COLS

    svc = MemService(table=False)
    assert svc.khoi_tao() is None
    c = TestClient(create_app(svc, start_auto=False))
    st = c.get("/api/state").json()
    assert st["initialized"] is False and st["timeline"] == [] and st["checked_snapshot"] is None
    r = c.post("/api/check-step").json()
    assert r["processed"] == [] and "Chưa khởi tạo" in r["message"]
    assert c.post("/api/khoi-tao").status_code == 409
    svc.lake.create_table(T, COLS)
    for _ in range(3):
        svc.send_batch("normal")
    r = c.post("/api/check-step").json()
    assert r["message"].startswith("Đã khởi tạo")
    assert c.get("/api/state").json()["initialized"] is True


def test_khoi_tao_lai_clears_only_own_ledger(client):
    svc = client.svc
    svc.send_batch("unit_change")
    client.post("/api/check-step")
    client.post("/api/auto", json={"on": True})
    assert svc.state.list_incidents() and svc.state.list_pins()
    snaps, rows = svc.snapshot_ids(), _rows(svc)
    r = client.post("/api/khoi-tao")
    assert r.status_code == 200 and r.json()["checked_snapshot"] == str(snaps[-1])
    assert svc.state.list_incidents() == [] and svc.state.list_pins() == []
    assert svc.snapshot_ids() == snaps and _rows(svc) == rows  # du lieu kho giu nguyen
    st = client.get("/api/state").json()
    assert st["auto"] is True and all(c["status"] == "ok" for c in st["reports"])
    assert any(e["step"] == "KHOI_TAO" for e in st["events"])


def test_demo_routes_do_not_exist(client):
    for path, body in (
        ("/api/batch", {"scenario": "unit_change"}),
        ("/api/sim/source-fix", {"incident_id": 1, "mode": "sua"}),
        ("/api/reset", None),
    ):
        assert client.post(path, json=body).status_code == 404, path
    view = client.get("/").text + client.get("/static/app.js").text
    for gone in ("data-batch", "data-srcfix", "btn-reset", "Mô phỏng đội nguồn", "Đáp án thật"):
        assert gone not in view, gone


# ---- SPEC 3.1 muc 14: khu xem / khu duyet --------------------------------------------------------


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
    svc.reset()
    c = TestClient(create_app(svc, start_auto=False, khu_duyet=False))
    svc.send_batch("unit_change")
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


# ---- SPEC 3.2 muc 14: dong nghi loi, khu duyet khong co nut sua du lieu ---------------------------


def test_review_area_shows_suspect_rows_and_no_data_write_buttons(client):
    client.svc.send_batch("unit_change")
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


def test_closed_incident_text_after_source_fix(client):
    client.svc.send_batch("new_value")
    client.post("/api/check-step")
    iid = client.get("/api/state").json()["incidents"][0]["id"]
    client.svc.source_fix(iid, "sua_mot_phan")
    client.post("/api/check-step")
    assert client.get("/api/state").json()["incidents"][0]["status"] == "cho_duyet"
    client.svc.source_fix(iid, "sua")
    client.post("/api/check-step")
    inc = client.get("/api/state").json()["incidents"][0]
    assert (
        inc["status"] == "tu_dong_sach"
        and inc["closed_vi"] == "đã tự đóng ở lô 8: dữ liệu nguồn đã sạch"
    )
