"""M19: chủ báo cáo đổi mức lệch chấp nhận được (τ) và cách xử lý trên trang theo dõi (`readguard/ops/settings.py`).

Nhật ký `report_settings`: ghi yêu cầu, áp dụng ở lô kế tiếp, không ghi lặp, và lớp ghi đè ở cổng (`Overrides.report`).
Phần trang web nằm ở `tests/readguard/test_web.py`; phần cổng chạy đủ lô ở `tests/readguard/test_shop.py`.
"""

from datetime import UTC, datetime, timedelta

import pytest

from readguard.ops import actions as A
from readguard.ops import settings as ST
from readguard.ops.override import Overrides
from readguard.reports.registry import Report

T0 = datetime(2026, 12, 11, 8, 0, tzinfo=UTC)
REP = Report("rev", "sales", "scalar", "SELECT SUM(x) AS v FROM t", threshold=0.0)


def at(m: int) -> datetime:
    return T0 + timedelta(minutes=m)


@pytest.fixture
def store(tmp_path):
    return ST.companion(A.DuckActions(tmp_path / "a.duckdb"))


def test_noi_luu_canh_nhat_ky_thao_tac(tmp_path):
    st = ST.companion(A.DuckActions(tmp_path / "a.duckdb"))
    assert isinstance(st, ST.DuckSettings) and st.path == tmp_path / "a.duckdb"
    assert ST.companion(object()) is None
    assert st.read() == []


def test_hieu_luc_tu_lo_ke_tiep_va_khong_sua_nguoc(store):
    s, new = ST.request(
        store, "rev", 0.01, "auto", "Lan", "lệch 1% không sao", (0.0, "auto"), at(0)
    )
    assert new and s.effective_batch is None
    assert ST.current(store.read(), 4) == {}
    assert [p.report_id for p in ST.pending(store.read())] == ["rev"]
    ST.apply_pending(store, 5)
    rows = store.read()
    assert ST.pending(rows) == []
    assert ST.current(rows, 4) == {}  # các lô trước không đổi
    assert ST.current(rows, 5)["rev"].threshold == 0.01
    assert ST.effective(REP, ST.current(rows, 5)).threshold == 0.01
    assert ST.effective(REP, ST.current(rows, 4)) is REP


def test_bam_hai_lan_hay_dung_hop_dong_thi_khong_ghi(store):
    _, new = ST.request(store, "rev", 0.0, "auto", "Lan", "giữ nguyên", (0.0, "auto"), at(0))
    assert not new and store.read() == []
    ST.request(store, "rev", 0.02, "warn", "Lan", "đổi", (0.0, "auto"), at(1))
    _, again = ST.request(store, "rev", 0.02, "warn", "Mai", "bấm lại", (0.0, "auto"), at(2))
    assert not again and len(store.read()) == 1


def test_doi_hai_lan_truoc_mot_lo_lay_lan_sau(store):
    ST.request(store, "rev", 0.02, "auto", "Lan", "thử 2%", None, at(0))
    ST.request(store, "rev", 0.005, "auto", "Lan", "thôi 0,5%", None, at(1))
    ST.apply_pending(store, 3)
    rows = store.read()
    assert ST.current(rows, 3)["rev"].threshold == 0.005
    assert [h.threshold for h in ST.history(rows, "rev")] == [0.005, 0.02]


@pytest.mark.parametrize(
    "tau, mode, actor, reason",
    [
        (-0.01, "auto", "Lan", "x"),
        (1.5, "auto", "Lan", "x"),
        (float("nan"), "auto", "Lan", "x"),
        (0.01, "khac", "Lan", "x"),
        (0.01, "auto", " ", "x"),
        (0.01, "auto", "Lan", ""),
    ],
)
def test_gia_tri_sai_la_loi_va_khong_ghi(store, tau, mode, actor, reason):
    with pytest.raises(ValueError):
        ST.request(store, "rev", tau, mode, actor, reason)
    assert store.read() == []


def test_cong_ap_dung_dau_lo(tmp_path):
    """`Overrides.begin(B)` áp dụng cài đặt đang chờ, `report` trả báo cáo với τ và cách xử lý mới."""
    acts = A.DuckActions(tmp_path / "a.duckdb")
    ST.request(ST.companion(acts), "rev", 0.03, "warn", "Lan", "x", None, at(0))
    ops = Overrides(acts, con=None)
    assert ops.report(REP) is REP  # chưa tới đầu lô
    ops.begin(7, [])
    r = ops.report(REP)
    assert (r.threshold, r.owner_mode) == (0.03, "warn")
    assert ST.current(acts_rows := ST.companion(acts).read(), 7)["rev"].effective_batch == 7
    assert len(acts_rows) == 2  # dòng yêu cầu + dòng áp dụng


def test_xem_truoc():
    pv = ST.preview([0.0, 0.004, 0.02, 0.3], 0.01)
    assert (pv.n_lots, pv.n_new, pv.worst) == (4, 2, 0.004)
    assert ST.preview([0.3], 0.0).worst is None
