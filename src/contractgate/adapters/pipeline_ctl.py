"""Dieu khien pipeline cho lenh reset, nut "Lo ..." va nut mo phong doi nguon cua trang quan tri.

Day la NOI DUY NHAT ContractGate cham vao pipeline (test kien truc kiem): goi bo sinh nhu mot ung
dung ben ngoai (ghi vao Postgres) va doc status.json cua bo nap CDC. Ca ba la cong cu demo dong vai
he thong ben ngoai (SPEC 3.2 muc 2, 14), khong phai thao tac cua nguoi duyet: review.py va gate.py
khong goi toi day. Khong ghi thang vao `raw.*`, tru lenh reset (xoa bang de khoi tao lai demo).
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


def send_batch(scenario: str, ti_le_loi: float = 1.0) -> dict:
    return generator.send_batch(scenario, ti_le_loi=ti_le_loi)


FIX_MODES = generator.FIX_MODES


def apply_source_fix(order_ids: list[int], mode: str, params: dict) -> dict:
    """Mo phong doi nguon sua o nguon (ngoai ContractGate): danh sach don do nguoi goi dua vao."""
    return generator.apply_source_fix(order_ids, mode, params)
