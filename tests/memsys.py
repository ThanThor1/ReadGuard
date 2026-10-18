"""He thong thu nho trong bo nho: MemoryLakehouse + SqliteState(:memory:) + Gate."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from pathlib import Path

from contractgate.adapters.memory import MemoryLakehouse
from contractgate.adapters.sqlite_state import SqliteState
from contractgate.core.model import load_contract, load_groups, load_hold_default, load_reports
from contractgate.gate import Gate
from contractgate.pipeline.generator import FIRST_DAY, make_batch

ROOT = Path(__file__).resolve().parents[1]
COLS = {
    "order_id": "BIGINT",
    "created_at": "TIMESTAMP",
    "price": "DOUBLE",
    "discount": "DOUBLE",
    "status": "VARCHAR",
    "customer_email": "VARCHAR",
}
T = "raw.orders"


class MemSystem:
    def __init__(self, publisher=None, groups: bool = True):
        """groups=False: bo khai bao nhom nhat quan (cau hinh P3a cua SPEC v2, muc 13.2)."""
        self.lake = MemoryLakehouse()
        self.state = SqliteState(":memory:")
        self.contract = load_contract(ROOT / "config" / "contract_orders.yaml")
        self.reports = load_reports(ROOT / "config" / "reports.yaml")
        self.groups = load_groups(ROOT / "config" / "reports.yaml")
        if not groups:
            self.reports = [replace(r, group_id=None) for r in self.reports]
            self.groups = []
        self.gate = Gate(
            self.lake,
            self.state,
            self.contract,
            T,
            publisher=publisher,
            hold_max_default=load_hold_default(ROOT / "config" / "reports.yaml"),
        )
        self.lake.create_table(T, COLS)
        self.batch_no = 0
        self.next_id = 1
        self.truth: dict[int, dict] = {}

    def send(self, scenario="normal", ti_le_loi=1.0):
        kw = {"ti_le_loi": ti_le_loi} if ti_le_loi != 1.0 else {}
        src, clean = make_batch(
            self.next_id,
            FIRST_DAY + timedelta(days=self.batch_no),
            scenario,
            batch_no=self.batch_no,
            **kw,
        )
        self.batch_no += 1
        self.next_id += len(src)
        for r in clean:
            self.truth[r["order_id"]] = r
        return self.lake.commit(T, src)

    def source_fix(self, order_ids, mode, params):
        """Dong vai doi nguon sua o nguon (SPEC 3.2 muc 6.4) + CDC: moi lan sua la MOT snapshot."""
        cur = self.lake.tables[T].data[self.lake.latest(T)]
        ids = list(order_ids)
        if mode == "sua_mot_phan":
            ids = ids[: len(ids) // 2]
        if mode == "xoa":
            for i in ids:
                self.truth.pop(i, None)
            return self.lake.commit(T, [], deletes=ids)
        rows = []
        for i in ids:
            if i not in cur:
                continue
            r = dict(cur[i])
            if params["drift_type"] == "unit_change":
                k = params["k"] / 10 if mode == "sua_nham" else params["k"]
                for c in params["columns"]:
                    r[c] = r[c] / k
            else:
                for c in params["columns"]:
                    r[c] = self.truth[i][c]
            rows.append(r)
        return self.lake.commit(T, rows)

    def init(self, n=5):
        for _ in range(n):
            self.send("normal")
        return self.gate.initialize(self.reports, self.groups)


class FakeSource:
    """Dong vai Postgres nguon + CDC: moi lenh tao ngay MOT snapshot moi."""

    def __init__(self, sys: MemSystem):
        self.sys = sys

    def _rows(self, ids):
        cur = self.sys.lake.tables[T].data[self.sys.lake.latest(T)]
        return [dict(cur[i]) for i in ids if i in cur]

    def scale_down(self, ids, columns, k):
        rows = self._rows(ids)
        for r in rows:
            for c in columns:
                r[c] = r[c] / k
        self.sys.lake.commit(T, rows)
        return f"UPDATE orders SET ... / {k:g}", len(rows)

    def map_value(self, ids, column, old, new):
        rows = [r for r in self._rows(ids) if r[column] in old]
        for r in rows:
            r[column] = new
        self.sys.lake.commit(T, rows)
        return f"UPDATE orders SET {column} = '{new}'", len(rows)

    def delete(self, ids):
        self.sys.lake.commit(T, [], deletes=ids)
        return "DELETE FROM orders ...", len(ids)


def make_reviewer(sys: MemSystem, timeout_fail: bool = False):
    from contractgate.review import Reviewer

    def wait(before, pred, timeout):
        if timeout_fail:
            raise TimeoutError
        for s in sys.lake.list_snapshots(T):
            if s.id not in before and pred(s.id):
                return s.id
        raise TimeoutError

    def allowed(col):
        spec = sys.contract.columns[col]
        prof = sys.state.get_profiles().get(col)
        return sorted(set(spec.allowed) | set(prof.categories if prof else []))

    return Reviewer(sys.gate, FakeSource(sys), wait, allowed)


class MemService:
    """Cung giao dien voi contractgate.service.Service nhung chay tren bo nho (cho TestClient)."""

    def __init__(self):
        from contractgate import publish

        self.sys = MemSystem(
            publisher=lambda: publish.refresh_all(self.sys.lake, self.sys.state, T)
        )
        self.table = T
        self._wire()

    def _wire(self):
        self.adapter = self.sys.lake
        self.state = self.sys.state
        self.gate = self.sys.gate
        self.contract = self.sys.contract
        self.reports = self.sys.reports
        self.reviewer = make_reviewer(self.sys)

    def allowed_values(self, col):
        return self.reviewer.allowed(col)

    def send_batch(self, scenario, wait=True):
        sid = self.sys.send(scenario)
        return {
            "scenario": scenario,
            "n_orders": len(
                self.sys.lake.changed_rows(T, self.sys.lake.tables[T].snapshots[-2].id, sid)
            ),
            "snapshot_id": sid,
        }

    def reset(self):
        from contractgate import publish

        self.sys = MemSystem(
            publisher=lambda: publish.refresh_all(self.sys.lake, self.sys.state, T)
        )
        self._wire()
        latest = self.sys.init()
        publish.refresh_all(self.sys.lake, self.sys.state, T)
        return latest


class MemTruth:
    """Dap an sach trong bo nho: chay SQL Trino bang DuckDB tren cac don sach cua MemSystem."""

    def __init__(self, sys: MemSystem):
        self.sys = sys

    def run(self, sql, order_ids=None):
        from contractgate.adapters.memory import MemoryLakehouse

        rows = list(self.sys.truth.values())
        if order_ids is not None:
            keep = set(order_ids)
            rows = [r for r in rows if r["order_id"] in keep]
        lake = MemoryLakehouse()
        lake.create_table("truth.orders", COLS)
        sid = lake.commit("truth.orders", rows)
        return lake.run_sql_at(sql, "truth.orders", sid)


def _mem_truth_methods(cls):
    from contractgate import truth

    def compare_reports(self):
        return truth.compare_reports(self.adapter, self.state, MemTruth(self.sys), T)

    def baselines(self, inc):
        return truth.baselines(inc, self.adapter, MemTruth(self.sys), T, self.state.list_reports())

    cls.compare_reports = compare_reports
    cls.baselines = baselines
    return cls


_mem_truth_methods(MemService)
