"""M15 (SPEC §22): nghiên cứu trường hợp NYC TLC, trên mẫu nhỏ 1/400 đi kèm repo (không cần mạng, không cần Docker).

Mẫu nhỏ chỉ để kiểm đường đi của dữ liệu thật qua sản phẩm; số trong `demo/tlc/BAO_CAO_TLC.md` lấy từ mẫu 1/20.
"""

import duckdb
import pytest

from demo.tlc import data as D
from demo.tlc import report as R
from demo.tlc import study as S
from readguard import schema
from readguard.reports.registry import load_reports


@pytest.fixture(scope="module")
def base():
    return S.run(D.SMALL_SAMPLE, "contract", None)


@pytest.fixture(scope="module")
def operated():
    return S.run(D.SMALL_SAMPLE, "contract", 2)


def test_mau_nho_dung_cach_lay_mau():
    con = duckdb.connect()
    n, bad, lo, hi = con.execute(
        f"SELECT COUNT(*), COUNT(*) FILTER (WHERE trip_id % 10000000 % {D.SMALL_EVERY} <> 0), "
        f"min(tpep_pickup_datetime), max(tpep_pickup_datetime) FROM '{D.SMALL_SAMPLE}'"
    ).fetchall()[0]
    assert n == 80091 and bad == 0
    assert str(lo)[:7] == D.MONTHS[0] and str(hi)[:7] == D.MONTHS[-1]
    last = con.execute(f"SELECT max({D.batch_expr()}) FROM '{D.SMALL_SAMPLE}'").fetchall()[0][0]
    assert last == D.LAST_BATCH
    assert D.batch_start(0) == "2024-07-01" and D.batch_start(8) == "2024-09-19"


def test_cau_hinh_khong_bi_doi_sau_khi_chay(base):
    """`run` trả lại cấu hình đang dùng của tiến trình (test khác không bị ảnh hưởng)."""
    assert base.last_batch == D.LAST_BATCH and base.n_rows == 80091
    assert schema._cfg is None or schema._cfg.monitored_table != "trips"


def test_bo_phat_hien_mo_su_co_tren_du_lieu_that(base):
    """Không chèn lỗi nào: sự cố đến từ thay đổi có thật (mã hãng mới, ô trống biểu giá tăng)."""
    opened = dict(base.detector_opened)
    assert set(opened) == {"VendorID@19", "RatecodeID@25"}
    values = {v for incs in base.incidents.values() for i in incs for v in i[5]}
    assert values == {"6", "7"}
    assert not [i for incs in base.incidents.values() for i in incs if i[1] == "payment_type"]


def test_chi_bao_cao_doc_cot_loi_bi_dung_toi(base):
    reps = {r.id: r for r in load_reports(S.REPORTS)}
    untouched = {"so_chuyen", "doanh_thu", "gia_moi_dam", "ti_le_the"}
    for r in base.rows:
        if r.strategy == "gate" and r.report_id in untouched:
            assert r.mode == "full", (r.report_id, r.batch)
    hit = {r.report_id for r in base.rows if r.strategy == "gate" and r.mode != "full"}
    assert hit == set(reps) - untouched


def test_khung_nhin_sach_chi_bo_dong_cua_su_co_bao_cao_doc(base):
    """Lô cuối: `chuyen_theo_hang` (clean) thiếu đúng số chuyến của mã hãng lạ, không thiếu chuyến có RatecodeID
    trống (sự cố khác, báo cáo không đọc cột đó)."""
    L = base.last_batch
    full = base.full[("chuyen_theo_hang", L)]
    shown = base.shown[("gate", "chuyen_theo_hang", L)]
    row = next(
        r
        for r in base.rows
        if r.strategy == "gate" and r.report_id == "chuyen_theo_hang" and r.batch == L
    )
    assert row.mode == "clean"
    new = sum(r["n"] for r in full if r["VendorID"] not in (1.0, 2.0))
    assert new > 0 and sum(r["n"] for r in shown) == sum(r["n"] for r in full) - new
    assert {r["VendorID"] for r in shown} == {1.0, 2.0}


def test_cong_hien_so_cu_it_hon_cac_doi_chung(base):
    sm = S.summary(base)
    assert (
        sm["gate"]["stale_pairs"] < sm["cb_branch"]["stale_pairs"] < sm["wap_table"]["stale_pairs"]
    )
    assert (
        sm["gate"]["not_full"] == sm["cb_branch"]["not_full"]
    )  # cùng lineage: đụng tới cùng các cặp
    assert sm["wap_table"]["reports_ever_stale"] == 8  # cả bảng: mọi báo cáo bị giữ


def test_xac_nhan_theo_chu_ky_loi(operated):
    """Người vận hành xác nhận sau 2 lô: báo cáo về full kèm nhãn; mã hãng 7 đến sau phải xác nhận riêng."""
    acts = " | ".join(operated.actions)
    assert "accept VendorID@19" in acts and "accept RatecodeID@25" in acts
    labels = [
        r.label for r in operated.rows if r.strategy == "gate" and "xác nhận hợp lệ" in r.label
    ]
    assert any("Giá trị '6'" in x or "Giá trị '6', '7'" in x for x in labels)
    sm, sm0 = S.summary(operated), S.summary(S.run(D.SMALL_SAMPLE, "contract", None))
    assert sm["gate"]["stale_pairs"] <= sm0["gate"]["stale_pairs"]
    assert sm["cb_branch"]["staleness_max"] <= 2


def test_bao_cao_sinh_duoc_va_tat_dinh():
    a = R.markdown(D.SMALL_SAMPLE, D.SMALL_EVERY)
    assert a == R.markdown(D.SMALL_SAMPLE, D.SMALL_EVERY)
    for s in (
        "## 1. Thay đổi có thật",
        "Myle Technologies",
        "## 5. So ba cách làm",
        "## 8. Đọc kết quả",
    ):
        assert s in a
    assert "nan" not in a.lower().replace("nhãn", "")
