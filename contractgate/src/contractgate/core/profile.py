"""Hoc profile tung cot tu cac dong cua lo binh thuong (muc 8.1)."""

from __future__ import annotations

import statistics

from contractgate.core.model import ColumnProfile, Contract


def _numeric(values: list) -> list[float]:
    return [float(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]


def learn_profiles(rows: list[dict], contract: Contract) -> dict[str, ColumnProfile]:
    """Profile cho moi cot trong contract: median (cot tien), ti le null, tap gia tri (cot phan loai)."""
    out: dict[str, ColumnProfile] = {}
    n = len(rows)
    for name, spec in contract.columns.items():
        values = [r.get(name) for r in rows]
        nulls = sum(1 for v in values if v is None)
        median = None
        if spec.kind == "money":
            nums = _numeric(values)
            median = statistics.median(nums) if nums else None
        categories: list[str] = []
        if spec.kind == "category":
            # Tap hop le = allowed cua contract cong cac gia tri da thay trong lo binh thuong.
            seen = {str(v) for v in values if v is not None}
            categories = sorted(set(spec.allowed) | seen)
        out[name] = ColumnProfile(
            column=name,
            median=median,
            null_rate=(nulls / n) if n else 0.0,
            categories=categories,
        )
    return out


def accept_into_profile(
    profile: ColumnProfile, rows: list[dict], kind: str, new_values: list[str] | None = None
) -> ColumnProfile:
    """Nguoi duyet bam Chap nhan: profile cua cot cap nhat theo du lieu moi (muc 8.1, 11)."""
    values = [r.get(profile.column) for r in rows]
    n = len(values)
    nulls = sum(1 for v in values if v is None)
    median = profile.median
    if kind == "money":
        nums = _numeric(values)
        if nums:
            median = statistics.median(nums)
    categories = list(profile.categories)
    for v in new_values or []:
        if v not in categories:
            categories.append(v)
    return ColumnProfile(
        column=profile.column,
        median=median,
        null_rate=(nulls / n) if n else profile.null_rate,
        categories=sorted(categories),
    )
