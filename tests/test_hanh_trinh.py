"""Hành trình của một sự cố, kể bằng test: đọc file này để nắm hệ thống làm gì từ đầu tới cuối.

Kịch bản `base_new_value` (SF 0.01): từ lô 10, mọi lần trả hàng 'R' bị ghi thành 'X' trong 5 lô (drift new_value trên
`l_returnflag`). Đội nguồn sửa dữ liệu ở lô F = 10 + 5 + 5 = 20. Bộ phát hiện là oracle hoàn hảo.

Ta theo dõi hai báo cáo:
- `return_rate` = tỉ lệ dòng 'R': đọc cột bị lỗi, nên bị ảnh hưởng;
- `line_count` = COUNT(*): không đọc cột nào, không bao giờ bị ảnh hưởng.

Và so chiến lược chính `gate_revert_event` với `nothing` (không làm gì).
"""

import pandas as pd
import pytest

from cg.bench.configs import base_new_value
from cg.bench.replay import DEFAULT_COMBO, RunLog
from cg.overview import replay_seed, run_one

START, FIX = 10, 20
GATE, NOTHING = "gate_revert_event", "nothing"


@pytest.fixture(scope="module")
def story(tmp_path_factory):
    cfg = base_new_value()
    cfg.sf, cfg.n_batches = 0.01, 25
    out = run_one(cfg, 0, tmp_path_factory.mktemp("hanh_trinh"), cache_dir=None)
    rows, trace = replay_seed(RunLog(out), combos=[DEFAULT_COMBO], trace=DEFAULT_COMBO)
    incidents = pd.read_parquet(out / "incidents.parquet")
    return incidents, trace.set_index(["strategy", "report_id", "batch"]), pd.DataFrame(rows)


def mode(trace, strategy, report, batch) -> str:
    return trace.loc[(strategy, report, batch), "mode"]


def test_1_truoc_drift_moi_bao_cao_hien_so_hien_tai(story):
    """Lô 1–9: chưa có sự cố nào, cổng để mọi báo cáo chạy trên dữ liệu đầy đủ."""
    incidents, trace, _ = story
    assert incidents[incidents.batch < START].empty
    gate = trace.loc[GATE]
    assert set(gate[gate.index.get_level_values("batch") < START]["mode"]) == {"full"}


def test_2_drift_bat_dau_bo_phat_hien_mo_su_co(story):
    """Lô 10: oracle đánh dấu các sự kiện 'X' và mở một sự cố new_value trên l_returnflag, mức chắc chắn exact."""
    incidents, _, _ = story
    first = incidents[incidents.batch == START]
    assert list(first.column) == ["l_returnflag"]
    assert list(first.drift_type) == ["new_value"]
    assert list(first.certainty) == ["exact"]
    assert list(first.start_batch) == [START]


def test_3_bao_cao_doc_cot_loi_duoc_hien_tren_khung_nhin_sach(story):
    """Trong lúc sự cố mở: return_rate đọc l_returnflag. Các cách hiểu 'X' (là A, N, R, hay bỏ dòng) cho tỉ lệ khác
    nhau, nên không `pass`. Oracle đánh dấu đủ mọi dòng lỗi (phần dư 0), nên cổng hiện số trên khung nhìn sạch."""
    _, trace, _ = story
    for b in range(START, FIX):
        assert mode(trace, GATE, "return_rate", b) == "clean"


def test_4_bao_cao_khong_doc_cot_loi_khong_bi_dong_toi(story):
    """line_count không đọc cột nào (lineage), nên luôn chạy trên dữ liệu đầy đủ, kể cả khi có sự cố."""
    _, trace, _ = story
    assert {mode(trace, GATE, "line_count", b) for b in range(0, 26)} == {"full"}


def test_5_doi_nguon_sua_xong_su_co_dong_dung_lo_F(story):
    """Lô 20: đội nguồn đưa mọi dòng 'X' về giá trị đúng; không còn dòng nghi lỗi, sự cố đóng ngay ở lô đó."""
    incidents, _, _ = story
    closed = incidents[incidents.end_batch.notna()]
    assert list(closed.end_batch) == [FIX]


def test_6_sau_khi_dong_bao_cao_tro_lai_so_hien_tai(story):
    """Từ lô 21: không còn sự cố mở, return_rate trở lại chế độ full."""
    _, trace, _ = story
    assert {mode(trace, GATE, "return_rate", b) for b in range(FIX + 1, 26)} == {"full"}


def test_7_khong_lam_gi_thi_nguoi_doc_thay_so_sai_khong_canh_bao(story):
    """Kết quả: `nothing` để người đọc thấy số sai mà không có nhãn nào; cổng không để lọt cặp nào như vậy."""
    _, _, rows = story
    wu = rows[rows.metric == "wrong_unlabeled"].set_index("strategy")["value"]
    assert wu[NOTHING] > 0
    assert wu[GATE] == 0
