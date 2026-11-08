"""OracleDetector (SPEC §7.2): nghi lỗi lấy từ truth_events của lô, cộng nhiễu precision/recall."""

from __future__ import annotations

import numpy as np
import pandas as pd

from bench.config import Config
from cg.detect.base import BaseDetector, Incident, lot0_params

# Generator riêng của nhiễu precision/recall (§7.2): Generator(seed + 7919).
NOISE_SEED_OFFSET = 7919


class OracleDetector(BaseDetector):
    def __init__(self, cfg: Config, seed: int) -> None:
        super().__init__()
        self.spec = cfg.drift
        self.p = float(cfg.detector.event_precision)
        self.r = float(cfg.detector.event_recall)
        self.rng = np.random.Generator(np.random.PCG64(seed + NOISE_SEED_OFFSET))
        self.lot0: dict | None = None

    def _certainty(self) -> str:
        t = self.spec.type
        if t == "new_value":
            c = "exact"
        elif t == "unit":
            c = "high" if self.spec.factor >= 10 else "low"
        else:
            c = "approx"
        # v2 (C5): không hạ mức chắc chắn theo p, r. Dòng lỗi chưa được đánh dấu lộ ra qua phần dư (§8.4).
        return c

    def _params(self) -> dict:
        t = self.spec.type
        if t == "new_value":
            return {"known_values": list(self.lot0["known_values"])}
        if t == "unit":
            return {"factor": self.spec.factor}
        return {"p05": self.lot0["p05"], "p95": self.lot0["p95"]}

    def observe(self, B: int, events: pd.DataFrame, con) -> tuple[list[Incident], pd.DataFrame]:
        if self.lot0 is None:
            self.lot0 = lot0_params(con)
        self._signal = set()
        if self.spec.type == "none" or B == 0 or events.empty:
            return self.open_incidents(), self._suspects([])
        col = self.spec.column
        lo, hi = int(events["_lsn"].min()), int(events["_lsn"].max())
        true = [
            int(r[0])
            for r in con.execute(
                "SELECT _lsn FROM truth_events WHERE column_name = ? AND _lsn BETWEEN ? AND ? "
                "ORDER BY _lsn",
                [col, lo, hi],
            ).fetchall()
        ]
        kept = [lsn for lsn in true if self.rng.random() < self.r]
        n_fake = int(round(len(kept) * (1 - self.p) / self.p)) if self.p > 0 else 0
        fake: list[int] = []
        if n_fake:
            tset = set(true)
            cand = np.array(
                sorted(
                    int(x)
                    for x, op in zip(events["_lsn"], events["_op"], strict=True)
                    if op in ("c", "u") and int(x) not in tset
                ),
                dtype=np.int64,
            )
            if len(cand):
                fake = [
                    int(x)
                    for x in self.rng.choice(cand, size=min(n_fake, len(cand)), replace=False)
                ]
        marked = sorted(set(kept) | set(fake))
        if marked:
            self._open(B, col, self.spec.type, self._certainty(), self._params())
            self._signal.add(col)
        return self.open_incidents(), self._suspects([(lsn, col) for lsn in marked])
