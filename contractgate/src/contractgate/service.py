"""Lap rap ContractGate: adapter kho + so sach SQLite + vong kiem + xuat bao cao.

Khoi tao (SPEC 3.3 muc 10) chi hoc tu du lieu dang co trong bang; khong xoa, khong ghi du lieu nguon.
"""

from __future__ import annotations

import logging

from contractgate import config, publish
from contractgate.adapters.sqlite_state import SqliteState
from contractgate.core.model import load_contract, load_groups, load_hold_default, load_reports
from contractgate.core.ports import LakehouseAdapter, StateStore
from contractgate.gate import GATE_LOCK, Gate
from contractgate.review import Reviewer

log = logging.getLogger("contractgate.service")


class Service:
    def __init__(
        self,
        settings: config.Settings | None = None,
        adapter: LakehouseAdapter | None = None,
        state: StateStore | None = None,
    ):
        s = settings or config.from_env()
        self.settings = s
        if adapter is None:
            from contractgate.adapters.iceberg_trino import IcebergTrinoAdapter

            adapter = IcebergTrinoAdapter()
        self.adapter = adapter
        self.state = state if state is not None else SqliteState(s.state)
        self.contract = load_contract(s.contract)
        self.reports = load_reports(s.reports, base_dir=s.reports.parent)
        self.groups = load_groups(s.reports)
        # reports.yaml la nguon goc cua bao cao va nhom: dong bo moi lan khoi dong, de so sach tao tu
        # ban truoc (chua co group_id) cung co nhom nhat quan ma khong can khoi tao lai.
        for r in self.reports:
            self.state.upsert_report(r)
        for g in self.groups:
            self.state.upsert_group(g)
        self.table = s.table
        self.hold_max = (
            s.hold_max_batches if s.hold_max_batches is not None else load_hold_default(s.reports)
        )
        self.publisher = lambda: publish.refresh_all(
            self.adapter, self.state, self.table, hold_default=self.hold_max
        )
        self.gate = Gate(
            self.adapter,
            self.state,
            self.contract,
            self.table,
            publisher=self._publish,
            hold_max_default=self.hold_max,
        )
        self.reviewer = Reviewer(self.gate, self.allowed_values)

    def allowed_values(self, column: str) -> list[str]:
        """allowed hieu luc = allowed cua contract + gia tri da duoc Tha (luu trong profile)."""
        spec = self.contract.columns[column]
        prof = self.state.get_profiles().get(column)
        return sorted(set(spec.allowed) | set(prof.categories if prof else []))

    def _publish(self) -> None:
        if self.publisher is not None:
            self.publisher()

    def snapshot_ids(self) -> list[int]:
        return [s.id for s in self.adapter.list_snapshots(self.table)]

    # ---- khoi tao (SPEC 3.3 muc 10) -----------------------------------------------------------
    def khoi_tao(self, lam_lai: bool = False) -> int | None:
        """Hoc profile tu du lieu dang co, dat moc bang snapshot moi nhat, chay B9. Tra ve moc.

        Da co moc va khong `lam_lai`: giu nguyen (moc lech Iceberg thi nhat ky B1 bao, nguoi van hanh
        quyet dinh khoi tao lai). Bang chua co snapshot: tra None, khong lam gi. `lam_lai` chi xoa so
        sach va tag giu snapshot cua chinh ContractGate; du lieu trong kho khong bi dong toi.
        """
        with GATE_LOCK:
            checked = self.state.get_checked_snapshot(self.table)
            if checked is not None and not lam_lai:
                return checked
            if not self.adapter.list_snapshots(self.table):
                return None
            if lam_lai:
                auto = self.state.get_auto_check(self.table)
                self._release_tags()
                self.state.reset()
                self.gate.clear_cache()
                for r in self.reports:
                    self.state.upsert_report(r)
                for g in self.groups:
                    self.state.upsert_group(g)
                self.state.set_auto_check(self.table, auto)
                self.state.log_event(
                    "KHOI_TAO", "Khởi tạo lại: xóa sổ sách của ContractGate, dữ liệu kho giữ nguyên"
                )
            latest = self.gate.initialize(self.reports, self.groups)
            self._publish()
            return latest

    def _release_tags(self) -> None:
        """Tag giu snapshot ContractGate da gan (B6): so sach sap xoa thi khong con ghim nao can chung."""
        listed = getattr(self.adapter, "protected_snapshots", None)
        release = getattr(self.adapter, "release_snapshot", None)
        if listed is None or release is None:
            return
        try:
            for sid in listed(self.table):
                release(self.table, sid)
        except Exception as e:  # noqa: BLE001 - tag la phong ho, khong chan khoi tao
            log.warning("Không gỡ được tag giữ snapshot: %s", e)
