"""Luat kien truc: core/ chi dung thu vien chuan, sqlglot, pyyaml; pipeline/ khong import ContractGate."""

import ast
import re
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


# ---- SPEC 3.2 muc 15.2 viec 1: ContractGate khong ghi vao database nguon ----------------------
# Ngoai le duy nhat la cong cu demo (lenh reset, nut lo, nut mo phong doi nguon): di qua pipeline/
# (dong vai ung dung ben ngoai) va chi duoc goi tu adapters/pipeline_ctl.py.

PIPELINE_CALLER = "adapters/pipeline_ctl.py"
# Module khac duoc lay tu pipeline/ dung cac ten khong cham database (cau hinh, ham sinh du lieu).
PIPELINE_PURE_NAMES = {
    "truth.py": {"PgConfig"},
    "bench/timeline.py": {"FIRST_DAY", "make_batch"},
}
WRITE_SQL = re.compile(r"\b(INSERT\s+INTO|UPDATE|DELETE\s+FROM|TRUNCATE)\s+orders\b", re.I)


def _contractgate_files():
    for f in SRC.rglob("*.py"):
        rel = f.relative_to(SRC).as_posix()
        if not rel.startswith("pipeline/"):
            yield rel, f


def test_no_write_sql_to_orders_outside_pipeline():
    bad = [rel for rel, f in _contractgate_files() if WRITE_SQL.search(f.read_text("utf-8"))]
    assert not bad, f"Câu lệnh ghi vào bảng orders ngoài pipeline/: {bad}"


def test_only_pipeline_ctl_calls_into_pipeline():
    bad = []
    for rel, f in _contractgate_files():
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
                "contractgate.pipeline"
            ):
                names = {a.name for a in node.names}
                if rel == PIPELINE_CALLER:
                    continue
                if not names <= PIPELINE_PURE_NAMES.get(rel, set()):
                    bad.append((rel, node.module, sorted(names)))
            elif isinstance(node, ast.Import) and any(
                a.name.startswith("contractgate.pipeline") for a in node.names
            ):
                bad.append((rel, [a.name for a in node.names]))
    assert not bad, f"Chỉ {PIPELINE_CALLER} được gọi vào pipeline/: {bad}"


def test_source_database_named_only_in_pipeline():
    bad = [rel for rel, f in _contractgate_files() if "source_db" in f.read_text("utf-8")]
    assert not bad, f"Chỉ pipeline/ được biết database nguồn: {bad}"


def test_postgres_driver_only_in_truth():
    # truth.py doc database `truth` (dap an, chi de chung minh); ngoai no khong module nao mo Postgres.
    users = sorted(
        rel
        for rel, f in _contractgate_files()
        if any(m.split(".")[0] == "psycopg" for m in _imports(f))
    )
    assert users == ["truth.py"], users
    text = (SRC / "truth.py").read_text("utf-8")
    assert "truth_db" in text and "source_db" not in text


def test_review_and_gate_never_reach_source():
    for rel in ("review.py", "gate.py", "publish.py"):
        mods = _imports(SRC / rel)
        assert not any(
            m.startswith(("contractgate.pipeline", "contractgate.adapters.pipeline_ctl", "psycopg"))
            for m in mods
        ), (rel, mods)
    assert not (SRC / "adapters" / "source_pg.py").exists()
