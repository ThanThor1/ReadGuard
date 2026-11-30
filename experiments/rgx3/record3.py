"""Mô phỏng một (cấu hình v3, seed): đúng `rgx.record.simulate` của v2, chỉ gắn thêm phần của cờ đang bật.

Cờ tắt hết thì không thay gì, nên đường chạy trùng v2.
"""

from __future__ import annotations

from contextlib import contextmanager

import rgx.record as R

from rgx3 import reflag
from rgx3.gen3 import M2Generator


@contextmanager
def patched(sc, counts: dict[int, int], gen_stats: dict):
    base_sim, base_gen = R.Simulation, R.ExpGenerator

    class ReflagSimulation(base_sim):
        def __init__(self, *args, **kwargs) -> None:
            super().__init__(*args, **kwargs)
            reflag.install(self.con, self.detector, counts)

    def make_gen(con, cfg, seed, info, q):
        gen = M2Generator(con, cfg, seed, info, q, sc.miss_m2)
        gen_stats["gen"] = gen
        return gen

    if getattr(sc, "reflag", False):
        R.Simulation = ReflagSimulation
    if getattr(sc, "miss_m2", 0.0):
        R.ExpGenerator = make_gen
    try:
        yield
    finally:
        R.Simulation, R.ExpGenerator = base_sim, base_gen


def certainties(run) -> list[str]:
    """Mức chắc chắn của mọi sự cố đã từng mở (mỗi sự cố một mục)."""
    seen = {}
    for incs in run.incidents.values():
        for i in incs:
            seen[i.incident_id] = i.certainty
    return [seen[k] for k in sorted(seen)]


def simulate(sc, seed: int):
    counts: dict[int, int] = {}
    gen_stats: dict = {}
    with patched(sc, counts, gen_stats):
        run = R.simulate(sc, seed)
    for row in run.batch_log:
        row["n_reflag"] = counts.get(row["batch"], 0)
    gen = gen_stats.get("gen")
    if gen is not None:
        run.gen_counts |= {"new_faults": gen.n_new_faults, "sneaky": gen.n_sneaky}
    return run
