"""Kieu du lieu cua loi ContractGate.

Chi dung thu vien chuan va pyyaml. Moi chuoi hien thi cho nguoi dung viet tieng Viet.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml


class DriftType(str, enum.Enum):
    UNIT_CHANGE = "unit_change"
    NEW_VALUE = "new_value"
    NULL_SPIKE = "null_spike"
    STRUCTURAL = "structural"


DRIFT_TYPE_VI = {
    DriftType.UNIT_CHANGE: "Đổi đơn vị",
    DriftType.NEW_VALUE: "Giá trị mới",
    DriftType.NULL_SPIKE: "Null tăng vọt",
    DriftType.STRUCTURAL: "Thay đổi cấu trúc",
}


class Verdict(str, enum.Enum):
    SAI = "sai"
    KHONG_CHAC = "khong_chac"
    KHONG_SAI = "khong_sai"

    @property
    def severity(self) -> int:
        # Thu tu gop nhan: Sai > Khong chac > Khong sai (muc 8.2).
        return {Verdict.KHONG_SAI: 0, Verdict.KHONG_CHAC: 1, Verdict.SAI: 2}[self]

    @property
    def vi(self) -> str:
        return {
            Verdict.SAI: "SAI",
            Verdict.KHONG_CHAC: "KHÔNG CHẮC",
            Verdict.KHONG_SAI: "KHÔNG SAI",
        }[self]

    @property
    def affected(self) -> bool:
        return self is not Verdict.KHONG_SAI


def worst(verdicts: list[Verdict]) -> Verdict:
    return max(verdicts, key=lambda v: v.severity, default=Verdict.KHONG_SAI)


@dataclass(frozen=True)
class SnapshotInfo:
    id: int
    parent_id: int | None
    committed_at: datetime | None = None


@dataclass(frozen=True)
class DriftLabel:
    """Mot nhan drift: (column, drift_type, params, evidence) - muc 8.1."""

    column: str | None  # None voi drift cau truc (ca bang)
    drift_type: DriftType
    params: dict[str, Any] = field(default_factory=dict)
    evidence: dict[str, Any] = field(default_factory=dict)
    # Bang chua cot; None = bang nguon dang kiem (truong hop thuong, mot bang).
    table: str | None = None

    @property
    def k(self) -> float | None:
        return self.params.get("k")


@dataclass
class LabelGroup:
    """Cac nhan duoc xet chung tren mot cay: unit_change cung snapshot cung k gop lam mot (muc 8.2)."""

    drift_type: DriftType
    labels: list[DriftLabel]

    @property
    def columns(self) -> list[str]:
        return [lb.column for lb in self.labels if lb.column is not None]

    @property
    def params(self) -> dict[str, Any]:
        p: dict[str, Any] = {}
        for lb in self.labels:
            p.update(lb.params)
        return p

    @property
    def evidence(self) -> dict[str, Any]:
        return {lb.column or "_table": lb.evidence for lb in self.labels}


@dataclass(frozen=True)
class ReportVerdict:
    report_id: str
    verdict: Verdict
    rule_ids: list[str]
    trace: str


@dataclass(frozen=True)
class ColumnSpec:
    name: str
    type: str
    kind: str  # key | time | money | category | text
    unit: str | None = None
    allowed: tuple[str, ...] = ()
    max_null_rate: float | None = None


@dataclass(frozen=True)
class Contract:
    table: str
    columns: dict[str, ColumnSpec]

    def by_kind(self, kind: str) -> list[ColumnSpec]:
        return [c for c in self.columns.values() if c.kind == kind]


def load_contract(path: str | Path) -> Contract:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    cols = {}
    for name, spec in data["columns"].items():
        cols[name] = ColumnSpec(
            name=name,
            type=spec["type"],
            kind=spec["kind"],
            unit=spec.get("unit"),
            allowed=tuple(spec.get("allowed", ())),
            max_null_rate=spec.get("max_null_rate"),
        )
    return Contract(table=data["table"], columns=cols)


@dataclass
class ColumnProfile:
    column: str
    median: float | None
    null_rate: float
    categories: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Report:
    report_id: str
    name: str
    sql: str
    policy: str  # 'hold' | 'warn'
    owner: str = ""
    # Nhom nhat quan (muc 9.1): bao cao cung nhom luon doc cung mot snapshot khi co ghim hold.
    group_id: str | None = None
    # Han giu N (muc 11.1): qua N lo chua ai xu ly thi Tam giu -> Canh bao. None = mac dinh cau hinh;
    # float('inf') = giu toi khi co nguoi xu ly.
    hold_max_batches: float | None = None


# Han giu mac dinh (muc 11.1) khi reports.yaml khong khai bao `defaults.hold_max_batches`.
DEFAULT_HOLD_MAX_BATCHES = 10


def load_hold_default(path: str | Path) -> float:
    """`defaults.hold_max_batches` cua config/reports.yaml (`.inf` = khong het han)."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    v = (data.get("defaults") or {}).get("hold_max_batches", DEFAULT_HOLD_MAX_BATCHES)
    return float("inf") if v is None else v


