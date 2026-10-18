"""API va trang quan tri (muc 14). FastAPI + HTML/JS thuan trong web/ (khong CDN)."""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from contractgate.core import resolve
from contractgate.core.model import DRIFT_TYPE_VI, INCIDENT_STATUS_VI
from contractgate.gate import GATE_LOCK
from contractgate.publish import TRANG_THAI, batch_seq, held_by_group
from contractgate.review import ReviewConflict, ReviewError

log = logging.getLogger("contractgate.api")
WEB = Path(__file__).resolve().parents[2] / "web"
SCENARIOS = ("normal", "unit_change", "new_value", "null_spike")
FIX_MODES = ("sua", "xoa", "sua_mot_phan", "sua_nham")
AUTO_INTERVAL = 5.0
ROW_PREVIEW = 20  # khu duyet hien toi da 20 dong nghi loi kem gia tri (muc 14)
STATUS_KEY = {"Bình thường": "ok", "Tạm giữ": "hold", "Cảnh báo": "warn"}


def khu_duyet_enabled() -> bool:
    """Co ENABLE_KHU_DUYET (.env, muc 14.1), mac dinh bat. Chi la an/hien demo, khong phai phan quyen."""
    return os.environ.get("ENABLE_KHU_DUYET", "true").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def _jsonable(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    if isinstance(v, (int, float, str, bool)) or v is None:
        # Snapshot id 19 chu so: gui dang chuoi de JavaScript khong lam tron.
        if isinstance(v, int) and not isinstance(v, bool) and abs(v) > 2**53:
            return str(v)
        return v
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return str(v)


class Cache:
    """Cache theo thoi gian song cho cac truy van Trino ma /api/state goi moi giay."""

    def __init__(self) -> None:
        self._d: dict[str, tuple[float, Any, Any]] = {}
        self._lock = threading.Lock()

    def get(self, key: str, ttl: float, fn, version: Any = None):
        now = time.time()
        with self._lock:
            hit = self._d.get(key)
            if hit and hit[2] == version and now - hit[0] < ttl:
                return hit[1]
        val = fn()
        with self._lock:
            self._d[key] = (now, val, version)
        return val

    def clear(self) -> None:
        with self._lock:
            self._d.clear()


class AutoChecker(threading.Thread):
    """auto_check = 1: luong nen goi check_once() moi 5 giay (muc 10)."""

    def __init__(self, svc) -> None:
        super().__init__(daemon=True, name="auto-check")
        self.svc = svc
        self.stop = threading.Event()

    def run(self) -> None:
        while not self.stop.wait(AUTO_INTERVAL):
            try:
                if self.svc.state.get_auto_check(self.svc.table) and not self.svc.busy.locked():
                    self.svc.gate.check_once()
            except Exception:
                log.exception("Vòng kiểm tự động lỗi")


def create_app(svc, start_auto: bool = True, khu_duyet: bool | None = None) -> FastAPI:
    app = FastAPI(title="ContractGate")
    duyet_on = khu_duyet_enabled() if khu_duyet is None else khu_duyet

    def require_duyet() -> None:
        if not duyet_on:
            raise HTTPException(404, "Khu duyệt đang tắt (ENABLE_KHU_DUYET=false)")

    cache = Cache()
    if not hasattr(svc, "busy"):
        svc.busy = threading.Lock()  # reset dang chay: vong tu dong nhuong
    if start_auto:
        checker = AutoChecker(svc)
        checker.start()
        app.state.checker = checker

    if (WEB / "static").exists():
        app.mount("/static", StaticFiles(directory=WEB / "static"), name="static")

    # ---- du lieu cho giao dien ---------------------------------------------------------------
    def snapshots():
        return cache.get("snaps", 1.0, lambda: svc.adapter.list_snapshots(svc.table))

    def timeline() -> list[dict]:
        seen = {r["snapshot_id"]: r for r in svc.state.list_snapshots_seen(svc.table)}
        checked = svc.state.get_checked_snapshot(svc.table)
        out = []
        for i, s in enumerate(snapshots()):
            r = seen.get(s.id)
            out.append(
                {
                    "id": s.id,
                    "seq": i,
                    "status": r["status"] if r else "chua_kiem",
                    "rows_changed": r["rows_changed"] if r else None,
                    "note": r["note"] if r else "chưa kiểm",
                    "committed_at": s.committed_at,
                    "is_mark": s.id == checked,
                }
            )
        return out

    def latest_verdicts() -> dict[str, dict]:
        """Ket luan gan nhat cho moi bao cao (cua ho so moi nhat co ket luan)."""
        out: dict[str, dict] = {}
        for inc in svc.state.list_incidents():
            for v in svc.state.list_verdicts(inc.incident_id):
                out[v.report_id] = {
                    "incident_id": inc.incident_id,
                    "verdict": v.verdict.value,
                    "verdict_vi": v.verdict.vi,
                    "rule_ids": v.rule_ids,
                    "trace": v.trace,
                }
        return out

    def report_cards() -> list[dict]:
        cards = []
        verdicts = latest_verdicts()
        compare = getattr(svc, "compare_reports", None)
        cmp = {}
        if compare is not None:
            version = (
                tuple(s.id for s in snapshots()),
                tuple(
                    (r.report_id, (svc.state.get_published(r.report_id) or {}).get("published_at"))
                    for r in svc.state.list_reports()
                ),
            )
            try:
                cmp = cache.get("compare", 30.0, compare, version)
            except Exception as e:  # noqa: BLE001 - doi chieu la phu, khong lam hong trang
                log.warning("Đối chiếu lỗi: %s", e)
        for r in svc.state.list_reports():
            pin = svc.state.get_pin(r.report_id)
            pub = svc.state.get_published(r.report_id) or {}
            rows = cache.get(
                f"res:{r.report_id}",
                60.0,
                lambda rid=r.report_id: svc.adapter.read_report_result(rid),
                pub.get("published_at"),
            )
            tt = pub.get("trang_thai") or TRANG_THAI["ok"]
            cards.append(
                {
                    "report_id": r.report_id,
                    "name": r.name,
                    "policy": r.policy,
                    "owner": r.owner,
                    "group_id": r.group_id,
                    "held_by_group": held_by_group(svc.state, r, pin),
                    "tinh_den_lo": rows[0].get("_tinh_den_lo") if rows else None,
                    "sql": r.sql,
                    "status": STATUS_KEY.get(tt, "ok"),
                    "status_vi": tt,
                    "snapshot_used": pub.get("snapshot_id"),
                    "missing": svc.gate.missing_batches(pin),
                    "pin": {
                        "state": pin.state,
                        "snapshot_id": pin.snapshot_id,
                        "incident_ids": pin.incident_ids,
                    }
                    if pin
                    else None,
                    "rows": [
                        {k: v for k, v in x.items() if not k.startswith("_")} for x in rows[:5]
                    ],
                    "n_rows": len(rows),
                    "reason": rows[0].get("_ly_do", "") if rows else "",
                    "prediction": verdicts.get(r.report_id),
                    "compare": cmp.get(r.report_id),
                }
            )
        return cards

    def incident_view(inc) -> dict:
        return {
            "id": inc.incident_id,
            "drift_type": inc.drift_type.value,
            "drift_type_vi": DRIFT_TYPE_VI[inc.drift_type],
            "columns": inc.columns,
            "params": inc.params,
            "priority": inc.priority,
            "priority_vi": "Khẩn" if inc.priority == "khan" else "Thấp",
            "status": inc.status,
            "status_vi": INCIDENT_STATUS_VI.get(inc.status, inc.status),
            "affected": inc.affected,
            "snapshot_id": inc.snapshot_id,
            "prev_snapshot": inc.prev_snapshot,
            "fix_snapshot": inc.fix_snapshot,
            "created_at": inc.created_at,
            "can_review": inc.status == "cho_duyet",
            "n_row_keys": len(inc.row_keys),
            "row_keys": inc.row_keys,
            "rows_preview": rows_preview(inc),
            "notes": svc.state.list_notes(inc.incident_id),
            "closed_at": inc.closed_at,
            "closed_vi": closed_text(inc),
        }

    def rows_preview(inc) -> list[dict]:
        """Toi da ROW_PREVIEW dong nghi loi cua ho so dang cho, gia tri o snapshot da kiem moi nhat
        (cung snapshot B8 vua xet). Dong da bi xoa o nguon thi khong con trong danh sach."""
        if inc.status != "cho_duyet" or not inc.row_keys:
            return []
        checked = svc.state.get_checked_snapshot(svc.table)
        if checked is None:
            return []

        def load():
            part = replace(inc, row_keys=inc.row_keys[:ROW_PREVIEW])
            sql = resolve.recheck_sql(part, svc.contract)
            return svc.adapter.run_sql_at(sql, svc.table, checked)

        try:
            return cache.get(f"rows:{inc.incident_id}", 3600.0, load, checked)
        except Exception as e:  # noqa: BLE001 - xem truoc la phu, khong lam hong trang
            log.warning("Đọc dòng nghi lỗi #%s lỗi: %s", inc.incident_id, e)
            return []

    def closed_text(inc) -> str:
        """Ho so da dong: tu dong (nguon da sach) hay nguoi duyet tha (kem ghi chu ly do)."""
        if inc.status == "tu_dong_sach":
            lo = batch_seq(svc.state, svc.table, inc.fix_snapshot)
            where = f"lô {lo}" if lo is not None else f"snapshot {inc.fix_snapshot}"
            return f"đã tự đóng ở {where}: dữ liệu nguồn đã sạch"
        if inc.status == "da_tha":
            notes = svc.state.list_notes(inc.incident_id)
            return f"đã thả bởi người duyệt: {notes[-1]['noi_dung'] if notes else ''}".rstrip(": ")
        return ""

    # ---- route -------------------------------------------------------------------------------
    @app.get("/")
    def index():
        return FileResponse(WEB / "index.html")

    @app.get("/duyet")
    def duyet():
        require_duyet()
        return FileResponse(WEB / "duyet.html")

    @app.get("/api/state")
    def get_state():
        t = svc.table
        pipeline = getattr(svc, "pipeline_status", lambda: {})()
        data = {
            "auto": svc.state.get_auto_check(t),
            "khu_duyet": duyet_on,
            "busy": svc.busy.locked(),
            "table": t,
            "checked_snapshot": svc.state.get_checked_snapshot(t),
            "timeline": timeline(),
            "reports": report_cards(),
            "incidents": [incident_view(i) for i in reversed(svc.state.list_incidents())],
            "events": svc.state.list_events(60),
            "pipeline": pipeline,
        }
        return JSONResponse(_jsonable(data))

    @app.post("/api/batch")
    def post_batch(body: dict = Body(...)):
        scenario = body.get("scenario")
        if scenario not in SCENARIOS:
            raise HTTPException(400, f"Kịch bản không hợp lệ: {scenario}")
        # Goi bo sinh nhu ung dung ben ngoai: chi ghi vao Postgres, khong cho CDC.
        info = svc.send_batch(scenario, wait=False)
        svc.state.log_event(
            "PIPELINE", f"Bộ sinh gửi lô '{scenario}': {info['n_orders']} đơn vào Postgres nguồn"
        )
        cache.clear()
        return _jsonable(info)

    @app.post("/api/sim/source-fix")
    def post_source_fix(body: dict = Body(...)):
        """Mo phong doi nguon (muc 14): doc row_keys cua ho so roi goi pipeline (ngoai ContractGate).
        Khong di qua review.py; giong nut Lo, khong cho CDC."""
        mode = body.get("mode")
        if mode not in FIX_MODES:
            raise HTTPException(400, f"Chế độ không hợp lệ: {mode}")
        try:
            iid = int(body.get("incident_id"))
        except (TypeError, ValueError) as e:
            raise HTTPException(400, "Thiếu incident_id") from e
        try:
            info = svc.source_fix(iid, mode, wait=False)
        except KeyError as e:
            raise HTTPException(404, f"Không có hồ sơ #{iid}") from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        cache.clear()
        return _jsonable(info)

    @app.post("/api/check-step")
    def post_check():
        if svc.busy.locked():
            raise HTTPException(409, "Đang reset, thử lại sau")
        res = svc.gate.check_once()
        cache.clear()
        return _jsonable(
            {
                "message": res.message,
                "processed": [
                    {
                        "snapshot_id": p.snapshot_id,
                        "status": p.status,
                        "incidents": p.incident_ids,
                        "released": p.released,
                    }
                    for p in res.processed
                ],
            }
        )

    @app.post("/api/auto")
    def post_auto(body: dict = Body(...)):
        on = bool(body.get("on"))
        svc.state.set_auto_check(svc.table, on)
        svc.state.log_event("MODE", "Chế độ Tự động" if on else "Chế độ Từng bước")
        return {"auto": on}

    def _review_call(fn, *args):
        try:
            res = fn(*args)
        except ReviewConflict as e:
            raise HTTPException(409, str(e)) from e
        except ReviewError as e:
            code = 404 if str(e).startswith("Không có hồ sơ") else 400
            raise HTTPException(code, str(e)) from e
        cache.clear()
        return res

    @app.post("/api/incidents/{iid}/notes")
    def post_note(iid: int, body: dict | None = Body(None)):
        """Ghi chu (muc 11): chi ghi incident_notes, khong doi trang thai, khong go ghim."""
        require_duyet()
        b = body or {}
        _review_call(svc.reviewer.add_note, iid, b.get("nguoi_ghi", ""), b.get("noi_dung", ""))
        return _jsonable({"ok": True, "notes": svc.state.list_notes(iid)})

    @app.post("/api/incidents/{iid}/release")
    def post_release(iid: int, body: dict | None = Body(None)):
        """Tha: du lieu dung (muc 11). Thieu xac_nhan hoac ghi chu rong -> 400; da dong -> 409."""
        require_duyet()
        b = body or {}
        res = _review_call(
            svc.reviewer.release,
            iid,
            b.get("ghi_chu", ""),
            b.get("xac_nhan"),
            b.get("nguoi_ghi", ""),
        )
        return _jsonable({"ok": res.ok, "message": res.message, "notes": res.notes})

    @app.get("/api/incidents/{iid}/explain")
    def get_explain(iid: int):
        inc = svc.state.get_incident(iid)
        if inc is None:
            raise HTTPException(404, f"Không có hồ sơ #{iid}")
        names = {r.report_id: r.name for r in svc.state.list_reports()}
        verdicts = [
            {
                "report_id": v.report_id,
                "name": names.get(v.report_id, v.report_id),
                "verdict": v.verdict.value,
                "verdict_vi": v.verdict.vi,
                "rule_ids": v.rule_ids,
                "trace": v.trace,
            }
            for v in svc.state.list_verdicts(iid)
        ]
        baselines = getattr(svc, "baselines", None)
        return _jsonable(
            {
                "incident": incident_view(inc),
                "evidence": inc.evidence,
                "verdicts": verdicts,
                "baselines": baselines(inc) if baselines else None,
            }
        )

    @app.get("/api/internals")
    def get_internals():
        st = svc.state
        return _jsonable(
            {
                "state": st.raw("state"),
                "pins": st.raw("pins"),
                "incidents": st.raw("incidents"),
                "incident_notes": st.raw("incident_notes"),
                "snapshots_seen": st.raw("snapshots_seen"),
                "profiles": st.raw("profiles"),
                "published": st.raw("published"),
                "groups": st.raw("groups"),
                "renders": st.list_renders(200),
                "iceberg_snapshots": [
                    {"snapshot_id": s.id, "parent_id": s.parent_id, "committed_at": s.committed_at}
                    for s in snapshots()
                ],
            }
        )

    @app.post("/api/reset")
    def post_reset():
        if not svc.busy.acquire(blocking=False):
            raise HTTPException(409, "Reset đang chạy")
        try:
            with GATE_LOCK:
                latest = svc.reset()
        finally:
            svc.busy.release()
            cache.clear()
        return _jsonable({"checked_snapshot": latest})

    return app
