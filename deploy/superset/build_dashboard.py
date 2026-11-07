"""Dựng dashboard "ContractGate" trên Superset qua REST API (M7, SPEC §14). Chỉ dùng thư viện chuẩn.

Chạy khi Superset đã healthy và `cg serve-trino` đã ghi ít nhất một lô:
    .venv-cg/bin/python deploy/superset/build_dashboard.py [--url http://localhost:18088] [--password admin]

Ba phần: (1) ô lớn ghi lô hiện tại và sự cố đang mở; (2) bảng trạng thái 16 báo cáo ở lô mới nhất, màu theo chế độ;
(3) biểu đồ đường của `rev_total` và `return_rate`: cổng, không làm gì, circuit breaker từng nhánh, đáp án, có tô
vùng lô drift và đánh dấu lô sửa F. Chạy lại được: xóa dashboard, biểu đồ, dataset cùng tên trước khi tạo.
Dashboard gán vai trò Public (Dashboard RBAC) để xem không cần đăng nhập (chụp ảnh bằng Chrome headless).
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

DASH = "ContractGate"
SLUG = "contractgate"
NS = "cg"
PREFIX = "[cg] "  # tiền tố tên dataset / biểu đồ do script tạo

MODE_LEGEND = (
    "**Chế độ hiển thị** (cột Chế độ của bảng trạng thái)\n\n"
    "- ⬜ **full**: số mới nhất, không có sự cố liên quan.\n"
    "- 🟦 **pass**: có sự cố, nhưng mọi cách hiểu dữ liệu lỗi cho cùng kết quả: hiện số mới, kèm khoảng [min, max].\n"
    "- 🟩 **clean**: hiện số trên khung nhìn đã hoàn tác các sự kiện gây lỗi (thiếu hoặc cũ, không sai).\n"
    "- 🟧 **pin**: hiện số ở lô trước khi lỗi bắt đầu.\n"
    "- 🟥 **warn**: hiện số mới kèm cảnh báo."
)

STATUS_SQL = f"""SELECT r.report_id, r.mode, r.read_batch, r.batch, r.label,
  CASE r.mode WHEN 'full' THEN '⬜' WHEN 'pass' THEN '🟦' WHEN 'clean' THEN '🟩' WHEN 'pin' THEN '🟧'
       ELSE '🟥' END AS mau,
  CASE WHEN r.value IS NULL THEN '—' WHEN abs(r.value) >= 1000 THEN format('%,.0f', r.value)
       ELSE format('%.4f', r.value) END AS value_txt
