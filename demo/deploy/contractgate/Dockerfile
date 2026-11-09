# Dịch vụ ContractGate + trang theo dõi trong một container (SPEC §19.5). Ngữ cảnh build là gốc repo; .dockerignore ở
# gốc chỉ cho vào cg/ (sản phẩm) và bench/reports/ (16 báo cáo YAML của demo).
FROM python:3.11.11-slim
WORKDIR /app
COPY cg /app/cg
RUN pip install --no-cache-dir "/app/cg[trino,web]"
COPY bench/reports /app/reports
ENV CG_TRINO_HOST=trino CG_TRINO_PORT=8080 CG_ICEBERG_REST=http://iceberg-rest:8181 \
    CG_S3_ENDPOINT=http://minio:9000 CG_STATE_DIR=/state PYTHONUNBUFFERED=1
VOLUME /state
EXPOSE 8090
HEALTHCHECK --interval=5s --retries=30 CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8090/', timeout=4)"
CMD ["sh", "-c", "python -m cg serve --reports '/app/reports/*.yaml' --state /state/serve_state.duckdb --poll ${CG_POLL:-5} --web-port 8090"]
