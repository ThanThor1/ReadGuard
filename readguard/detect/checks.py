"""Bộ phát hiện theo luật kiểm tra của đội dữ liệu: công cụ kiểm tra chạy luật, ReadGuard quyết định.

Ranh giới Q1/Q2, tách thành hai lớp:

- Q1, phát hiện: luật nằm trong khối `checks` của `readguard.yaml` (`readguard/config.py`). Mỗi luật là một câu SQL, quy ước
  "câu SQL trả về dòng nào thì dòng đó vi phạm; không trả dòng nào là đạt". Mốc "bình thường" (ví dụ giá đơn vị của
  từng sản phẩm ở lô 0) cũng do đội dữ liệu khai báo bằng SQL (`checks.setup`). Luật do một *lớp chạy luật* (runner)
  thực thi; lớp chạy luật chỉ làm một việc: chạy câu SQL và trả (số dòng vi phạm, các dòng vi phạm). Có hai lớp:

    SqlRunner   chạy thẳng trên DuckDB (file này)                                 detector: sql
    GXRunner    chạy bằng UnexpectedRowsExpectation của Great Expectations       detector: gx   (readguard/detect/gx.py)

  Muốn dùng công cụ khác chỉ cần viết một lớp chạy luật mới có hàm `run` như `CheckRunner`.

- Q2, xử lý: `CheckDetector` (file này) không biết công cụ nào đang chạy luật. Nó đọc *loại bằng chứng* mà luật trả
  về (chỉ ra được dòng nào hay chỉ biết cả lô lệch) và tự quyết định sự cố cùng độ chắc chắn:

    kiểu         luật thất bại                        sự cố                      dòng nghi lỗi
    new_value    rows (trên sự kiện của lô)           mở, 'exact'                các dòng luật trả về
    unit         rows                                 mở, 'high' (|log10 k| ≥ 1) / 'low' các dòng luật trả về
                 lot  (trên nhật ký)                  mở, 'low'                  không có
    null_spike   lot                                  mở, 'approx'               -
                 rows (khi sự cố đang mở)             giữ mở                     các dòng luật trả về

  Hệ số k của unit = 10^round(log10(trung vị cột `factor` mà luật trả về)), cả hai chiều: k = 1000 (ghi to) hay
  k = 0,001 (ghi nhỏ). |log10 k| < 1 (0,1 < k < 10) thì 'low' vì khung nhìn sạch có thể sai hơn số hiện tại khi lỗi
  làm lệch ít. Các cách hiểu thay thế cho bước PASS (tập giá trị lô 0,
  p05, p95) lấy từ nhật ký như mọi bộ phát hiện (`base.baseline`).

Đóng sự cố và phần dư (`violations`) chạy lại luật `table` (hoặc `rows`) trên bảng hiện tại / khung nhìn sạch, qua
cùng lớp chạy luật.

Chỗ dành sẵn trong SQL: `{log}` (nhật ký của bảng giám sát) và `{lot}` (số lô) do `CheckDetector` thay; `{batch}`
(dữ liệu đang kiểm) do lớp chạy luật thay.
"""

from __future__ import annotations

import math
from typing import Protocol

import numpy as np
import pandas as pd

from readguard import schema as S
from readguard.config import Monitor
from readguard.detect.base import BaseDetector, Incident, baseline

NO_CHECKS = (
    "Bộ phát hiện {name} cần khối `checks` trong readguard.yaml: luật SQL của từng cột giám sát."
)
LOT_TABLE = (
    "_cg_checks_lo"  # sự kiện chèn/cập nhật của lô đang xét, nơi luật `rows` chạy khi phát hiện
)


class CheckRunner(Protocol):
    """Hợp đồng giữa ReadGuard và công cụ kiểm tra: chạy một luật, trả kết quả. Không quyết định gì thêm."""

    name: str  # tên của bộ phát hiện dùng lớp này (`detector` của cấu hình)

    def run(self, con, relation: str, query: str, rows: bool) -> tuple[int, list[dict]]:
        """Chạy `query` (còn chỗ `{batch}`) với `{batch}` là quan hệ `relation` trên kết nối DuckDB `con`.

        Trả (số dòng vi phạm, các dòng vi phạm dạng dict nếu `rows`, giữ mọi cột câu SQL trả về; rỗng nếu không).
        Luật lỗi cú pháp hay chạy lỗi: báo `RuntimeError` kèm câu SQL.
        """
        ...


def fill(sql: str, lot: int) -> str:
    """Thay `{log}` (nhật ký của bảng giám sát) và `{lot}` (số lô); để nguyên `{batch}` cho lớp chạy luật."""
    log = S.log_table("dirty", S.MONITORED_TABLE)
    return sql.replace("{log}", log).replace("{lot}", str(int(lot)))


def run_setup(con) -> None:
    """Chạy `checks.setup` (mốc do đội dữ liệu khai báo, ví dụ bảng giá chuẩn) một lần, sau lô 0."""
    for sql in S.config().checks["setup"]:
        con.execute(fill(sql, 0))


