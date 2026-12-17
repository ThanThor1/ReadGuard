"""M12 (SPEC §19.6): kịch bản 'X' trên đường DuckDB, chạy hai lần cùng seed: không thao tác, và có thao tác.

`base_new_value` (SF 0.01): từ lô 10 mọi 'R' mới bị ghi thành 'X', sự cố l_returnflag@10 mở tới lô sửa 20. Lần có
thao tác: người vận hành bấm "Xác nhận không phải lỗi" trong lúc lô 12 đang chạy (giữa nhận lô và quyết định), bấm
lại lần nữa sau lô 12, dịch vụ khởi động lại sau lô 14, rồi "Mở lại" sau lô 16.
"""

import pytest

from bench.config import config_reports
from bench.configs import base_new_value
from bench.overview import simulate_batch
from bench.sim import Simulation
from readguard.ops import actions as A
from readguard.overview import ReadGuard

LAST = 18
INC = "l_returnflag@10"
NOTE = "Giá trị 'X' được xác nhận hợp lệ từ lô 13. Kiểm tra SQL báo cáo có cần xử lý giá trị này không."


def _run(cfg, reports, store=None, path=None):
    out = {}
    with Simulation(cfg, 0, cache_dir=None) as sim:
        if store is not None:
            sim.gate = ReadGuard(sim.con, sim.detector, actions=store)
        for B in range(LAST + 1):
            st = simulate_batch(sim, B)
            if store is not None and B == 12:
                # Thao tác đến đúng lúc lô 12 đang được xử lý.
                A.request(store, INC, "accept", "Lan", "mã trả hàng mới của công ty")
            out[B] = sim.gate.decide(B, st, reports)
            if store is None:
                continue
            if B == 12:
                A.request(store, INC, "accept", "Lan", "bấm lại")  # bấm hai lần
            if B == 14:
                # Khởi động lại: cổng mới, nơi lưu mở lại từ file, cùng dữ liệu.
                sim.gate = ReadGuard(sim.con, sim.detector, actions=A.DuckActions(path))
                store = sim.gate.ops.store
            if B == 16:
                A.request(store, INC, "reopen", "Minh", "xác nhận nhầm")
    return out


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    cfg = base_new_value()
    cfg.sf, cfg.n_batches = 0.01, LAST
    reports = config_reports(cfg)
    path = tmp_path_factory.mktemp("m12") / "actions.duckdb"
    store = A.DuckActions(path)
    return _run(cfg, reports), _run(cfg, reports, store, path), A.DuckActions(path).read()


def _affected(dec):
    return {rid for rid, d in dec.items() if INC in d.incidents}


def test_truoc_hieu_luc_giong_het_khong_thao_tac(runs):
    """Lô 0–12 (gồm lô 12, lúc thao tác vừa được ghi): quyết định giống hệt lần không có thao tác."""
    base, ops, _ = runs
    for B in range(13):
        assert ops[B] == base[B], B


def test_tu_lo_13_bao_cao_ve_binh_thuong_kem_nhan(runs):
    base, ops, _ = runs
    for B in range(13, 17):
        hit = _affected(base[B])
        assert hit, f"lô {B}: lần không thao tác phải có báo cáo bị ảnh hưởng"
        assert any(base[B][r].mode != "full" for r in hit)
        for rid, d in ops[B].items():
            if rid in hit:
                assert (d.mode, d.read_batch, d.label, d.incidents) == ("full", B, NOTE, []), (
                    B,
                    rid,
                )
            else:
                assert d == base[B][rid]


def test_mo_lai_thi_quay_ve_hanh_vi_cu(runs):
    """Mở lại sau lô 16 → từ lô 17 quyết định như chưa từng xác nhận (sự cố vẫn mở tới lô sửa 20)."""
    base, ops, _ = runs
    for B in range(17, LAST + 1):
        assert _affected(base[B])
        assert ops[B] == base[B], B


def test_nhat_ky_du_va_khong_trung(runs):
    _, _, log = runs
    rows = sorted((r.action, r.effective_batch or -1, r.outcome or "") for r in log)
    assert rows == [
        ("accept", -1, ""),
        ("accept", 13, "applied"),
        ("reopen", -1, ""),
        ("reopen", 17, "applied"),
    ]
    applied = A.accepted_at(log, 13)[INC]
    assert applied.signature.values == ("X",) and applied.actor == "Lan"
