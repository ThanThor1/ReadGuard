"""Bộ sinh của thực nghiệm mới (Bước 4): bộ sinh của benchmark, chỉ thay cách chèn lỗi vào sự kiện CẬP NHẬT.

- q: một sự kiện cập nhật BỊ ghi lỗi kèm thay đổi hợp lệ ở cột khác với xác suất q (cả hai luồng cùng nhận thay đổi
  hợp lệ đó, nên đáp án nhất quán), và chỉ mang đúng cột lỗi với xác suất 1 − q.
    new_value: sự kiện trả hàng; thay đổi hợp lệ = l_linestatus 'F' (vốn đi cùng thao tác trả hàng).
    unit:      sự kiện đổi giá; thay đổi hợp lệ = l_linestatus 'F'.
- null (quy ước mới của nguồn: ghi NULL thay cho chiết khấu, dù giá trị thật là 0 hay khác 0): dòng mới (như bộ cũ)
  VÀ sự kiện sửa (trả hàng, đổi giá). Với sự kiện sửa bị lỗi: xác suất q giữ thay đổi nghiệp vụ của thao tác; xác
  suất 1 − q thao tác không đổi gì ở nguồn sạch, luồng bẩn chỉ ghi NULL.

Dòng mới (insert) không chịu q: mọi cột của dòng mới đều là dữ liệu mới.
"""

from __future__ import annotations

from decimal import Decimal

import numpy as np

from bench.gen import inject
from bench.gen.ops import Op, money
from bench.gen.streams import StreamGenerator

SEED_OFFSET_Q = 2  # Generator của lựa chọn "kèm thay đổi hợp lệ"
COMPANION = {"l_linestatus": "F"}


class ExpGenerator(StreamGenerator):
    def __init__(self, con, cfg, seed: int, info, q: float, null_mode: str = "random") -> None:
        super().__init__(con, cfg, seed, info)
        self.q = q
        self.null_zero = null_mode == "zero"
        self.rng_q = np.random.Generator(np.random.PCG64(seed + SEED_OFFSET_Q))
        self.n_fault_updates = 0
        self.n_fault_updates_companion = 0

    def _update_line(self, b: int, op: Op, state: dict, emit) -> None:
        spec = self.cfg.drift
        cur = state["clean"]["lineitem"][op.key]
        dirty = state["dirty"]["lineitem"][op.key]
        if op.kind == "price":
            new = money(cur["l_extendedprice"] * Decimal(repr(1 + op.values["u"])))
            values = {"l_extendedprice": new}
        else:
            values = dict(op.values)
        fault: dict = {}
        if spec.active(b):
            if spec.type == "new_value" and op.kind == "return":
                if inject._new_value_hit(spec, values["l_returnflag"], self.rng_inj):
                    fault = {"l_returnflag": spec.new_value}
            elif spec.type == "unit" and op.kind == "price":
                if self.rng_inj.random() < spec.rate:
                    fault = {
                        "l_extendedprice": inject.scale(values["l_extendedprice"], spec.factor)
                    }
            elif spec.type == "null_spike" and self._null_hit(cur):
                fault = {"l_discount": None}
        if fault:
            companion = bool(self.rng_q.random() < self.q)
            self.n_fault_updates += 1
            self.n_fault_updates_companion += companion
            if spec.type == "new_value":
                values = {
                    "l_returnflag": values["l_returnflag"],
                    **(COMPANION if companion else {}),
                }
            elif spec.type == "unit":
                values = {**values, **(COMPANION if companion else {})}
            else:
                values = values if companion else {}
        emit("lineitem", "u", {**cur, **values}, {**dirty, **values, **fault})

    def _null_hit(self, row: dict) -> bool:
        """Thao tác có bị ghi NULL không. Mặc định: rút ngẫu nhiên với xác suất p. `null_mode = zero` (NULL có hệ
        thống): vẫn rút một số từ Generator như mặc định (để dữ liệu còn lại trùng với thí nghiệm chính) nhưng bỏ qua
        nó; bị lỗi khi và chỉ khi chiết khấu thật bằng 0,00."""
        hit = self.rng_inj.random() < self.cfg.drift.rate
        return row["l_discount"] == 0 if self.null_zero else hit

    def batch(self, b: int):
        if not self.null_zero:
            return super().batch(b)
        # Dòng mới được chèn lỗi trong `StreamGenerator.batch` qua `inject.inject_line_insert`: thay tạm hàm đó.
        from bench.gen import streams

        orig = streams.inject
        streams.inject = _NullZeroInject(orig, self)
        try:
            return super().batch(b)
        finally:
            streams.inject = orig


class _NullZeroInject:
    """Module `inject` thay thế khi NULL có hệ thống: chỉ đổi cách chèn lỗi vào dòng mới, còn lại như cũ."""

    def __init__(self, orig, gen: ExpGenerator) -> None:
        self._orig, self._gen = orig, gen

    def __getattr__(self, name):
        return getattr(self._orig, name)

    def inject_line_insert(self, spec, batch: int, rng, row: dict) -> dict:
        if spec.type != "null_spike" or not spec.active(batch):
            return self._orig.inject_line_insert(spec, batch, rng, row)
        return {**row, "l_discount": None} if self._gen._null_hit(row) else row
