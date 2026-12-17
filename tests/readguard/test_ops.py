"""M12 (SPEC §19): nhật ký thao tác, áp dụng ở lô kế tiếp, lớp ghi đè theo chữ ký lỗi. Không cần benchmark."""

from datetime import UTC, datetime, timedelta

import duckdb
import pytest

from readguard import schema as S
from readguard.cli import main
from readguard.detect.base import Incident, IncidentStats
from readguard.gate.decide import Decision
from readguard.ops import actions as A
from readguard.ops.override import Overrides, accepted_ids, accepted_note
from readguard.ops.signature import Signature

T0 = datetime(2026, 11, 9, 8, 0, tzinfo=UTC)
SIG_X = Signature("lineitem", "l_returnflag", "new_value", ("X",))
INC = Incident(
    "l_returnflag@10",
    "lineitem",
    "l_returnflag",
    "new_value",
    10,
    None,
    "exact",
    {"known_values": ["A", "N", "R"]},
)
UNIT = Incident("l_extendedprice@4", "lineitem", "l_extendedprice", "unit", 4, None, "high", {})
STATS = {
    INC.incident_id: IncidentStats(False, 3, 0, 0, 0),
    UNIT.incident_id: IncidentStats(False, 2, 0, 0, 0),
}


def at(minutes: int) -> datetime:
    return T0 + timedelta(minutes=minutes)


@pytest.fixture
def store(tmp_path):
    return A.DuckActions(tmp_path / "actions.duckdb")


def state_con(values: list[str]):
    """Trạng thái cổng tối thiểu: dirty_cur_lineitem với các dòng mang cờ nghi lỗi ở l_returnflag."""
    con = duckdb.connect()
    con.execute(S.ddl(S.cur_table("dirty", "lineitem"), S.cur_cols("dirty", "lineitem")))
    for k, v in enumerate(values):
        con.execute(
            "INSERT INTO dirty_cur_lineitem (l_orderkey, l_linenumber, l_returnflag, "
            "_sus_l_returnflag, _sus_l_extendedprice, _sus_l_discount) VALUES (?, 1, ?, ?, false, false)",
            [k, v, v not in ("A", "N", "R")],
        )
    return con


# ---- nhật ký thao tác -------------------------------------------------------------------------------------------
def test_xac_nhan_hai_lan_chi_mot_ban_ghi(store):
    a1, new1 = A.request(store, INC.incident_id, "accept", "Lan", "mã trả hàng mới", at(0))
    a2, new2 = A.request(store, INC.incident_id, "accept", "Lan", "bấm lại", at(1))
    assert new1 and not new2 and a2 == a1
    assert len(store.read()) == 1
    # Đã áp dụng rồi, xác nhận lần nữa vẫn không ghi thêm.
    A.apply_pending(store, 13, lambda i: SIG_X)
    _, new3 = A.request(store, INC.incident_id, "accept", "Minh", "lần nữa", at(2))
    assert not new3 and len(store.read()) == 2


def test_thieu_ten_hay_ly_do_hay_mo_lai_khi_chua_xac_nhan_la_loi(store):
    with pytest.raises(ValueError, match="lý do"):
        A.request(store, INC.incident_id, "accept", "Lan", "  ")
    with pytest.raises(ValueError, match="tên"):
        A.request(store, INC.incident_id, "accept", "", "lý do")
    with pytest.raises(ValueError, match="chưa được xác nhận"):
        A.request(store, INC.incident_id, "reopen", "Lan", "nhầm")
    assert store.read() == []


