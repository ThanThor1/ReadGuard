#!/usr/bin/env bash
# Dung toan bo demo bang mot lenh (SPEC 3.3 muc 14.1), doi moi container san sang, in dia chi.
# Lan dung dau can tai/build image va gui du lieu seed: co the mat 5-15 phut.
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

# --wait: doi cac service co healthcheck chuyen sang healthy (demo-seed chay mot lan roi ket thuc).
docker compose up -d --wait --wait-timeout "${CG_WAIT_TIMEOUT:-1800}"

cat <<MSG

Demo đã chạy:
  ContractGate, khu xem:   http://localhost:${CG_PORT:-8000}/
  ContractGate, khu duyệt: http://localhost:${CG_PORT:-8000}/duyet $([ "${ENABLE_KHU_DUYET:-true}" = "false" ] && echo "(đang tắt: ENABLE_KHU_DUYET=false)")
  Điều khiển demo:         http://localhost:${CGDEMO_PORT:-8010}/  (gửi lô, mô phỏng đội nguồn, Reset, đối chiếu)
  Superset:                http://localhost:${SUPERSET_PORT:-8088}/superset/dashboard/bao-cao-ban-hang/  (admin / admin)

Tắt: docker compose down   (giữ dữ liệu; thêm -v để xóa sạch)
MSG
