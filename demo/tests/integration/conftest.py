"""Test tích hợp toàn hệ thống (cần `cd demo && docker compose up -d`).

ContractGate chạy ngay trong tiến trình test (sổ sách riêng trong tmp_path) trên kho thật, cấu hình
demo/config; lô, đội nguồn và Reset do công cụ demo (cgdemo.dieu_khien) làm, như khi trình bày.
"""

from dataclasses import replace
from pathlib import Path

import pytest
from contractgate import config
from contractgate.adapters.sqlite_state import SqliteState
from contractgate.service import Service

from cgdemo import dieu_khien, truth

CONFIG = Path(__file__).resolve().parents[2] / "config"


class HeThong(Service):
    """Service của ContractGate + công cụ demo đóng vai bên ngoài. Chỉ tồn tại ở phía test: ContractGate
    không có hàm gửi lô, sửa nguồn hay reset."""

    def reset(self):
        return dieu_khien.reset_toan_bo(lambda: self.khoi_tao(lam_lai=True))

    def send_batch(self, scenario, wait=True, ti_le_loi=1.0):
        return dieu_khien.gui_lo(scenario, ti_le_loi, wait)

    def source_fix(self, incident_id, mode, wait=True):
        inc = self.state.get_incident(incident_id)
        params = {"drift_type": inc.drift_type.value, "columns": inc.columns, **inc.params}
        return dieu_khien.sua_nguon_dong(inc.row_keys, params, mode, wait)

    def wait_new_snapshot(self, before, timeout=40, must_contain=None):
        return dieu_khien.wait_new_snapshot(before, timeout, must_contain)

    def _reports_shown(self):
        reports = self.state.list_reports()
        shown = {
            r.report_id: (self.state.get_published(r.report_id) or {}).get("snapshot_id")
            for r in reports
        }
        return reports, shown

    def compare_reports(self):
        reports, shown = self._reports_shown()
        return truth.compare_reports(
            self.adapter, reports, shown, truth.PostgresTruth(), self.table
        )

    def baselines(self, inc):
        return truth.baselines(
            inc, self.adapter, truth.PostgresTruth(), self.table, self.state.list_reports()
        )


def make(tmp_path) -> HeThong:
    settings = config.Settings(
        contract=CONFIG / "contract_orders.yaml",
        reports=CONFIG / "reports.yaml",
        table=dieu_khien.TABLE,
        state=tmp_path / "cg_state.sqlite",
        hold_max_batches=None,
    )
    return HeThong(settings, state=SqliteState(settings.state))


@pytest.fixture
def svc_no_group(tmp_path):
    """Cấu hình không khai báo nhóm nhất quán (P3a của SPEC v2)."""
    s = make(tmp_path)
    s.reports = [replace(r, group_id=None) for r in s.reports]
    s.groups = []
    s.reset()
    return s


@pytest.fixture
def svc(tmp_path):
    s = make(tmp_path)
    s.reset()
    return s
