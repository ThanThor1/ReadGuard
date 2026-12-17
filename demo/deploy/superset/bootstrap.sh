#!/bin/bash
# Khởi tạo Superset lần đầu (idempotent) rồi chạy web server. Dashboard tạo bằng `build_dashboard.py` sau khi có dữ liệu.
set -e
superset db upgrade
superset fab create-admin --username admin --firstname Admin --lastname CG \
  --email admin@cg.local --password "${SUPERSET_ADMIN_PASSWORD:-admin}" 2>/dev/null || true
superset init
# Kết nối trino_iceberg do build_dashboard.py tạo qua REST API (set_database_uri chỉ sửa kết nối đã có).
exec gunicorn --bind 0.0.0.0:8088 --workers 2 --timeout 120 "superset.app:create_app()"
