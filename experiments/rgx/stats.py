"""Thống kê: KTC bootstrap trên seed, Wilcoxon dấu hạng chính xác, hiệu chỉnh Holm (PLAN.md mục 3)."""

from __future__ import annotations

import numpy as np

N_BOOT = 10_000
BOOT_SEED = 20261130


def mean_ci(x, n_boot: int = N_BOOT) -> tuple[float, float, float]:
    """(trung bình, cận dưới, cận trên) KTC 95% bootstrap phân vị; bỏ NaN ("không áp dụng")."""
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    if len(x) == 0:
        return (np.nan, np.nan, np.nan)
    rng = np.random.Generator(np.random.PCG64(BOOT_SEED))
    means = x[rng.integers(0, len(x), size=(n_boot, len(x)))].mean(axis=1)
    lo, hi = np.quantile(means, [0.025, 0.975])
    return (float(x.mean()), float(lo), float(hi))


def wilcoxon_exact(diff) -> float:
    """p hai phía của kiểm định dấu hạng Wilcoxon, phân phối chính xác có điều kiện trên hạng (xử lý đúng cả hạng
    trùng: hạng trung bình nhân 2 thành số nguyên rồi quy hoạch động). Bỏ hiệu bằng 0. Mọi hiệu bằng 0 → 1."""
    d = np.asarray(diff, dtype=float)
    d = d[~np.isnan(d)]
    d = d[np.abs(d) > 1e-12]
    n = len(d)
    if n == 0:
        return 1.0
    a = np.round(np.abs(d), 12)
    order = np.argsort(a, kind="stable")
    ranks = np.empty(n)
    i = 0
    while i < n:
        j = i
        while j + 1 < n and a[order[j + 1]] == a[order[i]]:
            j += 1
        ranks[order[i : j + 1]] = (i + j) / 2 + 1
        i = j + 1
    r2 = np.rint(ranks * 2).astype(int)
    dist = np.zeros(r2.sum() + 1)
    dist[0] = 1.0
    for r in r2:
        new = dist * 0.5
        new[r:] += dist[: len(dist) - r] * 0.5
        dist = new
    w = int(r2[d > 0].sum())
    return float(min(1.0, 2 * min(dist[: w + 1].sum(), dist[w:].sum())))


def holm(p: list[float]) -> list[float]:
    """p hiệu chỉnh Holm–Bonferroni, cùng thứ tự với đầu vào."""
    p = np.asarray(p, dtype=float)
    order = np.argsort(p, kind="stable")
    adj = np.empty(len(p))
    run = 0.0
    for k, i in enumerate(order):
        run = max(run, (len(p) - k) * p[i])
        adj[i] = min(1.0, run)
    return adj.tolist()
