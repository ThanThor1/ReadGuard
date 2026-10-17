"""B9: chay SQL cua tung bao cao tai dung snapshot va ghi bao_cao.<report_id> (muc 10).

    hold -> chay tai pins.snapshot_id (snapshot da kiem truoc drift)
    khac -> chay tai checked_snapshot (KHONG BAO GIO dung snapshot chua kiem)
Moi dong kem cot _snapshot_id, _trang_thai, _ly_do de Superset hien thi.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from contractgate.core.model import DRIFT_TYPE_VI, Pin, Report

if TYPE_CHECKING:
    from contractgate.core.ports import LakehouseAdapter, StateStore

TRANG_THAI = {"ok": "Bình thường", "hold": "Tạm giữ", "warn": "Cảnh báo"}


def _reason(state: StateStore, pin: Pin | None, snapshot_id: int) -> str:
    if pin is None:
        return ""
    parts = []
    for iid in pin.incident_ids:
        inc = state.get_incident(iid)
        if inc is None:
            continue
        cols = ", ".join(inc.columns) or "cả bảng"
        parts.append(f"hồ sơ #{iid} ({DRIFT_TYPE_VI[inc.drift_type]} trên {cols})")
    joined = "; ".join(parts)
    if pin.state == "hold":
        return f"Tạm giữ kết quả ở snapshot đã kiểm {snapshot_id} do {joined}"
    return f"Kết quả mới nhưng có thể sai do {joined}"


def target_for(state: StateStore, report: Report, table: str) -> tuple[int | None, str, Pin | None]:
    """(snapshot dung de chay, trang thai, ghim) cho mot bao cao."""
    pin = state.get_pin(report.report_id)
    if pin is not None and pin.state == "hold":
        return pin.snapshot_id, "hold", pin
    status = "warn" if pin is not None else "ok"
    return state.get_checked_snapshot(table), status, pin


def refresh_report(
    adapter: LakehouseAdapter, state: StateStore, report: Report, table: str, force: bool = False
) -> bool:
    snap, status, pin = target_for(state, report, table)
    if snap is None:
        return False
    tt = TRANG_THAI[status]
    pub = state.get_published(report.report_id)
    if not force and pub and pub["snapshot_id"] == snap and pub["trang_thai"] == tt:
        # Bao cao hold da ung voi pins.snapshot_id (hoac khong co gi doi): bo qua, khong ghi lai.
        return False
    rows = adapter.run_sql_at(report.sql, table, snap)
    reason = _reason(state, pin, snap)
    # _snapshot_id ghi dang chuoi: so 19 chu so bi JavaScript (Superset) lam tron neu de BIGINT.
    meta = {"_snapshot_id": str(snap), "_trang_thai": tt, "_ly_do": reason}
    out = [{**r, **meta} for r in rows] or [dict(meta)]
    adapter.write_report_result(report.report_id, out)
    state.set_published(report.report_id, snap, tt)
    return True


def refresh_all(
    adapter: LakehouseAdapter, state: StateStore, table: str, force: bool = False
) -> list[str]:
    written, skipped = [], []
    for r in state.list_reports():
        (written if refresh_report(adapter, state, r, table, force) else skipped).append(
            r.report_id
        )
    msg = f"Xuất báo cáo: ghi {', '.join(written) or 'không báo cáo nào'}"
    if skipped:
        msg += f"; bỏ qua (đã đúng snapshot): {', '.join(skipped)}"
    state.log_event("B9", msg)
    return written
