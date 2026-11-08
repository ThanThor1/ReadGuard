"""Vòng kiểm tự động thuộc dịch vụ, không thuộc trang web (SPEC mục 10): không dựng create_app vẫn tự
khởi tạo, tự kiểm và tự ghim. Gọi tick() thay cho chờ 5 giây."""

from memsys import COLS, MemService, T

from contractgate.service import AutoChecker


def _pinned(svc):
    return {p.report_id for p in svc.state.list_pins()}


def test_khong_web_van_tu_ghim():
    svc = MemService()
    svc.reset()
    svc.send_batch("unit_change")
    AutoChecker(svc, luon_kiem=True).tick()
    assert "doanh_thu_ngay" in _pinned(svc)


def test_tu_buoc_thi_vong_nen_khong_kiem():
    svc = MemService()
    svc.reset()
    svc.send_batch("unit_change")
    before = svc.state.get_checked_snapshot(T)
    AutoChecker(svc).tick()  # auto_check = 0 (mặc định): chỉ chạy khi bấm nút
    assert svc.state.get_checked_snapshot(T) == before and not _pinned(svc)
    svc.state.set_auto_check(T, True)
    AutoChecker(svc).tick()
    assert svc.state.get_checked_snapshot(T) != before and "doanh_thu_ngay" in _pinned(svc)


def test_chua_khoi_tao_thi_vong_nen_khoi_tao():
    svc = MemService(table=False)
    AutoChecker(svc, luon_kiem=True).tick()  # bảng chưa có: không lỗi, chưa có mốc
    assert svc.state.get_checked_snapshot(T) is None
    svc.lake.create_table(T, COLS)
    svc.send("normal")
    AutoChecker(svc, luon_kiem=True).tick()
    assert svc.state.get_checked_snapshot(T) is not None
