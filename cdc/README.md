# Bộ nạp CDC

Đóng vai **pipeline có sẵn của công ty** (SPEC mục 6.5): Debezium nhúng (`pydbzengine`, cần Java 17+) đọc WAL của bảng
`orders` trong Postgres nguồn, gom sự kiện; khi không có sự kiện mới trong `FLUSH_IDLE_SECONDS` giây (mặc định 3) thì
ghi tất cả vào Iceberg `raw.orders` bằng **một câu `MERGE` qua Trino = một snapshot**. Áp đúng INSERT/UPDATE/DELETE theo
`order_id`; offset và nhật ký sự kiện nằm ở `CDC_STATE_DIR` để khởi động lại không mất hay lặp sự kiện.

Không biết ContractGate tồn tại, không import gì của các folder khác (`tests/test_architecture.py`).

```bash
docker build -t contractgate-cdc ./cdc          # demo dùng sẵn qua ../demo/docker-compose.yml
pip install -e "cdc[dev]" && (cd cdc && pytest)  # phần thuần: sự kiện Debezium → câu MERGE
```

Biến môi trường: `CG_PG_HOST`, `CG_PG_PORT`, `CG_PG_USER`, `CG_PG_PASSWORD`, `CG_PG_DB` (nguồn), `TRINO_HOST`,
`TRINO_PORT`, `ICEBERG_TABLE` (mặc định `iceberg.raw.orders`), `FLUSH_IDLE_SECONDS`, `CDC_STATE_DIR` (ghi `status.json`).
