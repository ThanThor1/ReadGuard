"""Kiểm thử M1 (SPEC §5.5)."""

import hashlib

import pytest

from bench.config import Config, DriftSpec
from bench.gen.streams import generate_logs
from readguard import schema as S

NV = DriftSpec(
    type="new_value",
    column="l_returnflag",
    start_batch=4,
    duration=3,
    rate=0.5,
    params={"new_value": "X", "true_value": "R"},
)


def _cfg(drift: DriftSpec, update_frac: float = 0.3) -> Config:
    cfg = Config(id="t", sf=0.01, n_batches=10, drift=drift)
    cfg.stream.update_frac = update_frac
    return cfg


def _hashes(files) -> dict[str, str]:
    return {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files}


@pytest.fixture(scope="module")
def nv_con():
    return generate_logs(_cfg(NV), seed=3)


def test_cung_seed_log_giong_het_byte(tmp_path):
    from bench.gen.streams import export_logs

    a = export_logs(generate_logs(_cfg(NV), seed=3), tmp_path / "a")
    b = export_logs(generate_logs(_cfg(NV), seed=3), tmp_path / "b")
    assert _hashes(a) == _hashes(b)
    c = export_logs(generate_logs(_cfg(NV), seed=4), tmp_path / "c")
    assert _hashes(a) != _hashes(c)


def test_khong_drift_hai_luong_giong_het():
    con = generate_logs(_cfg(DriftSpec(type="none")), seed=1)
    for t in S.LOGGED_TABLES:
        diff = con.execute(
            f"SELECT COUNT(*) FROM (SELECT * FROM {S.log_table('clean', t)} "
            f"EXCEPT ALL SELECT * FROM {S.log_table('dirty', t)})"
        ).fetchone()[0]
        assert diff == 0
    assert con.execute("SELECT COUNT(*) FROM truth_events").fetchone()[0] == 0


def test_nhan_that_chi_tu_lo_bat_dau(nv_con):
    rows = nv_con.execute(
        "SELECT MIN(l._batch_id), COUNT(*) FROM truth_events t "
        "JOIN dirty_lineitem_log l USING (_lsn)"
    ).fetchone()
    assert rows[1] > 0 and rows[0] >= NV.start_batch


def test_nhan_that_dung_bang_cot_khac_nhau(nv_con):
    # Một sự kiện là nhãn thật khi và chỉ khi cột giám sát của nó khác luồng sạch ở cùng _lsn.
    for c in S.MONITORED:
        diff = nv_con.execute(
            f"SELECT COUNT(*) FROM clean_lineitem_log a JOIN dirty_lineitem_log b USING (_lsn) "
            f"WHERE b._op <> 'd' AND a.{c} IS DISTINCT FROM b.{c}"
        ).fetchone()[0]
        n = nv_con.execute(
            f"SELECT COUNT(*) FROM truth_events WHERE column_name = '{c}'"
        ).fetchone()[0]
        assert diff == n


def test_lsn_duy_nhat_tang_nghiem_ngat_va_c_dau_tien(nv_con):
    for s in S.STREAMS:
        for t in S.LOGGED_TABLES:
            log = S.log_table(s, t)
            n, nd, bad_order = nv_con.execute(
                f"SELECT COUNT(*), COUNT(DISTINCT _lsn), "
                f"COUNT(*) FILTER (WHERE _lsn <= prev) FROM ("
                f"SELECT _lsn, lag(_lsn) OVER (ORDER BY _batch_id, _lsn) AS prev FROM {log})"
            ).fetchone()
            assert n == nd and bad_order == 0
            keys = ", ".join(S.KEYS[t])
            bad = nv_con.execute(
                f"SELECT COUNT(*) FROM {log} e JOIN (SELECT {keys}, MIN(_lsn) AS first_c FROM {log} "
                f"WHERE _op = 'c' GROUP BY {keys}) f USING ({keys}) WHERE e._lsn < f.first_c"
            ).fetchone()[0]
            orphan = nv_con.execute(
                f"SELECT COUNT(*) FROM {log} e WHERE _op <> 'c' AND NOT EXISTS ("
                f"SELECT 1 FROM {log} c WHERE c._op = 'c' AND "
                + " AND ".join(f"c.{k} = e.{k}" for k in S.KEYS[t])
                + ")"
            ).fetchone()[0]
            assert bad == 0 and orphan == 0
    # Hai luồng dùng cùng một chuỗi _lsn.
    for t in S.LOGGED_TABLES:
        assert (
            nv_con.execute(
                f"SELECT COUNT(*) FROM (SELECT _lsn, _op, _batch_id FROM {S.log_table('clean', t)} "
                f"EXCEPT SELECT _lsn, _op, _batch_id FROM {S.log_table('dirty', t)})"
            ).fetchone()[0]
            == 0
        )


def test_ap_toan_bo_log_sach_so_don_bang_n0(nv_con):
    from readguard.state.reference import current_sql

    n0 = nv_con.execute("SELECT COUNT(*) FROM clean_orders_log WHERE _batch_id = 0").fetchone()[0]
    n = nv_con.execute(f"SELECT COUNT(*) FROM ({current_sql('clean', 'orders', 10)})").fetchone()[0]
    assert n == n0
    assert nv_con.execute("SELECT COUNT(*) FROM clean_cur_orders").fetchone()[0] == n0
