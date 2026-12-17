"""Thời gian phát hiện mỗi lô: cùng luật SQL chạy thẳng trên DuckDB (SqlDetector) so với chạy bằng Great Expectations
(GXDetector) (SPEC §7.5), đo riêng cho khóa luận.

Chạy lần lượt (một tiến trình, không song song với lần chạy nào khác) cùng cấu hình và cùng seed với hai bộ phát hiện,
lỗi đổi đơn vị × 1000 và × 2, SF 0,1; ghi thời gian bước phát hiện (`detect` của `ReadGuard.ingest`) và cả bước
nhận lô của từng lô ≥ 1 vào `thoi_gian_phat_hien.csv`. Không dùng số thời gian của các lần chạy chính, vì chúng chạy
song song và ở các thời điểm khác nhau.
"""

from __future__ import annotations

import time
from pathlib import Path

import pandas as pd

from bench.run import simulate_batch
from bench.sim import Simulation
from bench.thuc_nghiem.kich_ban import BY_ID, cau_hinh

CAP = [
    ("tn3b_luat", "sql", "× 1000"),
    ("tn3b_gx", "gx", "× 1000"),
    ("tn3b_luat_x2", "sql", "× 2"),
    ("tn3b_gx_x2", "gx", "× 2"),
]


def do(out: Path, seeds=range(5), log=print) -> Path:
    rows = []
    for seed in seeds:
        for nhanh, kind, he_so in CAP:
            cfg = cau_hinh(BY_ID[nhanh], seed)
            with Simulation(cfg, seed) as sim:
                for B in range(cfg.n_batches + 1):
                    t = time.perf_counter()
                    st = simulate_batch(sim, B)
                    tong = time.perf_counter() - t
                    if B >= 1:
                        rows.append(
                            {
                                "seed": seed,
                                "bo_phat_hien": kind,
                                "he_so": he_so,
                                "batch": B,
                                "detect_s": float(st.timing["detect"]),
                                "nhan_lo_s": tong,
                            }
                        )
            log(f"thời gian: seed {seed}, {nhanh} xong")
    out.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(out, index=False)
    return out
