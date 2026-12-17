"""M14 (SPEC §21) phía benchmark: gate_policy, wap_table, chỉ số err_now / bad_unlabeled_or_stale, nghĩa hỗn hợp."""

import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from bench.config import DriftSpec
from bench.configs import base_new_value, base_unit, m14_variants
from bench.gen.inject import inject_update
from bench.overview import replay_seed, run_one
from bench.replay import (
    POLICY,
    STRATEGIES,
    BatchIncidents,
    Moment,
    RunLog,
    Shown,
    _metrics,
    _wap_table,
)
from readguard.detect.base import Incident
from readguard.gate import deviation as dv
from readguard.reports.registry import Report

REFRESH = [1, 3]
COMBOS = [(0.0, r, 0.0, 0.0, "default", None) for r in REFRESH]


# ---- chiến lược mới chạy cùng bất biến §11.5 ----------------------------------------------------------------------
def _replay(cfg, tmp_path):
    cfg.sf, cfg.n_batches = 0.01, 40
    out = run_one(cfg, 0, tmp_path, cache_dir=None)
    cov: list = []
    rows, trace = replay_seed(RunLog(out), combos=COMBOS, coverage=cov)
    df = pd.DataFrame(rows)
    df = df[df.strategy != "_run"]
    m = {
        r: df[df.refresh_every == r].pivot_table(index="metric", columns="strategy", values="value")
        for r in REFRESH
    }
    return m, trace, pd.DataFrame(cov)


@pytest.fixture(scope="module")
def nv(tmp_path_factory):
    return _replay(base_new_value(), tmp_path_factory.mktemp("nv"))


@pytest.fixture(scope="module")
def unit(tmp_path_factory):
    return _replay(base_unit(), tmp_path_factory.mktemp("unit"))


def test_chien_luoc_moi_them_sau_cung():
    """Thứ tự dòng của các chiến lược cũ không đổi: hai chiến lược M14 đứng cuối."""
    assert STRATEGIES[-2:] == ["wap_table", "gate_policy"]
    assert POLICY == {"new_value": "drop", "unit": "revert_event", "null_spike": "revert_event"}


@pytest.mark.parametrize("refresh", REFRESH)
@pytest.mark.parametrize("which", ["nv", "unit"])
def test_bat_bien_gate_policy(which, refresh, request):
    m, trace, _ = request.getfixturevalue(which)
    m = m[refresh]
    assert m.loc["wrong_unlabeled_all", "gate_policy"] == 0
    assert m.loc["wrong_releases_all", "gate_policy"] == 0
    assert (
        m.loc["unnecessary_holds_all", "gate_policy"] <= m.loc["unnecessary_holds_all", "cb_branch"]
    )
    assert m.loc["wrong_unlabeled_all", "wap_table"] == 0
    p = trace[(trace.strategy == "gate_policy") & (trace["mode"] == "pass")]
    assert (p["err"] <= 1e-9).all()


def test_gate_policy_trung_gate_drop_o_new_value_va_gate_revert_event_o_unit(nv, unit):
    """Một sự cố một kiểu lỗi: gate_policy hiện đúng như cổng dùng khung nhìn mà chính sách chỉ tới."""
    for (_, trace, _), same in ((nv, "gate_drop"), (unit, "gate_revert_event")):
        a = trace[trace.strategy == "gate_policy"].drop(columns="strategy").reset_index(drop=True)
        b = trace[trace.strategy == same].drop(columns="strategy").reset_index(drop=True)
        pd.testing.assert_frame_equal(a, b)


def test_err_now_bang_err_mean(nv, unit):
    """err_mean đã so với đáp án ở lô hiện tại, nên err_now_mean trùng err_mean (DECISIONS.md, M14)."""
    for m, _, _ in (nv, unit):
        for r in REFRESH:
            x = m[r]
            assert np.allclose(x.loc["err_now_mean"], x.loc["err_mean"], equal_nan=True)


