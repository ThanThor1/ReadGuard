"""Phan thuan cua bo nap CDC: chuyen su kien Debezium -> MERGE (khong can Docker)."""

import pytest

pytest.importorskip("trino")

from contractgate.pipeline.cdc_ingest import build_merge, latest_per_order, parse_event

AFTER = {
    "order_id": 7,
    "created_at": 1767254400000000,
    "price": 300.0,
    "discount": 15.5,
    "status": "PAID",
    "customer_email": "a'b@x.vn",
}


def test_parse_insert_update_delete():
    c = parse_event(
        {"op": "c", "after": AFTER, "source": {"ts_ms": 1767254401000, "lsn": 10, "txId": 5}}
    )
    assert c["op"] == "u" and c["order_id"] == 7
    assert c["row"]["created_at"] == "2026-01-01 08:00:00"
    assert c["row"]["_cdc_ts"] == "2026-01-01 08:00:01"
    d = parse_event(
        {"op": "d", "before": {"order_id": 7}, "after": None, "source": {"lsn": 11, "txId": 6}}
    )
    assert d["op"] == "d" and d["row"] is None
    assert parse_event({"op": "t", "source": {}}) is None
    assert c["key"] != d["key"]


def test_latest_per_order_and_merge_text():
    e1 = parse_event({"op": "c", "after": AFTER, "source": {"ts_ms": 1, "lsn": 1, "txId": 1}})
    e2 = parse_event(
        {"op": "u", "after": {**AFTER, "price": 999.0}, "source": {"ts_ms": 2, "lsn": 2, "txId": 2}}
    )
    e3 = parse_event({"op": "d", "before": {"order_id": 8}, "source": {"lsn": 3, "txId": 3}})
    latest = latest_per_order([e1, e2, e3])
    assert [e["order_id"] for e in latest] == [7, 8] and latest[0]["row"]["price"] == 999.0
    sql = build_merge([e1, e2, e3], "iceberg.raw.orders")
    assert sql.count("BIGINT '7'") == 1  # moi order_id mot dong nguon
    assert "a''b@x.vn" in sql  # dau nhay duoc thoat
    assert "WHEN MATCHED AND s.op = 'd' THEN DELETE" in sql
    assert "CAST(NULL AS DOUBLE)" in sql
