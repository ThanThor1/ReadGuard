"""RulesDetector (SPEC §7.3): luật thống kê đơn giản, dùng cho CH3 (precision/recall theo kiểu drift)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from cg import schema as S
from cg.detect.base import BaseDetector, Incident, lot0_params

UNIT_RATIO = 5.0
BATCH_MEDIAN = 1.05
NULL_MARGIN = 0.10


class RulesDetector(BaseDetector):
    def __init__(self) -> None:
        super().__init__()
        self.lot0: dict | None = None
        self.ppu: dict[int, float] = {}
        self.retail: dict[int, float] = {}
        self.null_rate0 = 0.0
        self._high_median_run = 0  # số lô liên tiếp có trung vị r > 1.05

    def _init(self, con) -> None:
        self.lot0 = lot0_params(con)
        log = S.log_table("dirty", "lineitem")
        self.ppu = {
            int(k): float(v)
            for k, v in con.execute(
                f"SELECT l_partkey, median(l_extendedprice / l_quantity) FROM {log} "
                "WHERE _batch_id = 0 GROUP BY 1"
            ).fetchall()
        }
        self.retail = {
            int(k): float(v)
            for k, v in con.execute("SELECT p_partkey, p_retailprice FROM main.part").fetchall()
        }
        self.null_rate0 = float(
            con.execute(
                f"SELECT AVG(CASE WHEN l_discount IS NULL THEN 1.0 ELSE 0 END) FROM {log} "
                "WHERE _batch_id = 0"
            ).fetchone()[0]
        )

    def observe(self, B: int, events: pd.DataFrame, con) -> tuple[list[Incident], pd.DataFrame]:
        if self.lot0 is None:
            self._init(con)
        self._signal = set()
        if B == 0 or events.empty:
            return self.open_incidents(), self._suspects([])
        ev = events[events["_op"].isin(["c", "u"])]
        marks: list[tuple[int, str]] = []

        # new_value: giá trị không thuộc tập giá trị ở lô 0.
        known = set(self.lot0["known_values"])
        rf = ev["l_returnflag"]
        bad = ev[rf.notna() & ~rf.isin(known)]
        if len(bad):
            self._open(
                B,
                "l_returnflag",
                "new_value",
                "exact",
                {"known_values": list(self.lot0["known_values"])},
            )
            self._signal.add("l_returnflag")
            marks += [(int(x), "l_returnflag") for x in bad["_lsn"]]

        # unit: r = (giá / số lượng) / trung vị giá đơn vị của part ở lô 0.
        px = ev[ev["l_extendedprice"].notna() & ev["l_quantity"].notna()]
        if len(px):
            ppu = np.array(
                [
                    self.ppu.get(int(k), self.retail.get(int(k), float("nan")))
                    for k in px["l_partkey"]
                ]
            )
            r = (
                px["l_extendedprice"].astype(float).to_numpy()
                / px["l_quantity"].astype(float).to_numpy()
            ) / ppu
            hit = r >= UNIT_RATIO
            med = float(np.nanmedian(r))
            self._high_median_run = self._high_median_run + 1 if med > BATCH_MEDIAN else 0
            if hit.any():
                k_est = 10 ** round(math.log10(float(np.median(r[hit]))))
                self._open(
                    B,
                    "l_extendedprice",
                    "unit",
                    "high" if k_est >= 10 else "low",
                    {"factor": float(k_est)},
                )
                self._signal.add("l_extendedprice")
                marks += [(int(x), "l_extendedprice") for x in px["_lsn"][hit]]
            elif self._high_median_run >= 2:
                # Luật mức lô: lệch nhẹ kéo dài mà không có sự kiện nào r ≥ 5 → sự cố 'low', không đánh
                # dấu dòng nào. Tín hiệu còn thì sự cố còn mở (DECISIONS.md).
                k_est = 10 ** round(math.log10(med))
                self._open(B, "l_extendedprice", "unit", "low", {"factor": float(k_est)})
                self._signal.add("l_extendedprice")

        # null_spike: tỉ lệ NULL của l_discount trong sự kiện chèn vượt lô 0 + 0.10.
        ins = ev[ev["_op"] == "c"]
        if len(ins):
            rate = float(ins["l_discount"].isna().mean())
            if rate > self.null_rate0 + NULL_MARGIN:
                self._open(
                    B,
                    "l_discount",
                    "null_spike",
                    "approx",
                    {"p05": self.lot0["p05"], "p95": self.lot0["p95"]},
                )
        if "l_discount" in self.open:
            nul = ev[ev["l_discount"].isna()]
            if len(nul):
                self._signal.add("l_discount")
                marks += [(int(x), "l_discount") for x in nul["_lsn"]]
        marks.sort()
        return self.open_incidents(), self._suspects(marks)
