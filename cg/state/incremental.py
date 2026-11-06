"""Duy trì cur_*, lastclean_* theo lô (SPEC §4.4, §6.2), dùng trong thí nghiệm.

Khi đó V_revert(B) là `dirty_cur_lineitem` join `dirty_lastclean_lineitem` theo luật §6, không cần quét log.
"""

from __future__ import annotations

import pyarrow as pa

from cg import schema as S

_SUS_SCHEMA = pa.schema(
    [("table_name", pa.string()), ("_lsn", pa.int64()), ("column_name", pa.string()),
     ("incident_id", pa.string())]
)


def empty_suspects() -> pa.Table:
    return _SUS_SCHEMA.empty_table()


def _match(a: str, b: str, keys: list[str]) -> str:
    return " AND ".join(f"{a}.{k} = {b}.{k}" for k in keys)


def apply_batch(con, stream: str, batch: int, events: dict[str, pa.Table],
                suspects: pa.Table | None = None) -> None:
    """Áp sự kiện của lô `batch` lên `{stream}_cur_*` (và `dirty_lastclean_lineitem` với luồng bẩn).

    `events[table]` là sự kiện của lô (cột bảng + _batch_id, _lsn, _op). `suspects` (chỉ luồng bẩn) có cột
    table_name, _lsn, column_name, incident_id.
    """
    sus = suspects if suspects is not None else empty_suspects()
    con.register("_sus", sus)
    try:
        for table in S.LOGGED_TABLES:
            ev = events[table]
            if ev.num_rows == 0:
                continue
            con.register("_ev_in", ev)
            try:
                _apply_table(con, stream, table)
            finally:
                con.unregister("_ev_in")
    finally:
        con.unregister("_sus")


def _apply_table(con, stream: str, table: str) -> None:
    keys = S.KEYS[table]
    kcols = ", ".join(keys)
    cols = S.names(table)
    with_sus = stream == "dirty" and table == S.MONITORED_TABLE
    if with_sus:
        flags = ", ".join(
            f"bool_or(column_name = '{c}') AS {S.sus_col(c)}" for c in S.MONITORED
        )
        sus_sel = ", ".join(f"coalesce(s.{S.sus_col(c)}, false) AS {S.sus_col(c)}"
                            for c in S.MONITORED)
        con.execute(
            f"CREATE OR REPLACE TEMP TABLE _ev AS SELECT e.*, {sus_sel} FROM _ev_in e "
            f"LEFT JOIN (SELECT _lsn, {flags} FROM _sus WHERE table_name = '{table}' "
            f"GROUP BY _lsn) s USING (_lsn)"
        )
    else:
        con.execute("CREATE OR REPLACE TEMP TABLE _ev AS SELECT * FROM _ev_in")

    # 1. Sự kiện cuối của mỗi khóa trong lô: 'd' thì xóa khỏi cur, còn lại upsert (kèm cờ _sus_*).
    cur = S.cur_table(stream, table)
    con.execute(
        "CREATE OR REPLACE TEMP TABLE _last AS SELECT * EXCLUDE (_rn) FROM ("
        f"SELECT *, row_number() OVER (PARTITION BY {kcols} ORDER BY _lsn DESC) AS _rn FROM _ev"
        ") WHERE _rn = 1"
    )
    con.execute(f"DELETE FROM {cur} USING _last WHERE {_match(cur, '_last', keys)}")
    out_cols = cols + ([S.sus_col(c) for c in S.MONITORED] if with_sus else [])
    con.execute(f"INSERT INTO {cur} SELECT {', '.join(out_cols)} FROM _last WHERE _op <> 'd'")

    if not with_sus:
        return
    # 2. lastclean: giá trị sạch gần nhất của từng cột giám sát, tính từ lần xóa cuối của khóa.
    lc = S.LASTCLEAN
    con.execute(
        f"CREATE OR REPLACE TEMP TABLE _del AS SELECT {kcols}, MAX(_lsn) AS dl FROM _ev "
        f"WHERE _op = 'd' GROUP BY {kcols}"
    )
    # Khóa bị xóa trong lô (rồi có thể chèn lại): reset dòng lastclean trước khi upsert.
    con.execute(f"DELETE FROM {lc} USING _del WHERE {_match(lc, '_del', keys)}")
    for c in S.MONITORED:
        con.execute(
            f"CREATE OR REPLACE TEMP TABLE _lc AS SELECT e.{keys[0]}, e.{keys[1]}, "
            f"arg_max_null(e.{c}, e._lsn) AS v FROM _ev e LEFT JOIN _del d USING ({kcols}) "
            f"WHERE e._op <> 'd' AND NOT e.{S.sus_col(c)} AND (d.dl IS NULL OR e._lsn > d.dl) "
            f"GROUP BY e.{keys[0]}, e.{keys[1]}"
        )
        nulls = ", ".join("NULL" for _ in S.MONITORED)
        falses = ", ".join("false" for _ in S.MONITORED)
        con.execute(
            f"INSERT INTO {lc} SELECT n.{keys[0]}, n.{keys[1]}, {nulls}, {falses} FROM _lc n "
            f"WHERE NOT EXISTS (SELECT 1 FROM {lc} WHERE {_match(lc, 'n', keys)})"
        )
        con.execute(
            f"UPDATE {lc} SET {c} = _lc.v, {S.has_col(c)} = true FROM _lc "
            f"WHERE {_match(lc, '_lc', keys)}"
        )
