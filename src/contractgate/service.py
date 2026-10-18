"""Lap rap he thong that: adapter Iceberg/Trino + so sach SQLite + vong kiem (+ xuat bao cao)."""

from __future__ import annotations

import os
import time
from pathlib import Path

from contractgate import publish, truth
from contractgate.adapters import pipeline_ctl
from contractgate.adapters.iceberg_trino import IcebergTrinoAdapter
from contractgate.adapters.sqlite_state import SqliteState
from contractgate.core.model import load_contract, load_groups, load_hold_default, load_reports
from contractgate.gate import GATE_LOCK, TABLE, Gate
from contractgate.review import Reviewer

ROOT = Path(__file__).resolve().parents[2]
STATE_PATH = Path(os.environ.get("CG_STATE", ROOT / "data" / "cg_state.sqlite"))
CONTRACT_PATH = ROOT / "config" / "contract_orders.yaml"
REPORTS_PATH = ROOT / "config" / "reports.yaml"
INIT_BATCHES = 5


def hold_default() -> float:
    """N mac dinh (muc 11.1): bien moi truong CG_HOLD_MAX_BATCHES (.env, muc 14.1) neu co, khong thi
    `defaults.hold_max_batches` cua reports.yaml. 'inf' = giu toi khi co nguoi xu ly."""
    v = os.environ.get("CG_HOLD_MAX_BATCHES", "").strip()
    return float(v) if v else load_hold_default(REPORTS_PATH)


class Service:
    def __init__(
        self, state_path: str | Path = STATE_PATH, adapter: IcebergTrinoAdapter | None = None
    ):
        self.adapter = adapter or IcebergTrinoAdapter()
        self.state = SqliteState(state_path)
        self.contract = load_contract(CONTRACT_PATH)
        self.reports = load_reports(REPORTS_PATH)
        self.groups = load_groups(REPORTS_PATH)
        # config/reports.yaml la nguon goc cua bao cao va nhom: dong bo moi lan khoi dong, de so sach
        # tao tu ban truoc (chua co group_id) cung co nhom nhat quan ma khong can reset.
        for r in self.reports:
            self.state.upsert_report(r)
        for g in self.groups:
            self.state.upsert_group(g)
        self.table = TABLE
        self.publisher = lambda: publish.refresh_all(
            self.adapter, self.state, self.table, hold_default=hold_default()
        )
        self.gate = Gate(
            self.adapter,
            self.state,
            self.contract,
            TABLE,
            publisher=self._publish,
            hold_max_default=hold_default(),
        )
        self.truth = truth.PostgresTruth()
        self._baseline_cache: dict[int, dict] = {}
        self.reviewer = Reviewer(self.gate, self.allowed_values)

    # ---- dap an that (chi de chung minh, muc 12) --------------------------------------------
    def compare_reports(self) -> dict:
        return truth.compare_reports(self.adapter, self.state, self.truth, self.table)

    def baselines(self, inc) -> dict:
        key = inc.incident_id
        if key not in self._baseline_cache:
            self._baseline_cache[key] = truth.baselines(
                inc, self.adapter, self.truth, self.table, self.state.list_reports()
            )
        return self._baseline_cache[key]

    def allowed_values(self, column: str) -> list[str]:
        """allowed hieu luc = allowed cua contract + gia tri da duoc Tha (luu trong profile)."""
        spec = self.contract.columns[column]
        prof = self.state.get_profiles().get(column)
        return sorted(set(spec.allowed) | set(prof.categories if prof else []))

    def _publish(self) -> None:
        if self.publisher is not None:
            self.publisher()

    # ---- pipeline ----------------------------------------------------------------------------
    def pipeline_status(self) -> dict:
        return pipeline_ctl.cdc_status()

    def snapshot_ids(self) -> list[int]:
        return [s.id for s in self.adapter.list_snapshots(self.table)]

    def wait_new_snapshot(self, before: list[int], timeout: float = 30, must_contain=None) -> int:
        """Cho CDC tao snapshot moi (sau `before`). must_contain: ham kiem tra snapshot moi."""
        end = time.time() + timeout
        while time.time() < end:
            ids = self.snapshot_ids()
            fresh = [i for i in ids if i not in before]
            if fresh and must_contain is None:
                return fresh[-1]
            for sid in fresh:
                if must_contain is not None and must_contain(sid):
                    return sid
            time.sleep(0.5)
        raise TimeoutError(f"Hết {timeout:.0f} giây mà CDC chưa tạo snapshot mới cho {self.table}")

    def send_batch(self, scenario: str, wait: bool = True, ti_le_loi: float = 1.0) -> dict:
        before = self.snapshot_ids()
        info = pipeline_ctl.send_batch(scenario, ti_le_loi)
        if wait:
            info["snapshot_id"] = self.wait_new_snapshot(before)
        return info

    def source_fix(self, incident_id: int, mode: str, wait: bool = True) -> dict:
        """Nut mo phong doi nguon (SPEC 3.2 muc 14): doc row_keys cua ho so roi goi bo sinh sua o
        Postgres nguon. Khong di qua review.py; ContractGate chi biet ket qua qua CDC va B8."""
        inc = self.state.get_incident(incident_id)
        if inc is None:
            raise KeyError(incident_id)
        params = {"drift_type": inc.drift_type.value, "columns": inc.columns, **inc.params}
        before = self.snapshot_ids()
        info = pipeline_ctl.apply_source_fix(inc.row_keys, mode, params)
        self.state.log_event(
            "PIPELINE",
            f"Mô phỏng đội nguồn (ngoài ContractGate), hồ sơ #{incident_id}: {info['message']}",
        )
        if wait and (info["n_updated"] or info["n_deleted"]):
            info["snapshot_id"] = self.wait_new_snapshot(before)
        return info

    # ---- reset -------------------------------------------------------------------------------
    def reset(self, n_batches: int = INIT_BATCHES) -> int:
        """Xoa Postgres, truth, bang Iceberg, so sach; gui 5 lo normal; hoc profile; dat moc; B9."""
        with GATE_LOCK:
            auto = self.state.get_auto_check(self.table)
            pipeline_ctl.reset_pipeline()
            self.adapter.drop_report_tables()
            self.state.reset()
            self._baseline_cache.clear()
            self.state.set_auto_check(self.table, auto)
            self.state.log_event("RESET", "Đã xóa dữ liệu nguồn, truth, bảng Iceberg và sổ sách")
            for _ in range(n_batches):
                self.send_batch("normal")
            latest = self.gate.initialize(self.reports, self.groups)
            self._publish()
            return latest
