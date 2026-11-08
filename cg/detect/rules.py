"""Bộ phát hiện bằng luật thống kê (SPEC §7.3): bộ phát hiện của sản phẩm, không cần biết đáp án.

Ý tưởng: lô 0 là mốc "bình thường". Mỗi lô sau, so sự kiện mới với mốc đó, theo ba luật, mỗi luật một cột giám sát:

    l_returnflag     new_value   giá trị không có ở lô 0 (ví dụ 'X')                 → nghi lỗi từng sự kiện
    l_extendedprice  unit        giá đơn vị gấp ≥ 5 lần giá đơn vị của part ở lô 0     → nghi lỗi từng sự kiện
    l_discount       null_spike  tỉ lệ NULL của sự kiện chèn vượt lô 0 + 10%          → mọi sự kiện NULL nghi lỗi

Trong luồng: `ContractGate.ingest` gọi `observe` mỗi lô, trước khi áp lô. Đóng sự cố do lớp cha `BaseDetector`.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from cg import schema as S
from cg.detect.base import UNIT_RATIO, BaseDetector, Incident, lot0_params

BATCH_MEDIAN = 1.05  # trung vị tỉ số giá của lô vượt mức này 2 lô liền → lệch nhẹ kéo dài (luật mức lô của unit)
NULL_MARGIN = 0.10  # tỉ lệ NULL vượt lô 0 bao nhiêu thì là null_spike


class RulesDetector(BaseDetector):
    """Bộ phát hiện bằng luật. Tham số "bình thường" học một lần từ lô 0 ở lần `observe` đầu tiên."""

    def __init__(self) -> None:
        super().__init__()
        self.lot0: dict | None = None
        self.ppu: dict[int, float] = {}
        self.retail: dict[int, float] = {}
        self.null_rate0 = 0.0
        self._high_median_run = 0  # số lô liên tiếp có trung vị r > 1.05

    def _init(self, con) -> None:
        """Học mốc từ lô 0: tập giá trị l_returnflag, p05/p95 của l_discount, giá đơn vị trung vị theo part (giá
        niêm yết `p_retailprice` cho part không có ở lô 0), tỉ lệ NULL của l_discount."""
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
            ).fetchall()[0][0]
        )

    def observe(self, B: int, events: pd.DataFrame, con) -> tuple[list[Incident], pd.DataFrame]:
        """Xem sự kiện chèn/cập nhật của lô B theo ba luật; mở sự cố và đánh dấu sự kiện nghi lỗi.

        Mục đích: bước đầu của `ContractGate.ingest`. Sự kiện bị đánh dấu sẽ có cờ `_sus_<cột>` khi áp lô, và được
        hoàn tác trong khung nhìn sạch. `_signal` ghi cột nào có tín hiệu ở lô này, để `after_apply` không đóng sự
        cố vẫn còn đang xảy ra.

        Vào: sự kiện lineitem của lô (DataFrame). Ra: (sự cố đang mở, DataFrame sự kiện nghi lỗi).
        """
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
