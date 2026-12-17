# Dịch vụ ReadGuard + trang theo dõi trong một container (SPEC §19.5, §20). Ngữ cảnh build là gốc repo; .dockerignore
# ở gốc chỉ cho vào readguard/ (sản phẩm), bench/reports/ (16 báo cáo YAML của demo) và bench/readguard.yaml (cấu hình TPC-H).
# Dùng cho dữ liệu khác: thay /app/readguard.yaml và /app/reports/ (mount đè), không cần build lại.
FROM python:3.11.11-slim
WORKDIR /app
COPY readguard /app/readguard
# Great Expectations (readguard[gx]) là bộ phát hiện của demo; ghim bản đã kiểm (DECISIONS.md).
RUN pip install --no-cache-dir "/app/readguard[trino,web,gx]" "great_expectations==1.25.0" "sqlalchemy==2.1.10" "duckdb-engine==0.17.0"
COPY bench/reports /app/reports
COPY bench/readguard.yaml /app/readguard.yaml
ENV CG_TRINO_HOST=trino CG_TRINO_PORT=8080 CG_ICEBERG_REST=http://iceberg-rest:8181 \
    CG_S3_ENDPOINT=http://minio:9000 CG_STATE_DIR=/state PYTHONUNBUFFERED=1
VOLUME /state
EXPOSE 8090
HEALTHCHECK --interval=5s --retries=30 CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8090/', timeout=4)"
# Bộ phát hiện chạy trong dịch vụ (mặc định của demo: gx, đặt ở docker-compose.yml): đầu vào chỉ cần nhật ký CDC và bảng tĩnh (CG_DETECTOR=external để đọc sự
# cố từ Iceberg như M7).
CMD ["sh", "-c", "python -m readguard serve --config /app/readguard.yaml --detector ${CG_DETECTOR:-sql} --reports '/app/reports/*.yaml' --state /state/serve_state.duckdb --poll ${CG_POLL:-5} --web-port 8090"]
