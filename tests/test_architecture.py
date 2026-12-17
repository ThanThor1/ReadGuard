"""Quy ước để code dễ đọc và tách bạch, biến thành test để không bị xói mòn dần (ARCHITECTURE.md).

Bốn folder: `readguard/` (sản phẩm), `bench/` (benchmark), `demo/` (demo), `tests/`. Chiều phụ thuộc chỉ đi một hướng:
demo → bench → readguard. Sản phẩm không biết benchmark và demo tồn tại.
"""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ["readguard", "bench", "demo"]
# Mỗi package được import những package nào của repo.
ALLOWED = {"readguard": set(), "bench": {"readguard"}, "demo": {"readguard", "bench"}}
OVERVIEW_MAX_LINES = 250


def _modules(pkg: str) -> list[Path]:
    return sorted(
        p
        for p in (ROOT / pkg).rglob("*.py")
        if p.name != "__init__.py" and not {"runs", "cache"} & set(p.relative_to(ROOT).parts)
    )


def _imports(p: Path) -> set[str]:
    out = set()
    for node in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.add(node.module)
    return out


def test_phu_thuoc_chi_di_mot_chieu():
    """readguard không import bench hay demo; bench không import demo."""
    bad = []
    for pkg in PACKAGES:
        for p in _modules(pkg):
            for mod in _imports(p):
                top = mod.split(".")[0]
                if top in PACKAGES and top != pkg and top not in ALLOWED[pkg]:
                    bad.append(f"{p.relative_to(ROOT)} import {mod}")
    assert not bad, bad


def test_ban_do_code_liet_ke_moi_module():
    """Mỗi module có một dòng trong bản đồ của ARCHITECTURE.md; thêm file thì thêm dòng."""
    doc = (ROOT / "ARCHITECTURE.md").read_text(encoding="utf-8")
    missing = [
        str(p.relative_to(ROOT))
        for pkg in PACKAGES
        for p in _modules(pkg)
        if f"`{p.relative_to(ROOT)}`" not in doc
    ]
    assert not missing, f"Thiếu trong bản đồ ARCHITECTURE.md: {missing}"


def test_khong_dung_random_toan_cuc():
    """SPEC §0.2: mọi lựa chọn ngẫu nhiên đi qua numpy.random.Generator có seed tường minh."""
    bad = [
        str(p.relative_to(ROOT))
        for pkg in PACKAGES
        for p in _modules(pkg)
        if "random" in _imports(p)
    ]
    assert not bad


def test_tong_quan_dung_tren_cung():
    """Trong mỗi package, file chi tiết không gọi ngược lên overview.py của chính package đó."""
    entry = {"bench/cli.py"}  # lệnh đầu vào được gọi file tổng quan
    bad = [
        rel
        for pkg in ("readguard", "bench")
        for p in _modules(pkg)
        if (rel := str(p.relative_to(ROOT))) not in entry | {f"{pkg}/overview.py"}
        and f"{pkg}.overview" in _imports(p)
    ]
    assert not bad, bad


def test_tong_quan_doc_duoc_trong_mot_lan():
    for pkg in ("readguard", "bench"):
        n = len((ROOT / pkg / "overview.py").read_text(encoding="utf-8").splitlines())
        assert n <= OVERVIEW_MAX_LINES, (
            f"{pkg}/overview.py dài {n} dòng; chuyển chi tiết ra file riêng"
        )


def test_thu_vien_web_chi_o_cg_web():
    """SPEC §19.5: fastapi, uvicorn, jinja2 chỉ ở extra `readguard[web]`; ngoài `readguard/web/` không module nào import chúng,
    nên gói lõi, benchmark và demo chạy được khi chưa cài extra này."""
    web = {"fastapi", "uvicorn", "jinja2", "starlette"}
    bad = [
        str(p.relative_to(ROOT))
        for pkg in PACKAGES
        for p in _modules(pkg)
        if not str(p.relative_to(ROOT)).startswith("readguard/web/")
        and {m.split(".")[0] for m in _imports(p)} & web
    ]
    assert not bad, bad


TPCH_NAMES = re.compile(r"\b(lineitem|orders|partsupp|supplier|l_[a-z]+|o_[a-z]+|p_[a-z]+)\b")


def _docstrings(tree) -> set[int]:
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                out.add(id(body[0].value))
    return out


def test_san_pham_khong_chua_ten_tpch():
    """SPEC §20: `readguard/` là sản phẩm dùng cho mọi bộ dữ liệu; tên bảng, cột chỉ đến từ file cấu hình. Chuỗi trong code
    (trừ docstring, nơi được lấy TPC-H làm ví dụ) không được chứa tên bảng hay cột của TPC-H."""
    bad = []
    for p in _modules("readguard"):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        doc = _docstrings(tree)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in doc
            ):
                m = TPCH_NAMES.search(node.value)
                if m:
                    bad.append(f"{p.relative_to(ROOT)}:{node.lineno}: {m.group(0)}")
    assert not bad, bad
