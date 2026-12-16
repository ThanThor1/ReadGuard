"""Bộ phát hiện bằng luật thống kê (SPEC §7.3): bộ phát hiện của sản phẩm, không cần biết đáp án.

Ý tưởng: lô 0 là mốc "bình thường". Mỗi lô sau, so sự kiện mới với mốc đó. Mỗi cột giám sát khai báo một luật trong
cấu hình (`readguard.yaml`, `cg/config.py`):

    new_value   giá trị không có ở lô 0 (ví dụ 'X')                                → nghi lỗi từng sự kiện
    unit        <cột>/<per> gấp ≥ ratio lần giá đơn vị của nhóm <group> ở lô 0      → nghi lỗi từng sự kiện
    null_spike  tỉ lệ NULL của sự kiện chèn vượt lô 0 + margin                    → mọi sự kiện NULL nghi lỗi

Trong luồng: `ReadGuard.ingest` gọi `observe` mỗi lô, trước khi áp lô. Đóng sự cố do lớp cha `BaseDetector`.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from cg import schema as S
from cg.config import Monitor
from cg.detect.base import BaseDetector, Incident, baseline


class RulesDetector(BaseDetector):
    """Bộ phát hiện bằng luật. Tham số "bình thường" học một lần từ lô 0 ở lần `observe` đầu tiên."""

    def __init__(self) -> None:
        super().__init__()
        self.base: dict[str, dict] | None = None  # cột → tham số lô 0 (known_values, p05, p95)
        self.ppu: dict[str, dict] = {}  # cột unit → {nhóm: giá đơn vị trung vị ở lô 0}
        self.ref: dict[str, dict] = {}  # cột unit → {nhóm: giá tham chiếu} (nhóm không có ở lô 0)
        self.null_rate0: dict[str, float] = {}  # cột null_spike → tỉ lệ NULL ở lô 0
        self._high_median_run: dict[
            str, int
        ] = {}  # cột unit → số lô liên tiếp có trung vị r > batch_median

    def _init(self, con) -> None:
        """Học mốc từ lô 0 cho từng cột giám sát (`learn_baseline`, dùng chung với `GXDetector`)."""
        learn_baseline(self, con)

    def observe(self, B: int, events: pd.DataFrame, con) -> tuple[list[Incident], pd.DataFrame]:
        """Xem sự kiện chèn/cập nhật của lô B theo luật của từng cột; mở sự cố và đánh dấu sự kiện nghi lỗi.

        Mục đích: bước đầu của `ReadGuard.ingest`. Sự kiện bị đánh dấu sẽ có cờ `_sus_<cột>` khi áp lô, và được
        hoàn tác trong khung nhìn sạch. `_signal` ghi cột nào có tín hiệu ở lô này, để `after_apply` không đóng sự
        cố vẫn còn đang xảy ra.

        Vào: sự kiện của bảng giám sát trong lô (DataFrame). Ra: (sự cố đang mở, DataFrame sự kiện nghi lỗi).
        """
        if self.base is None:
            self._init(con)
        self._signal = set()
        if B == 0 or events.empty:
            return self.open_incidents(), self._suspects([])
        ev = events[events["_op"].isin(["c", "u"])]
        marks: list[tuple[int, str]] = []
        for m in S.MONITORS:
            rule = {"new_value": self._new_value, "unit": self._unit, "null_spike": self._null}
            marks += rule[m.rule](B, m, ev)  # lớp con (GXDetector) thay ba hàm này
        marks.sort()
        return self.open_incidents(), self._suspects(marks)

    def _new_value(self, B: int, m: Monitor, ev: pd.DataFrame) -> list[tuple[int, str]]:
        """Giá trị không thuộc tập giá trị ở lô 0."""
        col = m.column
        known = self.base[col]["known_values"]
        v = ev[col]
        bad = ev[v.notna() & ~v.isin(set(known))]
        return new_value_marks(self, B, col, [int(x) for x in bad["_lsn"]])

    def _unit(self, B: int, m: Monitor, ev: pd.DataFrame) -> list[tuple[int, str]]:
        """r = (<cột> / <per>) / giá đơn vị của nhóm ở lô 0; r ≥ ratio là nghi lỗi."""
        px, r = unit_ratio(self, m, ev)
        if px is None:
            return []
        return unit_marks(self, B, m, px, r, r >= m.p("ratio"))

    def _null(self, B: int, m: Monitor, ev: pd.DataFrame) -> list[tuple[int, str]]:
        """Tỉ lệ NULL của sự kiện chèn vượt lô 0 + margin; khi sự cố mở, mọi sự kiện NULL ở cột là nghi lỗi."""
        col = m.column
        if not null_open(self, B, m, ev):
            return []
        nul = ev[ev[col].isna()]
        return null_marks(self, col, [int(x) for x in nul["_lsn"]])


# ---- phần dùng chung với GXDetector (cg/detect/gx.py): mọi thứ trừ bước "dòng nào vi phạm" ---------------------
def learn_baseline(d, con) -> None:
    """Học mốc lô 0 vào bộ phát hiện `d`: `base` (known_values, p05, p95), giá đơn vị trung vị theo nhóm (`ppu`), giá
    tham chiếu (`ref`), tỉ lệ NULL lô 0 (`null_rate0`), bộ đếm của luật mức lô."""
    log = S.log_table("dirty", S.MONITORED_TABLE)
    d.base = {m.column: baseline(con, m.column) for m in S.MONITORS}
    for m in S.monitors("unit"):
        col, per, group = m.column, m.p("per"), m.p("group")
        d.ppu[col] = {
            k: float(v)
            for k, v in con.execute(
                f"SELECT {group}, median({col} / {per}) FROM {log} WHERE _batch_id = 0 GROUP BY 1"
            ).fetchall()
        }
        ref = m.p("reference")
        d.ref[col] = (
            {
                k: float(v)
                for k, v in con.execute(
                    f"SELECT {ref['key']}, {ref['column']} FROM main.{ref['table']}"
                ).fetchall()
            }
            if ref
            else {}
        )
        d._high_median_run[col] = 0
    for m in S.monitors("null_spike"):
        d.null_rate0[m.column] = float(
            con.execute(
                f"SELECT AVG(CASE WHEN {m.column} IS NULL THEN 1.0 ELSE 0 END) FROM {log} "
                "WHERE _batch_id = 0"
            ).fetchall()[0][0]
        )


def new_value_marks(d, B: int, col: str, lsns: list[int]) -> list[tuple[int, str]]:
    """Có sự kiện mang giá trị lạ (`lsns`) thì mở sự cố new_value ('exact') và đánh dấu đúng các sự kiện đó."""
    if not lsns:
        return []
    d._open(B, col, "new_value", "exact", {"known_values": list(d.base[col]["known_values"])})
    d._signal.add(col)
    return [(x, col) for x in lsns]


def unit_ratio(d, m: Monitor, ev: pd.DataFrame):
    """(sự kiện có cả <cột> và <per>, r = (<cột>/<per>) / giá đơn vị lô 0 của nhóm); (None, None) khi không có."""
    col, per, group = m.column, m.p("per"), m.p("group")
    px = ev[ev[col].notna() & ev[per].notna()]
    if not len(px):
        return None, None
    ppu, ref = d.ppu[col], d.ref[col]
    base = np.array([ppu.get(k, ref.get(k, float("nan"))) for k in px[group]])
    r = (px[col].astype(float).to_numpy() / px[per].astype(float).to_numpy()) / base
    return px, r


def unit_marks(
    d, B: int, m: Monitor, px: pd.DataFrame, r, hit, lot_high: bool | None = None, med=None
) -> list[tuple[int, str]]:
    """Từ các sự kiện vi phạm (`hit`, mặt nạ trên `px`): ước lượng hệ số, mức chắc chắn, luật mức lô batch_median.

    `lot_high`, `med`: kết quả luật mức lô (trung vị r của lô vượt batch_median?, và trung vị đó) khi bộ phát hiện
    khác đã tính (GXDetector tính bằng expectation); None thì tính ở đây.
    """
    col = m.column
    if lot_high is None:
        med = float(np.nanmedian(r))
        lot_high = med > m.p("batch_median")
    run = d._high_median_run[col] + 1 if lot_high else 0
    d._high_median_run[col] = run
    if hit.any():
        k_est = 10 ** round(math.log10(float(np.median(r[hit]))))
        d._open(B, col, "unit", "high" if k_est >= 10 else "low", {"factor": float(k_est)})
        d._signal.add(col)
        return [(int(x), col) for x in px["_lsn"][hit]]
    if run >= 2:
        # Luật mức lô: lệch nhẹ kéo dài mà không có sự kiện nào r ≥ ratio → sự cố 'low', không đánh
        # dấu dòng nào. Tín hiệu còn thì sự cố còn mở (DECISIONS.md).
        k_est = 10 ** round(math.log10(med))
        d._open(B, col, "unit", "low", {"factor": float(k_est)})
        d._signal.add(col)
    return []


def null_open(d, B: int, m: Monitor, ev: pd.DataFrame, spike: bool | None = None) -> bool:
    """Mở sự cố null_spike khi tỉ lệ NULL của sự kiện chèn vượt lô 0 + margin. Trả: sự cố của cột đang mở.

    `spike`: kết quả phép so đó khi bộ phát hiện khác đã tính (GXDetector tính bằng expectation); None thì tính ở đây.
    """
    col = m.column
    ins = ev[ev["_op"] == "c"]
    if len(ins):
        if spike is None:
            spike = float(ins[col].isna().mean()) > d.null_rate0[col] + m.p("margin")
        if spike:
            b = d.base[col]
            d._open(B, col, "null_spike", "approx", {"p05": b["p05"], "p95": b["p95"]})
    return col in d.open


def null_marks(d, col: str, lsns: list[int]) -> list[tuple[int, str]]:
    """Khi sự cố NULL đang mở: mọi sự kiện NULL ở cột (`lsns`) là nghi lỗi."""
    if not lsns:
        return []
    d._signal.add(col)
    return [(x, col) for x in lsns]
