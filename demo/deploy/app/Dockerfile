# Ứng dụng nghiệp vụ + trang điều khiển của demo đủ đường ống (M18): sinh luồng của bộ mô phỏng, ghi vào source-db mỗi
# lô một giao dịch, cổng 18095. Ngữ cảnh build là gốc repo (.dockerignore ở gốc). Ba lệnh đầu giống hệt image readguard
# nên dùng chung lớp (không tốn thêm đĩa cho readguard và thư viện của nó).
FROM python:3.11.11-slim
WORKDIR /app
COPY readguard /app/readguard
RUN pip install --no-cache-dir "/app/readguard[trino,web]"
RUN pip install --no-cache-dir "psycopg[binary]==3.3.6" matplotlib \
 && python -c "import duckdb; duckdb.connect().execute('INSTALL tpch')"
COPY bench /app/bench
COPY archive/2026-11-18_pilot/configs /app/archive/2026-11-18_pilot/configs
COPY demo /app/demo
ENV PYTHONPATH=/app PYTHONUNBUFFERED=1 CG_IN_COMPOSE=1 CG_PIPELINE_DATA=/data/pipeline CG_CACHE_DIR=/data/cache \
    CG_PG_HOST=source-db CG_PG_PORT=5432 CG_ICEBERG_REST=http://iceberg-rest:8181 CG_S3_ENDPOINT=http://minio:9000 \
    SUPERSET_URL=http://superset:8088 CDC_STATE_MOUNT=/cdcstate RG_STATE_MOUNT=/cgstate
VOLUME /data
EXPOSE 18095
HEALTHCHECK --interval=5s --retries=30 CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:18095/', timeout=20)"
CMD ["sh", "-c", "python -m demo dieu-khien --host 0.0.0.0 --config \"${DEMO_CONFIG:-/app/archive/2026-11-18_pilot/configs/base_unit.yaml}\" --seed \"${DEMO_SEED:-0}\" ${DEMO_SF:+--sf $DEMO_SF}"]
