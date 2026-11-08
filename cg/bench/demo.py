"""`cg demo` (SPEC §3): chạy một cấu hình tới lô B rồi in cổng quyết định gì cho từng báo cáo ở lô đó.

Dùng để xem hệ thống làm việc trên dữ liệu thật nhỏ mà không cần chạy cả thí nghiệm: cùng các bước như
`overview.run_one`, rồi gọi `decide_core` (chiến lược gate_revert_event, tau = `threshold` của báo cáo).
"""

from __future__ import annotations

import json
import time

from cg.bench.run import RunRecorder
from cg.bench.sim import Simulation
from cg.config import load_config
from cg.gate.decide import decide_core
from cg.overview import simulate_batch
from cg.reports.registry import load_reports


def demo(config: str, seed: int, batch: int, sf: float) -> None:
    cfg = load_config(config)
    cfg.sf = sf
    if not 0 <= batch <= cfg.n_batches:
        raise SystemExit(f"Lô phải nằm trong [0, {cfg.n_batches}]")
    reports = load_reports(cfg.reports)
    with Simulation(cfg, seed) as sim:
        rec = RunRecorder(sim, reports, time.perf_counter())
        for B in range(batch + 1):
            st = simulate_batch(sim, B)
            rec.run_reports(B, st)
    results = {(r["report_id"], r["batch"], r["variant"]): r["result_json"] for r in rec.results}
    stats = {k: v.for_view("revert_event") for k, v in st.stats.items()}

    print(
        f"{cfg.id}, seed {seed}, SF {sf:g}, lô {batch}. Drift {cfg.drift.type} trên {cfg.drift.column} ở lô "
        f"{cfg.drift.start_batch}–{cfg.drift.start_batch + cfg.drift.duration - 1}, lô sửa {cfg.fix_batch}."
    )
    if st.incidents:
        for i in st.incidents:
            s = st.stats[i.incident_id]
            print(
                f"Sự cố đang mở: {i.incident_id} ({i.drift_type}, {i.certainty}), {s.n_suspect_cur} dòng nghi "
                f"lỗi, phần dư revert_event = {s.residual_event}"
            )
    else:
        print("Không có sự cố đang mở.")
    print(f"\n{'báo cáo':20s} {'chế độ':6s} {'lô dữ liệu':>10s}  nhãn")
    for rep in reports:

        def get(variant, rid=rep.id):
            js = results.get((rid, batch, variant))
            return None if js is None else json.loads(js)

        d = decide_core(rep, batch, st.incidents, get, None, rep.threshold, rec.schema, stats=stats)
        print(f"{rep.id:20s} {d.mode:6s} {d.read_batch:>10d}  {d.label}")
