"""Spike 4: lấy các dòng mới/bị đổi (ảnh sau) giữa hai snapshot."""

from _common import q, trino_cur

cur = trino_cur()
snaps = q(
    cur,
    'SELECT snapshot_id, parent_id FROM iceberg.raw."spike_orders$snapshots" ORDER BY committed_at',
)
prev, curr = snaps[-2][0], snaps[-1][0]  # lần MERGE của spike 2b

print("== Cach 1: ham table_changes co san cua Trino")
try:
    rows = q(
        cur,
        f"SELECT * FROM TABLE(iceberg.system.table_changes('raw', 'spike_orders', {prev}, {curr}))",
    )
    print(rows)
except Exception as e:  # noqa: BLE001
    print("LOI:", str(e).splitlines()[0][:300])

print("== Cach 1b: table_changes tren snapshot chi append")
a_prev, a_curr = snaps[0][0], snaps[1][0]
try:
    print(
        q(
            cur,
            f"SELECT order_id, _change_type, _change_ordinal FROM TABLE(iceberg.system.table_changes('raw', 'spike_orders', {a_prev}, {a_curr}))",
        )
    )
except Exception as e:  # noqa: BLE001
    print("LOI:", str(e).splitlines()[0][:300])

print("== Cach 2: EXCEPT giua hai phien ban")
T = "iceberg.raw.spike_orders"
rows = q(
    cur,
    f"SELECT * FROM {T} FOR VERSION AS OF {curr} EXCEPT SELECT * FROM {T} FOR VERSION AS OF {prev}",
)
print(sorted(r[0] for r in rows), "(mong doi [1, 8, 9]: 1 update, 8 & 9 insert)")
gone = q(
    cur,
    f"SELECT order_id FROM {T} FOR VERSION AS OF {prev} EXCEPT SELECT order_id FROM {T} FOR VERSION AS OF {curr}",
)
print("bi xoa:", gone, "(mong doi [5])")
assert sorted(r[0] for r in rows) == [1, 8, 9]
print("OK")
