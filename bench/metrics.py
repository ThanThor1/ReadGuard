"""Gộp các seed: trung bình kèm khoảng tin cậy 95% (t-Student) (SPEC §11.4).

`replay.py` tính chỉ số từng seed (metrics.csv); ở đây chỉ gộp. Không dùng scipy (không có trong §2): bảng giá
trị tới hạn t_{0.975, df} ghi sẵn.
"""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd

GROUP = [
    "strategy",
    "tau",
    "refresh_every",
    "batch_fp",
    "batch_fn",
    "hyp_set",
    "max_hold",
    "metric",
]

_T975 = {
    1: 12.706,
    2: 4.303,
    3: 3.182,
    4: 2.776,
    5: 2.571,
    6: 2.447,
    7: 2.365,
    8: 2.306,
    9: 2.262,
    10: 2.228,
    11: 2.201,
    12: 2.179,
    13: 2.160,
    14: 2.145,
    15: 2.131,
    16: 2.120,
    17: 2.110,
    18: 2.101,
    19: 2.093,
    20: 2.086,
    21: 2.080,
    22: 2.074,
    23: 2.069,
    24: 2.064,
    25: 2.060,
    26: 2.056,
    27: 2.052,
    28: 2.048,
    29: 2.045,
    30: 2.042,
    40: 2.021,
    60: 2.000,
    120: 1.980,
}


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
    if "max_hold" not in df.columns:  # metrics.csv của v1
        df["max_hold"] = -1
    for c in ("tau", "refresh_every", "batch_fp", "batch_fn", "max_hold"):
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


SEED_METRICS = ["err_mean", "err_mean_scalar", "staleness_mean", "unnecessary_holds"]
SEED_STRATS = ["gate_revert_event", "cb_branch"]
DEFAULT_PARAMS = {
    "tau": 0.0,
    "refresh_every": 1,
    "batch_fp": 0.0,
    "batch_fn": 0.0,
    "hyp_set": "default",
    "max_hold": -1,
}


def seeds_needed(runs: Path, lo: int = 5, hi: int = 20) -> dict:
    """Số seed cần để nửa độ rộng KTC 95% < 10% |chênh lệch gate_revert_event − cb_branch| (§12, C12d).

    n* = ceil(n × (nửa_độ_rộng / mục_tiêu)²) cho mỗi (cấu hình, chỉ số, chiến lược); chênh lệch bằng 0 thì bỏ qua
    chỉ số đó. Trả bảng chi tiết và n* lớn nhất, kẹp trong [lo, hi].
    """
    rows = []
    for d in sorted(p for p in Path(runs).iterdir() if (p / "metrics_summary.csv").exists()):
        df = pd.read_csv(d / "metrics_summary.csv")
        if "max_hold" not in df.columns:
            df["max_hold"] = -1
        sel = df
        for k, v in DEFAULT_PARAMS.items():
            sel = sel[sel[k] == v]
        for m in SEED_METRICS:
            vals = {}
            for s in SEED_STRATS:
                r = sel[(sel.metric == m) & (sel.strategy == s)]
                if not r.empty:
                    vals[s] = (
                        float(r.iloc[0]["mean"]),
                        float(r.iloc[0]["ci95"]),
                        int(r.iloc[0]["n"]),
                    )
            if len(vals) < 2:
                continue
            diff = abs(vals["gate_revert_event"][0] - vals["cb_branch"][0])
            target = 0.1 * diff
            for s, (mean, ci, n) in vals.items():
                if diff <= 1e-12 or math.isnan(mean):
                    need = None
                elif math.isnan(ci) or ci == 0:
                    need = n if math.isnan(ci) else 0
                else:
                    need = math.ceil(n * (ci / target) ** 2)
                rows.append(
                    {
                        "config": d.name,
                        "metric": m,
                        "strategy": s,
                        "mean": mean,
                        "ci95": ci,
                        "n": n,
                        "diff": diff,
                        "target": target,
                        "n_star": need,
                    }
                )
    needs = [r["n_star"] for r in rows if r["n_star"] is not None]
    raw = max(needs) if needs else lo
    return {"rows": rows, "n_star_raw": raw, "n_star": int(min(hi, max(lo, raw)))}


def print_seeds_needed(runs: Path) -> dict:
    import json

    res = seeds_needed(runs)
    print(
        f"{'cấu hình':38s} {'chỉ số':18s} {'chiến lược':12s} {'TB':>10s} {'±KTC':>9s} "
        f"{'n':>3s} {'|Δ|':>9s} {'n*':>6s}"
    )
    for r in res["rows"]:
        ns = "—" if r["n_star"] is None else str(r["n_star"])
        print(
            f"{r['config']:38s} {r['metric']:18s} {r['strategy']:12s} {r['mean']:10.4f} "
            f"{r['ci95']:9.4f} {r['n']:3d} {r['diff']:9.4f} {ns:>6s}"
        )
    print(
        f"n* lớn nhất (chưa kẹp) = {res['n_star_raw']}; n* chọn (kẹp trong [5, 20]) = {res['n_star']}"
    )
    (Path(runs) / "seeds_needed.json").write_text(
        json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return res
