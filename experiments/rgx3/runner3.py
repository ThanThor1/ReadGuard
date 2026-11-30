"""Chạy một (cấu hình v3, seed) → `<results>/runs/<cấu hình>/seed=<s>.{pairs,variants,batches}.parquet`."""

from __future__ import annotations

import json
import time
import traceback
from pathlib import Path

import pandas as pd
from rgx import methods as M
from rgx.runner import ben_vung, paths

from rgx3 import methods3 as M3
from rgx3.record3 import certainties, simulate


def write(
    run, sc, seed: int, results: Path, methods: list[str], t0: float, t_sim: float, variants=True
):
    p = paths(results, sc, seed)
    flag = getattr(sc, "reflag", False)
    n_reflag = sum(x.get("n_reflag", 0) for x in run.batch_log)
    df = pd.DataFrame(M3.pairs(run, methods, n_reflag, flag))
    for k, v in (("config", sc.id), ("seed", seed), ("S", run.S), ("D", run.D), ("W", run.W)):
        df[k] = v
    var = pd.DataFrame(
        M.variant_rows(run) if variants else [], dtype=object if not variants else None
    )
    var["config"], var["seed"] = sc.id, seed
    bl = pd.DataFrame(run.batch_log)
    bl["config"], bl["seed"], bl["S"] = sc.id, seed, run.S
    bl["gen_counts"] = json.dumps(run.gen_counts)
    bl["certainties"] = json.dumps(certainties(run))
    bl["t_sim_s"], bl["t_total_s"] = t_sim, time.perf_counter() - t0
    p["pairs"].parent.mkdir(parents=True, exist_ok=True)
    for key, frame in (("variants", var), ("batches", bl), ("pairs", df)):  # pairs ghi sau cùng
        tmp = p[key].with_suffix(".tmp")
        frame.to_parquet(tmp, index=False, compression="zstd")
        ben_vung(tmp, p[key])


def run_one(sc, seed: int, results: Path, methods: list[str] = M3.METHODS3) -> None:
    if all(x.exists() for x in paths(results, sc, seed).values()):
        return
    t0 = time.perf_counter()
    run = simulate(sc, seed)
    write(run, sc, seed, results, methods, t0, time.perf_counter() - t0)


def task(args) -> tuple[str, int, float, str]:
    sc, seed, results = args[:3]
    methods = args[3] if len(args) > 3 else M3.METHODS3
    t = time.perf_counter()
    try:
        run_one(sc, seed, Path(results), methods)
    except Exception:  # noqa: BLE001 - ghi lỗi của một lần chạy, các lần khác vẫn chạy tiếp
        return sc.id, seed, time.perf_counter() - t, "LỖI: " + traceback.format_exc(limit=8)
    return sc.id, seed, time.perf_counter() - t, "xong"
