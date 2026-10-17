"""Bo phat hien drift (muc 8.1).

Nhan cac dong thay doi cua mot snapshot (B2) va profile, tra ve danh sach nhan
(column, drift_type, params, evidence).
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field

from contractgate.core.model import ColumnProfile, Contract, DriftLabel, DriftType

MIN_ROWS = 10
UNIT_FACTORS = (10, 100, 1000)
UNIT_TOLERANCE = 0.25
NEW_VALUE_MIN_SHARE = 0.05
NULL_SPIKE_DELTA = 0.20


@dataclass
class DetectResult:
    labels: list[DriftLabel] = field(default_factory=list)
    # "chua du du lieu" khi lo qua nho: khong ket luan, nhung van ghi lai de nguoi van hanh thay.
    note: str = ""
    insufficient: bool = False


def _unit_factor(ratio: float) -> float | None:
    """r hoac 1/r nam trong +-25% cua 10, 100, 1000 -> tra ve k (k < 1 nghia la bi chia)."""
    if ratio <= 0:
        return None
    for f in UNIT_FACTORS:
        if abs(ratio - f) <= UNIT_TOLERANCE * f:
            return float(f)
        if abs(1 / ratio - f) <= UNIT_TOLERANCE * f:
            return 1.0 / f
    return None


def detect(
    rows: list[dict], profiles: dict[str, ColumnProfile], contract: Contract
) -> DetectResult:
    n = len(rows)
    if n < MIN_ROWS:
        return DetectResult(
            note=f"Chưa đủ dữ liệu: lô có {n} dòng thay đổi (cần ít nhất {MIN_ROWS})",
            insufficient=True,
        )
    labels: list[DriftLabel] = []
    for name, spec in contract.columns.items():
        prof = profiles.get(name)
        if prof is None:
            continue
        values = [r.get(name) for r in rows]

        if spec.kind == "money" and prof.median:
            nums = [float(v) for v in values if isinstance(v, (int, float))]
            if nums:
                med = statistics.median(nums)
                r = med / prof.median
                k = _unit_factor(r)
                if k is not None:
                    labels.append(
                        DriftLabel(
                            column=name,
                            drift_type=DriftType.UNIT_CHANGE,
                            params={"k": k},
                            evidence={
                                "median_moi": round(med, 4),
                                "median_profile": round(prof.median, 4),
                                "ti_so": round(r, 4),
                                "so_dong": n,
                            },
                        )
                    )

        if spec.kind == "category":
            allowed = set(spec.allowed) | set(prof.categories)
            bad: dict[str, int] = {}
            for v in values:
                if v is not None and str(v) not in allowed:
                    bad[str(v)] = bad.get(str(v), 0) + 1
            share = sum(bad.values()) / n
            if bad and share >= NEW_VALUE_MIN_SHARE:
                labels.append(
                    DriftLabel(
                        column=name,
                        drift_type=DriftType.NEW_VALUE,
                        params={"new_values": sorted(bad)},
                        evidence={"ti_le": round(share, 4), "dem": bad, "so_dong": n},
                    )
                )

        null_rate = sum(1 for v in values if v is None) / n
        if null_rate > prof.null_rate + NULL_SPIKE_DELTA:
            labels.append(
                DriftLabel(
                    column=name,
                    drift_type=DriftType.NULL_SPIKE,
                    params={"null_rate": round(null_rate, 4)},
                    evidence={
                        "null_rate_moi": round(null_rate, 4),
                        "null_rate_profile": round(prof.null_rate, 4),
                        "so_dong": n,
                    },
                )
            )
    return DetectResult(labels=labels)


def detect_structural(prev_cols: dict[str, str], curr_cols: dict[str, str]) -> DriftLabel | None:
    """Danh sach cot hoac kieu giua hai snapshot khac nhau -> nhan structural (ca bang)."""
    if prev_cols == curr_cols:
        return None
    added = sorted(set(curr_cols) - set(prev_cols))
    removed = sorted(set(prev_cols) - set(curr_cols))
    retyped = sorted(
        c for c in set(prev_cols) & set(curr_cols) if prev_cols[c].lower() != curr_cols[c].lower()
    )
    return DriftLabel(
        column=None,
        drift_type=DriftType.STRUCTURAL,
        params={},
        evidence={"them": added, "bot": removed, "doi_kieu": retyped},
    )
