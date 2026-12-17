"""Test của `readguard/` chạy với cấu hình TPC-H của benchmark (đọc file, không import package `bench`), trừ test nào tự
nạp cấu hình khác (ví dụ `test_shop.py`)."""

from pathlib import Path

import pytest

from readguard import config, schema

TPCH = Path(__file__).resolve().parents[2] / "bench" / "readguard.yaml"
# Nạp ngay khi pytest đọc thư mục này: vài file test dùng cấu hình ở mức module (khi được import).
schema.use(config.load(TPCH))


@pytest.fixture(autouse=True)
def _tpch_config():
    old = schema._cfg
    schema.use(config.load(TPCH))
    yield
    schema._cfg = old
