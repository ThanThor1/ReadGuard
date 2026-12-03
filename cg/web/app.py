"""Trang theo dõi ReadGuard (SPEC §19.5): FastAPI + Jinja, render phía server, không JavaScript, tự tải lại 30 giây.

    /                         trang chính: tổng quan, sự cố, 16 báo cáo, lịch sử theo lô
    /su-co/<mã>               chi tiết một sự cố
    /su-co/<mã>/xac-nhan      form "Xác nhận không phải lỗi" (GET hiện form, POST ghi)
    /su-co/<mã>/mo-lai        form "Mở lại"

Trang chỉ đọc `report_results`, `gate_incidents`, `incident_actions` (`cg/web/view.py`); nút bấm gọi đúng hàm mà lệnh
`python -m cg incident …` gọi (`cg/ops/actions.py::request`). Không có logic quyết định ở đây.

Đăng nhập (M16, SPEC §23.2): đặt CG_WEB_USER và CG_WEB_PASSWORD thì mọi đường dẫn đòi HTTP Basic; không đặt thì
trang mở như trước (chỉ nên dùng trong mạng nội bộ).
"""

from __future__ import annotations

import base64
import gc
import hmac
import json
import os
from pathlib import Path
from urllib.parse import parse_qs, quote

import pandas as pd
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from cg.ops import actions as A
from cg.web import view as V

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
TEMPLATES.env.globals.update(
    MODES=V.MODES,
    BOXES=V.BOXES,
    PROTECTED=V.PROTECTED,
    MODE_HELP=V.MODE_HELP,
    quote=quote,
    ids=V.ids,
)


class IcebergSource:
    """Ba bảng trên Iceberg, namespace hiện tại (CG_NAMESPACE)."""

    def __init__(self, reports=None) -> None:
        from cg.engines.trino import iceberg_catalog, ns
        from cg.ops.iceberg import IcebergActions

        self.cat = iceberg_catalog()
        self.ns = ns()
        self.store = IcebergActions(self.cat)
        # Mã báo cáo → (tên hiển thị, phụ trách), từ `description`, `owner` của hợp đồng báo cáo (§21.1).
        self.names = report_names(reports or [])

    def _df(self, name: str) -> pd.DataFrame:
        ident = f"{self.ns}.{name}"
        if not self.cat.table_exists(ident):
            return pd.DataFrame()
        return self.cat.load_table(ident).scan().to_pandas()

    def results(self) -> pd.DataFrame:
        return chon_bao_cao(self._df("report_results"))

    def incidents(self) -> pd.DataFrame:
        return self._df("gate_incidents")


def report_names(reports) -> dict[str, tuple[str, str]]:
    """Tên hiển thị của báo cáo: `description` của hợp đồng (không có thì để mã), và người phụ trách (`owner`)."""
    return {r.id: (r.description or r.id, r.owner or "") for r in reports}


def chon_bao_cao(df: pd.DataFrame, spec: str | None = None) -> pd.DataFrame:
    """Tùy chọn CG_WEB_REPORTS = 'mã:Tên hiển thị,…': trang chỉ hiện các báo cáo này, dưới tên hiển thị (cho người xem
    không chuyên, khớp với dashboard). Không đặt thì giữ nguyên mọi báo cáo."""
    spec = os.environ.get("CG_WEB_REPORTS", "") if spec is None else spec
    names = dict(x.split(":", 1) for x in spec.split(",") if ":" in x)
    if not names or df.empty:
        return df
    out = df[df.report_id.isin(names)].copy()
    out["report_id"] = out.report_id.map(names)
    return out


def _empty_results() -> pd.DataFrame:
    cols = [
        "report_id",
        "batch",
        "mode",
        "read_batch",
        "label",
        "incident_ids",
        "accepted_incidents",
    ]
    return pd.DataFrame({c: pd.Series(dtype="object") for c in cols}).astype({"batch": "int64"})


