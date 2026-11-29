"""Dựng dashboard "ContractGate" trên Superset qua REST API (M7, SPEC §14). Chỉ dùng thư viện chuẩn.

Chạy khi Superset đã healthy và `cg serve-trino` (không `--production`) đã ghi ít nhất một lô:
    .venv-cg/bin/python demo/deploy/superset/build_dashboard.py [--ns cg] [--slug contractgate] [--title ...] [--q1]

Mỗi namespace Iceberg một dashboard (demo: màn 1 `cg_unit`, màn 2 `cg`). `--q1` thêm bảng q1 ở lô hiện tại theo nhóm
(đáp án, không làm gì, hoàn tác theo cột, hoàn tác theo sự kiện), đọc `report_variants`.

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

MODE_LEGEND = (
    "**Chế độ hiển thị** (cột Chế độ của bảng trạng thái)\n\n"
    "- ⬜ **full**: số mới nhất, không có sự cố liên quan.\n"
    "- 🟦 **pass**: có sự cố, nhưng mọi cách hiểu dữ liệu lỗi cho cùng kết quả: hiện số mới, kèm khoảng [min, max].\n"
    "- 🟩 **clean**: hiện số trên khung nhìn đã hoàn tác các sự kiện gây lỗi (thiếu hoặc cũ, không sai).\n"
    "- 🟧 **pin**: hiện số ở lô trước khi lỗi bắt đầu.\n"
    "- 🟥 **warn**: hiện số mới kèm cảnh báo."
)

# Cùng chú thích, gọi chế độ bằng tiếng Việt (tùy chọn --bao-cao, cho người xem không chuyên).
MODE_LEGEND_VI = (
    "**Ý nghĩa cột Chế độ**\n\n"
    "- ⬜ **Bình thường**: số mới nhất; báo cáo không dính tới dữ liệu lỗi.\n"
    "- 🟦 **Số mới, kèm khoảng**: có lỗi, nhưng hiểu dữ liệu lỗi theo cách nào thì kết quả cũng gần như nhau, nên vẫn "
    "hiện số mới, kèm khoảng giá trị có thể.\n"
    "- 🟩 **Đã làm sạch**: biết chắc dòng nào lỗi, hiện số sau khi bỏ tác động của các dòng đó.\n"
    "- 🟧 **Giữ số cũ**: không chắc dòng nào lỗi, hiện số của lô trước khi lỗi xảy ra.\n"
    "- 🟥 **Cảnh báo**: chủ báo cáo chọn xem số mới kèm cảnh báo."
)

# Chế độ ghi bằng tiếng Việt cho người xem không chuyên (tùy chọn --bao-cao).
MODE_VI = {
    "full": "Bình thường",
    "pass": "Số mới, kèm khoảng",
    "clean": "Đã làm sạch",
    "pin": "Giữ số cũ",
    "warn": "Cảnh báo",
}


def status_sql(names: dict[str, str]) -> str:
    """Bảng trạng thái chỉ gồm các báo cáo trong `names` (mã → tên hiển thị), theo thứ tự đó, chế độ tiếng Việt."""
    ids = ", ".join(f"'{k}'" for k in names)
    ten = " ".join(f"WHEN '{k}' THEN '{v}'" for k, v in names.items())
    thu_tu = " ".join(f"WHEN '{k}' THEN {i}" for i, k in enumerate(names))
    mode = " ".join(f"WHEN '{k}' THEN '{v}'" for k, v in MODE_VI.items())
    return (
        STATUS_SQL.replace(
            "SELECT r.report_id,",
            f"SELECT CASE r.report_id {ten} END AS report_id, "
            f"CASE r.report_id {thu_tu} END AS thu_tu,",
        ).replace("r.mode, r.read_batch", f"CASE r.mode {mode} END AS mode, r.read_batch", 1)
        + f"\n  AND r.report_id IN ({ids})"
    )


STATUS_SQL = """SELECT r.report_id, r.mode, r.read_batch, r.batch, r.label,
  CASE r.mode WHEN 'full' THEN '⬜' WHEN 'pass' THEN '🟦' WHEN 'clean' THEN '🟩' WHEN 'pin' THEN '🟧'
       ELSE '🟥' END AS mau,
  CASE WHEN r.value IS NULL THEN '—' WHEN abs(r.value) >= 1000 THEN format('%,.0f', r.value)
       ELSE format('%.4f', r.value) END AS value_txt
