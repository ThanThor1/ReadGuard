"""Lỗi đổi đơn vị theo chiều GIẢM (giá ghi nhỏ đi k lần, ví dụ ÷1000, hệ số k = 0,001)."""

import duckdb
import pytest

from readguard import schema as S
from readguard.detect.base import Incident
from readguard.detect.checks import _factor, unit_certainty
from readguard.gate.decide import decide_core, trivial
from readguard.gate.hypotheses import default_hypotheses, describe
from readguard.reports.registry import Report

REP = Report("rev", "d", "scalar", "SELECT SUM(l_extendedprice) AS v FROM lineitem")


def unit(factor: float, certainty: str) -> Incident:
    return Incident(
        "l_extendedprice@11", "lineitem", "l_extendedprice", "unit", 11, None, certainty, {"factor": factor}
    )


def decide(rep, inc, stats, results, tau=0.0):
    schema = {t: dict(S.COLS[t]) for t in S.LOGGED_TABLES}
    return decide_core(rep, 12, [inc], lambda v: results(v), None, tau, schema, stats=stats)


@pytest.mark.parametrize("med, k", [(0.00098, 0.001), (0.0011, 0.001), (1003.0, 1000.0), (1.02, 1.0)])
def test_uoc_he_so_ca_hai_chieu(med, k):
    assert _factor([med, med, med], "c", "rows") == pytest.approx(k)


@pytest.mark.parametrize(
    "k, muc", [(0.001, "high"), (0.1, "high"), (0.5, "low"), (1.0, "low"), (2.0, "low"), (10.0, "high"), (1000.0, "high")]
)
def test_muc_chac_chan_doi_xung(k, muc):
    assert unit_certainty(k) == muc


def test_gia_thuyet_tam_thuong():
    div_1 = default_hypotheses(unit(1.0, "low"))[0]
    div_0001 = default_hypotheses(unit(0.001, "high"))[0]
    assert trivial(div_1) and not trivial(div_0001)
    assert div_0001.name == "div:0.001"
    assert describe(div_0001) == "các dòng nghi lỗi bị ghi thiếu 1.000 lần"


def test_gia_thuyet_khoi_phuc_dung_gia_goc():
    """div:0.001 nhân lại 1000 trên cột DECIMAL(15,2), không bị ép kiểu hay làm tròn sai."""
    h = default_hypotheses(unit(0.001, "high"))[0]
    con = duckdb.connect()
    con.execute("CREATE TABLE t (l_extendedprice DECIMAL(15,2))")
    con.execute("INSERT INTO t VALUES (1.23), (105.00), (0.90)")
    expr = h.sql_expr.format(col="l_extendedprice")
    got = [float(r[0]) for r in con.execute(f"SELECT {expr} FROM t").fetchall()]
    assert got == [1230.0, 105000.0, 900.0]


def test_chieu_giam_ra_clean_khi_khong_lan_rong():
    """k = 0,001, mức high, có dòng đánh dấu, không lan rộng, phần dư 0 → clean (các cách hiểu lệch xa nhau)."""
    vals = {"full": 100.0}
    d = decide(
        REP,
        unit(0.001, "high"),
        {"l_extendedprice@11": (False, 5, 0)},
        lambda v: [{"v": vals.get(v, 100000.0)}],
    )
    assert d.mode == "clean"