def make_app(source) -> FastAPI:
    """Ứng dụng web trên một nguồn dữ liệu (`IcebergSource`, hoặc nguồn giả trong test)."""
    app = FastAPI(title="ReadGuard", docs_url=None, redoc_url=None, openapi_url=None)

    user, password = os.environ.get("CG_WEB_USER"), os.environ.get("CG_WEB_PASSWORD")
    if user and password:
        expect = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()

        @app.middleware("http")
        async def basic_auth(request: Request, call_next):
            got = request.headers.get("authorization", "")
            if not hmac.compare_digest(got.encode(), expect.encode()):
                return Response(
                    "Cần đăng nhập.",
                    status_code=401,
                    headers={"WWW-Authenticate": 'Basic realm="ReadGuard"'},
                )
            return await call_next(request)

    def load():
        res = source.results()
        out = (res if len(res) else _empty_results()), source.incidents(), source.store.read()
        # Mỗi lần nạp bảng, pyiceberg tạo một hệ thống tệp S3 mới (eventfd, socket) nằm trong vòng tham chiếu, chỉ được
        # giải phóng khi bộ dọn rác chạy đủ thế hệ; trang tự tải lại nên không dọn thì tiến trình hết số file được mở
        # ("Too many open files", DECISIONS.md 2026-11-29).
        gc.collect()
        return out

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        res, inc, acts = load()
        names = getattr(source, "names", {})
        return TEMPLATES.TemplateResponse(
            request, "index.html", {"p": V.build(res, inc, acts, names)}
        )

    @app.get("/su-co/{iid}", response_class=HTMLResponse)
    def incident(request: Request, iid: str):
        res, inc, acts = load()
        d = V.incident_detail(res, inc, acts, iid, getattr(source, "names", {}))
        return TEMPLATES.TemplateResponse(request, "incident.html", {"d": d, "iid": iid})

    def form_page(request, iid, action, errors=None, actor="", reason="", status=200):
        res, inc, acts = load()
        ctx = {
            "iid": iid,
            "action": action,
            "c": V.confirm(res, inc, iid),
            "names": getattr(source, "names", {}),
            "accepted": A.accepted_at(acts, V.current_batch(res)).get(iid),
            "errors": errors or {},
            "actor": actor,
            "reason": reason,
        }
        return TEMPLATES.TemplateResponse(request, "form.html", ctx, status_code=status)

    def submit(request, iid, action, f):
        actor, reason = f.get("actor", ""), f.get("reason", "")
        errors = {}
        if action == "accept":
            res, inc, _ = load()
            if V.stale(V.confirm(res, inc, iid), f.get("seen_batch", ""), f.get("seen_values", "")):
                return form_page(request, iid, action, {"form": V.STALE}, actor, reason, status=409)
        if not actor.strip():
            errors["actor"] = "Cần ghi tên người thao tác."
        if not reason.strip():
            errors["reason"] = "Cần ghi lý do."
        if not errors:
            try:
                seen = json.loads(f.get("seen_values") or "[]") if action == "accept" else None
                A.request(source.store, iid, action, actor, reason, seen_values=seen)
            except ValueError as e:
                errors["form"] = str(e)
        if errors:
            return form_page(request, iid, action, errors, actor, reason, status=422)
        return RedirectResponse(f"/su-co/{quote(iid)}", status_code=303)

    @app.get("/su-co/{iid}/xac-nhan", response_class=HTMLResponse)
    def accept_form(request: Request, iid: str):
        return form_page(request, iid, "accept")

    @app.post("/su-co/{iid}/xac-nhan", response_class=HTMLResponse)
    async def accept(request: Request, iid: str):
        return submit(request, iid, "accept", await _form(request))

    @app.get("/su-co/{iid}/mo-lai", response_class=HTMLResponse)
    def reopen_form(request: Request, iid: str):
        return form_page(request, iid, "reopen")

    @app.post("/su-co/{iid}/mo-lai", response_class=HTMLResponse)
    async def reopen(request: Request, iid: str):
        return submit(request, iid, "reopen", await _form(request))

    return app


async def _form(request: Request) -> dict[str, str]:
    """Đọc form (application/x-www-form-urlencoded) bằng thư viện chuẩn, khỏi cần thêm python-multipart."""
    q = parse_qs((await request.body()).decode("utf-8"), keep_blank_values=True)
    return {k: v[0] for k, v in q.items()}


def run(source, host: str = "0.0.0.0", port: int = 8090, background: bool = False):
    """Chạy trang trên `host:port`; `background` thì chạy trong một luồng riêng (cùng tiến trình với dịch vụ)."""
    import threading

    import uvicorn

    server = uvicorn.Server(
        uvicorn.Config(make_app(source), host=host, port=port, log_level="warning")
    )
    if not background:
        server.run()
        return server
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    return server
