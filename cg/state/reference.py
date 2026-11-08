"""SQL tham chiếu (SPEC §6.1): mỗi khung nhìn tính thẳng từ toàn bộ nhật ký tới lô B, bằng một câu SQL.

Mục đích: định nghĩa "đúng" của từng khung nhìn, viết gọn trong một câu SQL không cần trạng thái. Dùng ở hai chỗ:
- trên Trino (`engines/trino.py`): view của mỗi lô là SQL tham chiếu với B cố định, đọc nhật ký trong Iceberg;
- trong test: kiểm cài đặt tăng dần (`incremental.py`) cho cùng tập dòng ở mọi lô.

Ở đây cũng có `replay_event`, luật một bước của hoàn tác theo sự kiện (§6.4), dùng chung cho cài đặt tăng dần.

Hai chỗ khác nhau giữa DuckDB và Trino được tách theo dialect, không dựa vào transpile: hàm lấy giá trị tại
`_lsn` lớn nhất (`arg_max_null` / `max_by`) và danh sách cột (luôn liệt kê tường minh, không dùng EXCLUDE).
`arg_max_null` thay cho `arg_max` của mẫu §6.1 vì `arg_max` bỏ qua giá trị NULL (xem DECISIONS.md).
"""

from __future__ import annotations

from cg import schema as S

_ARGMAX = {"duckdb": "arg_max_null", "trino": "max_by"}


def replay_event(R: dict | None, prev: dict | None, op: str, after: dict, sus: set[str]):
    """Một bước của khung nhìn hoàn tác theo sự kiện (§6.4, C13): áp một sự kiện lên dòng phát lại của khóa.
    Trả (R mới, ảnh bẩn mới).

    Ý tưởng: phát lại nhật ký như bình thường, nhưng BỎ QUA sự kiện gây lỗi, để dòng ra như thể lỗi chưa xảy ra
    (khác hoàn tác theo cột, vốn chỉ đổi lại một cột và có thể ra tổ hợp không có thật).

    `R` là dòng phát lại của khóa (None = không có), `prev` là ảnh bẩn ngay trước sự kiện, `sus` là tập cột mà sự
    kiện bị nghi lỗi. D = tập cột sự kiện đổi so với `prev` ('c' thì mọi cột). Bốn trường hợp:
    - 'd': xóa R.
    - không nghi lỗi ở cột nào: R = nguyên ảnh sau (sự kiện không nghi lỗi được tin cả dòng);
    - gây lỗi (có cột nghi lỗi thuộc D, tức chính sự kiện này ghi giá trị sai): bỏ qua, R giữ nguyên;
    - mang lỗi theo (cột nghi lỗi đều ngoài D: giá trị sai có từ trước, sự kiện chỉ đổi cột khác): có R thì áp
      các cột trong D vào R.
    """
    if op == "d":
        return None, None
    cols = S.names("lineitem")
    if op == "c" or prev is None:
        D = set(cols)
    else:
        D = {c for c in cols if not S.same_value(after[c], prev[c])}
    if not sus:
        R = dict(after)
    elif sus & D:
        pass
    elif R is not None:
        R = {**R, **{c: after[c] for c in D}}
    return R, dict(after)


def _keys(table: str) -> str:
    """Danh sách cột khóa của bảng, dạng SQL."""
    return ", ".join(S.KEYS[table])


def current_sql(
    stream: str, table: str, batch: int, prefix: str = "", dialect: str = "duckdb"
) -> str:
    """SQL của V_current(stream, B): trạng thái của bảng ở lô B, tính từ nhật ký (sự kiện mới nhất của mỗi khóa;
    là 'd' thì khóa không có mặt). Trên Trino đây là biến thể `full`."""
    log = prefix + S.log_table(stream, table)
    return (
        f"SELECT {S.col_list(table)} FROM ("
        f"SELECT {S.col_list(table)}, _op, row_number() OVER (PARTITION BY {_keys(table)} "
        f"ORDER BY _lsn DESC) AS _rn FROM {log} WHERE _batch_id <= {int(batch)}"
        f") t WHERE _rn = 1 AND _op <> 'd'"
    )