FROM {NS}.report_results r
WHERE r.batch = (SELECT max(batch) FROM {NS}.report_results)"""

# Chỉ dùng thẻ mà bộ lọc HTML mặc định của Superset cho phép (không <style>, không class): màu theo chế độ là ô
# vuông màu (emoji) đứng trước tên chế độ.
STATUS_HBS = """<table>
<thead><tr><th>Báo cáo&emsp;</th><th>Giá trị&emsp;</th><th>Chế độ&emsp;</th><th>Đang đọc lô&emsp;</th><th>Nhãn</th></tr>
</thead><tbody>
{{#each data}}<tr><td><code>{{this.report_id}}</code>&emsp;</td><td>{{this.value_txt}}&emsp;</td>
<td>{{this.mau}} <b>{{this.mode}}</b>&emsp;</td><td>{{this.read_batch}}&emsp;</td><td>{{this.label}}</td></tr>
{{/each}}</tbody></table>"""

NOW_SQL = f"""SELECT b.lo, i.column_name, i.drift_type, i.certainty, i.n_suspect_cur
FROM (SELECT max(batch) AS lo FROM {NS}.report_results) b
LEFT JOIN {NS}.incidents i ON i.batch = b.lo"""

NOW_HBS = """<h1>Lô {{data.[0].lo}}</h1>
{{#if data.[0].column_name}}<h3>🟥 Sự cố đang mở</h3><ul>
{{#each data}}<li><b>{{this.column_name}}</b> · {{this.drift_type}} · chắc chắn: {{this.certainty}} ·
{{this.n_suspect_cur}} dòng nghi lỗi</li>{{/each}}</ul>
{{else}}<h3>🟩 Không có sự cố đang mở</h3>{{/if}}"""

COMPARE_SQL = f"""SELECT report_id, batch, value_gate, value_nothing, value_cb_branch, value_truth,
  CASE WHEN batch BETWEEN drift_start AND drift_end THEN 1 END AS vung_drift,
  CASE WHEN batch = fix_batch THEN 1 END AS lo_sua
FROM {NS}.report_compare"""

LINES = [("value_truth", "Đáp án"), ("value_nothing", "Không làm gì"),
         ("value_cb_branch", "Circuit breaker từng nhánh"), ("value_gate", "Cổng (gate_revert_event)")]
BARS = [("vung_drift", "Lô drift"), ("lo_sua", "Lô sửa F")]
# Màu cố định theo nhãn (cùng màu với hình của báo cáo benchmark, cg/bench/plots.py).
LABEL_COLORS = {"Đáp án": "#212121", "Không làm gì": "#9e9e9e", "Circuit breaker từng nhánh": "#e65100",
                "Cổng (gate_revert_event)": "#1b5e20", "Lô drift": "#9e9e9e", "Lô sửa F": "#c62828"}


class Api:
    """REST API của Superset qua phiên đăng nhập (cookie). Không dùng JWT: khi có vai trò Public, FAB phục vụ mọi
    endpoint mà Public được phép như người dùng ẩn danh trước khi đọc JWT, nên token admin bị bỏ qua (NOTES.md, M7)."""

    def __init__(self, base: str, user: str, password: str) -> None:
        import http.cookiejar

        self.base = base.rstrip("/")
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        form = urllib.parse.urlencode({"username": user, "password": password}).encode()
        self.opener.open(urllib.request.Request(self.base + "/login/", data=form, method="POST"), timeout=60)

    def req(self, method: str, path: str, body=None, params=None):
        url = self.base + path + ("?" + urllib.parse.urlencode(params) if params else "")
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(url, data=data, method=method)
        r.add_header("Content-Type", "application/json")
        try:
            with self.opener.open(r, timeout=120) as resp:
                txt = resp.read().decode()
        except urllib.error.HTTPError as e:
            sys.exit(f"Lỗi {e.code} {method} {path}: {e.read().decode()[:600]}")
        return json.loads(txt) if txt else {}

    def find(self, resource: str, col: str, value: str) -> list[dict]:
        q = json.dumps({"filters": [{"col": col, "opr": "eq", "value": value}], "page_size": 100})
        return self.req("GET", f"/api/v1/{resource}/", params={"q": q})["result"]


def dataset(api: Api, db_id: int, name: str, sql: str) -> int:
    for d in api.find("dataset", "table_name", name):
        api.req("DELETE", f"/api/v1/dataset/{d['id']}")
    return api.req("POST", "/api/v1/dataset/",
                   {"database": db_id, "schema": NS, "table_name": name, "sql": sql})["id"]


def chart(api: Api, name: str, viz: str, ds_id: int, params: dict) -> int:
    for c in api.find("chart", "slice_name", name):
        api.req("DELETE", f"/api/v1/chart/{c['id']}")
    params = {"datasource": f"{ds_id}__table", "viz_type": viz, **params}
    return api.req("POST", "/api/v1/chart/", {
        "slice_name": name, "viz_type": viz, "datasource_id": ds_id, "datasource_type": "table",
        "params": json.dumps(params, ensure_ascii=False)})["id"]


def _metric(col: str, label: str) -> dict:
    return {"expressionType": "SQL", "sqlExpression": f"MAX({col})", "label": label, "optionName": f"m_{col}"}


def _flt(rid: str) -> list[dict]:
    return [{"expressionType": "SIMPLE", "subject": "report_id", "operator": "==", "comparator": rid,
             "clause": "WHERE"}]


def line_params(rid: str, log: bool, fmt: str) -> dict:
    return {
        "x_axis": "batch", "time_grain_sqla": None,
        "metrics": [_metric(c, lbl) for c, lbl in LINES], "groupby": [], "adhoc_filters": _flt(rid),
        "metrics_b": [_metric(c, lbl) for c, lbl in BARS], "groupby_b": [], "adhoc_filters_b": _flt(rid),
        # Truy vấn B trên trục phụ 0–1: "Lô drift" là vùng tô (area), "Lô sửa F" là một điểm ở đỉnh.
        "seriesType": "line", "seriesTypeB": "line", "area": False, "areaB": True, "opacity": 1, "opacityB": 0.2,
        "markerEnabled": True, "markerSize": 5, "markerEnabledB": True, "markerSizeB": 12,
        "yAxisIndex": 0, "yAxisIndexB": 1,
        # Mặc định Superset xếp chuỗi theo tổng giảm dần; xếp theo tên giảm dần để đường "Cổng" vẽ sau đường
        # "Không làm gì" (hai đường trùng nhau ở một số báo cáo, ví dụ rev_total của new_value).
        "sort_series_type": "name", "sort_series_ascending": False,
        "logAxis": log, "logAxisSecondary": False, "y_axis_bounds_secondary": [0, 1],
        "truncateYAxis": not log, "show_legend": True, "legendOrientation": "top", "legendType": "scroll",
        "x_axis_title": "Lô", "x_axis_title_margin": 30, "row_limit": 1000, "row_limit_b": 1000,
        "y_axis_format": fmt, "y_axis_format_secondary": "SMART_NUMBER", "zoomable": False,
        "color_scheme": "supersetColors",
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:18088")
    ap.add_argument("--user", default="admin")
    ap.add_argument("--password", default="admin")
    ap.add_argument("--log-reports", default="auto",
                    help="báo cáo vẽ trục log (danh sách cách bằng dấu phẩy; auto: khi 'không làm gì' lệch "
                         "đáp án quá 10 lần, ví dụ drift đổi đơn vị)")
    a = ap.parse_args()
    api = Api(a.url, a.user, a.password)
    db = api.find("database", "database_name", "trino_iceberg")
    if db:
        db_id = db[0]["id"]
    else:  # chưa có kết nối: tạo (Trino trong mạng compose, catalog iceberg)
        db_id = api.req("POST", "/api/v1/database/", {
            "database_name": "trino_iceberg", "sqlalchemy_uri": "trino://superset@trino:8080/iceberg",
            "expose_in_sqllab": True})["id"]

    old = api.find("dashboard", "slug", SLUG)
    for d in old:
        api.req("DELETE", f"/api/v1/dashboard/{d['id']}")

    ds_status = dataset(api, db_id, PREFIX + "trạng thái lô mới nhất", STATUS_SQL)
    ds_now = dataset(api, db_id, PREFIX + "lô hiện tại", NOW_SQL)
    ds_cmp = dataset(api, db_id, PREFIX + "so sánh theo lô", COMPARE_SQL)

    log = set()
    if a.log_reports == "auto":
        res = api.req("POST", "/api/v1/sqllab/execute/", {
            "database_id": db_id, "runAsync": False, "schema": NS,
            "sql": f"SELECT report_id FROM {NS}.report_compare GROUP BY report_id "
                   "HAVING max(value_nothing) > 10 * max(value_truth)"})
        log = {r["report_id"] for r in res.get("data", [])}
    elif a.log_reports:
        log = set(a.log_reports.split(","))

    hbs = {"query_mode": "raw", "row_limit": 100, "order_by_cols": [], "adhoc_filters": []}
    c_now = chart(api, PREFIX + "Lô hiện tại và sự cố đang mở", "handlebars", ds_now, {
        **hbs, "all_columns": ["lo", "column_name", "drift_type", "certainty", "n_suspect_cur"],
        "handlebarsTemplate": NOW_HBS, "styleTemplate": ""})
    c_status = chart(api, PREFIX + "Trạng thái 16 báo cáo ở lô mới nhất", "handlebars", ds_status, {
        **hbs, "all_columns": ["report_id", "value_txt", "mau", "mode", "read_batch", "batch", "label"],
        "order_by_cols": [json.dumps(["report_id", True])],
        "handlebarsTemplate": STATUS_HBS, "styleTemplate": ""})
    # Định dạng trục y (d3-format): rev_total cỡ 1.5e10 nên cần 5 chữ số có nghĩa mới thấy chênh lệch giữa các đường.
    fmts = {"rev_total": ",.5~s", "return_rate": ",.4f"}
    c_lines = [chart(api, PREFIX + f"{rid} theo lô", "mixed_timeseries", ds_cmp,
                     line_params(rid, rid in log, fmts[rid])) for rid in ("rev_total", "return_rate")]

    layout = [  # (id biểu đồ hoặc markdown, rộng, cao)
        [(c_now, 5, 36), ("md", 7, 36)],
        [(c_status, 12, 72)],
        [(c_lines[0], 6, 60), (c_lines[1], 6, 60)],
    ]
    pos = {"DASHBOARD_VERSION_KEY": "v2",
           "ROOT_ID": {"type": "ROOT", "id": "ROOT_ID", "children": ["GRID_ID"]},
           "GRID_ID": {"type": "GRID", "id": "GRID_ID", "children": [], "parents": ["ROOT_ID"]},
           "HEADER_ID": {"type": "HEADER", "id": "HEADER_ID", "meta": {"text": DASH}}}
    for i, row in enumerate(layout):
        rid = f"ROW-{i}"
        pos["GRID_ID"]["children"].append(rid)
        pos[rid] = {"type": "ROW", "id": rid, "children": [], "parents": ["ROOT_ID", "GRID_ID"],
                    "meta": {"background": "BACKGROUND_TRANSPARENT"}}
        for j, (cid, w, h) in enumerate(row):
            key = f"{'MARKDOWN' if cid == 'md' else 'CHART'}-{i}-{j}"
            pos[rid]["children"].append(key)
            if cid == "md":
                pos[key] = {"type": "MARKDOWN", "id": key, "children": [], "parents": ["ROOT_ID", "GRID_ID", rid],
                            "meta": {"code": MODE_LEGEND, "width": w, "height": h}}
            else:
                pos[key] = {"type": "CHART", "id": key, "children": [], "parents": ["ROOT_ID", "GRID_ID", rid],
                            "meta": {"chartId": cid, "width": w, "height": h}}
    roles = api.req("GET", "/api/v1/dashboard/related/roles", params={"q": json.dumps({"page_size": 100})})
    public = [r["value"] for r in roles.get("result", []) if r.get("text") == "Public"]
    dash = api.req("POST", "/api/v1/dashboard/", {
        "dashboard_title": DASH, "slug": SLUG, "published": True, "roles": public,
        "position_json": json.dumps(pos, ensure_ascii=False),
        "json_metadata": json.dumps({"refresh_frequency": 10, "color_scheme": "", "native_filter_configuration": [],
                                     "label_colors": LABEL_COLORS}, ensure_ascii=False),
    })
    for cid in [c_now, c_status, *c_lines]:
        api.req("PUT", f"/api/v1/chart/{cid}", {"dashboards": [dash["id"]]})
    print(f"Dashboard #{dash['id']}: {a.url}/superset/dashboard/{SLUG}/ (vai trò Public: {public or 'không có'}; "
          f"trục log: {sorted(log) or 'không'})")


if __name__ == "__main__":
    main()
