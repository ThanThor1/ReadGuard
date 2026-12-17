"""Thực nghiệm 2026-11-18 (KE_HOACH_THUC_NGHIEM.md): kịch bản, nhãn, độ đo trên số dựng tay. Không cần Docker."""

import inspect
import math

import pandas as pd
import pytest

from bench import BENCH_DIR
from bench.config import config_reports
from bench.run import RunRecorder
from bench.thuc_nghiem import bao_cao as BC
from bench.thuc_nghiem import do_luong as D
from bench.thuc_nghiem import kich_ban as K
from readguard import schema as S
from readguard.gate import deviation as dv
from readguard.gate.lineage import columns_read


def test_kich_ban_theo_seed_trong_mien_va_tat_dinh():
    for seed in K.SEEDS:
        s, w = K.rut(seed)
        assert K.S_MIN <= s <= K.S_MAX and w in K.W_CHOICES
        assert K.rut(seed) == (s, w)


@pytest.mark.parametrize("nh", K.NHANH, ids=lambda n: n.id)
def test_cua_so_nam_tron_trong_so_lo(nh):
    """Cửa sổ S … F + 5 không bị cắt ở mọi seed (mục 1, 3a của kế hoạch)."""
    for seed in K.SEEDS:
        cfg = K.cau_hinh(nh, seed)
        s, w = cfg.drift.start_batch, cfg.drift.duration
        assert s + w + K.TAIL <= cfg.n_batches
        assert K.cua_so(cfg) == (s, s + w + K.TAIL)
        assert cfg.fix_batch == s + w and cfg.drift.rate == K.RATE


def test_nhan_bao_cao_khop_lineage():
    """(b) ∪ (c) của một cột đúng bằng các báo cáo đọc cột đó; còn lại là (a)."""
    reps = config_reports(K.cau_hinh(K.BY_ID["tn2_unit"], 0))
    sch = {t: dict(S.COLS[t]) for t in S.LOGGED_TABLES}
    nhan = D.nhan()
    for col in ("l_returnflag", "l_extendedprice", "l_discount"):
        readers = {r.id for r in reps if (S.MONITORED_TABLE, col) in columns_read(r.sql, sch)}
        assert set(nhan[col]) == readers, col
    assert nhan["l_returnflag"]["nonreturned_lines"] == "b"
    assert sum(v == "b" for c in nhan.values() for v in c.values()) == 1


def test_lech_khong_cat():
    a, b = [{"v": 3000.0}], [{"v": 3.0}]
    assert dv.deviation_rows(a, b, "scalar", ()) == 1.0
    assert D.lech_khong_cat(a, b, "scalar", ()) == pytest.approx(999.0)
    g1, g2 = [{"k": "A", "v": 1.0}], [{"k": "A", "v": 1.0}, {"k": "X", "v": 2.0}]
    assert D.lech_khong_cat(g1, g2, "grouped", ("k",)) == 1.0
    assert D.lech_khong_cat([{"v": 1.02}], [{"v": 1.0}], "scalar", ()) == pytest.approx(0.02)


def _cap(rows):
    base = {"nhanh": "x", "seed": 0, "cach": "c", "tau": 0.0, "lech_hien_khong_cat": 0.0}
    return pd.DataFrame([{**base, **r} for r in rows])


