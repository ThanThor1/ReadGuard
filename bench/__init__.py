"""Benchmark của ReadGuard (SPEC §5, §10–§13): sinh dữ liệu giả lập, chạy, dựng lại chiến lược, chỉ số, báo cáo.

Dùng sản phẩm `readguard` như một thư viện; `readguard` không biết benchmark tồn tại. Đọc `bench/overview.py` trước.
"""

from pathlib import Path

# Folder của benchmark: cấu hình, báo cáo, cache, runs mặc định đều tính từ đây, không phụ thuộc thư mục đang đứng.
BENCH_DIR = Path(__file__).resolve().parent

# Bộ dữ liệu của benchmark là TPC-H: báo cho sản phẩm biết bảng, cột, cột giám sát (SPEC §20). Mọi lệnh của bench và
# demo đều đi qua package này, nên nạp một lần ở đây là đủ.
from readguard import config as _config  # noqa: E402
from readguard import schema as _schema  # noqa: E402

CONFIG = _schema.use(_config.load(BENCH_DIR / "readguard.yaml"))
