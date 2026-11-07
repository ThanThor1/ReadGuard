"""Kiểm thử bất biến M6 (SPEC §11.5).

Oracle hoàn hảo, hyp_set = default, tau = 0, batch_fp = batch_fn = 0, max_hold = None. v2 (C6): `wrong_unlabeled`
so với đáp án ở lô dữ liệu đang hiện, nên bất biến phải đúng ở cả `refresh_every = 1` và `3`.
"""

import pandas as pd
import pytest

from cg.bench.configs import base_new_value, base_unit
from cg.bench.replay import RunLog, replay_seed
from cg.bench.run import run_one

REFRESH = [1, 3]
COMBOS = [(0.0, r, 0.0, 0.0, "default", None) for r in REFRESH]


def _replay(cfg, tmp_path):
    cfg.sf, cfg.n_batches = 0.01, 40
    out = run_one(cfg, 0, tmp_path, cache_dir=None)
    log = RunLog(out)
    rows, trace = replay_seed(log, combos=COMBOS)
    df = pd.DataFrame(rows)
    df = df[df.strategy != "_run"]
    m = {
        r: df[df.refresh_every == r].pivot_table(index="metric", columns="strategy", values="value")
        for r in REFRESH
    }
    return m, trace, log


@pytest.fixture(scope="module")
def nv(tmp_path_factory):
    return _replay(base_new_value(), tmp_path_factory.mktemp("nv"))


@pytest.fixture(scope="module")
def unit(tmp_path_factory):
    return _replay(base_unit(), tmp_path_factory.mktemp("unit"))


@pytest.mark.parametrize("refresh", REFRESH)
@pytest.mark.parametrize("which", ["nv", "unit"])
def test_khong_so_sai_khong_nhan(which, refresh, request):
    m, _, _ = request.getfixturevalue(which)
    m = m[refresh]
    for s in (
        "cb_single",
        "cb_branch",
        "pin_only",
        "gate_drop",
        "gate_revert",
        "gate_revert_event",
    ):
        assert m.loc["wrong_unlabeled_all", s] == 0, s
    assert m.loc["wrong_unlabeled_all", "nothing"] > 0


@pytest.mark.parametrize("refresh", REFRESH)
@pytest.mark.parametrize("which", ["nv", "unit"])
def test_gate_revert_khong_tha_nham(which, refresh, request):
    m, _, _ = request.getfixturevalue(which)
    for s in ("gate_revert", "gate_revert_event"):
        assert m[refresh].loc["wrong_releases_all", s] == 0, s


@pytest.mark.parametrize("which", ["nv", "unit"])
def test_pass_khop_dap_an(which, request):
    _, trace, _ = request.getfixturevalue(which)
    p = trace[trace["mode"] == "pass"]
    assert (p["err"] <= 1e-9).all()


@pytest.mark.parametrize("refresh", REFRESH)
@pytest.mark.parametrize("which", ["nv", "unit"])
def test_gate_giu_oan_khong_hon_cb_branch(which, refresh, request):
    m, _, _ = request.getfixturevalue(which)
    m = m[refresh]
    for s in ("gate_revert", "gate_revert_event"):
        assert m.loc["unnecessary_holds_all", s] <= m.loc["unnecessary_holds_all", "cb_branch"], s


def test_line_count_orders_total_khong_bi_giu_khi_new_value(nv):
    _, trace, _ = nv
    t = trace[
        trace.strategy.isin(["cb_branch", "gate_revert", "gate_revert_event"])
        & trace.report_id.isin(["line_count", "orders_total"])
    ]
    assert set(t["mode"]) == {"full"}
