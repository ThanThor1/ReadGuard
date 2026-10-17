"""Chay dich vu ContractGate + trang quan tri: python -m contractgate.run"""

from __future__ import annotations

import argparse
import logging
import os

import uvicorn

from contractgate.api import create_app
from contractgate.service import Service


def main() -> None:
    ap = argparse.ArgumentParser(description="Dịch vụ ContractGate và trang quản trị")
    ap.add_argument("--host", default=os.environ.get("CG_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("CG_PORT", "8000")))
    ap.add_argument("--reset", action="store_true", help="reset dữ liệu demo trước khi chạy")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    svc = Service()
    checked = svc.state.get_checked_snapshot(svc.table)
    if args.reset or checked is None or checked not in svc.snapshot_ids():
        # So sach khong khop bang Iceberg (lan dau, hoac bang da bi tao lai): khoi tao lai demo.
        logging.info("Khởi tạo dữ liệu demo (reset)…")
        svc.reset()
    print(f"ContractGate: http://{args.host}:{args.port}/")
    uvicorn.run(create_app(svc), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
