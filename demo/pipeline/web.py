"""Trang điều khiển của demo đủ đường ống (M18): container `app` (http://localhost:18095/) hoặc
`demo/deploy/duong_ong.sh giao-dien` từ máy.

Người trình bày bấm "Ghi lô tiếp theo" và xem lô đó đi qua từng chặng: ứng dụng ghi Postgres → Debezium nạp vào Iceberg →
dịch vụ ReadGuard quyết định → dashboard Superset. Trang chỉ đọc trạng thái (Postgres, tag Iceberg, `report_results`,
`app_reference`) và gọi đúng các hàm của CLI (`app.write`, đặt lại, dựng dashboard) trong một luồng nền, mỗi lúc một
việc. Không có logic quyết định ở đây.

Chỉ dùng thư viện chuẩn (`http.server`, `string.Template`): thư viện web (fastapi, jinja2) chỉ được dùng trong
`cg/web/` (tests/test_architecture.py), để demo chạy được khi chưa cài `cg[web]`.
"""

from __future__ import annotations

import functools
import gc
import os
import subprocess
import threading
import time
import traceback
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from string import Template
from urllib.parse import parse_qs

import pandas as pd

from cg.engines.trino import loaded_batch, ns
from demo import DEMO_DIR
from demo.pipeline import app as A
from demo.pipeline import ops
from demo.pipeline.compare import catalog

PAGE = Template(
    (Path(__file__).parent / "templates" / "dieu_khien.html").read_text(encoding="utf-8")
)
SCRIPT = DEMO_DIR / "deploy" / "duong_ong.sh"
MODE_TEXT = {
    "full": "Bình thường",
    "pass": "Bình thường",
    "clean": "Đã loại dòng nghi lỗi",
    "pin": "Tạm giữ số cũ",
    "warn": "Cần kiểm tra",
}