def test_coverage_parquet_co_phan_loai(nv):
    _, _, cov = nv
    assert set(cov.columns) == {
        "strategy",
        "report_id",
        "batch",
        "mode",
        "guaranteed",
        "covered",
        "width_rel",
    }
    g = cov[cov.strategy == "gate_revert_event"].groupby("report_id").guaranteed.first()
    assert not g["avg_qty_by_flag"] and not g["return_rate"] and g["returned_qty"]


# ---- wap_table -------------------------------------------------------------------------------------------------
def test_wap_table_giu_moi_bao_cao_doc_bang_co_su_co():
    inc = Incident("c@1", "lineitem", "l_returnflag", "new_value", 1, None, "exact", {})
    rp = SimpleNamespace(
        log=SimpleNamespace(
            tables={"a": {"lineitem"}, "b": {"orders"}, "c": {"lineitem", "orders"}}
        )
    )

    def moment(rid, incs):
        full = Shown(7, "full", False, 5)
        prev = Shown(3, "full", False, 4)
        return Moment(
            Report(rid, "d", "scalar", "x"),
            5,
            full,
            prev,
            BatchIncidents("real", incs, {}),
            [],
            "default",
            0.0,
        )

    for rid, held in (("a", True), ("b", False), ("c", True)):
        s = _wap_table(rp, moment(rid, [inc]))
        assert (s.mode == "hold") is held, rid
        if held:
            assert (s.rid, s.labeled, s.read_batch) == (3, True, 4)
        else:
            assert s.rid == 7 and not s.labeled
    assert _wap_table(rp, moment("a", [])).mode == "full"


# ---- chỉ số trên log dựng tay ----------------------------------------------------------------------------------
class FakeLog:
    """Log tối thiểu cho `_metrics`: kết quả intern theo giá trị, báo cáo scalar một cột `v`."""

    def __init__(self, reports):
        self.reports = reports
        self._kinds = {r.id: (r.kind, r.keys) for r in reports}
        self.seed, self.n = 0, 3
        self.vals: list[float] = []

    def rid(self, x: float) -> int:
        self.vals.append(x)
        return len(self.vals) - 1

    def rows(self, i: int):
        return [{"v": self.vals[i]}]

    def dev(self, a, b, rep_id):
        return dv.deviation_rows(self.rows(a), self.rows(b), "scalar", ())


def test_chi_so_m14_tinh_tay():
    """Hai báo cáo, lô 1–3.

    r: đáp án 10, 20, 20; hiện 10 (full, lô 1), 10 (giữ, đọc lô 1, có nhãn), 18 (clean, có nhãn, mới) → sai số so
       với đáp án hiện tại 0, 0.5, 0.1 → err_now_mean 0.2, err_now_max 0.5.
    s: đáp án 4, 4, 4; hiện 5 (full, không nhãn) ở cả ba lô → sai số 0.25 mỗi lô, không bị ảnh hưởng thật (aff = F)
       nên không vào err_now.
    bad_unlabeled_or_stale ở tau = 0: r lô 2 (cũ, lệch) + s lô 1, 2, 3 (không nhãn, lệch) = 4; r lô 3 có nhãn và mới
    nên không tính. Ở tau = 0.3: chỉ r lô 2 (0.5 > 0.3) = 1."""
    reps = [Report("r", "d", "scalar", "x"), Report("s", "d", "scalar", "x")]
    log = FakeLog(reps)
    truth = {("r", 1): log.rid(10), ("r", 2): log.rid(20), ("r", 3): log.rid(20)}
    truth |= {("s", b): log.rid(4) for b in (1, 2, 3)}
    full = {k: log.rid(1) for k in truth}
    per = [
        ("r", 1, Shown(log.rid(10), "full", False, 1)),
        ("r", 2, Shown(log.rid(10), "hold", True, 1)),
        ("r", 3, Shown(log.rid(18), "clean", True, 3)),
        *[("s", b, Shown(log.rid(5), "full", False, b)) for b in (1, 2, 3)],
    ]
    aff = {("r", 1): False, ("r", 2): True, ("r", 3): True} | {("s", b): False for b in (1, 2, 3)}

    def vals(tau):
        rows = _metrics(
            log, per, truth, aff, tau, (1, 3), "x", (tau, 1, 0, 0, "default", None), aff, full
        )
        return {r["metric"]: r["value"] for r in rows}

    v = vals(0.0)
    assert v["err_now_mean"] == pytest.approx(0.2) and v["err_mean"] == pytest.approx(0.2)
    assert v["err_now_max"] == pytest.approx(0.5)
    assert v["bad_unlabeled_or_stale"] == 4
    assert v["wrong_unlabeled"] == 3 and v["stale_unlabeled"] == 0
    assert vals(0.3)["bad_unlabeled_or_stale"] == 1
    # Không có cặp pass/clean có khoảng: coverage và độ rộng là NaN.
    assert np.isnan(v["range_coverage_guaranteed"]) and np.isnan(v["range_width_rel"])


