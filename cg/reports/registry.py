"""Nạp reports/*.yaml (SPEC §9)."""

from __future__ import annotations

import glob
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Report:
    id: str
    dashboard: str
    kind: str  # scalar | grouped | topk
    sql: str
    keys: tuple[str, ...] = ()
    threshold: float = 0.0
    owner_mode: str = "auto"  # auto | warn
    hypothesis_overrides: dict = field(default_factory=dict, hash=False, compare=False)


def from_dict(d: dict) -> Report:
    kind = d["kind"]
    if kind not in ("scalar", "grouped", "topk"):
        raise ValueError(f"{d['id']}: kind không hợp lệ: {kind}")
    return Report(
        id=d["id"],
        dashboard=d["dashboard"],
        kind=kind,
        sql=d["sql"].strip(),
        keys=tuple(d.get("keys") or ()),
        threshold=float(d.get("threshold", 0.0)),
        owner_mode=d.get("owner_mode", "auto"),
        hypothesis_overrides=dict(d.get("hypothesis_overrides") or {}),
    )


def load_reports(pattern: str = "reports/*.yaml", base: str | Path | None = None) -> list[Report]:
    pat = str(Path(base) / pattern) if base is not None else pattern
    out = []
    for p in sorted(glob.glob(pat)):
        with open(p, encoding="utf-8") as f:
            out.append(from_dict(yaml.safe_load(f)))
    if not out:
        raise FileNotFoundError(f"Không có báo cáo nào khớp {pat}")
    return sorted(out, key=lambda r: r.id)
