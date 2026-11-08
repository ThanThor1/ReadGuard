"""Điều khiển demo (SPEC 3.3 mục 14.2): đóng vai các hệ thống BÊN NGOÀI ContractGate.

- ứng dụng nguồn: gửi lô đơn vào Postgres (nguon.send_batch);
- đội nguồn: sửa/xóa đúng các đơn của một hồ sơ (nguon.apply_source_fix);
- Reset: xóa Postgres nguồn và truth, xóa raw.orders và bao_cao.*, gửi 5 lô, rồi gọi khởi tạo lại của
  ContractGate.

ContractGate chỉ được gọi qua HTTP API (không đọc sổ sách của nó). Kho chỉ được đọc, trừ các lệnh DROP
của Reset: demo dọn bảng của chính môi trường demo, ContractGate không có lệnh nào như vậy.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx
import trino

from cgdemo import nguon

log = logging.getLogger("cgdemo")

DEMO = Path(__file__).resolve().parents[2]  # folder demo/
CDC_STATUS = Path(os.environ.get("CG_CDC_STATUS", DEMO / "data" / "cdc" / "status.json"))
TRINO_HOST = os.environ.get("CG_TRINO_HOST", "localhost")
TRINO_PORT = int(os.environ.get("CG_TRINO_PORT", "8080"))
CATALOG = "iceberg"
TABLE = os.environ.get("CG_TABLE", "raw.orders")
REPORT_SCHEMA = os.environ.get("CG_REPORT_SCHEMA", "bao_cao")
CONTRACTGATE_URL = os.environ.get("CGDEMO_CONTRACTGATE_URL", "http://localhost:8000")
INIT_BATCHES = 5
SCENARIOS = nguon.SCENARIOS
FIX_MODES = nguon.FIX_MODES


class DemoError(RuntimeError):
    pass


def _trino(sql: str):
    conn = trino.dbapi.connect(host=TRINO_HOST, port=TRINO_PORT, user="cgdemo", catalog=CATALOG)
    cur = conn.cursor()
    cur.execute(sql)
    return cur.fetchall()


# ---- bộ nạp CDC (đọc status.json của nó) ------------------------------------------------------
def cdc_status() -> dict:
    try:
        st = json.loads(CDC_STATUS.read_text())
    except (OSError, json.JSONDecodeError):
        return {"ok": False, "pending": None}
    age = (datetime.now(UTC) - datetime.fromisoformat(st["updated_at"])).total_seconds()
    st["ok"] = age < 10
    return st


def wait_cdc_ready(timeout: float = 300) -> None:
    """Khi cả hệ thống vừa được dựng, Java + Debezium cần thêm thời gian sau khi Postgres, Trino healthy."""
    end = time.time() + timeout
    while time.time() < end:
        if cdc_status().get("ok"):
            return
        time.sleep(2)
    raise DemoError(f"Bộ nạp CDC chưa sẵn sàng sau {timeout:.0f} giây")


def wait_cdc_idle(timeout: float = 60) -> None:
    """Chờ bộ nạp CDC còn sống và không còn sự kiện chưa ghi."""
    end = time.time() + timeout
    while time.time() < end:
        st = cdc_status()
        if st.get("ok") and st.get("pending") == 0:
            return
        time.sleep(0.5)
    raise DemoError(
        "Bộ nạp CDC không phản hồi hoặc còn sự kiện chưa ghi (xem `docker compose logs cdc`)"
    )


# ---- kho (chỉ đọc) ----------------------------------------------------------------------------
_adapter = None


def adapter():
    """IcebergTrinoAdapter của ContractGate, dùng như thư viện chỉ đọc (danh sách snapshot, chạy SQL)."""
    global _adapter
    if _adapter is None:
        from contractgate.adapters.iceberg_trino import IcebergTrinoAdapter

        _adapter = IcebergTrinoAdapter(TRINO_HOST, TRINO_PORT, user="cgdemo")
    return _adapter


def snapshot_ids() -> list[int]:
    return [s.id for s in adapter().list_snapshots(TABLE)]


def wait_new_snapshot(before: list[int], timeout: float = 40, must_contain=None) -> int:
    """Chờ CDC tạo snapshot mới (sau `before`). must_contain: hàm kiểm tra snapshot mới."""
    end = time.time() + timeout
    while time.time() < end:
        fresh = [i for i in snapshot_ids() if i not in before]
        if fresh and must_contain is None:
            return fresh[-1]
        for sid in fresh:
            if must_contain is not None and must_contain(sid):
                return sid
        time.sleep(0.5)
    raise TimeoutError(f"Hết {timeout:.0f} giây mà CDC chưa tạo snapshot mới cho {TABLE}")


def _raw_count() -> int | None:
    try:
        return _trino(f"SELECT COUNT(*) FROM {CATALOG}.{TABLE}")[0][0]
    except trino.exceptions.TrinoUserError:
        return None


# ---- ContractGate qua HTTP --------------------------------------------------------------------
class ContractGate:
    """HTTP API của ContractGate. Demo không đọc sổ sách của nó, chỉ đọc những gì nó công bố."""

    def __init__(self, url: str = CONTRACTGATE_URL, client: httpx.Client | None = None) -> None:
        self.c = client or httpx.Client(base_url=url, timeout=120)

    def state(self) -> dict:
        r = self.c.get("/api/state")
        r.raise_for_status()
        return r.json()

    def incident(self, incident_id: int) -> dict:
        for inc in self.state()["incidents"]:
            if int(inc["id"]) == int(incident_id):
                return inc
        raise KeyError(incident_id)

    def khoi_tao(self) -> dict:
        r = self.c.post("/api/khoi-tao")
        r.raise_for_status()
        return r.json()


# ---- ứng dụng nguồn, đội nguồn ----------------------------------------------------------------
def gui_lo(scenario: str, ti_le_loi: float = 1.0, wait: bool = False) -> dict:
    """Ứng dụng nguồn ghi một lô vào Postgres. wait: chờ CDC tạo snapshot của lô đó."""
    if scenario not in SCENARIOS:
        raise ValueError(f"Kịch bản không hợp lệ: {scenario}")
    before = snapshot_ids() if wait else []
    info = nguon.send_batch(scenario, ti_le_loi=ti_le_loi)
    if wait:
        info["snapshot_id"] = wait_new_snapshot(before)
    return info


def sua_nguon_dong(row_keys: list[int], params: dict, mode: str, wait: bool = False) -> dict:
    """Đội nguồn sửa/xóa đúng các đơn này ở Postgres nguồn (một giao dịch)."""
    if mode not in FIX_MODES:
        raise ValueError(f"Chế độ không hợp lệ: {mode}")
    before = snapshot_ids() if wait else []
    info = nguon.apply_source_fix(row_keys, mode, params)
    if wait and (info["n_updated"] or info["n_deleted"]):
        info["snapshot_id"] = wait_new_snapshot(before)
    return info


def sua_nguon(
    incident_id: int, mode: str, cg: ContractGate | None = None, wait: bool = False
) -> dict:
    """Nút mô phỏng đội nguồn: lấy row_keys và tham số của hồ sơ qua API của ContractGate."""
    inc = (cg or ContractGate()).incident(incident_id)
    params = {"drift_type": inc["drift_type"], "columns": inc["columns"], **inc["params"]}
    return sua_nguon_dong(inc["row_keys"], params, mode, wait)


# ---- Reset ------------------------------------------------------------------------------------
def _drop_demo_tables() -> None:
    _trino(f"DROP TABLE IF EXISTS {CATALOG}.{TABLE}")
    _trino(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{REPORT_SCHEMA}")
    rows = _trino(
        f"SELECT table_name FROM {CATALOG}.information_schema.tables "
        f"WHERE table_schema = '{REPORT_SCHEMA}'"
    )
    for (t,) in rows:
        _trino(f"DROP TABLE IF EXISTS {CATALOG}.{REPORT_SCHEMA}.{t}")


def xoa_du_lieu(timeout: float = 60) -> None:
    """Xóa Postgres nguồn và truth, raw.orders và bao_cao.*.

    Thứ tự: xóa ở nguồn trước và chờ CDC mang thao tác xóa sang Iceberg, rồi mới DROP raw.orders; như vậy
    bộ nạp không còn sự kiện cũ nào ghi vào bảng mới.
    """
    wait_cdc_idle(timeout)
    nguon.reset_source()
    end = time.time() + timeout
    while _raw_count() not in (None, 0):
        if time.time() > end:
            raise DemoError("CDC chưa mang thao tác xóa sang Iceberg")
        time.sleep(0.5)
    wait_cdc_idle(timeout)
    _drop_demo_tables()


def reset_toan_bo(
    khoi_tao: Callable[[], object] | None = None, n_batches: int = INIT_BATCHES, timeout: float = 60
):
    """Xóa toàn bộ dữ liệu demo, gửi n lô bình thường, rồi ContractGate khởi tạo lại (mặc định qua HTTP)."""
    xoa_du_lieu(timeout)
    for i in range(n_batches):
        info = gui_lo("normal", wait=True)
        log.info("Reset: lô %d/%d, %d đơn", i + 1, n_batches, info["n_orders"])
    return (khoi_tao or ContractGate().khoi_tao)()
