"""Dòng lệnh của demo:

python -m cgdemo app                         trang Điều khiển demo (cổng CGDEMO_PORT, mặc định 8010)
python -m cgdemo seed                        gửi 5 lô bình thường nếu nguồn còn rỗng (service demo-seed)
python -m cgdemo reset                       xóa dữ liệu demo, gửi 5 lô, ContractGate khởi tạo lại
python -m cgdemo lo unit_change [--cho]      ứng dụng nguồn gửi một lô
python -m cgdemo sua-nguon 3 sua [--cho]     đội nguồn sửa các dòng của hồ sơ #3
"""

from __future__ import annotations

import argparse
import json
import logging


def main() -> None:
    from cgdemo import dieu_khien

    ap = argparse.ArgumentParser(
        prog="python -m cgdemo", description="Công cụ demo của ContractGate"
    )
    sub = ap.add_subparsers(dest="lenh", required=True)
    sub.add_parser("app", help="trang Điều khiển demo")
    sub.add_parser("seed", help="gửi 5 lô bình thường nếu nguồn còn rỗng")
    sub.add_parser("reset", help="xóa dữ liệu demo, gửi 5 lô, ContractGate khởi tạo lại")
    p = sub.add_parser("lo", help="ứng dụng nguồn gửi một lô")
    p.add_argument("scenario", choices=dieu_khien.SCENARIOS)
    p.add_argument("--ti-le-loi", type=float, default=1.0)
    p.add_argument("--cho", action="store_true", help="chờ CDC tạo snapshot")
    p = sub.add_parser("sua-nguon", help="đội nguồn sửa các dòng nghi lỗi của một hồ sơ")
    p.add_argument("incident_id", type=int)
    p.add_argument("mode", choices=dieu_khien.FIX_MODES)
    p.add_argument("--cho", action="store_true", help="chờ CDC tạo snapshot")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")

    if args.lenh == "app":
        from cgdemo import app

        app.main()
    elif args.lenh == "seed":
        from cgdemo import seed

        seed.main()
    elif args.lenh == "reset":
        print(json.dumps(dieu_khien.reset_toan_bo(), ensure_ascii=False))
    elif args.lenh == "lo":
        info = dieu_khien.gui_lo(args.scenario, args.ti_le_loi, wait=args.cho)
        print(json.dumps(info, ensure_ascii=False, default=str))
    else:
        info = dieu_khien.sua_nguon(args.incident_id, args.mode, wait=args.cho)
        print(json.dumps(info, ensure_ascii=False, default=str))


main()
