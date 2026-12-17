"""Test lineage bắt buộc (SPEC §8.1)."""

import pytest

from readguard import schema as S
from readguard.gate.lineage import columns_read

SCHEMA = {
    "lineitem": dict(S.COLS["lineitem"]),
    "orders": dict(S.COLS["orders"]),
}
RF = ("lineitem", "l_returnflag")

CASES = [
    ("SELECT COUNT(*) FROM lineitem", False),
    ("SELECT SUM(l_quantity) FROM lineitem WHERE l_returnflag='R'", True),
    ("SELECT * FROM lineitem", True),
    (
        "SELECT o.o_orderpriority, SUM(li.l_extendedprice) FROM orders o JOIN lineitem li "
        "ON o.o_orderkey=li.l_orderkey GROUP BY 1",
        False,
    ),
    ("WITH t AS (SELECT l_returnflag AS f FROM lineitem) SELECT COUNT(*) FROM t WHERE f='A'", True),
    ("SELECT AVG(CASE WHEN l_returnflag='R' THEN 1.0 ELSE 0 END) FROM lineitem", True),
]


@pytest.mark.parametrize("sql,has_rf", CASES)
def test_bang_lineage(sql, has_rf):
    assert (RF in columns_read(sql, SCHEMA)) is has_rf


def test_count_star_rong():
    assert columns_read("SELECT COUNT(*) FROM lineitem", SCHEMA) == set()


def test_select_star_moi_cot():
    assert columns_read("SELECT * FROM lineitem", SCHEMA) == {
        ("lineitem", c) for c in S.names("lineitem")
    }


def test_join_co_extendedprice():
    got = columns_read(CASES[3][0], SCHEMA)
    assert ("lineitem", "l_extendedprice") in got and RF not in got
