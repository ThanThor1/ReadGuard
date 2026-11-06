"""Chèn drift vào luồng bẩn (SPEC §5.4).

Drift chỉ tác động lên thao tác thuộc các lô `start_batch ≤ b < start_batch + duration`. Mỗi thao tác đủ điều
kiện bị biến đổi với xác suất `rate`, dùng một Generator riêng (không dùng chung với bộ sinh thao tác, để thao
tác giống hệt nhau dù có drift hay không).
"""

from __future__ import annotations

from decimal import Decimal

import numpy as np

from cg.config import DriftSpec
from cg.gen.ops import money


def _hit(spec: DriftSpec, rng: np.random.Generator) -> bool:
    return rng.random() < spec.rate


def inject_line_insert(spec: DriftSpec, batch: int, rng: np.random.Generator, row: dict) -> dict:
    """Ảnh của dòng hàng chèn trong luồng bẩn."""
    if not spec.active(batch):
        return row
    if spec.type == "new_value":
        if row["l_returnflag"] == spec.true_value and _hit(spec, rng):
            return {**row, "l_returnflag": spec.new_value}
    elif spec.type == "unit":
        if _hit(spec, rng):
            return {**row, "l_extendedprice": scale(row["l_extendedprice"], spec.factor)}
    elif spec.type == "null_spike":
        if _hit(spec, rng):
            return {**row, "l_discount": None}
    return row


def inject_update(spec: DriftSpec, batch: int, rng: np.random.Generator, kind: str,
                  changes: dict) -> dict:
    """Giá trị tuyệt đối mà thao tác cập nhật ghi vào luồng bẩn (`changes` là giá trị sạch)."""
    if not spec.active(batch):
        return changes
    if spec.type == "new_value" and kind == "return":
        if changes["l_returnflag"] == spec.true_value and _hit(spec, rng):
            return {**changes, "l_returnflag": spec.new_value}
    elif spec.type == "unit" and kind == "price":
        # Luôn tính từ giá SẠCH mới: một lần đổi giá ngoài cửa sổ drift "sửa" luôn dòng đó.
        if _hit(spec, rng):
            return {**changes, "l_extendedprice": scale(changes["l_extendedprice"], spec.factor)}
    return changes


def scale(price: Decimal, factor: float) -> Decimal:
    return money(price * Decimal(repr(float(factor))))
