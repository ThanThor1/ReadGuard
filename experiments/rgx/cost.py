"""E4, chi phí trên đúng đường chạy của SẢN PHẨM (`ReadGuard.ingest` + `ReadGuard.decide`), không dùng bộ đánh giá
offline. Mỗi (SF, số báo cáo, seed) chạy trong một tiến trình riêng để bộ nhớ đỉnh đo được từng cấu hình.

    python -m rgx.cost --sf 0.1 --reports 40 --seed 0 --out results/cost
"""

from __future__ import annotations

import argparse
import json
import os
import re
import resource
import tempfile
import time
from dataclasses import replace
from pathlib import Path

import bench  # noqa: F401 - cấu hình bench/readguard.yaml
from bench.config import config_reports
from bench.run import simulate_batch
from bench.sim import Simulation
from readguard.engines.duck import run_report
from rgx.gen import ExpGenerator
from rgx.runner import ben_vung
from rgx.scenario import MAIN, config

N_BATCHES_AFTER = 7  # lô S … S + 7: 5 lô lỗi, lô nguồn sửa, 2 lô sau
STATE_TABLES = [
    "dirty_cur_lineitem",
    "dirty_lastclean_lineitem",
    "dirty_replay_lineitem",
    "suspect_events",
]


def report_set(reports: list, n: int) -> list:
    """n báo cáo: ít hơn 44 thì lấy cách đều theo tên; nhiều hơn thì thêm bản sao đổi hằng số lọc (ngày, ngưỡng)."""
    base = sorted(reports, key=lambda r: r.id)
    if n <= len(base):
        step = len(base) / n
        return [base[int(i * step)] for i in range(n)]
    out = list(base)
    i = 0
    while len(out) < n:
        r = base[i % len(base)]
        v = i // len(base) + 1
        sql = r.sql
        sql = re.sub(r"DATE '(\d{4})-", lambda m, v=v: f"DATE '{int(m.group(1)) - v}-", sql)
        if sql == r.sql:  # không có hằng ngày: thêm một điều kiện lọc có tham số
            extra = f"l_quantity <= {50 - v}" if "lineitem" in sql else f"o_totalprice > {1000 * v}"
            if " WHERE " in sql:
                sql = sql.replace(" WHERE ", f" WHERE {extra} AND ", 1)
            elif " GROUP BY " in sql:
                sql = sql.replace(" GROUP BY ", f" WHERE {extra} GROUP BY ", 1)
            else:
                sql = f"{sql} WHERE {extra}"
        out.append(replace(r, id=f"{r.id}__v{v}", sql=sql))
        i += 1
    return out


def _parquet_bytes(con, table: str, d: str) -> tuple[int, int]:
    p = os.path.join(d, f"{table}.parquet")
    con.execute(f"COPY {table} TO '{p}' (FORMAT parquet)")
    return con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], os.path.getsize(p)


def measure(sf: float, n_reports: int, seed: int, out: Path) -> Path:
    target = out / f"sf{sf:g}_r{n_reports}_seed{seed}.json"
    if target.exists():
        return target
    sc = replace(MAIN["unit"], sf=sf, d=5, w=5)
    cfg = config(sc, seed)
    start = cfg.drift.start_batch
    cfg.n_batches = start + N_BATCHES_AFTER
    reports = [replace(r, threshold=0.01) for r in report_set(config_reports(cfg), n_reports)]
    batches = []
    with Simulation(cfg, seed) as sim:
        sim.gen = ExpGenerator(sim.con, cfg, seed, sim.info, sc.q)
        for b in range(cfg.n_batches + 1):
            st = simulate_batch(sim, b)
            if b < start:
                continue
            base = []
            for r in reports:
                t = time.perf_counter()
                run_report(sim.con, "v_full", r.sql, r.keys)
                base.append(time.perf_counter() - t)
            step2, per = [], []
            t0 = time.perf_counter()
            for r in reports:
                t = time.perf_counter()
                d = sim.gate.decide(b, st, [r])[r.id]
                # Số phải hiển thị cũng phải được tính: pass/full/warn chạy trên dữ liệu hiện tại, clean trên view sạch.
                sim.gate.shown(r, d)
                per.append(time.perf_counter() - t)
                step2.append(d.mode)
            batches.append(
                {
                    "batch": b,
                    "step1_s": st.timing["detect"] + st.timing["apply"],
                    "step2_s": time.perf_counter() - t0,
                    "base_s": sum(base),
                    "per_report_s": per,
                    "base_per_report_s": base,
                    "modes": step2,
                    "open": len(st.incidents),
                }
            )
        with tempfile.TemporaryDirectory() as d:
            storage = {t: _parquet_bytes(sim.con, t, d) for t in STATE_TABLES}
        threads = sim.con.execute("SELECT current_setting('threads')").fetchone()[0]
    rec = {
        "sf": sf,
        "n_reports": n_reports,
        "seed": seed,
        "S": start,
        "threads": threads,
        "peak_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
        "storage": {t: {"rows": r, "bytes": b} for t, (r, b) in storage.items()},
        "batches": batches,
    }
    out.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(rec), encoding="utf-8")
    ben_vung(tmp, target)
    return target


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sf", type=float, required=True)
    ap.add_argument("--reports", type=int, required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    measure(a.sf, a.reports, a.seed, Path(a.out))
