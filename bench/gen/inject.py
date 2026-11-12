"""Chèn drift vào luồng bẩn (SPEC §5.4).

Drift chỉ tác động lên thao tác thuộc các lô `start_batch ≤ b < start_batch + duration`. Mỗi thao tác đủ điều
kiện bị biến đổi với xác suất `rate`, dùng một Generator riêng (không dùng chung với bộ sinh thao tác, để thao
tác giống hệt nhau dù có drift hay không).
"""

from __future__ import annotations

from decimal import Decimal

import numpy as np

from bench.config import DriftSpec
from bench.gen.ops import money


def _hit(spec: DriftSpec, rng: np.random.Generator) -> bool:
    return rng.random() < spec.rate


def _new_value_hit(spec: DriftSpec, clean: str, rng: np.random.Generator) -> bool:
    """Thao tác mang giá trị sạch `clean` có bị ghi thành giá trị mới không (new_value).

    Một nghĩa thật (mặc định): đủ điều kiện khi `clean == true_value`, rồi bị biến đổi với xác suất `rate` (như trước
    M14, cùng số lần rút từ Generator). Nghĩa hỗn hợp (M14, §21.4, `true_value: {R: 0.7, A: 0.3}`): đủ điều kiện khi
    `clean` là một khóa, bị biến đổi với xác suất `rate × trọng số`; trả hàng chọn R hay A đều nhau nên tỉ lệ nghĩa
    thật trong các dòng lỗi bằng tỉ lệ trọng số.
    """
    if spec.mixed_meaning:
        w = spec.true_values.get(clean)
        return w is not None and rng.random() < spec.rate * w
    return clean == spec.true_value and _hit(spec, rng)


def inject_line_insert(spec: DriftSpec, batch: int, rng: np.random.Generator, row: dict) -> dict:
    """Ảnh của dòng hàng chèn trong luồng bẩn."""
    if not spec.active(batch):
        return row
    if spec.type == "new_value":
        if _new_value_hit(spec, row["l_returnflag"], rng):
            return {**row, "l_returnflag": spec.new_value}
    elif spec.type == "unit":
        if _hit(spec, rng):
            return {**row, "l_extendedprice": scale(row["l_extendedprice"], spec.factor)}
    elif spec.type == "null_spike":
        if _hit(spec, rng):
            return {**row, "l_discount": None}
    return row


def inject_update(
    spec: DriftSpec, batch: int, rng: np.random.Generator, kind: str, changes: dict
) -> dict:
    """Giá trị tuyệt đối mà thao tác cập nhật ghi vào luồng bẩn (`changes` là giá trị sạch)."""
    if not spec.active(batch):
        return changes
    if spec.type == "new_value" and kind == "return":
        if _new_value_hit(spec, changes["l_returnflag"], rng):
            return {**changes, "l_returnflag": spec.new_value}
    elif spec.type == "unit" and kind == "price":
        # Luôn tính từ giá SẠCH mới: một lần đổi giá ngoài cửa sổ drift "sửa" luôn dòng đó.
        if _hit(spec, rng):
            return {**changes, "l_extendedprice": scale(changes["l_extendedprice"], spec.factor)}
    return changes


def scale(price: Decimal, factor: float) -> Decimal:
    return money(price * Decimal(repr(float(factor))))
