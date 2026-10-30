"""Cau hinh ContractGate tu bien moi truong CG_* (SPEC 3.3 muc 14).

Moi duong dan tuong doi tinh tu thu muc dang chay. Cau hinh ket noi kho (CG_TRINO_*, CG_ICEBERG_REST,
CG_S3_*, CG_REPORT_SCHEMA) do adapters/iceberg_trino.py tu doc.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Settings:
    contract: Path  # contract cua bang nguon (cot, kind, allowed)
    reports: Path  # reports.yaml; `sql_file` tinh tu folder chua file nay
    table: str  # bang Iceberg duoc kiem, dang schema.ten
    state: Path  # so sach SQLite cua ContractGate
    hold_max_batches: float | None  # N mac dinh; None = theo `defaults` cua reports.yaml


def _table_of(contract: Path) -> str:
    # Contract chi ghi ten bang nguon (`orders`); bang CDC nap vao Iceberg nam o schema raw (SPEC muc 6.2).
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
