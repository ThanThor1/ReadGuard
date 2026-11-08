"""Người duyệt (SPEC 3.2 mục 11).

Người vận hành là data engineer, KHÔNG có quyền ghi vào database của ứng dụng nguồn, nên ContractGate
không ghi gì vào Postgres nguồn. Lỗi thật thì đội nguồn tự sửa ở nguồn; B8 tự kiểm lại đúng các dòng
nghi lỗi của hồ sơ (row_keys) và tự thả (gate.py). Module này chỉ ghi sổ sách SQLite của ContractGate.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from contractgate.core.model import DRIFT_TYPE_VI, DriftType, Incident
from contractgate.core.profile import accept_into_profile
from contractgate.gate import GATE_LOCK, Gate, _now

THA_NOTE = "Chủ báo cáo cần tự sửa SQL nếu ý nghĩa đã đổi"


class ReviewError(Exception):
    """Yêu cầu không hợp lệ (API trả 400)."""


class ReviewConflict(ReviewError):
    """Hồ sơ không còn ở trạng thái cho phép thao tác (API trả 409)."""


@dataclass
class ReviewResult:
    ok: bool
    message: str
    notes: list[str] = field(default_factory=list)


class Reviewer:
    def __init__(self, gate: Gate, allowed: Callable[[str], list[str]]):
        self.gate = gate
        self.state = gate.state
        self.adapter = gate.adapter
        self.table = gate.table
        self.allowed = allowed

    def _get(self, incident_id: int) -> Incident:
        inc = self.state.get_incident(incident_id)
        if inc is None:
            raise ReviewError(f"Không có hồ sơ #{incident_id}")
        return inc

    # ---- Ghi chú: chỉ ghi incident_notes, không đổi trạng thái, không gỡ ghim ----------------
    def add_note(self, incident_id: int, nguoi_ghi: str, noi_dung: str) -> None:
        noi_dung = (noi_dung or "").strip()
        if not noi_dung:
            raise ReviewError("Ghi chú trống")
        self._get(incident_id)
        nguoi = (nguoi_ghi or "").strip()
        self.state.add_note(incident_id, nguoi, noi_dung)
        self.state.log_event(
            "REVIEW", f"Hồ sơ #{incident_id}: ghi chú{f' của {nguoi}' if nguoi else ''}: {noi_dung}"
        )

    # ---- Thả: dữ liệu đúng, không phải lỗi -----------------------------------------------------
    def release(
        self, incident_id: int, ghi_chu: str, xac_nhan: bool, nguoi_ghi: str = ""
    ) -> ReviewResult:
        """Người duyệt đã xác nhận với đội nguồn rằng thay đổi là thật (mục 11): cập nhật profile,
        hồ sơ 'da_tha', gỡ ghim ngay, B9 công bố ở snapshot đã kiểm mới nhất."""
        with GATE_LOCK:
            if xac_nhan is not True:
                raise ReviewError(
                    'Thả cần xác nhận: gửi {"xac_nhan": true} sau khi đã xác nhận với đội nguồn '
                    "rằng đây không phải lỗi"
                )
            ghi_chu = (ghi_chu or "").strip()
            if not ghi_chu:
                raise ReviewError("Thả bắt buộc có ghi chú lý do")
            inc = self._get(incident_id)
            if inc.status != "cho_duyet":
                raise ReviewConflict(f"Hồ sơ #{incident_id} đã đóng ({inc.status}), không thả lại")
            self._accept_into_profiles(inc)
            self.state.add_note(incident_id, (nguoi_ghi or "").strip(), ghi_chu)
            self.state.update_incident(incident_id, status="da_tha", closed_at=_now())
            freed = self.gate.release_incident(incident_id, "người duyệt thả: dữ liệu đúng")
            self.state.log_event(
                "REVIEW",
                f"Hồ sơ #{incident_id} ({DRIFT_TYPE_VI[inc.drift_type]}): thả, dữ liệu đúng — "
                f"{ghi_chu}; cập nhật profile {', '.join(inc.columns) or '(không cột)'};"
                f" gỡ ghim ngay: {', '.join(freed) or 'không có'}",
            )
            if self.gate.publisher is not None:
                self.gate.publisher()  # B9: báo cáo vừa gỡ ghim được xuất lại ngay
            return ReviewResult(True, "Đã thả và gỡ ghim", notes=[THA_NOTE])

    def _accept_into_profiles(self, inc: Incident) -> None:
        """Profile của cột theo dữ liệu mới (mục 8.1): lô sau cùng kiểu không bị gắn nhãn lại."""
        rows = self.adapter.changed_rows(self.table, inc.prev_snapshot, inc.snapshot_id)
        profiles = self.state.get_profiles()
        for col in inc.columns:
            spec = self.gate.contract.columns.get(col)
            if spec is None or col not in profiles:
                continue
            p = profiles[col]
            if inc.drift_type is DriftType.NEW_VALUE:
                # Chỉ thêm giá trị mới vào tập hợp lệ; median/null_rate giữ nguyên.
                p = accept_into_profile(p, [], spec.kind, inc.params.get("new_values"))
                p.null_rate = profiles[col].null_rate
            else:
                p = accept_into_profile(p, rows, spec.kind)
            self.state.save_profile(p)
