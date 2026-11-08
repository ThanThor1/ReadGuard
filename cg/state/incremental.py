"""Trạng thái tăng dần (SPEC §4.4, §6.2, §6.4): `init_state` dựng ở lô 0, `apply_batch` áp từng lô (bước "áp lô"
của `overview.ContractGate.ingest`).

Ba bảng được duy trì, để mọi khung nhìn (`views.py`) tính được mà không cần quét lại log:
- `{stream}_cur_*`: ảnh mới nhất của mỗi khóa (luồng bẩn thêm cờ `_sus_<cột>`);
- `dirty_lastclean_lineitem`: giá trị sạch gần nhất của từng cột giám sát (cho V_revert, hoàn tác theo cột);
- `dirty_replay_lineitem`: dòng phát lại bỏ qua sự kiện gây lỗi (cho V_revert_event, hoàn tác theo sự kiện).
"""

from __future__ import annotations

import pyarrow as pa

from cg import schema as S


def init_state(con, rows: dict[str, str]) -> None:
    """Trạng thái lô 0, dựng từ ảnh ban đầu của bảng nguồn (`rows[bảng]` = quan hệ SQL có đúng cột của bảng).

    Ở lô 0 chưa có gì nghi lỗi: `dirty_cur_*` = ảnh ban đầu (cờ `_sus_*` = false), mọi giá trị đều là "sạch gần
    nhất", dòng phát lại = dòng hiện tại; `suspect_events` rỗng. Nhật ký `dirty_*_log` do nguồn CDC ghi, không tạo
    ở đây.
    """
    for table in S.LOGGED_TABLES:
        init_current(con, table, rows[table])
    init_tracking(con, rows[S.MONITORED_TABLE])


def init_current(con, table: str, rows: str) -> None:
    """`dirty_cur_<table>` = ảnh ban đầu; bảng giám sát có thêm cờ `_sus_*` = false."""
    cur = S.cur_table("dirty", table)
    con.execute(f"DROP TABLE IF EXISTS {cur}")
    con.execute(S.ddl(cur, S.cur_cols("dirty", table)))
    no_sus = ", " + ", ".join("false" for _ in S.MONITORED) if table == S.MONITORED_TABLE else ""
    con.execute(f"INSERT INTO {cur} SELECT {S.col_list(table)}{no_sus} FROM {rows}")


def init_tracking(con, lineitem_rows: str) -> None:
    """`dirty_lastclean_lineitem` (mọi giá trị đều sạch), `dirty_replay_lineitem` (= dòng hiện tại), `suspect_events`
    (tạo rỗng nếu chưa có)."""
    for name, cols in ((S.LASTCLEAN, S.lastclean_cols()), (S.REPLAY, S.COLS["lineitem"])):
        con.execute(f"DROP TABLE IF EXISTS {name}")
        con.execute(S.ddl(name, cols))
    con.execute(f"INSERT INTO {S.REPLAY} SELECT {S.col_list('lineitem')} FROM {lineitem_rows}")
    keys = ", ".join(S.KEYS["lineitem"])
    mon = ", ".join(S.MONITORED)
    trues = ", ".join("true" for _ in S.MONITORED)
    con.execute(f"INSERT INTO {S.LASTCLEAN} SELECT {keys}, {mon}, {trues} FROM {lineitem_rows}")
    # Không xóa nếu đã có: người gọi có thể đã có sẵn sự kiện nghi lỗi (ví dụ một view đọc dữ liệu nạp từ ngoài).
    con.execute(
        S.ddl("suspect_events", S.SUSPECT_COLS).replace(
            "CREATE TABLE", "CREATE TABLE IF NOT EXISTS", 1
        )
    )


def empty_suspects() -> pa.Table:
    return S.arrow_schema(S.SUSPECT_COLS).empty_table()


def _match(a: str, b: str, keys: list[str]) -> str:
    return " AND ".join(f"{a}.{k} = {b}.{k}" for k in keys)


