"""Mô hình bỏ sót M2: một phần lỗi mới chèn mang giá trị sai mà LUẬT không thấy.

Vị trí lỗi giống hệt khi không có M2: việc chọn lỗi nào bị "ngụy trang" dùng Generator riêng, chỉ rút ở lỗi mới chèn.
Giá trị ngụy trang: giá trị mới ghi 'A' thay 'R'; đổi đơn vị nhân 2 (ngưỡng của luật là 5). Nhãn thật (`truth_events`,
thứ oracle đọc) chỉ giữ sự kiện có giá trị mà luật thấy được, nên oracle bỏ sót đúng những sự kiện ngụy trang và các
sự kiện sau mang theo giá trị đó.
"""

from __future__ import annotations

import numpy as np
from rgx.gen import ExpGenerator

from bench.gen import inject
from bench.gen.streams import BatchEvents

SEED_OFFSET_M2 = 3
SNEAKY_FLAG = "A"
SNEAKY_FACTOR = 2.0


class M2Generator(ExpGenerator):
    def __init__(self, con, cfg, seed: int, info, q: float, miss: float) -> None:
        super().__init__(con, cfg, seed, info, q)
        self.miss = miss
        self.rng_m2 = np.random.Generator(np.random.PCG64(seed + SEED_OFFSET_M2))
        self.n_new_faults = 0
        self.n_sneaky = 0

    def _disguise(self, clean: dict, dirty: dict) -> dict:
        """Gọi cho MỘT lỗi mới chèn: với xác suất `miss`, đổi giá trị sai thành giá trị luật không thấy."""
        col = self.cfg.drift.column
        self.n_new_faults += 1
        if self.rng_m2.random() >= self.miss:
            return dirty
        self.n_sneaky += 1
        if self.cfg.drift.type == "unit":
            return {**dirty, col: inject.scale(clean[col], SNEAKY_FACTOR)}
        return {**dirty, col: SNEAKY_FLAG}

    def _update_line(self, b, op, state, emit) -> None:
        col = self.cfg.drift.column
        before = state["dirty"]["lineitem"][op.key][col]

        def wrapped(table, kind, clean, dirty):
            # Lỗi MỚI: giá trị bẩn khác giá trị sạch và khác giá trị bẩn cũ (không phải lỗi mang theo).
            if dirty[col] != clean[col] and dirty[col] != before:
                dirty = self._disguise(clean, dirty)
            emit(table, kind, clean, dirty)

        super()._update_line(b, op, state, wrapped)

    def batch(self, b: int) -> BatchEvents:
        original = inject.inject_line_insert
        col = self.cfg.drift.column

        def insert(spec, batch, rng, row):
            dirty = original(spec, batch, rng, row)
            return self._disguise(row, dirty) if dirty[col] != row[col] else dirty

        inject.inject_line_insert = insert
        try:
            ev = super().batch(b)
        finally:
            inject.inject_line_insert = original
        return self._visible_truth(ev)

    def _visible_truth(self, ev: BatchEvents) -> BatchEvents:
        """Bỏ khỏi nhãn thật các sự kiện mang giá trị mà luật không thấy."""
        if ev.truth.num_rows == 0:
            return ev
        col = self.cfg.drift.column
        clean = {r["_lsn"]: r[col] for r in ev.events["clean"]["lineitem"].to_pylist()}
        dirty = {r["_lsn"]: r[col] for r in ev.events["dirty"]["lineitem"].to_pylist()}

        def visible(lsn: int) -> bool:
            if self.cfg.drift.type == "unit":
                return float(dirty[lsn]) / float(clean[lsn]) >= 5.0
            return dirty[lsn] == self.cfg.drift.new_value

        keep = [visible(x) for x in ev.truth.column("_lsn").to_pylist()]
        return BatchEvents(ev.batch, ev.events, ev.truth.filter(keep))
