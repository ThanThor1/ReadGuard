"""CLI của demo: python -m demo <lệnh> (SPEC §14). Cần `deploy/` đang chạy, trừ `decide`, `vi-du`, `tlc`, `tlc-fetch`."""

from __future__ import annotations

import argparse
from pathlib import Path

from bench import BENCH_DIR


def _decide(a) -> int:
    from demo.decide import decide

    decide(a.config, a.seed, a.batch, a.sf)
    return 0


def _vi_du(a) -> int:
    from demo.vi_du import markdown

    text = markdown()
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"Đã ghi {a.out}")
    else:
        print(text, end="")
    return 0


def _tlc(a) -> int:
    from demo.tlc import data as D
    from demo.tlc import report as R

    if not D.STUDY_SAMPLE.exists():
        print(
            f"Chưa có mẫu {D.STUDY_SAMPLE}. Chạy trước: python -m demo tlc-fetch (cần mạng, tải khoảng 520 MB)."
        )
        return 1
    text = R.markdown()
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"Đã ghi {a.out}")
    return 0


def _tlc_thuc_nghiem(a) -> int:
    """Thực nghiệm 2026-11-18, mục 6: bốn cách xử lý trên dữ liệu TLC → cap_tlc.parquet (bench đọc file này)."""
    from demo.tlc import thuc_nghiem as TN

    sample = Path(a.sample)
    if not sample.exists():
        print(
            f"Chưa có mẫu {sample}. Chạy trước: python -m demo tlc-fetch (cần mạng, tải khoảng 520 MB)."
        )
        return 2
    print(f"Đã ghi {TN.chay(sample, Path(a.out))}")
    return 0


def _tlc_fetch(a) -> int:
    from demo.tlc import data as D

    raw = Path(a.raw_dir)
    D.fetch(raw)
    n = D.build_sample(raw, D.STUDY_SAMPLE, D.STUDY_EVERY)
    print(f"Mẫu nghiên cứu 1/{D.STUDY_EVERY}: {n} chuyến → {D.STUDY_SAMPLE}")
    if a.rebuild_small:
        n = D.build_sample(raw, D.SMALL_SAMPLE, D.SMALL_EVERY)
        print(f"Mẫu nhỏ 1/{D.SMALL_EVERY}: {n} chuyến → {D.SMALL_SAMPLE}")
        D.monthly_counts(raw)
        print(f"Bảng đếm theo tháng → {D.COUNTS_CSV}")
    return 0


def _load_trino(a) -> int:
    from demo.load import load_trino

    load_trino(Path(a.run), a.until, a.next, a.reset, a.logs_only)
    return 0


def _serve_trino(a) -> int:
    from demo.serve import serve_trino

    s = serve_trino(
        Path(a.run),
        a.until,
        a.next,
        a.reset,
        not a.no_compare,
        a.production,
        Path(a.demo_config) if a.demo_config else None,
        a.clean_variants.split(",") if a.clean_variants else None,
        a.actions,
    )
    print(
        f"Đã xử lý tới lô {max(s['batches'], default=-1)}; so khớp {s['n_checked']} kết quả, lệch "
        f"{len(s['mismatch'])}; quyết định lệch {len(s['decision_mismatch'])}"
    )
    return 0 if not s["mismatch"] and not s["decision_mismatch"] else 1


