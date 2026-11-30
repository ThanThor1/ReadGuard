"""Danh sách cấu hình của từng thí nghiệm (PLAN.md mục 4). Cấu hình trùng nhau giữa các thí nghiệm chỉ chạy một lần."""

from __future__ import annotations

from dataclasses import replace

from rgx.scenario import BASE, MAIN, RAND, Scen

SEEDS_FULL = list(range(30))
SEEDS_QUICK = list(range(3))
SEEDS_PRECHECK = [1000, 1001, 1002]
RECALLS = [1.0, 0.9, 0.75, 0.5]
PRECISIONS = [1.0, 0.9, 0.75]
E6_K = [2, 10, 1000]
E6_Q = [0.0, 0.5, 1.0]
E7_D = [1, 3, 5, 8]
E7_W = [3, 5, 8, 12]
E7_LOAI = ["unit", "new_value"]
E8_P = [0.01, 0.05, 0.3, 0.6]


def e1() -> list[Scen]:
    return [*MAIN.values(), RAND]


def e5() -> list[Scen]:
    out = []
    for loai in ("unit", "new_value"):
        out += [replace(MAIN[loai], recall=r, precision=p) for r in RECALLS for p in PRECISIONS]
        out += [replace(MAIN[loai], detector=d) for d in ("rules", "gx")]
    return out


def e6() -> list[Scen]:
    out = [replace(BASE, k=k, q=q) for k in E6_K for q in E6_Q]
    out.append(replace(BASE, k=100))
    out += [replace(MAIN[t], q=q) for t in ("new_value", "null") for q in (0.0, 0.5, 1.0)]
    return out


def e7() -> list[Scen]:
    return [
        replace(MAIN[t], d=d, w=w, fix_mode=f)
        for t in E7_LOAI
        for f in ("backfill", "new_only")
        for d in E7_D
        for w in E7_W
        if w >= d
    ]


def e8() -> list[Scen]:
    return [replace(MAIN[t], p=p) for t in ("new_value", "unit", "null") for p in E8_P]


# E7 bỏ (2026-11-30, CHANGES.md); `e7()` giữ lại để bật lại được.
EXPERIMENTS = {"E1": e1, "E5": e5, "E6": e6, "E8": e8}


def all_configs() -> list[Scen]:
    seen: dict[str, Scen] = {}
    for fn in EXPERIMENTS.values():  # E1 (P0) chạy trước
        for sc in fn():
            seen.setdefault(sc.id, sc)
    return list(seen.values())
