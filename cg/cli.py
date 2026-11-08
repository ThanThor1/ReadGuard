"""CLI: python -m cg <lệnh> (SPEC §3, §10.3, §11, §12, §13, §14). Luồng chính của các lệnh: cg/overview.py."""

from __future__ import annotations

import argparse
from pathlib import Path


def _gen(a) -> int:
    from cg.config import load_config
    from cg.gen.streams import generate_logs

    cfg = load_config(a.config)
    if a.sf is not None:
        cfg.sf = a.sf
    out = Path(a.out or f"runs/{cfg.id}/seed={a.seed}/logs")
    generate_logs(cfg, a.seed, out, a.n_batches)
    print(f"Đã ghi log vào {out}")
    return 0


def _run(a) -> int:
    from cg.config import load_config
    from cg.overview import run_one

    cfg = load_config(a.config)
    if a.sf is not None:
        cfg.sf = a.sf
    if a.n_batches is not None:
        cfg.n_batches = a.n_batches
    out = run_one(cfg, a.seed, Path(a.runs))
    print(f"Xong: {out}")
    return 0


def _run_all(a) -> int:
    from cg.overview import run_all

    run_all(Path(a.configs), Path(a.runs), a.jobs, a.sf, a.n_batches, a.seeds)
    return 0


def _seeds_needed(a) -> int:
    from cg.bench.metrics import print_seeds_needed

    print_seeds_needed(Path(a.runs))
    return 0


def _gen_configs(a) -> int:
    from cg.bench.configs import gen_configs

    for p in gen_configs(Path(a.out)):
        print(p)
    return 0


def _replay(a) -> int:
    from cg.overview import replay_config

    replay_config(Path(a.runs) / a.config_id, a.jobs, a.force)
    return 0


def _metrics(a) -> int:
    from cg.bench.metrics import summarize

    p = summarize(Path(a.runs) / a.config_id)
    print(f"Đã ghi {p}")
    return 0


def _plot(a) -> int:
    from cg.bench.plots import plot_all

    for p in plot_all(Path(a.runs)):
        print(p)
    return 0


def _report(a) -> int:
    from cg.bench.report import write_report

    p = write_report(Path(a.runs), Path(a.out))
    print(f"Đã ghi {p}")
    return 0


def _demo(a) -> int:
    from cg.bench.demo import demo

    demo(a.config, a.seed, a.batch, a.sf)
    return 0


def _check_trino(a) -> int:
    from cg.engines.trino import check_variants

    out = check_variants(Path(a.run), [int(x) for x in a.batches.split(",")])
    print(f"Lệch {len(out['mismatch'])}: {out['mismatch'][:10]}")
    return 0 if not out["mismatch"] else 1


def _load_trino(a) -> int:
    from cg.engines.trino import load_trino

    load_trino(Path(a.run), a.until, a.next, a.reset)
    return 0