def _events(batch: int, prefix: str) -> str:
    """Phần WITH dùng chung cho mọi khung nhìn của lô B, gồm các CTE:

    `s` (cờ nghi lỗi theo _lsn) → `ev` (sự kiện bẩn ≤ B kèm cờ nghi lỗi từng cột) → `last_del` (lần xóa cuối của
    mỗi khóa) → `ev2` (chỉ sự kiện từ lần xóa cuối trở đi) → `latest` (sự kiện mới nhất còn sống của mỗi khóa).
    """
    flags = ", ".join(f"bool_or(column_name = '{c}') AS {S.sus_col(c)}" for c in S.MONITORED)
    sus = ", ".join(f"coalesce(s.{S.sus_col(c)}, false) AS {S.sus_col(c)}" for c in S.MONITORED)
    sus_names = ", ".join(S.sus_col(c) for c in S.MONITORED)
    keys = S.KEYS["lineitem"]
    on = " AND ".join(f"ev.{k} = d.{k}" for k in keys)
    return (
        f"s AS (SELECT _lsn, {flags} FROM {prefix}suspect_events "
        f"WHERE table_name = 'lineitem' GROUP BY _lsn), "
        f"ev AS (SELECT {S.col_list('lineitem', 'l')}, l._batch_id, l._lsn, l._op, {sus} "
        f"FROM {prefix}dirty_lineitem_log l LEFT JOIN s ON s._lsn = l._lsn "
        f"WHERE l._batch_id <= {int(batch)}), "
        f"last_del AS (SELECT {_keys('lineitem')}, MAX(_lsn) AS del_lsn FROM ev "
        f"WHERE _op = 'd' GROUP BY {_keys('lineitem')}), "
        f"ev2 AS (SELECT {S.col_list('lineitem', 'ev')}, ev._lsn, ev._op, "
        f"{', '.join('ev.' + S.sus_col(c) for c in S.MONITORED)} FROM ev "
        f"LEFT JOIN last_del d ON {on} WHERE d.del_lsn IS NULL OR ev._lsn >= d.del_lsn), "
        f"latest AS (SELECT {S.col_list('lineitem')}, {sus_names} FROM ("
        f"SELECT ev2.*, row_number() OVER (PARTITION BY {_keys('lineitem')} "
        f"ORDER BY _lsn DESC) AS _rn FROM ev2) x WHERE _rn = 1 AND _op <> 'd')"
    )


def revert_sql(batch: int, prefix: str = "", dialect: str = "duckdb") -> str:
    """SQL của V_revert(B), hoàn tác theo cột (§6): như `views.revert_select` nhưng tính từ nhật ký. Mỗi cột giám
    sát có một CTE `lc<i>` = giá trị ở sự kiện mới nhất mà cột đó không nghi lỗi (thay cho bảng `lastclean`)."""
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
    """SQL của V_drop(B): V_current(dirty, B) bỏ mọi khóa có sự kiện mới nhất nghi lỗi ở bất kỳ cột nào."""
    where = " AND ".join(f"NOT {S.sus_col(c)}" for c in S.MONITORED)
    return (
        f"WITH {_events(batch, prefix)} SELECT {S.col_list('lineitem')} FROM latest WHERE {where}"
    )


def hyp_sql(
    batch: int,
    column: str,
    kind: str,
    sql_expr: str | None,
    prefix: str = "",
    dialect: str = "duckdb",
) -> str:
    """SQL của V_hyp(h, B): như `views.hyp_select` nhưng tính từ nhật ký; dòng có sự kiện mới nhất nghi lỗi ở
    `column` được thay theo giả thuyết."""
    sus = S.sus_col(column)
    base = f"WITH {_events(batch, prefix)} "
    if kind == "drop":
        return base + f"SELECT {S.col_list('lineitem')} FROM latest WHERE NOT {sus}"
    if kind == "keep" or sql_expr is None:
        return base + f"SELECT {S.col_list('lineitem')} FROM latest"
    typ = S.types("lineitem")[column]
    expr = f"CAST(({sql_expr.replace('{col}', column)}) AS {typ})"
    sel = [
        f"CASE WHEN {sus} THEN {expr} ELSE {c} END AS {c}" if c == column else c
        for c in S.names("lineitem")
    ]
    return base + f"SELECT {', '.join(sel)} FROM latest"
