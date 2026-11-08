#!/bin/bash
# Khởi tạo Superset lần đầu (idempotent) rồi chạy web server.
set -e
superset db upgrade
superset fab create-admin --username admin --firstname Admin --lastname CG \
  --email admin@contractgate.local --password admin 2>/dev/null || true
superset init
# Dashboard "Báo cáo bán hàng" xuất sẵn (build_dashboard.py); import tạo luôn kết nối trino_iceberg.
if [ -f /app/dashboards/bao_cao_ban_hang.zip ]; then
  superset import-dashboards -p /app/dashboards/bao_cao_ban_hang.zip -u admin || true
fi
superset set_database_uri -d trino_iceberg -u "trino://superset@trino:8080/iceberg" || true
exec gunicorn --bind 0.0.0.0:8088 --workers 2 --timeout 120 "superset.app:create_app()"
