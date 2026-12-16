"""Chạy thực nghiệm v3 (plan_v3.md). Lần mô phỏng đã xong được bỏ qua, nên chạy lại là chạy tiếp.

.venv-cg/bin/python experiments/run_v3.py regress     # kiểm tra hồi quy; không khớp thì dừng
.venv-cg/bin/python experiments/run_v3.py sim         # A → B → D → D phụ → E
.venv-cg/bin/python experiments/run_v3.py metrics     # độ đo theo seed
"""

from __future__ import annotations

import argparse
import multiprocessing as mp
import os
import sys
import time
from pathlib import Path

EXP = Path(__file__).resolve().parent
ROOT = EXP.parent
sys.path[:0] = [str(EXP), str(ROOT)]
os.environ["CG_CACHE_DIR"] = str(
    Path(os.environ.get("CG_CACHE_DIR") or ROOT / "bench" / "cache").resolve()
)

import pandas as pd  # noqa: E402
from rgx import methods as M  # noqa: E402
from rgx.runner import paths  # noqa: E402
from rgx3 import runner3, scen3, tlc3  # noqa: E402

RESULTS = EXP / "results_v3"
V2 = EXP / "results"
LOG = RESULTS / "run_v3.log"
TIMING = RESULTS / "thoi_gian.csv"
TOL = 1e-9
PHASES: set[str] | None = None  # None = mọi phần


def log(msg: str) -> None:
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as h:
        h.write(line + "\n")


def pool(fn, items, jobs, per_child=20):
    if jobs <= 1:
        yield from map(fn, items)
        return
    with mp.get_context("spawn").Pool(jobs, maxtasksperchild=per_child) as p:
        yield from p.imap_unordered(fn, items)


def run_tasks(phase: str, fn, todo: list, jobs: int, per_child: int = 20) -> None:
    log(f"[{phase}] còn {len(todo)} việc")
    bad, t0 = [], time.perf_counter()
    for i, (cid, x, _sec, msg) in enumerate(pool(fn, todo, jobs, per_child), 1):
        if msg != "xong":
            bad.append(cid)
            log(f"{cid} {x}: {msg}")
        if i % 50 == 0 or i == len(todo):
            el = time.perf_counter() - t0
            log(
                f"[{phase}] {i}/{len(todo)}, đã {el / 60:.1f} phút, còn khoảng "
                f"{el / i * (len(todo) - i) / 60:.0f} phút"
            )
    if todo:
        new = not TIMING.exists()
        with open(TIMING, "a", encoding="utf-8") as h:
            if new:
                h.write("phan,so_viec,giay,jobs,bat_dau\n")
            h.write(
                f"{phase},{len(todo)},{time.perf_counter() - t0:.0f},{jobs},"
                f"{time.strftime('%H:%M', time.localtime(time.time() - (time.perf_counter() - t0)))}\n"
            )
    if bad:
        sys.exit(f"[{phase}] {len(bad)} việc lỗi; xem {LOG}")


def todo_sim(configs, seeds, results: Path) -> list:
    return [
        (sc, s, str(results))
        for sc in configs
        for s in seeds
        if not all(p.exists() for p in runner3.paths(results, sc, s).values())
    ]


def compare(a: pd.DataFrame, b: pd.DataFrame, skip=("proc_s",)) -> tuple[int, int, list[str]]:
    """(số ô so, số ô khác quá dung sai, mô tả vài ô khác). Cột chỉ có ở v3 (`note`) không so."""
    problems: list[str] = []
    if len(a) != len(b):
        return 0, abs(len(a) - len(b)), [f"số dòng khác: {len(a)} và {len(b)}"]
    cells = diff = 0
    for c in a.columns:
        if c in skip:
            continue
        if c not in b.columns:
            return cells, len(a), [f"thiếu cột {c}"]
        x, y = a[c].reset_index(drop=True), b[c].reset_index(drop=True)
        if pd.api.types.is_float_dtype(x):
            same = ((x - y).abs() <= TOL * y.abs().clip(lower=1.0)) | (x.isna() & y.isna())
        else:
            same = (x == y) | (x.isna() & y.isna())
        cells += len(x)
        n = int((~same.fillna(False).astype(bool)).sum())
        if n:
            diff += n
            problems.append(f"cột {c}: {n} ô khác")
    return cells, diff, problems


