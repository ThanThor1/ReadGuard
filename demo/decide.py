"""`python -m demo decide`: chạy một cấu hình của benchmark tới lô B rồi in sản phẩm quyết định gì cho từng báo cáo.

Không cần Docker: dữ liệu do benchmark sinh, cổng là `readguard.overview.ReadGuard` trên DuckDB, đúng như sản phẩm.
"""

from __future__ import annotations

from bench.config import config_reports, load_config
from bench.overview import simulate_batch
from bench.sim import Simulation


def decide(config: str, seed: int, batch: int, sf: float) -> None:
    cfg = load_config(config)
    cfg.sf = sf
    if not 0 <= batch <= cfg.n_batches:
        raise SystemExit(f"Lô phải nằm trong [0, {cfg.n_batches}]")
    reports = config_reports(cfg)
    with Simulation(cfg, seed) as sim:
        for B in range(batch + 1):
            st = simulate_batch(sim, B)
        decisions = sim.gate.decide(batch, st, reports)

    d = cfg.drift
    print(
        f"{cfg.id}, seed {seed}, SF {sf:g}, lô {batch}. Drift {d.type} trên {d.column} ở lô "
        f"{d.start_batch}–{d.start_batch + d.duration - 1}, lô sửa {cfg.fix_batch}."
    )
    for i in st.incidents:
        s = st.stats[i.incident_id]
        print(
            f"Sự cố đang mở: {i.incident_id} ({i.drift_type}, {i.certainty}), {s.n_suspect_cur} "
            f"dòng nghi lỗi, phần dư revert_event = {s.residual_event}"
        )
    if not st.incidents:
        print("Không có sự cố đang mở.")
    print(f"\n{'báo cáo':20s} {'chế độ':6s} {'lô dữ liệu':>10s}  nhãn")
    for rep in reports:
        dec = decisions[rep.id]
        print(f"{rep.id:20s} {dec.mode:6s} {dec.read_batch:>10d}  {dec.label}")
