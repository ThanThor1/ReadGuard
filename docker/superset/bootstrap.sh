#!/bin/bash
# Khoi tao Superset lan dau (idempotent) roi chay web server.
set -e
superset db upgrade
superset fab create-admin --username admin --firstname Admin --lastname CG \
  --email admin@contractgate.local --password admin 2>/dev/null || true
superset init
superset set_database_uri -d trino_iceberg -u "trino://superset@trino:8080/iceberg" || true
if [ -f /app/dashboards/import.sh ]; then bash /app/dashboards/import.sh || true; fi
exec gunicorn --bind 0.0.0.0:8088 --workers 2 --timeout 120 "superset.app:create_app()"
