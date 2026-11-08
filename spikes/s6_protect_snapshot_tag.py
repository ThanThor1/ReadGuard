"""Spike 6: tag Iceberg (tạo bằng PyIceberg) giữ snapshot đang ghim khi Trino expire_snapshots."""

from _common import q, trino_cur
from pyiceberg.catalog import load_catalog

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
cur = trino_cur()
T = "iceberg.raw.spike_orders"
snaps = q(cur, 'SELECT snapshot_id FROM iceberg.raw."spike_orders$snapshots" ORDER BY committed_at')
pinned, unpinned = snaps[2][0], snaps[3][0]

tbl = cat.load_table("raw.spike_orders")
tbl.manage_snapshots().create_tag(snapshot_id=pinned, tag_name=f"cg_pin_{pinned}").commit()
print(q(cur, 'SELECT name, type, snapshot_id FROM iceberg.raw."spike_orders$refs"'))

q(cur, f"ALTER TABLE {T} EXECUTE expire_snapshots(retention_threshold => '0s')")
left = {r[0] for r in q(cur, 'SELECT snapshot_id FROM iceberg.raw."spike_orders$snapshots"')}
print("con lai:", left)
print("doc snapshot ghim:", q(cur, f"SELECT COUNT(*) FROM {T} FOR VERSION AS OF {pinned}"))
assert pinned in left and unpinned not in left
# Gỡ tag khi gỡ ghim
tbl = cat.load_table("raw.spike_orders")
tbl.manage_snapshots().remove_tag(f"cg_pin_{pinned}").commit()
print(q(cur, 'SELECT name FROM iceberg.raw."spike_orders$refs"'))
print("OK: tag bao ve snapshot dang ghim; snapshot khong ghim bi expire")
