"""Một lệnh chạy lại toàn bộ thực nghiệm bản 2.

    .venv-cg/bin/python experiments/run_all.py --profile quick   # 3 seed, SF 0,01, để kiểm tra nhanh
    .venv-cg/bin/python experiments/run_all.py --profile full    # 30 seed, SF 0,1 (E4 tới SF 1)

Bước: tiên quyết NULL → mô phỏng mọi cấu hình (bỏ qua lần đã có) → chi phí E4 (tuần tự) → độ đo theo seed →
bảng (`results/tables/`) → hình (`figures/`). Kết quả của quick nằm riêng ở `results_quick/`.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

EXP = Path(__file__).resolve().parent
ROOT = EXP.parent
sys.path[:0] = [str(EXP), str(ROOT)]
# Đường dẫn cache phải tuyệt đối: một đường tương đối tạo ra thư mục `bench/` lạ che gói `bench` thật.
os.environ["CG_CACHE_DIR"] = str(
    Path(os.environ.get("CG_CACHE_DIR") or ROOT / "bench" / "cache").resolve()
)

import pandas as pd  # noqa: E402
from rgx import figures, metrics, plan, runner, tables  # noqa: E402
from rgx.scenario import MAIN  # noqa: E402


def log(msg: str, f: Path) -> None:
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    with open(f, "a", encoding="utf-8") as h:
        h.write(line + "\n")


def pool(fn, items, jobs, per_child=20):
    if jobs <= 1:
        yield from map(fn, items)
        return
    with mp.get_context("spawn").Pool(jobs, maxtasksperchild=per_child) as p:
        yield from p.imap_unordered(fn, items)


def simulate_all(configs, seeds, results: Path, jobs: int, logf: Path) -> None:
    todo = [
        (sc, s, str(results))
        for sc in configs
        for s in seeds
        if not all(p.exists() for p in runner.paths(results, sc, s).values())
    ]
    log(f"mô phỏng: {len(configs)} cấu hình × {len(seeds)} seed, còn {len(todo)} lần chạy", logf)
    bad, t0 = [], time.perf_counter()
    for i, (cid, seed, _sec, msg) in enumerate(pool(runner.task, todo, jobs), 1):
        if msg != "xong":
            bad.append((cid, seed, msg))
            log(f"{cid} seed={seed}: {msg}", logf)
        if i % 50 == 0 or i == len(todo):
            el = time.perf_counter() - t0
            log(
                f"  {i}/{len(todo)}, đã {el / 60:.1f} phút, còn khoảng {el / i * (len(todo) - i) / 60:.0f} phút",
                logf,
            )
    if bad:
        sys.exit(f"{len(bad)} lần chạy lỗi; xem {logf}")


def precheck(sf: float, results: Path, jobs: int, logf: Path) -> None:
    """Tiên quyết của lỗi NULL (PLAN.md mục 2), trên seed ngoài dải của thí nghiệm chính."""
    sc = replace(MAIN["null"], sf=sf)
    sub = results / "precheck"
    simulate_all([sc], plan.SEEDS_PRECHECK, sub, jobs, logf)
    g = metrics.load_pairs(sub, sc.id, plan.SEEDS_PRECHECK)
    g = g[(g.method == "warn") & (g.grp != "a")]
    rows = []
    for seed, x in g.groupby("seed"):
        worst = x.groupby("report_id").dev.max()
        rows.append(
            {
                "seed": int(seed),
                "doc_discount": len(worst),
                "lech_qua_eps": int(metrics.gt(worst, 0.01).sum()),
            }
        )
    out = pd.DataFrame(rows)
    out["ti_le"] = out.lech_qua_eps / out.doc_discount
    out.to_csv(results / "precheck_null.csv", index=False)
    ok = bool((out.ti_le >= 1 / 3).all())
    log(f"tiên quyết NULL: {out.to_dict('records')} → {'ĐẠT' if ok else 'KHÔNG ĐẠT'}", logf)
    if not ok and sf >= 0.1:
        sys.exit("Tiên quyết NULL không đạt: dừng (PLAN.md mục 2).")


def metrics_all(results: Path, jobs: int, logf: Path) -> None:
    files = sorted(results.glob("runs/*/seed=*.pairs.parquet"))
    log(f"độ đo: {len(files)} file", logf)
    rows = []
    for r in pool(metrics.per_seed_file, files, jobs, per_child=100):
        rows.extend(r)
    df = pd.DataFrame(rows).sort_values(["config", "seed", "method"])
    df.to_parquet(results / "metrics_seed.parquet", index=False)


def cost_all(profile: str, results: Path, logf: Path) -> None:
    sfs = [0.01] if profile == "quick" else [0.1, 0.5, 1.0]
    counts = [10, 40, 100]
    seeds = [0] if profile == "quick" else [0, 1, 2]
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(EXP), str(ROOT)])}
    for sf in sfs:
        for n in counts:
            for s in seeds:
                t = time.perf_counter()
                cmd = [
                    sys.executable,
                    "-m",
                    "rgx.cost",
                    "--sf",
                    str(sf),
                    "--reports",
                    str(n),
                    "--seed",
                    str(s),
                    "--out",
                    str((results / "cost").resolve()),
                ]
                r = subprocess.run(cmd, env=env, cwd=ROOT, capture_output=True, text=True)
                msg = "xong" if r.returncode == 0 else "LỖI " + r.stderr[-1500:]
                log(
                    f"E4 sf={sf:g} báo cáo={n} seed={s}: {msg} ({time.perf_counter() - t:.0f} s)",
                    logf,
                )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=["quick", "full"], required=True)
    ap.add_argument("--jobs", type=int, default=5)
    ap.add_argument(
        "--only", default="", help="chỉ chạy các bước: precheck,sim,cost,tlc,metrics,tables,figures"
    )
    ap.add_argument(
        "--out",
        default="",
        help="thư mục kết quả khác (chạy lại để kiểm tái lập, không đè results/)",
    )
    a = ap.parse_args()
    quick = a.profile == "quick"
    results = Path(a.out).resolve() if a.out else EXP / ("results_quick" if quick else "results")
    figs = (results / "figures") if (quick or a.out) else EXP / "figures"
    results.mkdir(exist_ok=True)
    logf = results / "run_all.log"
    steps = (
        a.only.split(",")
        if a.only
        else ["precheck", "sim", "cost", "tlc", "metrics", "tables", "figures"]
    )
    seeds = plan.SEEDS_QUICK if quick else plan.SEEDS_FULL
    os.environ.setdefault("CG_DUCKDB_THREADS", "2")
    sf = 0.01 if quick else 0.1
    commit = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True
    ).stdout.strip()
    (results / "meta.json").write_text(
        json.dumps(
            {
                "profile": a.profile,
                "commit": commit,
                "seeds": len(seeds),
                "sf": sf,
                "started": time.strftime("%Y-%m-%d %H:%M"),
            }
        ),
        encoding="utf-8",
    )
    t = time.perf_counter()
    if "precheck" in steps:
        precheck(sf, results, a.jobs, logf)
    if "sim" in steps:
        configs = [replace(c, sf=sf) for c in plan.all_configs()]
        simulate_all(configs, seeds, results, a.jobs, logf)
    if "cost" in steps:
        os.environ.pop("CG_DUCKDB_THREADS", None)  # E4 chạy tuần tự, DuckDB dùng mọi lõi
        cost_all(a.profile, results, logf)
        os.environ["CG_DUCKDB_THREADS"] = "2"
    if "tlc" in steps and not quick:  # E9 (P2): dữ liệu thật, chỉ ở profile full
        from rgx import tlc

        tlc.run_all(results, lambda m: log(m, logf))
    if "metrics" in steps:
        metrics_all(results, a.jobs, logf)
    if "tables" in steps:
        tables.build(results, sf, seeds)
    if "figures" in steps:
        figures.build(results, figs, sf)
    log(f"xong sau {(time.perf_counter() - t) / 60:.1f} phút", logf)


if __name__ == "__main__":
    main()
