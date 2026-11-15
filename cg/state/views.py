"""Biến thể: các cách nhìn dữ liệu mà một báo cáo có thể chạy trên đó (SPEC §6, §10.1).

Mục đích: cổng cần so kết quả của cùng một báo cáo trên nhiều cách nhìn dữ liệu (đầy đủ, đã hoàn tác, dưới từng
giả thuyết) mà không sửa SQL của báo cáo. Nên mỗi biến thể là một schema DuckDB chứa một view cho mỗi bảng nguồn có
đúng cột như bảng gốc; báo cáo chạy với `SET search_path = '<schema>,main'` (`engines/duck.py`), SQL giữ nguyên.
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

import hashlib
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
    """Tên schema hợp lệ cho giả thuyết `<cột>:<tên>`: ký tự lạ thành `_`, ví dụ `channel:as:web` →
    `v_hyp_channel_as_web`. Tên có ký tự ngoài chữ, số và `_ : . + -` (giá trị dữ liệu như `in store`, `O'Brien`)
    được thêm 8 ký tự băm, để hai giá trị khác nhau không trùng một schema."""
    base = "v_hyp_" + re.sub(r"[^0-9A-Za-z]+", "_", name).strip("_")
    if re.fullmatch(r"[0-9A-Za-z_:.+-]*", name):
        return base
    return f"{base}_{hashlib.sha1(name.encode('utf-8')).hexdigest()[:8]}"


def schema_of(variant: str) -> str:
    """Tên biến thể → tên schema chứa view của nó (ví dụ `revert_event` → `v_revert_event`)."""
    if variant.startswith("hyp:"):
        return hyp_schema(variant[4:])
    return VARIANT_SCHEMA[variant]


def _cast(expr: str, column: str) -> str:
    """Ép biểu thức thay thế về đúng kiểu của cột, để view giả thuyết có cùng kiểu cột với bảng gốc."""
    return f"CAST(({expr}) AS {S.types(S.MONITORED_TABLE)[column]})"


def revert_select() -> str:
    """SQL của V_revert, hoàn tác theo cột (§6): ở dòng có cờ nghi lỗi, cột nghi lỗi lấy giá trị sạch gần nhất
    (`lastclean`); không có giá trị sạch nào (khóa sinh ra đã lỗi) thì loại cả khóa. Các cột khác giữ nguyên, nên
    có thể ra tổ hợp không có thật khi sự kiện lỗi đổi nhiều cột (xem ví dụ ở `incremental.py`)."""
    T = S.MONITORED_TABLE
    keys = S.KEYS[T]
    sel = []
    for c in S.names(T):
        if c in S.MONITORED:
            sel.append(f"CASE WHEN la.{S.sus_col(c)} THEN lc.{c} ELSE la.{c} END AS {c}")
        else:
            sel.append(f"la.{c}")
    where = " AND ".join(
        f"NOT (la.{S.sus_col(c)} AND NOT coalesce(lc.{S.has_col(c)}, false))" for c in S.MONITORED
    )
    on = " AND ".join(f"la.{k} = lc.{k}" for k in keys)
    return (
        f"SELECT {', '.join(sel)} FROM main.{S.cur_table('dirty', T)} la "
        f"LEFT JOIN main.{S.LASTCLEAN} lc ON {on} WHERE {where}"
    )


def drop_select() -> str:
    """SQL của V_drop (đối chứng ngây thơ): bỏ hẳn mọi dòng có cờ nghi lỗi ở bất kỳ cột nào."""
    T = S.MONITORED_TABLE
    where = " AND ".join(f"NOT {S.sus_col(c)}" for c in S.MONITORED)
    return f"SELECT {S.col_list(T)} FROM main.{S.cur_table('dirty', T)} WHERE {where}"


def hyp_select(column: str, kind: str, sql_expr: str | None) -> str:
    """SQL của V_hyp (§6): dòng có sự kiện mới nhất nghi lỗi ở cột `column` được thay theo giả thuyết.

    `kind`: `drop` bỏ dòng nghi lỗi; `keep` giữ nguyên (giả thuyết "giá trị lạ là đúng"); còn lại thay cột bằng
    `sql_expr` (ví dụ `'R'`, `ROUND({col}/1000, 2)`), chỉ ở dòng nghi lỗi.
    """
    T = S.MONITORED_TABLE
    cur = f"main.{S.cur_table('dirty', T)}"
    sus = S.sus_col(column)
    if kind == "drop":
        return f"SELECT {S.col_list(T)} FROM {cur} WHERE NOT {sus}"
    if kind == "keep" or sql_expr is None:
        return f"SELECT {S.col_list(T)} FROM {cur}"
    expr = _cast(sql_expr.replace("{col}", column), column)
    sel = [
        f"CASE WHEN {sus} THEN {expr} ELSE {c} END AS {c}" if c == column else c for c in S.names(T)
    ]
    return f"SELECT {', '.join(sel)} FROM {cur}"


def current_views() -> dict[str, str]:
    """SQL của mọi bảng nguồn ở trạng thái hiện tại (luồng bẩn): bảng giám sát trước, rồi các bảng còn lại."""
    T = S.MONITORED_TABLE
    order = [T] + [t for t in S.LOGGED_TABLES if t != T]
    return {t: f"SELECT {S.col_list(t)} FROM main.{S.cur_table('dirty', t)}" for t in order}


def create_variant(con, schema: str, sqls: dict[str, str]) -> None:
    """Tạo (hoặc thay) một biến thể: schema `schema` gồm một view cho mỗi bảng nguồn (báo cáo chạy với search_path
    trỏ vào đây). `sqls[bảng]` là SQL của view; bảng không có trong `sqls` lấy trạng thái hiện tại."""
    con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
    for t, sql in {**current_views(), **sqls}.items():
        con.execute(f"CREATE OR REPLACE VIEW {schema}.{t} AS {sql}")


def create_static_views(con) -> None:
    """Tạo bốn biến thể không phụ thuộc sự cố: full và ba khung nhìn sạch. Là view nên tạo một lần (trong
    `ContractGate.__init__`), lô nào cũng đúng. Chỉ bảng giám sát khác nhau giữa các biến thể."""
    T = S.MONITORED_TABLE
    create_variant(con, "v_full", {})
    create_variant(con, "v_revert", {T: revert_select()})
    create_variant(con, "v_drop", {T: drop_select()})
    create_variant(con, "v_revert_event", {T: f"SELECT {S.col_list(T)} FROM main.{S.REPLAY}"})


# ---- khung nhìn sạch theo phạm vi sự cố (M16, SPEC §23.5) --------------------------------------------------------
def suspects_outside(con, columns: list[str]) -> bool:
    """Có sự kiện nghi lỗi nào ở cột giám sát **ngoài** `columns` không. Không có thì khung nhìn sạch chung (mọi cột)
    đã đúng phạm vi, không cần khung nhìn riêng."""
    marks = ", ".join("?" for _ in columns)
    return bool(
        con.execute(
            f"SELECT 1 FROM main.suspect_events WHERE table_name = ? AND column_name NOT IN ({marks}) LIMIT 1",
            [S.MONITORED_TABLE, *columns],
        ).fetchall()
    )


def scoped_clean_schema(variant: str, columns: list[str]) -> str:
    """Tên schema của khung nhìn sạch `variant` chỉ làm sạch các cột `columns`, ví dụ `v_revert_event__status`."""
    cols = "_".join(re.sub(r"[^0-9A-Za-z]+", "_", c).lower() for c in sorted(columns))
    return f"{VARIANT_SCHEMA[variant]}__{cols}"


def scoped_clean_select(variant: str, columns: list[str]) -> str:
    """SQL của khung nhìn sạch chỉ làm sạch lỗi ở `columns`; dòng chỉ nghi lỗi ở cột khác giữ trạng thái hiện tại.

    Mục đích: khung nhìn sạch chung bỏ qua sự kiện gây lỗi ở **mọi** cột giám sát. Khi hai sự cố mở ở hai cột, báo
    cáo chỉ đọc cột A sẽ mất cả dòng nghi lỗi ở cột B, trái với nguyên tắc "mỗi sự cố xét riêng, sự cố khác giữ
    nguyên trạng thái hiện tại" (§17).

    - `drop`: bỏ dòng có cờ nghi lỗi ở một trong `columns`.
    - `revert_event`: khóa từng có sự kiện nghi lỗi ở một trong `columns` lấy dòng phát lại; khóa khác lấy dòng hiện
      tại. Đúng tuyệt đối khi khóa chỉ nghi lỗi trong `columns` (dòng phát lại chung trùng dòng phát lại riêng).
      Khóa nghi lỗi cả trong lẫn ngoài `columns` vẫn lấy dòng phát lại chung (thận trọng: làm sạch thừa ở cột khác).
    """
    T = S.MONITORED_TABLE
    cur = f"main.{S.cur_table('dirty', T)}"
    if variant == "drop":
        where = " AND ".join(f"NOT {S.sus_col(c)}" for c in columns)
        return f"SELECT {S.col_list(T)} FROM {cur} WHERE {where}"
    if variant != "revert_event":
        raise ValueError(f"Không có khung nhìn sạch theo phạm vi cho biến thể {variant}")
    keys = S.KEYS[T]
    names = ", ".join("'" + c.replace("'", "''") + "'" for c in columns)
    k = (
        f"SELECT DISTINCT {', '.join(f'l.{x}' for x in keys)} FROM main.suspect_events s "
        f"JOIN main.{S.log_table('dirty', T)} l ON l._lsn = s._lsn "
        f"WHERE s.table_name = '{T}' AND s.column_name IN ({names})"
    )
    on = " AND ".join(f"k.{x} = t.{x}" for x in keys)
    return (
        f"WITH k AS ({k}) "
        f"SELECT {S.col_list(T, 't')} FROM main.{S.REPLAY} t WHERE EXISTS (SELECT 1 FROM k WHERE {on}) "
        f"UNION ALL SELECT {S.col_list(T, 't')} FROM {cur} t WHERE NOT EXISTS (SELECT 1 FROM k WHERE {on})"
    )


def create_scoped_clean(con, variant: str, columns: list[str]) -> str:
    """Tạo (một lần là đủ, vì là view) khung nhìn sạch theo phạm vi; trả tên schema."""
    schema = scoped_clean_schema(variant, columns)
    create_variant(con, schema, {S.MONITORED_TABLE: scoped_clean_select(variant, columns)})
    return schema


def clean_schema_for(con, variant: str, columns: list[str]) -> str:
    """Schema của khung nhìn sạch `variant` cho báo cáo đọc sự cố ở `columns` (`ContractGate.decide` gọi).

    Có sự kiện nghi lỗi ở cột giám sát khác (sự cố khác đang mở, hoặc đã được người vận hành xác nhận hợp lệ) thì
    dùng khung nhìn theo phạm vi `v_<variant>__<cột>`, để báo cáo không mất oan những dòng đó; không có thì dùng
    khung nhìn chung như trước M16.
    """
    if not columns or variant not in ("revert_event", "drop"):
        return schema_of(variant)
    if not suspects_outside(con, columns):
        return schema_of(variant)
    return create_scoped_clean(con, variant, columns)


def hyp_variant(column: str, name: str) -> str:
    """Tên biến thể giả thuyết theo cột (v2, C8): `hyp:<cột>:<tên>` → schema `v_hyp_<cột>_<tên>`."""
    return f"hyp:{column}:{name}"


def create_hyp_view(con, name: str, column: str, kind: str, sql_expr: str | None) -> str:
    """Tạo biến thể cho giả thuyết `name` trên cột `column` (xem `hyp_select`); trả tên schema."""
    schema = schema_of(hyp_variant(column, name))
    create_variant(con, schema, {S.MONITORED_TABLE: hyp_select(column, kind, sql_expr)})
    return schema
