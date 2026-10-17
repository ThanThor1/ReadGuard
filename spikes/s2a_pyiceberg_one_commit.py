"""Spike 2a: PyIceberg ghi mot lo INSERT/UPDATE/DELETE co thanh DUNG MOT snapshot khong?"""

import datetime as dt

import pyarrow as pa
from _common import q, trino_cur
from pyiceberg.catalog import load_catalog
from pyiceberg.expressions import In

cat = load_catalog(
    "rest",
    **{
        "type": "rest",
        "uri": "http://localhost:8181",
        "s3.endpoint": "http://localhost:9000",
        "s3.access-key-id": "minioadmin",
        "s3.secret-access-key": "minioadmin",
        "s3.region": "us-east-1",
        "s3.path-style-access": "true",
    },
)
tbl = cat.load_table("raw.spike_orders")
schema = tbl.schema().as_arrow()
now = dt.datetime(2026, 1, 1, 8, 0)


def batch(rows):
    cols = {f.name: [r[i] for r in rows] for i, f in enumerate(schema)}
    return pa.Table.from_pydict(cols, schema=schema)


def snap_count():
    tbl.refresh()
    return len(tbl.snapshots())


# Lo 1: chi INSERT
n0 = snap_count()
tbl.append(batch([(i, now, 100.0 + i, 5.0, "PAID", f"u{i}@x.vn", now) for i in range(1, 6)]))
print("append: them", snap_count() - n0, "snapshot")

# Lo 2: INSERT 6, UPDATE 2, DELETE 3 trong mot transaction
n0 = snap_count()
up = batch(
    [(2, now, 999.0, 1.0, "SHIPPED", "u2@x.vn", now), (6, now, 106.0, 0.0, "PAID", None, now)]
)
with tbl.transaction() as tx:
    tx.delete(In("order_id", [2, 3, 6]))  # xoa ban cu cua dong UPDATE va dong DELETE
    tx.append(up)
added = snap_count() - n0
ops = [(s.snapshot_id, s.summary.operation.value) for s in tbl.snapshots()[-added:]]
print("delete+append trong 1 transaction: them", added, "snapshot", ops)

# Thu upsert co san
n0 = snap_count()
tbl.upsert(
    batch(
        [(4, now, 444.0, 4.0, "PAID", "u4@x.vn", now), (7, now, 107.0, 0.0, "PAID", "u7@x.vn", now)]
    ),
    join_cols=["order_id"],
)
print("upsert: them", snap_count() - n0, "snapshot")

cur = trino_cur()
print(q(cur, "SELECT order_id, price, status FROM iceberg.raw.spike_orders ORDER BY 1"))
print(
    q(
        cur,
        'SELECT snapshot_id, parent_id, operation FROM iceberg.raw."spike_orders$snapshots" ORDER BY committed_at',
    )
)
