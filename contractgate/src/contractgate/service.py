"""Lắp ráp ContractGate: adapter kho + sổ sách SQLite + vòng kiểm + xuất báo cáo.

Khởi tạo (SPEC 3.3 mục 10) chỉ học từ dữ liệu đang có trong bảng; không xóa, không ghi dữ liệu nguồn.
"""

from __future__ import annotations

import logging
import threading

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
        # reports.yaml là nguồn gốc của báo cáo và nhóm: đồng bộ mỗi lần khởi động, để sổ sách tạo từ
        # bản trước (chưa có group_id) cũng có nhóm nhất quán mà không cần khởi tạo lại.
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
        """allowed hiệu lực = allowed của contract + giá trị đã được Thả (lưu trong profile)."""
        spec = self.contract.columns[column]
        prof = self.state.get_profiles().get(column)
        return sorted(set(spec.allowed) | set(prof.categories if prof else []))

    def _publish(self) -> None:
        if self.publisher is not None:
            self.publisher()

    def snapshot_ids(self) -> list[int]:
        return [s.id for s in self.adapter.list_snapshots(self.table)]

    # ---- khởi tạo (SPEC 3.3 mục 10) -----------------------------------------------------------
    def khoi_tao(self, lam_lai: bool = False) -> int | None:
        """Học profile từ dữ liệu đang có, đặt mốc bằng snapshot mới nhất, chạy B9. Trả về mốc.

        Đã có mốc và không `lam_lai`: giữ nguyên (mốc lệch Iceberg thì nhật ký B1 báo, người vận hành
        quyết định khởi tạo lại). Bảng chưa có snapshot: trả None, không làm gì. `lam_lai` chỉ xóa sổ
        sách và tag giữ snapshot của chính ContractGate; dữ liệu trong kho không bị động tới.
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
        """Tag giữ snapshot ContractGate đã gắn (B6): sổ sách sắp xóa thì không còn ghim nào cần chúng."""
        listed = getattr(self.adapter, "protected_snapshots", None)
        release = getattr(self.adapter, "release_snapshot", None)
        if listed is None or release is None:
            return
        try:
            for sid in listed(self.table):
                release(self.table, sid)
        except Exception as e:  # noqa: BLE001 - tag là phòng hờ, không chặn khởi tạo
            log.warning("Không gỡ được tag giữ snapshot: %s", e)


AUTO_INTERVAL = 5.0


class AutoChecker(threading.Thread):
    """Vòng nền mỗi 5 giây (mục 10): chưa khởi tạo thì thử khởi tạo (bảng có thể xuất hiện sau khi
    dịch vụ chạy); đã khởi tạo và auto_check = 1 thì gọi check_once().

    Thuộc dịch vụ chứ không thuộc trang web: chạy không có web (`run.py --khong-web`) vẫn tự kiểm và tự
    ghim. `luon_kiem=True` bỏ qua cờ auto_check, vì không có web thì không có nút Từng bước/Tự động nào
    để bật, và không ghi gì vào sổ sách để lần sau chạy có web vẫn giữ đúng chế độ người vận hành chọn.
    """

    def __init__(self, svc: Service, luon_kiem: bool = False) -> None:
        super().__init__(daemon=True, name="auto-check")
        self.svc = svc
        self.luon_kiem = luon_kiem
        self.stop = threading.Event()

    def run(self) -> None:
        while not self.stop.wait(AUTO_INTERVAL):
            self.tick()

    def tick(self) -> None:
        """Một lượt của vòng nền; tách riêng để test gọi được mà không phải chờ 5 giây."""
        svc = self.svc
        try:
            if svc.state.get_checked_snapshot(svc.table) is None:
                svc.khoi_tao()
            elif self.luon_kiem or svc.state.get_auto_check(svc.table):
                svc.gate.check_once()
        except Exception:
            log.exception("Vòng kiểm tự động lỗi")
