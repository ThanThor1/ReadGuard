"""Luat kien truc: core/ chi dung thu vien chuan, sqlglot, pyyaml; pipeline/ khong import ContractGate."""

import ast
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "contractgate"
CORE_ALLOWED_THIRD_PARTY = {"sqlglot", "yaml"}


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            mods.add(node.module)
    return mods


def test_core_only_imports_stdlib_sqlglot_yaml():
    bad = []
    for f in (SRC / "core").rglob("*.py"):
        for m in _imports(f):
            top = m.split(".")[0]
            if top == "contractgate":
                if not m.startswith("contractgate.core"):
                    bad.append((f.name, m))
                continue
            if top in sys.stdlib_module_names or top in CORE_ALLOWED_THIRD_PARTY:
                continue
            bad.append((f.name, m))
    assert not bad, f"core/ import thu vien cam: {bad}"


def test_pipeline_does_not_import_contractgate():
    # pipeline/ la he thong co san: chi duoc import trong chinh no (SPEC muc 5).
    bad = []
    for f in (SRC / "pipeline").rglob("*.py"):
        for m in _imports(f):
            if m.startswith("contractgate") and not m.startswith("contractgate.pipeline"):
                bad.append((f.name, m))
    assert not bad, f"pipeline/ khong duoc import contractgate: {bad}"


def test_forbidden_libraries_named_explicitly():
    forbidden = {
        "pyiceberg",
        "trino",
        "psycopg",
        "duckdb",
        "fastapi",
        "httpx",
        "requests",
        "uvicorn",
    }
    for f in (SRC / "core").rglob("*.py"):
        assert not ({m.split(".")[0] for m in _imports(f)} & forbidden), f.name
