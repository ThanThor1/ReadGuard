"""Workload benchmark (muc 13): 22 truy van TPC-H + 40 bao cao mau tren luoc do TPC-H.

Bao cao mau duoc viet sao cho moi phep toan (SUM, AVG, COUNT, MIN/MAX, ti so cung dong, ti so cua
tong, nguong WHERE, CASE, GROUP BY) xuat hien nhieu lan, kem vai cau truc chua co luat (window,
subquery) phai ra "Khong chac". Mot phan bao cao mau duoc GIU RIENG lam tap kiem thu, chi chay khi
bo luat da dong bang bang git tag `rules-frozen`.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

import sqlglot

TEST_SPLIT_SEED = 2026
N_TEST = 12


@dataclass(frozen=True)
class BenchReport:
    report_id: str
    group: str  # 'tpch' | 'mau_dev' | 'mau_test'
    sql_run: str  # SQL chay tren DuckDB
    sql_trino: str  # SQL dua cho bo luat (dialect Trino)


TEMPLATES: list[tuple[str, str]] = [
    ("T01", "SELECT SUM(l_extendedprice) AS v FROM lineitem"),
    ("T02", "SELECT l_returnflag, SUM(l_extendedprice) AS v FROM lineitem GROUP BY l_returnflag"),
    ("T03", "SELECT AVG(l_extendedprice) AS v FROM lineitem WHERE l_shipmode = 'AIR'"),
    ("T04", "SELECT o_orderpriority, AVG(o_totalprice) AS v FROM orders GROUP BY o_orderpriority"),
    ("T05", "SELECT COUNT(*) AS n FROM lineitem"),
    ("T06", "SELECT l_shipmode, COUNT(*) AS n FROM lineitem GROUP BY l_shipmode"),
    ("T07", "SELECT COUNT(l_extendedprice) AS n FROM lineitem WHERE l_quantity > 30"),
    ("T08", "SELECT MIN(l_extendedprice) AS mn, MAX(l_extendedprice) AS mx FROM lineitem"),
    ("T09", "SELECT o_orderstatus, MAX(o_totalprice) AS v FROM orders GROUP BY o_orderstatus"),
    ("T10", "SELECT AVG(l_extendedprice / l_quantity) AS unit_price FROM lineitem"),
    ("T11", "SELECT AVG(l_extendedprice * (1 - l_discount) / l_extendedprice) AS v FROM lineitem"),
    ("T12", "SELECT SUM(l_extendedprice * l_discount) / SUM(l_extendedprice) AS v FROM lineitem"),
    ("T13", "SELECT SUM(o_totalprice) / COUNT(*) AS v FROM orders"),
    ("T14", "SELECT COUNT(*) AS n FROM lineitem WHERE l_extendedprice > 50000"),
    ("T15", "SELECT COUNT(*) AS n FROM orders WHERE o_totalprice BETWEEN 100000 AND 200000"),
    (
        "T16",
        "SELECT l_shipmode, SUM(l_quantity) AS q FROM lineitem WHERE l_extendedprice < 10000 GROUP BY l_shipmode",
    ),
    ("T17", "SELECT SUM(CASE WHEN l_extendedprice > 30000 THEN 1 ELSE 0 END) AS n FROM lineitem"),
    (
        "T18",
        "SELECT SUM(CASE WHEN l_returnflag = 'R' THEN l_extendedprice ELSE 0 END) AS v FROM lineitem",
    ),
    (
        "T19",
        "SELECT AVG(CASE WHEN l_shipmode = 'MAIL' THEN 1.0 ELSE 0.0 END) AS share FROM lineitem",
    ),
    (
        "T20",
        "SELECT CASE WHEN o_totalprice > 200000 THEN 'lon' ELSE 'nho' END AS hang, COUNT(*) AS n FROM orders GROUP BY 1",
    ),
    (
        "T21",
        "SELECT FLOOR(l_extendedprice / 10000) AS bucket, COUNT(*) AS n FROM lineitem GROUP BY 1",
    ),
    (
        "T22",
        "SELECT o_orderpriority, COUNT(*) AS n FROM orders GROUP BY o_orderpriority HAVING SUM(o_totalprice) > 1000000",
    ),
    ("T23", "SELECT l_linestatus, AVG(l_discount) AS d FROM lineitem GROUP BY l_linestatus"),
    (
        "T24",
        "SELECT l_shipmode, AVG(l_quantity) AS q FROM lineitem WHERE l_shipmode IN ('AIR', 'RAIL') GROUP BY l_shipmode",
    ),
    ("T25", "SELECT COUNT(DISTINCT l_shipmode) AS n FROM lineitem"),
    (
        "T26",
        "SELECT o_orderpriority, COUNT(*) AS n FROM orders WHERE o_orderpriority <> '5-LOW' GROUP BY o_orderpriority",
    ),
    (
        "T27",
        "SELECT c_mktsegment, SUM(o_totalprice) AS v FROM orders JOIN customer ON o_custkey = c_custkey GROUP BY c_mktsegment",
    ),
    (
        "T28",
        "SELECT p_brand, SUM(l_extendedprice * (1 - l_discount)) AS rev FROM lineitem JOIN part ON l_partkey = p_partkey GROUP BY p_brand",
    ),
    (
        "T29",
        "SELECT AVG(l_extendedprice / o_totalprice) AS share FROM lineitem JOIN orders ON l_orderkey = o_orderkey",
    ),
    (
        "T30",
        "SELECT o_orderstatus, COUNT(*) AS n FROM orders JOIN lineitem ON o_orderkey = l_orderkey WHERE l_shipmode = 'TRUCK' GROUP BY o_orderstatus",
    ),
    ("T31", "SELECT SUM(l_extendedprice) - SUM(l_extendedprice * l_discount) AS net FROM lineitem"),
    ("T32", "SELECT AVG(o_totalprice + 100) AS v FROM orders"),
    ("T33", "SELECT ROUND(AVG(l_extendedprice), 2) AS v FROM lineitem"),
    (
        "T34",
        "SELECT l_orderkey, l_linenumber, SUM(l_extendedprice) OVER (PARTITION BY l_orderkey) AS v FROM lineitem WHERE l_orderkey < 200",
    ),
    (
        "T35",
        "SELECT COUNT(*) AS n FROM orders WHERE o_totalprice > (SELECT AVG(o_totalprice) FROM orders)",
    ),
    (
        "T36",
        "SELECT l_shipmode, COUNT(*) AS n FROM lineitem WHERE l_orderkey IN (SELECT o_orderkey FROM orders WHERE o_orderpriority = '1-URGENT') GROUP BY l_shipmode",
    ),
    (
        "T37",
        "SELECT o_orderpriority, MIN(o_orderdate) AS first_day FROM orders GROUP BY o_orderpriority",
    ),
    ("T38", "SELECT COUNT(o_orderpriority) AS n FROM orders"),
    ("T39", "SELECT SUM(l_quantity) AS q FROM lineitem WHERE l_shipmode IS NULL"),
    (
        "T40",
        "SELECT l_shipmode, MAX(l_extendedprice) AS v FROM lineitem GROUP BY l_shipmode ORDER BY v DESC LIMIT 3",
    ),
]


def held_out_ids() -> set[str]:
    ids = [t for t, _ in TEMPLATES]
    rng = random.Random(TEST_SPLIT_SEED)
    return set(rng.sample(ids, N_TEST))


def load_workload(tpch_queries: list[tuple[int, str]], include_test: bool) -> list[BenchReport]:
    out = []
    for nr, q in tpch_queries:
        q = q.strip().rstrip(";")
        trino = sqlglot.transpile(q, read="duckdb", write="trino")[0]
        out.append(BenchReport(f"Q{nr:02d}", "tpch", q, trino))
    test_ids = held_out_ids()
    for tid, sql in TEMPLATES:
        group = "mau_test" if tid in test_ids else "mau_dev"
        if group == "mau_test" and not include_test:
            continue
        duck = sqlglot.transpile(sql, read="trino", write="duckdb")[0]
        out.append(BenchReport(tid, group, duck, sql))
    return out
