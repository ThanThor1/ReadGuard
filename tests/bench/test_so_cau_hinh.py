"""B1: số cấu hình ghi trong tài liệu khớp số file của bộ cấu hình (đếm, không gõ tay). Không cần Docker.

Từ 2026-11-18 bộ cấu hình và báo cáo benchmark của thực nghiệm thử nghiệm nằm ở `archive/2026-11-18_pilot/`.

`PILOT.md` là nhật ký theo thời gian (mỗi bậc ghi số cấu hình lúc đó), nên không kiểm.
"""

import re
from pathlib import Path

from bench.configs import variants
from bench.report import config_count

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "archive" / "2026-11-18_pilot"
DOCS = [
    "README.md",
    "demo/docs/KICH_BAN_DEMO.md",
    "readguard/README.md",
    "archive/2026-11-18_pilot/BAO_CAO_BENCHMARK.md",
]
# "40 cấu hình × 20 seed", "40 cấu hình vào bench/configs/": nói về toàn bộ bộ cấu hình ("1 cấu hình × 1 seed" thì không)
TOTAL = re.compile(r"(\d+) cấu hình (?:× 20 seed|vào `?bench/configs)")


def test_dem_tu_bench_configs():
    total, base = config_count(ARCHIVE / "configs")
    assert total == len(list((ARCHIVE / "configs").glob("*.yaml")))
    assert base == len(variants())
    assert total == base + 2  # hai cấu hình nghĩa hỗn hợp của M14


def test_tai_lieu_ghi_dung_so_cau_hinh():
    total, _ = config_count(ARCHIVE / "configs")
    seen = []
    for name in DOCS:
        for m in TOTAL.finditer((ROOT / name).read_text(encoding="utf-8")):
            seen.append((name, int(m.group(1))))
    assert seen, "không tìm thấy câu nào ghi số cấu hình"
    assert all(n == total for _, n in seen), seen


def test_bao_cao_benchmark_ghi_so_dem_duoc():
    total, base = config_count(ARCHIVE / "configs")
    text = (ARCHIVE / "BAO_CAO_BENCHMARK.md").read_text(encoding="utf-8")
    assert f"| Cấu hình trong `bench/configs/` | {total} ({base} của `variants()`" in text
    assert "chưa commit" not in text
