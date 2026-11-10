"""Benchmark của ContractGate (SPEC §5, §10–§13): sinh dữ liệu giả lập, chạy, dựng lại chiến lược, chỉ số, báo cáo.

Dùng sản phẩm `cg` như một thư viện; `cg` không biết benchmark tồn tại. Đọc `bench/overview.py` trước.
"""

from pathlib import Path

# Folder của benchmark: cấu hình, báo cáo, cache, runs mặc định đều tính từ đây, không phụ thuộc thư mục đang đứng.
BENCH_DIR = Path(__file__).resolve().parent

# Bộ dữ liệu của benchmark là TPC-H: báo cho sản phẩm biết bảng, cột, cột giám sát (SPEC §20). Mọi lệnh của bench và
# demo đều đi qua package này, nên nạp một lần ở đây là đủ.
from cg import config as _config  # noqa: E402
from cg import schema as _schema  # noqa: E402

CONFIG = _schema.use(_config.load(BENCH_DIR / "contractgate.yaml"))