def regress(jobs: int) -> None:
    out = RESULTS / "regression"
    configs = [*scen3.MAIN3.values(), scen3.RAND3]
    run_tasks(
        "hoi_quy",
        runner3.task,
        [(*t, M.METHODS) for t in todo_sim(configs, scen3.SEEDS_REGRESSION, out)],
        jobs,
    )
    rows = []
    for sc in configs:
        for s in scen3.SEEDS_REGRESSION:
            for kind in ("pairs", "variants"):
                old = pd.read_parquet(paths(V2, sc, s)[kind])
                new = pd.read_parquet(paths(out, sc, s)[kind])
                cells, diff, problems = compare(old, new)
                rows.append(
                    {
                        "config": sc.id,
                        "seed": s,
                        "file": kind,
                        "dong": len(old),
                        "o_so": cells,
                        "o_khac": diff,
                        "mo_ta": "; ".join(problems),
                    }
                )
    df = pd.DataFrame(rows)
    df.to_csv(RESULTS / "hoi_quy.csv", index=False)
    log(
        f"hồi quy: {len(df)} file, {df.dong.sum()} dòng, {df.o_so.sum()} ô, {df.o_khac.sum()} ô khác"
    )
    if df.o_khac.sum():
        sys.exit("KIỂM TRA HỒI QUY KHÔNG ĐẠT: dừng (plan_v3.md mục 0).")


def sim(jobs: int) -> None:
    seeds = scen3.SEEDS
    done: set[str] = set()
    for phase, configs in (
        ("A", scen3.configs_a()),
        ("B", scen3.configs_b()),
        ("D", scen3.configs_d()),
        ("D_phu", scen3.configs_d_rules()),
    ):
        new = [c for c in configs if c.id not in done]
        done |= {c.id for c in new}
        if PHASES is None or phase in PHASES:
            run_tasks(phase, runner3.task, todo_sim(new, seeds, RESULTS), jobs)
    if PHASES is None or "E" in PHASES:
        sim_tlc(jobs)


def sim_tlc(jobs: int) -> None:
    tlc3.samples(RESULTS)  # dựng 5 file mẫu trước khi chạy song song
    none = [tlc3.TlcScen(tlc3.NONE, f) for f in (False, True)]
    run_tasks(
        "E_moc",
        tlc3.task,
        [
            ("none", sc, i, scen3.SEEDS, str(RESULTS))
            for sc in none
            for i in range(tlc3.N_SAMPLES)
            if not (RESULTS / "tlc" / f"{sc.id}_mau{i}.parquet").exists()
        ],
        min(jobs, 4),
        1,
    )
    for sc in none:
        tlc3.merge_none(sc, scen3.SEEDS, RESULTS)
    todo = [
        ("fault", sc, s, scen3.SEEDS, str(RESULTS))
        for s in scen3.SEEDS
        for fault in tlc3.FAULTS
        for sc in (tlc3.TlcScen(fault), tlc3.TlcScen(fault, True))
        if not all(p.exists() for p in runner3.paths(RESULTS, sc, s).values())
    ]
    run_tasks("E", tlc3.task, todo, min(jobs, 4), 4)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["regress", "sim", "metrics"])
    ap.add_argument("--jobs", type=int, default=5)
    ap.add_argument("--out", default="", help="thư mục kết quả khác (chạy lại để kiểm tái lập)")
    ap.add_argument("--phases", default="", help="chỉ chạy các phần của sim: A,B,D,D_phu,E")
    a = ap.parse_args()
    global RESULTS, LOG, TIMING, PHASES
    if a.out:
        RESULTS = Path(a.out).resolve()
        LOG, TIMING = RESULTS / "run_v3.log", RESULTS / "thoi_gian.csv"
    PHASES = set(a.phases.split(",")) if a.phases else None
    RESULTS.mkdir(exist_ok=True)
    os.environ.setdefault("CG_DUCKDB_THREADS", "2")
    if a.step == "regress":
        regress(a.jobs)
    elif a.step == "sim":
        if (
            not (RESULTS / "hoi_quy.csv").exists()
            or pd.read_csv(RESULTS / "hoi_quy.csv").o_khac.sum()
        ):
            sys.exit("Chưa có kiểm tra hồi quy đạt: chạy `run_v3.py regress` trước.")
        sim(a.jobs)
    else:
        from rgx3 import metrics3

        metrics3.build(RESULTS, a.jobs, log)


if __name__ == "__main__":
    main()
