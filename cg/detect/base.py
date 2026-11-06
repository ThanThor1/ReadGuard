"""Incident và interface Detector (SPEC §7.1)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

import pandas as pd

from cg import schema as S

CERTAINTY_ORDER = ["exact", "high", "low", "approx"]
SUSPECT_COLS = ["table_name", "_lsn", "column_name", "incident_id"]


@dataclass
class Incident:
    incident_id: str
    table: str  # 'lineitem'
    column: str  # cột giám sát
    drift_type: str  # 'new_value' | 'unit' | 'null_spike'
    start_batch: int
    end_batch: int | None  # None = đang mở
    certainty: str  # 'exact' | 'high' | 'low' | 'approx'
    params: dict = field(default_factory=dict)  # known_values | factor | p05,p95


class Detector(Protocol):
    def observe(self, B: int, events: pd.DataFrame, con) -> tuple[list[Incident], pd.DataFrame]:
        """Trả về danh sách incident đang mở sau lô B, và DataFrame suspect cho các sự kiện của lô B
        (cột: table_name, _lsn, column_name, incident_id)."""
        ...


def empty_suspects() -> pd.DataFrame:
    return pd.DataFrame(
        {c: pd.Series(dtype="int64" if c == "_lsn" else "object") for c in SUSPECT_COLS}
    )


def lot0_params(con) -> dict:
    """Tham số lấy từ lô 0 (§7.2): tập giá trị l_returnflag; p05, p95 của l_discount."""
    log = S.log_table("dirty", "lineitem")
    known = [
        r[0]
        for r in con.execute(
            f"SELECT DISTINCT l_returnflag FROM {log} WHERE _batch_id = 0 ORDER BY 1"
        ).fetchall()
    ]
    p05, p95 = con.execute(
        f"SELECT quantile_disc(l_discount, 0.05), quantile_disc(l_discount, 0.95) FROM {log} "
        "WHERE _batch_id = 0"
    ).fetchone()
    return {"known_values": known, "p05": float(p05), "p95": float(p95)}


class BaseDetector:
    """Phần chung: mở/đóng sự cố theo cột, gắn incident_id cho sự kiện nghi lỗi.

    Đóng sự cố (§7.1) xét SAU khi áp lô B lên `dirty_cur_lineitem` (`after_apply`), vì điều kiện "không còn dòng
    nào có _sus_<col>" nói về trạng thái sau lô B.
    """

    def __init__(self) -> None:
        self.open: dict[str, Incident] = {}
        self.closed: list[Incident] = []
        self._signal: set[str] = set()  # cột có tín hiệu nghi lỗi ở lô hiện tại

    def _open(self, B: int, column: str, drift_type: str, certainty: str, params: dict) -> Incident:
        inc = self.open.get(column)
        if inc is None:
            inc = Incident(
                f"{column}@{B}", S.MONITORED_TABLE, column, drift_type, B, None, certainty, params
            )
            self.open[column] = inc
        return inc

    def _suspects(self, rows: list[tuple[int, str]]) -> pd.DataFrame:
        if not rows:
            return empty_suspects()
        return pd.DataFrame(
            {
                "table_name": [S.MONITORED_TABLE] * len(rows),
                "_lsn": pd.Series([int(r[0]) for r in rows], dtype="int64"),
                "column_name": [r[1] for r in rows],
                "incident_id": [self.open[r[1]].incident_id for r in rows],
            }
        )

    def after_apply(self, B: int, con) -> list[Incident]:
        for col, inc in list(self.open.items()):
            if col in self._signal:
                continue
            n = con.execute(
                f"SELECT COUNT(*) FROM dirty_cur_lineitem WHERE {S.sus_col(col)}"
            ).fetchone()[0]
            if n == 0:
                inc.end_batch = B
                self.closed.append(inc)
                del self.open[col]
        return self.open_incidents()

    def open_incidents(self) -> list[Incident]:
        return [self.open[c] for c in sorted(self.open)]
