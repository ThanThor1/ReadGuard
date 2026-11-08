"""Biến thể: các cách nhìn dữ liệu mà một báo cáo có thể chạy trên đó (SPEC §6, §10.1).

Mỗi biến thể là một schema DuckDB chứa view `lineitem` và `orders` có đúng cột như bảng TPC-H gốc. Báo cáo chạy với
`SET search_path = '<schema>,main'` và SQL không sửa đổi. View tính từ trạng thái tăng dần (`incremental.py`).

| Biến thể | Schema | Nghĩa |
|---|---|---|
| `full` | `v_full` | luồng bẩn đầy đủ: cái người dùng thấy nếu không có cổng |
| `revert` | `v_revert` | khung nhìn sạch, hoàn tác theo cột (§6) |
| `drop` | `v_drop` | khung nhìn sạch, loại dòng nghi lỗi (đối chứng) |
| `revert_event` | `v_revert_event` | khung nhìn sạch, hoàn tác theo sự kiện (§6.4, chiến lược chính) |
| `hyp:<cột>:<tên>` | `v_hyp_<cột>_<tên>` | giả thuyết: giá trị nghi lỗi được thay theo một cách hiểu (§8.2) |
"""

from __future__ import annotations

import re

from cg import schema as S

VARIANT_SCHEMA = {
    "full": "v_full",
    "revert": "v_revert",
    "drop": "v_drop",
    "revert_event": "v_revert_event",  # v2 (C13): hoàn tác theo sự kiện, §6.4
}
# Ba khung nhìn sạch, theo thứ tự của phần dư trong `IncidentStats` (residual, residual_drop, residual_event).
CLEAN_VARIANTS = ["revert", "drop", "revert_event"]


def hyp_schema(name: str) -> str:
    return "v_hyp_" + re.sub(r"[^0-9A-Za-z]+", "_", name).strip("_")


def schema_of(variant: str) -> str:
    if variant.startswith("hyp:"):
        return hyp_schema(variant[4:])
    return VARIANT_SCHEMA[variant]


def _cast(expr: str, column: str) -> str:
    return f"CAST(({expr}) AS {S.types('lineitem')[column]})"


def revert_select() -> str:
    """V_revert (§6): cột nghi lỗi lấy giá trị sạch gần nhất; không có thì loại cả khóa."""
    keys = S.KEYS["lineitem"]
    sel = []
    for c in S.names("lineitem"):
        if c in S.MONITORED:
            sel.append(f"CASE WHEN la.{S.sus_col(c)} THEN lc.{c} ELSE la.{c} END AS {c}")
        else:
            sel.append(f"la.{c}")
    where = " AND ".join(
        f"NOT (la.{S.sus_col(c)} AND NOT coalesce(lc.{S.has_col(c)}, false))" for c in S.MONITORED
    )
    on = " AND ".join(f"la.{k} = lc.{k}" for k in keys)
    return (
        f"SELECT {', '.join(sel)} FROM main.dirty_cur_lineitem la "
        f"LEFT JOIN main.{S.LASTCLEAN} lc ON {on} WHERE {where}"
    )


def drop_select() -> str:
    where = " AND ".join(f"NOT {S.sus_col(c)}" for c in S.MONITORED)
    return f"SELECT {S.col_list('lineitem')} FROM main.dirty_cur_lineitem WHERE {where}"


def hyp_select(column: str, kind: str, sql_expr: str | None) -> str:
    """V_hyp (§6): dòng có sự kiện mới nhất nghi lỗi ở cột `column` được thay bằng f_h(column)."""
    sus = S.sus_col(column)
    if kind == "drop":
        return f"SELECT {S.col_list('lineitem')} FROM main.dirty_cur_lineitem WHERE NOT {sus}"
    if kind == "keep" or sql_expr is None:
        return f"SELECT {S.col_list('lineitem')} FROM main.dirty_cur_lineitem"
    expr = _cast(sql_expr.replace("{col}", column), column)
    sel = [
        f"CASE WHEN {sus} THEN {expr} ELSE {c} END AS {c}" if c == column else c
        for c in S.names("lineitem")
    ]
    return f"SELECT {', '.join(sel)} FROM main.dirty_cur_lineitem"


def create_variant(con, schema: str, lineitem_sql: str, orders_sql: str) -> None:
    """Schema `schema` gồm view `lineitem` và `orders` (báo cáo chạy với search_path trỏ vào đây)."""
    con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
    con.execute(f"CREATE OR REPLACE VIEW {schema}.lineitem AS {lineitem_sql}")
    con.execute(f"CREATE OR REPLACE VIEW {schema}.orders AS {orders_sql}")


def create_static_views(con) -> None:
    """Bốn biến thể không phụ thuộc sự cố: full và ba khung nhìn sạch (view, nên luôn theo trạng thái hiện tại)."""
    dirty_o = f"SELECT {S.col_list('orders')} FROM main.dirty_cur_orders"
    create_variant(
        con, "v_full", f"SELECT {S.col_list('lineitem')} FROM main.dirty_cur_lineitem", dirty_o
    )
    create_variant(con, "v_revert", revert_select(), dirty_o)
    create_variant(con, "v_drop", drop_select(), dirty_o)
    create_variant(
        con, "v_revert_event", f"SELECT {S.col_list('lineitem')} FROM main.{S.REPLAY}", dirty_o
    )


def hyp_variant(column: str, name: str) -> str:
    """Tên biến thể giả thuyết theo cột (v2, C8): `hyp:<cột>:<tên>` → schema `v_hyp_<cột>_<tên>`."""
    return f"hyp:{column}:{name}"


def create_hyp_view(con, name: str, column: str, kind: str, sql_expr: str | None) -> str:
    schema = schema_of(hyp_variant(column, name))
    create_variant(
        con,
        schema,
        hyp_select(column, kind, sql_expr),
        f"SELECT {S.col_list('orders')} FROM main.dirty_cur_orders",
    )
    return schema
