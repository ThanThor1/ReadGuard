"""Nạp TPC-H ban đầu thành lô 0 (SPEC §5.1).

`dbgen(sf)` sinh mọi bảng vào schema `main`. `orders` và `lineitem` được chuyển thành sự kiện `'c'` với
`_batch_id = 0` ở cả hai luồng (giống hệt nhau), rồi bị xóa khỏi `main` để không báo cáo nào đọc nhầm bảng
gốc thay cho khung nhìn. Các bảng tĩnh (`part`, `partsupp`, …) nằm lại `main`.
"""

from __future__ import annotations

from dataclasses import dataclass

from cg import schema as S


@dataclass
class InitialInfo:
    n0: int  # số đơn ở lô 0
    max_orderkey: int
    max_lsn: int


def load_initial(con, sf: float) -> InitialInfo:
    con.execute("INSTALL tpch")
    con.execute("LOAD tpch")
    con.execute(f"CALL dbgen(sf={float(sf)})")

    n_orders = con.execute("SELECT COUNT(*) FROM main.orders").fetchone()[0]
    order_by = {t: ", ".join(S.KEYS[t]) for t in S.LOGGED_TABLES}
    offset = {"orders": 0, "lineitem": n_orders}
    for table in S.LOGGED_TABLES:
        cols = ", ".join(S.names(table))
        for stream in S.STREAMS:
            con.execute(S.ddl(S.log_table(stream, table), S.log_cols(table)))
        con.execute(
            f"INSERT INTO {S.log_table('clean', table)} "
            f"SELECT {cols}, 0, {offset[table]} + row_number() OVER (ORDER BY {order_by[table]}), 'c' "
            f"FROM main.{table}"
        )
        con.execute(
            f"INSERT INTO {S.log_table('dirty', table)} SELECT * FROM {S.log_table('clean', table)}"
        )
        for stream in S.STREAMS:
            cur = S.cur_table(stream, table)
            con.execute(S.ddl(cur, S.cur_cols(stream, table)))
            extra = (
                ", " + ", ".join("false" for _ in S.MONITORED)
                if stream == "dirty" and table == S.MONITORED_TABLE
                else ""
            )
            con.execute(f"INSERT INTO {cur} SELECT {cols}{extra} FROM main.{table}")

    con.execute(S.ddl(S.LASTCLEAN, S.lastclean_cols()))
    keys = ", ".join(S.KEYS["lineitem"])
    mon = ", ".join(S.MONITORED)
    trues = ", ".join("true" for _ in S.MONITORED)
    con.execute(f"INSERT INTO {S.LASTCLEAN} SELECT {keys}, {mon}, {trues} FROM main.lineitem")

    con.execute(
        "CREATE TABLE suspect_events (table_name VARCHAR, _lsn BIGINT, column_name VARCHAR, "
        "incident_id VARCHAR)"
    )
    con.execute("CREATE TABLE truth_events (table_name VARCHAR, _lsn BIGINT, column_name VARCHAR)")

    max_key = con.execute("SELECT MAX(o_orderkey) FROM main.orders").fetchone()[0]
    max_lsn = con.execute(f"SELECT MAX(_lsn) FROM {S.log_table('clean', 'lineitem')}").fetchone()[0]
    con.execute("DROP TABLE main.lineitem")
    con.execute("DROP TABLE main.orders")
    return InitialInfo(n0=int(n_orders), max_orderkey=int(max_key), max_lsn=int(max_lsn))
