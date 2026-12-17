"""Kiểm thử bắt buộc của v2 (M9): đội nguồn sửa, chèn N/O, nhiễu giá, phần dư, hạn giữ đối xứng, view theo cột,
đóng sự cố khi precision thấp, cache (SPEC §5.5, §6.3, §7.4, §10.4, §11.5)."""

import hashlib
import io

import duckdb
import pandas as pd
import pyarrow as pa
import pytest

from bench.configs import base_new_value, base_unit
from bench.gen.initial import LOT0_TABLES, load_lot0
from bench.gen.streams import generate_logs
from bench.overview import replay_seed, run_one, simulate_batch
from bench.replay import RunLog
from bench.sim import Simulation
from readguard import schema as S
from readguard.state.views import create_hyp_view, hyp_variant, schema_of

SF = 0.01
HELD = {"clean", "pin", "hold"}


def _small(cfg, rate=None, **det):
    cfg.sf = SF
    if rate is not None:
        cfg.drift.rate = rate
    for k, v in det.items():
        setattr(cfg.detector, k, v)
    return cfg


def _nv(**kw):
    # SF 0.01 có ít lần "trả hàng"; tỉ lệ 0.5 để chắc chắn có dòng lỗi.
    return _small(base_new_value(), rate=0.5, **kw)


def _unit(**kw):
    return _small(base_unit(), **kw)


def _simulate(cfg, seed=0):
    sim = Simulation(cfg, seed, cache_dir=None)
    for b in range(cfg.n_batches + 1):
        simulate_batch(sim, b)
    return sim


# ---- C1: đội nguồn sửa dữ liệu ------------------------------------------------------------------
@pytest.mark.parametrize("mk", [_nv, _unit], ids=["new_value", "unit"])
def test_fix_dong_su_co_dung_lo_F(mk):
    cfg = mk()
    F = cfg.fix_batch
    assert F == cfg.drift.start_batch + cfg.drift.duration + cfg.drift.fix_after
    sim = _simulate(cfg)
    incs = sim.detector.closed + list(sim.detector.open.values())
    assert incs, "phải có sự cố"
    assert all(i.end_batch == F for i in incs), [(i.incident_id, i.end_batch) for i in incs]
    col = cfg.drift.column
    diff = sim.con.execute(
        f"SELECT COUNT(*) FROM dirty_cur_lineitem d JOIN clean_cur_lineitem c "
        f"USING (l_orderkey, l_linenumber) WHERE d.{col} IS DISTINCT FROM c.{col}"
    ).fetchone()[0]
    assert diff == 0


def _rows(con, stream: str, table: str, where: str = "") -> list[tuple]:
    cols = ", ".join(c for c, _ in S.log_cols(table) if c != "_lsn")
    log = S.log_table(stream, table)
    return con.execute(f"SELECT {cols} FROM {log} {where} ORDER BY _lsn").fetchall()


def test_fix_khong_doi_thao_tac_thuong():
    a_cfg, b_cfg = _nv(), _nv()
    b_cfg.drift.fix_after = None
    F = a_cfg.fix_batch
    a = generate_logs(a_cfg, seed=1)
    b = generate_logs(b_cfg, seed=1)
    # Trước lô F: mọi sự kiện (kể cả _lsn) giống hệt nhau ở cả hai luồng.
    for s in S.STREAMS:
        for t in S.LOGGED_TABLES:
            q = f"SELECT * FROM {S.log_table(s, t)} WHERE _batch_id < {F} ORDER BY _lsn"
            assert a.execute(q).fetchall() == b.execute(q).fetchall()
    # Sự kiện sửa = sự kiện của lô F có _lsn lớn hơn sự kiện thường cuối cùng của lô F.
    last = b.execute(
        "SELECT MAX(_lsn) FROM (SELECT _lsn FROM clean_lineitem_log WHERE _batch_id = ? "
        "UNION ALL SELECT _lsn FROM clean_orders_log WHERE _batch_id = ?)",
        [F, F],
    ).fetchone()[0]
    n_fix = a.execute(
        "SELECT COUNT(*) FROM clean_lineitem_log WHERE _batch_id = ? AND _lsn > ?", [F, last]
    ).fetchone()[0]
    assert n_fix > 0
    assert (
        a.execute(
            "SELECT COUNT(*) FROM clean_orders_log WHERE _batch_id = ? AND _lsn > ?", [F, last]
        ).fetchone()[0]
        == 0
    )
    keep = f"WHERE NOT (_batch_id = {F} AND _lsn > {last})"
    for t in S.LOGGED_TABLES:
        assert _rows(a, "clean", t, keep) == _rows(b, "clean", t)
    # Sự kiện sửa không vào truth_events.
    assert (
        a.execute(
            "SELECT COUNT(*) FROM truth_events t JOIN dirty_lineitem_log l USING (_lsn) "
            "WHERE l._batch_id = ? AND l._lsn > ?",
            [F, last],
        ).fetchone()[0]
        == 0
    )


