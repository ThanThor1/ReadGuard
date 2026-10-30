"""Test bat buoc cua thi nghiem dong thoi gian (SPEC v2 muc 13.2): doi don vi tren nam bao cao mau,
mot su kien, M = 4, N = 10 (SPEC v3). Dung adapter DuckDB trong bo nho, khong can Docker."""

import math
from dataclasses import replace
from pathlib import Path

import pytest
from contractgate.core.model import load_reports

from cgbench.timeline import (
    Config,
    Simulator,
    mean_ci,
    miss_draws,
    plan_events,
    sample_reports,
    sign_test_p,
)

DEMO_CONFIG = Path(__file__).resolve().parents[2] / "demo" / "config"
REPORTS = load_reports(DEMO_CONFIG / "reports.yaml", base_dir=DEMO_CONFIG)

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
def sim():
    return Simulator("orders", CFG.n_lots, 42, CFG)


@pytest.fixture(scope="module")
def result(sim):
    reports = sample_reports(REPORTS)
    return sim.run(CFG, reports), reports


def w0(res, p):
    return res.metrics[p]["W0@0.001"]


def w1(res, p):
    return res.metrics[p]["W1@0.001"]


def s(res, p):
    return res.metrics[p]["S@0.001"]


# ---- test bat buoc (SPEC v3 muc 13.2): doi don vi, nam bao cao mau, mot su kien, M = 4, N = 10 ----


def test_p0_exposes_p1_holds_everything(result):
    res, _ = result
    assert w0(res, "P0") > 0
    assert w0(res, "P1") == w1(res, "P1") == 0 and s(res, "P1") > 0


def test_p2_flags_wrong_numbers(result):
    res, _ = result
    assert w0(res, "P2") == 0 and w1(res, "P2") > 0


def test_p3_hold_reports_never_wrong_less_s_than_p1_and_delay(result):
    res, reports = result
    hold = [r.report_id for r in reports if r.policy == "hold"]
    for rid in hold:
        pr = res.per_report["P3"][rid]
        assert pr["W0"] == pr["W1"] == 0, rid
    assert w0(res, "P3") == 0  # bao cao warn hien so moi KEM CO: vao W1, khong vao W0
    assert s(res, "P3") < s(res, "P1")
    assert res.metrics["P3"]["D"] > 0 and res.metrics["P3"]["D_max"] > 0


def test_group_lag_zero_with_groups(result):
    res, _ = result
    assert res.metrics["P3"]["lech_nhom"] == 0
    assert res.metrics["P3a"]["lech_nhom"] > 0


def test_expiry_once_for_group_when_fix_slower_than_n():
    cfg = replace(CFG, m=15, max_m=15, hold_n=10)
    reports = sample_reports(REPORTS)
    res = Simulator("orders", cfg.n_lots, 42, cfg).run(cfg, reports)
    pr = res.per_report["P3"]
    (ev,) = plan_events(cfg, 42)[0]
    assert pr["doanh_thu_ngay"]["het_han"] == 1 and pr["so_don_ngay"]["het_han"] == 1
    assert pr["doanh_thu_ngay"]["het_han_lo"] == pr["so_don_ngay"]["het_han_lo"] == [ev.start + 10]
    # Sau khi het han: Canh bao, cac lo sai sau do (lo start+10 .. fix-1) tinh vao W1, khong vao W0.
    assert (
        pr["doanh_thu_ngay"]["W1"] == ev.fix - (ev.start + 10) and pr["doanh_thu_ngay"]["W0"] == 0
    )
    assert res.metrics["P3"]["het_han"] == 2  # hai bao cao trong nhom, cung mot lan
    assert res.metrics["P1"]["het_han"] == 0  # kieu WAP giu toi khi sua


def test_full_miss_p3_equals_p0_and_violations_all_missing_labels(sim, result):
    _, reports = result
    cfg = replace(CFG, p_miss=1.0)
    res = sim.run(cfg, reports)
    assert w0(res, "P3") == w0(res, "P0") > 0
    mm = res.metrics["P3"]
    assert mm["vi_pham_an_toan"] > 0 and mm["vi_pham_an_toan"] == mm["vi_pham_thieu_nhan"]
    assert mm["vi_pham_bo_luat"] == 0


# ---- test them -------------------------------------------------------------------------------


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
    # Bo sot: cung mot lo bi bo sot o moi muc p_miss lon hon.
    u = miss_draws(Config(), 7)
    assert u == miss_draws(Config(p_miss=0.5, m=15), 7)


def test_stats_helpers():
    mu, lo, hi = mean_ci([1, 2, 3, 4, 5])
    assert mu == 3 and lo < 3 < hi
    assert sign_test_p([1] * 10) < 0.01
    assert sign_test_p([1, -1] * 5) == 1.0


def test_partial_drift_missed_by_detector_exposes_every_gate(sim, result):
    """Bo phat hien that (muc 8.1), drift cham 10% don trong lo: bo sot, moi cach co cong deu de lo W0."""
    _, reports = result
    cfg = replace(CFG, drift_frac=0.1, labels="phat_hien")
    res = sim.run(cfg, reports)
    assert res.detected_events == 0 and res.missed_lots == res.drift_lots == 4
    for p in ("P1", "P3", "P3b"):
        assert w0(res, p) == w0(res, "P0") > 0


def test_policy_mix_turns_some_holds_into_flags(sim, result):
    _, reports = result
    a = sim.run(replace(CFG, policy_mix="hold"), reports)
    b = sim.run(replace(CFG, policy_mix="tron"), reports)
    # P1, P2 khong dung chinh sach chu bao cao.
    assert a.metrics["P1"] == b.metrics["P1"] and a.metrics["P2"] == b.metrics["P2"]


def test_violation_classified_by_truth_labels(sim, result):
    """Vi pham an toan tach (a) thieu nhan / (b) do bo luat bang nhan dung."""
    res, reports = result
    for p in ("P2", "P3", "P3a", "P3b"):
        mm = res.metrics[p]
        assert mm["vi_pham_an_toan"] == mm["vi_pham_thieu_nhan"] + mm["vi_pham_bo_luat"]
    (ev,) = plan_events(CFG, 42)[0]
    t = ev.start
    rep = {r.report_id: r for r in reports}
    # doanh_thu_ngay dung price: voi nhan dung bo luat ket luan Sai -> neu bi tha thi loi o nhan.
    assert sim.classify_violation(t, rep["doanh_thu_ngay"], ev, uses_rules=True) == "thieu_nhan"
    assert sim.classify_violation(t, rep["doanh_thu_ngay"], ev, uses_rules=False) == "thieu_nhan"
    # so_don_ngay khong dung cot tien: nhan dung cung tha, va dong cua lo t khong lam no lech.
    assert sim.deviation_only_lot(t, rep["so_don_ngay"], ev) == 0.0
    assert sim.classify_violation(t, rep["so_don_ngay"], ev, uses_rules=True) == "khac"


def test_infinite_hold_never_expires(sim, result):
    _, reports = result
    res = sim.run(replace(CFG, m=4, hold_n=math.inf), reports)
    assert all(res.metrics[p]["het_han"] == 0 for p in ("P3", "P3a", "P3b"))
