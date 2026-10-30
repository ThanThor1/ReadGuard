"""He thong nho trong bo nho cho test don vi cua demo (khong can Docker).

Service cua ContractGate tren MemoryLakehouse (contractgate dung nhu thu vien), lo tu bo sinh cua demo
(cgdemo.nguon), cau hinh demo/config. Gui lo, doi nguon sua o day dong vai ben ngoai, nhu trang Dieu khien.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from contractgate import config
from contractgate.adapters.memory import MemoryLakehouse
from contractgate.adapters.sqlite_state import SqliteState
from contractgate.service import Service

from cgdemo.nguon import FIRST_DAY, make_batch, plan_source_fix

CONFIG = Path(__file__).resolve().parents[1] / "config"
T = "raw.orders"
COLS = {
    "order_id": "BIGINT",
    "created_at": "TIMESTAMP",
    "price": "DOUBLE",
    "discount": "DOUBLE",
    "status": "VARCHAR",
    "customer_email": "VARCHAR",
}


class HeThongNho(Service):
    def __init__(self) -> None:
        self.lake = MemoryLakehouse()
        self.lake.create_table(T, COLS)
        self.batch_no, self.next_id, self.truth = 0, 1, {}
        settings = config.Settings(
            contract=CONFIG / "contract_orders.yaml",
            reports=CONFIG / "reports.yaml",
            table=T,
            state=Path(":memory:"),
            hold_max_batches=None,
        )
        super().__init__(settings, adapter=self.lake, state=SqliteState(":memory:"))

    def send_batch(self, scenario="normal", ti_le_loi=1.0) -> int:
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

    def source_fix(self, incident_id, mode) -> int:
        inc = self.state.get_incident(incident_id)
        params = {"drift_type": inc.drift_type.value, "columns": inc.columns, **inc.params}
        cur = self.lake.tables[T].data[self.lake.latest(T)]
        updates, deletes = plan_source_fix(cur, self.truth, inc.row_keys, mode, params)
        for i in deletes:
            self.truth.pop(i, None)
        return self.lake.commit(T, updates, deletes=deletes)

    def reset(self, n=5):
        for _ in range(n):
            self.send_batch("normal")
        return self.khoi_tao()


class MemTruth:
    """Dap an sach trong bo nho: chay SQL Trino bang DuckDB tren cac don sach cua HeThongNho."""

    def __init__(self, sys: HeThongNho) -> None:
        self.sys = sys

    def run(self, sql, order_ids=None):
        rows = list(self.sys.truth.values())
        if order_ids is not None:
            keep = set(order_ids)
            rows = [r for r in rows if r["order_id"] in keep]
        lake = MemoryLakehouse()
        lake.create_table("truth.orders", COLS)
        sid = lake.commit("truth.orders", rows)
        return lake.run_sql_at(sql, "truth.orders", sid)
