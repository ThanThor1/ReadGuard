"""Test tung luat (U1-U10, N1-N3, Z1-Z3, G1-G3) va cac ca bien cua bo lan truyen."""

import pytest

from contractgate.core import rules
from contractgate.core.model import DriftLabel, DriftType, Verdict

S, K, U = Verdict.SAI, Verdict.KHONG_SAI, Verdict.KHONG_CHAC
BOTH = [
    DriftLabel("price", DriftType.UNIT_CHANGE, {"k": 1000.0}),
    DriftLabel("discount", DriftType.UNIT_CHANGE, {"k": 1000.0}),
]
PRICE = [DriftLabel("price", DriftType.UNIT_CHANGE, {"k": 1000.0})]
NEWV = [DriftLabel("status", DriftType.NEW_VALUE, {"new_values": ["HOAN_MOT_PHAN"]})]
NULLS = [DriftLabel("customer_email", DriftType.NULL_SPIKE, {"null_rate": 0.4})]


def ev(labels, sql):
    return rules.evaluate(labels, sql, "raw.orders")


UNIT_CASES = [
    # (sql, ket luan, luat phai co mat)
    ("SELECT price FROM orders", S, ["U1", "U8"]),
    ("SELECT MAX(price) FROM orders", S, ["U2", "U8"]),
    ("SELECT MIN(price) AS m FROM orders WHERE status = 'PAID'", S, ["U2", "U8"]),
    ("SELECT COUNT(price) FROM orders", K, ["U3"]),
    ("SELECT COUNT(*) FROM orders", K, ["G1"]),
    ("SELECT AVG(discount / price) FROM orders", K, ["U4", "U2b"]),
    ("SELECT SUM(discount) / SUM(price) FROM orders", S, ["U2", "U4b", "U8"]),
    ("SELECT SUM(price) / COUNT(*) FROM orders", S, ["U4b", "U8"]),
    ("SELECT AVG((price - discount) / price) FROM orders", K, ["U5", "U4", "U2b"]),
    ("SELECT SUM(price * 1.1) FROM orders", S, ["U6", "U2", "U8"]),
    ("SELECT AVG(price / 1000 / (discount / 1000)) FROM orders", K, ["U6", "U4"]),
    ("SELECT COUNT(*) FROM orders WHERE price BETWEEN 100 AND 500", S, ["U7"]),
    ("SELECT COUNT(*) FROM orders WHERE price IN (100, 200)", S, ["U7"]),
    ("SELECT COUNT(*) FROM orders WHERE discount > price * 0.1", K, ["U6", "U4"]),
    ("SELECT COUNT(*) FROM orders WHERE price IS NULL", K, []),
    ("SELECT SUM(CASE WHEN price > 500 THEN 1 ELSE 0 END) FROM orders", S, ["U7"]),
    ("SELECT SUM(CASE WHEN status = 'PAID' THEN price ELSE 0 END) FROM orders", S, ["U2", "U8"]),
    ("SELECT price, COUNT(*) FROM orders GROUP BY price", S, ["U9"]),
    ("SELECT status FROM orders GROUP BY status HAVING SUM(price) > 1000", S, ["U10"]),
    ("SELECT status, COUNT(*) FROM orders GROUP BY status HAVING COUNT(*) > 5", K, ["G1"]),
    ("SELECT AVG(price + 10) FROM orders", S, ["U5"]),
    ("SELECT AVG(ROUND(discount) / ROUND(price)) FROM orders", S, ["U6"]),
    ("SELECT AVG(ABS(discount) / ABS(price)) FROM orders", K, ["U4"]),
    ("SELECT AVG(CAST(discount AS DOUBLE) / CAST(price AS DOUBLE)) FROM orders", K, ["U4"]),
    ("SELECT AVG(COALESCE(discount, 0) / price) FROM orders", K, ["U4"]),
    ("SELECT * FROM orders", S, ["U8"]),
    ("SELECT order_id FROM orders ORDER BY price DESC LIMIT 10", U, ["G2"]),
    ("SELECT order_id FROM orders ORDER BY price", K, []),
    ("SELECT COUNT(DISTINCT price) FROM orders", U, ["G2"]),
    ("SELECT STDDEV(price) FROM orders", U, ["G2"]),
    ("SELECT my_udf(price) FROM orders", U, ["G2"]),
    ("SELECT CAST(price AS VARCHAR) FROM orders", U, ["G2"]),
    ("SELECT COUNT(*) FROM orders WHERE price > (SELECT AVG(price) FROM orders)", U, ["G2"]),
    (
        "SELECT COUNT(*) FROM orders WHERE order_id IN (SELECT order_id FROM orders WHERE status = 'PAID')",
        K,
        [],
    ),
    ("WITH x AS (SELECT price FROM orders) SELECT SUM(price) FROM x", U, ["G2"]),
    ("SELECT SUM(price) FROM orders UNION ALL SELECT 1", U, ["G2"]),
    ("SELECT CAST(created_at AS DATE) d, COUNT(*) FROM orders GROUP BY 1", K, ["G1"]),
]


