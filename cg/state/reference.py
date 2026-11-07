"""SQL tham chiếu trên toàn bộ log (SPEC §6.1), dùng cho test và cho Trino (M7).

Hai chỗ khác nhau giữa DuckDB và Trino được tách theo dialect, không dựa vào transpile: hàm lấy giá trị tại
`_lsn` lớn nhất (`arg_max_null` / `max_by`) và danh sách cột (luôn liệt kê tường minh, không dùng EXCLUDE).
`arg_max_null` thay cho `arg_max` của mẫu §6.1 vì `arg_max` bỏ qua giá trị NULL (xem DECISIONS.md).
"""

from __future__ import annotations

from cg import schema as S

_ARGMAX = {"duckdb": "arg_max_null", "trino": "max_by"}


def _same(a, b) -> bool:
    return (a is None and b is None) or (a is not None and b is not None and a == b)


def replay_event(R: dict | None, prev: dict | None, op: str, after: dict, sus: set[str]):
    """Một bước của khung nhìn hoàn tác theo sự kiện (§6.4, C13). Trả (R mới, ảnh bẩn mới).

    `R` là dòng phát lại của khóa (None = không có), `prev` là ảnh bẩn ngay trước sự kiện, `sus` là tập cột mà sự
    kiện bị nghi lỗi. D = tập cột sự kiện đổi so với `prev` ('c' thì mọi cột).
    - 'd': xóa R.
    - không nghi lỗi ở cột nào: R = nguyên ảnh sau (sự kiện không nghi lỗi được tin cả dòng);
    - gây lỗi (có cột nghi lỗi thuộc D): bỏ qua, R giữ nguyên;
    - mang lỗi theo (mọi cột nghi lỗi ngoài D): có R thì áp các cột trong D vào R.
    """
    if op == "d":
        return None, None
    cols = S.names("lineitem")
    if op == "c" or prev is None:
        D = set(cols)
    else:
        D = {c for c in cols if not _same(after[c], prev[c])}
    if not sus:
        R = dict(after)
    elif sus & D:
        pass
    elif R is not None:
        R = {**R, **{c: after[c] for c in D}}
    return R, dict(after)


def revert_event_rows(con, batch: int, prefix: str = "") -> list[tuple]:
    """Cài đặt tham chiếu của V_revert_event(B) bằng Python trên toàn bộ log bẩn ≤ B (chỉ dùng cho test).
    Trả các dòng (đúng thứ tự cột lineitem), sắp theo khóa."""
    cols = S.names("lineitem")
    sus: dict[int, set[str]] = {}
    for lsn, col in con.execute(
        f"SELECT _lsn, column_name FROM {prefix}suspect_events WHERE table_name = 'lineitem'"
    ).fetchall():
        sus.setdefault(int(lsn), set()).add(col)
    R: dict[tuple, dict | None] = {}
    prev: dict[tuple, dict | None] = {}
    for r in con.execute(
        f"SELECT {', '.join(cols)}, _lsn, _op FROM {prefix}{S.log_table('dirty', 'lineitem')} "
        f"WHERE _batch_id <= {int(batch)} ORDER BY _lsn"
    ).fetchall():
        after = dict(zip(cols, r[: len(cols)], strict=True))
        key = (after["l_orderkey"], after["l_linenumber"])
        R[key], prev[key] = replay_event(
            R.get(key), prev.get(key), r[-1], after, sus.get(int(r[-2]), set())
        )
    return sorted(tuple(v[c] for c in cols) for v in R.values() if v is not None)


def _cols(table: str, alias: str = "") -> str:
    p = f"{alias}." if alias else ""
    return ", ".join(f"{p}{c}" for c in S.names(table))


def _keys(table: str) -> str:
    return ", ".join(S.KEYS[table])


def current_sql(
    stream: str, table: str, batch: int, prefix: str = "", dialect: str = "duckdb"
) -> str:
    """V_current(stream, B): sự kiện mới nhất của mỗi khóa; là 'd' thì khóa không có mặt."""
    log = prefix + S.log_table(stream, table)
    return (
        f"SELECT {_cols(table)} FROM ("
        f"SELECT {_cols(table)}, _op, row_number() OVER (PARTITION BY {_keys(table)} "
        f"ORDER BY _lsn DESC) AS _rn FROM {log} WHERE _batch_id <= {int(batch)}"
        f") t WHERE _rn = 1 AND _op <> 'd'"
    )


