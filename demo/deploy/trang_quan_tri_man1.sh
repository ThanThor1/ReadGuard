#!/bin/bash
# Trang quản trị của data engineer cho màn 1 (namespace cg_unit), chạy trên máy (không trong container), cổng 18090,
# chỉ 6 báo cáo giống dashboard màn 1. Dừng: pkill -f "[#] trang_quan_tri_man1"
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a; . demo/deploy/.env; set +a
export CG_NAMESPACE=cg_unit CG_S3_KEY="$MINIO_USER" CG_S3_SECRET="$MINIO_PASSWORD" PYTHONDONTWRITEBYTECODE=1
export CG_WEB_REPORTS="rev_total:Doanh thu thuần,q6:Doanh thu đơn ưu đãi (1994),return_rate:Tỉ lệ trả hàng,returned_qty:Số lượng hàng bị trả,line_count:Số dòng đơn hàng,avg_discount:Mức chiết khấu trung bình"
exec .venv-cg/bin/python -c "# trang_quan_tri_man1
import bench  # cấu hình bench/readguard.yaml
from readguard.web.app import IcebergSource, run
run(IcebergSource(), '127.0.0.1', 18090)
"
