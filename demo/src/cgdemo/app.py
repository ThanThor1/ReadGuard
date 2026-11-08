"""Trang Điều khiển demo (SPEC 3.3 mục 14.2), cổng 8010. Không thuộc ContractGate.

Đóng vai ứng dụng nguồn (gửi lô), đội nguồn (sửa ở nguồn) và người chấm (đối chiếu với đáp án thật).
Đọc ContractGate qua HTTP API (/api/state), đọc kho qua IcebergTrinoAdapter (chỉ đọc), ghi Postgres nguồn
qua cgdemo.nguon.
"""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from types import SimpleNamespace

import uvicorn
from contractgate.core.model import DriftType
from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from cgdemo import dieu_khien, truth

log = logging.getLogger("cgdemo.app")
WEB = Path(__file__).resolve().parent / "web"
LINKS = {
    "contractgate": os.environ.get("CGDEMO_LINK_CONTRACTGATE", "http://localhost:8000"),
    "superset": os.environ.get(
        "CGDEMO_LINK_SUPERSET", "http://localhost:8088/superset/dashboard/bao-cao-ban-hang/"
    ),
}
MAX_BASELINES = 6  # số hồ sơ gần nhất có bảng so sánh B1/B4/ContractGate


def _int(v) -> int | None:
    # ContractGate gửi snapshot id 19 chữ số dạng chuỗi (JavaScript làm tròn số lớn).
    return None if v is None else int(v)


def create_app(cg: dieu_khien.ContractGate | None = None, adapter=None, dap_an=None) -> FastAPI:
    app = FastAPI(title="ContractGate · Điều khiển demo")
    cg = cg or dieu_khien.ContractGate()
    busy = threading.Lock()  # Reset đang chạy: các nút khác đợi
    calc = threading.Lock()  # đối chiếu chạy SQL trên Trino và Postgres: mỗi lúc một lần
    memo: dict = {"cmp": (None, None), "base": {}}

    def kho():
        return adapter or dieu_khien.adapter()

    def truth_src():
        nonlocal dap_an
        if dap_an is None:
            dap_an = truth.PostgresTruth()
        return dap_an

    if (WEB / "static").exists():
        app.mount("/static", StaticFiles(directory=WEB / "static"), name="static")

    def doi_chieu(st: dict) -> tuple[dict, dict]:
        reports = [SimpleNamespace(report_id=r["report_id"], sql=r["sql"]) for r in st["reports"]]
        shown = {r["report_id"]: _int(r["snapshot_used"]) for r in st["reports"]}
        version = (tuple(s["id"] for s in st["timeline"]), tuple(sorted(shown.items())))
        with calc:
            if memo["cmp"][0] != version:
                memo["cmp"] = (
                    version,
                    truth.compare_reports(kho(), reports, shown, truth_src(), st["table"]),
                )
            base = {}
            for inc in st["incidents"][:MAX_BASELINES]:
                key = (inc["id"], inc["snapshot_id"])
                if key not in memo["base"]:
                    ho_so = SimpleNamespace(
                        drift_type=DriftType(inc["drift_type"]),
                        columns=inc["columns"],
                        affected=inc["affected"],
                        snapshot_id=_int(inc["snapshot_id"]),
                    )
                    memo["base"][key] = truth.baselines(
                        ho_so, kho(), truth_src(), st["table"], reports
                    )
                base[str(inc["id"])] = memo["base"][key]
        return memo["cmp"][1], base

    @app.get("/")
    def index():
        return FileResponse(WEB / "index.html")

    @app.get("/api/demo")
    def get_demo():
        out: dict = {"links": LINKS, "cdc": dieu_khien.cdc_status(), "busy": busy.locked()}
        try:
            st = cg.state()
        except Exception as e:  # noqa: BLE001 - ContractGate chưa sẵn sàng: trang vẫn hiện nút
            out["contractgate"] = {"ok": False, "error": str(e)}
            return out
        out["contractgate"] = {
            "ok": True,
            "initialized": st["initialized"],
            "table": st["table"],
            "checked_snapshot": st["checked_snapshot"],
        }
        out["incidents"] = [
            {
                k: i[k]
                for k in (
                    "id",
                    "drift_type",
                    "drift_type_vi",
                    "columns",
                    "status",
                    "status_vi",
                    "can_review",
                    "n_row_keys",
                    "affected",
                )
            }
            for i in st["incidents"]
        ]
        cmp, base = {}, {}
        if st["initialized"] and not busy.locked():
            try:
                cmp, base = doi_chieu(st)
            except Exception as e:  # noqa: BLE001 - đối chiếu là phụ, không làm hỏng trang
                log.warning("Đối chiếu lỗi: %s", e)
                out["doi_chieu_loi"] = str(e)
        out["reports"] = [
            {
                "report_id": r["report_id"],
                "name": r["name"],
                "status": r["status"],
                "status_vi": r["status_vi"],
                "prediction": r["prediction"],
                "compare": cmp.get(r["report_id"]),
            }
            for r in st["reports"]
        ]
        out["baselines"] = base
        return out

    def _not_busy() -> None:
        if busy.locked():
            raise HTTPException(409, "Đang Reset, thử lại sau")

    @app.post("/api/lo")
    def post_lo(body: dict = Body(...)):
        _not_busy()
        try:
            ti_le = float(body.get("ti_le_loi", 1.0))
            return dieu_khien.gui_lo(body.get("scenario"), ti_le)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/sua-nguon")
    def post_sua_nguon(body: dict = Body(...)):
        _not_busy()
        mode = body.get("mode")
        if mode not in dieu_khien.FIX_MODES:
            raise HTTPException(400, f"Chế độ không hợp lệ: {mode}")
        try:
            iid = int(body.get("incident_id"))
        except (TypeError, ValueError) as e:
            raise HTTPException(400, "Thiếu incident_id") from e
        try:
            return dieu_khien.sua_nguon(iid, mode, cg)
        except KeyError as e:
            raise HTTPException(404, f"Không có hồ sơ #{iid}") from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/reset")
    def post_reset():
        if not busy.acquire(blocking=False):
            raise HTTPException(409, "Reset đang chạy")
        try:
            res = dieu_khien.reset_toan_bo(cg.khoi_tao)
        finally:
            busy.release()
            memo["cmp"], memo["base"] = (None, None), {}
        return res

    return app


def main() -> None:
    host = os.environ.get("CGDEMO_HOST", "127.0.0.1")
    port = int(os.environ.get("CGDEMO_PORT", "8010"))
    print(f"Điều khiển demo: http://{host}:{port}/")
    uvicorn.run(create_app(), host=host, port=port, log_level="warning")
