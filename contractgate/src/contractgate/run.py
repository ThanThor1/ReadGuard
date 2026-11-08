"""Chạy dịch vụ ContractGate + trang quản trị: python -m contractgate.run
(chỉ dịch vụ, không web: python -m contractgate.run --khong-web)

Cấu hình qua biến môi trường CG_* (config.py). Lần đầu (chưa có mốc) tự khởi tạo từ dữ liệu đang có
trong bảng (SPEC 3.3 mục 10): không xóa, không ghi dữ liệu nào. Kho chưa sẵn sàng hoặc bảng chưa có
snapshot thì vẫn chạy; vòng nền thử khởi tạo lại mỗi lượt. Vòng nền là của dịch vụ, bật ở đây chứ
không ở trang web, nên bỏ web đi ContractGate vẫn tự kiểm và tự ghim.
"""

from __future__ import annotations

import argparse
import logging
import os

from contractgate.service import AUTO_INTERVAL, AutoChecker, Service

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
    ap.add_argument(
        "--khong-web",
        action="store_true",
        help="chỉ chạy vòng kiểm (luôn Tự động), không mở trang quản trị",
    )
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    svc = Service()
    try:
        latest = svc.khoi_tao(lam_lai=args.khoi_tao_lai)
    except Exception as e:  # noqa: BLE001 - kho chưa sẵn sàng: vẫn chạy web, vòng nền thử lại
        log.warning("Chưa khởi tạo được (%s); vòng nền sẽ thử lại", e)
    else:
        if latest is None:
            log.info("Bảng %s chưa có snapshot: chờ dữ liệu, vòng nền sẽ thử lại", svc.table)
        else:
            log.info("Mốc đã kiểm của %s = snapshot %s", svc.table, latest)
    checker = AutoChecker(svc, luon_kiem=args.khong_web)
    checker.start()
    if args.khong_web:
        log.info("Chạy không web: vòng kiểm mỗi %.0f giây, Ctrl+C để dừng", AUTO_INTERVAL)
        try:
            while checker.is_alive():
                checker.join(1.0)
        except KeyboardInterrupt:
            checker.stop.set()
        return
    # Nạp web chỉ khi cần: chạy --khong-web không cần FastAPI/uvicorn khởi động.
    import uvicorn

    from contractgate.api import create_app

    print(f"ContractGate: http://{args.host}:{args.port}/ (khu xem), /duyet (khu duyệt)")
    uvicorn.run(create_app(svc), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
