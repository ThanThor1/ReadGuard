"""Cấu hình ContractGate từ biến môi trường CG_* (SPEC 3.3 mục 14).

Mọi đường dẫn tương đối tính từ thư mục đang chạy. Cấu hình kết nối kho (CG_TRINO_*, CG_ICEBERG_REST,
CG_S3_*, CG_REPORT_SCHEMA) do adapters/iceberg_trino.py tự đọc.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Settings:
    contract: Path  # contract của bảng nguồn (cột, kind, allowed)
    reports: Path  # reports.yaml; `sql_file` tính từ folder chứa file này
    table: str  # bảng Iceberg được kiểm, dạng schema.ten
    state: Path  # sổ sách SQLite của ContractGate
    hold_max_batches: float | None  # N mặc định; None = theo `defaults` của reports.yaml


def _table_of(contract: Path) -> str:
    # Contract chỉ ghi tên bảng nguồn (`orders`); bảng CDC nạp vào Iceberg nằm ở schema raw (SPEC mục 6.2).
    name = yaml.safe_load(contract.read_text(encoding="utf-8"))["table"]
    return name if "." in name else f"raw.{name}"


def from_env() -> Settings:
    contract = Path(os.environ.get("CG_CONTRACT", "config/contract.yaml"))
    hold = os.environ.get("CG_HOLD_MAX_BATCHES", "").strip()
    return Settings(
        contract=contract,
        reports=Path(os.environ.get("CG_REPORTS", "config/reports.yaml")),
        table=os.environ.get("CG_TABLE", "").strip() or _table_of(contract),
        state=Path(os.environ.get("CG_STATE", "data/cg_state.sqlite")),
        hold_max_batches=float(hold) if hold else None,
    )
