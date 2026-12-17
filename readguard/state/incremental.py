"""Trạng thái tăng dần (SPEC §4.4, §6.2, §6.4): `init_state` dựng ở lô 0, `apply_batch` áp từng lô (bước "áp lô"
của `overview.ReadGuard.ingest`).

Mục đích: mọi khung nhìn (`views.py`) phải tính được ở mỗi lô mà không quét lại toàn bộ nhật ký (nhật ký lớn dần
theo thời gian). Nên mỗi lô, chỉ các khóa có sự kiện trong lô được cập nhật, trên ba bảng:
- `{stream}_cur_*`: ảnh mới nhất của mỗi khóa; luồng bẩn thêm cờ `_sus_<cột>` (sự kiện mới nhất có nghi lỗi ở cột
  đó không). Cho `v_full`, `v_drop`, `v_hyp_*`.
- `dirty_lastclean_<T>` (T = bảng giám sát): với mỗi khóa và mỗi cột giám sát, giá trị ở sự kiện gần nhất mà cột đó KHÔNG nghi lỗi.
  Cho `v_revert` (hoàn tác theo cột).
- `dirty_replay_<T>`: dòng "phát lại" nhật ký mà bỏ qua sự kiện gây lỗi. Cho `v_revert_event` (hoàn tác theo sự
  kiện, chế độ clean của sản phẩm).

Ví dụ trên TPC-H của benchmark, một khóa, `l_returnflag`/`l_linestatus` (SPEC §6.3, khóa k8): c(N, O) → u(X*, F) trả hàng bị ghi 'X' →
u(X*, F, giá mới) đổi giá. Sau lô cuối:
    cur       = (X, F, giá mới), cờ nghi lỗi l_returnflag = true
    lastclean = l_returnflag 'N'   → v_revert       = (N, F, giá mới)  tổ hợp không có thật (trả hàng mà vẫn 'N')
    replay    = (N, O, giá mới)    → v_revert_event = (N, O, giá mới)  như thể lần trả hàng lỗi chưa xảy ra
"""

from __future__ import annotations

import pyarrow as pa

from readguard import schema as S


def init_state(con, rows: dict[str, str]) -> None:
    """Dựng trạng thái lô 0 từ ảnh ban đầu của bảng nguồn (`rows[bảng]` = quan hệ SQL có đúng cột của bảng).

    Mục đích: gọi một lần trước lô đầu tiên, trước khi tạo `ReadGuard`; sau đó `apply_batch` chỉ cần cập nhật.

    Ở lô 0 chưa có gì nghi lỗi: `dirty_cur_*` = ảnh ban đầu (cờ `_sus_*` = false), mọi giá trị đều là "sạch gần
    nhất", dòng phát lại = dòng hiện tại; `suspect_events` rỗng. Nhật ký `dirty_*_log` do nguồn CDC ghi, không tạo
    ở đây.
    """
    for table in S.LOGGED_TABLES:
        init_current(con, table, rows[table])
    init_tracking(con, rows[S.MONITORED_TABLE])


def init_current(con, table: str, rows: str) -> None:
    """Phần của `init_state` cho một bảng: `dirty_cur_<table>` = ảnh ban đầu; bảng giám sát có thêm cờ `_sus_*` =
    false. Tách riêng để benchmark gọi xen với luồng sạch, giữ đúng thứ tự tạo bảng cũ (DECISIONS.md)."""
    cur = S.cur_table("dirty", table)
    con.execute(f"DROP TABLE IF EXISTS {cur}")
    con.execute(S.ddl(cur, S.cur_cols("dirty", table)))
    no_sus = ", " + ", ".join("false" for _ in S.MONITORED) if table == S.MONITORED_TABLE else ""
    con.execute(f"INSERT INTO {cur} SELECT {S.col_list(table)}{no_sus} FROM {rows}")


