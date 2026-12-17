"""M4: 16 báo cáo nạp được, chạy được trên `full` ở lô 0; giả thuyết theo §8.2."""

import pytest

from bench import BENCH_DIR
from bench.config import Config
from bench.overview import simulate_batch
from bench.sim import Simulation
from readguard import schema as S
from readguard.detect.base import Incident
from readguard.engines.duck import run_report
from readguard.gate.hypotheses import default_hypotheses
from readguard.gate.lineage import columns_read
from readguard.reports.registry import load_reports

IDS = [
    "avg_discount",
    "avg_qty_by_flag",
    "late_ship_rate",
    "line_count",
    "nonreturned_lines",
    "open_lines",
    "order_status_mix",
    "orders_total",
    "q1",
    "q6",
    "rev_by_priority",
    "rev_by_shipmode",
    "rev_total",
    "return_rate",
    "returned_qty",
    "top10_parts",
]


@pytest.fixture(scope="module")
def sim():
    s = Simulation(Config(id="t", sf=0.01, n_batches=0), seed=0)
    simulate_batch(s, 0)
    return s


def test_dung_16_bao_cao():
    reps = load_reports("reports/*.yaml", BENCH_DIR)
    assert [r.id for r in reps] == sorted(IDS)
    assert {r.dashboard for r in reps} == {"sales", "ops", "finance"}


def test_moi_bao_cao_chay_tren_full_lo_0(sim):
    for rep in load_reports("reports/*.yaml", BENCH_DIR):
        rows = run_report(sim.con, "v_full", rep.sql, rep.keys)
        assert rows, rep.id
        if rep.kind == "scalar":
            assert len(rows) == 1
        if rep.kind == "topk":
            assert len(rows) == 10
        truth = run_report(sim.con, "v_truth", rep.sql, rep.keys)
        assert rows == truth, rep.id


def test_lineage_cot_giam_sat(sim):
    schema = S.sqlglot_schema(sim.con)
    reads = {
        r.id: {c for t, c in columns_read(r.sql, schema) if t == "lineitem"} & set(S.MONITORED)
        for r in load_reports("reports/*.yaml", BENCH_DIR)
    }
    assert reads["line_count"] == set() and reads["orders_total"] == set()
    assert reads["rev_total"] == {"l_extendedprice", "l_discount", "l_returnflag"}
    assert reads["q6"] == {"l_extendedprice", "l_discount"}
    assert reads["rev_by_priority"] == {"l_extendedprice"}


def test_gia_thuyet_mac_dinh_dung_thu_tu():
    nv = Incident(
        "a",
        "lineitem",
        "l_returnflag",
        "new_value",
        1,
        None,
        "exact",
        {"known_values": ["A", "N", "R"]},
    )
    hs = default_hypotheses(nv, true_value="R")
    assert [h.name for h in hs] == ["as:A", "as:N", "as:R", "drop"]
    assert [h.is_truth for h in hs] == [False, False, True, False]
    un = Incident("b", "lineitem", "l_extendedprice", "unit", 1, None, "high", {"factor": 1000.0})
    hs = default_hypotheses(un, true_factor=1000)
    assert [(h.name, h.sql_expr, h.is_truth) for h in hs] == [
        ("div:1000", "ROUND({col}/1000, 2)", True),
        ("keep", None, False),
    ]
    ns = Incident(
        "c", "lineitem", "l_discount", "null_spike", 1, None, "approx", {"p05": 0.0, "p95": 0.1}
    )
    assert [h.name for h in default_hypotheses(ns)] == ["p05", "p95", "keep"]
    assert not any(h.is_truth for h in default_hypotheses(ns))
