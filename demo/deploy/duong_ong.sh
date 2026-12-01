#!/bin/bash
# Demo đủ đường ống (M18): Postgres nguồn → Debezium (cdc) → Iceberg → dịch vụ ReadGuard → Superset.
# Chạy từ bất kỳ đâu, sau demo/deploy/khoi_dong.sh:
#   demo/deploy/duong_ong.sh giao-dien             # trang điều khiển demo: http://localhost:18095/
#   demo/deploy/duong_ong.sh reset                 # dừng cdc, readguard; xóa Postgres nguồn, namespace, trạng thái; bật lại
#   demo/deploy/duong_ong.sh lo --next             # ứng dụng ghi thêm một lô, đợi CDC và ReadGuard, cập nhật dashboard
#   demo/deploy/duong_ong.sh lo --until 12         # ghi tới lô 12 (mỗi lô vẫn một giao dịch)
#   demo/deploy/duong_ong.sh lo --next --config bench/configs/<x>.yaml --seed 3   # lần chạy khác (reset trước)
#   demo/deploy/duong_ong.sh trang-thai            # status.json của cdc, lô ReadGuard đã xử lý
#   demo/deploy/duong_ong.sh dashboard             # dựng dashboard Superset của namespace này
#   demo/deploy/duong_ong.sh kiem-tra [--config …] # kiểm tra cầu nối với benchmark (check-pipeline)
set -euo pipefail
DEPLOY="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$DEPLOY/../.." && pwd)"
cd "$DEPLOY"
[ -f .env ] || cp .env.example .env
set -a; . ./.env; set +a
export CG_NAMESPACE="${CG_SVC_NS:-cg_svc}" CG_S3_KEY="$MINIO_USER" CG_S3_SECRET="$MINIO_PASSWORD"
export CG_ICEBERG_REST="http://localhost:${ICEBERG_REST_PORT}" CG_S3_ENDPOINT="http://localhost:${MINIO_PORT}"
export SUPERSET_PORT CG_WEB_PORT MINIO_CONSOLE_PORT CG_PG_PORT="${SOURCE_DB_PORT:-15432}" CG_PG_PASSWORD="${SOURCE_DB_PASSWORD:-shop}" PYTHONDONTWRITEBYTECODE=1
PY="$ROOT/.venv-cg/bin/python"

case "${1:-}" in
  reset)
    shift
    docker compose stop cdc readguard
    (cd "$ROOT" && "$PY" -m demo app --reset "$@")
    docker compose run --rm --no-deps --entrypoint sh cdc -c 'rm -rf /state/*'
    docker compose run --rm --no-deps --entrypoint sh readguard -c 'rm -f /state/serve_state.duckdb /state/serve_state.duckdb.wal'
    docker compose up -d cdc readguard
    echo "Đã đặt lại đường ống (namespace $CG_NAMESPACE). Ghi lô đầu: $0 lo --next"
    ;;
  lo)
    shift
    cd "$ROOT" && "$PY" -m demo app --wait "$@"
    ;;
  trang-thai)
    docker compose exec -T cdc cat /state/status.json | "$PY" -c "
import json, sys; s = json.load(sys.stdin)
print('CDC: lô đã nạp', s['loaded_batch'], '· sự kiện chờ marker', s['pending_events'], '· lỗi cuối', s['last_error'])"
    docker compose logs --tail 3 readguard
    ;;
  dashboard)
    shift
    cd "$ROOT" && "$PY" -m demo compare
    "$PY" "$DEPLOY/superset/build_dashboard.py" --url "http://localhost:${SUPERSET_PORT}" \
      --password "$SUPERSET_ADMIN_PASSWORD" --ns "$CG_NAMESPACE" --slug readguard-duong-ong \
      --title "ReadGuard: Postgres → Debezium → Iceberg → ReadGuard" "$@"
    echo "Dashboard: http://localhost:${SUPERSET_PORT}/superset/dashboard/readguard-duong-ong/"
    ;;
  giao-dien)
    shift
    cd "$ROOT" && exec "$PY" -m demo dieu-khien "$@"
    ;;
  kiem-tra)
    shift
    cd "$ROOT" && "$PY" -m demo check-pipeline "$@"
    ;;
  *)
    sed -n '2,12p' "$0"; exit 2 ;;
esac
