"""Bộ luật đóng băng (SPEC v2 mục 15.0): 4 file giống hệt nội dung ở tag `rules-frozen`.

SPEC 3.3 chuyển mã vào folder `contractgate/`: đường dẫn dưới đây tính từ folder đó khi đọc file hiện tại,
còn `git show <tag>:<duong dan>` tính từ gốc repo, dùng cho đường dẫn cũ ở tag. So NỘI DUNG, không dùng
`git diff <tag> -- <duong dan>` (file chuyển chỗ sẽ bị coi là mới thêm).
"""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]  # folder contractgate/
FROZEN = [
    "src/contractgate/core/drift.py",
    "src/contractgate/core/lineage.py",
    "src/contractgate/core/rules.py",
    "src/contractgate/core/profile.py",
]


def _at_tag(tag: str, path: str) -> bytes | None:
    r = subprocess.run(["git", "show", f"{tag}:{path}"], cwd=ROOT, capture_output=True)
    return r.stdout if r.returncode == 0 else None


@pytest.mark.parametrize("path", FROZEN)
def test_rule_file_identical_to_rules_frozen(path):
    old = _at_tag("rules-frozen", path)
    if old is None:
        pytest.skip("không có git hoặc tag rules-frozen")
    assert (ROOT / path).read_bytes() == old, f"{path} đã đổi so với tag rules-frozen"
