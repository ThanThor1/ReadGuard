"""Spike 3: liệt kê snapshot kèm parent_id; đọc bảng tại một snapshot bằng CTE trùng tên."""

from _common import q, trino_cur

cur = trino_cur()
snaps = q(
    cur,
    'SELECT snapshot_id, parent_id, committed_at, operation FROM iceberg.raw."spike_orders$snapshots"',
)
for s in snaps:
    print(s)
# Sắp theo chuỗi cha -> con (không so sánh snapshot_id).
by_parent = {s[1]: s for s in snaps}
chain, cur_parent = [], None
while cur_parent in by_parent:
    s = by_parent[cur_parent]
    chain.append(s[0])
    cur_parent = s[0]
print("chuoi:", chain)

report_sql = "SELECT COUNT(*) AS so_don, SUM(price) AS doanh_thu FROM orders"
for sid in chain[-3:]:
    wrapped = f"WITH orders AS (SELECT * FROM iceberg.raw.spike_orders FOR VERSION AS OF {sid})\n{report_sql}"
    print(sid, q(cur, wrapped))
# SQL báo cáo có CTE riêng: CTE ngoài bị CTE trong che? Thử dạng lồng nhau.
nested = (
    f"WITH orders AS (SELECT * FROM iceberg.raw.spike_orders FOR VERSION AS OF {chain[1]})\n"
    "SELECT * FROM (WITH x AS (SELECT price FROM orders) SELECT MAX(price) m FROM x)"
)
print("long nhau:", q(cur, nested))
print("OK")
