"""He thong thu nho trong bo nho: MemoryLakehouse + SqliteState(:memory:) + Gate."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from contractgate.adapters.memory import MemoryLakehouse
from contractgate.adapters.sqlite_state import SqliteState
from contractgate.core.model import load_contract, load_reports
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
    def __init__(self, publisher=None):
        self.lake = MemoryLakehouse()
        self.state = SqliteState(":memory:")
        self.contract = load_contract(ROOT / "config" / "contract_orders.yaml")
        self.reports = load_reports(ROOT / "config" / "reports.yaml")
        self.gate = Gate(self.lake, self.state, self.contract, T, publisher=publisher)
        self.lake.create_table(T, COLS)
        self.batch_no = 0
        self.next_id = 1
        self.truth: dict[int, dict] = {}

    def send(self, scenario="normal"):
        src, clean = make_batch(
            self.next_id,
            FIRST_DAY + timedelta(days=self.batch_no),
            scenario,
            batch_no=self.batch_no,
        )
        self.batch_no += 1
        self.next_id += len(src)
        for r in clean:
            self.truth[r["order_id"]] = r
        return self.lake.commit(T, src)

    def init(self, n=5):
        for _ in range(n):
            self.send("normal")
        return self.gate.initialize(self.reports)
