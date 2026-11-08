"""Hệ thống thu nhỏ trong bộ nhớ: MemoryLakehouse + SqliteState(:memory:) + Gate.

Cấu hình lấy từ fixtures/ (5 báo cáo mẫu), dữ liệu từ du_lieu.py: chỉ cần gói `contractgate`.
Gửi lô và đội nguồn sửa ở đây là hạ tầng TEST đóng vai bên ngoài; ContractGate không có các hàm đó.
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
    """Đóng vai ứng dụng nguồn + CDC trên kho bộ nhớ: mỗi lô, mỗi lần sửa là MỘT snapshot."""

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
        """Đội nguồn sửa ở nguồn + CDC (cùng plan_source_fix với Postgres thật): MỘT snapshot."""
        cur = self.lake.tables[T].data[self.lake.latest(T)]
        updates, deletes = plan_source_fix(cur, self.truth, list(order_ids), mode, params)
        for i in deletes:
            self.truth.pop(i, None)
        return self.lake.commit(T, updates, deletes=deletes)


class MemSystem(_NguonGia):
    def __init__(self, publisher=None, groups: bool = True):
        """groups=False: bỏ khai báo nhóm nhất quán (cấu hình P3a của SPEC v2, mục 13.2)."""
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
    """Service thật (cùng mã với bản chạy thật) trên kho bộ nhớ, cho TestClient. `send_batch`,
    `source_fix`, `reset` là hạ tầng test đóng vai bên ngoài, không phải hàm của ContractGate."""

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
        """Như Reset của demo: kho mới, n lô bình thường, rồi ContractGate khởi tạo lại."""
        self.lake.drop_all()
        self.lake.create_table(T, COLS)
        self._reset_source()
        for _ in range(n):
            self.send("normal")
        return self.khoi_tao(lam_lai=True)


# Kho đáp án dùng lại giữa các lần gọi cùng tập đơn (giao diện gọi /api/state liên tục): dựng kho mới
# mỗi lần làm test API chậm gấp vài lần. Khóa theo nội dung nên truth đổi thì dựng kho mới.
_TRUTH_LAKES: dict = {}


class MemTruth:
    """Đáp án sạch trong bộ nhớ: chạy SQL Trino bằng DuckDB trên các đơn sạch của MemSystem."""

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
