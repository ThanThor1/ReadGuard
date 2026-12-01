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


def _pipeline_cfg(a):
    from demo.pipeline.app import load

    return load(a.config, a.sf)


def _app(a) -> int:
    from demo.pipeline import app

    cfg = _pipeline_cfg(a)
    if a.reset:
        app.reset(cfg, a.seed)
        return 0
    app.write(cfg, a.seed, a.until, a.next, a.wait)
    return 0


def _compare(a) -> int:
    from demo.pipeline.compare import update

    print(f"report_compare: {update()} dòng")
    return 0


def _check_pipeline(a) -> int:
    from demo.pipeline.check import check_pipeline

    out = check_pipeline(_pipeline_cfg(a), a.seed)
    lg = out["logs"]
    static_bad = sum(v["only_sim"] + v["only_iceberg"] for v in out["static"].values())
    print(
        f"check-pipeline: nhật ký {lg['events_sim']} sự kiện (Iceberg {lg['events_iceberg']}), khác {lg['n_diff']}, "
        f"thứ tự khác {lg['n_order_diff']}, _lsn trùng {lg['lsn_duplicates']}, _lsn không tăng "
        f"{lg['lsn_not_increasing']}, bảng tĩnh khác {static_bad}; quyết định {out['pairs_compared']} cặp, khác "
        f"{out['decision_diff']}"
    )
    bad = lg["n_diff"] + lg["n_order_diff"] + lg["lsn_duplicates"] + lg["lsn_not_increasing"]
    return 0 if bad + static_bad + out["decision_diff"] == 0 else 1


def _dieu_khien(a) -> int:
    from demo.pipeline.web import serve

    print(f"Trang điều khiển: http://localhost:{a.port}/", flush=True)
    serve(_pipeline_cfg(a), a.seed, a.port, a.host)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m demo", description="Demo của ReadGuard")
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
        help="chỉ nạp nhật ký CDC và bảng tĩnh (dịch vụ ReadGuard tự chạy bộ phát hiện)",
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

    from demo.pipeline.app import DEFAULT_CONFIG

    def pipeline_args(x):
        x.add_argument("--config", default=str(DEFAULT_CONFIG), help="cấu hình của bộ mô phỏng")
        x.add_argument("--seed", type=int, default=0)
        x.add_argument("--sf", type=float, help="đổi SF của cấu hình (ví dụ 0.01 để chạy nhanh)")

    ap_ = sub.add_parser(
        "app",
        help="Demo đủ đường ống: ứng dụng ghi luồng của bộ mô phỏng vào Postgres nguồn, mỗi lô một giao dịch",
    )
    pipeline_args(ap_)
    g3 = ap_.add_mutually_exclusive_group()
    g3.add_argument("--until", type=int, help="ghi tới lô B (mặc định: lô cuối)")
    g3.add_argument("--next", action="store_true", help="ghi thêm đúng một lô")
    g3.add_argument(
        "--reset",
        action="store_true",
        help="xóa Postgres nguồn và namespace Iceberg (dừng cdc, readguard trước; dùng deploy/duong_ong.sh reset)",
    )
    ap_.add_argument(
        "--wait",
        action="store_true",
        help="sau mỗi lô đợi CDC và ReadGuard, cập nhật report_compare, ghi thời gian từng chặng",
    )
    ap_.set_defaults(fn=_app)

    cp = sub.add_parser(
        "compare", help="Dựng lại report_compare cho dashboard của demo đủ đường ống"
    )
    cp.set_defaults(fn=_compare)

    cpl = sub.add_parser(
        "check-pipeline",
        help="So nhật ký Iceberg do Debezium sinh và quyết định của dịch vụ với bộ mô phỏng và đường DuckDB",
    )
    pipeline_args(cpl)
    cpl.set_defaults(fn=_check_pipeline)

    dk = sub.add_parser(
        "dieu-khien", help="Trang điều khiển của demo đủ đường ống (bấm ghi lô, xem từng chặng)"
    )
    pipeline_args(dk)
    dk.add_argument("--port", type=int, default=18095)
    dk.add_argument("--host", default="127.0.0.1", help="0.0.0.0 khi chạy trong container")
    dk.set_defaults(fn=_dieu_khien)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.fn(args) or 0)
