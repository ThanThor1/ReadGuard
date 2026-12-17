"""Cài đặt của chủ báo cáo (M19): mức lệch chấp nhận được τ và cách xử lý khi có lỗi, đổi trên trang theo dõi.

τ là dung sai nghiệp vụ ("báo cáo này lệch bao nhiêu thì tôi vẫn ra quyết định được"), nên người chọn là chủ báo cáo,
không phải data engineer. Hợp đồng báo cáo (YAML) giữ giá trị mặc định (`threshold`, `owner_mode`); chủ báo cáo đổi
hai trường này trên trang web, không phải sửa file hay khởi động lại dịch vụ.

Mỗi lần đổi là một dòng của bảng chỉ-ghi-thêm `report_settings`, cùng cách làm với `incident_actions`
(`readguard/ops/actions.py`):

    dòng yêu cầu   trang web ghi, `effective_batch` rỗng
    dòng áp dụng   dịch vụ ghi ở đầu lô N kế tiếp: `effective_batch` = N

Giá trị đang hiệu lực ở lô B là dòng áp dụng mới nhất có lô hiệu lực ≤ B; chưa có dòng nào thì theo hợp đồng báo cáo.
Quyết định của các lô trước N không đổi. Bảng chưa có hoặc rỗng nghĩa là mọi báo cáo theo hợp đồng (benchmark luôn
như vậy).

Nơi lưu: `DuckSettings` (bảng `report_settings` trong cùng file DuckDB với `incident_actions`) và
`readguard/ops/iceberg.py::IcebergSettings` (bảng Iceberg cùng namespace).
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime

import pyarrow as pa

from readguard import schema as S
from readguard.ops.actions import DuckActions
from readguard.reports.registry import OWNER_MODES, Report

SETTINGS_TABLE = "report_settings"
SETTING_COLS: list[tuple[str, str]] = [
    ("setting_id", "VARCHAR"),
    ("report_id", "VARCHAR"),
    ("threshold", "DOUBLE"),  # τ, dạng tỉ lệ (0.01 = 1%)
    ("owner_mode", "VARCHAR"),  # auto | warn
    ("actor", "VARCHAR"),
    ("reason", "VARCHAR"),
    ("requested_at", "VARCHAR"),  # ISO 8601, UTC, tới micro giây
    ("effective_batch", "INTEGER"),  # rỗng ở dòng yêu cầu; lô hiệu lực ở dòng áp dụng
]
SETTING_SCHEMA = S.arrow_schema(SETTING_COLS)
MAX_THRESHOLD = (
    1.0  # τ tối đa 100%: lớn hơn nữa nghĩa là không bao giờ bảo vệ, dùng "chỉ cảnh báo" thay vào
)


@dataclass(frozen=True)
class Setting:
    """Một dòng của `report_settings`."""

    setting_id: str
    report_id: str
    threshold: float
    owner_mode: str
    actor: str
    reason: str
    requested_at: str
    effective_batch: int | None = None


def from_records(recs: list[dict]) -> list[Setting]:
    return [Setting(**{c: r.get(c) for c, _ in SETTING_COLS}) for r in recs]


def to_arrow(rows: list[Setting]) -> pa.Table:
    return pa.Table.from_pylist([asdict(r) for r in rows], schema=SETTING_SCHEMA)


class DuckSettings(DuckActions):
    """`report_settings` trong một file DuckDB (thường là cùng file với `incident_actions`)."""

    TABLE = SETTINGS_TABLE
    COLS = SETTING_COLS
    decode = staticmethod(from_records)
    encode = staticmethod(to_arrow)


def companion(store):
    """Nơi lưu cài đặt đi cùng nơi lưu thao tác `store` (cùng file DuckDB, hoặc cùng catalog Iceberg); None nếu
    `store` là loại khác (nguồn giả trong test)."""
    if isinstance(store, DuckActions) and not isinstance(store, DuckSettings):
        return DuckSettings(store.path)
    from readguard.ops.iceberg import IcebergActions, IcebergSettings

    if isinstance(store, IcebergActions) and not isinstance(store, IcebergSettings):
        return IcebergSettings(store.cat)
    return None


# ---- đọc nhật ký --------------------------------------------------------------------------------------------------
def _order(s: Setting) -> tuple[str, str]:
    return (s.requested_at, s.setting_id)


def requests(rows: list[Setting]) -> list[Setting]:
    return sorted((r for r in rows if r.effective_batch is None), key=_order)


def pending(rows: list[Setting]) -> list[Setting]:
    """Yêu cầu chưa được dịch vụ áp dụng, theo thứ tự thời gian."""
    done = {r.setting_id for r in rows if r.effective_batch is not None}
    return [r for r in requests(rows) if r.setting_id not in done]


def current(rows: list[Setting], B: int | None = None) -> dict[str, Setting]:
    """report_id → cài đặt đang hiệu lực ở lô B (None: theo dòng áp dụng mới nhất)."""
    done = sorted(
        (
            r
            for r in rows
            if r.effective_batch is not None and (B is None or r.effective_batch <= B)
        ),
        key=lambda r: (r.effective_batch, *_order(r)),
    )
    return {r.report_id: r for r in done}


def history(rows: list[Setting], report_id: str) -> list[Setting]:
    """Các dòng áp dụng của một báo cáo, mới nhất trước (trang web hiện lịch sử thay đổi)."""
    done = [r for r in rows if r.report_id == report_id and r.effective_batch is not None]
    return sorted(done, key=lambda r: (r.effective_batch, *_order(r)), reverse=True)


def effective(rep: Report, now: dict[str, Setting]) -> Report:
    """Báo cáo với τ và cách xử lý đang hiệu lực (cài đặt của chủ báo cáo đè lên hợp đồng)."""
    s = now.get(rep.id)
    return rep if s is None else replace(rep, threshold=s.threshold, owner_mode=s.owner_mode)


# ---- ghi: yêu cầu (trang web) và áp dụng (dịch vụ) -----------------------------------------------------------------
def request(
    store,
    report_id: str,
    threshold: float,
    owner_mode: str,
    actor: str,
    reason: str,
    default: tuple[float, str] | None = None,
    now: datetime | None = None,
) -> tuple[Setting, bool]:
    """Ghi một yêu cầu đổi cài đặt; trả (dòng, có ghi mới không).

    `default`: (τ, cách xử lý) theo hợp đồng báo cáo. Idempotent: nếu yêu cầu gần nhất của báo cáo (đang chờ hoặc đã
    áp dụng), hoặc hợp đồng khi chưa có yêu cầu nào, đã đúng các giá trị này thì không ghi gì.
    """
    report_id, actor, reason = report_id.strip(), actor.strip(), reason.strip()
    if not report_id:
        raise ValueError("Thiếu mã báo cáo")
    if not isinstance(threshold, int | float) or not math.isfinite(threshold):
        raise ValueError("Mức lệch phải là một số")
    if not 0 <= threshold <= MAX_THRESHOLD:
        raise ValueError("Mức lệch phải từ 0% đến 100%")
    if owner_mode not in OWNER_MODES:
        raise ValueError(f"Cách xử lý không hợp lệ: {owner_mode}")
    if not actor:
        raise ValueError("Thiếu tên người thay đổi")
    if not reason:
        raise ValueError("Thiếu lý do")
    threshold = float(threshold)
    at = (now or datetime.now(UTC)).isoformat(timespec="microseconds")
    out: dict[str, tuple[Setting, bool]] = {}

    def plan(rows: list[Setting]) -> list[Setting]:
        mine = [r for r in requests(rows) if r.report_id == report_id]
        last = (mine[-1].threshold, mine[-1].owner_mode) if mine else default
        if last is not None and _same(last, (threshold, owner_mode)):
            out["r"] = (mine[-1] if mine else None, False)
            return []
        key = f"{report_id}|{threshold}|{owner_mode}|{actor}|{reason}|{at}"
        s = Setting(
            hashlib.sha1(key.encode()).hexdigest()[:16],
            report_id,
            threshold,
            owner_mode,
            actor,
            reason,
            at,
        )
        out["r"] = (s, True)
        return [s]

    store.append_planned(plan)
    return out["r"]


def _same(a: tuple[float, str], b: tuple[float, str]) -> bool:
    return abs(a[0] - b[0]) <= 1e-9 * max(1.0, abs(b[0])) and a[1] == b[1]


def apply_pending(store, B: int) -> list[Setting]:
    """Dịch vụ, đầu lô B: áp dụng mọi yêu cầu đang chờ, hiệu lực từ lô B; trả dòng áp dụng."""
    out: list[Setting] = []

    def plan(rows: list[Setting]) -> list[Setting]:
        new = [replace(p, effective_batch=B) for p in pending(rows)]
        out[:] = new
        return new

    store.append_planned(plan)
    return out


# ---- xem trước cho chủ báo cáo ------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Preview:
    """Nếu đặt τ, ở các lô có sự cố đã qua (báo cáo đọc cột lỗi và đã thử các cách hiểu) thì báo cáo ra sao."""

    threshold: float
    n_lots: int  # số lô đã thử các cách hiểu
    n_new: int  # số lô sẽ hiện số mới (độ lệch giữa các cách hiểu ≤ τ)
    worst: float | None  # độ lệch lớn nhất người xem có thể gặp ở các lô đó (None: không có lô nào)


def preview(max_devs: list[float], tau: float) -> Preview:
    """`max_devs`: độ lệch lớn nhất giữa các cách hiểu ở từng lô đã thử (cột `max_dev` của `report_results`). Không
    tính giới hạn độ rộng khoảng (`max_range_rel`), nên là ước tính."""
    ok = [d for d in max_devs if d <= tau + 1e-9 * max(1.0, abs(tau))]
    return Preview(tau, len(max_devs), len(ok), max(ok) if ok else None)
