"""Demo của ReadGuard (SPEC §14): hạ tầng Iceberg + Trino + Superset (`deploy/`), nạp dữ liệu, dashboard, kịch bản
trình bày (`docs/`). Dùng sản phẩm `readguard` và dữ liệu do benchmark `bench` sinh; `readguard` không biết demo tồn tại."""

from pathlib import Path

DEMO_DIR = Path(__file__).resolve().parent