def table_rule(column: str) -> str:
    """Luật kiểm lại toàn bộ dữ liệu của cột (đóng sự cố, phần dư): `table` nếu có, không thì `rows`."""
    rule = S.config().checks["rules"][column]
    return rule.get("table") or rule["rows"]


def batch_sql(query: str, relation: str) -> str:
    """Thay `{batch}` bằng truy vấn con trên `relation`."""
    return query.replace("{batch}", f"(SELECT * FROM {relation})")


class SqlRunner:
    """Chạy luật thẳng trên DuckDB, không cần thư viện ngoài."""

    name = "sql"

    def run(self, con, relation: str, query: str, rows: bool) -> tuple[int, list[dict]]:
        q = batch_sql(query, relation)
        try:
            if not rows:
                return int(con.execute(f"SELECT count(*) FROM ({q})").fetchall()[0][0]), []
            got = con.execute(q).fetch_df().to_dict("records")
        except Exception as e:  # noqa: BLE001 — mọi lỗi của DuckDB: báo kèm câu SQL
            raise RuntimeError(f"Luật SQL lỗi khi chạy trên {relation}:\n{q}\n{e}") from e
        return len(got), got


class CheckDetector(BaseDetector):
    """Chuyển kết quả của luật kiểm tra thành sự cố (bảng ở đầu file); luật chạy bằng `runner`."""

    def __init__(self, runner: CheckRunner) -> None:
        super().__init__()
        if not S.config().checks:
            raise ValueError(NO_CHECKS.format(name=runner.name))
        self.runner = runner
        self.base: dict[str, dict] | None = (
            None  # cột → cách hiểu thay thế lô 0 (known_values, p05, p95)
        )
        self._lot = 0  # lô đang xét: giá trị của {lot} trong luật

    # ---- chạy một luật (Q1, qua lớp chạy luật) -----------------------------------------------------------------
    def check(self, con, relation: str, sql: str, rows: bool = False) -> tuple[int, list[dict]]:
        """Chạy luật `sql` trên `relation`: (số dòng vi phạm, các dòng vi phạm nếu `rows`)."""
        return self.runner.run(con, relation, fill(sql, self._lot), rows)

    def _rule(self, col: str) -> dict:
        return S.config().checks["rules"][col]

    # ---- phát hiện: kết quả của luật → sự cố (Q2) --------------------------------------------------------------
    def observe(self, B: int, events: pd.DataFrame, con) -> tuple[list[Incident], pd.DataFrame]:
        """Chạy luật của từng cột giám sát trên sự kiện chèn/cập nhật của lô B; mở sự cố, đánh dấu sự kiện nghi lỗi.

        Lần đầu (lô 0): chạy `checks.setup` (mốc do đội dữ liệu khai báo) và lấy các cách hiểu thay thế từ lô 0.
        """
        if self.base is None:
            run_setup(con)
            self.base = {m.column: baseline(con, m.column) for m in S.MONITORS}
        self._signal, self._lot = set(), B
        if B == 0 or events.empty:
            return self.open_incidents(), self._suspects([])
        ev = events[events["_op"].isin(["c", "u"])]
        # Cột Decimal của pandas: DuckDB đoán kiểu từ mẫu (mặc định 1.000 dòng đầu). Lô có giá nhỏ ở đầu và giá
        # ghi sai ×1000 ở cuối (ví dụ lô nguồn sửa dữ liệu) sẽ bị đoán DECIMAL(8,2) rồi tràn: xem hết các dòng.
        con.execute(f"SET pandas_analyze_sample = {max(len(ev), 1000)}")
        con.register("_cg_checks_ev", ev)
        con.execute(f"CREATE OR REPLACE TABLE main.{LOT_TABLE} AS SELECT * FROM _cg_checks_ev")
        con.unregister("_cg_checks_ev")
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
            self._open(B, col, "unit", unit_certainty(k), {"factor": k})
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
        return self.check(con, relation, table_rule(inc.column))[0]


class SqlDetector(CheckDetector):
    """Luật của khối `checks` chạy thẳng trên DuckDB (`detector: sql`)."""

    def __init__(self) -> None:
        super().__init__(SqlRunner())


def unit_certainty(k: float) -> str:
    """Mức chắc chắn của sự cố đổi đơn vị theo hệ số ước k, đối xứng theo log: k ≥ 10 hoặc k ≤ 0,1 → 'high'."""
    return "high" if k > 0 and abs(math.log10(k)) >= 1 else "low"


def _factor(values: list, col: str, key: str) -> float:
    """10^round(log10(trung vị)) của cột `factor` mà luật unit trả về; trả được cả k < 1 (giá ghi nhỏ đi)."""
    if any(v is None for v in values):
        raise ValueError(f"checks.rules.{col}.{key}: luật của kiểu unit phải trả cột `factor`")
    med = float(np.median(np.array(values, dtype=float)))
    if not med > 0:
        return 1.0  # giá 0 hoặc âm: không ước được hệ số, coi như không đổi đơn vị (giả thuyết tầm thường)
    return float(10 ** round(math.log10(med)))
