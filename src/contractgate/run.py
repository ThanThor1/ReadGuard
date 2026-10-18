"""Chay dich vu ContractGate + trang quan tri: python -m contractgate.run

Trong Docker (service `contractgate`, SPEC muc 14.1): so sach chua ton tai thi tu khoi tao (nhu lenh
reset, muc 10) de lan `docker compose up` dau co ngay 5 bao cao mau va du lieu seed.
"""

from __future__ import annotations

import argparse
import logging
import os
import time

import uvicorn

from contractgate.adapters import pipeline_ctl
from contractgate.api import create_app
from contractgate.service import STATE_PATH, Service

log = logging.getLogger("contractgate.run")


def wait_pipeline_ready(timeout: float) -> None:
    """Cho bo nap CDC bao trang thai (status.json moi cap nhat): khi ca he thong vua duoc dung, Java +
    Debezium can them thoi gian sau khi Postgres va Trino da healthy."""
    end = time.time() + timeout
    while time.time() < end:
        if pipeline_ctl.cdc_status().get("ok"):
            return
        time.sleep(2)
    raise pipeline_ctl.PipelineError(f"Bộ nạp CDC chưa sẵn sàng sau {timeout:.0f} giây")


def initialize(svc: Service, attempts: int, wait: float) -> None:
    wait_pipeline_ready(wait)
    for i in range(1, attempts + 1):
        try:
            svc.reset()
            return
        except Exception as e:
            if i == attempts:
                raise
            log.warning("Khởi tạo lần %d/%d lỗi: %s; thử lại sau 10 giây", i, attempts, e)
            time.sleep(10)


def main() -> None:
    ap = argparse.ArgumentParser(description="Dịch vụ ContractGate và trang quản trị")
    ap.add_argument("--host", default=os.environ.get("CG_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("CG_PORT", "8000")))
    ap.add_argument("--reset", action="store_true", help="reset dữ liệu demo trước khi chạy")
    ap.add_argument(
        "--cho-pipeline",
        type=float,
        default=float(os.environ.get("CG_WAIT_PIPELINE", "60")),
        help="số giây tối đa chờ bộ nạp CDC sẵn sàng trước khi khởi tạo",
    )
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    fresh = not STATE_PATH.exists()
    svc = Service()
    checked = svc.state.get_checked_snapshot(svc.table)
    if args.reset or fresh or checked is None or checked not in svc.snapshot_ids():
        # Chua co so sach (lan dung dau), hoac so sach khong khop bang Iceberg (bang da bi tao lai).
        log.info(
            "Khởi tạo dữ liệu demo (%s)…",
            "chưa có sổ sách" if fresh else "sổ sách không khớp Iceberg",
        )
        initialize(svc, attempts=3, wait=args.cho_pipeline)
        log.info("Khởi tạo xong")
    print(f"ContractGate: http://{args.host}:{args.port}/ (khu xem), /duyet (khu duyệt)")
    uvicorn.run(create_app(svc), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
