"""Chạy một (nhánh, seed) của thực nghiệm: như `bench.overview.run_one`, cộng hai thứ của kế hoạch mới.

1. `RunRecorder(drop_all=True)`: khi có sự cố mở, chạy v_drop cho mọi báo cáo đọc bảng giám sát (đối chứng "loại khi
   ghi" cần số của cả báo cáo không đọc cột lỗi).
2. `doi.parquet`: theo lô B, số dòng (khóa) thay đổi kể từ lô S, để tính tỉ lệ dòng bị bỏ/hoàn tác (mục 2).

Logic quyết định của ReadGuard không đổi: lần chạy chỉ ghi kết quả báo cáo, quyết định dựng lại ở `do_luong.py`.
"""

from __future__ import annotations

import time
from pathlib import Path

import pandas as pd

from bench.config import config_reports
from bench.run import RunRecorder, is_done, run_dir, simulate_batch
from bench.sim import Simulation, stream_cache_dir
from bench.thuc_nghiem.kich_ban import BY_ID, cau_hinh
from readguard import schema as S


def chay_mot(nhanh_id: str, seed: int, runs: Path, sf: float | None = None) -> Path:
    """Một lần chạy → runs/<nhánh>/seed=<s>/ (bỏ qua nếu đã đủ file). `sf` chỉ để chạy thử nhanh."""
    cfg = cau_hinh(BY_ID[nhanh_id], seed)
    if sf is not None:
        cfg.sf = sf
    out = run_dir(runs, cfg.id, seed)
    if is_done(out) and (out / "doi.parquet").exists():
        return out
    started = time.perf_counter()
    T = S.MONITORED_TABLE
    log = S.log_table("dirty", T)
    keys = ", ".join(S.KEYS[T])
    s0 = cfg.drift.start_batch
    doi = []
    with Simulation(cfg, seed, stream_cache=stream_cache_dir(cfg, seed)) as sim:
        rec = RunRecorder(sim, config_reports(cfg), started, drop_all=True)
        for B in range(cfg.n_batches + 1):
            st = simulate_batch(sim, B)
            rec.record_batch(B, st)
            rec.run_reports(B, st)
            n = 0
            if B >= s0:
                n = sim.con.execute(
                    f"SELECT COUNT(*) FROM (SELECT DISTINCT {keys} FROM {log} "
                    f"WHERE _batch_id BETWEEN {s0} AND {B})"
                ).fetchone()[0]
            doi.append({"batch": B, "n_doi_tu_S": int(n)})
        path = rec.write(out, stream_cache_dir(cfg, seed))
    pd.DataFrame(doi).to_parquet(path / "doi.parquet", index=False)
    return path


def _task(args) -> tuple[str, int, float, str]:
    nhanh_id, seed, runs, sf = args
    t = time.perf_counter()
    try:
        chay_mot(nhanh_id, seed, Path(runs), sf)
    except Exception as e:  # noqa: BLE001 - ghi lỗi của một lần chạy, các lần khác vẫn chạy tiếp
        return nhanh_id, seed, time.perf_counter() - t, f"LỖI: {type(e).__name__}: {e}"
    return nhanh_id, seed, time.perf_counter() - t, "xong"