def _events(batch: int, prefix: str) -> str:
    """CTE `ev` (sự kiện bẩn ≤ B kèm cờ nghi lỗi từng cột) và `ev2` (chỉ từ lần xóa cuối của khóa)."""
    flags = ", ".join(f"bool_or(column_name = '{c}') AS {S.sus_col(c)}" for c in S.MONITORED)
    sus = ", ".join(f"coalesce(s.{S.sus_col(c)}, false) AS {S.sus_col(c)}" for c in S.MONITORED)
    sus_names = ", ".join(S.sus_col(c) for c in S.MONITORED)
    keys = S.KEYS["lineitem"]
    on = " AND ".join(f"ev.{k} = d.{k}" for k in keys)
    return (
        f"s AS (SELECT _lsn, {flags} FROM {prefix}suspect_events "
        f"WHERE table_name = 'lineitem' GROUP BY _lsn), "
        f"ev AS (SELECT {_cols('lineitem', 'l')}, l._batch_id, l._lsn, l._op, {sus} "
        f"FROM {prefix}dirty_lineitem_log l LEFT JOIN s ON s._lsn = l._lsn "
        f"WHERE l._batch_id <= {int(batch)}), "
        f"last_del AS (SELECT {_keys('lineitem')}, MAX(_lsn) AS del_lsn FROM ev "
        f"WHERE _op = 'd' GROUP BY {_keys('lineitem')}), "
        f"ev2 AS (SELECT {_cols('lineitem', 'ev')}, ev._lsn, ev._op, "
        f"{', '.join('ev.' + S.sus_col(c) for c in S.MONITORED)} FROM ev "
        f"LEFT JOIN last_del d ON {on} WHERE d.del_lsn IS NULL OR ev._lsn >= d.del_lsn), "
        f"latest AS (SELECT {_cols('lineitem')}, {sus_names} FROM ("
        f"SELECT ev2.*, row_number() OVER (PARTITION BY {_keys('lineitem')} "
        f"ORDER BY _lsn DESC) AS _rn FROM ev2) x WHERE _rn = 1 AND _op <> 'd')"
    )


def revert_sql(batch: int, prefix: str = "", dialect: str = "duckdb") -> str:
    """V_revert(B) (§6): khung nhìn sạch trên luồng bẩn."""
    am = _ARGMAX[dialect]
    keys = S.KEYS["lineitem"]
    lcs, joins, sel, where = [], [], [], []
    for i, c in enumerate(S.MONITORED):
        a = f"lc{i}"
        lcs.append(
            f"{a} AS (SELECT {_keys('lineitem')}, {am}({c}, _lsn) AS v FROM ev2 "
            f"WHERE _op <> 'd' AND NOT {S.sus_col(c)} GROUP BY {_keys('lineitem')})"
        )
        on = " AND ".join(f"la.{k} = {a}.{k}" for k in keys)
        joins.append(f"LEFT JOIN {a} ON {on}")
        where.append(f"NOT (la.{S.sus_col(c)} AND {a}.{keys[0]} IS NULL)")
    for c in S.names("lineitem"):
        if c in S.MONITORED:
            a = f"lc{S.MONITORED.index(c)}"
            sel.append(f"CASE WHEN la.{S.sus_col(c)} THEN {a}.v ELSE la.{c} END AS {c}")
        else:
            sel.append(f"la.{c}")
    return (
        f"WITH {_events(batch, prefix)}, {', '.join(lcs)} "
        f"SELECT {', '.join(sel)} FROM latest la {' '.join(joins)} WHERE {' AND '.join(where)}"
    )


def drop_sql(batch: int, prefix: str = "", dialect: str = "duckdb") -> str:
    """V_drop(B): V_current(dirty, B) bỏ mọi khóa có sự kiện mới nhất nghi lỗi ở bất kỳ cột nào."""
    where = " AND ".join(f"NOT {S.sus_col(c)}" for c in S.MONITORED)
    return f"WITH {_events(batch, prefix)} SELECT {_cols('lineitem')} FROM latest WHERE {where}"


def hyp_sql(
    batch: int,
    column: str,
    kind: str,
    sql_expr: str | None,
    prefix: str = "",
    dialect: str = "duckdb",
) -> str:
    """V_hyp(h, B): dòng có sự kiện mới nhất nghi lỗi ở `column` được thay bằng f_h(column)."""
    sus = S.sus_col(column)
    base = f"WITH {_events(batch, prefix)} "
    if kind == "drop":
        return base + f"SELECT {_cols('lineitem')} FROM latest WHERE NOT {sus}"
    if kind == "keep" or sql_expr is None:
        return base + f"SELECT {_cols('lineitem')} FROM latest"
    typ = S.types("lineitem")[column]
    expr = f"CAST(({sql_expr.replace('{col}', column)}) AS {typ})"
    sel = [
        f"CASE WHEN {sus} THEN {expr} ELSE {c} END AS {c}" if c == column else c
        for c in S.names("lineitem")
    ]
    return base + f"SELECT {', '.join(sel)} FROM latest"
