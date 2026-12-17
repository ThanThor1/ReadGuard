"""Bộ phát hiện dùng Great Expectations (GX Core 1.x): luật SQL do đội dữ liệu viết, GX chạy (SPEC §7.5).

Ranh giới Q1/Q2:
- Q1, phát hiện: luật nằm trong khối `gx` của `readguard.yaml` (`cg/config.py`), mỗi luật là một câu SQL chạy bằng
  `UnexpectedRowsExpectation` của GX: câu SQL trả về dòng nào thì đó là vi phạm. Mốc "bình thường" (ví dụ giá đơn vị
  của từng sản phẩm ở lô 0) cũng do đội dữ liệu khai báo bằng SQL (`gx.setup`). Mã ở đây không chứa luật nào.
- Q2, xử lý: mã ở đây chỉ chuyển kết quả của GX thành sự cố (`Incident`) cho cổng, theo kiểu lỗi đã khai báo:

    kiểu         luật GX thất bại                     sự cố                      dòng nghi lỗi
    new_value    rows (trên sự kiện của lô)           mở, 'exact'                các dòng GX trả về
    unit         rows                                 mở, 'high' (k ≥ 10) / 'low' các dòng GX trả về
                 lot  (trên nhật ký)                  mở, 'low'                  không có
    null_spike   lot                                  mở, 'approx'               -
                 rows (khi sự cố đang mở)             giữ mở                     các dòng GX trả về

  Hệ số k của unit = 10^round(log10(trung vị cột `factor` mà luật trả về)); k < 10 thì 'low' vì khung nhìn sạch có
  thể sai hơn số hiện tại khi lỗi làm lệch ít (DECISIONS.md). Các cách hiểu thay thế cho bước PASS (tập giá trị lô 0,
  p05, p95) lấy từ nhật ký như mọi bộ phát hiện (`base.baseline`).

Đóng sự cố và phần dư (`violations`) chạy lại luật `table` (hoặc `rows`) trên bảng hiện tại / khung nhìn sạch, cũng
bằng GX.

GX trả tối đa 200 dòng mẫu của một luật thất bại (`MAX_RESULT_RECORDS`), nhưng luôn đếm đủ số dòng vi phạm. Khi số
đếm lớn hơn số mẫu, danh sách đầy đủ lấy bằng đúng câu SQL đó trên DuckDB (cùng luật, chỉ khác chỗ lấy kết quả).

GX nối vào chính kết nối DuckDB của bộ phát hiện qua SQLAlchemy (`duckdb-engine`). Thư viện là phụ thuộc tùy chọn
(`pip install 'cg[gx]'`): chỉ nhập khi tạo `GXDetector`.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from cg import schema as S
from cg.config import Monitor
from cg.detect.base import BaseDetector, Incident, baseline

GX_MISSING = (
    "Bộ phát hiện gx cần thư viện Great Expectations: cần cài cg[gx] (pip install 'cg[gx]')."
)
NO_RULES = "Bộ phát hiện gx cần khối `gx` trong readguard.yaml: luật SQL của từng cột giám sát."
LOT_TABLE = "_cg_gx_lo"  # sự kiện chèn/cập nhật của lô đang xét, nơi luật `rows` chạy khi phát hiện


def _gx():
    try:
        import great_expectations as gx
        import great_expectations.expectations as gxe
        import sqlalchemy  # noqa: F401
        from duckdb_engine import ConnectionWrapper  # noqa: F401
    except ModuleNotFoundError as e:
        if (e.name or "").split(".")[0] not in (
            "great_expectations",
            "sqlalchemy",
            "duckdb_engine",
        ):
            raise  # thiếu một phụ thuộc khác: để nguyên lỗi gốc
        raise ModuleNotFoundError(GX_MISSING, name=e.name) from e
    return gx, gxe


def _wrapper(con):
    """Kết nối SQLAlchemy dùng chung DuckDB của bộ phát hiện.

    GX đọc kết quả sau khi đã trả kết nối về pool; con trỏ của `duckdb-engine` mất kết quả lúc đó. Con trỏ ở đây đọc
    hết kết quả ngay khi chạy câu lệnh. `close` không đóng DuckDB: kết nối thuộc về người gọi.
    """
    from duckdb_engine import ConnectionWrapper

    class _Cursor:
        def __init__(self, raw, conn) -> None:
            self._raw, self.connection = raw, conn
            self._rows: list = []
            self.description = None
            self.rowcount = -1

        def execute(self, statement, parameters=None, context=None) -> None:
            if parameters is None:
                self._raw.execute(statement)
            else:
                self._raw.execute(statement, parameters)
            self.description = self._raw.description
            self._rows = self._raw.fetchall() if self.description else []

        def fetchone(self):
            return self._rows.pop(0) if self._rows else None

        def fetchmany(self, size=None):
            n = size or 1
            out, self._rows = self._rows[:n], self._rows[n:]
            return out

        def fetchall(self):
            out, self._rows = self._rows, []
            return out

        def close(self) -> None:
            pass

    class _Conn(ConnectionWrapper):
        def __init__(self, raw) -> None:
            super().__init__(raw)
            self._raw = raw

        def cursor(self):
            return _Cursor(self._raw, self)

        def close(self) -> None:
            pass

    return _Conn(con.cursor())


class GXDetector(BaseDetector):
    """Chạy luật SQL của khối `gx` bằng `UnexpectedRowsExpectation`, chuyển kết quả thành sự cố (bảng ở đầu file).

    Đối tượng GX (context, data source) không pickle được nên không nằm trong trạng thái lưu (`LocalDetection` lưu
    bộ phát hiện bằng pickle sau mỗi lô); tạo lại khi cần.
    """

    def __init__(self) -> None:
        super().__init__()
        self._gx, self._gxe = _gx()  # báo lỗi rõ ngay khi tạo nếu chưa cài GX
        if not S.config().gx:
            raise ValueError(NO_RULES)
        self.base: dict[str, dict] | None = (
            None  # cột → cách hiểu thay thế lô 0 (known_values, p05, p95)
        )
        self._lot = 0  # lô đang xét: giá trị của {lot} trong luật
        self._ds = None  # (id kết nối, data source GX, {quan hệ: batch definition})

    def __getstate__(self) -> dict:
        st = dict(self.__dict__)
        st["_gx"] = st["_gxe"] = st["_ds"] = None
        return st

    def __setstate__(self, st: dict) -> None:
        self.__dict__.update(st)
        self._gx, self._gxe = _gx()

    # ---- chạy một luật bằng GX ---------------------------------------------------------------------------------
    def _batch(self, con, relation: str):
        """Batch definition của GX cho quan hệ `relation` (bảng hoặc khung nhìn trên DuckDB của bộ phát hiện)."""
        if self._ds is None or self._ds[0] != id(con):
            from great_expectations.data_context.types.base import ProgressBarsConfig

            ctx = self._gx.get_context(mode="ephemeral")
            ctx.variables.progress_bars = ProgressBarsConfig(
                globally=False, metric_calculations=False
            )
            ds = ctx.data_sources.add_sql(
                "cg",
                connection_string="duckdb:///:memory:",
                kwargs={"creator": lambda: _wrapper(con)},
            )
            self._ds = (id(con), ds, {})
        _, ds, bds = self._ds
        if relation not in bds:
            asset = ds.add_query_asset(f"q{len(bds)}", query=f"SELECT * FROM {relation}")
            bds[relation] = asset.add_batch_definition_whole_table("all")
        return bds[relation]

    def _sql(self, sql: str) -> str:
        """Thay {log}, {lot}; để nguyên {batch} cho GX."""
        log = S.log_table("dirty", S.MONITORED_TABLE)
        return sql.replace("{log}", log).replace("{lot}", str(int(self._lot)))

    def check(self, con, relation: str, sql: str, rows: bool = False) -> tuple[int, list[dict]]:
        """Chạy luật `sql` bằng `UnexpectedRowsExpectation` trên `relation`. Trả (số dòng vi phạm, các dòng vi phạm
        nếu `rows`). GX chỉ trả 200 dòng mẫu; cần nhiều hơn thì lấy đủ bằng đúng câu SQL đó."""
        q = self._sql(sql)
        exp = self._gxe.UnexpectedRowsExpectation(unexpected_rows_query=q, description="cg")
        res = self._batch(con, relation).get_batch().validate(exp, result_format="COMPLETE")
        info = res.exception_info or {}
        errs = [info] if info.get("raised_exception") else []
        errs += [v for v in info.values() if isinstance(v, dict) and v.get("raised_exception")]
        if errs:
            msg = str(errs[0].get("exception_message", ""))[:800]
            raise RuntimeError(f"Luật GX lỗi khi chạy trên {relation}:\n{q}\n{msg}")
        n = int(res.result["observed_value"])
        if not rows or n == 0:
            return n, []
        got = res.result["details"]["unexpected_rows"]
        if len(got) < n:
            sub = f"(SELECT * FROM {relation})"
            got = con.execute(q.replace("{batch}", sub)).fetch_df().to_dict("records")
        return n, got

    def _rule(self, col: str) -> dict:
        return S.config().gx["rules"][col]

    # ---- phát hiện ---------------------------------------------------------------------------------------------
    def observe(self, B: int, events: pd.DataFrame, con) -> tuple[list[Incident], pd.DataFrame]:
        """Chạy luật của từng cột giám sát trên sự kiện chèn/cập nhật của lô B; mở sự cố, đánh dấu sự kiện nghi lỗi.

        Lần đầu (lô 0): chạy `gx.setup` (mốc do đội dữ liệu khai báo) và lấy các cách hiểu thay thế từ lô 0.
        """
        if self.base is None:
            for sql in S.config().gx["setup"]:
                con.execute(self._sql(sql))
            self.base = {m.column: baseline(con, m.column) for m in S.MONITORS}
        self._signal, self._lot = set(), B
        if B == 0 or events.empty:
            return self.open_incidents(), self._suspects([])
        ev = events[events["_op"].isin(["c", "u"])]
        con.register("_cg_gx_ev", ev)
        con.execute(f"CREATE OR REPLACE TABLE main.{LOT_TABLE} AS SELECT * FROM _cg_gx_ev")
        con.unregister("_cg_gx_ev")
        marks: list[tuple[int, str]] = []
        for m in S.MONITORS:
            rule = {"new_value": self._new_value, "unit": self._unit, "null_spike": self._null}
            marks += rule[m.rule](B, m, con)
        marks.sort()
        return self.open_incidents(), self._suspects(marks)

    def _marks(self, col: str, rows: list[dict]) -> list[tuple[int, str]]:
        self._signal.add(col)
        return [(int(r["_lsn"]), col) for r in rows]

    def _new_value(self, B: int, m: Monitor, con) -> list[tuple[int, str]]:
        n, rows = self.check(con, LOT_TABLE, self._rule(m.column)["rows"], rows=True)
        if not n:
            return []
        known = list(self.base[m.column]["known_values"])
        self._open(B, m.column, "new_value", "exact", {"known_values": known})
        return self._marks(m.column, rows)

    def _unit(self, B: int, m: Monitor, con) -> list[tuple[int, str]]:
        col, rule = m.column, self._rule(m.column)
        n, rows = self.check(con, LOT_TABLE, rule["rows"], rows=True)
        if n:
            k = _factor([r.get("factor") for r in rows], col, "rows")
            self._open(B, col, "unit", "high" if k >= 10 else "low", {"factor": k})
            return self._marks(col, rows)
        if "lot" in rule:
            log = S.log_table("dirty", S.MONITORED_TABLE)
            n, rows = self.check(con, log, rule["lot"], rows=True)
            if n:
                # Lô lệch nhưng không dòng nào vi phạm luật theo dòng: sự cố 'low', không đánh dấu dòng nào.
                k = _factor([rows[0].get("factor")], col, "lot")
                self._open(B, col, "unit", "low", {"factor": k})
                self._signal.add(col)
        return []

    def _null(self, B: int, m: Monitor, con) -> list[tuple[int, str]]:
        col, rule = m.column, self._rule(m.column)
        log = S.log_table("dirty", S.MONITORED_TABLE)
        if self.check(con, log, rule["lot"])[0]:
            b = self.base[col]
            self._open(B, col, "null_spike", "approx", {"p05": b["p05"], "p95": b["p95"]})
        if col not in self.open:
            return []
        n, rows = self.check(con, LOT_TABLE, rule["rows"], rows=True)
        return self._marks(col, rows) if n else []

    # ---- đóng sự cố, phần dư -----------------------------------------------------------------------------------
    def after_apply(self, B: int, con) -> list[Incident]:
        self._lot = B
        return super().after_apply(B, con)

    def violations(self, con, relation: str, inc: Incident) -> int:
        """Số dòng của `relation` vi phạm luật `table` (nếu có) hoặc `rows` của cột (đóng sự cố, phần dư)."""
        rule = self._rule(inc.column)
        return self.check(con, relation, rule.get("table") or rule["rows"])[0]


def _factor(values: list, col: str, key: str) -> float:
    """10^round(log10(trung vị)) của cột `factor` mà luật unit trả về."""
    if any(v is None for v in values):
        raise ValueError(f"gx.rules.{col}.{key}: luật của kiểu unit phải trả cột `factor`")
    return float(10 ** round(math.log10(float(np.median(np.array(values, dtype=float))))))
