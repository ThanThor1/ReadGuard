"""Kiểm thử bất biến M6 (SPEC §11.5).

Oracle hoàn hảo, hyp_set = default, tau = 0, batch_fp = batch_fn = 0, refresh_every = 1 (làm mới thưa thì số
"full" của lần trước lệch đáp án hiện tại mà không có nhãn, nên bất biến chỉ có nghĩa khi làm mới mỗi lô; xem
DECISIONS.md).
"""

import pandas as pd
import pytest

from cg.bench.configs import base_new_value, base_unit
from cg.bench.replay import RunLog, replay_seed
from cg.bench.run import run_one

DEFAULT = [(0.0, 1, 0.0, 0.0, "default")]


def _replay(cfg, tmp_path):
    cfg.sf, cfg.n_batches = 0.01, 40
    out = run_one(cfg, 0, tmp_path)
    log = RunLog(out)
    rows, trace = replay_seed(log, combos=DEFAULT)
    df = pd.DataFrame(rows)
    m = df[df.strategy != "_run"].pivot_table(index="metric", columns="strategy", values="value")
    return m, trace, log


@pytest.fixture(scope="module")
def nv(tmp_path_factory):
    return _replay(base_new_value(), tmp_path_factory.mktemp("nv"))


@pytest.fixture(scope="module")
def unit(tmp_path_factory):
    return _replay(base_unit(), tmp_path_factory.mktemp("unit"))


@pytest.mark.parametrize("which", ["nv", "unit"])
def test_khong_so_sai_khong_nhan(which, request):
    m, _, _ = request.getfixturevalue(which)
    for s in ("cb_single", "cb_branch", "pin_only", "gate_drop", "gate_revert"):
        assert m.loc["wrong_unlabeled_all", s] == 0, s
    assert m.loc["wrong_unlabeled_all", "nothing"] > 0


@pytest.mark.parametrize("which", ["nv", "unit"])
def test_gate_revert_khong_tha_nham(which, request):
    m, _, _ = request.getfixturevalue(which)
    assert m.loc["wrong_releases_all", "gate_revert"] == 0


@pytest.mark.parametrize("which", ["nv", "unit"])
def test_pass_khop_dap_an(which, request):
    _, trace, _ = request.getfixturevalue(which)
    p = trace[trace["mode"] == "pass"]
    assert (p["err"] <= 1e-9).all()


@pytest.mark.parametrize("which", ["nv", "unit"])
def test_gate_giu_oan_khong_hon_cb_branch(which, request):
    m, _, _ = request.getfixturevalue(which)
    assert (
        m.loc["unnecessary_holds_all", "gate_revert"] <= m.loc["unnecessary_holds_all", "cb_branch"]
    )


def test_line_count_orders_total_khong_bi_giu_khi_new_value(nv):
    _, trace, _ = nv
    t = trace[
        trace.strategy.isin(["cb_branch", "gate_revert"])
        & trace.report_id.isin(["line_count", "orders_total"])
    ]
    assert set(t["mode"]) == {"full"}
