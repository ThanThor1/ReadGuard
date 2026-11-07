"""Chụp dashboard "ContractGate" (Superset, M7) ở bốn thời điểm của base_new_value, seed 0 → docs/anh/*.png.

    .venv-cg/bin/python docs/anh/chup_man_hinh.py [--run runs/base_new_value/seed=0] [--chrome google-chrome]

Cần hạ tầng `deploy/` đang chạy, dữ liệu đã nạp (`cg load-trino`) và dashboard đã dựng
(`deploy/superset/build_dashboard.py`). Script chạy lại vòng `cg serve-trino` từ lô 0 và dừng ở lô 9, 12, 20, 25 để
chụp; dashboard công khai (vai trò Public) nên Chrome headless không cần đăng nhập. Chỉ dùng thư viện chuẩn và
Chrome có sẵn trên máy (không cài thêm thư viện chụp ảnh).
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import time
from pathlib import Path

OUT = Path(__file__).parent
URL = "http://localhost:18088/superset/dashboard/contractgate/?standalone=2"
MIN_BYTES = 100_000
MAX_TRY = 6
SHOTS = [(9, "1_lo09_binh_thuong.png"), (12, "2_lo12_dang_drift.png"), (20, "3_lo20_lo_sua.png"),
         (25, "4_lo25_sau_sua.png")]


def serve(run: str, until: int, reset: bool) -> None:
    cmd = [sys.executable, "-m", "cg", "serve-trino", "--run", run, "--until", str(until), "--no-compare"]
    subprocess.run(cmd + (["--reset"] if reset else []), check=True)


def shoot(chrome: str, path: Path, profile: str) -> None:
    """Chụp lại tới khi biểu đồ có dữ liệu. `--virtual-time-budget` của Chrome không đợi truy vấn thật tới Trino, nên
    có lần ảnh chỉ có chữ "Waiting on trino_iceberg"; ảnh như vậy nhỏ hẳn (11–55 KB, ảnh đủ 130–165 KB). Lấy ảnh đầu
    tiên ≥ MIN_BYTES; quá MAX_TRY lần thì báo lỗi. Luôn xem lại ảnh bằng mắt."""
    for _ in range(MAX_TRY):
        _chrome(chrome, path, profile)
        if path.stat().st_size >= MIN_BYTES:
            return
        time.sleep(5)
    raise SystemExit(f"{path}: sau {MAX_TRY} lần vẫn chưa có dữ liệu ({path.stat().st_size} byte)")


def _chrome(chrome: str, path: Path, profile: str) -> None:
    subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
                    f"--user-data-dir={profile}", "--window-size=1500,1450", "--virtual-time-budget=40000",
                    f"--screenshot={path}", URL], check=True, capture_output=True, timeout=180)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="runs/base_new_value/seed=0")
    ap.add_argument("--chrome", default="google-chrome")
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as prof:
        for i, (b, name) in enumerate(SHOTS):
            serve(a.run, b, reset=i == 0)
            shoot(a.chrome, OUT / name, prof)
            print(f"lô {b}: {OUT / name}")


if __name__ == "__main__":
    main()
