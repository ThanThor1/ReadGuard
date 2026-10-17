"""Spike 5: Debezium nhung (pydbzengine) doc thay doi bang `orders` tu WAL cua Postgres."""

import json
import os
import tempfile
import threading
import time

import psycopg
from pydbzengine import BasePythonChangeHandler, DebeziumJsonEngine

PG = "host=localhost port=55432 user=postgres password=postgres dbname=shop"
with psycopg.connect(PG, autocommit=True) as c:
    c.execute("DROP TABLE IF EXISTS orders")
    c.execute(
        """CREATE TABLE orders (order_id BIGINT PRIMARY KEY, created_at TIMESTAMP, price DOUBLE PRECISION,
           discount DOUBLE PRECISION, status VARCHAR, customer_email VARCHAR)"""
    )
    c.execute(
        "SELECT pg_drop_replication_slot(slot_name) FROM pg_replication_slots WHERE slot_name='spike_slot'"
    )

events = []


class Collect(BasePythonChangeHandler):
    def handleJsonBatch(self, records):
        for r in records:
            v = r.value()
            events.append(json.loads(str(v)) if v is not None else None)


tmp = tempfile.mkdtemp()
props = {
    "name": "spike",
    "connector.class": "io.debezium.connector.postgresql.PostgresConnector",
    "offset.storage": "org.apache.kafka.connect.storage.FileOffsetBackingStore",
    "offset.storage.file.filename": f"{tmp}/offsets.dat",
    "offset.flush.interval.ms": "1000",
    "database.hostname": "localhost",
    "database.port": "55432",
    "database.user": "postgres",
    "database.password": "postgres",
    "database.dbname": "shop",
    "topic.prefix": "spike",
    "table.include.list": "public.orders",
    "plugin.name": "pgoutput",
    "slot.name": "spike_slot",
    "publication.name": "spike_pub",
    "publication.autocreate.mode": "filtered",
    "snapshot.mode": "initial",
    "tombstones.on.delete": "false",
    "decimal.handling.mode": "double",
    "key.converter.schemas.enable": "false",
    "value.converter.schemas.enable": "false",
}
engine = DebeziumJsonEngine(properties=props, handler=Collect())
t = threading.Thread(target=engine.run, daemon=True)
t.start()
time.sleep(12)  # cho connector khoi dong, tao slot

with psycopg.connect(PG) as c:  # mot giao dich
    for i in range(1, 4):
        c.execute(
            "INSERT INTO orders VALUES (%s, now(), %s, 1, 'PAID', %s)", (i, 100.0 * i, f"u{i}@x.vn")
        )
with psycopg.connect(PG, autocommit=True) as c:
    c.execute("UPDATE orders SET price = 999 WHERE order_id = 2")
    c.execute("DELETE FROM orders WHERE order_id = 3")
time.sleep(6)
engine.close()
for e in events:
    if e:
        print(e["op"], (e.get("after") or e.get("before")), "ts_ms=", e["source"]["ts_ms"])
ops = [e["op"] for e in events if e]
print("ops:", ops)
assert ops == ["c", "c", "c", "u", "d"], ops
print("OK: Debezium nhung doc duoc INSERT/UPDATE/DELETE")
os._exit(0)  # JVM con luong non-daemon, khong tu thoat
