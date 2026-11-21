"""Bộ phát hiện dùng Great Expectations (SPEC §7.5): tương đương RulesDetector, và cg chạy được khi chưa cài GX.

Test tương đương bỏ qua nếu chưa cài GX (`pytest.importorskip`); test "thiếu thư viện" luôn chạy (giả lập thiếu GX).
"""

import pickle
import sys

import duckdb
import pytest
from test_shop import CFG, LAST, PRICES, REPORTS, Shop

from bench.config import config_reports
from bench.run import simulate_batch
from bench.sim import Simulation
from bench.thuc_nghiem.kich_ban import BY_ID, cau_hinh
from cg import config, schema
from cg.cli import main
from cg.detect.rules import RulesDetector
from cg.ops import actions as A
from cg.overview import ContractGate
from cg.state.incremental import init_state

ROOT = CFG.parents[3]


@pytest.fixture(scope="module")
def gx():
    pytest.importorskip("great_expectations")
    from cg.detect.gx import GXDetector

    return GXDetector


def _incidents(st, det) -> tuple:
    """Sự cố ở cuối lô: đang mở (đủ trường) và đã đóng (mã, lô đóng)."""
    opened = [
        (
            i.incident_id,
            i.column,
            i.drift_type,
            i.certainty,
            sorted(i.params.items()),
            i.start_batch,
            i.end_batch,
        )
        for i in st.incidents
    ]
    return opened, sorted((i.incident_id, i.end_batch) for i in det.closed)


def _decisions(dec) -> dict:
    return {r: (d.mode, d.read_batch, d.label) for r, d in dec.items()}


def _shop(det, store_dir):
    """Kịch bản cửa hàng của test_shop (lô 0–LAST, xác nhận 'kiosk' sau lô 6) với bộ phát hiện `det`."""
    old = schema._cfg
    schema.use(config.load(CFG))
    try:
        con = duckdb.connect()
        con.execute("CREATE TABLE main.products (code VARCHAR, list_price DOUBLE)")
        con.executemany("INSERT INTO main.products VALUES (?, ?)", list(PRICES.items()))
        shop = Shop(con)
        shop.lot0()
        init_state(
            con,
            {t: f"(SELECT * FROM dirty_{t}_log WHERE _batch_id = 0)" for t in schema.LOGGED_TABLES},
        )
        store = A.DuckActions(store_dir / "actions.duckdb")
        gate = ContractGate(con, det, actions=store)
        out = {}
        for B in range(LAST + 1):
            st = gate.ingest(B, None if B == 0 else shop.batch(B))
            sus = con.execute("SELECT * FROM suspect_events ORDER BY ALL").fetchall()
            out[B] = (sus, _incidents(st, det), _decisions(gate.decide(B, st, REPORTS)))
            if B == 6:
                A.request(store, "channel@4", "accept", "Mai", "kiosk là kênh bán mới")
        con.close()
        return out
    finally:
        schema._cfg = old


def test_tuong_duong_vi_du_cua_hang(gx, tmp_path):
    rules = _shop(RulesDetector(), tmp_path / "rules")
    gxr = _shop(gx(), tmp_path / "gx")
    for B in rules:
        assert gxr[B] == rules[B], B
    # Kịch bản thật sự có cả ba kiểu sự cố và có dòng nghi lỗi, để phép so có nghĩa.
    kinds = {k[2] for B in rules for k in rules[B][1][0]}
    assert {"new_value", "unit"} <= kinds and rules[LAST][0]


@pytest.mark.parametrize("nhanh", ["tn2_new_value", "tn3b_luat", "tn3b_luat_x2", "tn2_null_spike"])
def test_tuong_duong_benchmark(gx, nhanh):
    """new_value, unit × 1000, unit × 2, null_spike (SF 0,01, seed 0): cùng sự kiện nghi lỗi, sự cố, quyết định."""
    runs = {}
    for kind in ("rules", "gx"):
        cfg = cau_hinh(BY_ID[nhanh], 0)
        cfg.sf, cfg.detector.kind = 0.01, kind
        reps = config_reports(cfg)
        out = {}
        with Simulation(cfg, 0) as sim:
            for B in range(cfg.n_batches + 1):
                st = simulate_batch(sim, B)
                sus = (
                    sim.con.execute("SELECT * FROM suspect_events ORDER BY ALL").fetchall()
                    if B
                    else []
                )
                out[B] = (
                    sus,
                    _incidents(st, sim.detector),
                    _decisions(sim.gate.decide(B, st, reps)),
                )
        runs[kind] = out
    for B in runs["rules"]:
        assert runs["gx"][B] == runs["rules"][B], (nhanh, B)


def test_gx_luu_va_nap_lai_duoc(gx):
    """LocalDetection (Trino) lưu bộ phát hiện bằng pickle sau mỗi lô: phần GX không lưu, tạo lại khi nạp."""
    d = gx()
    d.base, d.null_rate0 = {"c": {"known_values": ["A"]}}, {"c": 0.1}
    d2 = pickle.loads(pickle.dumps(d))
    assert d2.base == d.base and d2.null_rate0 == d.null_rate0 and d2._bd is None


def test_cau_hinh_nhan_gx_va_bao_loi_tieng_viet():
    raw = {
        "tables": {"t": {"key": ["id"], "columns": {"id": "INTEGER", "c": "VARCHAR"}}},
        "monitor": {"table": "t", "columns": {"c": {"rule": "new_value"}}},
    }
    assert config.from_dict({**raw, "detector": "gx"}).detector == "gx"
    with pytest.raises(config.ConfigError, match="detector phải là rules, gx hoặc external"):
        config.from_dict({**raw, "detector": "ml"})


def test_cg_chay_duoc_khi_khong_co_gx(monkeypatch, capsys):
    """Giả lập chưa cài GX: cg vẫn nhập được; tạo GXDetector hay `--detector gx` báo "cần cài cg[gx]"."""
    monkeypatch.setitem(sys.modules, "great_expectations", None)
    monkeypatch.setitem(sys.modules, "great_expectations.expectations", None)
    monkeypatch.delitem(sys.modules, "cg.detect.gx", raising=False)
    import cg.overview  # noqa: F401
    from cg.detect.gx import GXDetector

    with pytest.raises(ModuleNotFoundError, match=r"cần cài cg\[gx\]"):
        GXDetector()
    rc = main(
        [
            "serve",
            "--config",
            str(ROOT / "bench" / "contractgate.yaml"),
            "--reports",
            str(ROOT / "bench" / "reports" / "*.yaml"),
            "--detector",
            "gx",
            "--once",
        ]
    )
    assert rc == 2
    assert "cg[gx]" in capsys.readouterr().out
