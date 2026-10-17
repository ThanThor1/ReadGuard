"""Nguoi duyet: Sua / Chap nhan / Bo (muc 11).

Moi ban sua DI QUA PIPELINE THAT: ContractGate sua o Postgres NGUON, CDC mang thay doi sang Iceberg
thanh snapshot moi, vong kiem kiem snapshot do nhu moi snapshot khac. Chi go ghim o B8, khi snapshot
sua duoc kiem la sach (Sua, Bo); rieng Chap nhan go ghim ngay.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from contractgate.core.model import DRIFT_TYPE_VI, DriftType, Incident
from contractgate.core.profile import accept_into_profile
from contractgate.gate import GATE_LOCK, Gate

FIX_TIMEOUT = 30.0
ACCEPT_NOTE = "Chủ báo cáo cần tự sửa SQL nếu ý nghĩa đã đổi"
DROP_WARNING = "Bỏ là XÓA đơn thật ở Postgres nguồn: dữ liệu này mất khỏi mọi báo cáo"
NULL_SPIKE_NOTE = (
    "Không sửa được: giá trị đã mất ở nguồn (NULL), không có cách khôi phục từ dữ liệu"
)


class ReviewError(Exception):
    pass


class SourceWriter(Protocol):
    def scale_down(self, ids: list[int], columns: list[str], k: float) -> tuple[str, int]: ...
    def map_value(
        self, ids: list[int], column: str, old: list[str], new: str
    ) -> tuple[str, int]: ...
    def delete(self, ids: list[int]) -> tuple[str, int]: ...


# wait(before_ids, predicate(snapshot_id) -> bool, timeout) -> snapshot_id; nem TimeoutError khi het gio.
WaitFn = Callable[[list[int], Callable[[int], bool], float], int]


@dataclass
class ReviewResult:
    ok: bool
    message: str
    sql: str = ""
    rows: int = 0
    fix_snapshot: int | None = None
    notes: list[str] = field(default_factory=list)


def can_fix(inc: Incident) -> tuple[bool, str]:
    if inc.status != "cho_duyet":
        return False, f"Hồ sơ đã ở trạng thái '{inc.status}', không sửa lại được"
    if inc.drift_type is DriftType.NULL_SPIKE:
        return False, NULL_SPIKE_NOTE
    if inc.drift_type is DriftType.STRUCTURAL:
        return False, "Drift cấu trúc phải sửa ở hệ thống nguồn, ContractGate không tự sửa"
    return True, ""


class Reviewer:
    def __init__(
        self, gate: Gate, source: SourceWriter, wait: WaitFn, allowed: Callable[[str], list[str]]
    ):
        self.gate = gate
        self.state = gate.state
        self.adapter = gate.adapter
        self.table = gate.table
        self.source = source
        self.wait = wait
        self.allowed = allowed

    # ---- tien ich ----------------------------------------------------------------------------
    def _get(self, incident_id: int) -> Incident:
        inc = self.state.get_incident(incident_id)
        if inc is None:
            raise ReviewError(f"Không có hồ sơ #{incident_id}")
        return inc

    def bad_rows(self, inc: Incident) -> list[dict]:
        """Dong cua lo gay drift (lay lai bang changed_rows), loc theo loai drift."""
        rows = self.adapter.changed_rows(self.table, inc.prev_snapshot, inc.snapshot_id)
        if inc.drift_type is DriftType.NEW_VALUE:
            new = set(inc.params.get("new_values") or [])
            col = inc.columns[0]
            rows = [r for r in rows if r.get(col) in new]
        elif inc.drift_type is DriftType.NULL_SPIKE:
            col = inc.columns[0]
            rows = [r for r in rows if r.get(col) is None]
        return rows

    def _snapshot_touches(self, sid: int, ids: set[int], deleted: bool) -> bool:
        chain = self.adapter.list_snapshots(self.table)
        parent = next((s.parent_id for s in chain if s.id == sid), None)
        if parent is None:
            return False
        if deleted:
            keys = set(self.adapter.deleted_keys(self.table, parent, sid))
        else:
            keys = {r["order_id"] for r in self.adapter.changed_rows(self.table, parent, sid)}
        return bool(keys & ids)

    def _apply(
        self,
        inc: Incident,
        status: str,
        op: Callable[[], tuple[str, int]],
        ids: list[int],
        deleted: bool,
    ) -> ReviewResult:
        before = [s.id for s in self.adapter.list_snapshots(self.table)]
        sql, n = op()
        self.state.log_event(
            "REVIEW", f"Hồ sơ #{inc.incident_id}: chạy ở Postgres nguồn: {sql} ({n} dòng)"
        )
        idset = set(ids)
        try:
            fix = self.wait(
                before, lambda sid: self._snapshot_touches(sid, idset, deleted), FIX_TIMEOUT
            )
        except TimeoutError:
            # Lenh da chay o nguon: van chuyen trang thai de khong ai bam lan hai; vong kiem se
            # tu nhan snapshot sua khi CDC mang toi (xem Gate._adopt_late_fixes).
            self.state.update_incident(inc.incident_id, status=status)
            msg = (
                f"Đã chạy lệnh ở Postgres nguồn nhưng sau {FIX_TIMEOUT:.0f} giây CDC chưa tạo snapshot "
                "chứa các đơn này. Kiểm tra bộ nạp CDC (docker compose logs cdc)."
            )
            self.state.log_event("REVIEW", f"Hồ sơ #{inc.incident_id}: LỖI {msg}")
            return ReviewResult(False, msg, sql, n)
        self.state.update_incident(inc.incident_id, status=status, fix_snapshot=fix)
        self.state.log_event(
            "REVIEW",
            f"Hồ sơ #{inc.incident_id}: CDC tạo snapshot sửa {fix}; chờ vòng kiểm xác nhận sạch rồi gỡ ghim (B8)",
        )
        return ReviewResult(
            True,
            f"Đã ghi ở nguồn, snapshot sửa {fix}. Bấm 'Chạy bước kiểm' để kiểm lại.",
            sql,
            n,
            fix,
        )

    # ---- Sua ---------------------------------------------------------------------------------
    def fix(self, incident_id: int, map_to: str | None = None) -> ReviewResult:
        with GATE_LOCK:
            inc = self._get(incident_id)
            ok, why = can_fix(inc)
            if not ok:
                raise ReviewError(why)
            rows = self.bad_rows(inc)
            ids = sorted(r["order_id"] for r in rows)
            if not ids:
                raise ReviewError("Không còn đơn nào của lô này ở bảng nguồn để sửa")
            if inc.drift_type is DriftType.UNIT_CHANGE:
                k = float(inc.params["k"])
                op = lambda: self.source.scale_down(ids, inc.columns, k)  # noqa: E731
            elif inc.drift_type is DriftType.NEW_VALUE:
                col = inc.columns[0]
                allowed = self.allowed(col)
                if not map_to:
                    raise ReviewError(
                        f"Cần chọn giá trị thay cho {', '.join(inc.params.get('new_values', []))}: một trong {', '.join(allowed)}"
                    )
                if map_to not in allowed:
                    raise ReviewError(
                        f"'{map_to}' không thuộc allowed của {col}: {', '.join(allowed)}"
                    )
                olds = list(inc.params.get("new_values") or [])
                op = lambda: self.source.map_value(ids, col, olds, map_to)  # noqa: E731
            else:  # pragma: no cover - can_fix da chan
                raise ReviewError("Loại drift này không sửa được")
            return self._apply(inc, "da_sua", op, ids, deleted=False)

    # ---- Bo ----------------------------------------------------------------------------------
    def drop(self, incident_id: int) -> ReviewResult:
        with GATE_LOCK:
            inc = self._get(incident_id)
            if inc.status != "cho_duyet":
                raise ReviewError(f"Hồ sơ đã ở trạng thái '{inc.status}', không bỏ lại được")
            if inc.drift_type is DriftType.STRUCTURAL:
                raise ReviewError("Drift cấu trúc không bỏ theo đơn được")
            ids = sorted(r["order_id"] for r in self.bad_rows(inc))
            if not ids:
                raise ReviewError("Không còn đơn nào của lô này ở bảng nguồn để bỏ")
            res = self._apply(inc, "da_bo", lambda: self.source.delete(ids), ids, deleted=True)
            res.notes.append(DROP_WARNING)
            return res

    # ---- Chap nhan ---------------------------------------------------------------------------
    def accept(self, incident_id: int) -> ReviewResult:
        with GATE_LOCK:
            inc = self._get(incident_id)
            if inc.status != "cho_duyet":
                raise ReviewError(f"Hồ sơ đã ở trạng thái '{inc.status}', không chấp nhận lại được")
            rows = self.adapter.changed_rows(self.table, inc.prev_snapshot, inc.snapshot_id)
            profiles = self.state.get_profiles()
            for col in inc.columns:
                spec = self.gate.contract.columns.get(col)
                if spec is None or col not in profiles:
                    continue
                new_vals = (
                    inc.params.get("new_values") if inc.drift_type is DriftType.NEW_VALUE else None
                )
                p = profiles[col]
                if inc.drift_type is DriftType.NEW_VALUE:
                    # Chi them gia tri moi vao tap hop le; median/null_rate giu nguyen.
                    p = accept_into_profile(p, [], spec.kind, new_vals)
                    p.null_rate = profiles[col].null_rate
                else:
                    p = accept_into_profile(p, rows, spec.kind)
                self.state.save_profile(p)
            self.state.update_incident(incident_id, status="chap_nhan")
            freed = self.gate.release_incident(incident_id, "người duyệt chấp nhận")
            self.state.log_event(
                "REVIEW",
                f"Hồ sơ #{incident_id} ({DRIFT_TYPE_VI[inc.drift_type]}): chấp nhận, cập nhật profile {', '.join(inc.columns)};"
                f" gỡ ghim ngay: {', '.join(freed) or 'không có'}",
            )
            if self.gate.publisher is not None:
                self.gate.publisher()  # B9: bao cao vua go ghim duoc xuat lai ngay
            return ReviewResult(True, "Đã chấp nhận và gỡ ghim", notes=[ACCEPT_NOTE])
