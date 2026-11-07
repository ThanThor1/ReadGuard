"""Kiểm thử các phần tính toán mới của báo cáo (mục "Kết quả chính" và mục 2d)."""

from types import SimpleNamespace

import pandas as pd

from cg.bench.report import Data, _verdict, headtohead


def _trace(rows):
    return pd.DataFrame(rows, columns=["seed", "strategy", "report_id", "batch", "mode", "err"])


class _FakeData:
    def __init__(self, traces, dtype):
        self._t, self._dt = traces, dtype

    def traces(self, cid):
        return self._t[cid]

    def cfg(self, cid):
        return SimpleNamespace(drift=SimpleNamespace(type=self._dt[cid]))


def test_doi_dau_chi_dem_cap_ca_hai_clean():
    rows = []
    # lô 1: cả ba cổng clean; sự kiện 0.1, drop 0.3 → sự kiện tốt hơn
    # lô 2: cả hai clean, bằng nhau trong dung sai §0.7
    # lô 3: drop đang hold → không tính vào đối đầu với drop
    # lô 4: sự kiện 0.3, drop 0.1, nothing 1.0 → kém hơn, và vi phạm vế (b)
    for b, ev, dr, dmode in (
        (1, 0.1, 0.3, "clean"),
        (2, 0.2, 0.2 + 1e-12, "clean"),
        (3, 0.0, 0.5, "hold"),
        (4, 0.3, 0.1, "clean"),
    ):
        rows += [
            (0, "gate_revert_event", "r", b, "clean", ev),
            (0, "gate_drop", "r", b, dmode, dr),
            (0, "gate_revert", "r", b, "clean", ev),
            (0, "nothing", "r", b, "full", 1.0),
        ]
    h = headtohead(_FakeData({"c": _trace(rows)}, {"c": "unit"}), ["c"])
    n, better, worse, equal, s = h["acc"][("gate_drop", "unit", "r")]
    assert (n, better, worse, equal) == (3, 1, 1, 1)
    assert abs(s - (-0.2 + 0.2 - 1e-12)) < 1e-9
    assert h["acc"][("gate_revert", "unit", "r")][:4] == [4, 0, 0, 4]
    assert h["viol"] == {("c", "r"): [0, 1]}
    assert h["n_cfg"]["unit"] == 1


def test_verdict_theo_ktc():
    assert _verdict(-0.01, 0.005) == "thấp hơn"
    assert _verdict(0.01, 0.005) == "cao hơn"
    assert _verdict(0.004, 0.005) == "ngang"
    assert _verdict(0.0, float("nan")) == "ngang"
    assert _verdict(float("nan"), 0.1) == "chưa so được với"


def test_hieu_theo_cap_seed(tmp_path):
    d = tmp_path / "c"
    d.mkdir()
    base = {
        "tau": 0.0,
        "refresh_every": 1.0,
        "batch_fp": 0.0,
        "batch_fn": 0.0,
        "hyp_set": "default",
        "max_hold": -1.0,
        "metric": "err_mean",
    }
    rows = []
    for seed, a, b in ((0, 0.10, 0.20), (1, 0.30, 0.35), (2, 0.20, 0.30)):
        rows += [
            {"seed": seed, "strategy": "x", **base, "value": a},
            {"seed": seed, "strategy": "y", **base, "value": b},
            {"seed": seed, "strategy": "x", **base, "tau": 0.01, "value": 9.0},
        ]
    pd.DataFrame(rows).to_csv(d / "metrics.csv", index=False)
    mx, my, dd, ci = Data(tmp_path).paired("c", "err_mean", "x", "y")
    assert abs(mx - 0.2) < 1e-12 and abs(my - 0.85 / 3) < 1e-12
    assert abs(dd - (-0.25 / 3)) < 1e-12
    diffs = pd.Series([-0.10, -0.05, -0.10])
    assert abs(ci - 4.303 * diffs.std() / 3**0.5) < 1e-12