@pytest.mark.parametrize("sql,verdict,must", UNIT_CASES)
def test_unit_change_rules(sql, verdict, must):
    v = ev(BOTH, sql)
    assert v.verdict is verdict, v.trace
    for rid in must:
        assert rid in v.rule_ids, (rid, v.rule_ids, v.trace)


def test_only_price_drifted_breaks_ratio():
    # discount khong drift: discount / price bi nhan 1/k tren dong moi -> AVG tron cu/moi -> sai.
    v = ev(PRICE, "SELECT AVG(discount / price) FROM orders")
    assert v.verdict is S and "U2" in v.rule_ids
    assert "chia 1000" in v.trace


def test_two_groups_different_k_are_separate():
    labels = [
        DriftLabel("price", DriftType.UNIT_CHANGE, {"k": 1000.0}),
        DriftLabel("discount", DriftType.UNIT_CHANGE, {"k": 10.0}),
    ]
    assert len(rules.group_labels(labels)) == 2
    assert ev(labels, "SELECT AVG(discount / price) FROM orders").verdict is S


def test_divided_unit_change_wording():
    v = ev(
        [DriftLabel("price", DriftType.UNIT_CHANGE, {"k": 0.001})], "SELECT SUM(price) FROM orders"
    )
    assert v.verdict is S and "chia 1000" in v.trace


def test_join_on_drifted_column_is_unsure():
    sql = "SELECT COUNT(*) FROM orders o JOIN prices p ON o.price = p.price"
    v = ev(BOTH, sql)
    assert v.verdict is U and v.rule_ids == ["G2"] and "JOIN" in v.trace


def test_join_not_on_drifted_column_uses_rules():
    sql = "SELECT c.region, SUM(o.price) FROM orders o JOIN customers c ON o.customer_email = c.email GROUP BY c.region"
    assert ev(BOTH, sql).verdict is S
    sql2 = "SELECT c.region, COUNT(*) FROM orders o JOIN customers c ON o.customer_email = c.email GROUP BY c.region"
    assert ev(BOTH, sql2).verdict is K


def test_qualified_column_of_other_table_not_drifted():
    sql = "SELECT SUM(p.price) FROM orders o JOIN prices p ON o.order_id = p.order_id"
    assert ev(BOTH, sql).verdict is K


def test_comma_join_condition_in_where():
    sql = "SELECT COUNT(*) FROM orders o, prices p WHERE o.price = p.price"
    assert ev(BOTH, sql).verdict is U


def test_unparseable_sql_is_unsure():
    v = ev(BOTH, "SELEC price FRM orders")
    assert v.verdict is U and "G2" in v.rule_ids


def test_report_on_other_table_g1():
    assert ev(BOTH, "SELECT SUM(price) FROM other_table").verdict is K