def init_tracking(con, monitored_rows: str) -> None:
    """Phần của `init_state` cho các bảng theo dõi lỗi của bảng giám sát T: `dirty_lastclean_<T>` (mọi giá trị đều
    sạch), `dirty_replay_<T>` (= dòng hiện tại), `suspect_events` (tạo rỗng nếu chưa có)."""
    T = S.MONITORED_TABLE
    for name, cols in ((S.LASTCLEAN, S.lastclean_cols()), (S.REPLAY, S.COLS[T])):
        con.execute(f"DROP TABLE IF EXISTS {name}")
        con.execute(S.ddl(name, cols))
    con.execute(f"INSERT INTO {S.REPLAY} SELECT {S.col_list(T)} FROM {monitored_rows}")
    keys = ", ".join(S.KEYS[T])
    mon = ", ".join(S.MONITORED)
    trues = ", ".join("true" for _ in S.MONITORED)
    con.execute(f"INSERT INTO {S.LASTCLEAN} SELECT {keys}, {mon}, {trues} FROM {monitored_rows}")
    # Không xóa nếu đã có: người gọi có thể đã có sẵn sự kiện nghi lỗi (ví dụ một view đọc dữ liệu nạp từ ngoài).
    con.execute(
        S.ddl("suspect_events", S.SUSPECT_COLS).replace(
            "CREATE TABLE", "CREATE TABLE IF NOT EXISTS", 1
        )
    )


def empty_suspects() -> pa.Table:
    """Bảng nghi lỗi rỗng, đúng cột: dùng khi áp lô không có nghi lỗi (luồng sạch của benchmark, lô 0)."""
    return S.arrow_schema(S.SUSPECT_COLS).empty_table()


def _match(a: str, b: str, keys: list[str]) -> str:
    """Điều kiện SQL "cùng khóa" giữa hai bảng, ví dụ `a.k1 = b.k1 AND a.k2 = b.k2`."""
    return " AND ".join(f"{a}.{k} = {b}.{k}" for k in keys)


