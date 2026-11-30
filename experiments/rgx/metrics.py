"""Độ đo theo seed (PLAN.md mục 3), tính CHỈ từ file `pairs.parquet` đã ghi."""

from __future__ import annotations

import functools
import json
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from rgx.scenario import EPS, EXP

TOL = 1e-9
INTERVENE = ["clean", "pin", "hold", "drop"]


def gt(x, t: float):
    return x > t + TOL * max(1.0, t)


def clusters() -> dict:
    return yaml.safe_load((EXP / "clusters.yaml").read_text(encoding="utf-8"))


@functools.lru_cache(maxsize=200_000)
def _rows(js: str):
    return json.loads(js)


def _scalar(js: str) -> float:
    r = _rows(js)
    v = next(iter(r[0].values())) if r else None
    return 0.0 if v is None else float(v)


def _group_sum(js: str) -> float:
    return float(sum(r["v"] or 0.0 for r in _rows(js)))


def _off(a: float, b: float) -> bool:
    return abs(a - b) > EPS * max(abs(b), 1e-12) and abs(a - b) > 1e-6


def check_constraint(c: dict, val: dict[str, str]) -> bool:
    """Ràng buộc đối chiếu `c` có bị vi phạm trên các số đang hiển thị `val` (báo cáo → JSON) không."""
    if c["type"] == "sum":
        return _off(_group_sum(val[c["parts"]]), _scalar(val[c["total"]]))
    if c["type"] == "diff":
        return _off(_scalar(val[c["a"]]) - _scalar(val[c["b"]]), _scalar(val[c["value"]]))
    den = _scalar(val[c["den"]])
    if den == 0:
        return False
    return _off(_scalar(val[c["num"]]) / den, _scalar(val[c["value"]]))


def consistency(g: pd.DataFrame, column: str = "shown") -> pd.DataFrame:
    """Một dòng cho mỗi (cụm, lô): có ràng buộc nào của cụm bị vi phạm không. `g`: pairs của MỘT phương pháp."""
    cl = clusters()
    need = {v for cs in cl.values() for c in cs for k, v in c.items() if k != "type"}
    if not need <= set(g.report_id.unique()):
        return pd.DataFrame(columns=["cluster", "batch", "violated"])
    sub = g[g.report_id.isin(need)]
    out = []
    for b, x in sub.groupby("batch"):
        val = dict(zip(x.report_id, x[column], strict=True))
        for name, cs in cl.items():
            out.append(
                {"cluster": name, "batch": b, "violated": any(check_constraint(c, val) for c in cs)}
            )
    return pd.DataFrame(out)


def _ratio(num: float, den: float) -> float:
    return float(num / den) if den else np.nan


def one(g: pd.DataFrame, with_consistency: bool = True) -> dict[str, float]:
    """Mọi độ đo của một (cấu hình, seed, phương pháp)."""
    mode = g["mode"].to_numpy()
    dev = g.dev.to_numpy(dtype=float)
    wrong = gt(dev, EPS)
    age = (g.batch - g.read_batch).to_numpy(dtype=float)
    held = np.isin(mode, ["pin", "hold"])
    inter = np.isin(mode, INTERVENE)
    ok = ~gt(g.dev_current.to_numpy(dtype=float), EPS)
    grp = g.grp.to_numpy()
    out = {
        "n_pairs": len(g),
        "stale": age.mean(),
        "held_rate": held.mean(),
        "err_mean": dev.mean(),
        "err_p95": float(np.quantile(dev, 0.95)),
        "err_unc_p50": float(np.quantile(g.dev_unc, 0.5)),
        "err_unc_p95": float(np.quantile(g.dev_unc, 0.95)),
        "wrong_rate": wrong.mean(),
        "wrong_unlabeled_rate": (wrong & ~g.labeled.to_numpy(dtype=bool)).mean(),
        "clean_rate": (mode == "clean").mean(),
        "pin_rate": (mode == "pin").mean(),
        "pass_rate": (mode == "pass").mean(),
        "intervene_rate": inter.mean(),
        "fi_rate": _ratio((inter & ok).sum(), ok.sum()),
        "proc_ms": 1000 * g.proc_s.mean(),
    }
    for x in "abc":
        m = grp == x
        out[f"n_{x}"] = int(m.sum())
        out[f"fi_{x}"] = _ratio((inter & ok & m).sum(), (ok & m).sum())
        out[f"stale_{x}"] = age[m].mean() if m.any() else np.nan
        out[f"err_{x}"] = dev[m].mean() if m.any() else np.nan
        out[f"wrong_{x}"] = wrong[m].mean() if m.any() else np.nan
        out[f"held_{x}"] = held[m].mean() if m.any() else np.nan
    isp = mode == "pass"
    tau = tau_of(g.method.iloc[0])
    out["n_pass"] = int(isp.sum())
    out["n_pass_viol"] = int((isp & gt(dev, tau)).sum())
    out["n_pass_wrong"] = int((isp & wrong).sum())
    out["pass_viol"] = _ratio(out["n_pass_viol"], out["n_pass"])
    cov = g.covered
    has = cov.notna().to_numpy()
    covered = np.array([bool(v) if v is not None and v == v else False for v in cov])
    for name, m in (("pass", isp & has), ("all", has)):
        out[f"n_range_{name}"] = int(m.sum())
        out[f"n_cov_{name}"] = int((covered & m).sum())
        out[f"cov_{name}"] = _ratio(out[f"n_cov_{name}"], out[f"n_range_{name}"])
    if with_consistency:
        c = consistency(g)
        out["consistency_viol"] = float(c.violated.mean()) if len(c) else np.nan
    return out


def tau_of(method: str) -> float:
    from rgx.methods import TAUS

    return TAUS.get(method, EPS)


def load_pairs(results: Path, config_id: str, seeds, columns=None) -> pd.DataFrame:
    d = Path(results) / "runs" / config_id
    return pd.concat(
        [pd.read_parquet(d / f"seed={s}.pairs.parquet", columns=columns) for s in seeds],
        ignore_index=True,
    )


def per_seed_file(path: Path) -> list[dict]:
    g = pd.read_parquet(path)
    rows = []
    for method, x in g.groupby("method", sort=False):
        first = x.iloc[0]
        rows.append(
            {
                "config": first.config,
                "seed": int(first.seed),
                "method": method,
                "S": int(first.S),
                "D": int(first.D),
                "W": int(first.W),
                **one(x),
            }
        )
    _rows.cache_clear()
    return rows
