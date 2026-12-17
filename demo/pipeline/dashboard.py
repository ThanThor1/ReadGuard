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
TRENDS = [("rev_total", ",.3f")]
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


STATUS = (
    "CASE r.mode WHEN 'full' THEN '✅ Số mới nhất' "
    "WHEN 'pass' THEN '✅ Số mới nhất (có dữ liệu lạ, sai lệch trong mức cho phép)' "
    "WHEN 'clean' THEN '🟧 Đã loại ' || "
    + vn("coalesce(r.n_suspect, 0)", "%,d")
    + " || ' dòng nghi lỗi' "
    "WHEN 'pin' THEN '⏸️ Tạm giữ số ngày ' || " + day("r.read_batch") + " "
    "ELSE '⚠️ Chưa kiểm chứng, dùng thận trọng' END"
)
LATEST = "(SELECT max(batch) FROM {ns}.report_results)"


def status_sql() -> str:
    return (
        f"WITH {names_cte()} SELECT t.thu_tu, t.ten, t.phong, r.mode, r.label, "
        f"CASE WHEN t.kieu = 'nhom' THEN 'xem biểu đồ' ELSE {value_text()} END AS gia_tri, "
        f"{STATUS} AS tinh_trang, {day('r.read_batch')} AS den_ngay "
        f"FROM {{ns}}.report_results r JOIN ten t ON t.report_id = r.report_id "
        f"WHERE r.batch = {LATEST}"
    )


def kpi_sql() -> str:
    ids = ", ".join(q(x) for x in KPI)
    order = " ".join(f"WHEN {q(x)} THEN {i}" for i, x in enumerate(KPI))
    return (
        f"WITH {names_cte()} SELECT CASE r.report_id {order} END AS thu_tu, t.ten, {value_text()} AS gia_tri, "
        f"{STATUS} AS tinh_trang FROM {{ns}}.report_results r JOIN ten t ON t.report_id = r.report_id "
        f"WHERE r.batch = {LATEST} AND r.report_id IN ({ids})"
    )


def banner_sql() -> str:
    cols = " ".join(f"WHEN {q(k)} THEN {q(v)}" for k, v in COLUMN_TEXT.items())
    return (
        f"SELECT {day('b.lo')} AS ngay, CASE i.column_name {cols} ELSE i.column_name END AS cot, "
        f"{day('i.start_batch')} AS tu_ngay, "
        f"(SELECT count(*) FROM {{ns}}.report_results r WHERE r.batch = b.lo AND r.mode <> 'full') AS so_bao_cao "
        f"FROM (SELECT max(batch) AS lo FROM {{ns}}.report_results) b "
        f"LEFT JOIN {{ns}}.incidents i ON i.batch = b.lo"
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


BANNER_HBS = """{{#with data.[0]}}<h2>Số liệu cập nhật đến ngày {{ngay}}</h2>{{/with}}
{{#if data.[0].cot}}<h3>⚠️ Dữ liệu nguồn có thay đổi bất thường</h3><ul>
{{#each data}}<li>Cột <b>{{this.cot}}</b>, từ ngày {{this.tu_ngay}}</li>{{/each}}</ul>
<p>{{data.[0].so_bao_cao}} báo cáo đang được xử lý tự động để không hiện số sai. Xem cột <b>Tình trạng</b> ở danh mục
báo cáo bên dưới; rê chuột để đọc giải thích.</p>
{{else}}<h3>✅ Dữ liệu bình thường</h3><p>Mọi báo cáo đang hiện số mới nhất.</p>{{/if}}"""

KPI_HBS = """<table><tr>
{{#each data}}<td>&emsp;</td><td><small>{{this.ten}}</small><h2>{{this.gia_tri}}</h2><small>{{this.tinh_trang}}</small></td>
{{/each}}</tr></table>"""

STATUS_HBS = """<table>
<thead><tr><th>Báo cáo&emsp;</th><th>Phụ trách&emsp;</th><th>Con số&emsp;</th><th>Tình trạng&emsp;</th><th>Số liệu đến ngày</th></tr></thead>
<tbody>{{#each data}}<tr title="{{this.label}}"><td><b>{{this.ten}}</b>&emsp;</td><td>{{this.phong}}&emsp;</td>
<td>{{this.gia_tri}}&emsp;</td><td>{{this.tinh_trang}}&emsp;</td><td>{{this.den_ngay}}</td></tr>{{/each}}</tbody></table>"""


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
    hbs = {"query_mode": "raw", "row_limit": 100, "adhoc_filters": [], "styleTemplate": ""}

    def handlebars(name, sql, cols, tpl, order="thu_tu"):
        ds = h.dataset(api, db_id, ns, pre + name, sql)
        params = {**hbs, "all_columns": cols, "handlebarsTemplate": tpl}
        params["order_by_cols"] = [json.dumps([order, True])] if order else []
        return h.chart(api, pre + name, "handlebars", ds, params)

    c_banner = handlebars(
        "Tình trạng số liệu",
        banner_sql(),
        ["ngay", "cot", "tu_ngay", "so_bao_cao"],
        BANNER_HBS,
        None,
    )
    c_kpi = handlebars(
        "Chỉ số chính", kpi_sql(), ["thu_tu", "ten", "gia_tri", "tinh_trang"], KPI_HBS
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
                    "truncateYAxis": True,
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
        ["thu_tu", "ten", "phong", "mode", "label", "gia_tri", "tinh_trang", "den_ngay"],
        STATUS_HBS,
    )
    layout = [
        [(c_banner, 12, 26)],
        [(c_kpi, 12, 24)],
        [(c_trends[0], 4, 50), (c_bars[0], 4, 50), (c_bars[1], 4, 50)],
        [(c_status, 12, 50)],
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
            "json_metadata": json.dumps({"refresh_frequency": 30}, ensure_ascii=False),
        },
    )
    for cid in charts:
        api.req("PUT", f"/api/v1/chart/{cid}", {"dashboards": [dash["id"]]})
    log(f"Dashboard: {SLUG} ({len(charts)} biểu đồ)")
    return SLUG
