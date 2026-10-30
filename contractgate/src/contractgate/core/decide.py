"""Gop nhan thanh ho so, ra ket luan tung bao cao, chon trang thai (muc 8.2, 10 - B4..B6)."""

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
    existing: Pin | None,
    report: Report,
    incident_id: int,
    checked_snapshot: int | None,
    seq: int | None = None,
) -> Pin:
    """B6: hold -> ghim tai snapshot da kiem truoc S; da ghim tu truoc thi GIU snapshot cu.

    `seq` la thu tu lo cua S (pinned_seq, muc 11.1). Ghim da het han (reason 'het_han') giu nguyen
    Canh bao: moc da kiem luc nay da chua dong drift cua su kien cu, giu lai o do la giu so sai.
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
    """Nhom nhat quan (muc 9.1, B6): mot bao cao trong nhom bi giu (hold) thi MOI bao cao trong
    nhom bi giu o CUNG snapshot, cung incident_ids - de hai dashboard lien quan khong doc hai
    snapshot khac nhau (vd doanh thu cu chia cho so don moi).

    Tra ve cac ghim moi can ghi; rong neu chua co ai trong nhom bi hold. Thanh vien da het han
    giu (reason 'het_han') khong bi keo lai vao Tam giu, cung ly do voi next_pin.
    """
    holds = [p for p in pins.values() if p is not None and p.state == "hold"]
    if not holds:
        return []
    snaps = sorted({p.snapshot_id for p in holds if p.snapshot_id is not None})
    # Da co snapshot giu tu truoc thi giu nguyen (cung ly do voi next_pin); nhieu snapshot khac
    # nhau thi lay cai som nhat theo chuoi cha -> con, vi chi no chac chan sach voi ca nhom.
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
        # Thanh vien tu bi bo luat ket luan (ghim 'luat') giu ly do cua no; con lai la 'nhom'.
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
    """B8b (muc 11.1): ghim hold co seq - pinned_seq >= N va con ho so cho_duyet -> Canh bao,
    reason 'het_han'. `members` la mot nhom nhat quan (hoac mot bao cao le): mot thanh vien het
    han thi ca nhom chuyen cung luc, de hai dashboard khong lech nhau (mot Tam giu, mot so moi).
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
    """B8: xoa incident_id khoi ghim; danh sach rong thi xoa dong ghim (tra None)."""
    ids = [i for i in pin.incident_ids if i != incident_id]
    if not ids:
        return None
    return Pin(pin.report_id, pin.state, pin.snapshot_id, ids, pin.pinned_seq, pin.reason)


def report_status(pin: Pin | None) -> str:
    if pin is None:
        return "ok"
    return pin.state