def _serve_trino(a) -> int:
    from cg.engines.trino import serve_trino

    s = serve_trino(
        Path(a.run),
        a.until,
        a.next,
        a.reset,
        not a.no_compare,
        a.production,
        Path(a.demo_config) if a.demo_config else None,
        a.clean_variants.split(",") if a.clean_variants else None,
    )
    print(
        f"Đã xử lý tới lô {max(s['batches'], default=-1)}; so khớp {s['n_checked']} kết quả, lệch "
        f"{len(s['mismatch'])}; quyết định lệch {len(s['decision_mismatch'])}"
    )
    return 0 if not s["mismatch"] and not s["decision_mismatch"] else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m cg", description="ContractGate: thí nghiệm theo SPEC.md"
    )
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
    r.add_argument("--runs", default="runs")
    r.add_argument("--sf", type=float, help="ghi đè sf của cấu hình")
    r.add_argument("--n-batches", type=int, help="ghi đè n_batches của cấu hình")
    r.set_defaults(fn=_run)

    ra = sub.add_parser("run-all", help="Chạy mọi cấu hình × seed, rồi replay (§12)")
    ra.add_argument("--configs", default="configs")
    ra.add_argument("--runs", default="runs")
    ra.add_argument("--jobs", type=int, default=4)
    ra.add_argument("--sf", type=float, help="ghi đè sf (chỉ để thử nhanh)")
    ra.add_argument("--n-batches", type=int, help="ghi đè n_batches (chỉ để thử nhanh)")
    ra.add_argument(
        "--seeds", type=int, help="chỉ chạy N seed đầu; lần chạy đã có đủ file được bỏ qua"
    )
    ra.set_defaults(fn=_run_all)

    sn = sub.add_parser("seeds-needed", help="KTC 95%% hiện tại và số seed n* cần (§12, C12d)")
    sn.add_argument("--runs", default="runs")
    sn.set_defaults(fn=_seeds_needed)

    gc = sub.add_parser("gen-configs", help="Sinh configs/*.yaml (§12)")
    gc.add_argument("--out", default="configs")
    gc.set_defaults(fn=_gen_configs)

    rp = sub.add_parser(
        "replay", help="Dựng lại số hiển thị theo từng chiến lược → metrics.csv (§11)"
    )
    rp.add_argument("--config-id", required=True)
    rp.add_argument("--runs", default="runs")
    rp.add_argument("--jobs", type=int, default=1)
    rp.add_argument("--force", action="store_true", help="replay lại cả seed đã có metrics.parquet")
    rp.set_defaults(fn=_replay)

    m = sub.add_parser("metrics", help="Gộp các seed: trung bình + KTC 95%% t-Student (§11.4)")
    m.add_argument("--config-id", required=True)
    m.add_argument("--runs", default="runs")
    m.set_defaults(fn=_metrics)

    pl = sub.add_parser("plot", help="Biểu đồ §13 vào runs/figures/")
    pl.add_argument("--runs", default="runs")
    pl.set_defaults(fn=_plot)

    rep = sub.add_parser("report", help="Báo cáo benchmark chi tiết dạng Markdown, mẫu cố định")
    rep.add_argument("--runs", default="runs")
    rep.add_argument("--out", default="BAO_CAO_BENCHMARK.md")
    rep.set_defaults(fn=_report)

    d = sub.add_parser("demo", help="In quyết định của 16 báo cáo ở một lô (DuckDB)")
    d.add_argument("--config", default="configs/base_new_value.yaml")
    d.add_argument("--seed", type=int, default=0)
    d.add_argument("--batch", type=int, default=22)
    d.add_argument("--sf", type=float, default=0.01)
    d.set_defaults(fn=_demo)

    lt = sub.add_parser(
        "load-trino", help="Sinh lại một lần chạy và nạp vào Iceberg, mỗi lô một snapshot (M7)"
    )
    lt.add_argument(
        "--run", required=True, help="thư mục lần chạy, ví dụ runs/base_new_value/seed=0"
    )
    g1 = lt.add_mutually_exclusive_group()
    g1.add_argument("--until", type=int, help="nạp tới lô B (mặc định: lô cuối)")
    g1.add_argument("--next", action="store_true", help="nạp thêm đúng một lô")
    lt.add_argument("--reset", action="store_true", help="sinh lại và nạp lại từ đầu")
    lt.set_defaults(fn=_load_trino)

    st = sub.add_parser(
        "serve-trino", help="Vòng chạy của ContractGate trên Trino: view, báo cáo, quyết định (M7)"
    )
    st.add_argument("--run", required=True)
    g2 = st.add_mutually_exclusive_group()
    g2.add_argument("--until", type=int, help="xử lý tới lô B (mặc định: lô đã nạp cuối)")
    g2.add_argument("--next", action="store_true", help="xử lý đúng một lô mới")
    st.add_argument(
        "--reset", action="store_true", help="bỏ trạng thái và bảng đầu ra, chạy lại từ lô 0"
    )
    st.add_argument(
        "--no-compare", action="store_true", help="không so với results.parquet / trace.parquet"
    )
    st.add_argument(
        "--production",
        action="store_true",
        help="chỉ chạy full, revert_event và giả thuyết (bỏ revert theo cột, drop, truth, report_compare)",
    )
    st.add_argument(
        "--demo-config",
        help="YAML `threshold: {report_id: tau}` của demo (không phải của benchmark)",
    )
    st.add_argument(
        "--clean-variants",
        help="khung nhìn sạch chạy khi không --production, ví dụ revert_event hoặc "
        "revert,revert_event (mặc định revert,drop,revert_event)",
    )
    st.set_defaults(fn=_serve_trino)

    ck = sub.add_parser(
        "check-trino",
        help="T2: mọi biến thể × 16 báo cáo trên Trino so với SQL tham chiếu DuckDB (M7)",
    )
    ck.add_argument("--run", required=True)
    ck.add_argument("--batches", default="5,12,15,20,30")
    ck.set_defaults(fn=_check_trino)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.fn(args) or 0)
