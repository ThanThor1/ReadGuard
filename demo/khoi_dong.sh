#!/usr/bin/env bash
# Dựng toàn bộ demo bằng một lệnh (SPEC 3.3 mục 14.1), đợi mọi container sẵn sàng, in địa chỉ.
# Lần dựng đầu cần tải/build image và gửi dữ liệu seed: có thể mất 5-15 phút.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Chưa có .env: đã chép từ .env.example"
fi
set -a
# shellcheck disable=SC1091
. ./.env
set +a

# --wait: đợi các service có healthcheck chuyển sang healthy (demo-seed chạy một lần rồi kết thúc).
docker compose up -d --wait --wait-timeout "${CG_WAIT_TIMEOUT:-1800}"

cat <<MSG

Demo đã chạy:
  ContractGate, khu xem:   http://localhost:${CG_PORT:-8000}/
  ContractGate, khu duyệt: http://localhost:${CG_PORT:-8000}/duyet $([ "${ENABLE_KHU_DUYET:-true}" = "false" ] && echo "(đang tắt: ENABLE_KHU_DUYET=false)")
  Điều khiển demo:         http://localhost:${CGDEMO_PORT:-8010}/  (gửi lô, mô phỏng đội nguồn, Reset, đối chiếu)
  Superset:                http://localhost:${SUPERSET_PORT:-8088}/superset/dashboard/bao-cao-ban-hang/  (admin / admin)

Tắt: docker compose down   (giữ dữ liệu; thêm -v để xóa sạch)
MSG
