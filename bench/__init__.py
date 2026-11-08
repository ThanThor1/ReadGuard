"""Benchmark của ContractGate (SPEC §5, §10–§13): sinh dữ liệu giả lập, chạy, dựng lại chiến lược, chỉ số, báo cáo.

Dùng sản phẩm `cg` như một thư viện; `cg` không biết benchmark tồn tại. Đọc `bench/overview.py` trước.
"""

from pathlib import Path

# Folder của benchmark: cấu hình, báo cáo, cache, runs mặc định đều tính từ đây, không phụ thuộc thư mục đang đứng.
BENCH_DIR = Path(__file__).resolve().parent
