"""B9: chay SQL cua tung bao cao tai dung snapshot va ghi bao_cao.<report_id> (muc 10).

    hold -> chay tai pins.snapshot_id (snapshot da kiem truoc drift)
    khac -> chay tai checked_snapshot (KHONG BAO GIO dung snapshot chua kiem)
Moi dong kem cot _snapshot_id, _tinh_den_lo, _trang_thai, _ly_do de Superset hien thi.
Moi bao cao, moi lan chay B9, ghi mot dong vao `renders` (nhat ky: bao cao da hien snapshot nao).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from contractgate.core.model import DRIFT_TYPE_VI, Pin, Report

if TYPE_CHECKING:
    from contractgate.core.ports import LakehouseAdapter, StateStore

TRANG_THAI = {"ok": "Bình thường", "hold": "Tạm giữ", "warn": "Cảnh báo"}
RENDER_STATE = {"ok": "normal", "hold": "hold", "warn": "warn"}


def held_by_group(state: StateStore, report: Report, pin: Pin | None) -> bool:
    """Bao cao bi giu chi vi cung nhom (khong ho so nao cua ghim neu ten no trong `affected`)."""
    if pin is None or pin.state != "hold" or not report.group_id:
        return False
    for iid in pin.incident_ids:
        inc = state.get_incident(iid)
        if inc is not None and report.report_id in inc.affected:
            return False
    return True


def _reason(
    state: StateStore, report: Report, pin: Pin | None, snapshot_id: int, lo: int | None
) -> str:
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
    lo_txt = f"lô {lo}" if lo is not None else f"snapshot {snapshot_id}"
    if pin.state == "hold" and held_by_group(state, report, pin):
        return f"Tạm giữ theo nhóm {report.group_id} ở {lo_txt}, để khớp với báo cáo cùng nhóm bị giữ do {joined}"
    if pin.state == "hold":
        return f"Tạm giữ kết quả ở {lo_txt} (đã kiểm) do {joined}"
    return f"Kết quả mới nhưng có thể sai do {joined}"


def batch_seq(state: StateStore, table: str, snapshot_id: int | None) -> int | None:
    """Thu tu lo (seq trong chuoi cha -> con) cua snapshot - gia tri cot _tinh_den_lo."""
    for r in state.list_snapshots_seen(table):
        if r["snapshot_id"] == snapshot_id:
            return r["seq"]
    return None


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
    # Nhat ky renders ghi MOI lan, ke ca khi bo qua ghi lai bang: do lech nhom theo tung lo can no.
    state.add_render(report.report_id, snap, RENDER_STATE[status], pin.incident_ids if pin else [])
    pub = state.get_published(report.report_id)
    if (
        not force
        and status == "hold"
        and pub
        and pub["snapshot_id"] == snap
        and pub["trang_thai"] == tt
    ):
        # Bao cao hold ma ket qua da ung voi pins.snapshot_id: bo qua, khong ghi lai (muc 10, B9).
        return False
    rows = adapter.run_sql_at(report.sql, table, snap)
    lo = batch_seq(state, table, snap)
    reason = _reason(state, report, pin, snap, lo)
    # _snapshot_id ghi dang chuoi: so 19 chu so bi JavaScript (Superset) lam tron neu de BIGINT.
    meta = {"_snapshot_id": str(snap), "_tinh_den_lo": lo, "_trang_thai": tt, "_ly_do": reason}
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
        msg += f"; bỏ qua (đang giữ, đã đúng snapshot ghim): {', '.join(skipped)}"
    state.log_event("B9", msg)
    return written
