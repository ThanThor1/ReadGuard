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
    def __init__(self, con, cfg, seed: int, info, q: float) -> None:
        super().__init__(con, cfg, seed, info)
        self.q = q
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
            elif spec.type == "null_spike" and self.rng_inj.random() < spec.rate:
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
