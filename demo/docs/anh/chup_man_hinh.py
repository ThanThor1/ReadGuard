"""Chụp dashboard của hai màn demo (M7, demo/docs/KICH_BAN_DEMO.md) → demo/docs/anh/man<k>_lo<B>_*.png.

    .venv-cg/bin/python demo/docs/anh/chup_man_hinh.py [--man 1 2] [--chrome google-chrome]

Cần hạ tầng `demo/deploy/` đang chạy và dữ liệu đã nạp (`python -m demo load-trino`) vào namespace của từng màn: màn 1 `cg_unit`
(base_unit), màn 2 `cg` (base_new_value). Với mỗi màn, script chạy lại `python -m demo serve-trino` từ lô 0 (màn 2 kèm ngưỡng
của demo), dựng dashboard của màn, rồi dừng ở từng lô cần chụp. Dashboard công khai (vai trò Public) nên Chrome
headless không cần đăng nhập. Chỉ dùng thư viện chuẩn và Chrome có sẵn trên máy.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

OUT = Path(__file__).parent
ROOT = OUT.parents[2]  # gốc repo
BASE = "http://localhost:18088/superset/dashboard/{slug}/?standalone=2"
MIN_BYTES = 100_000
MAX_TRY = 6
# Chú thích dưới biểu đồ bốn đường của màn 1; số lấy từ BAO_CAO_BENCHMARK.md, mục 2.2 (base_unit, 20 seed, cả cửa sổ
# đánh giá của sự cố).
NOTE_MAN1 = (
    "**Dải xanh nhạt** = khoảng [min, max] của cổng (`range_min`–`range_max` trong `report_results`), chỉ ở các lô có "
    "sự cố: biên của mọi cách hiểu giá trị nghi lỗi (giữ nguyên, ÷ 1000).\n\n"
    "Trên benchmark (`base_unit`, 20 seed, cả cửa sổ sự cố, BAO_CAO_BENCHMARK.md mục 2.2): **err_mean** của cổng "
    "**0,0062**, của circuit breaker từng nhánh **0,0122**; **range_coverage = 1,0** (đáp án luôn nằm trong khoảng)."
)
SCENES = {
    1: {
        "run": "archive/2026-11-18_pilot/runs/base_unit/seed=0",
        "ns": "cg_unit",
        "slug": "contractgate-man1",
        "title": "ContractGate · Màn 1: đổi đơn vị giá (base_unit)",
        "demo_config": None,
        "q1": False,
        "charts": "rev_total_band,rev_total_zoom",
        "note": NOTE_MAN1,
        "shots": [(9, "binh_thuong"), (12, "dang_drift"), (20, "lo_sua"), (25, "sau_sua")],
        "height": 1650,
    },
    2: {
        "run": "archive/2026-11-18_pilot/runs/base_new_value/seed=0",
        "ns": "cg",
        "slug": "contractgate-man2",
        "title": "ContractGate · Màn 2: cờ trả hàng lạ (base_new_value, ngưỡng của demo)",
        "demo_config": "demo/nguong_demo_man2.yaml",
        "q1": True,
        "charts": "rev_total,return_rate",
        "shots": [(12, "pass_clean_full"), (14, "q1_theo_cot_va_su_kien"), (20, "lo_sua")],
        "height": 1750,
    },
}


def serve(sc: dict, until: int, reset: bool) -> None:
    cmd = [
        sys.executable,
        "-m",
        "demo",
        "serve-trino",
        "--run",
        sc["run"],
        "--until",
        str(until),
        "--no-compare",
    ]
    if sc["demo_config"]:
        cmd += ["--demo-config", sc["demo_config"]]
    subprocess.run(
        cmd + (["--reset"] if reset else []),
        check=True,
        cwd=ROOT,
        env={**os.environ, "CG_M7_NS": sc["ns"]},
    )


def build(sc: dict) -> None:
    cmd = (
        [
            sys.executable,
            "demo/deploy/superset/build_dashboard.py",
            "--ns",
            sc["ns"],
            "--slug",
            sc["slug"],
            "--title",
            sc["title"],
            "--charts",
            sc["charts"],
        ]
        + (["--q1"] if sc["q1"] else [])
        + (["--note", sc["note"]] if sc.get("note") else [])
    )
    subprocess.run(cmd, check=True, cwd=ROOT)


def shoot(chrome: str, url: str, path: Path, profile: str, height: int) -> None:
    """Chụp lại tới khi biểu đồ có dữ liệu. `--virtual-time-budget` của Chrome không đợi truy vấn thật tới Trino, nên
    có lần ảnh chỉ có chữ "Waiting on trino_iceberg"; ảnh như vậy nhỏ hẳn (11–55 KB, ảnh đủ 130–165 KB). Lấy ảnh đầu
    tiên ≥ MIN_BYTES; quá MAX_TRY lần thì báo lỗi. Luôn xem lại ảnh bằng mắt."""
    for _ in range(MAX_TRY):
        subprocess.run(
            [
                chrome,
                "--headless=new",
                "--disable-gpu",
                "--hide-scrollbars",
                "--no-first-run",
                f"--user-data-dir={profile}",
                f"--window-size=1500,{height}",
                "--virtual-time-budget=40000",
                f"--screenshot={path}",
                url,
            ],
            check=True,
            capture_output=True,
            timeout=180,
        )
        if path.stat().st_size >= MIN_BYTES:
            return
        time.sleep(5)
    raise SystemExit(f"{path}: sau {MAX_TRY} lần vẫn chưa có dữ liệu ({path.stat().st_size} byte)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--man", type=int, nargs="+", default=[1, 2])
    ap.add_argument("--chrome", default="google-chrome")
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as prof:
        for k in a.man:
            sc = SCENES[k]
            for i, (b, name) in enumerate(sc["shots"]):
                serve(sc, b, reset=i == 0)
                if i == 0:
                    build(sc)
                path = OUT / f"man{k}_lo{b:02d}_{name}.png"
                shoot(a.chrome, BASE.format(slug=sc["slug"]), path, prof, sc["height"])
                print(f"màn {k}, lô {b}: {path}")


if __name__ == "__main__":
    main()
