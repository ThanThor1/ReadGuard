"""Lô an toàn của chế độ pin khi sự cố chồng lấn (SPEC §8.4, DECISIONS.md: "Pin theo chuỗi sự cố")."""

from readguard import schema as S
from readguard.detect.base import Incident
from readguard.gate.decide import NO_ALTERNATIVE, decide_core, safe_batch
from readguard.reports.registry import Report

READ = {("lineitem", "a"), ("lineitem", "b")}


def inc(col: str, start: int, end: int | None, cert: str = "low") -> Incident:
    return Incident(f"{col}@{start}", "lineitem", col, "unit", start, end, cert, {"factor": 2.0})


# ---- 6 trường hợp của hàm thuần ------------------------------------------------------------------------------
def test_1_a_dong_b_con_mo_giu_lo_9():
    a, b = inc("a", 10, 15), inc("b", 13, None)
    assert safe_batch([b], [a], READ) == 9  # công thức cũ cho 12, ảnh chụp lô 12 còn lỗi của a
    assert safe_batch([a, b], [], READ) == 9  # lô 13..14: cả hai đang mở


def test_2_a_dong_han_truoc_khi_b_mo():
    assert safe_batch([inc("b", 13, None)], [inc("a", 5, 8)], READ) == 12


def test_3_a_duoc_xac_nhan_khong_tinh():
    """Sự cố đã xác nhận bị `Overrides.history` loại khỏi lịch sử, nên hàm thấy lịch sử rỗng."""
    assert safe_batch([inc("b", 13, None)], [], READ) == 12


def test_4_moi_su_co_dong_thi_khong_con_hit():
    """`decide_core` trả full khi hit rỗng; lịch sử không làm đổi điều đó."""
    rep = Report("r", "d", "scalar", "SELECT SUM(l_quantity) AS v FROM lineitem")
    d = decide_core(
        rep, 20, [], lambda v: [{"v": 1.0}], None, 0.0, SCHEMA, history=[inc("a", 10, 15)]
    )
    assert (d.mode, d.read_batch) == ("full", 20)


def test_5_chuoi_bac_cau():
    a, b, c = inc("a", 5, 11), inc("b", 10, 20), inc("c", 18, None)
    read = READ | {("lineitem", "c")}
    assert safe_batch([c], [a, b], read) == 4  # 17 → trong b (10..19) → 9 → trong a (5..10) → 4


def test_6_mot_su_co_nhu_cu():
    assert safe_batch([inc("a", 11, None)], [], READ) == 10
    assert safe_batch([inc("a", 11, None)], None, READ) == 10


def test_su_co_dong_o_cot_khong_doc_khong_tinh():
    assert safe_batch([inc("b", 13, None)], [inc("z", 10, 15)], READ) == 12


def test_ranh_gioi_lo_dong_la_lo_sach():
    """`end_batch` = lô đóng, dữ liệu ở đó đã sạch: sự cố a (10..15) không làm bẩn lô 15."""
    assert safe_batch([inc("b", 16, None)], [inc("a", 10, 15)], READ) == 15


# ---- decide_core: nhãn và hai nhánh pin ----------------------------------------------------------------------
SCHEMA = {t: dict(S.COLS[t]) for t in S.LOGGED_TABLES}
SQL_COLS = ("l_extendedprice", "l_discount")
REP = Report(
    "rev", "d", "scalar", "SELECT SUM(l_extendedprice * (1 - l_discount)) AS v FROM lineitem"
)


def real(col: str, start: int, end: int | None) -> Incident:
    return Incident(f"{col}@{start}", "lineitem", col, "unit", start, end, "low", {"factor": 2.0})


def get(variant: str):
    return (
        [{"v": 100.0}] if variant == "full" else [{"v": 200.0}]
    )  # mọi cách hiểu cho số khác → không pass


def run(open_incs, history):
    stats = {i.incident_id: (False, 0, 0) for i in open_incs}
    return decide_core(REP, 16, open_incs, get, None, 0.0, SCHEMA, stats=stats, history=history)


def test_decide_core_pin_chuoi_nhan_neu_su_co_da_dong():
    a = real("l_extendedprice", 10, 15)
    b = real("l_discount", 13, None)
    d = run([b], [a])
    assert (d.mode, d.read_batch) == ("pin", 9)
    assert d.label.startswith("Số của lô 9, lô cuối trước khi sự cố ở l_extendedprice bắt đầu"), (
        d.label
    )
    assert "; sự cố ở l_discount vẫn đang mở." in d.label


def test_decide_core_khong_lich_su_giong_cu():
    b = real("l_discount", 13, None)
    d = run([b], None)
    assert (d.mode, d.read_batch) == ("pin", 12)
    assert d.label.startswith("Số của lô 12, lô cuối trước khi sự cố ở l_discount bắt đầu. ")


def test_decide_core_nhanh_khong_cach_hieu_thay_the_cung_dung_lich_su():
    a = real("l_extendedprice", 10, 15)
    b = Incident(
        "l_discount@13", "lineitem", "l_discount", "unit", 13, None, "low", {"factor": 1.0}
    )
    d = run([b], [a])
    assert (d.mode, d.read_batch, d.reason) == ("pin", 9, NO_ALTERNATIVE)