@dataclass(frozen=True)
class ReportGroup:
    group_id: str
    name: str


def load_groups(path: str | Path) -> list[ReportGroup]:
    """Muc `groups` cua config/reports.yaml (ten hien thi cua nhom nhat quan)."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    declared = {g["group_id"]: g.get("name", g["group_id"]) for g in data.get("groups") or []}
    for r in data["reports"]:
        if r.get("group") and r["group"] not in declared:
            declared[r["group"]] = r["group"]
    return [ReportGroup(gid, name) for gid, name in declared.items()]


def load_reports(path: str | Path, base_dir: str | Path | None = None) -> list[Report]:
    """Doc config/reports.yaml. SQL nam ngay trong yaml (`sql`) hoac trong file (`sql_file`)."""
    path = Path(path)
    base = Path(base_dir) if base_dir else path.parent.parent
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    out = []
    for r in data["reports"]:
        sql = r.get("sql")
        if sql is None:
            sql = (base / r["sql_file"]).read_text(encoding="utf-8")
        out.append(
            Report(
                report_id=r["report_id"],
                name=r["name"],
                sql=sql.strip().rstrip(";"),
                policy=r["policy"],
                owner=r.get("owner", ""),
                group_id=r.get("group"),
                hold_max_batches=r.get("hold_max_batches"),
            )
        )
    return out


@dataclass
class Incident:
    table_name: str
    snapshot_id: int
    prev_snapshot: int | None
    columns: list[str]
    drift_type: DriftType
    params: dict[str, Any]
    evidence: dict[str, Any]
    affected: list[str]
    priority: str  # 'thap' | 'khan'
    status: str = "cho_duyet"  # 'cho_duyet' | 'da_tha' | 'tu_dong_sach' (SPEC 3.2 muc 9)
    fix_snapshot: int | None = None  # snapshot ma B8 thay moi dong nghi loi da sach
    created_at: str = ""
    incident_id: int | None = None
    # order_id cac dong nghi loi cua lo (muc 8.1, core/resolve.py); B8 kiem lai dung cac dong nay.
    row_keys: list[int] = field(default_factory=list)
    closed_at: str | None = None


# Trang thai ho so (SPEC 3.2 muc 9, 11): chi 'cho_duyet' con mo; ca hai trang thai dong deu go ghim.
INCIDENT_STATUS_VI = {
    "cho_duyet": "Chờ duyệt",
    "da_tha": "Đã thả (không phải lỗi)",
    "tu_dong_sach": "Đã tự đóng (nguồn đã sạch)",
}


@dataclass
class Pin:
    report_id: str
    state: str  # 'hold' | 'warn'
    snapshot_id: int | None
    incident_ids: list[int]
    # Vong doi (muc 11.1). Khong tinh vao ==: hai ghim cung trang thai, snapshot, ho so la mot ghim;
    # noi nao can so ca vong doi (group_hold) thi so tuong minh.
    pinned_seq: int | None = field(default=None, compare=False)  # thu tu lo luc bat dau giu
    reason: str | None = field(default=None, compare=False)  # 'luat' | 'nhom' | 'het_han'
