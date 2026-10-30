"""Luat kien truc (SPEC 3.3 muc 5): core/ chi dung thu vien chuan, sqlglot, pyyaml; ContractGate khong
import thanh phan nao khac cua repo (demo, cdc, bench), khong biet database nguon, va khong co cau SQL
nao ghi, xoa hay sua du lieu ngoai so sach SQLite cua chinh no. Khong co ngoai le cho cong cu demo."""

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


def _files():
    for f in sorted(SRC.rglob("*.py")):
        yield f.relative_to(SRC).as_posix(), f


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


# ---- SPEC 3.3: san pham doc lap, khong ma demo ------------------------------------------------

OTHER_COMPONENTS = ("cgdemo", "cdc_ingest", "cgbench", "contractgate.pipeline", "psycopg")


def test_no_import_of_other_components():
    bad = [
        (rel, m)
        for rel, f in _files()
        for m in _imports(f)
        if m == "psycopg" or m.startswith(OTHER_COMPONENTS)
    ]
    assert not bad, f"ContractGate import thành phần khác của repo hoặc driver Postgres: {bad}"


# Cau lenh lam doi du lieu. CREATE OR REPLACE bang dau ra bao_cao.* (publish, B9) khong nam trong danh
# sach: do la bang ContractGate tu so huu.
WRITE_SQL = re.compile(
    r"\b(INSERT\s+INTO|DELETE\s+FROM|TRUNCATE|DROP\s+(TABLE|SCHEMA|VIEW)|ALTER\s+TABLE|MERGE\s+INTO"
    r"|UPDATE\s+\w+\s+SET)\b",
    re.IGNORECASE,
)
OWN_LEDGER = "adapters/sqlite_state.py"  # so sach SQLite rieng cua ContractGate (SPEC muc 9)
# Kho gia cho test: nap ban sao snapshot vao DuckDB trong bo nho cua chinh no de chay SQL; khong cham kho
# that nao.
MEMORY_ADAPTER = "adapters/memory.py"


def test_no_data_changing_sql_outside_own_ledger():
    bad = [
        rel
        for rel, f in _files()
        if rel not in (OWN_LEDGER, MEMORY_ADAPTER)
        and WRITE_SQL.search(f.read_text(encoding="utf-8"))
    ]
    assert not bad, f"Câu SQL ghi/xóa/sửa dữ liệu ngoài sổ sách của ContractGate: {bad}"


def test_memory_adapter_writes_only_its_private_duckdb_copy():
    text = (SRC / MEMORY_ADAPTER).read_text(encoding="utf-8")
    hits = [m.group(0) for m in WRITE_SQL.finditer(text)]
    assert hits == ["INSERT INTO"] and "con = duckdb.connect()" in text


def test_ledger_sql_only_touches_own_tables():
    from contractgate.adapters.sqlite_state import TABLES

    text = (SRC / OWN_LEDGER).read_text(encoding="utf-8")
    targets = {
        m.group(2).lower()
        for m in re.finditer(r"\b(INSERT\s+INTO|DELETE\s+FROM|UPDATE)\s+(\w+)", text, re.I)
    }
    targets.discard("t")  # vong lap `DELETE FROM {t}` cua reset() chay tren TABLES
    targets.discard("set")  # `ON CONFLICT ... DO UPDATE SET` cua lenh upsert, khong phai ten bang
    assert targets <= set(TABLES), targets - set(TABLES)


DEMO_NAMES = (
    "reset_source",
    "reset_pipeline",
    "apply_source_fix",
    "send_batch",
    "source_db",
    "truth_db",
    "pipeline_ctl",
    "drop_report_tables",
    "/api/batch",
    "/api/reset",
    "/api/sim",
)


def test_no_demo_tools_in_product():
    bad = [
        (rel, n) for rel, f in _files() for n in DEMO_NAMES if n in f.read_text(encoding="utf-8")
    ]
    web = SRC / "web"
    bad += [
        (p.relative_to(SRC).as_posix(), n)
        for p in web.rglob("*")
        if p.is_file()
        for n in ("data-batch", "data-srcfix", "btn-reset", "/api/batch", "/api/reset", "/api/sim")
        if n in p.read_text(encoding="utf-8")
    ]
    assert not bad, f"Công cụ demo nằm trong ContractGate: {bad}"


def test_review_gate_publish_only_import_contractgate_and_stdlib():
    for rel in ("review.py", "gate.py", "publish.py"):
        for m in _imports(SRC / rel):
            top = m.split(".")[0]
            assert top == "contractgate" or top in sys.stdlib_module_names, (rel, m)
