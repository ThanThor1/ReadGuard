"""Trang theo dõi ReadGuard: FastAPI + Jinja, render phía server. Một đoạn script nhỏ hỏi `/phien-ban` vài giây một
lần và chỉ tải lại trang khi dữ liệu đổi, giữ nguyên vị trí cuộn và các phần đang mở; tắt JavaScript thì trang tự tải
lại 30 giây một lần như trước.

    /                         trang chính: tổng quan, sự cố, 16 báo cáo, lịch sử theo lô
    /phien-ban                phiên bản dữ liệu (JSON), để trang biết khi nào cần tải lại
    /su-co/<mã>               chi tiết một sự cố
    /su-co/<mã>/xac-nhan      form "Xác nhận không phải lỗi" (GET hiện form, POST ghi)
    /su-co/<mã>/mo-lai        form "Mở lại"
    /bao-cao/<mã>             "Mức lệch chấp nhận được" của một báo cáo: xem trước theo các lô đã qua, đổi τ và cách
                              xử lý (chủ báo cáo, M19; GET hiện trang, POST ghi, `readguard/ops/settings.py`)

Trang chỉ đọc `report_results`, `gate_incidents`, `incident_actions`, `report_settings` (`readguard/web/view.py`); nút bấm gọi
đúng hàm mà lệnh `python -m readguard incident …` gọi (`readguard/ops/actions.py::request`), hoặc `readguard/ops/settings.py::request`.
Không có logic quyết định ở đây.

Đăng nhập (M16): đặt CG_WEB_USER và CG_WEB_PASSWORD thì mọi đường dẫn đòi HTTP Basic; không đặt thì
trang mở như trước (chỉ nên dùng trong mạng nội bộ).
"""

from __future__ import annotations

import base64
import gc
import hmac
import json
import os
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, quote

import pandas as pd
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from readguard.ops import actions as A
from readguard.ops import settings as ST
from readguard.web import view as V

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
TEMPLATES.env.globals.update(
    MODES=V.MODES,
    BOXES=V.BOXES,
    PROTECTED=V.PROTECTED,
    MODE_HELP=V.MODE_HELP,
    quote=quote,
    ids=V.ids,
    pct=V.pct_fine,
    MODE_CHOICES=V.MODE_CHOICES,
)


