"""Bước 0: tái tạo Bảng kết quả chính cũ (thí nghiệm 2) và giải thích các ô trùng nhau.

1. Tính lại chỉ số từ log đã lưu (`bench/runs/thuc_nghiem/tn2_*`), so với `chi_so_seed.parquet` cũ.
2. Sinh lại từ đầu (không dùng cache luồng) vài seed bằng mã hiện tại, so từng cặp với `cap.parquet` cũ.
3. Phân rã các ô 1,67 / 1,2 / 22,8 theo báo cáo và theo công thức của W.

Chạy: .venv-cg/bin/python experiments/step0.py [--seeds-lai 0,1,2]. Kết quả: experiments/results/step0/.
"""

from __future__ import annotations

import argparse
import os
import tempfile
from pathlib import Path

os.environ["CG_CACHE_DIR"] = "off"

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import bench  # noqa: E402,F401
from bench.thuc_nghiem import chay, do_luong  # noqa: E402
from bench.thuc_nghiem.kich_ban import rut  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / "bench" / "runs" / "thuc_nghiem"
OUT = ROOT / "experiments" / "results" / "step0"
NHANH = ["tn2_new_value", "tn2_unit", "tn2_null_spike"]
CACH = list(do_luong.CACH)
COT = ["do_cu", "so_sai_hien_thi", "can_thiep_nham_tong", "so_sai_khong_nhan", "sai_so"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds-lai", default="0,1,2")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    cap = pd.concat(
        [do_luong.cap_seed(OLD / nh / f"seed={s}", CACH, [0.0]) for nh in NHANH for s in range(20)]
    )
    moi = do_luong.chi_so_seed(cap)
    cu = pd.read_parquet(OLD / "chi_so_seed.parquet")
    cu = cu[cu.nhanh.isin(NHANH) & cu.cach.isin(CACH) & (cu.tau == 0)]
    keys = ["nhanh", "seed", "cach"]
    m = moi.merge(cu, on=keys, suffixes=("", "_cu"))
    lech = {c: int((~np.isclose(m[c], m[f"{c}_cu"], equal_nan=True)).sum()) for c in COT}
    print(f"1. Tính lại từ log cũ: {len(m)} dòng (nhánh, seed, cách); số ô lệch: {lech}")
    bang = moi.groupby(["nhanh", "cach"])[COT].mean().round(4)
    bang.to_csv(OUT / "bang_chinh_tinh_lai.csv")
    print(bang.to_string())

    cu_cap = pd.read_parquet(OLD / "cap.parquet")
    khac, tong = 0, 0
    with tempfile.TemporaryDirectory() as d:
        for s in [int(x) for x in a.seeds_lai.split(",")]:
            for nh in NHANH:
                path = chay.chay_mot(nh, s, Path(d))
                n = do_luong.cap_seed(path, CACH, [0.0])
                k = ["cach", "report_id", "batch"]
                o = cu_cap[
                    (cu_cap.nhanh == nh)
                    & (cu_cap.seed == s)
                    & (cu_cap.tau == 0)
                    & cu_cap.cach.isin(CACH)
                ]
                j = n.merge(o, on=k, suffixes=("", "_cu"))
                assert len(j) == len(n) == len(o), (nh, s, len(j), len(n), len(o))
                bad = (j["mode"] != j.mode_cu) | (j.read_batch != j.read_batch_cu)
                bad |= ~np.isclose(j.lech_hien, j.lech_hien_cu, rtol=1e-6, atol=1e-9)
                khac += int(bad.sum())
                tong += len(j)
    print(f"2. Sinh lại từ đầu (seed {a.seeds_lai}): {tong} cặp, khác bản cũ: {khac}")

    x = cap[cap.nhan.isin(["b", "c"]) & cap.cach.isin(["cb_branch", "gate_revert_event"])].copy()
    x["do_cu"] = x.batch - x.read_batch
    x["sai"] = x.lech_hien > 0.01
    x["nham"] = (x.can_thiep != "") & (x.lech_goc <= 0.01)
    g = x.groupby(["cach", "nhanh", "report_id"])[["do_cu", "sai", "nham"]].agg(
        {"do_cu": "mean", "sai": "sum", "nham": "sum"}
    )
    g[["sai", "nham"]] /= 20
    g.round(4).to_csv(OUT / "phan_ra_theo_bao_cao.csv")
    print(g.round(3).to_string())
    w = np.array([rut(s)[1] for s in range(20)])
    print(f"3. W trung bình = {w.mean()}; 4 × W̄ = {4 * w.mean():.1f};")
    print(
        f"   độ cũ lý thuyết của giữ số cũ = TB W(W+1)/2/(W+6) = {np.mean(w * (w + 1) / 2 / (w + 6)):.4f}"
    )
    # Giá trị đang giữ và đáp án của q1 có trùng nhau giữa ba loại lỗi không (cùng seed, cùng luồng sạch)?
    y = cap[(cap.cach == "cb_branch") & (cap.report_id == "q1") & (cap["mode"] == "hold")]
    p = y.pivot_table(index=["seed", "batch"], columns="loai", values="lech_hien")
    same = np.isclose(p.max(axis=1), p.min(axis=1)).mean()
    print(
        f"4. q1 khi bị giữ: độ lệch (số giữ so với đáp án) trùng nhau giữa ba loại lỗi ở {same:.0%} cặp"
    )


if __name__ == "__main__":
    main()
