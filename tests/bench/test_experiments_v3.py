"""Thực nghiệm v3 (experiments/rgx3): cờ tắt trùng v2, đánh dấu bổ sung, mô hình bỏ sót M2, lùi theo d_r, nhóm."""

import sys
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "experiments"))

from rgx import methods as M  # noqa: E402
from rgx import metrics, record, scenario  # noqa: E402
from rgx.gen import ExpGenerator  # noqa: E402
from rgx3 import methods3, record3, reflag, scen3  # noqa: E402

from bench.run import simulate_batch  # noqa: E402
from bench.sim import Simulation  # noqa: E402
from readguard import schema as S  # noqa: E402

SEED = 1000
FAULTS = ["new_value", "unit"]


def small(loai, **kw):
    return replace(scen3.MAIN3[loai], sf=0.01, **kw)


def dump(con, table):
    return con.execute(f"SELECT * FROM {table} ORDER BY ALL").fetchall()


STATE = [S.REPLAY, S.LASTCLEAN, "dirty_cur_lineitem"]


@pytest.mark.parametrize("loai", FAULTS)
def test_tinh_lai_tu_nhat_ky_trung_voi_cap_nhat_tang_dan(loai):
    """`reflag.rebuild` cho mọi khóa đã có sự kiện, không đổi cờ nào, phải ra đúng trạng thái sản phẩm đang giữ."""
    sc = small(loai, recall=0.5)
    cfg = scenario.config(sc, SEED)
    S_, _, W = scenario.draw(sc, SEED)
    with Simulation(cfg, SEED) as sim:
        sim.gen = ExpGenerator(sim.con, cfg, SEED, sim.info, sc.q)
        for b in range(S_ + W + 2):
            simulate_batch(sim, b)
        before = {t: dump(sim.con, t) for t in STATE}
        keys = sim.con.execute(
            "SELECT DISTINCT l_orderkey, l_linenumber FROM dirty_lineitem_log "
            "WHERE _batch_id > 0 ORDER BY ALL"
        ).fetchall()
        events = reflag.key_events(sim.con, S_ + W + 1, keys)
        reflag.rebuild(sim.con, keys, events)
        for t in STATE:
            assert dump(sim.con, t) == before[t], t


def clean_view_per_batch(sc, flag: bool):
    cfg = scenario.config(sc, SEED)
    counts: dict[int, int] = {}
    views, residual = [], []
    with Simulation(cfg, SEED) as sim:
        sim.gen = ExpGenerator(sim.con, cfg, SEED, sim.info, sc.q)
        if flag:
            reflag.install(sim.con, sim.detector, counts)
        for b in range(cfg.n_batches + 1):
            st = simulate_batch(sim, b)
            views.append(dump(sim.con, "v_revert_event.lineitem"))
            residual.append(sum(x.residual_event for x in st.stats.values()))
    return views, residual, sum(counts.values())


@pytest.mark.parametrize("loai", FAULTS)
def test_m1_danh_dau_bo_sung_khoi_phuc_khung_nhin_sach(loai):
    """Dưới M1, đánh dấu bổ sung đưa phần dư về 0 và khung nhìn sạch về đúng như khi phát hiện 100%."""
    full, res_full, _ = clean_view_per_batch(small(loai), False)
    miss, res_miss, _ = clean_view_per_batch(small(loai, recall=0.5), False)
    fixed, res_fixed, n = clean_view_per_batch(small(loai, recall=0.5), True)
    assert max(res_full) == 0 and max(res_miss) > 0, "kịch bản kiểm tra phải có dòng bị sót"
    assert max(res_fixed) == 0 and n > 0
    # Lô mà bộ phát hiện sót TOÀN BỘ trước khi có sự cố mở thì chưa có sự cố để chạy luật.
    differ = [b for b, (x, y) in enumerate(zip(full, fixed, strict=True)) if x != y]
    assert differ == [], differ
    assert miss != full


def test_phat_hien_du_thi_a_khong_danh_dau_gi():
    _, _, n = clean_view_per_batch(small("unit"), True)
    assert n == 0


@pytest.mark.parametrize("loai", FAULTS)
def test_m2_giu_vi_tri_loi_va_luat_khong_thay(loai):
    base = record3.simulate(small(loai), SEED)
    m2 = record3.simulate(small(loai, miss_m2=0.5), SEED)
    m2a = record3.simulate(small(loai, miss_m2=0.5, reflag=True), SEED)
    assert m2.gen_counts["fault_updates"] == base.gen_counts["fault_updates"]
    assert 0 < m2.gen_counts["sneaky"] < m2.gen_counts["new_faults"]
    for run in (m2, m2a):
        assert all(s.residual_event == 0 for st in run.stats.values() for s in st.values())
    assert sum(x["n_reflag"] for x in m2a.batch_log) == 0
    # Cùng đáp án (luồng sạch không đổi), khác số trên dữ liệu bẩn.
    assert all(m2.res[k] == v for k, v in base.res.items() if k[2] == "truth")
    assert any(m2.res[k] != v for k, v in base.res.items() if k[2] == "full")


def test_co_tat_trung_v2():
    sc2 = replace(scenario.MAIN["unit"], sf=0.01)
    a = pd.DataFrame(M.pairs(record.simulate(sc2, SEED)))
    b = pd.DataFrame(methods3.pairs(record3.simulate(small("unit"), SEED), M.METHODS))
    assert small("unit").id == sc2.id
    cols = [c for c in a.columns if c != "proc_s"]
    pd.testing.assert_frame_equal(a[cols], b[cols])


@pytest.fixture(scope="module", params=["new_value", "unit", "null"])
def pairs3(request):
    run = record3.simulate(small(request.param), SEED)
    return run, pd.DataFrame(methods3.pairs(run))


def test_lui_theo_do_lech_chi_doi_cho_v2_tra_pin(pairs3):
    _, df = pairs3
    base = df[df.method == "rg"].set_index(["report_id", "batch"])
    for m in methods3.LAMBDAS:
        x = df[df.method == m].set_index(["report_id", "batch"]).loc[base.index]
        changed = x["mode"] != base["mode"]
        assert set(base["mode"][changed]) <= {"pin"} and set(x["mode"][changed]) <= {"warn_auto"}
        w = x[x["mode"] == "warn_auto"]
        assert (w.read_batch == w.index.get_level_values("batch")).all()
        assert (w.shown == w.current).all() and w.labeled.all()
    n = {m: (df[df.method == m]["mode"] == "warn_auto").sum() for m in methods3.LAMBDAS}
    assert n["rg_b_l1"] <= n["rg_b"] <= n["rg_b_l10"]


def test_nhom_dung_chung_mot_phien_ban(pairs3):
    run, df = pairs3
    x = df[df.method == methods3.GROUP_METHOD]
    for members in methods3.groups_of().values():
        for _, g in x[x.report_id.isin(members)].groupby("batch"):
            synced = g["mode"].isin(["pin", "clean"])
            if synced.any():
                assert synced.all() and g["mode"].nunique() == 1 and g.read_batch.nunique() == 1
    others = ~x.report_id.isin([m for ms in methods3.groups_of().values() for m in ms])
    base = df[df.method == "rg"]
    assert list(x[others].shown) == list(
        base[~base.report_id.isin([m for ms in methods3.groups_of().values() for m in ms])].shown
    )
    assert len(metrics.consistency(x)) > 0
