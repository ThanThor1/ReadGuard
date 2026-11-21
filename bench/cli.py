"""CLI của benchmark: python -m bench <lệnh> (SPEC §10–§13). Luồng chính của các lệnh: bench/overview.py.

Đường dẫn mặc định (`runs/`, `configs/`, `BAO_CAO_BENCHMARK.md`) tính từ folder bench/, nên chạy từ đâu cũng được.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from bench import BENCH_DIR

RUNS = str(BENCH_DIR / "runs")
CONFIGS = str(BENCH_DIR / "configs")


def _config(path: str):
    """Nạp cấu hình; đường dẫn không có ở thư mục hiện tại thì tìm trong folder bench/."""
    from bench.config import load_config

    p = Path(path)
    return load_config(p if p.exists() or p.is_absolute() else BENCH_DIR / p)


def _gen(a) -> int:
    from bench.gen.streams import generate_logs

    cfg = _config(a.config)
    if a.sf is not None:
        cfg.sf = a.sf
    out = Path(a.out or f"{RUNS}/{cfg.id}/seed={a.seed}/logs")
    generate_logs(cfg, a.seed, out, a.n_batches)
    print(f"Đã ghi log vào {out}")
    return 0


def _run(a) -> int:
    from bench.overview import run_one

    cfg = _config(a.config)
    if a.sf is not None:
        cfg.sf = a.sf
    if a.n_batches is not None:
        cfg.n_batches = a.n_batches
    print(f"Xong: {run_one(cfg, a.seed, Path(a.runs))}")
    return 0


def _run_all(a) -> int:
    from bench.overview import run_all

    run_all(Path(a.configs), Path(a.runs), a.jobs, a.sf, a.n_batches, a.seeds)
    return 0


def _run_holdout(a) -> int:
    from bench.configs import HOLDOUT_CONFIGS, HOLDOUT_SEEDS
    from bench.overview import run_all

    run_all(
        Path(a.configs),
        Path(a.runs),
        a.jobs,
        only=HOLDOUT_CONFIGS,
        seed_list=HOLDOUT_SEEDS,
    )
    return 0


def _seeds_needed(a) -> int:
    from bench.metrics import print_seeds_needed

    print_seeds_needed(Path(a.runs))
    return 0


def _gen_configs(a) -> int:
    from bench.configs import gen_configs

    for p in gen_configs(Path(a.out)):
        print(p)
    return 0


def _replay(a) -> int:
    from bench.overview import replay_config

    replay_config(Path(a.runs) / a.config_id, a.jobs, a.force)
    return 0


def _metrics(a) -> int:
    from bench.metrics import summarize

    print(f"Đã ghi {summarize(Path(a.runs) / a.config_id)}")
    return 0


def _plot(a) -> int:
    from bench.plots import plot_all

    for p in plot_all(Path(a.runs)):
        print(p)
    return 0


def _report(a) -> int:
    from bench.report import write_report

    print(f"Đã ghi {write_report(Path(a.runs), Path(a.out))}")
    return 0


def _thuc_nghiem(a) -> int:
    from bench.thuc_nghiem.bao_cao import main as tn_main

    seeds = None if a.seeds is None else list(range(a.seeds))
    if a.thoi_gian_phat_hien:
        from bench.thuc_nghiem.thoi_gian import do

        print(f"Đã ghi {do(Path(a.runs) / 'thoi_gian_phat_hien.csv')}")
        return 0
    return tn_main(Path(a.runs), Path(a.out), a.jobs, a.sf, seeds, a.chi_bao_cao)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m bench", description="Benchmark của ContractGate")
    sub = p.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser(
        "gen", help="Sinh log hai luồng (lô 0 + các lô thay đổi), không chạy bộ phát hiện"
    )
    g.add_argument("--config", required=True)
    g.add_argument("--seed", type=int, default=0)
    g.add_argument("--out")
    g.add_argument("--n-batches", type=int)
    g.add_argument("--sf", type=float, help="ghi đè sf của cấu hình")
    g.set_defaults(fn=_gen)

    r = sub.add_parser("run", help="Chạy 1 cấu hình × 1 seed, ghi log parquet (§10)")
    r.add_argument("--config", required=True)
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--runs", default=RUNS)
    r.add_argument("--sf", type=float, help="ghi đè sf của cấu hình")
    r.add_argument("--n-batches", type=int, help="ghi đè n_batches của cấu hình")
    r.set_defaults(fn=_run)

    ra = sub.add_parser("run-all", help="Chạy mọi cấu hình × seed, rồi replay (§12)")
    ra.add_argument("--configs", default=CONFIGS)
    ra.add_argument("--runs", default=RUNS)
    ra.add_argument("--jobs", type=int, default=4)
    ra.add_argument("--sf", type=float, help="ghi đè sf (chỉ để thử nhanh)")
    ra.add_argument("--n-batches", type=int, help="ghi đè n_batches (chỉ để thử nhanh)")
    ra.add_argument(
        "--seeds", type=int, help="chỉ chạy N seed đầu; lần chạy đã có đủ file được bỏ qua"
    )
    ra.set_defaults(fn=_run_all)

    ho = sub.add_parser(
        "run-holdout",
        help="M14 (§21.2): chạy tập seed giữ lại 20–39 của các cấu hình đánh giá gate_policy",
    )
    ho.add_argument("--configs", default=CONFIGS)
    ho.add_argument("--runs", default=str(BENCH_DIR / "runs_holdout"))
    ho.add_argument("--jobs", type=int, default=4)
    ho.set_defaults(fn=_run_holdout)

    sn = sub.add_parser("seeds-needed", help="KTC 95%% hiện tại và số seed n* cần (§12, C12d)")
    sn.add_argument("--runs", default=RUNS)
    sn.set_defaults(fn=_seeds_needed)

    gc = sub.add_parser("gen-configs", help="Sinh bench/configs/*.yaml (§12)")
    gc.add_argument("--out", default=CONFIGS)
    gc.set_defaults(fn=_gen_configs)

    rp = sub.add_parser(
        "replay", help="Dựng lại số hiển thị theo từng chiến lược → metrics.csv (§11)"
    )
    rp.add_argument("--config-id", required=True)
    rp.add_argument("--runs", default=RUNS)
    rp.add_argument("--jobs", type=int, default=1)
    rp.add_argument("--force", action="store_true", help="replay lại cả seed đã có metrics.parquet")
    rp.set_defaults(fn=_replay)

    m = sub.add_parser("metrics", help="Gộp các seed: trung bình + KTC 95%% t-Student (§11.4)")
    m.add_argument("--config-id", required=True)
    m.add_argument("--runs", default=RUNS)
    m.set_defaults(fn=_metrics)

    pl = sub.add_parser("plot", help="Biểu đồ §13 vào runs/figures/")
    pl.add_argument("--runs", default=RUNS)
    pl.set_defaults(fn=_plot)

    tn = sub.add_parser(
        "thuc_nghiem",
        help="Thực nghiệm theo KE_HOACH_THUC_NGHIEM.md: chạy, đo, sinh bench/BAO_CAO_THUC_NGHIEM.md",
    )
    tn.add_argument("--runs", default=str(BENCH_DIR / "runs" / "thuc_nghiem"))
    tn.add_argument("--out", default=str(BENCH_DIR / "BAO_CAO_THUC_NGHIEM.md"))
    tn.add_argument("--jobs", type=int, default=2)
    tn.add_argument("--sf", type=float, help="ghi đè sf (chỉ để chạy thử)")
    tn.add_argument("--seeds", type=int, help="chỉ N seed đầu (chỉ để chạy thử)")
    tn.add_argument("--chi-bao-cao", action="store_true", help="chỉ sinh lại báo cáo từ số đã đo")
    tn.add_argument(
        "--thoi-gian-phat-hien",
        action="store_true",
        help="chỉ đo thời gian phát hiện mỗi lô: luật so với GX (SPEC §7.5) → runs/thuc_nghiem/thoi_gian_phat_hien.csv",
    )
    tn.set_defaults(fn=_thuc_nghiem)

    rep = sub.add_parser("report", help="Báo cáo benchmark chi tiết dạng Markdown, mẫu cố định")
    rep.add_argument("--runs", default=RUNS)
    rep.add_argument("--out", default=str(BENCH_DIR / "BAO_CAO_BENCHMARK.md"))
    rep.set_defaults(fn=_report)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.fn(args) or 0)
