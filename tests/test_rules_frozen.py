"""Bo luat dong bang (SPEC v2 muc 15.0): 4 file giong het noi dung o tag `rules-frozen`."""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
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
