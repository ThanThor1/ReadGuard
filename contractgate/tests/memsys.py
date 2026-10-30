"""He thong thu nho trong bo nho: MemoryLakehouse + SqliteState(:memory:) + Gate.

Cau hinh lay tu fixtures/ (5 bao cao mau), du lieu tu du_lieu.py: chi can goi `contractgate`.
Gui lo va doi nguon sua o day la ha tang TEST dong vai ben ngoai; ContractGate khong co cac ham do.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from pathlib import Path

from du_lieu import FIRST_DAY, make_batch, plan_source_fix

from contractgate import config
from contractgate.adapters.memory import MemoryLakehouse
from contractgate.adapters.sqlite_state import SqliteState
from contractgate.core.model import load_contract, load_groups, load_hold_default, load_reports
from contractgate.gate import Gate
from contractgate.service import Service

FIXTURES = Path(__file__).resolve().parent / "fixtures"
CONTRACT = FIXTURES / "contract_orders.yaml"
REPORTS = FIXTURES / "reports.yaml"
COLS = {
    "order_id": "BIGINT",
    "created_at": "TIMESTAMP",
    "price": "DOUBLE",
    "discount": "DOUBLE",
    "status": "VARCHAR",
    "customer_email": "VARCHAR",
}
T = "raw.orders"
SETTINGS = config.Settings(
    contract=CONTRACT, reports=REPORTS, table=T, state=Path(":memory:"), hold_max_batches=None
)


class _NguonGia:
    """Dong vai ung dung nguon + CDC tren kho bo nho: moi lo, moi lan sua la MOT snapshot."""

    lake: MemoryLakehouse

    def _reset_source(self) -> None:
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

    def _fix(self, order_ids, mode, params):
        """Doi nguon sua o nguon + CDC (cung plan_source_fix voi Postgres that): MOT snapshot."""
        cur = self.lake.tables[T].data[self.lake.latest(T)]
        updates, deletes = plan_source_fix(cur, self.truth, list(order_ids), mode, params)
        for i in deletes:
            self.truth.pop(i, None)
        return self.lake.commit(T, updates, deletes=deletes)


class MemSystem(_NguonGia):
    def __init__(self, publisher=None, groups: bool = True):
        """groups=False: bo khai bao nhom nhat quan (cau hinh P3a cua SPEC v2, muc 13.2)."""
        self.lake = MemoryLakehouse()
        self.state = SqliteState(":memory:")
        self.contract = load_contract(CONTRACT)
        self.reports = load_reports(REPORTS, base_dir=FIXTURES)
        self.groups = load_groups(REPORTS)
        if not groups:
            self.reports = [replace(r, group_id=None) for r in self.reports]
            self.groups = []
        self.gate = Gate(
            self.lake,
            self.state,
            self.contract,
            T,
            publisher=publisher,
            hold_max_default=load_hold_default(REPORTS),
        )
        self.lake.create_table(T, COLS)
        self._reset_source()

    def source_fix(self, order_ids, mode, params):
        return self._fix(order_ids, mode, params)

    def init(self, n=5):
        for _ in range(n):
            self.send("normal")
        return self.gate.initialize(self.reports, self.groups)


class MemService(_NguonGia, Service):
    """Service that (cung ma voi ban chay that) tren kho bo nho, cho TestClient. `send_batch`,
    `source_fix`, `reset` la ha tang test dong vai ben ngoai, khong phai ham cua ContractGate."""

    def __init__(self, table: bool = True):
        self.lake = MemoryLakehouse()
        if table:
            self.lake.create_table(T, COLS)
        self._reset_source()
        super().__init__(SETTINGS, adapter=self.lake, state=SqliteState(":memory:"))

    def send_batch(self, scenario="normal", ti_le_loi=1.0):
        sid = self.send(scenario, ti_le_loi)
        n = len(self.lake.changed_rows(T, self.lake.tables[T].snapshots[-2].id, sid))
        return {"scenario": scenario, "n_orders": n, "snapshot_id": sid}

    def source_fix(self, incident_id, mode):
        inc = self.state.get_incident(incident_id)
        params = {"drift_type": inc.drift_type.value, "columns": inc.columns, **inc.params}
        return self._fix(inc.row_keys, mode, params)

    def reset(self, n=5):
        """Nhu Reset cua demo: kho moi, n lo binh thuong, roi ContractGate khoi tao lai."""
        self.lake.drop_all()
        self.lake.create_table(T, COLS)
        self._reset_source()
        for _ in range(n):
            self.send("normal")
        return self.khoi_tao(lam_lai=True)


# Kho dap an dung lai giua cac lan goi cung tap don (giao dien goi /api/state lien tuc): dung kho moi
# moi lan lam test API cham gap vai lan. Khoa theo noi dung nen truth doi thi dung kho moi.
_TRUTH_LAKES: dict = {}


class MemTruth:
    """Dap an sach trong bo nho: chay SQL Trino bang DuckDB tren cac don sach cua MemSystem."""

    def __init__(self, sys: _NguonGia):
        self.sys = sys

    def run(self, sql, order_ids=None):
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
