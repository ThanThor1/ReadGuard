"""Bộ phát hiện dùng Great Expectations (GX Core 1.x), phương án thay thế `RulesDetector` (SPEC §7.5).

Cùng luật, cùng mốc lô 0 với `RulesDetector` (`cg/detect/rules.py`); khác đúng một bước: **dòng nào vi phạm** do một
expectation của GX quyết định, chạy trên DataFrame sự kiện ('c', 'u') của lô, với
`result_format = COMPLETE` và `unexpected_index_column_names = ["_lsn"]` để lấy đủ danh sách `_lsn` vi phạm:

    new_value   ExpectColumnValuesToBeInSet(value_set = known_values lô 0)                       certainty 'exact'
    unit        ExpectColumnValuesToBeBetween(column = r, max_value = ratio, strict_max = True)   'high' | 'low'
    null_spike  ExpectColumnValuesToNotBeNull (chỉ khi sự cố đang mở)                              'approx'

Phần GX không làm được giữ nguyên trong cg: học mốc lô 0, tính cột phụ r, ước lượng hệ số, luật mức lô
`batch_median`, điều kiện mở sự cố NULL, đóng sự cố, phần dư (`rules.py`, `base.py`).

Thư viện là phụ thuộc tùy chọn (`pip install 'cg[gx]'`): chỉ nhập khi tạo `GXDetector`.
"""

from __future__ import annotations

import pandas as pd

from cg.config import Monitor
from cg.detect.rules import (
    RulesDetector,
    new_value_marks,
    null_marks,
    null_open,
    unit_marks,
    unit_ratio,
)

GX_MISSING = (
    "Bộ phát hiện gx cần thư viện Great Expectations: cần cài cg[gx] (pip install 'cg[gx]')."
)
RESULT_FORMAT = {"result_format": "COMPLETE", "unexpected_index_column_names": ["_lsn"]}


def _gx():
    try:
        import great_expectations as gx
        import great_expectations.expectations as gxe
    except ModuleNotFoundError as e:
        if (e.name or "").split(".")[0] != "great_expectations":
            raise  # thiếu một phụ thuộc khác của GX: để nguyên lỗi gốc
        raise ModuleNotFoundError(GX_MISSING, name="great_expectations") from e
    return gx, gxe


class GXDetector(RulesDetector):
    """`RulesDetector` với bước "dòng nào vi phạm" chạy bằng expectation của GX.

    Kế thừa `RulesDetector` (lớp con của `BaseDetector`) để dùng đúng mốc lô 0, `_open`, `_signal`, `_suspects`, đóng
    sự cố và `violations()`; chỉ ba hàm luật được thay. Đối tượng GX (context, batch definition) không pickle được nên
    không nằm trong trạng thái lưu của bộ phát hiện (`LocalDetection` lưu bằng pickle sau mỗi lô); tạo lại khi cần.
    """

    def __init__(self) -> None:
        super().__init__()
        self._gx, self._gxe = _gx()  # báo lỗi rõ ngay khi tạo nếu chưa cài GX
        self._bd = None

    def __getstate__(self) -> dict:
        st = dict(self.__dict__)
        st["_gx"] = st["_gxe"] = st["_bd"] = None
        return st

    def __setstate__(self, st: dict) -> None:
        self.__dict__.update(st)
        self._gx, self._gxe = _gx()

    def _batch_definition(self):
        if self._bd is None:
            from great_expectations.data_context.types.base import ProgressBarsConfig

            ctx = self._gx.get_context(mode="ephemeral")
            ctx.variables.progress_bars = ProgressBarsConfig(
                globally=False, metric_calculations=False
            )
            asset = ctx.data_sources.add_pandas("cg").add_dataframe_asset("su_kien")
            self._bd = asset.add_batch_definition_whole_dataframe("lo")
        return self._bd

    def _unexpected_lsn(self, df: pd.DataFrame, expectation) -> list[int]:
        """Mọi `_lsn` mà expectation coi là vi phạm (không lấy mẫu, không giới hạn số dòng), theo thứ tự của df."""
        if df.empty:
            return []
        batch = self._batch_definition().get_batch(batch_parameters={"dataframe": df})
        res = batch.validate(expectation, result_format=RESULT_FORMAT)
        bad = {int(x["_lsn"]) for x in res.result.get("unexpected_index_list") or []}
        return [int(x) for x in df["_lsn"] if int(x) in bad]

    def _new_value(self, B: int, m: Monitor, ev: pd.DataFrame) -> list[tuple[int, str]]:
        col = m.column
        known = list(self.base[col]["known_values"])
        df = ev[["_lsn", col]].reset_index(drop=True)
        exp = self._gxe.ExpectColumnValuesToBeInSet(column=col, value_set=known)
        return new_value_marks(self, B, col, self._unexpected_lsn(df, exp))

    def _unit(self, B: int, m: Monitor, ev: pd.DataFrame) -> list[tuple[int, str]]:
        px, r = unit_ratio(self, m, ev)
        if px is None:
            return []
        df = pd.DataFrame({"_lsn": px["_lsn"].to_numpy(), "r": r})
        exp = self._gxe.ExpectColumnValuesToBeBetween(
            column="r", max_value=float(m.p("ratio")), strict_max=True
        )
        bad = set(self._unexpected_lsn(df, exp))
        hit = df["_lsn"].map(lambda x: int(x) in bad).to_numpy()
        return unit_marks(self, B, m, px, r, hit)

    def _null(self, B: int, m: Monitor, ev: pd.DataFrame) -> list[tuple[int, str]]:
        col = m.column
        if not null_open(self, B, m, ev):
            return []
        df = ev[["_lsn", col]].reset_index(drop=True)
        exp = self._gxe.ExpectColumnValuesToNotBeNull(column=col)
        return null_marks(self, col, self._unexpected_lsn(df, exp))
