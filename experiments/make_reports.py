"""Sinh bộ báo cáo của thực nghiệm mới vào `experiments/reports/*.yaml` (Bước 3).

Báo cáo KHÔNG gán nhãn (a)/(b)/(c) ở đây: nhãn được tính tự động từ lineage và số liệu (rgx/metrics.py).
Chạy lại cho cùng nội dung (tất định). `l_returnflag` lúc lô 0 không có dòng R/A nào giao từ 07/1995, nên các báo cáo
lọc `l_shipdate >= 1995-07-01` chỉ thấy trả hàng đến từ CDC; đơn có `o_orderdate > 1998-08-02` là đơn đến từ CDC.
"""

from __future__ import annotations

from pathlib import Path

import yaml

OUT = Path(__file__).parent / "reports"
NEW = "o.o_orderdate > DATE '1998-08-02'"
J = "FROM orders o JOIN lineitem li ON o.o_orderkey = li.l_orderkey"
SHIP = "l_shipdate >= DATE '1995-07-01'"

# (id, dashboard, kind, keys, sql)
R: list[tuple[str, str, str, list[str], str]] = []


def add(rid, dash, sql, kind="scalar", keys=()):
    R.append((rid, dash, kind, list(keys), sql))


def grouped(rid, dash, key, sql):
    add(rid, dash, sql, "grouped", [key])


def topk(rid, dash, key, sql):
    add(rid, dash, sql, "topk", [key])


# ---- không đọc cột nào có thể bị lỗi -----------------------------------------------------------------------------
add("line_count", "ops", "SELECT COUNT(*) AS v FROM lineitem")
add("qty_total", "ops", "SELECT SUM(l_quantity) AS v FROM lineitem")
add("avg_qty", "ops", "SELECT AVG(l_quantity) AS v FROM lineitem")
add(
    "late_ship_rate",
    "ops",
    "SELECT AVG(CASE WHEN l_receiptdate > l_commitdate THEN 1.0 ELSE 0 END) AS v FROM lineitem",
)
grouped(
    "lines_by_status",
    "ops",
    "l_linestatus",
    "SELECT l_linestatus, COUNT(*) AS v FROM lineitem GROUP BY 1",
)
add("recent_lines", "sales", f"SELECT COUNT(*) AS v {J} WHERE {NEW}")
grouped(
    "recent_qty_by_shipmode",
    "sales",
    "l_shipmode",
    f"SELECT li.l_shipmode, SUM(li.l_quantity) AS v {J} WHERE {NEW} GROUP BY 1",
)
add("orders_total", "finance", "SELECT COUNT(*) AS v FROM orders")
grouped(
    "order_status_mix",
    "finance",
    "o_orderstatus",
    "SELECT o_orderstatus, COUNT(*) AS v FROM orders GROUP BY 1",
)
topk(
    "top10_suppliers_qty",
    "ops",
    "l_suppkey",
    "SELECT l_suppkey, SUM(l_quantity) AS v FROM lineitem GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 10",
)
add(
    "shipped_since_1995",
    "returns",
    f"SELECT COUNT(*) AS v FROM lineitem WHERE {SHIP} AND l_linestatus = 'F'",
)

# ---- đọc l_returnflag --------------------------------------------------------------------------------------------
add(
    "nonreturned_lines",
    "returns",
    "SELECT COUNT(*) AS v FROM lineitem WHERE l_returnflag IN ('A', 'N')",
)
add(
    "return_rate",
    "returns",
    "SELECT AVG(CASE WHEN l_returnflag = 'R' THEN 1.0 ELSE 0 END) AS v FROM lineitem",
)
add("returned_qty", "returns", "SELECT SUM(l_quantity) AS v FROM lineitem WHERE l_returnflag = 'R'")
grouped(
    "avg_qty_by_flag",
    "returns",
    "l_returnflag",
    "SELECT l_returnflag, AVG(l_quantity) AS v FROM lineitem GROUP BY 1",
)
add(
    "recent_returned_lines",
    "returns",
    f"SELECT COUNT(*) AS v FROM lineitem WHERE l_returnflag = 'R' AND {SHIP} AND l_linestatus = 'F'",
)
add(
    "recent_returned_qty",
    "returns",
    f"SELECT SUM(l_quantity) AS v FROM lineitem WHERE l_returnflag = 'R' AND {SHIP}",
)
grouped(
    "recent_returns_by_flag",
    "returns",
    "l_returnflag",
    f"SELECT l_returnflag, COUNT(*) AS v FROM lineitem WHERE l_returnflag <> 'N' AND {SHIP} GROUP BY 1",
)
add(
    "recent_return_rate",
    "returns",
    "SELECT AVG(CASE WHEN l_returnflag = 'R' THEN 1.0 ELSE 0 END) AS v FROM lineitem "
    f"WHERE {SHIP} AND l_linestatus = 'F'",
)
grouped(
    "qty_by_shipmode_not_a",
    "ops",
    "l_shipmode",
    "SELECT l_shipmode, SUM(l_quantity) AS v FROM lineitem WHERE l_returnflag <> 'A' GROUP BY 1",
)
topk(
    "top3_shipmode_recent_returns",
    "returns",
    "l_shipmode",
    f"SELECT l_shipmode, COUNT(*) AS v FROM lineitem WHERE l_returnflag = 'R' AND {SHIP} "
    "GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 3",
)

