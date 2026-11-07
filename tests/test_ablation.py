"""Ablation 2×2 (DECISIONS.md): lin_clean, hyp_pin, và lưới tau Pareto."""

import itertools

import pandas as pd
import pytest

from cg.bench.configs import base_new_value, base_unit
from cg.bench.replay import (
    BATCH_FN,
    BATCH_FP,
    DEFAULT_COMBO,
    HYP_SETS,
    MAX_HOLD,
    REFRESH,
    TAUS,
    TAUS_PARETO,
    RunLog,
    all_combos,
    replay_seed,
)
from cg.bench.run import run_one

COMBO = (0.01, 1, 0.0, 0.0, "default", None)
KEY = ["report_id", "batch"]


def _run(cfg, tmp_path):
    cfg.sf, cfg.n_batches = 0.01, 40
    log = RunLog(run_one(cfg, 0, tmp_path, cache_dir=None))
    rows, trace = replay_seed(log, combos=[COMBO], trace=COMBO)
    return pd.DataFrame(rows), trace.set_index(["strategy", *KEY])


@pytest.fixture(scope="module", params=["new_value", "unit"])
def run(request, tmp_path_factory):
    cfg = base_new_value() if request.param == "new_value" else base_unit()
    return _run(cfg, tmp_path_factory.mktemp(request.param))


def _s(trace, strat):
    return trace.loc[strat]


def test_lin_clean_giu_dung_nhanh_cua_pin_only(run):
    _, tr = run
    lc, po, ge = _s(tr, "lin_clean"), _s(tr, "pin_only"), _s(tr, "gate_revert_event")
    # Cùng lineage: lin_clean giữ đúng những cặp pin_only giữ, chỉ khác cách giữ.
    assert ((lc["mode"] == "full") == (po["mode"] == "full")).all()
    assert set(lc["mode"]) <= {"full", "clean", "pin"}
    # Ở cặp gate_revert_event chọn clean, lin_clean cũng clean, cùng số hiển thị.
    c = ge["mode"] == "clean"
    assert (lc[c]["mode"] == "clean").all()
    assert (lc[c].err == ge[c].err).all()
    # Ở cặp lin_clean pin, số hiển thị giống pin_only.
    p = lc["mode"] == "pin"
    assert (lc[p].err == po[p].err).all() and (lc[p].read_batch == po[p].read_batch).all()


def test_hyp_pin_thay_clean_bang_pin(run):
    _, tr = run
    hp, po, ge = _s(tr, "hyp_pin"), _s(tr, "pin_only"), _s(tr, "gate_revert_event")
    assert "clean" not in set(hp["mode"])
    held = ge["mode"].isin(["clean", "pin"])
    assert held.any()
    assert (hp[held]["mode"] == "pin").all()
    assert (hp[held].err == po[held].err).all()
    same = ~held
    assert (hp[same]["mode"] == ge[same]["mode"]).all() and (hp[same].err == ge[same].err).all()


def test_tau_001_co_pass(tmp_path):
    """new_value, tau = 0.01: phép thử giả thuyết có tác dụng (có pass), nên hai cột ablation khác nhau. (Với unit
    × 1000 không báo cáo nào pass ở tau = 0.01, nên không kiểm ở đó.)"""
    _, tr = _run(base_new_value(), tmp_path)
    assert (_s(tr, "hyp_pin")["mode"] == "pass").any()
    assert (_s(tr, "hyp_pin")["mode"] != _s(tr, "pin_only")["mode"]).any()


def test_bat_bien_wrong_unlabeled_cho_ablation(tmp_path):
    cfg = base_unit()
    cfg.sf, cfg.n_batches = 0.01, 40
    log = RunLog(run_one(cfg, 0, tmp_path, cache_dir=None))
    rows, _ = replay_seed(log, combos=[DEFAULT_COMBO], trace=False)
    df = pd.DataFrame(rows)
    for s in ("lin_clean", "hyp_pin"):
        v = df[(df.strategy == s) & (df.metric == "wrong_unlabeled_all")].value
        assert len(v) == 1 and v.iloc[0] == 0


def test_luoi_tau_pareto():
    combos = all_combos()
    grid = list(itertools.product(TAUS, REFRESH, BATCH_FP, BATCH_FN, HYP_SETS, MAX_HOLD))
    assert combos[: len(grid)] == grid  # lưới cũ giữ nguyên thứ tự
    extra = combos[len(grid):]
    assert sorted(c[0] for c in extra) == sorted(set(TAUS_PARETO) - set(TAUS))
    assert all(c[1:] == DEFAULT_COMBO[1:] for c in extra)
    assert len(set(combos)) == len(combos)
