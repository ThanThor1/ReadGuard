"""Biến thể: các cách nhìn dữ liệu mà một báo cáo có thể chạy trên đó (SPEC §6, §10.1).

Mục đích: cổng cần so kết quả của cùng một báo cáo trên nhiều cách nhìn dữ liệu (đầy đủ, đã hoàn tác, dưới từng
giả thuyết) mà không sửa SQL của báo cáo. Nên mỗi biến thể là một schema DuckDB chứa view `lineitem` và `orders` có
đúng cột như bảng TPC-H gốc; báo cáo chạy với `SET search_path = '<schema>,main'` (`engines/duck.py`), SQL giữ nguyên.
View tính từ trạng thái tăng dần (`incremental.py`), nên luôn phản ánh lô mới nhất.

Trong luồng: `ContractGate.__init__` tạo bốn view cố định (`create_static_views`); `ContractGate.ensure_hyp_views`
tạo view giả thuyết khi có sự cố; `decide_core` hỏi kết quả trên từng biến thể theo tên.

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
    """Tên schema hợp lệ cho giả thuyết `<cột>:<tên>`: ký tự lạ thành `_`, ví dụ `l_returnflag:as:R` →
    `v_hyp_l_returnflag_as_R`."""
    return "v_hyp_" + re.sub(r"[^0-9A-Za-z]+", "_", name).strip("_")


def schema_of(variant: str) -> str:
    """Tên biến thể → tên schema chứa view của nó (ví dụ `revert_event` → `v_revert_event`)."""
    if variant.startswith("hyp:"):
        return hyp_schema(variant[4:])
    return VARIANT_SCHEMA[variant]


def _cast(expr: str, column: str) -> str:
    """Ép biểu thức thay thế về đúng kiểu của cột, để view giả thuyết có cùng kiểu cột với bảng gốc."""
    return f"CAST(({expr}) AS {S.types('lineitem')[column]})"


def revert_select() -> str:
    """SQL của V_revert, hoàn tác theo cột (§6): ở dòng có cờ nghi lỗi, cột nghi lỗi lấy giá trị sạch gần nhất
    (`lastclean`); không có giá trị sạch nào (khóa sinh ra đã lỗi) thì loại cả khóa. Các cột khác giữ nguyên, nên
    có thể ra tổ hợp không có thật khi sự kiện lỗi đổi nhiều cột (xem ví dụ ở `incremental.py`)."""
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
    """SQL của V_drop (đối chứng ngây thơ): bỏ hẳn mọi dòng có cờ nghi lỗi ở bất kỳ cột nào."""
    where = " AND ".join(f"NOT {S.sus_col(c)}" for c in S.MONITORED)
    return f"SELECT {S.col_list('lineitem')} FROM main.dirty_cur_lineitem WHERE {where}"


def hyp_select(column: str, kind: str, sql_expr: str | None) -> str:
    """SQL của V_hyp (§6): dòng có sự kiện mới nhất nghi lỗi ở cột `column` được thay theo giả thuyết.

    `kind`: `drop` bỏ dòng nghi lỗi; `keep` giữ nguyên (giả thuyết "giá trị lạ là đúng"); còn lại thay cột bằng
    `sql_expr` (ví dụ `'R'`, `ROUND({col}/1000, 2)`), chỉ ở dòng nghi lỗi.
    """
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
    """Tạo (hoặc thay) một biến thể: schema `schema` gồm view `lineitem` và `orders` (báo cáo chạy với search_path
    trỏ vào đây)."""
    con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
    con.execute(f"CREATE OR REPLACE VIEW {schema}.lineitem AS {lineitem_sql}")
    con.execute(f"CREATE OR REPLACE VIEW {schema}.orders AS {orders_sql}")


def create_static_views(con) -> None:
    """Tạo bốn biến thể không phụ thuộc sự cố: full và ba khung nhìn sạch. Là view nên tạo một lần (trong
    `ContractGate.__init__`), lô nào cũng đúng."""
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
    """Tạo biến thể cho giả thuyết `name` trên cột `column` (xem `hyp_select`); trả tên schema."""
    schema = schema_of(hyp_variant(column, name))
    create_variant(
        con,
        schema,
        hyp_select(column, kind, sql_expr),
        f"SELECT {S.col_list('orders')} FROM main.dirty_cur_orders",
    )
    return schema
