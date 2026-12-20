"""Bộ phát hiện theo luật kiểm tra của đội dữ liệu: luật SQL của khối `checks`, chạy bằng hai lớp chạy
luật khác nhau (GX: UnexpectedRowsExpectation; sql: DuckDB thuần), cho cùng sự kiện nghi lỗi, sự cố và quyết định. readguard
chạy được khi chưa cài GX.

Phần GX bỏ qua nếu chưa cài GX (`pytest.importorskip`); phần sql và test "thiếu thư viện" luôn chạy.
"""

import pickle
import sys

import duckdb
import pytest
import yaml
from test_shop import CFG, LAST, PRICES, REPORTS, Shop

from bench.config import config_reports
from bench.run import simulate_batch
from bench.sim import Simulation
from bench.thuc_nghiem.kich_ban import BY_ID, cau_hinh
from readguard import config, schema
from readguard.cli import main, make_detector
from readguard.detect.checks import CheckDetector, SqlDetector, SqlRunner
from readguard.ops import actions as A
from readguard.overview import ReadGuard
from readguard.state.incremental import init_state

ROOT = CFG.parents[3]


@pytest.fixture(scope="module")
def gx():
    pytest.importorskip("great_expectations")
    from readguard.detect.gx import GXDetector

    return GXDetector


def _co_gx() -> bool:
    try:
        import great_expectations  # noqa: F401
    except ModuleNotFoundError:
        return False
    return True


# Lớp chạy luật có thể dùng: sql luôn chạy; gx khi đã cài GX.
KINDS = ["sql"] + (["gx"] if _co_gx() else [])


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
        gate = ReadGuard(con, det, actions=store)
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
    """Hai lớp chạy luật (GX, DuckDB thuần) cho kết quả giống hệt nhau ở mọi lô."""
    rules = _shop(SqlDetector(), tmp_path / "sql")
    got = _shop(gx(), tmp_path / "gx")
    for B in rules:
        assert got[B] == rules[B], B
    # Kịch bản thật sự có cả ba kiểu sự cố và có dòng nghi lỗi, để phép so có nghĩa.
    kinds = {k[2] for B in rules for k in rules[B][1][0]}
    assert {"new_value", "unit"} <= kinds and rules[LAST][0]


@pytest.mark.parametrize("nhanh", ["tn2_new_value", "tn3b_luat", "tn3b_luat_x2", "tn2_null_spike"])
def test_tuong_duong_benchmark(gx, nhanh):
    """new_value, unit × 1000, unit × 2, null_spike (SF 0,01, seed 0): cùng sự kiện nghi lỗi, sự cố, quyết định."""
    runs = {}
    for kind in ("sql", "gx"):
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
    for B in runs["sql"]:
        assert runs["gx"][B] == runs["sql"][B], (nhanh, B)


def test_gx_luu_va_nap_lai_duoc(gx):
    """LocalDetection (Trino) lưu bộ phát hiện bằng pickle sau mỗi lô: phần GX không lưu, tạo lại khi nạp."""
    old = schema._cfg
    schema.use(config.load(ROOT / "bench" / "readguard.yaml"))
    try:
        d = gx()
        d.base, d.runner._ds = {"c": {"known_values": ["A"]}}, ("ket noi", "nguon", {})
        d2 = pickle.loads(pickle.dumps(d))
        assert d2.base == d.base and d2.runner._ds is None and d2.runner._gxe is not None
    finally:
        schema._cfg = old


def test_cau_hinh_nhan_gx_va_bao_loi_tieng_viet():
    raw = {
        "tables": {"t": {"key": ["id"], "columns": {"id": "INTEGER", "c": "VARCHAR"}}},
        "monitor": {"table": "t", "columns": {"c": {"rule": "new_value"}}},
    }
    assert config.from_dict({**raw, "detector": "gx"}).detector == "gx"
    assert config.from_dict({**raw, "detector": "sql"}).detector == "sql"
    with pytest.raises(config.ConfigError, match="detector phải là sql, gx hoặc external"):
        config.from_dict({**raw, "detector": "rules"})
    # Tham số luật phát hiện cũ ở cột giám sát: báo rằng luật nằm ở khối checks.
    mon = {"table": "t", "columns": {"c": {"rule": "unit", "per": "id", "group": "c"}}}
    with pytest.raises(config.ConfigError, match="khối `checks`"):
        config.from_dict({**raw, "monitor": mon})
    with pytest.raises(config.ConfigError, match="đã đổi tên thành `checks`"):
        config.from_dict({**raw, "gx": {"rules": {}}})


