"""Độ đo theo seed của v3, tính CHỈ từ file đã ghi. Định nghĩa của v2 (`rgx.metrics.one`) giữ nguyên; các số thêm
(mô tả) khai báo ở plan_v3.md.

Ghi `metrics_seed.parquet` (mỗi cấu hình, seed, phạm vi, phương pháp), `cum.parquet` (vi phạm nhất quán theo cụm) và
`thanh_vien.parquet` (từng báo cáo thành viên nhóm, cho cải tiến C).
"""

from __future__ import annotations

import json
import multiprocessing as mp
from pathlib import Path

import pandas as pd
from rgx import metrics as M2
from rgx.scenario import EPS

from rgx3 import methods3, tlc3

THETA = 0.01  # θ_r = λ · max(τ, 1%) với τ = 1%
MAIN_IDS = ("new_value_k1000_p0.3_q0.5_DWseed", "unit_k1000_p0.3_q0.5_DWseed")


def extras(g: pd.DataFrame, method: str) -> dict:
    mode, dev = g["mode"].to_numpy(), g.dev.to_numpy(dtype=float)
    wa = mode == "warn_auto"
    lam = methods3.LAMBDAS.get(method)
    return {
        "clean_wrong_all": float(((mode == "clean") & M2.gt(dev, EPS)).mean()),
        "warnauto_rate": float(wa.mean()),
        "n_warnauto": int(wa.sum()),
        "n_warnauto_over": int((wa & M2.gt(dev, lam * THETA)).sum()) if lam else 0,
    }


def batch_info(path: Path, tlc: bool) -> dict:
    bl = pd.read_parquet(path.with_name(path.name.replace(".pairs.", ".batches.")))
    if tlc:
        opened = bl.drop_duplicates("mau").incidents.tolist()
        return {"n_reflag": int(bl.n_reflag.sum()), "certainties": json.dumps(opened)}
    gen = json.loads(bl.gen_counts.iloc[0])
    return {
        "n_reflag": int(bl.n_reflag.sum()),
        "certainties": bl.certainties.iloc[0],
        "new_faults": gen.get("new_faults"),
        "sneaky": gen.get("sneaky"),
    }


def per_file(path: Path) -> tuple[list[dict], list[dict], list[dict]]:
    g = pd.read_parquet(path)
    first = g.iloc[0]
    cfg = str(first.config)
    tlc = cfg.startswith("tlc_")
    info = batch_info(path, tlc)
    rows, clusters, members = [], [], []
    member_ids = {m for ms in methods3.groups_of().values() for m in ms}
    for method, x in g.groupby("method", sort=False):
        base = {"config": cfg, "seed": int(first.seed), "method": method}
        scopes = {"all": x}
        if tlc:
            fault = cfg.removeprefix("tlc_").removesuffix("_reflag")
            targets = (
                [tlc3.AFFECTED[fault]] if fault in tlc3.AFFECTED else ["gia_moi_dam", "ti_le_the"]
            )
            for rid in targets:
                name = "affected" if fault in tlc3.AFFECTED else f"report:{rid}"
                scopes[name] = x[x.report_id == rid]
        for scope, part in scopes.items():
            rows.append(
                base
                | {"scope": scope, "S": int(first.S), "D": int(first.D)}
                | M2.one(part, with_consistency=not tlc)
                | extras(part, method)
                | info
            )
        if not tlc:
            c = M2.consistency(x)
            for name, v in c.groupby("cluster"):
                clusters.append(
                    base
                    | {
                        "cluster": name,
                        "viol": float(v.violated.mean()),
                        "n_viol": int(v.violated.sum()),
                        "n": len(v),
                    }
                )
            if method in ("rg", methods3.GROUP_METHOD):
                for rid, v in x[x.report_id.isin(member_ids)].groupby("report_id"):
                    one = M2.one(v, with_consistency=False)
                    members.append(
                        base
                        | {"report_id": rid}
                        | {
                            k: one[k]
                            for k in (
                                "stale",
                                "err_mean",
                                "fi_rate",
                                "wrong_rate",
                                "wrong_unlabeled_rate",
                            )
                        }
                    )
    M2._rows.cache_clear()
    return rows, clusters, members


def build(results: Path, jobs: int, log=print) -> None:
    files = sorted(Path(results).glob("runs/*/seed=*.pairs.parquet"))
    log(f"độ đo: {len(files)} file")
    rows, clusters, members = [], [], []
    with mp.get_context("spawn").Pool(jobs, maxtasksperchild=60) as p:
        for a, b, c in p.imap_unordered(per_file, files):
            rows += a
            clusters += b
            members += c
    for name, data, keys in (
        ("metrics_seed", rows, ["config", "seed", "scope", "method"]),
        ("cum", clusters, ["config", "seed", "method", "cluster"]),
        ("thanh_vien", members, ["config", "seed", "method", "report_id"]),
    ):
        df = pd.DataFrame(data).sort_values(keys).reset_index(drop=True)
        df.to_parquet(Path(results) / f"{name}.parquet", index=False)
    log("độ đo: xong")
