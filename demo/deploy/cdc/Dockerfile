# Bộ nạp CDC của demo đủ đường ống (M18): Debezium nhúng (pydbzengine 3.6.3.0 = Debezium 3.6.3.Final, cần Java ≥ 17)
# đọc WAL của source-db, ghi nhật ký vào Iceberg. Ngữ cảnh build là gốc repo (.dockerignore ở gốc). Base image và Java
# như bộ nạp CDC cũ đã chạy được (NOTES.md, nhánh luu-he-thong-cu). Phiên bản thư viện ghim như .venv-cg.
FROM python:3.12.13-slim-bookworm
RUN apt-get update \
 && apt-get install -y --no-install-recommends openjdk-17-jre-headless \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY readguard /app/readguard
RUN pip install --no-cache-dir "/app/readguard[trino]" "pyiceberg[s3fs]==0.12.0" pyarrow==26.0.1 duckdb==2.0.0 \
    trino==0.340.0 pydbzengine==3.6.3.0 "psycopg[binary]==3.3.6"
COPY bench/readguard.yaml /app/readguard.yaml
COPY demo/__init__.py /app/demo/__init__.py
COPY demo/pipeline /app/demo/pipeline
ENV PYTHONPATH=/app PYTHONUNBUFFERED=1 CDC_STATE_DIR=/state CG_CONFIG=/app/readguard.yaml \
    CG_PG_HOST=source-db CG_PG_PORT=5432 CG_ICEBERG_REST=http://iceberg-rest:8181 CG_S3_ENDPOINT=http://minio:9000
VOLUME /state
HEALTHCHECK --interval=5s --retries=30 CMD python -c "import json,time; s=json.load(open('/state/status.json')); raise SystemExit(time.time()-s['updated_at']>30)"
CMD ["python", "-m", "demo.pipeline.cdc"]