def _check_trino(a) -> int:
    from demo.check import check_variants

    out = check_variants(Path(a.run), [int(x) for x in a.batches.split(",")])
    print(f"Lệch {len(out['mismatch'])}: {out['mismatch'][:10]}")
    return 0 if not out["mismatch"] else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m demo", description="Demo của ContractGate")
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser(
        "decide", help="In quyết định của 16 báo cáo ở một lô (DuckDB, không cần Docker)"
    )
    d.add_argument(
        "--config",
        default=str(
            BENCH_DIR.parent / "archive" / "2026-11-18_pilot" / "configs" / "base_new_value.yaml"
        ),
    )
    d.add_argument("--seed", type=int, default=0)
    d.add_argument("--batch", type=int, default=12)
    d.add_argument("--sf", type=float, default=0.01)
    d.set_defaults(fn=_decide)

    v = sub.add_parser(
        "vi-du",
        help="Bảng số liệu ví dụ cửa hàng cho slide, sinh từ sản phẩm (M14, SPEC §21.7)",
    )
    v.add_argument("--out", help="ghi ra file Markdown thay vì in ra màn hình")
    v.set_defaults(fn=_vi_du)

    tl = sub.add_parser(
        "tlc",
        help="Nghiên cứu trường hợp NYC TLC trên dữ liệu thật → BAO_CAO_TLC.md (M15, SPEC §22)",
    )
    tl.add_argument(
        "--out", default=str(Path(__file__).resolve().parent / "tlc" / "BAO_CAO_TLC.md")
    )
    tl.set_defaults(fn=_tlc)

    tf = sub.add_parser(
        "tlc-fetch",
        help="Tải 9 tháng Yellow Taxi (khoảng 520 MB) và dựng mẫu 1/20 vào demo/tlc/cache/",
    )
    tf.add_argument(
        "--raw-dir",
        default=str(Path(__file__).resolve().parent / "tlc" / "cache" / "raw"),
        help="thư mục chứa file tháng đã tải (giữ lại để khỏi tải lại; xóa được)",
    )
    tf.add_argument(
        "--rebuild-small",
        action="store_true",
        help="dựng lại cả mẫu nhỏ 1/400 và bảng đếm theo tháng đi kèm repo (demo/tlc/mau/)",
    )
    tf.set_defaults(fn=_tlc_fetch)

    tt = sub.add_parser(
        "tlc-thuc-nghiem",
        help="Thực nghiệm 2026-11-18 (mục 6): bốn cách xử lý trên mẫu TLC 1/20 → cap_tlc.parquet",
    )
    tt.add_argument("--out", required=True)
    tt.add_argument(
        "--sample",
        default=str(Path(__file__).resolve().parent / "tlc" / "cache" / "yellow_1_20.parquet"),
    )
    tt.set_defaults(fn=_tlc_thuc_nghiem)

    lt = sub.add_parser(
        "load-trino", help="Sinh lại một lần chạy và nạp vào Iceberg, mỗi lô một snapshot"
    )
    lt.add_argument(
        "--run",
        required=True,
        help="thư mục lần chạy, ví dụ archive/2026-11-18_pilot/runs/base_new_value/seed=0",
    )
    g1 = lt.add_mutually_exclusive_group()
    g1.add_argument("--until", type=int, help="nạp tới lô B (mặc định: lô cuối)")
    g1.add_argument("--next", action="store_true", help="nạp thêm đúng một lô")
    lt.add_argument("--reset", action="store_true", help="sinh lại và nạp lại từ đầu")
    lt.add_argument(
        "--logs-only",
        action="store_true",
        help="chỉ nạp nhật ký CDC và bảng tĩnh (dịch vụ ContractGate tự chạy bộ phát hiện)",
    )
    lt.set_defaults(fn=_load_trino)

    st = sub.add_parser(
        "serve-trino", help="Chạy cổng trên Trino: view, báo cáo, quyết định, bảng cho dashboard"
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
        help="chỉ chạy những gì sản phẩm cần (bỏ revert, drop, truth, report_compare, report_variants)",
    )
    st.add_argument("--demo-config", help="YAML `threshold: {report_id: tau}` của demo")
    st.add_argument(
        "--clean-variants",
        help="khung nhìn sạch đối chứng khi không --production, ví dụ revert (mặc định revert,drop)",
    )
    st.add_argument(
        "--actions",
        action="store_true",
        help="bật nơi lưu thao tác của người vận hành: trang theo dõi đọc được sự cố và nút xác nhận tác động lên màn này",
    )
    st.set_defaults(fn=_serve_trino)

    ck = sub.add_parser(
        "check-trino", help="T2: mọi biến thể × 16 báo cáo trên Trino so với DuckDB"
    )
    ck.add_argument("--run", required=True)
    ck.add_argument("--batches", default="5,12,15,20,30")
    ck.set_defaults(fn=_check_trino)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.fn(args) or 0)
