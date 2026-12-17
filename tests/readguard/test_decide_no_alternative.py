"""Chốt khóa luận (SPEC §8.4): không được `pass` khi tập giả thuyết rỗng nghĩa (mọi cách hiểu trùng giữ nguyên)."""

import dataclasses

import pytest

from readguard import schema as S
from readguard.detect.base import Incident
from readguard.gate.decide import NO_ALTERNATIVE, decide_core
from readguard.reports.registry import Report

REP = Report("rev", "d", "scalar", "SELECT SUM(l_extendedprice) AS v FROM lineitem")
ROWS = [{"v": 100.0}]


def unit(factor: float, certainty: str) -> Incident:
    return Incident(
        "l_extendedprice@11",
        "lineitem",
        "l_extendedprice",
        "unit",
        11,
        None,
        certainty,
        {"factor": factor},
    )


def decide(rep, inc, stats, tau=0.0):
    schema = {t: dict(S.COLS[t]) for t in S.LOGGED_TABLES}
    return decide_core(rep, 12, [inc], lambda v: ROWS, None, tau, schema, stats=stats)


def test_he_so_1_khong_danh_dau_dong_nao_ra_pin():
    """Bộ phát hiện ước hệ số = 1, không đánh dấu dòng nào (như unit__factor_2__detector_sql) → pin, có lý do."""
    d = decide(REP, unit(1.0, "low"), {"l_extendedprice@11": (False, 0, 0)})
    assert (d.mode, d.read_batch, d.reason) == ("pin", 10, NO_ALTERNATIVE)
    assert (
        d.label == "Số của lô 10, lô cuối trước khi sự cố ở l_extendedprice bắt đầu. "
        "Chưa hiện số mới vì không có cách hiểu thay thế (hệ số ước = 1)."
    )


def test_he_so_1_co_danh_dau_dong_va_du_dieu_kien_ra_clean():
    d = decide(REP, unit(1.0, "high"), {"l_extendedprice@11": (False, 5, 0)})
    assert (d.mode, d.reason) == ("clean", NO_ALTERNATIVE)


def test_he_so_1_khung_nhin_sach_khong_loai_duoc_dong_nao_ra_pin():
    """Mức chắc chắn cho phép clean nhưng không dòng nào bị đánh dấu: khung nhìn sạch trùng dữ liệu bẩn → pin."""
    d = decide(REP, unit(1.0, "high"), {"l_extendedprice@11": (False, 0, 0)})
    assert d.mode == "pin"


@pytest.mark.parametrize("tau", [0.0, 0.05, 1.0])
def test_he_so_1_khong_bao_gio_pass(tau):
    for cert in ("low", "high"):
        for n in (0, 3):
            d = decide(REP, unit(1.0, cert), {"l_extendedprice@11": (False, n, 0)}, tau)
            assert d.mode != "pass"


def test_override_chi_con_keep_khong_pass():
    rep = dataclasses.replace(REP, hypothesis_overrides={"lineitem.l_extendedprice": ["keep"]})
    d = decide(rep, unit(1000.0, "low"), {"l_extendedprice@11": (False, 0, 0)}, tau=1.0)
    assert (d.mode, d.reason) == ("pin", NO_ALTERNATIVE)
    nv = Incident(
        "l_returnflag@10",
        "lineitem",
        "l_returnflag",
        "new_value",
        10,
        None,
        "exact",
        {"known_values": ["A", "N", "R"]},
    )
    rf = Report(
        "q",
        "d",
        "scalar",
        "SELECT COUNT(*) AS v FROM lineitem WHERE l_returnflag = 'R'",
        hypothesis_overrides={"lineitem.l_returnflag": ["keep"]},
    )
    assert decide(rf, nv, {"l_returnflag@10": (False, 0, 0)}, tau=1.0).mode != "pass"


def test_he_so_that_van_pass_nhu_cu():
    """Đối chứng: hệ số 1000 có cách hiểu `div:1000` khác giữ nguyên; kết quả không đổi qua các cách hiểu → pass."""
    d = decide(REP, unit(1000.0, "high"), {"l_extendedprice@11": (False, 5, 0)})
    assert (d.mode, d.reason) == ("pass", "")