# ---- C3, C4: chèn N/O, nhiễu giá --------------------------------------------------------------
@pytest.fixture(scope="module")
def unit_logs():
    return generate_logs(_unit(), seed=2)


def test_chen_luon_N_O(unit_logs):
    for s in S.STREAMS:
        bad, n = unit_logs.execute(
            f"SELECT COUNT(*) FILTER (WHERE NOT (l_returnflag = 'N' AND l_linestatus = 'O')), "
            f"COUNT(*) FROM {S.log_table(s, 'lineitem')} WHERE _op = 'c' AND _batch_id > 0"
        ).fetchone()
        assert n > 0 and bad == 0


def test_nhieu_gia(unit_logs):
    sd = unit_logs.execute(
        "SELECT stddev_samp(CAST(l.l_extendedprice AS DOUBLE) / "
        "(CAST(l.l_quantity AS DOUBLE) * CAST(p.p_retailprice AS DOUBLE))) "
        "FROM clean_lineitem_log l JOIN main.part p ON p.p_partkey = l.l_partkey "
        "WHERE l._op = 'c' AND l._batch_id > 0"
    ).fetchone()[0]
    assert sd > 0.05


# ---- C5: phần dư ----------------------------------------------------------------------------------
def _replay(cfg, tmp_path, combo):
    out = run_one(cfg, 0, tmp_path, cache_dir=None)
    log = RunLog(out)
    _, trace = replay_seed(log, combos=[combo], trace=combo)
    return log, trace


def test_residual_ve_pin(tmp_path):
    cfg = _unit(event_recall=0.7)
    combo = (0.0, 1, 0.0, 0.0, "default", None)
    log, trace = _replay(cfg, tmp_path, combo)
    inc = pd.read_parquet(log.dir / "incidents.parquet")
    res_batches = set(inc[(inc.residual > 0) & inc.end_batch.isna()].batch)
    assert res_batches
    assert (inc.certainty == "high").all()  # không còn hạ mức chắc chắn theo p, r
    g = trace[(trace.strategy == "gate_revert") & (trace.report_id == "rev_total")]
    modes = dict(zip(g.batch, g["mode"], strict=True))
    assert any(modes[b] == "pin" for b in res_batches)
    assert not any(modes[b] == "clean" for b in res_batches)


# ---- C2: hạn giữ đối xứng ---------------------------------------------------------------------------
def test_max_hold_doi_xung(tmp_path):
    cfg = _nv()
    combo = (0.0, 1, 0.0, 0.0, "default", 3)
    _, trace = _replay(cfg, tmp_path, combo)
    for strat in ("cb_branch", "gate_revert"):
        g = trace[(trace.strategy == strat) & (trace.report_id == "return_rate")].sort_values(
            "batch"
        )
        modes = list(g["mode"])
        first = next(i for i, m in enumerate(modes) if m in HELD)
        assert all(m in HELD for m in modes[first : first + 3]), (strat, modes)
        assert modes[first + 3] == "warn", (strat, modes)


