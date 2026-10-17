from contractgate.adapters.memory import MemoryLakehouse

COLS = {"order_id": "BIGINT", "price": "DOUBLE", "status": "VARCHAR"}


def test_snapshots_chain_and_changed_rows():
    m = MemoryLakehouse()
    s0 = m.create_table("raw.orders", COLS)
    s1 = m.commit(
        "raw.orders",
        [
            {"order_id": 1, "price": 10.0, "status": "PAID"},
            {"order_id": 2, "price": 20.0, "status": "PAID"},
        ],
    )
    s2 = m.commit(
        "raw.orders",
        [
            {"order_id": 2, "price": 99.0, "status": "PAID"},
            {"order_id": 3, "price": 5.0, "status": "X"},
        ],
        deletes=[1],
    )
    snaps = m.list_snapshots("raw.orders")
    assert [s.id for s in snaps] == [s0, s1, s2]
    assert snaps[2].parent_id == s1 and snaps[0].parent_id is None
    assert sorted(r["order_id"] for r in m.changed_rows("raw.orders", s1, s2)) == [2, 3]
    assert m.run_sql_at("SELECT SUM(price) AS t FROM orders", "raw.orders", s1) == [{"t": 30.0}]
    assert m.run_sql_at("SELECT SUM(price) AS t FROM orders", "raw.orders", s2) == [{"t": 104.0}]
    assert m.run_sql_at("SELECT COUNT(*) AS n FROM orders", "raw.orders", s0) == [{"n": 0}]
