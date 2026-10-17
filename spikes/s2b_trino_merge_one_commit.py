"""Spike 2b: mot cau MERGE qua Trino ap INSERT/UPDATE/DELETE thanh DUNG MOT snapshot."""

from _common import q, trino_cur

cur = trino_cur()
T = "iceberg.raw.spike_orders"


def snaps():
    return q(
        cur,
        f"SELECT snapshot_id, parent_id, operation, summary FROM {T.replace('spike_orders', chr(34) + 'spike_orders$snapshots' + chr(34))} ORDER BY committed_at",
    )


before = len(snaps())
# op: c = insert, u = update, d = delete. Moi order_id chi mot dong (lay su kien cuoi cung).
merge = f"""
MERGE INTO {T} t
USING (VALUES
    ('u', BIGINT '1', TIMESTAMP '2026-01-01 08:00:00', DOUBLE '111', DOUBLE '1', 'REFUNDED', 'u1@x.vn', TIMESTAMP '2026-01-01 09:00:00'),
    ('d', BIGINT '5', NULL, NULL, NULL, NULL, NULL, TIMESTAMP '2026-01-01 09:00:00'),
    ('c', BIGINT '8', TIMESTAMP '2026-01-01 08:30:00', DOUBLE '108', DOUBLE '0', 'PAID', NULL, TIMESTAMP '2026-01-01 09:00:00'),
    ('c', BIGINT '9', TIMESTAMP '2026-01-01 08:30:00', DOUBLE '109', DOUBLE '0', 'PAID', 'u9@x.vn', TIMESTAMP '2026-01-01 09:00:00')
) AS s(op, order_id, created_at, price, discount, status, customer_email, _cdc_ts)
ON t.order_id = s.order_id
WHEN MATCHED AND s.op = 'd' THEN DELETE
WHEN MATCHED THEN UPDATE SET created_at = s.created_at, price = s.price, discount = s.discount,
     status = s.status, customer_email = s.customer_email, _cdc_ts = s._cdc_ts
WHEN NOT MATCHED AND s.op <> 'd' THEN INSERT VALUES
     (s.order_id, s.created_at, s.price, s.discount, s.status, s.customer_email, s._cdc_ts)
"""
print("dong bi anh huong:", q(cur, merge))
after = snaps()
print("them", len(after) - before, "snapshot:", after[-1][:3], after[-1][3])
print(q(cur, f"SELECT order_id, price, status FROM {T} ORDER BY 1"))
assert len(after) - before == 1
print("OK: MERGE = 1 snapshot")