def test_hieu_luc_tu_lo_ke_tiep_va_khong_sua_nguoc(store):
    A.request(store, INC.incident_id, "accept", "Lan", "mã mới", at(0))
    assert A.accepted_at(store.read(), 12) == {}  # chưa áp dụng: chưa có hiệu lực ở lô nào
    rows = A.apply_pending(store, 13, lambda i: SIG_X)
    assert [(r.effective_batch, r.outcome) for r in rows] == [(13, "applied")]
    log = store.read()
    assert A.accepted_at(log, 12) == {}  # lô trước hiệu lực không đổi
    acc = A.accepted_at(log, 13)[INC.incident_id]
    assert (acc.since, acc.signature, acc.actor) == (13, SIG_X, "Lan")
    assert A.apply_pending(store, 14, lambda i: SIG_X) == []  # không còn gì chờ


def test_thao_tac_den_trong_luc_dang_xu_ly_lo_cho_lo_sau(store):
    """Dịch vụ áp dụng ở đầu lô 13; yêu cầu ghi trong lúc lô 13 đang chạy có hiệu lực từ lô 14."""
    A.apply_pending(store, 13, lambda i: SIG_X)  # đầu lô 13: chưa có gì
    A.request(store, INC.incident_id, "accept", "Lan", "giữa lô", at(0))  # lô 13 đang chạy
    assert A.accepted_at(store.read(), 13) == {}
    assert [r.effective_batch for r in A.pending(store.read())] == [None]
    A.apply_pending(store, 14, lambda i: SIG_X)
    assert A.accepted_at(store.read(), 14)[INC.incident_id].since == 14


def test_xac_nhan_roi_mo_lai_truoc_cung_mot_lo_ghi_du_ca_hai(store):
    A.request(store, INC.incident_id, "accept", "Lan", "mã mới", at(0))
    A.request(store, INC.incident_id, "reopen", "Minh", "bấm nhầm", at(1))
    rows = A.apply_pending(store, 13, lambda i: SIG_X)
    assert [(r.action, r.outcome, r.effective_batch) for r in rows] == [
        ("accept", "applied", 13),
        ("reopen", "applied", 13),
    ]
    assert A.accepted_at(store.read(), 13) == {}
    assert len(store.read()) == 4


def test_mo_lai_co_hieu_luc_tu_lo_ke_tiep(store):
    A.request(store, INC.incident_id, "accept", "Lan", "mã mới", at(0))
    A.apply_pending(store, 13, lambda i: SIG_X)
    A.request(store, INC.incident_id, "reopen", "Minh", "không phải mã mới", at(5))
    A.apply_pending(store, 16, lambda i: SIG_X)
    log = store.read()
    assert set(A.accepted_at(log, 15)) == {INC.incident_id}
    assert A.accepted_at(log, 16) == {}


def test_su_co_khong_ton_tai(store):
    A.request(store, "l_discount@3", "accept", "Lan", "?", at(0))
    (r,) = A.apply_pending(store, 5, lambda i: None)
    assert r.outcome == "unknown_incident" and A.accepted_at(store.read(), 5) == {}


def test_khoi_dong_lai_giu_trang_thai(store, tmp_path):
    A.request(store, INC.incident_id, "accept", "Lan", "mã mới", at(0))
    A.apply_pending(store, 13, lambda i: SIG_X)
    again = A.DuckActions(tmp_path / "actions.duckdb")  # tiến trình mới, cùng file
    assert A.accepted_at(again.read(), 20)[INC.incident_id].signature == SIG_X


def test_thu_lai_khi_xung_dot_co_gioi_han():
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise A.Conflict("tiến trình khác vừa ghi")
        return "ok"

    assert A.with_retry(flaky, wait=0) == "ok" and len(calls) == 3

    def always():
        raise A.Conflict("mãi xung đột")

    with pytest.raises(A.Conflict):
        A.with_retry(always, tries=3, wait=0)


def test_bang_chua_co_la_khong_co_thao_tac(tmp_path):
    assert A.DuckActions(tmp_path / "khong_co.duckdb").read() == []


# ---- lớp ghi đè -------------------------------------------------------------------------------------------------
def overrides(store, con, B, sigs: dict[str, Signature]):
    for k, (iid, _) in enumerate(sigs.items()):
        A.request(store, iid, "accept", "Lan", "hợp lệ", at(k))
    ov = Overrides(store, con)
    ov.begin(B, [INC, UNIT])
    return ov


