"""Gộp các seed: trung bình kèm khoảng tin cậy 95% (t-Student) (SPEC §11.4).

`replay.py` tính chỉ số từng seed (metrics.csv); ở đây chỉ gộp. Không dùng scipy (không có trong §2): bảng giá
trị tới hạn t_{0.975, df} ghi sẵn.
"""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd

GROUP = ["strategy", "tau", "refresh_every", "batch_fp", "batch_fn", "hyp_set", "metric"]

_T975 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306,
         9: 2.262, 10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120,
         17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086, 21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064,
         25: 2.060, 26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042, 40: 2.021, 60: 2.000,
         120: 1.980}


def t975(df: int) -> float:
    if df <= 0:
        return math.nan
    if df in _T975:
        return _T975[df]
    for k in sorted(_T975):
        if k > df:
            return _T975[k]
    return 1.960


def aggregate(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for c in ("tau", "refresh_every", "batch_fp", "batch_fn"):
        df[c] = df[c].fillna(-1)
    df["hyp_set"] = df["hyp_set"].fillna("")
    g = df.groupby(GROUP, dropna=False)["value"]
    out = g.agg(mean="mean", std="std", n="count").reset_index()
    out["ci95"] = [
        t975(int(n) - 1) * s / math.sqrt(n) if n > 1 and not math.isnan(s) else math.nan
        for s, n in zip(out["std"], out["n"], strict=True)
    ]
    out["n_seeds"] = g.size().values
    return out


def summarize(cfg_dir: Path) -> Path:
    df = pd.read_csv(Path(cfg_dir) / "metrics.csv")
    out = Path(cfg_dir) / "metrics_summary.csv"
    aggregate(df).to_csv(out, index=False)
    return out
