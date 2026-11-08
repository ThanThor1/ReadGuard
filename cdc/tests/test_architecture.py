"""Bộ nạp CDC là thành phần riêng (SPEC 3.3 mục 5): không import ContractGate, demo hay bench."""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "cdc_ingest"


def test_cdc_imports_nothing_from_other_components():
    bad = []
    for f in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                mods = [node.module]
            bad += [
                (f.name, m) for m in mods if m.startswith(("contractgate", "cgdemo", "cgbench"))
            ]
    assert not bad, bad
