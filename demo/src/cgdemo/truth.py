"""Dap an that va so sanh baseline (muc 12). CHI DE CHUNG MINH, khong anh huong quyet dinh.

Thuoc demo/ (SPEC 3.3): chi file nay va benchmark duoc doc dap an sach (`truth`); ContractGate khong biet
database do ton tai. Thong tin cua ContractGate (bao cao, snapshot dang dung, ho so) lay qua HTTP API cua
no, khong doc so sach cua no; kho doc qua adapter (chi doc).

Moi bao cao tinh ba gia tri:
  1. Neu khong co ContractGate: chay SQL tren snapshot moi nhat cua raw.orders.
  2. ContractGate cho xem:      noi dung bao_cao.<report_id>.
  3. Dap an that:               chay SQL tren database `truth`.
"Thuc su sai" khi (1) lech (3): o so nao lech qua 0,1%, hoac tap dong khac.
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
        """Chay SQL bao cao (dialect Trino) tren ban sach; order_ids: chi xet cac don nay."""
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
            # CTE trung ten che bang: chi giu cac don dang co trong snapshot duoc doi chieu.
            pg_sql = (
                "WITH orders AS (SELECT * FROM public.orders WHERE order_id = ANY(%s))\n" + pg_sql
            )
            params = (order_ids,)
        with psycopg.connect(self.cfg.dsn(self.cfg.truth_db)) as c:
            cur = c.execute(pg_sql, params)
            names = [d.name for d in cur.description]
            return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]


# --------------------------------------------------------------------------------------------
# So khop ket qua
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
    """Khop theo cac cot khong phai so (sau khi sap xep): khoa -> danh sach gia tri so."""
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
# Ba gia tri cho moi bao cao
# --------------------------------------------------------------------------------------------


def _order_ids(adapter, table: str, snapshot_id: int) -> list[int]:
    return [
        r["order_id"] for r in adapter.run_sql_at("SELECT order_id FROM orders", table, snapshot_id)
    ]


def compare_reports(
    adapter, reports: list, shown_snaps: dict[str, int | None], truth: TruthSource, table: str
) -> dict[str, dict]:
    """reports: co `report_id`, `sql`; shown_snaps: snapshot ContractGate dang cho xem moi bao cao
    (truong `snapshot_used` cua /api/state)."""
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
        # ContractGate cho xem ket qua tai mot snapshot da kiem (co the cu hon): doi chieu voi dap an
        # that cua dung tap don cua snapshot do; do cu da hien bang "thieu N lo".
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
# So sanh baseline cho mot ho so (muc 12)
# --------------------------------------------------------------------------------------------


def truly_wrong(
    adapter, truth: TruthSource, table: str, reports: list[Report], snapshot_id: int
) -> list[str]:
    """Bao cao THAT SU sai tai snapshot cua ho so: ket qua lech dap an cua cung tap don."""
    ids = _order_ids(adapter, table, snapshot_id)
    return [
        r.report_id
        for r in reports
        if differs(adapter.run_sql_at(r.sql, table, snapshot_id), truth.run(r.sql, ids))
    ]


def baseline_holds(inc: Incident, reports: list[Report], table: str) -> dict[str, list[str]]:
    """Bao cao bi giu theo moi cach ('giu' tinh ca tam giu lan gan co)."""
    tname = table.split(".")[-1]
    b1 = [r.report_id for r in reports]  # giu ca lo (Write-Audit-Publish): co drift la giu het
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
