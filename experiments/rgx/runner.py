"""Chạy một (cấu hình, seed) → `results/runs/<cấu hình>/seed=<s>.{pairs,variants,batches}.parquet`."""

from __future__ import annotations

import json
import os
import time
import traceback
from pathlib import Path

import pandas as pd

from rgx import methods as M
from rgx.record import simulate
from rgx.scenario import Scen


def paths(results: Path, sc: Scen, seed: int) -> dict[str, Path]:
    d = Path(results) / "runs" / sc.id
    return {k: d / f"seed={seed}.{k}.parquet" for k in ("pairs", "variants", "batches")}


def ben_vung(tmp: Path, dich: Path) -> None:
    """Đổi tên sau khi dữ liệu đã nằm trên đĩa, để tắt máy đột ngột không để lại file rỗng mang tên file đã xong."""
    with open(tmp, "rb") as f:
        os.fsync(f.fileno())
    tmp.rename(dich)


def run_one(sc: Scen, seed: int, results: Path) -> Path:
    p = paths(results, sc, seed)
    if all(x.exists() for x in p.values()):
        return p["pairs"]
    t = time.perf_counter()
    run = simulate(sc, seed)
    t_sim = time.perf_counter() - t
    df = pd.DataFrame(M.pairs(run))
    for k, v in (("config", sc.id), ("seed", seed), ("S", run.S), ("D", run.D), ("W", run.W)):
        df[k] = v
    var = pd.DataFrame(M.variant_rows(run))
    var["config"], var["seed"] = sc.id, seed
    bl = pd.DataFrame(run.batch_log)
    bl["config"], bl["seed"], bl["S"] = sc.id, seed, run.S
    bl["gen_counts"] = json.dumps(run.gen_counts)
    bl["t_sim_s"], bl["t_total_s"] = t_sim, time.perf_counter() - t
    p["pairs"].parent.mkdir(parents=True, exist_ok=True)
    # pairs ghi SAU CÙNG: có nó nghĩa là lần chạy đủ file.
    for key, frame in (("variants", var), ("batches", bl), ("pairs", df)):
        tmp = p[key].with_suffix(".tmp")
        frame.to_parquet(tmp, index=False, compression="zstd")
        ben_vung(tmp, p[key])
    return p["pairs"]


def task(args) -> tuple[str, int, float, str]:
    sc, seed, results = args
    t = time.perf_counter()
    try:
        run_one(sc, seed, Path(results))
    except Exception:  # noqa: BLE001 - ghi lỗi của một lần chạy, các lần khác vẫn chạy tiếp
        return sc.id, seed, time.perf_counter() - t, "LỖI: " + traceback.format_exc(limit=6)
    return sc.id, seed, time.perf_counter() - t, "xong"
