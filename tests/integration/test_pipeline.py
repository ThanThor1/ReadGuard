"""Giai doan 2: pipeline that (Postgres -> Debezium -> Iceberg). Can `docker compose up -d`."""

import itertools

import pytest

from contractgate.adapters.pipeline_ctl import reset_pipeline
from contractgate.pipeline.generator import send_batch

from .helpers import data_snapshots, pg, tq, wait_new_snapshot

pytestmark = pytest.mark.integration


def test_five_normal_batches_make_five_snapshots():
    reset_pipeline()
    assert data_snapshots() == []
    sent = 0
    for i in range(5):
        info = send_batch("normal")
        sent += info["n_orders"]
        wait_new_snapshot(i)
    snaps = data_snapshots()
    assert len(snaps) == 5
    # Chuoi cha -> con lien tuc, moi lo mot snapshot.
    for a, b in itertools.pairwise(snaps):
        assert b[1] == a[0]
    n_iceberg = tq("SELECT COUNT(*) FROM iceberg.raw.orders")[0][0]
    n_pg = pg("SELECT COUNT(*) FROM orders")[0][0]
    assert n_iceberg == n_pg == sent
    assert pg("SELECT COUNT(*) FROM orders", "truth")[0][0] == sent
    # Ban nguon va ban sach giong nhau voi lo normal.
    s1 = tq("SELECT SUM(price) FROM iceberg.raw.orders")[0][0]
    s2 = pg("SELECT SUM(price) FROM orders", "truth")[0][0]
    assert abs(s1 - s2) < 1e-6 * s2


def test_update_and_delete_follow_source():
    reset_pipeline()
    send_batch("normal")
    wait_new_snapshot(0)
    pg_ids = [r[0] for r in pg("SELECT order_id FROM orders ORDER BY order_id LIMIT 3")]
    import psycopg

    from contractgate.pipeline.generator import PgConfig

    with psycopg.connect(PgConfig().dsn("shop")) as c:
        c.execute("UPDATE orders SET price = 1 WHERE order_id = %s", (pg_ids[0],))
        c.execute("DELETE FROM orders WHERE order_id = %s", (pg_ids[1],))
    wait_new_snapshot(1)
    assert len(data_snapshots()) == 2  # UPDATE + DELETE cung giao dich -> mot snapshot
    assert tq(f"SELECT price FROM iceberg.raw.orders WHERE order_id = {pg_ids[0]}") == [[1.0]]
    assert tq(f"SELECT COUNT(*) FROM iceberg.raw.orders WHERE order_id = {pg_ids[1]}") == [[0]]
