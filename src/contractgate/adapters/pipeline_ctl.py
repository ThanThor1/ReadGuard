"""Dieu khien pipeline cho lenh reset va nut "Lo ..." cua trang quan tri.

Day la cho DUY NHAT ContractGate cham vao pipeline: goi bo sinh nhu mot ung dung ben ngoai (ghi vao
Postgres) va doc status.json cua bo nap CDC de biet no da xa het chua. Khong ghi thang vao `raw.*`,
tru lenh reset (xoa bang de khoi tao lai demo - muc 14).
"""

from __future__ import annotations

import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

import trino

from contractgate.pipeline import generator

ROOT = Path(__file__).resolve().parents[3]
CDC_STATUS = Path(os.environ.get("CG_CDC_STATUS", ROOT / "data" / "cdc" / "status.json"))
TRINO_HOST = os.environ.get("CG_TRINO_HOST", "localhost")
TRINO_PORT = int(os.environ.get("CG_TRINO_PORT", "8080"))


class PipelineError(RuntimeError):
    pass


def _trino(sql: str):
    conn = trino.dbapi.connect(
        host=TRINO_HOST, port=TRINO_PORT, user="contractgate", catalog="iceberg"
    )
    cur = conn.cursor()
    cur.execute(sql)
    return cur.fetchall()


def cdc_status() -> dict:
    try:
        st = json.loads(CDC_STATUS.read_text())
    except (OSError, json.JSONDecodeError):
        return {"ok": False, "pending": None}
    age = (datetime.now(UTC) - datetime.fromisoformat(st["updated_at"])).total_seconds()
    st["ok"] = age < 10
    return st


def wait_cdc_idle(timeout: float = 60) -> None:
    """Cho bo nap CDC con song va khong con su kien chua ghi."""
    end = time.time() + timeout
    while time.time() < end:
        st = cdc_status()
        if st.get("ok") and st.get("pending") == 0:
            return
        time.sleep(0.5)
    raise PipelineError(
        "Bộ nạp CDC không phản hồi hoặc còn sự kiện chưa ghi (xem `docker compose logs cdc`)"
    )


def _raw_count() -> int | None:
    try:
        return _trino("SELECT COUNT(*) FROM iceberg.raw.orders")[0][0]
    except trino.exceptions.TrinoUserError:
        return None


def reset_pipeline(timeout: float = 60) -> None:
    """Xoa du lieu nguon + truth, cho CDC mang thao tac xoa sang Iceberg, roi xoa bang raw.orders."""
    wait_cdc_idle(timeout)
    generator.reset_source()
    end = time.time() + timeout
    while True:
        n = _raw_count()
        if n in (None, 0):
            break
        if time.time() > end:
            raise PipelineError("CDC chưa mang thao tác xóa sang Iceberg")
        time.sleep(0.5)
    wait_cdc_idle(timeout)
    _trino("DROP TABLE IF EXISTS iceberg.raw.orders")


def send_batch(scenario: str) -> dict:
    return generator.send_batch(scenario)
