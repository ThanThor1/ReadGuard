"""Thực nghiệm bản 2 (experiments/rgx): bộ đánh giá khớp sản phẩm, bộ sinh lỗi, khung nhìn theo ô, thống kê."""

import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "experiments"))

from rgx import methods as M  # noqa: E402
from rgx import metrics, record, scenario, stats  # noqa: E402
from rgx.gen import ExpGenerator  # noqa: E402

from bench.config import config_reports  # noqa: E402
from bench.run import simulate_batch  # noqa: E402
from bench.sim import Simulation  # noqa: E402
from readguard.state.views import create_variant  # noqa: E402

LOAI = ["new_value", "unit", "null"]


def small(loai, **kw):
    return replace(scenario.MAIN[loai], sf=0.01, **kw)


@pytest.fixture(scope="module", params=LOAI)
def run(request):
    return record.simulate(small(request.param), 1000)


def test_readguard_khop_quyet_dinh_cua_san_pham(run):
    """Bộ đánh giá offline phải chọn đúng chế độ và lô như `ReadGuard.decide` chạy trực tiếp, ở mọi lô."""
    shown = M.play(run, "rg")
    cfg = scenario.config(run.scen, run.seed)
    reports = [replace(r, threshold=0.01) for r in config_reports(cfg)]
    with Simulation(cfg, run.seed) as sim:
        sim.gen = ExpGenerator(sim.con, cfg, run.seed, sim.info, run.scen.q)
        for b in range(run.n + 1):
            st = simulate_batch(sim, b)
            if b < run.first:
                continue
            for rid, d in sim.gate.decide(b, st, reports).items():
                s = shown[(rid, b)]
                assert (s.mode, s.read_batch) == (d.mode, d.read_batch), (rid, b)


def test_full_va_dap_an_trung_nhau_truoc_loi_va_oracle_la_can_tren(run):
    df = __import__("pandas").DataFrame(M.pairs(run))
    wide = df.pivot_table(index=["report_id", "batch"], columns="method", values="dev")
    for m in ("warn", "rg"):  # ReadGuard cũng chỉ chọn trong {hiện tại, CLEAN, PIN}
        assert (wide["oracle_pick"] <= wide[m] + 1e-9).all()
    # Báo cáo nhãn (a) không đọc cột lỗi: ReadGuard để full, không nhãn.
    a = df[(df.method == "rg") & (df.grp == "a")]
    assert (a["mode"] == "full").all() and not a.labeled.any()
    # noCLEAN không bao giờ clean; baseline cảnh báo hiện đúng số hiện tại.
    assert not (df[df.method == "rg_noclean"]["mode"] == "clean").any()
    w = df[df.method == "warn"]
    assert (w.shown == w.current).all()


def test_rang_buoc_doi_chieu_dung_tren_dap_an(run):
    df = __import__("pandas").DataFrame(M.pairs(run, ["warn"]))
    c = metrics.consistency(df, column="truth")
    assert len(c) and not c.violated.any()


def test_q_quyet_dinh_thay_doi_hop_le_di_kem():
    for q, expect in ((0.0, 0.0), (1.0, 1.0)):
        r = record.simulate(small("new_value", q=q), 1000, reports=[])
        n = r.gen_counts["fault_updates"]
        assert n > 0 and r.gen_counts["fault_updates_companion"] == expect * n


def test_khung_nhin_theo_o_giu_dong_va_chi_doi_cot_nghi_loi():
    cfg = scenario.config(small("unit"), 1000)
    with Simulation(cfg, 1000) as sim:
        sim.gen = ExpGenerator(sim.con, cfg, 1000, sim.info, 1.0)
        create_variant(sim.con, "v_cell", {"lineitem": record.cell_select()})
        for b in range(cfg.drift.start_batch + 2):
            simulate_batch(sim, b)
        one = lambda s: sim.con.execute(s).fetchone()[0]  # noqa: E731
        n = one("SELECT COUNT(*) FROM v_full.lineitem")
        assert one("SELECT COUNT(*) FROM v_cell.lineitem") == n
        assert one("SELECT COUNT(*) FROM v_drop.lineitem") < n
        diff = one(
            "SELECT COUNT(*) FROM v_cell.lineitem c JOIN v_full.lineitem f USING (l_orderkey, l_linenumber) "
            "WHERE c.l_linestatus <> f.l_linestatus OR c.l_quantity <> f.l_quantity"
        )
        assert diff == 0


def test_loi_null_cham_ca_su_kien_sua():
    cfg = scenario.config(small("null", p=1.0), 1000)
    with Simulation(cfg, 1000) as sim:
        sim.gen = ExpGenerator(sim.con, cfg, 1000, sim.info, 0.0)
        s = cfg.drift.start_batch
        for b in range(s + 1):
            simulate_batch(sim, b)
        n = sim.con.execute(
            "SELECT COUNT(*) FROM dirty_lineitem_log WHERE _batch_id = ? AND _op = 'u' AND l_discount IS NULL",
            [s],
        ).fetchone()[0]
        assert n > 0


def test_seed_rut_can_bang_va_tat_dinh():
    got = [scenario.draw(scenario.BASE, s) for s in range(30)]
    assert got == [scenario.draw(scenario.BASE, s) for s in range(30)]
    assert sorted(d for _, d, _ in got) == [3] * 10 + [5] * 10 + [8] * 10
    assert all(5 <= s <= 15 and d == w for s, d, w in got)


def test_wilcoxon_va_holm():
    scipy = pytest.importorskip("scipy.stats")
    rng = np.random.Generator(np.random.PCG64(1))
    for _ in range(20):
        d = rng.normal(0.3, 1, size=25)
        assert stats.wilcoxon_exact(d) == pytest.approx(scipy.wilcoxon(d, method="exact").pvalue)
    assert stats.wilcoxon_exact([0, 0, 0]) == 1.0
    assert stats.wilcoxon_exact([1.0] * 30) == pytest.approx(2 * 0.5**30)
    assert stats.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    m, lo, hi = stats.mean_ci([1.0, 1.0, np.nan])
    assert (m, lo, hi) == (1.0, 1.0, 1.0)
