"""B9: chay SQL cua tung bao cao tai dung snapshot va ghi bao_cao.<report_id> (muc 10).

    hold -> chay tai pins.snapshot_id (snapshot da kiem truoc drift)
    khac -> chay tai checked_snapshot (KHONG BAO GIO dung snapshot chua kiem)
Moi dong kem cot _snapshot_id, _tinh_den_lo, _trang_thai, _ly_do de Superset hien thi.
Moi bao cao, moi lan chay B9, ghi mot dong vao `renders` (nhat ky: bao cao da hien snapshot nao).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from contractgate.core.model import DEFAULT_HOLD_MAX_BATCHES, DRIFT_TYPE_VI, Pin, Report

if TYPE_CHECKING:
    from contractgate.core.ports import LakehouseAdapter, StateStore

TRANG_THAI = {"ok": "Bình thường", "hold": "Tạm giữ", "warn": "Cảnh báo"}
RENDER_STATE = {"ok": "normal", "hold": "hold", "warn": "warn"}


def held_by_group(state: StateStore, report: Report, pin: Pin | None) -> bool:
    """Bao cao bi giu chi vi cung nhom (ghim ly do 'nhom'; so sach cu chua co cot reason thi suy ra:
    khong ho so nao cua ghim co ten no trong `affected`)."""
    if pin is None or pin.state != "hold" or not report.group_id:
        return False
    if pin.reason is not None:
        return pin.reason == "nhom"
    for iid in pin.incident_ids:
        inc = state.get_incident(iid)
        if inc is not None and report.report_id in inc.affected:
            return False
    return True


# Ma luat trong trace, vd "(U1)", "(U2, PARTIAL)", "(U5, SCALED(1000))": bo khi hien cho nguoi xem
# dashboard (ho can nguyen nhan, ma luat da co o trang quan tri).
_RULE_CODE = re.compile(r"\s*\((?:[UNZG]\d+b?)(?:[^()]|\([^()]*\))*\)")
_VERDICT_TAIL = re.compile(r"\s*→\s*(SAI|KHÔNG CHẮC|KHÔNG SAI)\s*$")


def reason_from_trace(trace: str) -> str:
    """Trace cua bo luat -> cau ly do ngan: giu chuoi nguyen nhan, bo ma luat va chu ket luan."""
    return _VERDICT_TAIL.sub("", _RULE_CODE.sub("", trace)).strip()


def _trace_of(state: StateStore, incident_id: int, report_id: str) -> str:
    for v in state.list_verdicts(incident_id):
        if v.report_id == report_id:
            return reason_from_trace(v.trace)
    return ""


def _reason(
    state: StateStore,
    report: Report,
    pin: Pin | None,
    snapshot_id: int,
    lo: int | None,
    hold_default: float = DEFAULT_HOLD_MAX_BATCHES,
) -> str:
    """Ly do hien tren dashboard (muc 10, B9), ba truong hop: lay tu trace cua bo luat cho chinh bao
    cao nay; giu theo nhom (trace cua bao cao cung nhom da keo no theo); da giu qua N lo (muc 11.1).
    So tam giu goi la "so tinh den lo X (truoc loi)", khong goi la so dung (SPEC v3 muc 1)."""
    if pin is None:
        return ""
    lo_txt = f"lô {lo}" if lo is not None else f"snapshot {snapshot_id}"
    by_group = pin.state == "hold" and held_by_group(state, report, pin)
    reports = state.list_reports()
    names = {r.report_id: r.name for r in reports}
    parts = []
    for iid in pin.incident_ids:
        inc = state.get_incident(iid)
        if inc is None:
            continue
        if report.report_id in inc.affected and not by_group:
            why = _trace_of(state, iid, report.report_id)
        else:
            # Bao cao khong bi bo luat ket luan voi ho so nay: ly do la cua thanh vien cung nhom.
            src = next(
                (
                    r.report_id
                    for r in reports
                    if report.group_id
                    and r.group_id == report.group_id
                    and r.report_id in inc.affected
                ),
                None,
            )
            why = _trace_of(state, iid, src) if src else ""
            if src:
                why = f"{names.get(src, src)}: {why}" if why else names.get(src, src)
        if not why:
            cols = ", ".join(inc.columns) or "cả bảng"
            why = f"{DRIFT_TYPE_VI[inc.drift_type]} trên {cols}"
        parts.append(f"{why} (hồ sơ #{iid})")
    joined = "; ".join(parts)
    if by_group:
        group = next((g.name for g in state.list_groups() if g.group_id == report.group_id), "")
        label = f"{report.group_id} ({group})" if group else report.group_id
        return (
            f"Tạm giữ theo nhóm {label}: số tính đến {lo_txt} (trước lỗi), để khớp với báo cáo "
            f"cùng nhóm bị giữ do {joined}"
        )
    if pin.state == "hold":
        return f"Tạm giữ: số tính đến {lo_txt} (trước lỗi), vì {joined}"
    if pin.reason == "het_han":
        n = report.hold_max_batches if report.hold_max_batches is not None else hold_default
        return (
            f"Đã giữ quá {n:g} lô mà lỗi chưa được xử lý, đang hiện số mới chưa kiểm chứng; "
            f"lỗi: {joined}"
        )
    return f"Số mới có thể sai do {joined}"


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
    adapter: LakehouseAdapter,
    state: StateStore,
    report: Report,
    table: str,
    force: bool = False,
    hold_default: float = DEFAULT_HOLD_MAX_BATCHES,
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
    reason = _reason(state, report, pin, snap, lo, hold_default)
    # _snapshot_id ghi dang chuoi: so 19 chu so bi JavaScript (Superset) lam tron neu de BIGINT.
    meta = {"_snapshot_id": str(snap), "_tinh_den_lo": lo, "_trang_thai": tt, "_ly_do": reason}
    out = [{**r, **meta} for r in rows] or [dict(meta)]
    adapter.write_report_result(report.report_id, out)
    state.set_published(report.report_id, snap, tt)
    return True


def refresh_all(
    adapter: LakehouseAdapter,
    state: StateStore,
    table: str,
    force: bool = False,
    hold_default: float = DEFAULT_HOLD_MAX_BATCHES,
) -> list[str]:
    written, skipped = [], []
    for r in state.list_reports():
        (
            written if refresh_report(adapter, state, r, table, force, hold_default) else skipped
        ).append(r.report_id)
    msg = f"Xuất báo cáo: ghi {', '.join(written) or 'không báo cáo nào'}"
    if skipped:
        msg += f"; bỏ qua (đang giữ, đã đúng snapshot ghim): {', '.join(skipped)}"
    state.log_event("B9", msg)
    return written
