"""Đáp án thật và so sánh baseline (mục 12). CHỈ ĐỂ CHỨNG MINH, không ảnh hưởng quyết định.

Thuộc demo/ (SPEC 3.3): chỉ file này và benchmark được đọc đáp án sạch (`truth`); ContractGate không biết
database đó tồn tại. Thông tin của ContractGate (báo cáo, snapshot đang dùng, hồ sơ) lấy qua HTTP API của
nó, không đọc sổ sách của nó; kho đọc qua adapter (chỉ đọc).

Mỗi báo cáo tính ba giá trị:
  1. Nếu không có ContractGate: chạy SQL trên snapshot mới nhất của raw.orders.
  2. ContractGate cho xem:      nội dung bao_cao.<report_id>.
  3. Đáp án thật:               chạy SQL trên database `truth`.
"Thực sự sai" khi (1) lệch (3): ô số nào lệch quá 0,1%, hoặc tập dòng khác.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from typing import Protocol

import sqlglot
from contractgate.core import lineage
from contractgate.core.model import DriftType, Incident, Report

TOLERANCE = 0.001  # 0,1%


class TruthSource(Protocol):
    def run(self, sql: str, order_ids: list[int] | None = None) -> list[dict]:
        """Chạy SQL báo cáo (dialect Trino) trên bản sạch; order_ids: chỉ xét các đơn này."""
        ...


class PostgresTruth:
    def __init__(self, cfg=None) -> None:
        from cgdemo.nguon import PgConfig

        self.cfg = cfg or PgConfig()

    def run(self, sql: str, order_ids: list[int] | None = None) -> list[dict]:
        import psycopg

        pg_sql = sqlglot.transpile(sql, read="trino", write="postgres")[0]
        params: tuple = ()
        if order_ids is not None:
            # CTE trùng tên che bảng: chỉ giữ các đơn đang có trong snapshot được đối chiếu.
            pg_sql = (
                "WITH orders AS (SELECT * FROM public.orders WHERE order_id = ANY(%s))\n" + pg_sql
            )
            params = (order_ids,)
        with psycopg.connect(self.cfg.dsn(self.cfg.truth_db)) as c:
            cur = c.execute(pg_sql, params)
            names = [d.name for d in cur.description]
            return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]


# --------------------------------------------------------------------------------------------
# So khớp kết quả
# --------------------------------------------------------------------------------------------


def _is_num(v) -> bool:
    return isinstance(v, (int, float, Decimal)) and not isinstance(v, bool)


def _norm_key(v):
    if isinstance(v, datetime):
        return v.isoformat(sep=" ")
    if isinstance(v, date):
        return v.isoformat()
    return v


def _strip(rows: list[dict]) -> list[dict]:
    return [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]


def _split(rows: list[dict]) -> dict:
    """Khớp theo các cột không phải số (sau khi sắp xếp): khóa -> danh sách giá trị số."""
    out: dict = {}
    for r in _strip(rows):
        key = tuple(
            (k, _norm_key(v)) for k, v in sorted(r.items()) if not _is_num(v) and v is not None
        )
        nums = tuple(
            (k, float(v) if v is not None else None)
            for k, v in sorted(r.items())
            if _is_num(v) or v is None
        )
        out.setdefault(key, []).append(nums)
    for k in out:
        out[k].sort(key=lambda t: [x if x is not None else -math.inf for _, x in t])
    return out


def _num_close(a, b) -> bool:
    if a is None or b is None:
        return a is b
    if b == 0:
        return abs(a) <= 1e-9
    return abs(a - b) / abs(b) <= TOLERANCE


def differs(rows: list[dict], truth: list[dict]) -> bool:
    a, b = _split(rows), _split(truth)
    if a.keys() != b.keys():
        return True
    for k in a:
        if len(a[k]) != len(b[k]):
            return True
        for ra, rb in zip(a[k], b[k], strict=True):
            if [c for c, _ in ra] != [c for c, _ in rb]:
                return True
            if not all(_num_close(x, y) for (_, x), (_, y) in zip(ra, rb, strict=True)):
                return True
    return False


def summary(rows: list[dict]) -> str:
    rows = _strip(rows)
    if not rows:
        return "(không có dòng)"
    fmt = lambda v: f"{v:,.4g}".replace(",", " ") if isinstance(v, float) else str(_norm_key(v))  # noqa: E731
    if len(rows) == 1:
        return ", ".join(f"{k} = {fmt(v)}" for k, v in rows[0].items())
    nums = [k for k, v in rows[0].items() if _is_num(v)]
    parts = [f"{len(rows)} dòng"]
    for k in nums:
        total = sum(float(r[k]) for r in rows if r.get(k) is not None)
        parts.append(f"tổng {k} = {fmt(total)}")
    return "; ".join(parts)


# --------------------------------------------------------------------------------------------
# Ba giá trị cho mỗi báo cáo
# --------------------------------------------------------------------------------------------


def _order_ids(adapter, table: str, snapshot_id: int) -> list[int]:
    return [
        r["order_id"] for r in adapter.run_sql_at("SELECT order_id FROM orders", table, snapshot_id)
    ]


def compare_reports(
    adapter, reports: list, shown_snaps: dict[str, int | None], truth: TruthSource, table: str
) -> dict[str, dict]:
    """reports: có `report_id`, `sql`; shown_snaps: snapshot ContractGate đang cho xem mỗi báo cáo
    (trường `snapshot_used` của /api/state)."""
    snaps = adapter.list_snapshots(table)
    if not snaps:
        return {}
    latest = snaps[-1].id
    ids_cache: dict[int, list[int]] = {}

    def ids(snap: int) -> list[int]:
        if snap not in ids_cache:
            ids_cache[snap] = _order_ids(adapter, table, snap)
        return ids_cache[snap]

    out = {}
    for r in reports:
        without = adapter.run_sql_at(r.sql, table, latest)
        truth_all = truth.run(r.sql)
        shown = adapter.read_report_result(r.report_id)
        shown_snap = shown_snaps.get(r.report_id)
        # ContractGate cho xem kết quả tại một snapshot đã kiểm (có thể cũ hơn): đối chiếu với đáp án
        # thật của đúng tập đơn của snapshot đó; độ cũ đã hiện bằng "thiếu N lô".
        truth_shown = truth.run(r.sql, ids(shown_snap)) if shown_snap is not None else truth_all
        out[r.report_id] = {
            "shown": {
                "summary": summary(shown),
                "wrong": differs(shown, truth_shown),
                "snapshot_id": shown_snap,
            },
            "without": {
                "summary": summary(without),
                "wrong": differs(without, truth_all),
                "snapshot_id": latest,
            },
            "truth": {"summary": summary(truth_all)},
        }
    return out


# --------------------------------------------------------------------------------------------
# So sánh baseline cho một hồ sơ (mục 12)
# --------------------------------------------------------------------------------------------


def truly_wrong(
    adapter, truth: TruthSource, table: str, reports: list[Report], snapshot_id: int
) -> list[str]:
    """Báo cáo THẬT SỰ sai tại snapshot của hồ sơ: kết quả lệch đáp án của cùng tập đơn."""
    ids = _order_ids(adapter, table, snapshot_id)
    return [
        r.report_id
        for r in reports
        if differs(adapter.run_sql_at(r.sql, table, snapshot_id), truth.run(r.sql, ids))
    ]


def baseline_holds(inc: Incident, reports: list[Report], table: str) -> dict[str, list[str]]:
    """Báo cáo bị giữ theo mỗi cách ('giữ' tính cả tạm giữ lẫn gắn cờ)."""
    tname = table.split(".")[-1]
    b1 = [r.report_id for r in reports]  # giữ cả lô (Write-Audit-Publish): có drift là giữ hết
    if inc.drift_type is DriftType.STRUCTURAL:
        b4 = list(b1)
    else:
        target = lineage.DriftTarget.of(tname, inc.columns)
        b4 = []
        for r in reports:
            try:
                if lineage.references(lineage.parse(r.sql), target):
                    b4.append(r.report_id)
            except lineage.SqlError:
                b4.append(r.report_id)
    return {"B1": b1, "B4": b4, "ContractGate": list(inc.affected)}


NAMES = {
    "B1": "B1 · Giữ cả lô (Write-Audit-Publish)",
    "B4": "B4 · Lineage cột thông thường",
    "ContractGate": "ContractGate",
}


def baselines(
    inc: Incident,
    adapter,
    truth: TruthSource,
    table: str,
    reports: list[Report],
    wrong_fn: Callable[[], list[str]] | None = None,
) -> dict:
    wrong = set(
        wrong_fn() if wrong_fn else truly_wrong(adapter, truth, table, reports, inc.snapshot_id)
    )
    rows = []
    for key, held in baseline_holds(inc, reports, table).items():
        hs = set(held)
        rows.append(
            {
                "key": key,
                "name": NAMES[key],
                "held": len(hs),
                "false_hold": len(hs - wrong),
                "missed": len(wrong - hs),
                "held_reports": sorted(hs),
            }
        )
    return {"truly_wrong": sorted(wrong), "rows": rows}