def test_cg_chay_duoc_khi_khong_co_gx(monkeypatch, capsys):
    """Giả lập chưa cài GX: readguard vẫn nhập được; tạo GXDetector hay `--detector gx` báo "cần cài readguard[gx]"."""
    monkeypatch.setitem(sys.modules, "great_expectations", None)
    monkeypatch.setitem(sys.modules, "great_expectations.expectations", None)
    monkeypatch.delitem(sys.modules, "readguard.detect.gx", raising=False)
    import readguard.overview  # noqa: F401
    from readguard.detect.gx import GXDetector

    with pytest.raises(ModuleNotFoundError, match=r"cần cài readguard\[gx\]"):
        GXDetector()
    rc = main(
        [
            "serve",
            "--config",
            str(ROOT / "bench" / "readguard.yaml"),
            "--reports",
            str(ROOT / "bench" / "reports" / "*.yaml"),
            "--detector",
            "gx",
            "--once",
        ]
    )
    assert rc == 2
    assert "readguard[gx]" in capsys.readouterr().out


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize(
    "nhanh, can",
    [("tn3b_luat_x2", {"lot"}), ("tn2_null_spike", {"rows", "lot"})],
)
def test_tin_hieu_do_luat_sql_quyet_dinh(kind, nhanh, can, monkeypatch):
    """Mọi tín hiệu (theo dòng, theo lô, đóng sự cố, phần dư) là luật SQL của khối checks, chạy qua lớp chạy luật
    (GX hoặc DuckDB).

    Ghi lại luật nào đã chạy; rồi cho luật `lot` luôn "đạt" thì không còn sự cố nào: chứng tỏ tín hiệu mức lô đến
    từ luật đó. Vá vào đúng lớp mà bộ mô phỏng dùng (`type(sim.detector)`).
    """
    cfg = cau_hinh(BY_ID[nhanh], 0)
    cfg.sf, cfg.detector.kind = 0.01, kind
    if "x2" in nhanh:
        cfg.drift.rate = 1.0  # 30% dòng ×2 không đẩy trung vị lô lên; luật mức lô cần mọi dòng lỗi

    def chay(check):
        with Simulation(cfg, 0) as sim:
            cls = type(sim.detector)
            assert cls.__name__ == {"gx": "GXDetector", "sql": "SqlDetector"}[kind]
            goc = cls.check
            luat = {
                sql: (col, k)
                for col, r in schema.config().checks["rules"].items()
                for k, sql in r.items()
            }
            monkeypatch.setattr(
                cls,
                "check",
                lambda self, con, rel, sql, rows=False: check(
                    goc, luat[sql], self, con, rel, sql, rows
                ),
            )
            for B in range(cfg.n_batches + 1):
                simulate_batch(sim, B)
            monkeypatch.undo()
            return {i.drift_type for i in sim.detector.closed + sim.detector.open_incidents()}

    dung: set = set()

    def ghi(goc, ten, self, con, rel, sql, rows):
        n, got = goc(self, con, rel, sql, rows)
        if n:
            dung.add(ten[1])
        return n, got

    assert chay(ghi) == {"unit" if "x2" in nhanh else "null_spike"}
    assert can <= dung

    def lo_luon_dat(goc, ten, self, con, rel, sql, rows):
        return (0, []) if ten[1] == "lot" else goc(self, con, rel, sql, rows)

    assert chay(lo_luon_dat) == set()


def test_sql_runner_dem_va_tra_dong_vi_pham():
    con = duckdb.connect()
    con.execute("CREATE TABLE t AS SELECT i AS _lsn, i % 3 AS x FROM range(1000) r(i)")
    r = SqlRunner()
    n, rows = r.run(con, "t", "SELECT * FROM {batch} WHERE x = 0", rows=True)
    assert n == 334 and sorted(x["_lsn"] for x in rows) == list(range(0, 1000, 3))
    assert r.run(con, "t", "SELECT * FROM {batch} WHERE x = 0", rows=False) == (334, [])
    assert r.run(con, "t", "SELECT * FROM {batch} WHERE x = 5", rows=True) == (0, [])
    with pytest.raises(RuntimeError, match="Luật SQL lỗi"):
        r.run(con, "t", "SELECT * FROM {batch} WHERE khong_co_cot = 1", rows=False)