# ---- C8: view giả thuyết theo cột -------------------------------------------------------------------
def test_hyp_view_theo_cot():
    con = duckdb.connect()
    con.execute(S.ddl("dirty_cur_lineitem", S.cur_cols("dirty", "lineitem")))
    con.execute(S.ddl("dirty_cur_orders", S.cur_cols("dirty", "orders")))
    rows = [(1, True, False), (2, False, True), (3, False, False)]
    for k, rf, dc in rows:
        con.execute(
            "INSERT INTO dirty_cur_lineitem (l_orderkey, l_linenumber, _sus_l_returnflag, "
            f"_sus_l_extendedprice, _sus_l_discount) VALUES ({k}, 1, {rf}, false, {dc})"
        )
    a = create_hyp_view(con, "drop", "l_returnflag", "drop", None)
    b = create_hyp_view(con, "drop", "l_discount", "drop", None)
    assert a != b
    assert a == schema_of(hyp_variant("l_returnflag", "drop")) == "v_hyp_l_returnflag_drop"
    assert b == schema_of(hyp_variant("l_discount", "drop")) == "v_hyp_l_discount_drop"
    ka = {r[0] for r in con.execute(f"SELECT l_orderkey FROM {a}.lineitem").fetchall()}
    kb = {r[0] for r in con.execute(f"SELECT l_orderkey FROM {b}.lineitem").fetchall()}
    assert ka == {2, 3} and kb == {1, 3}


# ---- C1b: đóng sự cố khi precision thấp -------------------------------------------------------------
def test_dong_su_co_khi_precision_thap():
    cfg = _nv(event_precision=0.7)
    F = cfg.fix_batch
    sim = _simulate(cfg)
    assert not sim.detector.open
    assert sim.detector.closed
    assert all(i.end_batch in (F, F + 1) for i in sim.detector.closed)
    # Dòng bị đánh dấu nhầm vẫn còn: đóng được là nhờ luật (b), không phải luật (a).
    assert (
        sim.con.execute(
            "SELECT COUNT(*) FROM dirty_cur_lineitem WHERE _sus_l_returnflag"
        ).fetchone()[0]
        > 0
    )


# ---- C12: cache -----------------------------------------------------------------------------------
def _cfg15(**det):
    cfg = _nv(**det)
    cfg.n_batches = 15
    return cfg


def test_cache_giong_khong_cache(tmp_path):
    cache = tmp_path / "cache"
    a = run_one(_cfg15(event_precision=0.7), 0, tmp_path / "a", cache_dir=None)
    run_one(_cfg15(), 0, tmp_path / "b", cache_dir=cache)  # cấu hình gốc ghi cache
    assert list((cache / "streams").iterdir())
    c = run_one(_cfg15(event_precision=0.7), 0, tmp_path / "c", cache_dir=cache)
    for f in ("results.parquet", "incidents.parquet", "marking.parquet"):
        pd.testing.assert_frame_equal(pd.read_parquet(a / f), pd.read_parquet(c / f))


def _hash(con, t: str) -> str:
    tbl = con.sql(f"SELECT * FROM main.{t} ORDER BY ALL").to_arrow_table()
    sink = io.BytesIO()
    with pa.ipc.new_stream(sink, tbl.schema) as w:
        w.write_table(tbl)
    return hashlib.sha256(sink.getvalue()).hexdigest()


def test_cache_lo0(tmp_path):
    ref = duckdb.connect()
    load_lot0(ref, SF, None)
    first = duckdb.connect()
    load_lot0(first, SF, tmp_path)  # dbgen rồi ghi cache
    assert all((tmp_path / f"lot0_sf{SF:g}" / f"{t}.parquet").exists() for t in LOT0_TABLES)
    cached = duckdb.connect()
    load_lot0(cached, SF, tmp_path)  # nạp từ cache
    for t in LOT0_TABLES:
        assert _hash(ref, t) == _hash(cached, t), t
        # Tên và kiểu cột giống hệt; ràng buộc NOT NULL của dbgen không qua parquet (không truy vấn nào dùng).
        assert [r[:2] for r in ref.execute(f"DESCRIBE main.{t}").fetchall()] == [
            r[:2] for r in cached.execute(f"DESCRIBE main.{t}").fetchall()
        ]