def apply_batch(
    con, stream: str, batch: int, events: dict[str, pa.Table], suspects: pa.Table | None = None
) -> None:
    """Áp sự kiện của lô `batch` lên trạng thái của một luồng: `{stream}_cur_*`, và với luồng bẩn thêm
    bảng lastclean và bảng phát lại của bảng giám sát.

    Mục đích: bước "áp lô" của `ReadGuard.ingest`; sau bước này mọi view (`views.py`) cho kết quả ở lô `batch`.
    Thứ tự: dòng phát lại trước (cần ảnh bẩn ĐẦU lô để biết sự kiện đổi cột nào), rồi `cur` và `lastclean`.

    Vào: `events[table]` là sự kiện của lô (cột bảng + _batch_id, _lsn, _op). `suspects` (chỉ luồng bẩn) có cột
    table_name, _lsn, column_name, incident_id. Luồng sạch (chỉ benchmark) không có nghi lỗi.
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
    """Bảng `name` có tồn tại không (bảng phát lại có thể chưa được tạo, ví dụ khi chỉ dựng luồng sạch)."""
    return bool(
        con.execute(
            "SELECT COUNT(*) FROM duckdb_tables() WHERE table_name = ? AND NOT temporary", [name]
        ).fetchall()[0][0]  # fetchall: DuckDB 2.0 không cho register khi còn kết quả chưa đọc hết
    )


def _apply_replay(con, ev: pa.Table, sus: pa.Table) -> None:
    """Cập nhật bảng phát lại (khung nhìn hoàn tác theo sự kiện, §6.4) cho các khóa có sự kiện trong lô.

    Cách làm: với mỗi khóa có sự kiện, lấy dòng phát lại hiện tại (R) và ảnh bẩn đầu lô (prev, từ `dirty_cur`), rồi
    áp lần lượt từng sự kiện của khóa theo luật `reference.replay_event` (bỏ qua sự kiện gây lỗi), cuối cùng ghi đè
    dòng phát lại của các khóa đó. Mỗi lô chỉ khoảng 1 000 sự kiện nên xử lý từng khóa bằng Python được.
    """
    from readguard.state.reference import replay_event

    if not _has_table(con, S.REPLAY):
        return
    T = S.MONITORED_TABLE
    cols = S.names(T)
    kc = S.KEYS[T]
    ktype = S.types(T)

    def key(d):
        return tuple(d[k] for k in kc)

    rows = sorted(ev.to_pylist(), key=lambda r: r["_lsn"])
    keys = sorted({key(r) for r in rows})
    con.register(
        "_rk",
        pa.table(
            {
                f"k{i}": pa.array([k[i] for k in keys], S.arrow_type(ktype[c]))
                for i, c in enumerate(kc)
            }
        ),
    )
    try:
        sel = ", ".join(f"t.{c}" for c in cols)
        on = " AND ".join(f"t.{c} = k.k{i}" for i, c in enumerate(kc))
        prev = {}
        for r in con.execute(
            f"SELECT {sel} FROM {S.cur_table('dirty', T)} t JOIN _rk k ON {on}"
        ).fetchall():
            d = dict(zip(cols, r, strict=True))
            prev[key(d)] = d
        rep = {}
        for r in con.execute(f"SELECT {sel} FROM {S.REPLAY} t JOIN _rk k ON {on}").fetchall():
            d = dict(zip(cols, r, strict=True))
            rep[key(d)] = d
        smap: dict[int, set[str]] = {}
        for lsn, col, tbl in zip(
            sus.column("_lsn").to_pylist(),
            sus.column("column_name").to_pylist(),
            sus.column("table_name").to_pylist(),
            strict=True,
        ):
            if tbl == T:
                smap.setdefault(int(lsn), set()).add(col)
        for r in rows:
            k = key(r)
            rep[k], prev[k] = replay_event(
                rep.get(k),
                prev.get(k),
                r["_op"],
                {c: r[c] for c in cols},
                smap.get(int(r["_lsn"]), set()),
            )
        on_rep = " AND ".join(f"{S.REPLAY}.{c} = k.k{i}" for i, c in enumerate(kc))
        con.execute(f"DELETE FROM {S.REPLAY} USING _rk k WHERE {on_rep}")
    finally:
        con.unregister("_rk")
    out = [rep[k] for k in keys if rep.get(k) is not None]
    if out:
        con.register("_rr", pa.Table.from_pylist(out, schema=S.arrow_schema(S.COLS[T])))
        con.execute(f"INSERT INTO {S.REPLAY} SELECT * FROM _rr")
        con.unregister("_rr")


def _apply_table(con, stream: str, table: str) -> None:
    """Áp sự kiện của một bảng (đã đăng ký là `_ev_in`) lên `cur`, và với bảng giám sát của luồng bẩn, lên
    `lastclean`. Toàn bộ bằng SQL trên các bảng tạm:

    0. `_ev`: sự kiện của lô, kèm cờ `_sus_<cột>` lấy từ sự kiện nghi lỗi (`_sus`);
    1. `_last`: sự kiện cuối của mỗi khóa trong lô → xóa khóa khỏi `cur` rồi chèn lại (trừ khi sự kiện cuối là xóa);
    2. `lastclean`: với mỗi cột giám sát, giá trị ở sự kiện mới nhất (sau lần xóa cuối của khóa) mà cột đó không
       nghi lỗi; khóa bị xóa trong lô thì làm lại từ đầu.
    """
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
        ek = ", ".join(f"e.{k}" for k in keys)
        con.execute(
            f"CREATE OR REPLACE TEMP TABLE _lc AS SELECT {ek}, "
            f"arg_max_null(e.{c}, e._lsn) AS v FROM _ev e LEFT JOIN _del d USING ({kcols}) "
            f"WHERE e._op <> 'd' AND NOT e.{S.sus_col(c)} AND (d.dl IS NULL OR e._lsn > d.dl) "
            f"GROUP BY {ek}"
        )
        nulls = ", ".join("NULL" for _ in S.MONITORED)
        falses = ", ".join("false" for _ in S.MONITORED)
        nk = ", ".join(f"n.{k}" for k in keys)
        con.execute(
            f"INSERT INTO {lc} SELECT {nk}, {nulls}, {falses} FROM _lc n "
            f"WHERE NOT EXISTS (SELECT 1 FROM {lc} WHERE {_match(lc, 'n', keys)})"
        )
        con.execute(
            f"UPDATE {lc} SET {c} = _lc.v, {S.has_col(c)} = true FROM _lc "
            f"WHERE {_match(lc, '_lc', keys)}"
        )