def apply_batch(
    con, stream: str, batch: int, events: dict[str, pa.Table], suspects: pa.Table | None = None
) -> None:
    """Áp sự kiện của lô `batch` lên `{stream}_cur_*` (và `dirty_lastclean_lineitem` với luồng bẩn).

    `events[table]` là sự kiện của lô (cột bảng + _batch_id, _lsn, _op). `suspects` (chỉ luồng bẩn) có cột
    table_name, _lsn, column_name, incident_id.
    """
    sus = suspects if suspects is not None else empty_suspects()
    if stream == "dirty" and events[S.MONITORED_TABLE].num_rows:
        # Phải chạy trước khi cập nhật cur: D của sự kiện đầu tiên tính so với ảnh bẩn đầu lô.
        _apply_replay(con, events[S.MONITORED_TABLE], sus)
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


def _has_table(con, name: str) -> bool:
    return bool(
        con.execute(
            "SELECT COUNT(*) FROM duckdb_tables() WHERE table_name = ? AND NOT temporary", [name]
        ).fetchall()[0][0]  # fetchall: DuckDB 2.0 không cho register khi còn kết quả chưa đọc hết
    )


def _apply_replay(con, ev: pa.Table, sus: pa.Table) -> None:
    """Cập nhật `dirty_replay_lineitem` (khung nhìn hoàn tác theo sự kiện, §6.4) cho các khóa có sự kiện trong lô.

    Mỗi lô chỉ khoảng 1 000 sự kiện nên xử lý từng khóa bằng Python, theo đúng luật `replay_event`.
    """
    from cg.state.reference import replay_event

    if not _has_table(con, S.REPLAY):
        return
    cols = S.names("lineitem")
    rows = sorted(ev.to_pylist(), key=lambda r: r["_lsn"])
    keys = sorted({(r["l_orderkey"], r["l_linenumber"]) for r in rows})
    con.register(
        "_rk",
        pa.table(
            {
                "o": pa.array([k[0] for k in keys], pa.int64()),
                "l": pa.array([k[1] for k in keys], pa.int64()),
            }
        ),
    )
    try:
        sel = ", ".join(f"t.{c}" for c in cols)
        on = "t.l_orderkey = k.o AND t.l_linenumber = k.l"
        prev = {}
        for r in con.execute(
            f"SELECT {sel} FROM {S.cur_table('dirty', 'lineitem')} t JOIN _rk k ON {on}"
        ).fetchall():
            d = dict(zip(cols, r, strict=True))
            prev[(d["l_orderkey"], d["l_linenumber"])] = d
        rep = {}
        for r in con.execute(f"SELECT {sel} FROM {S.REPLAY} t JOIN _rk k ON {on}").fetchall():
            d = dict(zip(cols, r, strict=True))
            rep[(d["l_orderkey"], d["l_linenumber"])] = d
        smap: dict[int, set[str]] = {}
        for lsn, col, tbl in zip(
            sus.column("_lsn").to_pylist(),
            sus.column("column_name").to_pylist(),
            sus.column("table_name").to_pylist(),
            strict=True,
        ):
            if tbl == S.MONITORED_TABLE:
                smap.setdefault(int(lsn), set()).add(col)
        for r in rows:
            key = (r["l_orderkey"], r["l_linenumber"])
            rep[key], prev[key] = replay_event(
                rep.get(key),
                prev.get(key),
                r["_op"],
                {c: r[c] for c in cols},
                smap.get(int(r["_lsn"]), set()),
            )
        con.execute(
            f"DELETE FROM {S.REPLAY} USING _rk k WHERE {S.REPLAY}.l_orderkey = k.o "
            f"AND {S.REPLAY}.l_linenumber = k.l"
        )
    finally:
        con.unregister("_rk")
    out = [rep[k] for k in keys if rep.get(k) is not None]
    if out:
        con.register("_rr", pa.Table.from_pylist(out, schema=S.arrow_schema(S.COLS["lineitem"])))
        con.execute(f"INSERT INTO {S.REPLAY} SELECT * FROM _rr")
        con.unregister("_rr")


def _apply_table(con, stream: str, table: str) -> None:
    keys = S.KEYS[table]
    kcols = ", ".join(keys)
    cols = S.names(table)
    with_sus = stream == "dirty" and table == S.MONITORED_TABLE
    if with_sus:
        flags = ", ".join(f"bool_or(column_name = '{c}') AS {S.sus_col(c)}" for c in S.MONITORED)
        sus_sel = ", ".join(
            f"coalesce(s.{S.sus_col(c)}, false) AS {S.sus_col(c)}" for c in S.MONITORED
        )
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
