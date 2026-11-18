"""B4 (SPEC §24.2): bảng quy công. Số dựng tay, không cần `bench/runs/`. Không cần Docker."""

import math

from bench import report_b4 as b4


class FakeData:
    """Thay `bench.report.Data`: `paired` trả (trung bình a, trung bình b, hiệu, nửa KTC) theo bảng dựng tay."""

    def __init__(self, table: dict) -> None:
        self.table = table

    def paired(self, cid, metric, a, b, tau=0.0):
        dd, ci = self.table.get((cid, metric, a, b, tau), (0.0, 0.0))
        return math.nan, math.nan, dd, ci

    def seeds_done(self, cid):
        return 20


def test_phan_loai_hieu():
    assert b4.effect(-1.29, 0.0) == -1  # mọi seed cùng hiệu: xét hiệu khác 0
    assert b4.effect(0.0, 0.0) == 0
    assert b4.effect(0.0002, 0.00005) == 1
    assert b4.effect(-0.0009, 0.0011) == 0  # KTC chứa 0
    assert b4.effect(-0.25, math.nan) == -1  # một seed: không có KTC
    assert b4.effect(math.nan, 0.1) is None


def test_o_tom_tat_ghi_ca_phan_xau_hon():
    d = FakeData(
        {
            ("c", "err_mean", "pin_only", "alert_only", 0.0): (-0.2487, 0.0001),
            ("c", "staleness_mean", "pin_only", "alert_only", 0.0): (1.29, 0.0),
            ("c", "unnecessary_holds", "pin_only", "alert_only", 0.0): (0.2, 0.3),  # KTC chứa 0
        }
    )
    cell = b4.summary_cell(d, "c", "pin_only", "alert_only", 0.0)
    assert cell == "tốt hơn: sai số -0.2487; **xấu hơn: độ cũ +1.29**"
    assert b4.summary_cell(d, "c", "cb_branch", "wap_table", 0.0) == "không đổi"


def test_hieu_nho_khong_in_thanh_khong():
    assert b4.num(-3.2e-06, "err_mean") == "-3.2e-06"
    assert b4.num(-0.0009, "err_mean") == "-0.0009"
    assert b4.num(0.0, "err_mean") == "+0.0000"


def test_muc_17_du_thanh_phan_va_kieu_loi():
    text = b4.sec_attribution(FakeData({}))
    assert text.startswith("## 17. Quy công từng thành phần (B4)")
    for name, a, b in b4.COMPONENTS:
        assert f"| {name} | `{a}` − `{b}` |" in text
    for name in b4.TAU_EXTRA:
        assert f"| {name} (tau = 0.01) |" in text
    for cid, cname in b4.CFGS:
        assert f"· {cname} · `{cid}` · 20 seed" in text
    # Thành phần lineage, khung nhìn sạch, phép thử độ nhạy, cách hoàn tác, pin đều có mặt (§24.2).
    joined = " ".join(n for n, _, _ in b4.COMPONENTS)
    for key in (
        "Lineage theo cột",
        "Phép thử độ nhạy",
        "Khung nhìn sạch",
        "loại dòng",
        "Pin làm lối lùi",
    ):
        assert key in joined
