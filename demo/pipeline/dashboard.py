"""Dashboard kinh doanh của demo đủ đường ống (M18), dựng trên Superset qua REST API.

Giống một dashboard thật của doanh nghiệp: chỉ có các con số mà người dùng nghiệp vụ xem (chỉ số chính, xu hướng theo
ngày, cơ cấu doanh thu, danh mục báo cáo), tên báo cáo tiếng Việt lấy từ hợp đồng báo cáo (`description`, `owner`), và
cạnh mỗi con số là tình trạng ReadGuard gán cho nó bằng lời thường. Không có đáp án, không có đường "không làm gì" hay
các cách đối chứng: những thứ đó chỉ có trong thực nghiệm và trang điều khiển demo.

Mọi con số đọc từ `report_results` (số ReadGuard quyết định hiển thị) và `incidents` của dịch vụ. Lô B của bộ mô phỏng
là ngày 02/08/1998 + B ngày (`bench/gen/ops.py::BASE_DAY`).
"""

from __future__ import annotations

import importlib.util
import json

from demo import DEMO_DIR
from demo.pipeline.compare import REPORTS
from readguard.reports.registry import load_reports

SLUG = "readguard-duong-ong"
TITLE = "Kinh doanh · Tổng quan"
DAY0 = "DATE '1998-08-02'"
MONEY = {"rev_total", "orders_total", "q6", "rev_by_priority", "rev_by_shipmode", "top10_parts"}
RATE = {"return_rate", "late_ship_rate", "avg_discount"}
# Demo gọn (7 báo cáo, demo/pipeline/reports/): cả dashboard nằm trong một màn hình
KPI = ["rev_total", "q6", "orders_total", "min_price", "return_rate"]
# Trục y của xu hướng bắt đầu từ 0 (`truncateYAxis` tắt): trục cắt ngắn phóng đại chênh lệch nhỏ, khiến số lệch
# 0,1% sau khi loại dòng nghi lỗi trông như doanh thu sụp đổ.
TRENDS = [("rev_total", ",.1f")]
BARS = [("rev_by_shipmode", "l_shipmode", "VARCHAR"), ("lines_by_flag", "l_returnflag", "VARCHAR")]
# Nhãn của cờ trả hàng TPC-H; giá trị khác (ví dụ 'X' của kịch bản giá trị lạ) hiện nguyên văn
FLAG_TEXT = {"A": "A · Không trả", "N": "N · Chưa tới hạn", "R": "R · Bị trả"}
COLUMN_TEXT = {
    "l_returnflag": "cờ trả hàng",
    "l_extendedprice": "giá dòng hàng",
    "l_discount": "chiết khấu",
}
PRIORITY_TEXT = {
    "1-URGENT": "1 · Khẩn cấp",
    "2-HIGH": "2 · Cao",
    "3-MEDIUM": "3 · Trung bình",
    "4-NOT SPECIFIED": "4 · Không ghi",
    "5-LOW": "5 · Thấp",
}


