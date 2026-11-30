"""Kịch bản v3: `Scen` của v2 cộng hai cờ. Cả hai tắt thì `id` và cấu hình trùng v2."""

from __future__ import annotations

from dataclasses import dataclass, replace

from rgx.scenario import Scen


@dataclass(frozen=True)
class Scen3(Scen):
    miss_m2: float = (
        0.0  # mô hình bỏ sót M2: xác suất một lỗi mới chèn mang giá trị mà luật không thấy
    )
    reflag: bool = False  # cải tiến A: đánh dấu bổ sung từ phần dư

    @property
    def id(self) -> str:
        out = Scen.id.fget(self)
        if self.miss_m2:
            out += f"_m2x{self.miss_m2:g}"
        if self.reflag:
            out += "_reflag"
        return out


BASE3 = Scen3()
MAIN3 = {t: replace(BASE3, loai=t) for t in ("new_value", "unit", "null")}
RAND3 = replace(BASE3, loai="new_value_rand")
LEVELS = [1.0, 0.9, 0.75, 0.5]
A_FAULTS = ("new_value", "unit")
D_K = [2, 5, 10, 100, 1000]
SEEDS = list(range(31, 61))
SEEDS_REGRESSION = [1, 2, 3]


def both(sc: Scen3) -> list[Scen3]:
    return [sc, replace(sc, reflag=True)]


def configs_a() -> list[Scen3]:
    out = []
    for t in A_FAULTS:
        for level in LEVELS:
            out += both(replace(MAIN3[t], recall=level))
        for level in LEVELS[1:]:
            out += both(replace(MAIN3[t], miss_m2=round(1 - level, 2)))
    return out


def configs_b() -> list[Scen3]:
    return [MAIN3["null"], replace(MAIN3["unit"], k=2)]


def configs_d() -> list[Scen3]:
    return [c for k in D_K for c in both(replace(MAIN3["unit"], k=k))]


def configs_d_rules() -> list[Scen3]:
    return [c for k in D_K for c in both(replace(MAIN3["unit"], k=k, detector="rules"))]