def test_khong_co_thao_tac_thi_giu_nguyen(store):
    ov = Overrides(store, state_con(["X"]))
    ov.begin(13, [INC])
    incs = [INC]
    v = ov.view(13, incs, STATS)
    assert v.incidents is incs and v.stats is STATS
    d = Decision("r", 13, "full", 13, None, None, None, "")
    assert ov.annotate(v, d, {("lineitem", "l_returnflag")}) is d


def test_chu_ky_khop_thi_bo_qua(store):
    con = state_con(["R", "X", "X"])
    ov = overrides(store, con, 13, {INC.incident_id: SIG_X})
    v = ov.view(13, [INC, UNIT], STATS)
    assert [i.incident_id for i in v.incidents] == [UNIT.incident_id]
    assert accepted_ids(v, {("lineitem", "l_returnflag")}) == [INC.incident_id]
    assert accepted_ids(v, {("lineitem", "l_quantity")}) == []


def test_gia_tri_la_moi_la_loi_moi(store):
    """Đã xác nhận 'X'; 'Y' xuất hiện ở lô 15 → sự cố dẫn xuất l_returnflag@10#15, giữ mã qua các lô sau."""
    con = state_con(["X"])
    ov = overrides(store, con, 13, {INC.incident_id: SIG_X})
    assert ov.view(14, [INC], STATS).incidents == []
    con.execute(
        "INSERT INTO dirty_cur_lineitem (l_orderkey, l_linenumber, l_returnflag, "
        "_sus_l_returnflag) VALUES (99, 1, 'Y', true)"
    )
    v15 = ov.view(15, [INC], STATS)
    (d,) = v15.incidents
    assert (d.incident_id, d.start_batch, d.column) == ("l_returnflag@10#15", 15, "l_returnflag")
    assert v15.derived == {"l_returnflag@10#15": ["Y"]}
    assert v15.stats[d.incident_id] == STATS[INC.incident_id]
    assert ov.view(16, [INC], STATS).incidents[0].incident_id == "l_returnflag@10#15"


def test_xac_nhan_su_co_dan_xuat(store):
    con = state_con(["X", "Y"])
    A.request(store, INC.incident_id, "accept", "Lan", "X hợp lệ", at(0))
    A.apply_pending(store, 13, lambda i: SIG_X)
    A.request(store, "l_returnflag@10#15", "accept", "Lan", "Y cũng hợp lệ", at(1))
    ov = Overrides(store, con)
    ov.begin(17, [INC])
    acc = ov.accepted["l_returnflag@10#15"]
    assert acc.signature.values == ("X", "Y") and acc.since == 17
    assert ov.view(17, [INC], STATS).incidents == []


def test_doi_don_vi_bo_qua_ca_su_co_ke_ca_ma_moi(store):
    con = state_con([])
    sig = Signature("lineitem", "l_extendedprice", "unit")
    ov = overrides(store, con, 6, {UNIT.incident_id: sig})
    later = Incident(
        "l_extendedprice@9", "lineitem", "l_extendedprice", "unit", 9, None, "high", {}
    )
    assert ov.view(9, [later], {later.incident_id: STATS[UNIT.incident_id]}).incidents == []


def test_nhan_kiem_tra_sql_trong_k_lo(store):
    con = state_con(["X"])
    ov = overrides(store, con, 13, {INC.incident_id: SIG_X})
    reads = {("lineitem", "l_returnflag")}
    labels = {}
    for B in range(13, 20):
        v = ov.view(B, [INC], STATS)
        d = ov.annotate(v, Decision("r", B, "full", B, None, None, None, ""), reads)
        labels[B] = d.label
    note = "Giá trị 'X' được xác nhận hợp lệ từ lô 13. Kiểm tra SQL báo cáo có cần xử lý giá trị này không."
    assert all(labels[B] == note for B in range(13, 18))
    assert labels[18] == labels[19] == ""
    assert accepted_note(ov.accepted[INC.incident_id]) == note