class IcebergSource:
    """Ba bảng trên Iceberg, namespace hiện tại (CG_NAMESPACE)."""

    def __init__(self, reports=None, detector: str | None = None) -> None:
        from readguard.engines.trino import iceberg_catalog, ns
        from readguard.ops.iceberg import IcebergActions, IcebergSettings

        self.cat = iceberg_catalog()
        self.ns = ns()
        self.store = IcebergActions(self.cat)
        self.settings = IcebergSettings(self.cat)  # cài đặt của chủ báo cáo (M19)
        # Mã báo cáo → (tên hiển thị, phụ trách), từ `description`, `owner` của hợp đồng báo cáo.
        self.names = report_names(reports or [])
        # Mã báo cáo → hợp đồng: τ và cách xử lý mặc định cho trang "Mức lệch chấp nhận được"
        self.reports = {r.id: r for r in reports or []}
        self.detector = detector  # sql | gx | external: hiện ở đầu trang

    def _df(self, name: str) -> pd.DataFrame:
        ident = f"{self.ns}.{name}"
        if not self.cat.table_exists(ident):
            return pd.DataFrame()
        return self.cat.load_table(ident).scan().to_pandas()

    def results(self) -> pd.DataFrame:
        return chon_bao_cao(self._df("report_results"))

    def raw_results(self) -> pd.DataFrame:
        """`report_results` với mã báo cáo gốc (không đổi theo CG_WEB_REPORTS)."""
        return self._df("report_results")

    def incidents(self) -> pd.DataFrame:
        return self._df("gate_incidents")

    def version(self) -> str:
        """Phiên bản dữ liệu mà trang hiện: snapshot hiện tại của bốn bảng (chỉ đọc metadata, không quét dữ liệu).
        Trang hỏi giá trị này vài giây một lần và chỉ tải lại khi nó đổi."""
        parts = []
        for name in ("report_results", "gate_incidents", "incident_actions", "report_settings"):
            ident = f"{self.ns}.{name}"
            if not self.cat.table_exists(ident):
                parts.append("-")
                continue
            snap = self.cat.load_table(ident).current_snapshot()
            parts.append(str(snap.snapshot_id) if snap else "0")
        gc.collect()
        return ".".join(parts)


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

    # Bộ phát hiện đang chạy (nguồn không khai báo thì không hiện)
    kind = getattr(source, "detector", None)
    detector = V.DETECTOR_TEXT.get(kind, kind) if kind else None

    def version() -> str:
        """Phiên bản dữ liệu (xem `IcebergSource.version`). Nguồn không có hàm này (nguồn giả của test): suy từ lô
        hiện tại và số thao tác/cài đặt đã ghi."""
        if hasattr(source, "version"):
            return str(source.version())
        res = source.results()
        store = getattr(source, "settings", None)
        n_set = len(store.read()) if store is not None else 0
        return (
            f"{V.current_batch(res)}.{len(source.incidents())}.{len(source.store.read())}.{n_set}"
        )

    @app.middleware("http")
    async def stamp(request: Request, call_next):
        # Giờ dựng trang, hiện ở đầu trang ("cập nhật lúc …"): người vận hành biết số trên màn hình mới tới đâu.
        request.state.now = datetime.now().strftime("%H:%M:%S")
        return await call_next(request)

    @app.get("/phien-ban")
    def data_version():
        """Phiên bản dữ liệu hiện tại, cho đoạn script tự cập nhật của trang (base.html)."""
        return JSONResponse({"v": version()}, headers={"Cache-Control": "no-store"})

    def load():
        res = source.results()
        out = (res if len(res) else _empty_results()), source.incidents(), source.store.read()
        # Mỗi lần nạp bảng, pyiceberg tạo một hệ thống tệp S3 mới (eventfd, socket) nằm trong vòng tham chiếu, chỉ được
        # giải phóng khi bộ dọn rác chạy đủ thế hệ; trang tự tải lại nên không dọn thì tiến trình hết số file được mở
        # ("Too many open files").
        gc.collect()
        return out

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        ver = version()
        res, inc, acts = load()
        names = getattr(source, "names", {})
        # Báo cáo có trang "Mức lệch chấp nhận được" (khi CG_WEB_REPORTS đổi mã thành tên thì chỉ theo hợp đồng)
        known = set(getattr(source, "reports", {}) or {})
        if not os.environ.get("CG_WEB_REPORTS") and len(res):
            known |= set(res.report_id)
        return TEMPLATES.TemplateResponse(
            request,
            "index.html",
            {
                "p": V.build(res, inc, acts, names),
                "known": known,
                "detector": detector,
                "ver": ver,
            },
        )

    @app.get("/su-co/{iid}", response_class=HTMLResponse)
    def incident(request: Request, iid: str):
        ver = version()
        res, inc, acts = load()
        d = V.incident_detail(res, inc, acts, iid, getattr(source, "names", {}), kind)
        return TEMPLATES.TemplateResponse(
            request,
            "incident.html",
            {"d": d, "iid": iid, "detector": detector, "ver": ver},
        )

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

    # ---- mức lệch chấp nhận được của chủ báo cáo (M19) ------------------------------------------------------------
    def settings_ctx(rid: str):
        res = getattr(source, "raw_results", source.results)()
        store = getattr(source, "settings", None)
        rows = store.read() if store is not None else []
        rep = (getattr(source, "reports", {}) or {}).get(rid)
        if rep is None and (not len(res) or rid not in set(res.report_id)):
            return None, None
        default = (rep.threshold, rep.owner_mode) if rep is not None else None
        names = getattr(source, "names", {})
        gc.collect()
        return V.settings_page(res, rid, default, rows, names), default

    def settings_page(request, rid, errors=None, form=None, status=200, saved=""):
        s, _ = settings_ctx(rid)
        if s is None:
            return HTMLResponse("Không có báo cáo này.", status_code=404)
        ctx = {
            "s": s,
            "errors": errors or {},
            "f": form or {},
            "saved": saved,
            "can_save": getattr(source, "settings", None) is not None,
        }
        return TEMPLATES.TemplateResponse(request, "settings.html", ctx, status_code=status)

    @app.get("/bao-cao/{rid}", response_class=HTMLResponse)
    def settings_get(request: Request, rid: str, da_luu: str = ""):
        return settings_page(request, rid, saved=da_luu)

    @app.post("/bao-cao/{rid}", response_class=HTMLResponse)
    async def settings_post(request: Request, rid: str):
        f = await _form(request)
        s, default = settings_ctx(rid)
        if s is None:
            return HTMLResponse("Không có báo cáo này.", status_code=404)
        store = getattr(source, "settings", None)
        errors: dict[str, str] = {}
        tau = None
        try:
            tau = V.parse_pct(f.get("tau_khac") or f.get("tau", ""))
        except ValueError as e:
            errors["tau"] = str(e)
        mode = f.get("owner_mode", "")
        if mode not in V.MODE_CHOICES:
            errors["owner_mode"] = "Chọn cách xử lý khi có lỗi."
        if not f.get("actor", "").strip():
            errors["actor"] = "Cần ghi tên người thay đổi."
        if not f.get("reason", "").strip():
            errors["reason"] = "Cần ghi lý do."
        if store is None:
            errors["form"] = "Trang này chưa nối với nơi lưu cài đặt, không ghi được."
        created = False
        if not errors:
            try:
                _, created = ST.request(
                    store, rid, tau, mode, f["actor"], f["reason"], default=default
                )
            except ValueError as e:
                errors["tau" if "Mức lệch" in str(e) else "form"] = str(e)
        if errors:
            return settings_page(request, rid, errors, f, status=422)
        return RedirectResponse(
            f"/bao-cao/{quote(rid)}?da_luu={'1' if created else 'khong_doi'}", status_code=303
        )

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