FROM {ns}.report_results r
WHERE r.batch = (SELECT max(batch) FROM {ns}.report_results)"""

# Chỉ dùng thẻ mà bộ lọc HTML mặc định của Superset cho phép (không <style>, không class): màu theo chế độ là ô
# vuông màu (emoji) đứng trước tên chế độ.
STATUS_HBS = """<table>
<thead><tr><th>Báo cáo&emsp;</th><th>Giá trị&emsp;</th><th>Chế độ&emsp;</th><th>Đang đọc lô&emsp;</th><th>Nhãn</th></tr>
</thead><tbody>
{{#each data}}<tr><td><code>{{this.report_id}}</code>&emsp;</td><td>{{this.value_txt}}&emsp;</td>
<td>{{this.mau}} <b>{{this.mode}}</b>&emsp;</td><td>{{this.read_batch}}&emsp;</td><td>{{this.label}}</td></tr>
{{/each}}</tbody></table>"""

NOW_SQL = """SELECT b.lo, i.column_name, i.drift_type, i.certainty, i.n_suspect_cur
FROM (SELECT max(batch) AS lo FROM {ns}.report_results) b
LEFT JOIN {ns}.incidents i ON i.batch = b.lo"""

NOW_HBS = """<h1>Lô {{data.[0].lo}}</h1>
{{#if data.[0].column_name}}<h3>🟥 Sự cố đang mở</h3><ul>
{{#each data}}<li><b>{{this.column_name}}</b> · {{this.drift_type}} · chắc chắn: {{this.certainty}} ·
{{this.n_suspect_cur}} dòng nghi lỗi</li>{{/each}}</ul>
{{else}}<h3>🟩 Không có sự cố đang mở</h3>{{/if}}"""

# Khoảng [range_min, range_max] của cổng lấy từ report_results; chỉ có ở lô mà cổng có khoảng (pass, clean: có sự
# cố đang mở). Dải tô vẽ bằng hai lớp vùng xếp chồng: lớp dưới = range_min (trong suốt), lớp trên = range_max − range_min.
COMPARE_SQL = """SELECT c.report_id, c.batch, lpad(CAST(c.batch AS VARCHAR), 2, '0') AS lo_txt, c.value_gate, c.value_nothing, c.value_cb_branch, c.value_truth,
  CASE WHEN c.batch BETWEEN c.drift_start AND c.drift_end THEN 1 END AS vung_drift,
  CASE WHEN c.batch = c.fix_batch THEN 1 END AS lo_sua,
  CASE WHEN c.batch = c.fix_batch THEN c.value_truth END AS lo_sua_gia,
  r.range_min AS khoang_duoi, r.range_max - r.range_min AS khoang_rong
FROM {ns}.report_compare c
LEFT JOIN {ns}.report_results r ON r.report_id = c.report_id AND r.batch = c.batch"""

# q1 ở lô hiện tại, theo nhóm (l_returnflag, l_linestatus): count_order của từng biến thể. Biến thể làm sạch chỉ có ở
# lô có sự cố mở; lô khác ghi "—". (Trino `format('%,d', NULL)` trả chuỗi "null", nên kiểm NULL trước.)
Q1_SQL = """WITH g AS (
  SELECT v.variant, x.l_returnflag, x.l_linestatus, x.count_order
  FROM {ns}.report_variants v
  CROSS JOIN UNNEST(CAST(json_parse(v.result_json)
    AS ARRAY(ROW(l_returnflag VARCHAR, l_linestatus VARCHAR, count_order BIGINT)))) AS x
  WHERE v.report_id = 'q1' AND v.batch = (SELECT max(batch) FROM {ns}.report_results))
SELECT l_returnflag || ', ' || l_linestatus AS nhom,
  CASE WHEN max(CASE WHEN variant = 'truth' THEN count_order END) IS NULL THEN '—'
       ELSE format('%,d', max(CASE WHEN variant = 'truth' THEN count_order END)) END AS dap_an,
  CASE WHEN max(CASE WHEN variant = 'full' THEN count_order END) IS NULL THEN '—'
       ELSE format('%,d', max(CASE WHEN variant = 'full' THEN count_order END)) END AS khong_lam_gi,
  CASE WHEN max(CASE WHEN variant = 'revert' THEN count_order END) IS NULL THEN '—'
       ELSE format('%,d', max(CASE WHEN variant = 'revert' THEN count_order END)) END AS theo_cot,
  CASE WHEN max(CASE WHEN variant = 'revert_event' THEN count_order END) IS NULL THEN '—'
       ELSE format('%,d', max(CASE WHEN variant = 'revert_event' THEN count_order END)) END AS theo_su_kien
FROM g GROUP BY 1 ORDER BY 1"""

Q1_HBS = """<table>
<thead><tr><th>Nhóm (cờ trả, trạng thái)&emsp;</th><th>Đáp án&emsp;</th><th>Không làm gì&emsp;</th>
<th>Hoàn tác theo cột&emsp;</th><th>Hoàn tác theo sự kiện (cổng)</th></tr></thead><tbody>
{{#each data}}<tr><td><b>{{this.nhom}}</b>&emsp;</td><td>{{this.dap_an}}&emsp;</td><td>{{this.khong_lam_gi}}&emsp;</td>
<td>{{this.theo_cot}}&emsp;</td><td>{{this.theo_su_kien}}</td></tr>{{/each}}</tbody></table>
<p>count_order của q1 ở lô hiện tại. Hoàn tác theo cột chỉ đưa cột lỗi về giá trị cũ nên có thể sinh tổ hợp
(N, F) không có trong dữ liệu sạch; hoàn tác theo sự kiện bỏ qua cả sự kiện gây lỗi.</p>"""

LINES = [
    ("value_truth", "Đáp án"),
    ("value_nothing", "Không làm gì"),
    ("value_cb_branch", "Circuit breaker từng nhánh"),
    ("value_gate", "Cổng (gate_revert_event)"),
]
BARS = [("vung_drift", "Lô drift"), ("lo_sua", "Lô sửa F")]
BAND = [("khoang_duoi", "Khoảng của cổng: cận dưới"), ("khoang_rong", "Khoảng [min, max] của cổng")]
F_POINT = ("lo_sua_gia", "Lô sửa F")
# Màu cố định theo nhãn (cùng màu với hình của báo cáo benchmark, cg/bench/plots.py).
LABEL_COLORS = {
    "Đáp án": "#212121",
    "Không làm gì": "#9e9e9e",
    "Circuit breaker từng nhánh": "#e65100",
    "Cổng (gate_revert_event)": "#1b5e20",
    "Lô drift": "#9e9e9e",
    "Lô sửa F": "#c62828",
    # Lớp dưới của dải chỉ để xếp chồng: trong suốt.
    "Khoảng của cổng: cận dưới": "rgba(0,0,0,0)",
    "Khoảng [min, max] của cổng": "#43a047",
}


class Api:
    """REST API của Superset qua phiên đăng nhập (cookie). Không dùng JWT: khi có vai trò Public, FAB phục vụ mọi
    endpoint mà Public được phép như người dùng ẩn danh trước khi đọc JWT, nên token admin bị bỏ qua (NOTES.md, M7)."""

    def __init__(self, base: str, user: str, password: str) -> None:
        import http.cookiejar

        self.base = base.rstrip("/")
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )
        form = urllib.parse.urlencode({"username": user, "password": password}).encode()
        self.opener.open(
            urllib.request.Request(self.base + "/login/", data=form, method="POST"), timeout=60
        )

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


def dataset(api: Api, db_id: int, ns: str, name: str, sql: str) -> int:
    for d in api.find("dataset", "table_name", name):
        api.req("DELETE", f"/api/v1/dataset/{d['id']}")
    return api.req(
        "POST",
        "/api/v1/dataset/",
        {"database": db_id, "schema": ns, "table_name": name, "sql": sql.format(ns=ns)},
    )["id"]


def chart(api: Api, name: str, viz: str, ds_id: int, params: dict) -> int:
    for c in api.find("chart", "slice_name", name):
        api.req("DELETE", f"/api/v1/chart/{c['id']}")
    params = {"datasource": f"{ds_id}__table", "viz_type": viz, **params}
    return api.req(
        "POST",
        "/api/v1/chart/",
        {
            "slice_name": name,
            "viz_type": viz,
            "datasource_id": ds_id,
            "datasource_type": "table",
            "params": json.dumps(params, ensure_ascii=False),
        },
    )["id"]


def _metric(col: str, label: str) -> dict:
    return {
        "expressionType": "SQL",
        "sqlExpression": f"MAX({col})",
        "label": label,
        "optionName": f"m_{col}",
    }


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


def line_params(rid: str, log: bool, fmt: str, lines=LINES, band: bool = False) -> dict:
    if band:
        # Truy vấn B trên trục chính: dải [min, max] của cổng (hai lớp xếp chồng), không điểm đánh dấu.
        # Superset xếp lớp theo tổng giảm dần (sort_series_typeB = "sum"), làm lớp độ rộng nằm dưới; xếp theo tên
        # giảm dần để lớp "cận dưới" (trong suốt) nằm dưới và lớp độ rộng chồng lên trên nó.
        # Trục x dạng danh mục (lô "00".."30"): khi cả hai trục là trục số, echarts xếp chồng theo chiều x (dải bị
        # dời sang phải, trục x kéo tới 38); trục danh mục thì xếp chồng theo y.
        b = {
            "metrics_b": [_metric(c, lbl) for c, lbl in BAND],
            "stackB": "Stack",
            "markerEnabledB": False,
            "markerSizeB": 0,
            "yAxisIndexB": 0,
            "opacityB": 0.25,
            "sort_series_typeB": "name",
            "sort_series_ascendingB": False,
            "x_axis": "lo_txt",
            "x_axis_sort": "lo_txt",
            "x_axis_sort_asc": True,
        }
    else:
        # Truy vấn B trên trục phụ 0–1: "Lô drift" là vùng tô (area), "Lô sửa F" là một điểm ở đỉnh.
        b = {
            "metrics_b": [_metric(c, lbl) for c, lbl in BARS],
            "markerEnabledB": True,
            "markerSizeB": 12,
            "yAxisIndexB": 1,
            "opacityB": 0.2,
        }
    return {
        "x_axis": "batch",
        "time_grain_sqla": None,
        **({k: b.pop(k) for k in ("x_axis", "x_axis_sort", "x_axis_sort_asc")} if band else {}),
        "metrics": [_metric(c, lbl) for c, lbl in lines],
        "groupby": [],
        "adhoc_filters": _flt(rid),
        "groupby_b": [],
        "adhoc_filters_b": _flt(rid),
        **b,
        "seriesType": "line",
        "seriesTypeB": "line",
        "area": False,
        "areaB": True,
        "opacity": 1,
        "markerEnabled": True,
        "markerSize": 5,
        "yAxisIndex": 0,
        # Mặc định Superset xếp chuỗi theo tổng giảm dần; xếp theo tên giảm dần để đường "Cổng" vẽ sau đường
        # "Không làm gì" (hai đường trùng nhau ở một số báo cáo, ví dụ rev_total của new_value).
        "sort_series_type": "name",
        "sort_series_ascending": False,
        "logAxis": log,
        "logAxisSecondary": False,
        "y_axis_bounds_secondary": [0, 1],
        "truncateYAxis": not log,
        "truncateXAxis": True,
        "show_legend": True,
        "legendOrientation": "top",
        "legendType": "scroll",
        "x_axis_title": "Lô",
        "x_axis_title_margin": 30,
        "row_limit": 1000,
        "row_limit_b": 1000,
        "y_axis_format": fmt,
        "y_axis_format_secondary": "SMART_NUMBER",
        "zoomable": False,
        "color_scheme": "supersetColors",
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:18088")
    ap.add_argument("--user", default="admin")
    ap.add_argument("--password", default="admin")
    ap.add_argument("--ns", default="cg", help="namespace Iceberg mà dashboard đọc")
    ap.add_argument("--slug", default="contractgate")
    ap.add_argument("--title", default="ContractGate")
    ap.add_argument(
        "--q1", action="store_true", help="thêm bảng q1 theo nhóm (cần report_variants)"
    )
    ap.add_argument(
        "--charts",
        default="rev_total,return_rate",
        help="biểu đồ đường, cách bằng dấu phẩy: tên báo cáo scalar (bốn đường), <tên>_zoom (bỏ đường "
        "'Không làm gì' để phóng to ba đường còn lại), hoặc <tên>_band (bốn đường + dải [min, max] "
        "của cổng ở các lô có sự cố + điểm lô sửa F)",
    )
    ap.add_argument(
        "--note", default="", help="chú thích Markdown đặt ngay dưới biểu đồ đường đầu tiên"
    )
    ap.add_argument(
        "--bao-cao",
        default="",
        help="chỉ hiện các báo cáo này trong bảng trạng thái, dạng 'mã:Tên hiển thị,…' (cho người xem không chuyên; "
        "nên chọn báo cáo ra một con số). Mặc định: cả 16 báo cáo, tên kỹ thuật.",
    )
    ap.add_argument(
        "--log-reports",
        default="",
        help="báo cáo vẽ trục log (cách bằng dấu phẩy; auto: khi 'không làm gì' lệch đáp án quá 10 lần "
        "ở dữ liệu lúc dựng). Mặc định không dùng trục log.",
    )
    a = ap.parse_args()
    ns, slug = a.ns, a.slug
    pre = f"[{ns}] "  # tiền tố tên dataset / biểu đồ do script tạo, theo namespace
    api = Api(a.url, a.user, a.password)
    db = api.find("database", "database_name", "trino_iceberg")
    if db:
        db_id = db[0]["id"]
    else:  # chưa có kết nối: tạo (Trino trong mạng compose, catalog iceberg)
        db_id = api.req(
            "POST",
            "/api/v1/database/",
            {
                "database_name": "trino_iceberg",
                "sqlalchemy_uri": "trino://superset@trino:8080/iceberg",
                "expose_in_sqllab": True,
            },
        )["id"]

    old = api.find("dashboard", "slug", slug)
    for d in old:
        api.req("DELETE", f"/api/v1/dashboard/{d['id']}")

    names = dict(x.split(":", 1) for x in a.bao_cao.split(",") if x) if a.bao_cao else {}
    ds_status = dataset(
        api, db_id, ns, pre + "trạng thái lô mới nhất", status_sql(names) if names else STATUS_SQL
    )
    ds_now = dataset(api, db_id, ns, pre + "lô hiện tại", NOW_SQL)
    ds_cmp = dataset(api, db_id, ns, pre + "so sánh theo lô", COMPARE_SQL)

    log = set()
    if a.log_reports == "auto":
        res = api.req(
            "POST",
            "/api/v1/sqllab/execute/",
            {
                "database_id": db_id,
                "runAsync": False,
                "schema": ns,
                "sql": f"SELECT report_id FROM {ns}.report_compare GROUP BY report_id "
                "HAVING max(value_nothing) > 10 * max(value_truth)",
            },
        )
        log = {r["report_id"] for r in res.get("data", [])}
    elif a.log_reports:
        log = set(a.log_reports.split(","))

    hbs = {"query_mode": "raw", "row_limit": 100, "order_by_cols": [], "adhoc_filters": []}
    c_now = chart(
        api,
        pre + "Lô hiện tại và sự cố đang mở",
        "handlebars",
        ds_now,
        {
            **hbs,
            "all_columns": ["lo", "column_name", "drift_type", "certainty", "n_suspect_cur"],
            "handlebarsTemplate": NOW_HBS,
            "styleTemplate": "",
        },
    )
    c_status = chart(
        api,
        pre + ("Các báo cáo trên dashboard" if names else "Trạng thái 16 báo cáo ở lô mới nhất"),
        "handlebars",
        ds_status,
        {
            **hbs,
            "all_columns": [
                "report_id",
                "value_txt",
                "mau",
                "mode",
                "read_batch",
                "batch",
                "label",
            ],
            "order_by_cols": [json.dumps(["thu_tu" if names else "report_id", True])],
            # Tên tiếng Việt: chữ thường thay cho phông mã.
            "handlebarsTemplate": STATUS_HBS.replace("<code>", "").replace("</code>", "")
            if names
            else STATUS_HBS,
            "styleTemplate": "",
        },
    )
    # Định dạng trục y (d3-format): rev_total cỡ 1.5e10 nên cần 5 chữ số có nghĩa mới thấy chênh lệch giữa các đường.
    fmts = {"rev_total": ",.5~s", "return_rate": ",.4f"}
    c_lines = []
    for spec in a.charts.split(","):
        rid = spec.removesuffix("_zoom").removesuffix("_band")
        zoom, band = spec.endswith("_zoom"), spec.endswith("_band")
        if zoom:
            title, lines = (
                f"{rid} theo lô, phóng to (bỏ đường Không làm gì)",
                [x for x in LINES if x[0] != "value_nothing"],
            )
        elif band:
            title, lines = f"{rid} theo lô, kèm khoảng [min, max] của cổng", [*LINES, F_POINT]
        else:
            title, lines = f"{rid} theo lô", LINES
        c_lines.append(
            chart(
                api,
                pre + title,
                "mixed_timeseries",
                ds_cmp,
                line_params(rid, rid in log, fmts.get(rid, ",.5~s"), lines, band),
            )
        )

    layout = [  # (id biểu đồ hoặc markdown, rộng, cao)
        [(c_now, 5, 36), ("md", 7, 36)],
        [(c_status, 12, 72)],
        [(c_lines[0], 6, 60), (c_lines[1], 6, 60)],
    ]
    if a.note:
        layout.append([("note", 6, 22)])
    charts = [c_now, c_status, *c_lines]
    if a.q1:
        ds_q1 = dataset(api, db_id, ns, pre + "q1 theo nhóm", Q1_SQL)
        c_q1 = chart(
            api,
            pre + "q1 ở lô hiện tại: hoàn tác theo cột và theo sự kiện",
            "handlebars",
            ds_q1,
            {
                **hbs,
                "all_columns": ["nhom", "dap_an", "khong_lam_gi", "theo_cot", "theo_su_kien"],
                "handlebarsTemplate": Q1_HBS,
                "styleTemplate": "",
            },
        )
        layout.insert(2, [(c_q1, 12, 34)])
        charts.append(c_q1)
    pos = {
        "DASHBOARD_VERSION_KEY": "v2",
        "ROOT_ID": {"type": "ROOT", "id": "ROOT_ID", "children": ["GRID_ID"]},
        "GRID_ID": {"type": "GRID", "id": "GRID_ID", "children": [], "parents": ["ROOT_ID"]},
        "HEADER_ID": {"type": "HEADER", "id": "HEADER_ID", "meta": {"text": a.title}},
    }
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
        for j, (cid, w, h) in enumerate(row):
            key = f"{'MARKDOWN' if cid in ('md', 'note') else 'CHART'}-{i}-{j}"
            pos[rid]["children"].append(key)
            if cid in ("md", "note"):
                code = (MODE_LEGEND_VI if names else MODE_LEGEND) if cid == "md" else a.note
                pos[key] = {
                    "type": "MARKDOWN",
                    "id": key,
                    "children": [],
                    "parents": ["ROOT_ID", "GRID_ID", rid],
                    "meta": {"code": code, "width": w, "height": h},
                }
            else:
                pos[key] = {
                    "type": "CHART",
                    "id": key,
                    "children": [],
                    "parents": ["ROOT_ID", "GRID_ID", rid],
                    "meta": {"chartId": cid, "width": w, "height": h},
                }
    roles = api.req(
        "GET", "/api/v1/dashboard/related/roles", params={"q": json.dumps({"page_size": 100})}
    )
    public = [r["value"] for r in roles.get("result", []) if r.get("text") == "Public"]
    dash = api.req(
        "POST",
        "/api/v1/dashboard/",
        {
            "dashboard_title": a.title,
            "slug": slug,
            "published": True,
            "roles": public,
            "position_json": json.dumps(pos, ensure_ascii=False),
            "json_metadata": json.dumps(
                {
                    "refresh_frequency": 10,
                    "color_scheme": "",
                    "native_filter_configuration": [],
                    "label_colors": LABEL_COLORS,
                },
                ensure_ascii=False,
            ),
        },
    )
    for cid in charts:
        api.req("PUT", f"/api/v1/chart/{cid}", {"dashboards": [dash["id"]]})
    print(
        f"Dashboard #{dash['id']}: {a.url}/superset/dashboard/{slug}/ (vai trò Public: {public or 'không có'}; "
        f"trục log: {sorted(log) or 'không'})"
    )


if __name__ == "__main__":
    main()
