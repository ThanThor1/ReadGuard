"""Demo đủ đường ống (M18): PostgreSQL (OLTP) → Debezium (CDC) → Iceberg/Trino (OLAP) → dịch vụ ReadGuard → Superset.

- `source.py`: bảng của Postgres nguồn và cách biến một sự kiện của nhật ký thành câu SQL;
- `app.py`: ứng dụng nghiệp vụ, thực hiện luồng có lỗi của bộ mô phỏng lên Postgres, mỗi lô một giao dịch;
- `cdc.py`: bộ nạp CDC, Debezium nhúng đọc WAL rồi ghi thêm vào nhật ký Iceberg, mỗi lô một snapshot gắn tag;
- `compare.py`: bảng `report_compare` cho dashboard (đáp án do ứng dụng tính, số của cổng do dịch vụ ghi);
- `check.py`: kiểm tra cầu nối với benchmark (nhật ký và quyết định phải trùng đường DuckDB).

Module này không import `bench` ở mức package: container `cdc` chỉ có `readguard` và `demo/pipeline`.
"""