def test_chi_so_tren_so_dung_tay():
    cap = _cap(
        [
            # báo cáo (c): đang giữ số cũ 2 lô, lệch đáp án 5% có nhãn
            dict(
                report_id="r1",
                nhan="c",
                batch=10,
                read_batch=8,
                labeled=True,
                lech_hien=0.05,
                lech_goc=0.3,
                can_thiep="giu_so_cu",
            ),
            # báo cáo (c): hiện số hiện tại lệch 2%, không nhãn
            dict(
                report_id="r1",
                nhan="c",
                batch=11,
                read_batch=11,
                labeled=False,
                lech_hien=0.02,
                lech_goc=0.02,
                can_thiep="",
            ),
            # báo cáo (b): khung nhìn sạch trong khi số gốc đúng → can thiệp nhầm
            dict(
                report_id="r2",
                nhan="b",
                batch=10,
                read_batch=10,
                labeled=True,
                lech_hien=0.0,
                lech_goc=0.0,
                can_thiep="khung_nhin_sach",
            ),
            # báo cáo (a): bỏ dòng trong khi số gốc đúng → can thiệp nhầm, không tính vào độ cũ / số sai
            dict(
                report_id="r3",
                nhan="a",
                batch=10,
                read_batch=10,
                labeled=False,
                lech_hien=0.5,
                lech_goc=0.0,
                can_thiep="bo_dong",
            ),
        ]
    )
    m = D.chi_so(cap)
    assert m["do_cu"] == pytest.approx(2 / 3)
    assert m["so_sai_hien_thi"] == 2 and m["so_sai_khong_nhan"] == 1
    assert m["sai_so"] == pytest.approx(0.035)
    assert m["can_thiep_nham_giu_so_cu"] == 0
    assert m["can_thiep_nham_khung_nhin_sach"] == 1 and m["can_thiep_nham_bo_dong"] == 1
    assert m["can_thiep_nham_tong"] == 2


def test_khong_ap_dung():
    cap = _cap(
        [
            dict(
                report_id="r3",
                nhan="a",
                batch=10,
                read_batch=10,
                labeled=False,
                lech_hien=0.0,
                lech_goc=0.0,
                can_thiep="",
            )
        ]
    )
    m = D.chi_so(cap)
    assert math.isnan(m["do_cu"]) and math.isnan(m["sai_so"]) and math.isnan(m["so_sai_hien_thi"])
    assert BC.fmt((math.nan, math.nan), "sai_so") == BC.KHONG_AD
    assert BC.fmt(BC.mean_ci(pd.Series([1.0, 3.0])), "do_cu") == "2.00 ± 12.71"


def test_nguong_epsilon():
    assert not D._gt(0.01) and D._gt(0.0101)


def test_drop_all_mac_dinh_tat():
    assert inspect.signature(RunRecorder).parameters["drop_all"].default is False


def test_quy_tac_ket_luan():
    assert BC.ket_luan_rule_thap_hon((-1.0, 0.5)) == "đúng"
    assert BC.ket_luan_rule_thap_hon((-1.0, 1.5)) == "không kết luận được"
    assert BC.ket_luan_rule_thap_hon((-1.36, 0.0)) == "đúng"


def test_bang_tlc_tren_so_dung_tay():
    cap = pd.DataFrame(
        [
            dict(
                bien_the="truoc",
                cach="cb_branch",
                tau=0.01,
                report_id="r",
                batch=5,
                mode="hold",
                labeled=True,
                read_batch=4,
                lech_hien=0.2,
                pham_vi=True,
            ),
            dict(
                bien_the="truoc",
                cach="drop_write",
                tau=0.01,
                report_id="r",
                batch=5,
                mode="drop",
                labeled=False,
                read_batch=5,
                lech_hien=0.2,
                pham_vi=True,
            ),
            dict(
                bien_the="truoc",
                cach="drop_write",
                tau=0.01,
                report_id="s",
                batch=5,
                mode="drop",
                labeled=False,
                read_batch=5,
                lech_hien=0.0,
                pham_vi=False,
            ),
        ]
    )
    t = BC.tlc_bang(cap).set_index("cach")
    assert (
        t.loc["cb_branch", "cu"],
        t.loc["cb_branch", "che"],
        t.loc["cb_branch", "sai_khong_nhan"],
    ) == (1, 1, 0)
    assert (t.loc["drop_write", "can_thiep"], t.loc["drop_write", "che"]) == (2, 1)
    assert t.loc["drop_write", "sai_khong_nhan"] == 1


def test_file_nhan_khong_nam_trong_reports():
    assert D.NHAN_FILE.parent == BENCH_DIR and not (BENCH_DIR / "reports" / "nhan.yaml").exists()
