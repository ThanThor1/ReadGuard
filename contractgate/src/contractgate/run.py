"""Chay dich vu ContractGate + trang quan tri: python -m contractgate.run

Cau hinh qua bien moi truong CG_* (config.py). Lan dau (chua co moc) tu khoi tao tu du lieu dang co
trong bang (SPEC 3.3 muc 10): khong xoa, khong ghi du lieu nao. Kho chua san sang hoac bang chua co
snapshot thi van chay trang quan tri; vong nen thu khoi tao lai moi luot.
"""

from __future__ import annotations

import argparse
import logging
import os

import uvicorn

from contractgate.api import create_app
from contractgate.service import Service

log = logging.getLogger("contractgate.run")


def main() -> None:
    ap = argparse.ArgumentParser(description="Dịch vụ ContractGate và trang quản trị")
    ap.add_argument("--host", default=os.environ.get("CG_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("CG_PORT", "8000")))
    ap.add_argument(
        "--khoi-tao-lai",
        action="store_true",
        help="xóa sổ sách của ContractGate rồi học lại từ dữ liệu đang có (không đụng dữ liệu kho)",
    )
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    svc = Service()
    try:
        latest = svc.khoi_tao(lam_lai=args.khoi_tao_lai)
    except Exception as e:  # noqa: BLE001 - kho chua san sang: van chay web, vong nen thu lai
        log.warning("Chưa khởi tạo được (%s); vòng nền sẽ thử lại", e)
    else:
        if latest is None:
            log.info("Bảng %s chưa có snapshot: chờ dữ liệu, vòng nền sẽ thử lại", svc.table)
        else:
            log.info("Mốc đã kiểm của %s = snapshot %s", svc.table, latest)
    print(f"ContractGate: http://{args.host}:{args.port}/ (khu xem), /duyet (khu duyệt)")
    uvicorn.run(create_app(svc), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
