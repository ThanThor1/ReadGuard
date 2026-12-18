"""Phân tích bổ sung ngoài kế hoạch (2026-12-18). Không sửa kết quả cũ, không sửa kế hoạch, không đổi `decide_core`.

    python experiments/bo_sung.py chay --jobs 3     # Việc 2, 3: mô phỏng mới → results_bosung/runs/
    python experiments/bo_sung.py do                # độ đo theo seed của các lần chạy mới → results_bosung/
    python experiments/bo_sung.py bao_cao           # Việc 1–5 → BO_SUNG.md

Việc 1, 4, 5 chỉ đọc Parquet của thí nghiệm chính (`results/runs/`, seed 0–29). Việc 4 ("CLEAN theo cột") đã có sẵn
trong thí nghiệm chính: phương pháp `rg_cell` gọi `decide_core` với `clean_view="cell"` (khung nhìn `v_cell` của
`rgx/record.py`), nên không cần chạy lại.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from dataclasses import replace
from pathlib import Path

EXP = Path(__file__).resolve().parent
sys.path.insert(0, str(EXP))

from rgx.scenario import MAIN  # noqa: E402

OUT = EXP / "results_bosung"
SEEDS = list(range(30))
# Việc 2: các dòng của Bảng 4.17, phần dư tính bằng chính bộ phát hiện.
DETECTORS = [(1.0, 1.0), (1.0, 0.75), (0.9, 1.0), (0.75, 1.0), (0.5, 1.0)]


def viec2_configs():
    return [
        replace(MAIN[t], recall=r, precision=p, residual="self")
        for t in ("new_value", "unit")
        for r, p in DETECTORS
    ]


def viec3_configs():
    return [replace(MAIN["null"], null_mode="zero")]


def chay(jobs: int) -> None:
    import run_all

    OUT.mkdir(exist_ok=True)
    logf = OUT / "chay.log"
    configs = viec2_configs() + viec3_configs()
    t = time.time()
    with open(logf, "a", encoding="utf-8") as f:
        f.write(
            f"{time.strftime('%Y-%m-%d %H:%M')} bắt đầu, {len(configs)} cấu hình × {len(SEEDS)} seed\n"
        )
    run_all.simulate_all(configs, SEEDS, OUT, jobs, logf)
    with open(logf, "a", encoding="utf-8") as f:
        f.write(
            f"{time.strftime('%Y-%m-%d %H:%M')} xong mô phỏng sau {(time.time() - t) / 60:.1f} phút\n"
        )


def do(jobs: int) -> None:
    import pandas as pd
    import run_all
    from rgx import metrics

    files = sorted((OUT / "runs").glob("*/seed=*.pairs.parquet"))
    rows = [r for rs in run_all.pool(metrics.per_seed_file, files, jobs, per_child=100) for r in rs]
    pd.DataFrame(rows).to_parquet(OUT / "metrics_seed.parquet", index=False)
    print(len(files), "file,", len(rows), "dòng")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("viec", choices=["chay", "do", "bao_cao"])
    ap.add_argument("--jobs", type=int, default=3)
    a = ap.parse_args()
    os.environ.setdefault("CG_DUCKDB_THREADS", "2")
    if a.viec == "chay":
        chay(a.jobs)
    elif a.viec == "do":
        do(a.jobs)
    else:
        import bo_sung_bao_cao

        if not (OUT / "bo_sung_seed.parquet").exists():
            bo_sung_bao_cao.tinh(a.jobs)
        bo_sung_bao_cao.build()


if __name__ == "__main__":
    main()
