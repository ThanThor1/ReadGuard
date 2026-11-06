"""Kiểm thử M3 (SPEC §7.4)."""

import duckdb
import pandas as pd

from cg import schema as S
from cg.bench.sim import Simulation
from cg.config import Config, DetectorCfg, DriftSpec
from cg.detect.base import BaseDetector

NV = DriftSpec(
    type="new_value",
    column="l_returnflag",
    start_batch=3,
    duration=5,
    rate=0.5,
    params={"new_value": "X", "true_value": "R"},
)


def _unit(factor: float) -> DriftSpec:
    return DriftSpec(
        type="unit",
        column="l_extendedprice",
        start_batch=3,
        duration=5,
        rate=1.0,
        params={"factor": factor},
    )


def _run(drift: DriftSpec, kind: str = "oracle", n: int = 12, seed: int = 2, **det):
    cfg = Config(id="t", sf=0.01, n_batches=n, drift=drift, detector=DetectorCfg(kind=kind, **det))
    sim = Simulation(cfg, seed)
    states = [sim.step(b) for b in range(n + 1)]
    return sim, states


def _marking(con, column: str) -> tuple[int, int, int]:
    q = (
        f"SELECT _lsn FROM suspect_events WHERE column_name = '{column}'",
        f"SELECT _lsn FROM truth_events WHERE column_name = '{column}'",
    )
    tp = con.execute(f"SELECT COUNT(*) FROM (({q[0]}) INTERSECT ({q[1]}))").fetchone()[0]
    fp = con.execute(f"SELECT COUNT(*) FROM (({q[0]}) EXCEPT ({q[1]}))").fetchone()[0]
    fn = con.execute(f"SELECT COUNT(*) FROM (({q[1]}) EXCEPT ({q[0]}))").fetchone()[0]
    return tp, fp, fn


def test_oracle_hoan_hao_suspect_bang_truth():
    sim, _ = _run(NV)
    con = sim.con
    a = con.execute(
        "SELECT table_name, _lsn, column_name FROM suspect_events ORDER BY 2, 3"
    ).fetchall()
    b = con.execute(
        "SELECT table_name, _lsn, column_name FROM truth_events ORDER BY 2, 3"
    ).fetchall()
    assert a == b and len(a) > 0


def test_oracle_nhieu_ha_muc_chac_chan():
    sim, states = _run(NV, event_precision=0.7, event_recall=0.7)
    tp, fp, fn = _marking(sim.con, "l_returnflag")
    assert fp > 0 and fn > 0
    assert {i.certainty for s in states for i in s.incidents} == {"low"}


def test_rules_new_value_precision_recall_bang_1():
    sim, states = _run(NV, kind="rules")
    tp, fp, fn = _marking(sim.con, "l_returnflag")
    assert tp > 0 and fp == 0 and fn == 0
    inc = next(i for s in states for i in s.incidents)
    assert (inc.drift_type, inc.certainty, inc.start_batch) == ("new_value", "exact", 3)


def test_rules_unit_1000_recall_cao():
    sim, states = _run(_unit(1000), kind="rules")
    tp, fp, fn = _marking(sim.con, "l_extendedprice")
    assert tp / (tp + fn) >= 0.99
    inc = next(i for s in states for i in s.incidents)
    assert inc.certainty == "high" and inc.params["factor"] == 1000


def test_rules_unit_1_1_mo_su_co_low_khong_danh_dau():
    sim, states = _run(_unit(1.1), kind="rules")
    incs = [i for s in states for i in s.incidents if i.column == "l_extendedprice"]
    assert incs and all(i.certainty == "low" for i in incs)
    assert sim.con.execute("SELECT COUNT(*) FROM suspect_events").fetchone()[0] == 0


class _Fake(BaseDetector):
    pass


def test_dong_su_co_dung_lo_theo_dinh_nghia():
    con = duckdb.connect()
    con.execute(S.ddl("dirty_cur_lineitem", S.cur_cols("dirty", "lineitem")))
    con.execute(
        "INSERT INTO dirty_cur_lineitem (l_orderkey, l_linenumber, _sus_l_returnflag, "
        "_sus_l_extendedprice, _sus_l_discount) VALUES (1, 1, true, false, false)"
    )
    d = _Fake()
    d._open(5, "l_returnflag", "new_value", "exact", {})
    # Lô 5: có sự kiện nghi lỗi → không đóng dù sao đi nữa.
    d._signal = {"l_returnflag"}
    assert d.after_apply(5, con)
    # Lô 6: không có sự kiện nghi lỗi nhưng cur còn dòng _sus → chưa đóng.
    d._signal = set()
    assert d.after_apply(6, con)
    # Lô 7: dòng nghi lỗi đã được sửa → đóng ở đúng lô 7.
    con.execute("UPDATE dirty_cur_lineitem SET _sus_l_returnflag = false")
    assert d.after_apply(7, con) == []
    assert d.closed[0].end_batch == 7 and d.closed[0].start_batch == 5


def test_su_co_khong_dong_khi_con_dong_nghi_loi():
    sim, states = _run(NV, n=15)
    for s in states:
        for inc in s.incidents:
            assert inc.end_batch is None
    for inc in sim.detector.closed:
        assert inc.end_batch is not None


def test_suspect_dataframe_schema():
    d = _Fake()
    df = d._suspects([])
    assert isinstance(df, pd.DataFrame) and list(df.columns) == [
        "table_name",
        "_lsn",
        "column_name",
        "incident_id",
    ]
