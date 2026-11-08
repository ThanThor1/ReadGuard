"""Benchmark ContractGate.

python -m cgbench rules      độ chính xác bộ luật (mục 13.1) -> bench/results/rules_*
python -m cgbench timeline   thí nghiệm dòng thời gian W0/W1/S/D (mục 13.2) -> bench/results/timeline_*
"""

from __future__ import annotations

import argparse
import csv
import subprocess
import sys
import time
from pathlib import Path

from cgbench.data import TpchLab
from cgbench.experiment import METHOD_VI, metrics, run_experiment
from cgbench.workload import load_workload

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "bench" / "results"
# SPEC v2 mục 15.0: đóng băng đúng 4 file của bộ luật (decide/model/ports được sửa cho nhóm nhất quán).
FROZEN_TAG = "rules-frozen-v2"
# Đường dẫn ở tag (trước SPEC 3.3, tính từ gốc repo) -> đường dẫn hiện tại (folder contractgate/).
FROZEN_FILES = {
    f"src/contractgate/core/{n}": ROOT / "contractgate" / "src" / "contractgate" / "core" / n
    for n in ("drift.py", "lineage.py", "rules.py", "profile.py")
}


def rules_frozen() -> tuple[bool, str]:
    """Tập kiểm thử chỉ chạy khi có tag rules-frozen VÀ lõi không đổi kể từ tag (chống thiên lệch)."""
    try:
        subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", f"refs/tags/{FROZEN_TAG}"],
            cwd=ROOT,
            check=True,
            capture_output=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False, f"chưa có git tag {FROZEN_TAG}"
    # So NỘI DUNG với tag: file đã chuyển sang folder contractgate/ (SPEC 3.3), `git diff <tag> -- <duong
    # dan moi>` sẽ coi là file mới thêm và báo sai "bộ luật đã đổi".
    for old, now in FROZEN_FILES.items():
        r = subprocess.run(["git", "show", f"{FROZEN_TAG}:{old}"], cwd=ROOT, capture_output=True)
        if r.returncode != 0 or not now.exists() or now.read_bytes() != r.stdout:
            return False, f"bộ luật đã đổi so với tag {FROZEN_TAG} ({now.name})"
    return True, f"bộ luật khớp tag {FROZEN_TAG}"


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    keys: list[str] = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Benchmark ContractGate (DuckDB trong bộ nhớ, không cần Docker)"
    )
    sub = ap.add_subparsers(dest="lenh", required=True)
    pr = sub.add_parser("rules", help="độ chính xác bộ luật (mục 13.1)")
    pr.add_argument("--seeds", type=int, nargs="+", default=[42, 43, 44])
    pr.add_argument("--quick", action="store_true", help="ít kịch bản hơn (thử nhanh)")
    pt = sub.add_parser("timeline", help="thí nghiệm dòng thời gian W0/W1/S/D (mục 13.2)")
    pt.add_argument(
        "--seeds", type=int, nargs="+", default=list(range(1, 21)), help="mặc định 20 seed: 1..20"
    )
    pt.add_argument(
        "--phan",
        choices=["tat_ca", "chinh", "sf01", "tong_hop"],
        default="tat_ca",
        help="chạy phần nào (mặc định tất cả: chính 20 seed, độ bền SF 0,1, rồi tổng hợp)",
    )
    args = ap.parse_args()
    if args.lenh == "timeline":
        from cgbench import timeline_run

        frozen, why = rules_frozen()
        if not frozen:
            sys.exit(f"Dừng: {why}. Thí nghiệm 13.2 chỉ chạy khi bộ luật đã đóng băng.")
        print(f"Bộ luật: {why}")
        timeline_run.main(args.seeds, args.phan)
        return
    rules_main(args)


def rules_main(args) -> None:

    frozen, why = rules_frozen()
    print(f"Tập kiểm thử (báo cáo mẫu giữ riêng): {'CHẠY' if frozen else 'BỎ QUA'} ({why})")
    t0 = time.time()
    lab_queries = TpchLab(0.01).tpch_queries()
    reports = load_workload(lab_queries, include_test=frozen)
    print(f"Workload: {len(reports)} báo cáo ({sum(r.group == 'tpch' for r in reports)} TPC-H)")
    cases = run_experiment(reports, args.seeds, quick=args.quick)

    case_rows = []
    for c in cases:
        for src in ("phat_hien", "chuan"):
            case_rows.append(
                {
                    "seed": c.seed,
                    "lo": c.batch,
                    "kich_ban": c.spec.name,
                    "loai": c.spec.kind,
                    "k": c.spec.k or "",
                    "ti_le": c.spec.fraction,
                    "cot": "+".join(f"{t}.{col}" for t, col in c.spec.columns),
                    "bao_cao": c.report.report_id,
                    "nhom": c.report.group,
                    "nhan": src,
                    "so_nhan": len(c.labels[src]),
                    "ket_luan": c.verdict[src].value,
                    "ma_luat": " ".join(c.rule_ids[src]),
                    "do_lech": c.dev if c.dev != float("inf") else "inf",
                    "do_lech_b2": c.dev_b2 if c.dev_b2 != float("inf") else "inf",
                    "cau_truc_co_the_doi": "" if c.struct_change is None else int(c.struct_change),
                    **{f"giu_{m}": int(h) for m, h in c.held[src].items()},
                    "ms_loi": round(c.core_ms, 3),
                }
            )
    groups = {
        "tat_ca": {"tpch", "mau_dev", "mau_test"},
        "tpch": {"tpch"},
        "mau_dev": {"mau_dev"},
        "mau_test": {"mau_test"},
    }
    summary = metrics(cases, groups)
    write_csv(OUT / "rules_cases.csv", case_rows)
    write_csv(OUT / "rules_summary.csv", summary)

    lines = [
        "| Nhãn | Phương pháp | Tỉ lệ lọt | Tỉ lệ chặn oan | Chặn oan (cấu trúc) | Vi phạm an toàn | Độ phủ | ms/báo cáo |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in summary:
        if r["nhom"] == "tat_ca" and r["tau"] == 0.001:
            cov = f"{r['do_phu']:.1%}" if "do_phu" in r else ""
            ms = r.get("ms_moi_bao_cao", "")
            nhan = "phát hiện" if r["nhan"] == "phat_hien" else "chuẩn"
            lines.append(
                f"| {nhan} | {METHOD_VI[r['phuong_phap']]} | {r['ti_le_lot']:.1%} | {r['ti_le_chan_oan']:.1%} | "
                f"{r['ti_le_chan_oan_cau_truc']:.1%} | {r['vi_pham_an_toan']} | {cov} | {ms} |"
            )
    table = "\n".join(lines)
    header = (
        f"# Kết quả benchmark\n\nSeed {args.seeds}, {len(cases)} ca (kịch bản × báo cáo), "
        "τ = 0,1%, mọi báo cáo. Nhãn 'phát hiện' = từ bộ phát hiện drift (đo cả hệ thống); "
        "nhãn 'chuẩn' = nhãn tiêm đúng (đo riêng bộ luật).\n\n"
    )
    (OUT / "rules_summary.md").write_text(header + table + "\n", encoding="utf-8")
    print()
    print(table)
    print(
        f"\nĐã ghi {OUT}/rules_cases.csv, rules_summary.csv, rules_summary.md ({time.time() - t0:.0f} giây)"
    )


if __name__ == "__main__":
    sys.exit(main())
