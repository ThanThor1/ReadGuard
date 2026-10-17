"""Gop nhan thanh ho so, ra ket luan tung bao cao, chon trang thai (muc 8.2, 10 - B4..B6)."""

from __future__ import annotations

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
        """Bao cao co ket luan Sai hoac Khong chac (B5)."""
        return [v.report_id for v in self.verdicts if v.verdict.affected]

    @property
    def priority(self) -> str:
        return "khan" if self.affected else "thap"


def decide(labels: list[DriftLabel], reports: list[Report], table: str) -> list[GroupDecision]:
    """B4 + B5: moi nhom nhan (mot ho so) -> ket luan cho moi bao cao."""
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
    existing: Pin | None, report: Report, incident_id: int, checked_snapshot: int | None
) -> Pin:
    """B6: hold -> ghim tai snapshot da kiem truoc S; da ghim tu truoc thi GIU snapshot cu."""
    if existing is not None:
        ids = list(existing.incident_ids)
        if incident_id not in ids:
            ids.append(incident_id)
        state = "hold" if (existing.state == "hold" or report.policy == "hold") else "warn"
        snap = (
            existing.snapshot_id
            if existing.snapshot_id is not None
            else (checked_snapshot if state == "hold" else None)
        )
        return Pin(report.report_id, state, snap, ids)
    if report.policy == "hold":
        return Pin(report.report_id, "hold", checked_snapshot, [incident_id])
    return Pin(report.report_id, "warn", None, [incident_id])


def release(pin: Pin, incident_id: int) -> Pin | None:
    """B8: xoa incident_id khoi ghim; danh sach rong thi xoa dong ghim (tra None)."""
    ids = [i for i in pin.incident_ids if i != incident_id]
    if not ids:
        return None
    return Pin(pin.report_id, pin.state, pin.snapshot_id, ids)


def report_status(pin: Pin | None) -> str:
    if pin is None:
        return "ok"
    return pin.state
