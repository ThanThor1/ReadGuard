#!/bin/bash
# Dựng hạ tầng M7 (cộng Postgres nguồn và bộ nạp CDC của M18) rồi đợi mọi container `healthy` (SPEC §14). Chạy từ bất kỳ đâu: demo/deploy/khoi_dong.sh
set -euo pipefail
cd "$(dirname "$0")"
[ -f .env ] || cp .env.example .env
set -a; . ./.env; set +a
docker compose up -d --build
echo "Đợi các container healthy..."
for i in $(seq 1 120); do
  st=$(docker compose ps --format '{{.Service}} {{.Health}}')
  if ! echo "$st" | grep -qv ' healthy$'; then
    echo "$st"
    echo "Tất cả healthy sau $((i * 5)) giây."
    break
  fi
  if [ "$i" = 120 ]; then echo "$st"; echo "LỖI: quá 10 phút chưa healthy" >&2; exit 1; fi
  sleep 5
done
cat <<MSG
Trino:        http://localhost:${TRINO_PORT}        (python -m demo load-trino / serve-trino)
Iceberg REST: http://localhost:${ICEBERG_REST_PORT}
MinIO:        http://localhost:${MINIO_CONSOLE_PORT}  (${MINIO_USER} / mật khẩu trong .env)
Superset:     http://localhost:${SUPERSET_PORT}/superset/dashboard/readguard/  (admin / mật khẩu trong .env)
ReadGuard: http://localhost:${CG_WEB_PORT}/   (trang theo dõi; dịch vụ xử lý namespace ${CG_SVC_NS})
Postgres nguồn: 127.0.0.1:${SOURCE_DB_PORT:-15432} (shop/shop)

>>> DEMO ĐỦ ĐƯỜNG ỐNG: http://localhost:${APP_PORT:-18095}/  (bấm "Ghi lô tiếp theo")
MSG