# ---- đọc l_extendedprice -----------------------------------------------------------------------------------------
add("gross_total", "finance", "SELECT SUM(l_extendedprice) AS v FROM lineitem")
add("avg_price", "finance", "SELECT AVG(l_extendedprice) AS v FROM lineitem")
grouped(
    "gross_by_priority",
    "finance",
    "o_orderpriority",
    f"SELECT o.o_orderpriority, SUM(li.l_extendedprice) AS v {J} GROUP BY 1",
)
topk(
    "top10_parts_gross",
    "sales",
    "l_partkey",
    "SELECT l_partkey, SUM(l_extendedprice) AS v FROM lineitem GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 10",
)
add("recent_gross", "sales", f"SELECT SUM(li.l_extendedprice) AS v {J} WHERE {NEW}")
grouped(
    "recent_gross_by_shipmode",
    "sales",
    "l_shipmode",
    f"SELECT li.l_shipmode, SUM(li.l_extendedprice) AS v {J} WHERE {NEW} GROUP BY 1",
)
add("recent_avg_price", "sales", f"SELECT AVG(li.l_extendedprice) AS v {J} WHERE {NEW}")
add(
    "recent_midprice_lines",
    "sales",
    f"SELECT COUNT(*) AS v {J} WHERE {NEW} AND li.l_extendedprice BETWEEN 10000 AND 50000",
)
add(
    "qty_priced_lines",
    "ops",
    "SELECT SUM(l_quantity) AS v FROM lineitem WHERE l_extendedprice > 1000",
)
add(
    "expensive_share",
    "finance",
    "SELECT AVG(CASE WHEN l_extendedprice > 50000 THEN 1.0 ELSE 0 END) AS v FROM lineitem",
)
topk(
    "top3_priority_recent_gross",
    "sales",
    "o_orderpriority",
    f"SELECT o.o_orderpriority, SUM(li.l_extendedprice) AS v {J} WHERE {NEW} "
    "GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 3",
)

# ---- đọc l_discount (một số cũng đọc l_extendedprice) --------------------------------------------------------------
add("avg_discount", "finance", "SELECT AVG(l_discount) AS v FROM lineitem")
add("avg_discount_zero", "finance", "SELECT AVG(COALESCE(l_discount, 0)) AS v FROM lineitem")
add("recent_avg_discount", "pricing", f"SELECT AVG(li.l_discount) AS v {J} WHERE {NEW}")
add(
    "recent_avg_discount_zero",
    "pricing",
    f"SELECT AVG(COALESCE(li.l_discount, 0)) AS v {J} WHERE {NEW}",
)
add(
    "recent_sum_discount_zero",
    "pricing",
    f"SELECT SUM(COALESCE(li.l_discount, 0)) AS v {J} WHERE {NEW}",
)
add(
    "recent_discounted_lines",
    "pricing",
    f"SELECT COUNT(*) AS v {J} WHERE {NEW} AND li.l_discount > 0",
)
add(
    "midband_discount_lines",
    "pricing",
    "SELECT COUNT(*) AS v FROM lineitem WHERE l_discount BETWEEN 0.05 AND 0.07",
)
add(
    "recent_discount_amount",
    "pricing",
    f"SELECT SUM(li.l_extendedprice * li.l_discount) AS v {J} WHERE {NEW}",
)
add(
    "recent_net_revenue",
    "pricing",
    f"SELECT SUM(li.l_extendedprice * (1 - li.l_discount)) AS v {J} WHERE {NEW}",
)
grouped(
    "recent_net_by_shipmode",
    "pricing",
    "l_shipmode",
    f"SELECT li.l_shipmode, SUM(li.l_extendedprice * (1 - li.l_discount)) AS v {J} WHERE {NEW} GROUP BY 1",
)
add(
    "net_revenue_total",
    "finance",
    "SELECT SUM(l_extendedprice * (1 - l_discount)) AS v FROM lineitem",
)
add(
    "q6_1994",
    "finance",
    "SELECT SUM(l_extendedprice * l_discount) AS v FROM lineitem WHERE l_shipdate >= DATE '1994-01-01' "
    "AND l_shipdate < DATE '1995-01-01' AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity < 24",
)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for p in OUT.glob("*.yaml"):
        p.unlink()
    for rid, dash, kind, keys, sql in R:
        doc = {
            "id": rid,
            "dashboard": dash,
            "kind": kind,
            "keys": keys,
            "threshold": 0.0,
            "owner_mode": "auto",
            "hypothesis_overrides": {},
            "sql": sql,
        }
        (OUT / f"{rid}.yaml").write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
    print(len(R), "báo cáo")


if __name__ == "__main__":
    main()
