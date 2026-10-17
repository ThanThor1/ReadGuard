"""Giai doan 4: B9 ghi bao_cao.* ; khi bi ghim, gia tri = gia tri o snapshot da kiem truoc do."""

import httpx
import pytest

pytestmark = pytest.mark.integration
T = "raw.orders"
SQL = "SELECT CAST(created_at AS DATE) AS ngay, SUM(price) AS doanh_thu FROM orders GROUP BY 1 ORDER BY 1"


def _vals(rows):
    return [(r["ngay"], round(r["doanh_thu"], 6)) for r in rows]


def test_pinned_report_keeps_previous_checked_values_khong_nhom(svc_no_group):
    """Cấu hình không nhóm (P3a), KHÔNG phải hành vi chính: so_don_ngay không bị kéo theo nên vẫn
    cập nhật. Hành vi có nhóm: test_gate.py::test_consistency_group_held_and_released_together."""
    svc = svc_no_group
    base = svc.state.get_checked_snapshot(T)
    expected = _vals(svc.adapter.run_sql_at(SQL, T, base))
    assert _vals(svc.adapter.read_report_result("doanh_thu_ngay")) == expected

    svc.send_batch("unit_change")
    svc.gate.check_once()  # B1..B8 roi B9
    out = svc.adapter.read_report_result("doanh_thu_ngay")
    assert _vals(out) == expected
    assert {r["_trang_thai"] for r in out} == {"Tạm giữ"}
    assert {r["_snapshot_id"] for r in out} == {str(base)}
    assert "hồ sơ #" in out[0]["_ly_do"]

    warn = svc.adapter.read_report_result("don_gia_tri_cao")
    assert warn[0]["_trang_thai"] == "Cảnh báo"
    ok = svc.adapter.read_report_result("so_don_ngay")
    assert {r["_trang_thai"] for r in ok} == {"Bình thường"}
    assert ok[0]["_snapshot_id"] == str(svc.state.get_checked_snapshot(T))

    # Them lo normal: so don cap nhat, doanh thu van giu so cu (khong ghi lai).
    svc.send_batch("normal")
    svc.gate.check_once()
    assert _vals(svc.adapter.read_report_result("doanh_thu_ngay")) == expected
    assert len(svc.adapter.read_report_result("so_don_ngay")) == len(ok) + 1


def test_superset_dashboard_reads_bao_cao(svc):
    c = httpx.Client(base_url="http://localhost:8088", timeout=60)
    tok = c.post(
        "/api/v1/security/login", json={"username": "admin", "password": "admin", "provider": "db"}
    ).json()["access_token"]
    c.headers["Authorization"] = f"Bearer {tok}"
    dashes = c.get("/api/v1/dashboard/").json()["result"]
    assert any(d["dashboard_title"] == "Báo cáo bán hàng" for d in dashes)
    ds = next(
        d for d in c.get("/api/v1/dataset/").json()["result"] if d["table_name"] == "doanh_thu_ngay"
    )
    body = {
        "datasource": {"id": ds["id"], "type": "table"},
        "queries": [{"columns": ["doanh_thu", "_trang_thai"], "row_limit": 100}],
        "result_format": "json",
        "result_type": "full",
    }
    data = c.post("/api/v1/chart/data", json=body).json()["result"][0]["data"]
    mine = svc.adapter.read_report_result("doanh_thu_ngay")
    assert sorted(round(r["doanh_thu"], 6) for r in data) == sorted(
        round(r["doanh_thu"], 6) for r in mine
    )