def _helpers():
    """Api, dataset, chart của `deploy/superset/build_dashboard.py` (script, không phải package): nạp theo đường dẫn."""
    path = DEMO_DIR / "deploy" / "superset" / "build_dashboard.py"
    spec = importlib.util.spec_from_file_location("_build_dashboard", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def q(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def names_cte() -> str:
    """CTE `ten(report_id, ten, phong, kieu, thu_tu)` từ hợp đồng báo cáo."""
    rows = []
    reps = sorted(load_reports(REPORTS), key=lambda r: (r.owner, r.description or r.id))
    for i, r in enumerate(reps):
        kieu = "tien" if r.id in MONEY else ("ty_le" if r.id in RATE else "so")
        if r.kind != "scalar":
            kieu = "nhom"
        rows.append(f"({q(r.id)}, {q(r.description or r.id)}, {q(r.owner)}, {q(kieu)}, {i})")
    return f"ten(report_id, ten, phong, kieu, thu_tu) AS (VALUES {', '.join(rows)})"


def day(expr: str) -> str:
    return f"format_datetime(date_add('day', {expr}, {DAY0}), 'dd/MM/yyyy')"


def vn(expr: str, pattern: str) -> str:
    """Số kiểu Việt Nam: phân cách nghìn bằng dấu chấm, thập phân bằng dấu phẩy."""
    return f"translate(format('{pattern}', {expr}), ',.', '.,')"


def value_text(x: str = "r.value", kieu: str = "t.kieu") -> str:
    return (
        f"CASE WHEN {x} IS NULL THEN '—' "
        f"WHEN {kieu} = 'ty_le' THEN {vn(f'100 * {x}', '%.2f')} || '%' "
        f"WHEN {kieu} = 'tien' AND abs({x}) >= 1e9 THEN {vn(f'{x} / 1e9', '%,.2f')} || ' tỷ' "
        f"WHEN {kieu} = 'tien' AND abs({x}) >= 1e6 THEN {vn(f'{x} / 1e6', '%,.1f')} || ' triệu' "
        f"ELSE {vn(x, '%,.0f')} END"
    )


# Tình trạng của một con số, bằng lời của người xem báo cáo. Màu do lớp CSS `rg-<mode>` (STYLE) quyết định: số bình
# thường để màu nhạt, chỉ số bị điều chỉnh mới nổi màu (màu dành cho chỗ khác thường).
STATUS = (
    "CASE r.mode WHEN 'full' THEN 'Số mới nhất' "
    "WHEN 'pass' THEN 'Số mới nhất · dữ liệu lạ không làm đổi kết quả' "
    "WHEN 'clean' THEN 'Đã loại ' || "
    + vn("coalesce(r.n_suspect, 0)", "%,d")
    + " || ' dòng nghi lỗi' "
    "WHEN 'pin' THEN 'Tạm giữ số ngày ' || " + day("r.read_batch") + " "
    "ELSE 'Chưa kiểm chứng, dùng thận trọng' END"
)
LATEST = "(SELECT max(batch) FROM {ns}.report_results)"


def change_text(cur: str = "r.value", prev: str = "p.value", kieu: str = "t.kieu") -> str:
    """So với ngày trước (bối cảnh cho con số): tỉ lệ thì chênh theo điểm phần trăm, còn lại theo % tương đối; chênh
    nhỏ hơn mức làm tròn thì ghi "không đổi" thay cho "-0,0%"."""
    pp = f"round(100 * ({cur} - {prev}), 2)"
    rel = f"round(100 * ({cur} - {prev}) / abs({prev}), 1)"
    return (
        f"CASE WHEN {cur} IS NULL OR {prev} IS NULL OR {kieu} = 'nhom' THEN '' "
        f"WHEN {kieu} = 'ty_le' AND {pp} = 0 THEN 'không đổi so với hôm trước' "
        f"WHEN {kieu} = 'ty_le' THEN 'so với hôm trước ' || IF({pp} > 0, '+', '') || {vn(pp, '%.2f')} || ' điểm %' "
        f"WHEN {prev} = 0 THEN '' "
        f"WHEN {rel} = 0 THEN 'không đổi so với hôm trước' "
        f"ELSE 'so với hôm trước ' || IF({rel} > 0, '+', '') || {vn(rel, '%.1f')} || '%' END"
    )


# Ghi chú dưới tình trạng, bằng lời của người xem báo cáo (không tên cột, không thuật ngữ). Nhãn đầy đủ của
# ReadGuard (`label`, có các cách hiểu và khoảng [min, max]) vẫn có khi rê chuột.
NOTE = (
    "CASE r.mode WHEN 'clean' THEN 'Đã bỏ qua ' || "
    + vn("coalesce(r.n_suspect, 0)", "%,d")
    + " || ' dòng nghi bị ghi sai ở nguồn. Con số có thể lệch nhẹ so với thực tế cho tới khi nguồn sửa xong.' "
    "WHEN 'pass' THEN IF(coalesce(r.max_dev, 0) = 0, "
    "'Có dòng nghi lỗi ở nguồn, nhưng dù hiểu các dòng đó theo cách nào con số vẫn như nhau.', "
    "'Có dòng nghi lỗi ở nguồn, nhưng con số chỉ lệch trong mức chủ báo cáo cho phép.') "
    "WHEN 'pin' THEN 'Chưa xác định được dòng nào sai nên tạm hiện số của ngày ' || "
    + day("r.read_batch")
    + " || '.' "
    "WHEN 'warn' THEN 'Số chưa được kiểm chứng, có thể sai.' ELSE '' END"
)


def status_sql() -> str:
    return (
        f"WITH {names_cte()} SELECT t.thu_tu, t.ten, t.phong, r.mode, {NOTE} AS ghi_chu, "
        f"CASE WHEN r.mode IN ('full') THEN '' ELSE coalesce(r.label, '') END AS label, "
        f"CASE WHEN t.kieu = 'nhom' THEN 'xem biểu đồ' ELSE {value_text()} END AS gia_tri, "
        f"{STATUS} AS tinh_trang, {day('r.read_batch')} AS den_ngay "
        f"FROM {{ns}}.report_results r JOIN ten t ON t.report_id = r.report_id "
        f"WHERE r.batch = {LATEST}"
    )


def kpi_sql() -> str:
    ids = ", ".join(q(x) for x in KPI)
    order = " ".join(f"WHEN {q(x)} THEN {i}" for i, x in enumerate(KPI))
    return (
        f"WITH {names_cte()} SELECT CASE r.report_id {order} END AS thu_tu, t.ten, r.mode, "
        f"{value_text()} AS gia_tri, {STATUS} AS tinh_trang, {change_text()} AS so_sanh "
        f"FROM {{ns}}.report_results r JOIN ten t ON t.report_id = r.report_id "
        f"LEFT JOIN {{ns}}.report_results p ON p.report_id = r.report_id AND p.batch = r.batch - 1 "
        f"WHERE r.batch = {LATEST} AND r.report_id IN ({ids})"
    )


def banner_sql() -> str:
    """Một dòng: ngày số liệu, có sự cố hay không (lớp CSS, biểu tượng), câu chính và câu phụ cho người xem báo cáo."""
    cols = " ".join(f"WHEN {q(k)} THEN {q(v)}" for k, v in COLUMN_TEXT.items())
    cot = f"CASE i.column_name {cols} ELSE i.column_name END"
    has = "count(i.column_name) > 0"
    return (
        "WITH b AS (SELECT max(batch) AS lo FROM {ns}.report_results), "
        "n AS (SELECT count(*) AS so FROM {ns}.report_results r, b "
        "WHERE r.batch = b.lo AND r.mode NOT IN ('full', 'pass')), "
        "i AS (SELECT x.* FROM {ns}.incidents x, b WHERE x.batch = b.lo) "
        f"SELECT {day('b.lo')} AS ngay, IF({has}, 'warn', 'ok') AS muc, IF({has}, '⚠', '✓') AS ico, "
        f"IF({has}, 'Dữ liệu nguồn có thay đổi bất thường ở ' || array_join(array_agg(DISTINCT {cot}) "
        f"FILTER (WHERE i.column_name IS NOT NULL), ', ') || ' từ ngày ' || {day('min(i.start_batch)')}, "
        "'Số liệu bình thường') AS tieu_de, "
        f"IF(NOT {has}, 'Mọi báo cáo đang hiện số mới nhất.', "
        "IF(n.so = 0, 'Các báo cáo vẫn cho kết quả đúng, chưa báo cáo nào phải điều chỉnh.', "
        "CAST(n.so AS VARCHAR) || ' báo cáo đã được tự động điều chỉnh để không hiện số sai. Các con số trên "
        "trang vẫn dùng được; con số nào được điều chỉnh có ghi chú màu cam.')) AS mo_ta "
        "FROM b CROSS JOIN n LEFT JOIN i ON true GROUP BY b.lo, n.so"
    )


def trend_sql() -> str:
    ids = ", ".join(q(r) for r, _ in TRENDS)
    return (
        f"SELECT r.report_id, date_add('day', r.batch, {DAY0}) AS ngay, "
        f"CASE WHEN r.report_id IN ({', '.join(q(x) for x in MONEY)}) THEN r.value / 1e9 ELSE r.value END AS gia_tri "
        f"FROM {{ns}}.report_results r WHERE r.report_id IN ({ids})"
    )


def bars_sql() -> str:
    parts = []
    for rid, key, typ in BARS:
        text = {"o_orderpriority": PRIORITY_TEXT, "l_returnflag": FLAG_TEXT}.get(key)
        cases = " ".join(f"WHEN {q(k)} THEN {q(v)}" for k, v in (text or {}).items())
        label = f"CASE x.{key} {cases} ELSE x.{key} END" if text else f"x.{key}"
        div = " / 1e9" if rid in MONEY else ""
        parts.append(
            f"SELECT {q(rid)} AS report_id, {label} AS nhom, x.v{div} AS gia_tri FROM {{ns}}.report_results r "
            f"CROSS JOIN UNNEST(CAST(json_parse(r.result_json) AS ARRAY(ROW({key} {typ}, v DOUBLE)))) AS x "
            f"WHERE r.report_id = {q(rid)} AND r.batch = {LATEST}"
        )
    return " UNION ALL ".join(parts)


# Giao diện của các ô Handlebars. Superset chỉ giữ thẻ <style> và thuộc tính class nhờ
# HTML_SANITIZATION_SCHEMA_EXTENSIONS (demo/deploy/superset/superset_config.py). Lớp nào cũng có tiền tố `rg-` vì CSS
# của một biểu đồ áp lên cả dashboard. Không thụt đầu dòng và không để dòng trống trong mẫu: Superset đọc mẫu như
# Markdown, dòng thụt 4 dấu cách thành khối mã.
STYLE = """
.rg-banner{display:flex;gap:16px;align-items:center;padding:14px 20px;border-radius:12px;border:1px solid;font-family:inherit}
.rg-banner.rg-ok{background:#f0fdf4;border-color:#bbf7d0;color:#14532d}
.rg-banner.rg-warn{background:#fff7ed;border-color:#fed7aa;color:#7c2d12}
.rg-ico{font-size:30px;line-height:1}
.rg-title{font-size:19px;font-weight:700;margin:0}
.rg-sub{font-size:14px;margin-top:2px}
.rg-date{margin-left:auto;text-align:right;font-size:13px;opacity:.8;white-space:nowrap}
.rg-date b{display:block;font-size:17px;opacity:1}
.rg-kpis{display:flex;gap:12px;flex-wrap:wrap}
.rg-kpi{flex:1 1 170px;background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:12px 16px}
.rg-kpi.rg-clean,.rg-kpi.rg-pin,.rg-kpi.rg-warn{border-top:4px solid #ea580c}
.rg-kpi.rg-pin{border-top-color:#7c3aed}
.rg-kpi.rg-warn{border-top-color:#dc2626}
.rg-name{font-size:13px;color:#4b5563;min-height:34px}
.rg-val{font-size:26px;font-weight:700;color:#111827;line-height:1.2;margin:2px 0}
.rg-cmp{font-size:12px;color:#6b7280}
.rg-pill{display:inline-block;margin-top:6px;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:600}
.rg-pill.rg-full,.rg-pill.rg-pass{background:#f3f4f6;color:#4b5563}
.rg-pill.rg-clean{background:#ffedd5;color:#9a3412}
.rg-pill.rg-pin{background:#ede9fe;color:#5b21b6}
.rg-pill.rg-warn{background:#fee2e2;color:#991b1b}
.rg-table{width:100%;border-collapse:collapse;font-size:14px}
.rg-table th{text-align:left;font-size:12px;color:#6b7280;font-weight:600;padding:8px 10px;border-bottom:1px solid #e5e7eb;background:#f9fafb}
.rg-table td{padding:9px 10px;border-bottom:1px solid #f1f5f9;vertical-align:top}
.rg-table tr.rg-clean td,.rg-table tr.rg-pin td,.rg-table tr.rg-warn td{background:#fffaf5}
.rg-table .rg-num{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
.rg-owner{font-size:12px;color:#6b7280}
.rg-note{font-size:13px;color:#7c2d12;margin-top:4px;max-width:620px}
"""

BANNER_HBS = """{{#with data.[0]}}<div class="rg-banner rg-{{muc}}"><div class="rg-ico">{{ico}}</div>
<div><p class="rg-title">{{tieu_de}}</p><div class="rg-sub">{{mo_ta}}</div></div>
<div class="rg-date">Số liệu đến ngày<b>{{ngay}}</b></div></div>{{/with}}"""

KPI_HBS = """<div class="rg-kpis">{{#each data}}<div class="rg-kpi rg-{{this.mode}}"><div class="rg-name">{{this.ten}}</div>
<div class="rg-val">{{this.gia_tri}}</div><div class="rg-cmp">{{this.so_sanh}}</div>
<span class="rg-pill rg-{{this.mode}}">{{this.tinh_trang}}</span></div>{{/each}}</div>"""

STATUS_HBS = """<table class="rg-table"><thead><tr><th>Báo cáo</th><th class="rg-num">Con số</th><th>Tình trạng</th><th>Số liệu đến ngày</th></tr></thead>
<tbody>{{#each data}}<tr class="rg-{{this.mode}}"><td><b>{{this.ten}}</b><div class="rg-owner">{{this.phong}}</div></td>
<td class="rg-num">{{this.gia_tri}}</td><td title="{{this.label}}"><span class="rg-pill rg-{{this.mode}}">{{this.tinh_trang}}</span>{{#if this.ghi_chu}}<div class="rg-note">{{this.ghi_chu}}</div>{{/if}}</td>
<td>{{this.den_ngay}}</td></tr>{{/each}}</tbody></table>"""


def _flt(rid: str) -> list[dict]:
    return [
        {
            "expressionType": "SIMPLE",
            "subject": "report_id",
            "operator": "==",
            "comparator": rid,
            "clause": "WHERE",
        }
    ]


def _metric(label: str) -> dict:
    return {"expressionType": "SQL", "sqlExpression": "MAX(gia_tri)", "label": label}


def build(url: str, password: str, ns: str, log=print) -> str:
    h = _helpers()
    api = h.Api(url, "admin", password)
    db = api.find("database", "database_name", "trino_iceberg")
    db_id = (
        db[0]["id"]
        if db
        else api.req(
            "POST",
            "/api/v1/database/",
            {
                "database_name": "trino_iceberg",
                "sqlalchemy_uri": "trino://superset@trino:8080/iceberg",
                "expose_in_sqllab": True,
            },
        )["id"]
    )
    for d in api.find("dashboard", "slug", SLUG):
        api.req("DELETE", f"/api/v1/dashboard/{d['id']}")
    reps = {r.id: r for r in load_reports(REPORTS)}
    pre = ""  # tên biểu đồ như ngoài đời, không tiền tố kỹ thuật
    hbs = {"query_mode": "raw", "row_limit": 100, "adhoc_filters": [], "styleTemplate": STYLE}

    def handlebars(name, sql, cols, tpl, order="thu_tu"):
        ds = h.dataset(api, db_id, ns, pre + name, sql)
        params = {**hbs, "all_columns": cols, "handlebarsTemplate": tpl}
        params["order_by_cols"] = [json.dumps([order, True])] if order else []
        return h.chart(api, pre + name, "handlebars", ds, params)

    c_banner = handlebars(
        "Tình trạng số liệu",
        banner_sql(),
        ["ngay", "muc", "ico", "tieu_de", "mo_ta"],
        BANNER_HBS,
        None,
    )
    c_kpi = handlebars(
        "Chỉ số chính",
        kpi_sql(),
        ["thu_tu", "ten", "mode", "gia_tri", "tinh_trang", "so_sanh"],
        KPI_HBS,
    )
    ds_trend = h.dataset(api, db_id, ns, pre + "Xu hướng theo ngày", trend_sql())
    c_trends = []
    for rid, fmt in TRENDS:
        name = reps[rid].description
        c_trends.append(
            h.chart(
                api,
                pre + f"{name} theo ngày" + (" (tỷ)" if rid in MONEY else ""),
                "echarts_timeseries_line",
                ds_trend,
                {
                    "x_axis": "ngay",
                    "time_grain_sqla": "P1D",
                    "metrics": [_metric(name)],
                    "groupby": [],
                    "adhoc_filters": _flt(rid),
                    "row_limit": 1000,
                    "show_legend": False,
                    "y_axis_format": fmt,
                    "x_axis_time_format": "%d/%m",
                    "markerEnabled": True,
                    "markerSize": 4,
                    "truncateYAxis": False,
                    "zoomable": False,
                    "rich_tooltip": True,
                },
            )
        )
    ds_bars = h.dataset(api, db_id, ns, pre + "Cơ cấu theo nhóm", bars_sql())
    c_bars = []
    for rid, _, _ in BARS:
        name = reps[rid].description
        money = rid in MONEY
        c_bars.append(
            h.chart(
                api,
                pre + name + (" (tỷ)" if money else ""),
                "echarts_timeseries_bar",
                ds_bars,
                {
                    "x_axis": "nhom",
                    "metrics": [_metric(name)],
                    "groupby": [],
                    "adhoc_filters": _flt(rid),
                    "row_limit": 100,
                    "x_axis_sort_asc": True,
                    "orientation": "vertical",
                    "show_legend": False,
                    "y_axis_format": ",.2f" if money else ",.0f",
                    "y_axis_title": "tỷ" if money else "dòng",
                    "y_axis_title_position": "Top",
                    "show_value": True,
                    "truncateYAxis": False,
                },
            )
        )
    c_status = handlebars(
        "Danh mục báo cáo",
        status_sql(),
        ["thu_tu", "ten", "phong", "mode", "ghi_chu", "label", "gia_tri", "tinh_trang", "den_ngay"],
        STATUS_HBS,
    )
    layout = [
        [(c_banner, 12, 22)],
        [(c_kpi, 12, 33)],
        [(c_trends[0], 4, 50), (c_bars[0], 4, 50), (c_bars[1], 4, 50)],
        [(c_status, 12, 92)],
    ]
    pos = {
        "DASHBOARD_VERSION_KEY": "v2",
        "ROOT_ID": {"type": "ROOT", "id": "ROOT_ID", "children": ["GRID_ID"]},
        "GRID_ID": {"type": "GRID", "id": "GRID_ID", "children": [], "parents": ["ROOT_ID"]},
        "HEADER_ID": {"type": "HEADER", "id": "HEADER_ID", "meta": {"text": TITLE}},
    }
    charts = []
    for i, row in enumerate(layout):
        rid = f"ROW-{i}"
        pos["GRID_ID"]["children"].append(rid)
        pos[rid] = {
            "type": "ROW",
            "id": rid,
            "children": [],
            "parents": ["ROOT_ID", "GRID_ID"],
            "meta": {"background": "BACKGROUND_TRANSPARENT"},
        }
        for j, (cid, w, hgt) in enumerate(row):
            key = f"CHART-{i}-{j}"
            pos[rid]["children"].append(key)
            pos[key] = {
                "type": "CHART",
                "id": key,
                "children": [],
                "parents": ["ROOT_ID", "GRID_ID", rid],
                "meta": {"chartId": cid, "width": w, "height": hgt},
            }
            charts.append(cid)
    roles = api.req(
        "GET", "/api/v1/dashboard/related/roles", params={"q": json.dumps({"page_size": 100})}
    )
    public = [r["value"] for r in roles.get("result", []) if r.get("text") == "Public"]
    dash = api.req(
        "POST",
        "/api/v1/dashboard/",
        {
            "dashboard_title": TITLE,
            "slug": SLUG,
            "published": True,
            "roles": public,
            "position_json": json.dumps(pos, ensure_ascii=False),
            "json_metadata": json.dumps({"refresh_frequency": 0}, ensure_ascii=False),
        },
    )
    for cid in charts:
        api.req("PUT", f"/api/v1/chart/{cid}", {"dashboards": [dash["id"]]})
    log(f"Dashboard: {SLUG} ({len(charts)} biểu đồ)")
    return SLUG