class Job:
    """Một việc chạy nền (ghi lô, đặt lại, dựng dashboard) và nhật ký của nó. Mỗi lúc chỉ một việc."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.name: str | None = None
        self.lines: list[str] = []
        self.started = 0.0
        self.ok: bool | None = None

    def busy(self) -> bool:
        return self.name is not None and self.ok is None

    def log(self, msg: str) -> None:
        with self.lock:
            self.lines.append(f"{time.strftime('%H:%M:%S')}  {msg}")
            self.lines = self.lines[-200:]

    def start(self, name: str, fn) -> bool:
        if self.busy():
            return False
        self.name, self.ok, self.started = name, None, time.time()
        self.log(f"Bắt đầu: {name}")

        def run():
            try:
                fn()
                self.ok = True
                self.log(f"Xong: {name} ({time.time() - self.started:.0f} s)")
            except BaseException as e:  # noqa: BLE001 - hiện lỗi trên trang, không làm chết máy chủ
                self.ok = False
                self.log(f"LỖI: {type(e).__name__}: {e}")
                for x in traceback.format_exc().splitlines()[-6:]:
                    self.log(x)

        threading.Thread(target=run, daemon=True).start()
        return True

    def shell(self, *args: str) -> None:
        p = subprocess.Popen(
            [str(SCRIPT), *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        )
        for line in p.stdout:
            if line.strip():
                self.log(line.rstrip())
        if p.wait():
            raise RuntimeError(f"{SCRIPT.name} {' '.join(args)} trả mã {p.returncode}")


def state(cfg, seed: int) -> dict:
    out: dict = {"errors": [], "served": -1, "rows": [], "incidents": []}
    try:
        with A.connect() as conn:
            out["pg"] = A.done_batch(conn)
    except Exception as e:  # noqa: BLE001
        out["pg"] = -1
        out["errors"].append(f"Postgres nguồn: {e}")
    try:
        cat = catalog()
        out["iceberg"] = loaded_batch(cat)
        out.update(_results(cat))
    except Exception as e:  # noqa: BLE001
        out["iceberg"] = -1
        out["errors"].append(f"Iceberg: {e}")
    gc.collect()  # dọn hệ thống tệp S3 của các bảng vừa nạp (giữ socket)
    t = A.run_dir(cfg, seed) / "thoi_gian.csv"
    out["timing"] = pd.read_csv(t).tail(8).iloc[::-1].to_dict("records") if t.exists() else []
    return out


@functools.cache
def names() -> dict[str, str]:
    """Mã báo cáo → tên tiếng Việt (`description` trong hợp đồng báo cáo của demo)."""
    from cg.reports.registry import load_reports
    from demo.pipeline.compare import REPORTS

    return {r.id: r.description or r.id for r in load_reports(REPORTS)}


def _results(cat) -> dict:
    """Quyết định ở lô mới nhất mà ReadGuard đã xử lý, kèm đáp án và số "không làm gì" (báo cáo một số)."""
    ident = f"{ns()}.report_results"
    if not cat.table_exists(ident):
        return {"served": -1, "rows": [], "incidents": []}
    res = (
        cat.load_table(ident)
        .scan(selected_fields=("report_id", "batch", "mode", "read_batch", "value", "label"))
        .to_pandas()
    )
    if res.empty:
        return {"served": -1, "rows": [], "incidents": []}
    b = int(res.batch.max())
    now = res[res.batch == b].sort_values("report_id")
    ref = {}
    if cat.table_exists(f"{ns()}.app_reference"):
        r = cat.load_table(f"{ns()}.app_reference").scan().to_pandas()
        ref = {x.report_id: x for x in r[r.batch == b].itertuples()}
    rows = []
    for x in now.itertuples():
        rf = ref.get(x.report_id)
        rows.append(
            {
                "id": x.report_id,
                "name": names().get(x.report_id, x.report_id),
                "mode": x.mode,
                "read_batch": int(x.read_batch),
                "value": x.value,
                "truth": None if rf is None else rf.value_truth,
                "nothing": None if rf is None else rf.value_nothing,
                "label": x.label,
            }
        )
    inc = []
    if cat.table_exists(f"{ns()}.incidents"):
        i = cat.load_table(f"{ns()}.incidents").scan().to_pandas()
        inc = i[i.batch == b].to_dict("records")
    modes = now["mode"].value_counts().to_dict()
    return {"served": b, "rows": rows, "incidents": inc, "modes": modes}


def fmt(v) -> str:
    """Số kiểu Việt Nam cho bảng: phân cách nghìn bằng dấu chấm, thập phân bằng dấu phẩy."""
    if v is None or v != v:
        return "—"
    s = f"{v:,.0f}" if abs(v) >= 1000 else f"{v:,.4f}"
    return s.replace(",", "\0").replace(".", ",").replace("\0", ".")


def lech(v, truth) -> str:
    if v is None or truth is None or v != v or truth != truth or truth == 0:
        return ""
    d = (v - truth) / abs(truth) * 100
    if abs(d) < 0.005:
        return "khớp đáp án"
    return f"{d:+.2f}%".replace(".", ",")


def _n(x) -> str:
    return f"{int(x):,}".replace(",", ".")


def _stage(cls: str, k: str, title: str, big: str, desc: str) -> str:
    return (
        f'<div class="card stage {cls}"><div class="k">{k}</div><div class="t">{title}</div>'
        f'<div class="n">{big}</div><div class="d">{desc}</div></div>'
    )


def render(cfg, seed: int, st: dict, job: Job, ports: dict) -> str:
    """Toàn bộ trang (HTML), từ trạng thái `st` và việc nền `job`."""
    n, pg, ice, served = cfg.n_batches, st["pg"], st["iceberg"], st["served"]
    busy = job.busy()
    nxt = pg + 1
    drift_end = cfg.drift.start_batch + cfg.drift.duration - 1
    dash = f"http://localhost:{ports['superset']}/superset/dashboard/{ops.SLUG}/"
    dis = " disabled" if busy else ""
    out = [
        '<header><div class="in"><span class="logo"><i>R</i>Demo đủ đường ống</span>'
        '<span class="hint" style="margin:0">Postgres → Debezium → Iceberg → ReadGuard → Superset</span><nav>'
        f'<a href="{dash}" target="_blank">Dashboard Superset ↗</a>'
        f'<a href="http://localhost:{ports["readguard"]}/" target="_blank">Trang quản trị ReadGuard ↗</a>'
        f'<a href="http://localhost:{ports["minio"]}/" target="_blank">MinIO ↗</a></nav></div></header><main>'
    ]
    out += [f'<div class="banner bad">⚠ {escape(e)}</div>' for e in st["errors"]]
    if busy:
        out.append(
            f'<div class="banner run">⏳ Đang chạy: <b>{escape(job.name)}</b>. Trang tự tải lại mỗi 3 giây.</div>'
        )
    elif job.ok is False:
        out.append('<div class="banner bad">✖ Việc gần nhất bị lỗi, xem nhật ký bên dưới.</div>')
    out.append(
        "<h2>Đường đi của một lô</h2>"
        f'<p class="hint">Kịch bản <b>{cfg.id}</b>, SF {cfg.sf:g}, seed {seed}: cột <code>{cfg.drift.column}</code> '
        f"bị ghi sai ({cfg.drift.type}) từ lô {cfg.drift.start_batch} tới lô {drift_end}; nguồn sửa ở lô "
        f'{cfg.fix_batch}. Namespace Iceberg <code>{ns()}</code>.</p><div class="flow">'
    )
    lo = lambda b, empty: f"lô {b}" if b >= 0 else empty  # noqa: E731
    out.append(
        _stage(
            "ok" if pg >= 0 else "off",
            "1 · OLTP",
            "Postgres nguồn",
            lo(pg, "trống"),
            "Ứng dụng bán hàng ghi mỗi lô trong một giao dịch, kết thúc bằng <code>batch_marker</code>.",
        )
    )
    out.append(
        _stage(
            "ok" if ice >= 0 and ice == pg else ("wait" if pg >= 0 else "off"),
            "2 · CDC",
            "Debezium → Iceberg",
            lo(ice, "chưa có"),
            "Đọc WAL, ghi thêm vào nhật ký <code>dirty_*_log</code>, gắn tag <code>b&lt;lô&gt;</code>."
            + (" <b>Đang nạp…</b>" if ice < pg else ""),
        )
    )
    out.append(
        _stage(
            "ok" if served >= 0 and served == ice else ("wait" if ice >= 0 else "off"),
            "3 · Cổng đọc",
            "Dịch vụ ReadGuard",
            lo(served, "chưa có"),
            "Phát hiện lỗi và quyết định từng báo cáo."
            + (" <b>Đang xử lý…</b>" if served < ice else ""),
        )
    )
    out.append(
        _stage(
            "ok" if served >= 0 else "off",
            "4 · Hiển thị",
            "Dashboard Superset",
            lo(served, "—"),
            f'<a href="{dash}" target="_blank">Mở dashboard ↗</a>',
        )
    )
    out.append("</div>")
    full = nxt > n
    nxt_txt = "" if full else f" (lô {nxt})"
    out.append(
        '<div class="card" style="margin-top:16px"><div class="row" style="margin-top:0">'
        f'<form method="post" action="/ghi"><button class="main"{" disabled" if busy or full else ""}>'
        f"▶ Ghi lô tiếp theo{nxt_txt}</button></form>"
        '<form method="post" action="/ghi">Chạy liền tới lô '
        f'<input type="number" name="den" min="{min(nxt, n)}" max="{n}" value="{min(nxt + 4, n)}"> '
        f"<button{' disabled' if busy or full else ''}>Chạy</button></form>"
        '<span style="margin-left:auto"></span>'
        f'<form method="post" action="/dashboard"><button{dis}>Dựng lại dashboard Superset</button></form>'
        '<form method="post" action="/dat-lai" onsubmit="return confirm(\'Xóa toàn bộ dữ liệu của đường ống và '
        f'bắt đầu lại từ lô 0?\')"><button{dis}>↺ Đặt lại từ đầu</button></form></div><div class="timeline">'
    )
    for b in range(n + 1):
        cls = ["now" if b == served else ("done" if b <= served else "")]
        if cfg.drift.start_batch <= b <= drift_end:
            cls.append("drift")
        if b == cfg.fix_batch:
            cls.append("fix")
        out.append(f'<span class="{" ".join(cls)}" title="Lô {b}">{b}</span>')
    out.append(
        '</div><div class="legend"><span><i class="sw" style="background:var(--bad-bg)"></i>nguồn ghi sai</span>'
        '<span><i class="sw" style="background:var(--ok-bg)"></i>lô nguồn sửa</span>'
        '<span><i class="sw" style="background:var(--brand)"></i>lô ReadGuard vừa xử lý</span></div></div>'
    )
    out.append(f"<h2>Báo cáo ở lô {served if served >= 0 else '—'}: ReadGuard hiện gì</h2>")
    if st["incidents"]:
        items = "".join(
            f" Cột <code>{escape(str(i['column_name']))}</code> · {escape(str(i['drift_type']))} · chắc chắn "
            f"{escape(str(i['certainty']))} · {_n(i['n_suspect_cur'])} dòng nghi lỗi."
            for i in st["incidents"]
        )
        out.append(f'<div class="banner bad">🟥 <b>Đang có sự cố.</b>{items}</div>')
    elif served >= 0:
        out.append('<div class="banner ok">🟩 Không có sự cố: mọi báo cáo hiện số mới nhất.</div>')
    out.append(
        '<p class="hint">"Không làm gì" là số dashboard sẽ hiện nếu không có ReadGuard; "Đáp án" tính từ dữ liệu '
        'không có lỗi (chỉ demo mới có).</p><div class="card" style="padding:6px 10px"><table><tr><th>Báo cáo</th>'
        '<th>Tình trạng</th><th class="num">ReadGuard hiện</th><th class="num">Không làm gì</th>'
        '<th class="num">Đáp án</th></tr>'
    )
    for r in st["rows"]:
        note = f", số của lô {r['read_batch']}" if r["mode"] == "pin" else ""
        tag = (
            f'<span class="tag t-{r["mode"]}">{MODE_TEXT.get(r["mode"], r["mode"])}</span> '
            f'<small style="color:var(--muted)">{r["mode"]}{note}</small>'
        )
        if r["truth"] is not None:
            a, b = lech(r["value"], r["truth"]), lech(r["nothing"], r["truth"])
            nums = (
                f'<td class="num">{fmt(r["value"])}<br><small class="{"good" if a == "khớp đáp án" else ""}">{a}'
                f'</small></td><td class="num">{fmt(r["nothing"])}<br><small class="'
                f'{"bad" if b not in ("", "khớp đáp án") else ""}">{b}</small></td>'
                f'<td class="num">{fmt(r["truth"])}</td>'
            )
        else:
            nums = '<td class="num" colspan="3" style="color:var(--muted)">báo cáo nhiều dòng, xem trang quản trị</td>'
        out.append(
            f'<tr title="{escape(r["label"] or "")}"><td><b>{escape(r.get("name", r["id"]))}</b><br><small style="color:var(--muted)">{escape(r["id"])}</small></td><td>{tag}</td>{nums}</tr>'
        )
    if not st["rows"]:
        out.append(
            '<tr><td colspan="5" class="hint">Chưa có lô nào được xử lý. Bấm "Ghi lô tiếp theo".</td></tr>'
        )
    out.append(
        '</table></div><div class="grid2"><div><h2>Thời gian mỗi lô qua từng chặng</h2><p class="hint">Tính từ lúc '
        "ứng dụng bắt đầu ghi lô. ReadGuard hỏi lô mới mỗi 5 giây.</p>"
        '<div class="card" style="padding:6px 10px"><table><tr><th>Lô</th><th class="num">Sự kiện</th>'
        '<th class="num">Ghi Postgres</th><th class="num">CDC gắn tag</th><th class="num">ReadGuard xong</th></tr>'
    )
    for t in st["timing"]:
        out.append(
            f'<tr><td>{int(t["batch"])}</td><td class="num">{_n(t["events"])}</td>'
            f'<td class="num">{t["app_s"]:.1f} s</td><td class="num">{t["cdc_tag_s"]:.1f} s</td>'
            f'<td class="num">{t["readguard_s"]:.1f} s</td></tr>'
        )
    if not st["timing"]:
        out.append('<tr><td colspan="5" class="hint">Chưa có.</td></tr>')
    log = "\n".join(escape(x) for x in job.lines[-40:]) or "Chưa có thao tác nào."
    out.append(
        f'</table></div></div><div><h2>Nhật ký thao tác</h2><pre class="log">{log}</pre></div></div></main>'
    )
    return PAGE.substitute(refresh=3 if busy else 15, cols=n + 1, body="".join(out))


def make_handler(cfg, seed: int, job: Job, ports: dict):
    """Lớp xử lý HTTP: GET / hiện trang; POST /ghi, /dat-lai, /dashboard chạy việc nền rồi quay về trang."""

    def write(**kw):
        A.write(cfg, seed, wait=True, log=job.log, **kw)
        ops.ensure_dashboard(job.log)

    def reset():
        if ops.in_compose():
            ops.reset(cfg, seed, job.log)
        else:
            job.shell("reset", *([] if cfg.sf == 0.1 else ["--sf", f"{cfg.sf:g}"]))

    def dashboard():
        if ops.in_compose():
            ops.dashboard(job.log)
        else:
            job.shell("dashboard")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:  # không in mỗi lần tải trang
            pass

        def _send(self, code: int, body: bytes = b"", headers: dict | None = None) -> None:
            self.send_response(code)
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path != "/":
                return self._send(404, b"Not found")
            try:
                html = render(cfg, seed, state(cfg, seed), job, ports)
            except Exception as e:  # noqa: BLE001 - lỗi hiện ra trang, máy chủ vẫn chạy
                html = f"<pre>Lỗi khi dựng trang: {escape(repr(e))}</pre>"
            self._send(200, html.encode(), {"Content-Type": "text/html; charset=utf-8"})

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
            form = parse_qs(body)
            if self.path == "/ghi":
                den = int(form["den"][0]) if form.get("den") else None
                if den is None:
                    job.start("Ghi lô tiếp theo", lambda: write(next_=True))
                else:
                    job.start(f"Ghi tới lô {den}", lambda: write(until=den))
            elif self.path == "/dat-lai":
                job.start("Đặt lại đường ống", reset)
            elif self.path == "/dashboard":
                job.start("Dựng dashboard Superset", dashboard)
            else:
                return self._send(404, b"Not found")
            self._send(303, b"", {"Location": "/"})

    return Handler


def serve(cfg, seed: int, port: int = 18095, host: str = "127.0.0.1") -> None:
    ports = {
        "superset": os.environ.get("SUPERSET_PORT", "18088"),
        "readguard": os.environ.get("CG_WEB_PORT", "18090"),
        "minio": os.environ.get("MINIO_CONSOLE_PORT", "19001"),
    }
    ThreadingHTTPServer((host, port), make_handler(cfg, seed, Job(), ports)).serve_forever()
