"""Demo là thành phần riêng (SPEC 3.3 mục 5): dùng ContractGate chỉ như thư viện CHỈ ĐỌC và qua HTTP API.

Và hai bản chép phải khớp: cấu hình 5 báo cáo (demo/config <-> contractgate/tests/fixtures) và các hàm
thuần của bộ sinh (cgdemo/nguon.py <-> contractgate/tests/du_lieu.py), để ma trận 8.3 đo ở test của sản
phẩm vẫn đúng cho dữ liệu của demo.
"""

import ast
from pathlib import Path

DEMO = Path(__file__).resolve().parents[1]
REPO = DEMO.parent
SRC = DEMO / "src" / "cgdemo"
# Phần của ContractGate demo được dùng: đọc kho, phân tích SQL (baseline B4), kiểu dữ liệu.
ALLOWED = (
    "contractgate.adapters.iceberg_trino",
    "contractgate.core.lineage",
    "contractgate.core.model",
)


def _imports(path: Path) -> set[str]:
    """Tên đầy đủ của thứ được import: `from contractgate.core import lineage` -> contractgate.core.lineage."""
    mods = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            mods |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            mods |= {f"{node.module}.{a.name}" for a in node.names}
    return mods


def test_demo_uses_contractgate_read_only():
    bad = [
        (f.name, m)
        for f in SRC.rglob("*.py")
        for m in _imports(f)
        if m.startswith("contractgate") and not m.startswith(ALLOWED)
    ]
    assert not bad, f"cgdemo chỉ được dùng {ALLOWED} và HTTP API của ContractGate: {bad}"


def test_report_config_copies_match():
    fixtures = REPO / "contractgate" / "tests" / "fixtures"
    files = sorted(
        p.relative_to(DEMO / "config") for p in (DEMO / "config").rglob("*") if p.is_file()
    )
    assert files == sorted(p.relative_to(fixtures) for p in fixtures.rglob("*") if p.is_file())
    for rel in files:
        assert (DEMO / "config" / rel).read_bytes() == (fixtures / rel).read_bytes(), rel


def _defs(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text)
    out = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            out[node.name] = ast.get_source_segment(text, node)
        elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            out[node.targets[0].id] = ast.get_source_segment(text, node)
    return out


def test_generator_pure_functions_match_product_test_copy():
    ours = _defs(SRC / "nguon.py")
    copy = _defs(REPO / "contractgate" / "tests" / "du_lieu.py")
    for name, src in copy.items():
        assert ours.get(name) == src, (
            f"{name} khác giữa cgdemo/nguon.py và contractgate/tests/du_lieu.py"
        )