def test_coverage_tach_theo_phan_loai():
    reps = [Report("r", "d", "scalar", "x")]
    log = FakeLog(reps)
    truth = {("r", b): log.rid(10) for b in (1, 2)}
    full = {("r", b): log.rid(10) for b in (1, 2)}
    inside = ([{"v": 8.0}], [{"v": 12.0}])
    outside = ([{"v": 11.0}], [{"v": 12.0}])
    per = [
        ("r", 1, Shown(log.rid(10), "pass", True, 1, inside, True)),
        ("r", 2, Shown(log.rid(11), "clean", True, 2, outside, False)),
    ]
    aff = {k: False for k in truth}
    rows = _metrics(
        log, per, truth, aff, 0.0, (1, 2), "x", (0.0, 1, 0, 0, "default", None), aff, full
    )
    v = {r["metric"]: r["value"] for r in rows}
    assert v["range_coverage"] == 0.5
    assert v["range_coverage_guaranteed"] == 1.0 and v["range_coverage_not_guaranteed"] == 0.0
    assert v["range_width_rel"] == pytest.approx((0.4 + 0.1) / 2)


# ---- nghĩa hỗn hợp -----------------------------------------------------------------------------------------------
def test_nghia_hon_hop_mac_dinh_khong_doi_so_lan_rut():
    """Một nghĩa thật: chỉ rút Generator khi giá trị sạch đúng là true_value (như trước M14)."""
    spec = DriftSpec("new_value", "l_returnflag", 0, 5, 1.0, {"new_value": "X", "true_value": "R"})
    rng = np.random.Generator(np.random.PCG64(1))
    assert inject_update(spec, 0, rng, "return", {"l_returnflag": "A"}) == {"l_returnflag": "A"}
    ref = np.random.Generator(np.random.PCG64(1))
    assert rng.random() == ref.random()  # chưa rút lần nào
    assert inject_update(spec, 0, rng, "return", {"l_returnflag": "R"}) == {"l_returnflag": "X"}


def test_nghia_hon_hop_ti_le_theo_trong_so():
    spec = DriftSpec(
        "new_value",
        "l_returnflag",
        0,
        5,
        1.0,
        {"new_value": "X", "true_value": {"R": 0.7, "A": 0.3}},
    )
    assert (
        spec.mixed_meaning and spec.true_values == {"R": 0.7, "A": 0.3} and spec.true_value == "R"
    )
    rng = np.random.Generator(np.random.PCG64(3))
    hit = {"R": 0, "A": 0}
    for _ in range(4000):
        for v in ("R", "A"):
            if inject_update(spec, 0, rng, "return", {"l_returnflag": v})["l_returnflag"] == "X":
                hit[v] += 1
    assert abs(hit["R"] / 4000 - 0.7) < 0.03 and abs(hit["A"] / 4000 - 0.3) < 0.03
    assert inject_update(spec, 0, rng, "return", {"l_returnflag": "N"}) == {"l_returnflag": "N"}


def test_cau_hinh_nghia_hon_hop():
    ids = {c.id: c for c in m14_variants()}
    assert set(ids) == {"new_value__mixed_70_30", "new_value__mixed_50_50"}
    c = ids["new_value__mixed_70_30"]
    assert c.drift.params["true_value"] == {"R": 0.7, "A": 0.3} and c.n_batches == 30
    assert json.dumps(c.to_dict())  # ghi YAML được
