"""Tiện ích cho test integration: truy vấn Trino/Postgres và chờ CDC."""

from __future__ import annotations

import time
from pathlib import Path

import psycopg
import trino

from cgdemo.nguon import PgConfig

DEMO = Path(__file__).resolve().parents[2]  # folder demo/
CDC_STATUS = DEMO / "data" / "cdc" / "status.json"


def tq(sql: str):
    conn = trino.dbapi.connect(host="localhost", port=8080, user="test", catalog="iceberg")
    cur = conn.cursor()
    cur.execute(sql)
    return cur.fetchall()


def pg(sql: str, db: str = "shop"):
    with psycopg.connect(PgConfig().dsn(db)) as c:
        return c.execute(sql).fetchall()


def data_snapshots() -> list[tuple]:
    """Snapshot có thay đổi dữ liệu (bỏ snapshot rỗng lúc tạo bảng)."""
    try:
        rows = tq(
            'SELECT snapshot_id, parent_id, operation, summary FROM iceberg.raw."orders$snapshots" ORDER BY committed_at'
        )
    except trino.exceptions.TrinoUserError:
        return []
    return [r for r in rows if r[1] is not None or int(r[3].get("total-records", "0")) > 0]


def wait_new_snapshot(before: int, timeout: float = 40) -> None:
    end = time.time() + timeout
    while time.time() < end:
        if len(data_snapshots()) > before:
            return
        time.sleep(0.5)
    raise TimeoutError("CDC không tạo snapshot mới")