# ---- lệnh -------------------------------------------------------------------------------------------------------
def test_lenh_cli_idempotent(tmp_path, capsys):
    p = str(tmp_path / "a.duckdb")
    argv = [
        "incident",
        "accept",
        INC.incident_id,
        "--by",
        "Lan",
        "--reason",
        "mã mới",
        "--store",
        p,
    ]
    assert main(argv) == 0 and main(argv) == 0
    out = capsys.readouterr().out
    assert "Đã ghi" in out and "Đã có sẵn" in out
    assert len(A.DuckActions(p).read()) == 1
    assert (
        main(["incident", "reopen", "l_discount@1", "--by", "a", "--reason", "b", "--store", p])
        == 2
    )


# ---- giá trị mới đến giữa lúc web kiểm và lúc dịch vụ áp dụng ----------------------------------------------------
def test_gia_tri_moi_den_sau_khi_bam_khong_duoc_xac_nhan(store):
    """Lô 12: trang hiện 'X', người vận hành bấm (web đã kiểm: khớp). Trước khi dịch vụ áp dụng ở đầu lô 13, lô kế
    tiếp đã đưa 'Y' vào dữ liệu. Dịch vụ chỉ xác nhận 'X'; 'Y' vẫn là lỗi (sự cố dẫn xuất)."""
    con = state_con(["X"])
    A.request(store, INC.incident_id, "accept", "Lan", "mã mới", at(0), seen_values=["X"])
    (req,) = store.read()
    assert req.seen_values_json == '["X"]'
    con.execute(
        "INSERT INTO dirty_cur_lineitem (l_orderkey, l_linenumber, l_returnflag, "
        "_sus_l_returnflag) VALUES (99, 1, 'Y', true)"
    )
    ov = Overrides(store, con)
    ov.begin(13, [INC])  # chữ ký tính trên trạng thái hiện có cả 'X' lẫn 'Y'
    assert ov.accepted[INC.incident_id].signature.values == ("X",)
    v = ov.view(13, [INC], STATS)
    assert [i.incident_id for i in v.incidents] == ["l_returnflag@10#13"]
    assert v.derived == {"l_returnflag@10#13": ["Y"]}


def test_khong_ghi_gia_tri_thi_lay_theo_trang_thai(store):
    """Yêu cầu không kèm giá trị (cách cũ): chữ ký lấy mọi giá trị lạ đang mang cờ lúc áp dụng."""
    con = state_con(["X", "Y"])
    A.request(store, INC.incident_id, "accept", "Lan", "mã mới", at(0))
    ov = Overrides(store, con)
    ov.begin(13, [INC])
    assert ov.accepted[INC.incident_id].signature.values == ("X", "Y")


def test_bang_thao_tac_cu_duoc_them_cot(tmp_path):
    """Bảng `incident_actions` tạo trước khi có `seen_values_json`: đọc được, ghi tiếp được."""
    import duckdb as _duckdb

    path = tmp_path / "cu.duckdb"
    con = _duckdb.connect(str(path))
    old = ", ".join(f"{c} {t}" for c, t in A.ACTION_COLS if c != "seen_values_json")
    con.execute(f"CREATE TABLE incident_actions ({old})")
    con.execute(
        "INSERT INTO incident_actions VALUES ('a1', 'l_discount@3', 'accept', 'Lan', 'cũ', "
        "'2026-11-01T00:00:00.000000+00:00', NULL, NULL, NULL)"
    )
    con.close()
    st = A.DuckActions(path)
    assert [r.seen_values_json for r in st.read()] == [None]
    A.request(st, INC.incident_id, "accept", "Lan", "mới", at(0), seen_values=["X"])
    assert sorted(r.seen_values_json or "" for r in st.read()) == ["", '["X"]']