def test_gx_tra_du_dong_vi_pham_khi_qua_200(gx):
    """GX chỉ trả 200 dòng mẫu; bộ phát hiện vẫn phải có đủ mọi dòng vi phạm (để khung nhìn sạch loại đúng dòng)."""
    old = schema._cfg
    schema.use(config.load(ROOT / "bench" / "readguard.yaml"))
    try:
        con = duckdb.connect()
        con.execute("CREATE TABLE t AS SELECT i AS _lsn, i % 3 AS x FROM range(1000) r(i)")
        d = gx()
        n, rows = d.check(con, "t", "SELECT * FROM {batch} WHERE x = 0", rows=True)
        assert n == 334 and sorted(r["_lsn"] for r in rows) == list(range(0, 1000, 3))
        n, rows = d.check(con, "t", "SELECT * FROM {batch} WHERE x = 5", rows=True)
        assert (n, rows) == (0, [])
        with pytest.raises(RuntimeError, match="Luật GX lỗi"):
            d.check(con, "t", "SELECT * FROM {batch} WHERE khong_co_cot = 1")
    finally:
        schema._cfg = old


def test_cau_hinh_checks_bao_loi_tieng_viet():
    raw = config.load(ROOT / "bench" / "readguard.yaml")
    d = yaml.safe_load((ROOT / "bench" / "readguard.yaml").read_text(encoding="utf-8"))
    assert raw.checks["rules"]["l_discount"]["table"]

    def loi(sua, khop):
        x = yaml.safe_load(yaml.safe_dump(d))
        sua(x["checks"])
        with pytest.raises(config.ConfigError, match=khop):
            config.from_dict(x)

    loi(lambda g: g["rules"].pop("l_returnflag"), "thiếu luật")
    loi(lambda g: g["rules"]["l_discount"].pop("lot"), "cần luật `lot`")
    loi(lambda g: g["rules"]["l_returnflag"].update(lot="SELECT 1 FROM {batch}"), "chỉ nhận")
    loi(lambda g: g["rules"]["l_returnflag"].update(rows="SELECT 1"), r"có \{batch\}")
    loi(lambda g: g["rules"].update(l_tax={"rows": "SELECT * FROM {batch}"}), "không được giám sát")
    # Không có khối checks: cấu hình vẫn đọc được (detector khác), nhưng tạo bộ phát hiện gx/sql thì báo thiếu luật.
    x = {k: v for k, v in d.items() if k != "checks"}
    assert config.from_dict(x).checks == {}


@pytest.mark.parametrize("kind", KINDS)
def test_khong_co_luat_thi_bao_loi(kind):
    old = schema._cfg
    d = yaml.safe_load((ROOT / "bench" / "readguard.yaml").read_text(encoding="utf-8"))
    schema.use(config.from_dict({k: v for k, v in d.items() if k != "checks"}))
    try:
        with pytest.raises(ValueError, match=f"Bộ phát hiện {kind} cần khối `checks`"):
            make_detector(kind)
    finally:
        schema._cfg = old


def test_quyet_dinh_khong_phu_thuoc_cong_cu():
    """Ranh giới Q1/Q2 trong mã: phần quyết định (`checks.py`) không nhập GX; phần GX (`gx.py`) chỉ là lớp chạy luật,
    không chứa quyết định nào (không mở sự cố, không đặt độ chắc chắn)."""
    root = ROOT / "readguard" / "detect"
    checks = (root / "checks.py").read_text(encoding="utf-8")
    gxsrc = (root / "gx.py").read_text(encoding="utf-8")
    assert "import great_expectations" not in checks and "from readguard.detect.gx" not in checks
    for word in ("_open(", '"high"', '"low"', '"exact"', '"approx"', "_factor"):
        assert word not in gxsrc, word
    assert issubclass(SqlDetector, CheckDetector)


def test_lo_co_gia_lon_sau_1000_dong_dau_khong_tran_decimal(monkeypatch):
    """Lô nguồn sửa dữ liệu: đa số giá nhỏ, vài dòng giá ghi sai ×1000 xen giữa. DuckDB đoán kiểu cột Decimal của
    pandas từ mẫu cách quãng (mặc định 1.000 dòng); dòng lớn rơi giữa hai điểm mẫu thì kiểu đoán quá hẹp và tràn
    (từng làm dịch vụ dừng ở lô 20 của demo)."""
    from decimal import Decimal

    import pandas as pd

    from readguard.detect import checks as C

    monkeypatch.setattr(C.S, "MONITORS", [])
    det = SqlDetector()
    det.base = {}
    gia = [Decimal("43410.11")] * 4000
    gia[643] = Decimal("19642590.00")  # vị trí lẻ: không trùng điểm mẫu cách quãng
    ev = pd.DataFrame({"_op": ["u"] * len(gia), "_lsn": range(len(gia)), "l_extendedprice": gia})
    con = duckdb.connect()
    det.observe(20, ev, con)
    assert con.execute(f"SELECT max(l_extendedprice) FROM {C.LOT_TABLE}").fetchone()[0] == Decimal(
        "19642590.00"
    )
