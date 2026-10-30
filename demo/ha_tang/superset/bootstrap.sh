#!/bin/bash
# Khoi tao Superset lan dau (idempotent) roi chay web server.
set -e
superset db upgrade
superset fab create-admin --username admin --firstname Admin --lastname CG \
  --email admin@contractgate.local --password admin 2>/dev/null || true
superset init
# Dashboard "Bao cao ban hang" xuat san (build_dashboard.py); import tao luon ket noi trino_iceberg.
if [ -f /app/dashboards/bao_cao_ban_hang.zip ]; then
  superset import-dashboards -p /app/dashboards/bao_cao_ban_hang.zip -u admin || true
fi
superset set_database_uri -d trino_iceberg -u "trino://superset@trino:8080/iceberg" || true
exec gunicorn --bind 0.0.0.0:8088 --workers 2 --timeout 120 "superset.app:create_app()"
