"""Spike 1: Trino tao duoc bang Iceberg format v2 trong schema `raw`."""

from _common import q, trino_cur

cur = trino_cur()
q(cur, "CREATE SCHEMA IF NOT EXISTS iceberg.raw")
q(cur, "DROP TABLE IF EXISTS iceberg.raw.spike_orders")
q(
    cur,
    """CREATE TABLE iceberg.raw.spike_orders (
        order_id BIGINT, created_at TIMESTAMP(6), price DOUBLE, discount DOUBLE,
        status VARCHAR, customer_email VARCHAR, _cdc_ts TIMESTAMP(6))
       WITH (format_version = 2)""",
)
props = q(cur, 'SELECT key, value FROM iceberg.raw."spike_orders$properties"')
print(props)
fv = [v for k, v in props if k == "format-version"]
print(q(cur, "SHOW CREATE TABLE iceberg.raw.spike_orders")[0][0])
assert (
    fv == ["2"]
    or "format_version = 2" in q(cur, "SHOW CREATE TABLE iceberg.raw.spike_orders")[0][0]
)
print("OK: bang Iceberg v2 da tao")
