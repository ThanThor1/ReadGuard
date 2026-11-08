"""Gộp nhãn thành hồ sơ, ra kết luận từng báo cáo, chọn trạng thái (mục 8.2, 10 - B4..B6)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from contractgate.core import rules
from contractgate.core.model import (
    DriftLabel,
    Incident,
    LabelGroup,
    Pin,
    Report,
    ReportVerdict,
)

STATUS_VI = {"ok": "Bình thường", "hold": "Tạm giữ", "warn": "Cảnh báo"}


@dataclass
class GroupDecision:
    group: LabelGroup
    verdicts: list[ReportVerdict]

    @property
    def affected(self) -> list[str]:
        """Báo cáo có kết luận Sai hoặc Không chắc (B5)."""
        return [v.report_id for v in self.verdicts if v.verdict.affected]

    @property
    def priority(self) -> str:
        return "khan" if self.affected else "thap"


def decide(labels: list[DriftLabel], reports: list[Report], table: str) -> list[GroupDecision]:
    """B4 + B5: mỗi nhóm nhãn (một hồ sơ) -> kết luận cho mỗi báo cáo."""
    out = []
    for g in rules.group_labels(labels):
        verdicts = [rules.evaluate_group(g, r.sql, table, r.report_id) for r in reports]
        out.append(GroupDecision(group=g, verdicts=verdicts))
    return out


def make_incident(
    d: GroupDecision, table: str, snapshot_id: int, prev_snapshot: int | None, created_at: str
) -> Incident:
    return Incident(
        table_name=table,
        snapshot_id=snapshot_id,
        prev_snapshot=prev_snapshot,
        columns=d.group.columns,
        drift_type=d.group.drift_type,
        params=d.group.params,
        evidence=d.group.evidence,
        affected=d.affected,
        priority=d.priority,
        created_at=created_at,
    )


def next_pin(
    existing: Pin | None,
    report: Report,
    incident_id: int,
    checked_snapshot: int | None,
    seq: int | None = None,
) -> Pin:
    """B6: hold -> ghim tại snapshot đã kiểm trước S; đã ghim từ trước thì GIỮ snapshot cũ.

    `seq` là thứ tự lô của S (pinned_seq, mục 11.1). Ghim đã hết hạn (reason 'het_han') giữ nguyên
    Cảnh báo: mốc đã kiểm lúc này đã chứa dòng drift của sự kiện cũ, giữ lại ở đó là giữ số sai.
    """
    if existing is not None:
        ids = list(existing.incident_ids)
        if incident_id not in ids:
            ids.append(incident_id)
        if existing.reason == "het_han":
            return Pin(report.report_id, "warn", None, ids, existing.pinned_seq, "het_han")
        state = "hold" if (existing.state == "hold" or report.policy == "hold") else "warn"
        snap = (
            existing.snapshot_id
            if existing.snapshot_id is not None
            else (checked_snapshot if state == "hold" else None)
        )
        pinned = existing.pinned_seq if existing.pinned_seq is not None else seq
        return Pin(report.report_id, state, snap, ids, pinned, "luat")
    if report.policy == "hold":
        return Pin(report.report_id, "hold", checked_snapshot, [incident_id], seq, "luat")
    return Pin(report.report_id, "warn", None, [incident_id], seq, "luat")


def group_hold(
    members: list[Report],
    pins: dict[str, Pin | None],
    earliest: Callable[[list[int]], int],
) -> list[Pin]:
    """Nhóm nhất quán (mục 9.1, B6): một báo cáo trong nhóm bị giữ (hold) thì MỌI báo cáo trong
    nhóm bị giữ ở CÙNG snapshot, cùng incident_ids - để hai dashboard liên quan không đọc hai
    snapshot khác nhau (vd doanh thu cũ chia cho số đơn mới).

    Trả về các ghim mới cần ghi; rỗng nếu chưa có ai trong nhóm bị hold. Thành viên đã hết hạn
    giữ (reason 'het_han') không bị kéo lại vào Tạm giữ, cùng lý do với next_pin.
    """
    holds = [p for p in pins.values() if p is not None and p.state == "hold"]
    if not holds:
        return []
    snaps = sorted({p.snapshot_id for p in holds if p.snapshot_id is not None})
    # Đã có snapshot giữ từ trước thì giữ nguyên (cùng lý do với next_pin); nhiều snapshot khác
    # nhau thì lấy cái sớm nhất theo chuỗi cha -> con, vì chỉ nó chắc chắn sạch với cả nhóm.
    target = snaps[0] if len(snaps) == 1 else earliest(snaps)
    seqs = [p.pinned_seq for p in holds if p.pinned_seq is not None]
    pinned = min(seqs) if seqs else None
    ids: list[int] = []
    for p in pins.values():
        for i in p.incident_ids if p is not None else []:
            if i not in ids:
                ids.append(i)
    out = []
    for r in members:
        old = pins.get(r.report_id)
        if old is not None and old.reason == "het_han":
            continue
        # Thành viên tự bị bộ luật kết luận (ghim 'luat') giữ lý do của nó; còn lại là 'nhom'.
        reason = "luat" if old is not None and old.reason == "luat" else "nhom"
        new = Pin(r.report_id, "hold", target, sorted(ids), pinned, reason)
        if old is None or (old, old.pinned_seq, old.reason) != (new, pinned, reason):
            out.append(new)
    return out


def expire_holds(
    members: list[Report],
    pins: dict[str, Pin | None],
    seq: int,
    limit: Callable[[Report], float],
    pending: Callable[[int], bool],
) -> list[Pin]:
    """B8b (mục 11.1): ghim hold có seq - pinned_seq >= N và còn hồ sơ cho_duyet -> Cảnh báo,
    reason 'het_han'. `members` là một nhóm nhất quán (hoặc một báo cáo lẻ): một thành viên hết
    hạn thì cả nhóm chuyển cùng lúc, để hai dashboard không lệch nhau (một Tạm giữ, một số mới).
    """
    due = False
    for r in members:
        p = pins.get(r.report_id)
        if p is None or p.state != "hold" or p.pinned_seq is None:
            continue
        if seq - p.pinned_seq >= limit(r) and any(pending(i) for i in p.incident_ids):
            due = True
    if not due:
        return []
    return [
        Pin(p.report_id, "warn", None, list(p.incident_ids), p.pinned_seq, "het_han")
        for r in members
        if (p := pins.get(r.report_id)) is not None and p.state == "hold"
    ]


def release(pin: Pin, incident_id: int) -> Pin | None:
    """B8: xóa incident_id khỏi ghim; danh sách rỗng thì xóa dòng ghim (trả None)."""
    ids = [i for i in pin.incident_ids if i != incident_id]
    if not ids:
        return None
    return Pin(pin.report_id, pin.state, pin.snapshot_id, ids, pin.pinned_seq, pin.reason)


def report_status(pin: Pin | None) -> str:
    if pin is None:
        return "ok"
    return pin.state
