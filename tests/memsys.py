"""He thong thu nho trong bo nho: MemoryLakehouse + SqliteState(:memory:) + Gate."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from pathlib import Path

from contractgate.adapters.memory import MemoryLakehouse
from contractgate.adapters.sqlite_state import SqliteState
from contractgate.core.model import load_contract, load_groups, load_hold_default, load_reports
from contractgate.gate import Gate
from contractgate.pipeline.generator import FIRST_DAY, make_batch, plan_source_fix
from contractgate.review import Reviewer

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
        src, clean = make_batch(
            self.next_id,
            FIRST_DAY + timedelta(days=self.batch_no),
            scenario,
            batch_no=self.batch_no,
            ti_le_loi=ti_le_loi,
        )
        self.batch_no += 1
        self.next_id += len(src)
        for r in clean:
            self.truth[r["order_id"]] = r
        return self.lake.commit(T, src)

    def source_fix(self, order_ids, mode, params):
        """Dong vai doi nguon sua o nguon + CDC (cung plan_source_fix voi Postgres that): MOT snapshot."""
        cur = self.lake.tables[T].data[self.lake.latest(T)]
        updates, deletes = plan_source_fix(cur, self.truth, list(order_ids), mode, params)
        for i in deletes:
            self.truth.pop(i, None)
        return self.lake.commit(T, updates, deletes=deletes)

    def init(self, n=5):
        for _ in range(n):
            self.send("normal")
        return self.gate.initialize(self.reports, self.groups)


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
        self.reviewer = Reviewer(self.gate, self.allowed_values)

    def allowed_values(self, col):
        spec = self.sys.contract.columns[col]
        prof = self.sys.state.get_profiles().get(col)
        return sorted(set(spec.allowed) | set(prof.categories if prof else []))

    def source_fix(self, incident_id, mode, wait=True):
        inc = self.state.get_incident(incident_id)
        if inc is None:
            raise KeyError(incident_id)
        params = {"drift_type": inc.drift_type.value, "columns": inc.columns, **inc.params}
        n = len(inc.row_keys)
        sid = self.sys.source_fix(inc.row_keys, mode, params)
        return {"mode": mode, "n_requested": n, "snapshot_id": sid, "message": mode}

    def send_batch(self, scenario, wait=True, ti_le_loi=1.0):
        sid = self.sys.send(scenario, ti_le_loi)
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


# Kho dap an dung lai giua cac lan goi cung tap don (giao dien goi /api/state lien tuc): dung kho moi
# moi lan lam test API cham gap vai lan. Khoa theo noi dung nen truth doi thi dung kho moi.
_TRUTH_LAKES: dict = {}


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
        key = hash(tuple(sorted(tuple(r[c] for c in COLS) for r in rows)))
        if key not in _TRUTH_LAKES:
            if len(_TRUTH_LAKES) > 16:
                _TRUTH_LAKES.clear()
            lake = MemoryLakehouse()
            lake.create_table("truth.orders", COLS)
            _TRUTH_LAKES[key] = (lake, lake.commit("truth.orders", rows))
        lake, sid = _TRUTH_LAKES[key]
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
