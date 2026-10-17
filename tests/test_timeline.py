"""Test bat buoc cua thi nghiem dong thoi gian (SPEC v2 muc 13.2): doi don vi tren nam bao cao mau,
mot su kien, M = 4. Dung adapter DuckDB trong bo nho, khong can Docker."""

import pytest
from memsys import MemSystem

from contractgate.bench.timeline import (
    Config,
    Simulator,
    mean_ci,
    plan_events,
    sample_reports,
    sign_test_p,
)

CFG = Config(
    name="test",
    dataset="orders",
    n_lots=30,
    n_events=1,
    m=4,
    valid_rate=0.0,
    p_fp=0.0,
    kinds=("unit_change",),
    max_m=4,
)


@pytest.fixture(scope="module")
def result():
    reports = sample_reports(MemSystem().reports)
    return Simulator("orders", CFG.n_lots, 42, CFG).run(CFG, reports), reports


def w(res, p):
    return res.metrics[p]["W@0.001"]


def s(res, p):
    return res.metrics[p]["S@0.001"]


def test_p0_exposes_p1_holds_everything(result):
    res, _ = result
    assert w(res, "P0") > 0
    assert w(res, "P1") == 0 and s(res, "P1") > 0


def test_p3_no_exposure_for_hold_reports_and_less_s_than_p1(result):
    res, reports = result
    # W cua P3 bang 0: bao cao hold bi giu, bao cao warn hien so moi KEM CO (khong tinh vao W).
    assert w(res, "P3") == 0
    assert any(r.policy == "warn" for r in reports) and res.metrics["P3"]["co"] > 0
    assert s(res, "P3") < s(res, "P1")


def test_group_lag_zero_with_groups(result):
    res, _ = result
    assert res.metrics["P3"]["lech_nhom"] == 0
    assert res.metrics["P3a"]["lech_nhom"] > 0


def test_rules_safety_and_detection(result):
    res, _ = result
    assert res.detected_events == res.events == 1
    assert res.metrics["P3"]["vi_pham_an_toan"] == 0


def test_lineage_variant_holds_more_than_rules(result):
    res, _ = result
    # P3b giu them ti_le_khuyen_mai (dung price nhung khong sai): S(P3b) > S(P3).
    assert s(res, "P3b") > s(res, "P3")


def test_plan_is_paired_across_m_and_pfp():
    a = plan_events(Config(m=1), 7)
    b = plan_events(Config(m=15, p_fp=0.5), 7)
    assert [e.start for e in a[0]] == [e.start for e in b[0]]
    assert a[1] == b[1] and a[2] == b[2]
    assert [e.fix - e.start for e in a[0]] == [1] * len(a[0])


def test_stats_helpers():
    mu, lo, hi = mean_ci([1, 2, 3, 4, 5])
    assert mu == 3 and lo < 3 < hi
    assert sign_test_p([1] * 10) < 0.01
    assert sign_test_p([1, -1] * 5) == 1.0


def test_partial_drift_missed_by_detector_exposes_every_gate():
    """Drift cham 10% don trong lo: bo phat hien (theo trung vi) bo sot, moi cach co cong deu de lo W."""
    from dataclasses import replace

    reports = sample_reports(MemSystem().reports)
    cfg = replace(CFG, drift_frac=0.1)
    res = Simulator("orders", cfg.n_lots, 42, cfg).run(cfg, reports)
    assert res.detected_events == 0 and res.missed_lots == res.drift_lots == 4
    for p in ("P1", "P3", "P3b"):
        assert w(res, p) == w(res, "P0") > 0


def test_policy_mix_turns_some_holds_into_flags():
    from dataclasses import replace

    reports = sample_reports(MemSystem().reports)
    hold = replace(CFG, policy_mix="hold")
    mix = replace(CFG, policy_mix="tron")
    a = Simulator("orders", CFG.n_lots, 42, CFG).run(hold, reports)
    b = Simulator("orders", CFG.n_lots, 42, CFG).run(mix, reports)
    # P1, P2 khong dung chinh sach chu bao cao.
    assert a.metrics["P1"] == b.metrics["P1"] and a.metrics["P2"] == b.metrics["P2"]
