# Dịch vụ ContractGate + trang theo dõi trong một container (SPEC §19.5, §20). Ngữ cảnh build là gốc repo; .dockerignore
# ở gốc chỉ cho vào cg/ (sản phẩm), bench/reports/ (16 báo cáo YAML của demo) và bench/contractgate.yaml (cấu hình TPC-H).
# Dùng cho dữ liệu khác: thay /app/contractgate.yaml và /app/reports/ (mount đè), không cần build lại.
FROM python:3.11.11-slim
WORKDIR /app
COPY cg /app/cg
RUN pip install --no-cache-dir "/app/cg[trino,web]"
COPY bench/reports /app/reports
COPY bench/contractgate.yaml /app/contractgate.yaml
ENV CG_TRINO_HOST=trino CG_TRINO_PORT=8080 CG_ICEBERG_REST=http://iceberg-rest:8181 \
    CG_S3_ENDPOINT=http://minio:9000 CG_STATE_DIR=/state PYTHONUNBUFFERED=1
VOLUME /state
EXPOSE 8090
HEALTHCHECK --interval=5s --retries=30 CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8090/', timeout=4)"
# Bộ phát hiện bằng luật chạy trong dịch vụ: đầu vào chỉ cần nhật ký CDC và bảng tĩnh (CG_DETECTOR=external để đọc sự
# cố từ Iceberg như M7).
CMD ["sh", "-c", "python -m cg serve --config /app/contractgate.yaml --detector ${CG_DETECTOR:-rules} --reports '/app/reports/*.yaml' --state /state/serve_state.duckdb --poll ${CG_POLL:-5} --web-port 8090"]