NEW_VALUE_CASES = [
    ("SELECT status, COUNT(*) FROM orders GROUP BY status", U, ["N1"]),
    ("SELECT status, COUNT(*) FROM orders GROUP BY 1", U, ["N1"]),
    ("SELECT COUNT(*) FROM orders WHERE status = 'REFUNDED'", U, ["N2"]),
    ("SELECT SUM(price) FROM orders WHERE status IN ('PAID', 'SHIPPED')", U, ["N2"]),
    ("SELECT COUNT(*) FROM orders WHERE status <> 'CANCELLED'", U, ["G2"]),
    ("SELECT SUM(price) FROM orders", K, ["N3"]),
    ("SELECT COUNT(status) FROM orders", K, []),
    ("SELECT COUNT(DISTINCT status) FROM orders", U, ["G2"]),
    ("SELECT SUM(CASE WHEN status = 'PAID' THEN 1 ELSE 0 END) FROM orders", U, ["G2"]),
    ("SELECT order_id FROM orders ORDER BY status", K, []),
]


@pytest.mark.parametrize("sql,verdict,must", NEW_VALUE_CASES)
def test_new_value_rules(sql, verdict, must):
    v = ev(NEWV, sql)
    assert v.verdict is verdict, v.trace
    for rid in must:
        assert rid in v.rule_ids, (rid, v.rule_ids, v.trace)


NULL_CASES = [
    ("SELECT COUNT(customer_email) FROM orders", S, ["Z1"]),
    ("SELECT COUNT(DISTINCT customer_email) FROM orders", S, ["Z1"]),
    ("SELECT COUNT(*) FROM orders WHERE customer_email IS NOT NULL", S, ["Z2"]),
    ("SELECT COUNT(*) FROM orders WHERE customer_email LIKE '%@vidu.vn'", S, ["Z2"]),
    ("SELECT COUNT(*) FROM orders", K, ["Z3"]),
    ("SELECT SUM(price) FROM orders", K, ["G1"]),
    ("SELECT customer_email, COUNT(*) FROM orders GROUP BY customer_email", U, ["G2"]),
    ("SELECT MAX(customer_email) FROM orders", U, ["G2"]),
]


@pytest.mark.parametrize("sql,verdict,must", NULL_CASES)
def test_null_spike_rules(sql, verdict, must):
    v = ev(NULLS, sql)
    assert v.verdict is verdict, v.trace
    for rid in must:
        assert rid in v.rule_ids, (rid, v.rule_ids, v.trace)


def test_mixed_labels_take_worst():
    labels = BOTH + NEWV
    v = ev(labels, "SELECT status, SUM(price) FROM orders GROUP BY status")
    assert v.verdict is S  # Sai (unit_change) > Khong chac (new_value)
    v2 = ev(labels, "SELECT status, COUNT(*) FROM orders GROUP BY status")
    assert v2.verdict is U


def test_no_labels():
    assert ev([], "SELECT SUM(price) FROM orders").verdict is K


MULTI = [
    DriftLabel("l_extendedprice", DriftType.UNIT_CHANGE, {"k": 100.0}, table="lineitem"),
    DriftLabel("o_totalprice", DriftType.UNIT_CHANGE, {"k": 100.0}, table="orders"),
]


def test_multi_table_money_group_cancels_on_same_row():
    sql = "SELECT AVG(l_extendedprice / o_totalprice) FROM lineitem JOIN orders ON l_orderkey = o_orderkey"
    v = rules.evaluate(MULTI, sql, "lineitem")
    assert v.verdict is K and "U4" in v.rule_ids
    # Chi lineitem drift: ti so bi nhan k -> sai.
    v1 = rules.evaluate(MULTI[:1], sql, "lineitem")
    assert v1.verdict is S


def test_multi_table_qualifier_resolution():
    sql = "SELECT SUM(o.o_totalprice) FROM orders o JOIN customer c ON o.o_custkey = c.c_custkey"
    assert rules.evaluate(MULTI, sql, "lineitem").verdict is S
    assert rules.evaluate(MULTI[:1], sql, "lineitem").verdict is K
