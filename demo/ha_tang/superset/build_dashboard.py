"""Dung dashboard "Báo cáo bán hàng" tren Superset qua REST API roi xuat ra file zip.

Chay tu may chu khi Superset (cong 8088) va cac bang bao_cao.* da co:
    .venv/bin/python demo/ha_tang/superset/build_dashboard.py
File demo/ha_tang/superset/dashboards/bao_cao_ban_hang.zip duoc bootstrap.sh import tu dong khi dung lai.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

BASE = "http://localhost:8088"
OUT = Path(__file__).parent / "dashboards" / "bao_cao_ban_hang.zip"
DASH_TITLE = "Báo cáo bán hàng"
CHARTS = [
    # (bang, tieu de bieu do, cot du lieu)
    ("doanh_thu_ngay", "Doanh thu theo ngày", ["ngay", "doanh_thu"]),
    ("so_don_ngay", "Số đơn theo ngày", ["ngay", "so_don"]),
    ("don_gia_tri_cao", "Đơn giá trị cao (> 1 triệu đồng)", ["so_don"]),
    ("ti_le_khuyen_mai", "Tỉ lệ khuyến mãi trung bình mỗi đơn", ["ti_le"]),
    ("don_theo_trang_thai", "Đơn theo trạng thái", ["status", "so_don"]),
]
# Cot trang thai do ContractGate ghi kem moi dong (muc 10, B9); dat truoc cot so lieu de nguoi xem
# thay trang thai truoc khi doc so. Ten hien thi tieng Viet dat qua verbose_name cua dataset.
META = ["_trang_thai", "_tinh_den_lo", "_ly_do", "_snapshot_id"]
META_VI = {
    "_trang_thai": "Trạng thái",
    "_tinh_den_lo": "Số liệu tính đến lô",
    "_ly_do": "Lý do",
    "_snapshot_id": "Snapshot",
}
LEGEND = (
    "**Trạng thái của từng báo cáo** (do ContractGate ghi kèm số liệu)\n\n"
    "- **Bình thường**: số liệu tính đến lô mới nhất đã kiểm.\n"
    "- **Tạm giữ**: dữ liệu mới bị drift làm sai báo cáo này. Đang hiện **số tính đến lô X (trước lỗi)**: "
    "số cũ, thiếu mọi lô sau lô X. Tự cập nhật lại khi lỗi được sửa và kiểm lại.\n"
    "- **Cảnh báo**: số liệu mới nhưng có thể sai: chủ báo cáo chọn hiện số mới kèm cờ, hoặc đã tạm giữ quá "
    "N lô mà chưa ai xử lý lỗi.\n\n"
    "Cột *Lý do* lấy từ kết luận của bộ luật cho đúng báo cáo đó."
)


def client() -> httpx.Client:
    c = httpx.Client(base_url=BASE, timeout=60)
    tok = c.post(
        "/api/v1/security/login",
        json={"username": "admin", "password": "admin", "provider": "db", "refresh": True},
    ).json()["access_token"]
    c.headers["Authorization"] = f"Bearer {tok}"
    return c


def ok(r: httpx.Response) -> dict:
    if r.status_code >= 300:
        sys.exit(f"Lỗi {r.status_code} {r.request.method} {r.request.url}: {r.text[:500]}")
    return r.json()


def find(c: httpx.Client, resource: str, col: str, value: str) -> dict | None:
    q = json.dumps({"filters": [{"col": col, "opr": "eq", "value": value}]})
    res = ok(c.get(f"/api/v1/{resource}/", params={"q": q}))["result"]
    return res[0] if res else None


def label_columns(c: httpx.Client, ds_id: int) -> None:
    """Dat ten hien thi tieng Viet cho cac cot trang thai (verbose_name), giu nguyen cot khac."""
    cols = ok(c.get(f"/api/v1/dataset/{ds_id}"))["result"]["columns"]
    body = [
        {
            "id": col["id"],
            "column_name": col["column_name"],
            "type": col.get("type"),
            "verbose_name": META_VI.get(col["column_name"], col.get("verbose_name")),
        }
        for col in cols
    ]
    ok(c.put(f"/api/v1/dataset/{ds_id}", json={"columns": body}))


def main() -> None:
    c = client()
    db = find(c, "database", "database_name", "trino_iceberg")
    if db is None:
        sys.exit("Chưa có kết nối trino_iceberg (bootstrap.sh tạo khi Superset khởi động)")

    # Xoa dashboard/chart/dataset cu cung ten de script chay lai duoc.
    old = find(c, "dashboard", "dashboard_title", DASH_TITLE)
    if old:
        ok(c.delete(f"/api/v1/dashboard/{old['id']}"))
    chart_ids = []
    for table, title, cols in CHARTS:
        ch = find(c, "chart", "slice_name", title)
        if ch:
            ok(c.delete(f"/api/v1/chart/{ch['id']}"))
        ds = find(c, "dataset", "table_name", table)
        if ds:
            ok(c.delete(f"/api/v1/dataset/{ds['id']}"))
        ds_id = ok(
            c.post(
                "/api/v1/dataset/",
                json={"database": db["id"], "schema": "bao_cao", "table_name": table},
            )
        )["id"]
        label_columns(c, ds_id)
        params = {
            "datasource": f"{ds_id}__table",
            "viz_type": "table",
            "query_mode": "raw",
            "all_columns": META[:3] + cols + META[3:],
            "order_by_cols": [],
            "row_limit": 1000,
            "server_page_length": 10,
            "table_timestamp_format": "%Y-%m-%d",
            "conditional_formatting": [],
            # Thanh mau trong o so lam cot "tinh den lo" trong nhu mot so do; tat de bang de doc.
            "show_cell_bars": False,
        }
        chart = ok(
            c.post(
                "/api/v1/chart/",
                json={
                    "slice_name": title,
                    "viz_type": "table",
                    "datasource_id": ds_id,
                    "datasource_type": "table",
                    "params": json.dumps(params, ensure_ascii=False),
                },
            )
        )
        chart_ids.append(chart["id"])

    # Bo cuc: moi bieu do mot hang, rong toan trang.
    position = {
        "DASHBOARD_VERSION_KEY": "v2",
        "ROOT_ID": {"type": "ROOT", "id": "ROOT_ID", "children": ["GRID_ID"]},
        "GRID_ID": {"type": "GRID", "id": "GRID_ID", "children": [], "parents": ["ROOT_ID"]},
        "HEADER_ID": {"type": "HEADER", "id": "HEADER_ID", "meta": {"text": DASH_TITLE}},
    }
    position["GRID_ID"]["children"].append("ROW-LEGEND")
    position["ROW-LEGEND"] = {
        "type": "ROW",
        "id": "ROW-LEGEND",
        "children": ["MARKDOWN-LEGEND"],
        "parents": ["ROOT_ID", "GRID_ID"],
        "meta": {"background": "BACKGROUND_TRANSPARENT"},
    }
    position["MARKDOWN-LEGEND"] = {
        "type": "MARKDOWN",
        "id": "MARKDOWN-LEGEND",
        "children": [],
        "parents": ["ROOT_ID", "GRID_ID", "ROW-LEGEND"],
        "meta": {"code": LEGEND, "width": 12, "height": 30},
    }
    for i, cid in enumerate(chart_ids):
        row, ch = f"ROW-{i}", f"CHART-{i}"
        position["GRID_ID"]["children"].append(row)
        position[row] = {
            "type": "ROW",
            "id": row,
            "children": [ch],
            "parents": ["ROOT_ID", "GRID_ID"],
            "meta": {"background": "BACKGROUND_TRANSPARENT"},
        }
        position[ch] = {
            "type": "CHART",
            "id": ch,
            "children": [],
            "parents": ["ROOT_ID", "GRID_ID", row],
            "meta": {"chartId": cid, "width": 12, "height": 40, "sliceName": CHARTS[i][1]},
        }
    dash = ok(
        c.post(
            "/api/v1/dashboard/",
            json={
                "dashboard_title": DASH_TITLE,
                "slug": "bao-cao-ban-hang",
                "published": True,
                "position_json": json.dumps(position, ensure_ascii=False),
                "json_metadata": json.dumps({"refresh_frequency": 10, "color_scheme": ""}),
            },
        )
    )
    for cid in chart_ids:
        ok(c.put(f"/api/v1/chart/{cid}", json={"dashboards": [dash["id"]]}))

    r = c.get("/api/v1/dashboard/export/", params={"q": f"!({dash['id']})"})
    if r.status_code != 200:
        sys.exit(f"Xuất dashboard lỗi {r.status_code}: {r.text[:300]}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(r.content)
    print(f"Dashboard #{dash['id']} ({BASE}/superset/dashboard/bao-cao-ban-hang/), đã xuất {OUT}")


if __name__ == "__main__":
    main()
