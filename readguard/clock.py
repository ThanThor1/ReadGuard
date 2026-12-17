"""Đo thời gian theo pha của một lô (chi phí của cổng, SPEC §10.3, §11.4)."""

from __future__ import annotations

import time
from collections import defaultdict
from contextlib import contextmanager


class PhaseClock:
    """`with clock("apply"): ...` cộng thời gian vào pha "apply"; cùng một pha đo nhiều lần thì cộng dồn."""

    def __init__(self, *phases: str) -> None:
        """`phases`: các pha luôn có mặt trong kết quả, kể cả khi không đo lần nào (giá trị 0)."""
        self.seconds: dict[str, float] = defaultdict(float, {ph: 0.0 for ph in phases})

    @contextmanager
    def __call__(self, phase: str):
        """Đo thời gian của khối `with` và cộng vào `phase`."""
        t = time.perf_counter()
        try:
            yield
        finally:
            self.seconds[phase] += time.perf_counter() - t
