"""Buoc 3, viec B: trang thai tren dashboard Superset (doc qua API du lieu cua Superset, dung duong
giao dien dung), tu ve Binh thuong sau khi sua.

Hai cau hinh: co nhom (mac dinh, SPEC 9.1: so_don_ngay bi giu theo nhom cung doanh_thu_ngay, bao cao
khong cung nhom van cap nhat) va khong nhom (P3a: so_don_ngay van cap nhat).
"""

import httpx
import pytest

pytestmark = pytest.mark.integration


class Superset:
    def __init__(self) -> None:
        self.c = httpx.Client(base_url="http://localhost:8088", timeout=60)
        tok = self.c.post(
            "/api/v1/security/login",
            json={"username": "admin", "password": "admin", "provider": "db"},
        ).json()["access_token"]
        self.c.headers["Authorization"] = f"Bearer {tok}"
        q = "(page_size:100)"
        self.ds = {
            d["table_name"]: d["id"]
            for d in self.c.get("/api/v1/dataset/", params={"q": q}).json()["result"]
        }

    def rows(self, table: str, cols: list[str]) -> list[dict]:
        body = {
            "datasource": {"id": self.ds[table], "type": "table"},
            "queries": [
                {"columns": [*cols, "_trang_thai", "_tinh_den_lo", "_ly_do"], "row_limit": 1000}
            ],
            "result_format": "json",
            "result_type": "full",
        }
        r = self.c.post("/api/v1/chart/data", json=body)
        assert r.status_code == 200, r.text[:300]
        return r.json()["result"][0]["data"]


def one(rows: list[dict], key: str):
    vals = {r[key] for r in rows}
    assert len(vals) == 1, (key, vals)
    return vals.pop()


@pytest.mark.parametrize("cau_hinh", ["co_nhom", "khong_nhom"])
def test_dashboard_hold_with_reason_then_auto_normal_after_fix(request, cau_hinh):
    svc = request.getfixturevalue("svc" if cau_hinh == "co_nhom" else "svc_no_group")
    sup = Superset()

    dt0 = sup.rows("doanh_thu_ngay", ["ngay", "doanh_thu"])
    assert one(dt0, "_trang_thai") == "Bình thường" and one(dt0, "_ly_do") == ""
    lo0 = one(dt0, "_tinh_den_lo")
    sd0 = sup.rows("so_don_ngay", ["ngay", "so_don"])

    # Drift doi don vi -> kiem: doanh thu Tam giu kem ly do tu trace cua bo luat.
    svc.send_batch("unit_change")
    svc.gate.check_once()
    dt1 = sup.rows("doanh_thu_ngay", ["ngay", "doanh_thu"])
    assert one(dt1, "_trang_thai") == "Tạm giữ"
    assert one(dt1, "_tinh_den_lo") == lo0  # so lieu cua lo da kiem truoc drift
    why = one(dt1, "_ly_do")
    assert "price của các đơn mới bị nhân 1000" in why and "SUM(price)" in why, why
    assert "(U" not in why  # ma luat bo khi hien cho nguoi xem
    assert f"số tính đến lô {lo0} (trước lỗi)" in why and "số đúng" not in why
    assert sorted((r["ngay"], round(r["doanh_thu"], 4)) for r in dt1) == sorted(
        (r["ngay"], round(r["doanh_thu"], 4)) for r in dt0
    )
    canh_bao = sup.rows("don_gia_tri_cao", ["so_don"])
    assert one(canh_bao, "_trang_thai") == "Cảnh báo"
    assert "price > 1000" in one(canh_bao, "_ly_do")

    sd1 = sup.rows("so_don_ngay", ["ngay", "so_don"])
    khac = sup.rows("don_theo_trang_thai", ["status", "so_don"])
    assert one(khac, "_trang_thai") == "Bình thường" and one(khac, "_tinh_den_lo") > lo0
    if cau_hinh == "co_nhom":
        assert one(sd1, "_trang_thai") == "Tạm giữ" and one(sd1, "_tinh_den_lo") == lo0
        assert "theo nhóm ban_hang_ngay" in one(sd1, "_ly_do")
        assert "Doanh thu theo ngày" in one(sd1, "_ly_do")
    else:
        # So don van cap nhat: them mot ngay moi (lo moi mang ngay moi).
        assert one(sd1, "_trang_thai") == "Bình thường" and one(sd1, "_tinh_den_lo") > lo0
        assert len(sd1) == len(sd0) + 1

    # Sua o Postgres nguon -> CDC -> kiem: doanh thu tu ve Binh thuong, so lieu moi, khong thao tac tay.
    (inc,) = svc.state.list_incidents()
    assert svc.reviewer.fix(inc.incident_id).ok
    svc.gate.check_once()
    dt2 = sup.rows("doanh_thu_ngay", ["ngay", "doanh_thu"])
    assert one(dt2, "_trang_thai") == "Bình thường" and one(dt2, "_ly_do") == ""
    assert one(dt2, "_tinh_den_lo") > one(khac, "_tinh_den_lo")
    assert len(dt2) == len(dt0) + 1  # ngay cua lo drift (da sua) xuat hien
    sd2 = sup.rows("so_don_ngay", ["ngay", "so_don"])
    assert one(sd2, "_trang_thai") == "Bình thường"
    assert one(sup.rows("don_gia_tri_cao", ["so_don"]), "_trang_thai") == "Bình thường"
