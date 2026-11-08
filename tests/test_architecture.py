"""Quy ước để code dễ đọc, biến thành test để không bị xói mòn dần (ARCHITECTURE.md)."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CG = ROOT / "cg"
# Lệnh đầu vào: chỉ các file này được gọi lên file tổng quan.
ENTRY_POINTS = {"cg/cli.py", "cg/bench/demo.py", "cg/engines/trino.py"}
OVERVIEW_MAX_LINES = 250


def _modules() -> list[Path]:
    return sorted(p for p in CG.rglob("*.py") if p.name != "__init__.py")


def _imports(p: Path) -> set[str]:
    out = set()
    for node in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.add(node.module)
    return out


def test_ban_do_code_liet_ke_moi_module():
    """Mỗi module của cg/ có một dòng trong bản đồ của ARCHITECTURE.md; thêm file thì thêm dòng."""
    doc = (ROOT / "ARCHITECTURE.md").read_text(encoding="utf-8")
    missing = [
        str(p.relative_to(ROOT)) for p in _modules() if f"`{p.relative_to(ROOT)}`" not in doc
    ]
    assert not missing, f"Thiếu trong bản đồ ARCHITECTURE.md: {missing}"


def test_khong_dung_random_toan_cuc():
    """SPEC §0.2: mọi lựa chọn ngẫu nhiên đi qua numpy.random.Generator có seed tường minh."""
    bad = [str(p.relative_to(ROOT)) for p in _modules() if "random" in _imports(p)]
    assert not bad


def test_tong_quan_dung_tren_cung():
    """File chi tiết không gọi ngược lên overview.py; chỉ lệnh đầu vào mới gọi."""
    bad = [
        rel
        for p in _modules()
        if (rel := str(p.relative_to(ROOT))) not in ENTRY_POINTS | {"cg/overview.py"}
        and "cg.overview" in _imports(p)
    ]
    assert not bad, f"Chỉ {sorted(ENTRY_POINTS)} được import cg.overview, nhưng có: {bad}"


def test_tong_quan_doc_duoc_trong_mot_lan():
    n = len((CG / "overview.py").read_text(encoding="utf-8").splitlines())
    assert n <= OVERVIEW_MAX_LINES, (
        f"overview.py dài {n} dòng; chuyển chi tiết sang file của bước đó"
    )
