"""Demo của ContractGate (SPEC §14): hạ tầng Iceberg + Trino + Superset (`deploy/`), nạp dữ liệu, dashboard, kịch bản
trình bày (`docs/`). Dùng sản phẩm `cg` và dữ liệu do benchmark `bench` sinh; `cg` không biết demo tồn tại."""

from pathlib import Path

DEMO_DIR = Path(__file__).resolve().parent
