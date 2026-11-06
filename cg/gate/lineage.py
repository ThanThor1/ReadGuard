"""Lineage (SPEC §8.1): báo cáo đọc (bảng, cột) nào, bằng sqlglot."""

from __future__ import annotations

from functools import lru_cache

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import traverse_scope


def columns_read(sql: str, schema: dict[str, dict[str, str]]) -> set[tuple[str, str]]:
    """Tập (bảng_gốc, cột) mà truy vấn đọc ở bất kỳ mệnh đề nào (SELECT, WHERE, JOIN, GROUP BY,
    HAVING, ORDER BY, CASE, hàm cửa sổ). Dùng sqlglot.optimizer.qualify với schema để giải
    alias, CTE, subquery và mở rộng *. COUNT(*) không đọc cột nào."""
    tree = qualify(sqlglot.parse_one(sql, dialect="duckdb"), schema=schema, dialect="duckdb")
    out: set[tuple[str, str]] = set()
    # Mỗi scope (truy vấn chính, CTE, subquery) chỉ ghi cột mà nguồn của nó là bảng gốc; cột tham chiếu tới
    # CTE/subquery đã được tính ở scope bên trong, nơi cột đó được đọc từ bảng gốc.
    for scope in traverse_scope(tree):
        for col in scope.columns:
            src = scope.sources.get(col.table)
            if isinstance(src, exp.Table):
                out.add((src.name.lower(), col.name.lower()))
    return out


def _freeze(schema: dict[str, dict[str, str]]) -> tuple:
    return tuple(sorted((t, tuple(sorted(c.items()))) for t, c in schema.items()))


@lru_cache(maxsize=4096)
def _cached(sql: str, frozen: tuple) -> frozenset:
    schema = {t: dict(cols) for t, cols in frozen}
    return frozenset(columns_read(sql, schema))


def columns_read_cached(sql: str, schema: dict[str, dict[str, str]]) -> frozenset:
    return _cached(sql, _freeze(schema))
