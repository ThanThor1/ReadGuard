"""Bảng nguồn mà bộ nạp CDC theo dõi (mục 6.1): kết nối Postgres, danh sách cột, DDL.

Bộ nạp tự khai báo bảng của mình thay vì import bộ sinh của demo/: hai thành phần độc lập, chỉ gặp
nhau ở Postgres nguồn.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

ORDERS_DDL = """
CREATE TABLE IF NOT EXISTS orders (
    order_id        BIGINT PRIMARY KEY,
    created_at      TIMESTAMP NOT NULL,
    price           DOUBLE PRECISION,
    discount        DOUBLE PRECISION,
    status          VARCHAR(32),
    customer_email  VARCHAR(255)
)
"""
COLUMNS = ("order_id", "created_at", "price", "discount", "status", "customer_email")


@dataclass(frozen=True)
class PgConfig:
    host: str = os.environ.get("CG_PG_HOST", "localhost")
    port: int = int(os.environ.get("CG_PG_PORT", "55432"))
    user: str = os.environ.get("CG_PG_USER", "postgres")
    password: str = os.environ.get("CG_PG_PASSWORD", "postgres")
    source_db: str = os.environ.get("CG_PG_DB", "shop")

    def dsn(self, db: str) -> str:
        return f"host={self.host} port={self.port} user={self.user} password={self.password} dbname={db}"
