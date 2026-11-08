"""Phần thuần của benchmark (không chạy TPC-H)."""

import math

from cgbench.data import DriftSpec
from cgbench.experiment import deviation, drift_specs, oracle_labels
from cgbench.workload import TEMPLATES, held_out_ids


def test_deviation():
    a = [{"k": "x", "v": 100.0}, {"k": "y", "v": 50.0}]
    assert deviation(a, a) == 0
    assert abs(deviation([{"k": "x", "v": 101.0}, a[1]], a) - 0.01) < 1e-12
    assert deviation(a[:1], a) == math.inf
    # B5: nhóm mới xuất hiện không tính là lệch, mất nhóm cũ thì lệch
    assert deviation([*a, {"k": "z", "v": 1.0}], a, ignore_new_keys=True) == 0
    assert deviation(a[:1], a, ignore_new_keys=True) == math.inf


def test_specs_and_split():
    specs = drift_specs()
    assert len(specs) == 33 and len({s.name for s in specs}) == 33
    assert len(TEMPLATES) == 40 and len(held_out_ids()) == 12
    assert held_out_ids() == held_out_ids()  # chia cố định
    assert oracle_labels(DriftSpec("valid_change", (("lineitem", "l_extendedprice"),))) == []
    lbs = oracle_labels(
        DriftSpec(
            "unit_change", (("lineitem", "l_extendedprice"), ("orders", "o_totalprice")), 100.0
        )
    )
    assert [(lb.table, lb.column, lb.k) for lb in lbs] == [
        ("lineitem", "l_extendedprice", 100.0),
        ("orders", "o_totalprice", 100.0),
    ]
