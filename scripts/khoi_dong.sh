#!/usr/bin/env bash
# Dung toan bo ContractGate bang mot lenh (SPEC 3.1 muc 14.1), doi moi container san sang, in dia chi.
# Lan dung dau can tai/build image va khoi tao du lieu seed: co the mat 5-15 phut.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Chưa có .env: đã chép từ .env.example"
fi
set -a
# shellcheck disable=SC1091
. ./.env
set +a

# --wait: doi cac service co healthcheck chuyen sang healthy (contractgate healthy khi da khoi tao xong).
docker compose up -d --wait --wait-timeout "${CG_WAIT_TIMEOUT:-1800}"

cat <<MSG

ContractGate đã chạy:
  Khu xem:   http://localhost:${CG_PORT:-8000}/
  Khu duyệt: http://localhost:${CG_PORT:-8000}/duyet $([ "${ENABLE_KHU_DUYET:-true}" = "false" ] && echo "(đang tắt: ENABLE_KHU_DUYET=false)")
  Superset:  http://localhost:${SUPERSET_PORT:-8088}/superset/dashboard/bao-cao-ban-hang/  (admin / admin)

Tắt: docker compose down   (giữ dữ liệu; thêm -v để xóa sạch)
MSG
