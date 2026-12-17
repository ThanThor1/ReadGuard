"""Kiểm thử M2 (SPEC §6.3): SQL tham chiếu và cài đặt tăng dần cho cùng tập dòng."""

from datetime import date
from decimal import Decimal

import duckdb
import pyarrow as pa
import pytest

from bench.config import Config, DriftSpec
from bench.gen.streams import to_arrow
from bench.overview import simulate_batch
from bench.sim import Simulation
from readguard import schema as S
from readguard.state import reference as R
from readguard.state.incremental import apply_batch
from readguard.state.views import create_static_views


def revert_event_rows(con, batch: int) -> list[tuple]:
    """Cài đặt tham chiếu của V_revert_event(B) bằng Python trên toàn bộ log bẩn ≤ B, theo đúng luật
    `reference.replay_event`. Trả các dòng (đúng thứ tự cột lineitem), sắp theo khóa. Giữ cả log trong bộ nhớ nên
    chỉ dùng cho test ở SF nhỏ."""
    cols = S.names("lineitem")
    sus: dict[int, set[str]] = {}
    for lsn, col in con.execute(
        "SELECT _lsn, column_name FROM suspect_events WHERE table_name = 'lineitem'"
    ).fetchall():
        sus.setdefault(int(lsn), set()).add(col)
    replay: dict[tuple, dict | None] = {}
    prev: dict[tuple, dict | None] = {}
    for r in con.execute(
        f"SELECT {', '.join(cols)}, _lsn, _op FROM {S.log_table('dirty', 'lineitem')} "
        f"WHERE _batch_id <= {int(batch)} ORDER BY _lsn"
    ).fetchall():
        after = dict(zip(cols, r[: len(cols)], strict=True))
        key = (after["l_orderkey"], after["l_linenumber"])
        replay[key], prev[key] = R.replay_event(
            replay.get(key), prev.get(key), r[-1], after, sus.get(int(r[-2]), set())
        )
    return sorted(tuple(v[c] for c in cols) for v in replay.values() if v is not None)


D = date(1998, 1, 1)


def _row(k: int, flag: str, shipmode: str = "MAIL") -> dict:
    return {
        "l_orderkey": k,
        "l_partkey": 1,
        "l_suppkey": 1,
        "l_linenumber": 1,
        "l_quantity": Decimal("1.00"),
        "l_extendedprice": Decimal("10.00"),
        "l_discount": Decimal("0.01"),
        "l_tax": Decimal("0.02"),
        "l_returnflag": flag,
        "l_linestatus": "O",
        "l_shipdate": D,
        "l_commitdate": D,
        "l_receiptdate": D,
        "l_shipinstruct": "NONE",
        "l_shipmode": shipmode,
        "l_comment": "c",
    }


# (khóa, lô, op, l_returnflag, nghi lỗi?, l_shipmode[, cột khác]). `X*` ở §6.3 = nghi lỗi ở l_returnflag.
SPREAD = [
    (1, 0, "c", "N", False, "MAIL"),
    (1, 1, "u", "X", True, "MAIL"),
    (2, 1, "c", "X", True, "MAIL"),
    (3, 0, "c", "N", False, "MAIL"),
    (3, 1, "u", "X", True, "MAIL"),
    (3, 2, "u", "X", True, "AIR"),
    (4, 0, "c", "N", False, "MAIL"),
    (4, 1, "u", "X", True, "MAIL"),
    (4, 2, "d", "X", False, "MAIL"),
    (5, 0, "c", "N", False, "MAIL"),
    (5, 1, "d", "N", False, "MAIL"),
    (5, 2, "c", "X", True, "MAIL"),
    (6, 0, "c", "N", False, "MAIL"),
    (6, 1, "u", "X", True, "MAIL"),
    (6, 2, "u", "R", False, "MAIL"),
    (7, 0, "c", "A", False, "MAIL"),
    # v2 (C13): trả hàng đổi cả l_returnflag lẫn l_linestatus, rồi đổi giá trên dòng đang mang lỗi.
    (8, 0, "c", "N", False, "MAIL"),
    (8, 1, "u", "X", True, "MAIL", {"l_linestatus": "F"}),
    (8, 2, "u", "X", True, "MAIL", {"l_linestatus": "F", "l_extendedprice": Decimal("20.00")}),
]

EXPECT_REVERT = {
    1: ("N", "MAIL"),
    3: ("N", "AIR"),
    6: ("R", "MAIL"),
    7: ("A", "MAIL"),
    8: ("N", "MAIL"),
}
EXPECT_DROP = {6: "R", 7: "A"}
# (l_returnflag, l_linestatus, l_shipmode, l_extendedprice) của V_revert_event (§6.4).
EXPECT_REVERT_EVENT = {
    1: ("N", "O", "MAIL", Decimal("10.00")),
    3: ("N", "O", "AIR", Decimal("10.00")),
    6: ("R", "O", "MAIL", Decimal("10.00")),
    7: ("A", "O", "MAIL", Decimal("10.00")),
    8: ("N", "O", "MAIL", Decimal("20.00")),
}


def _fixture_con(schedule):
    con = duckdb.connect()
    con.execute(S.ddl("dirty_lineitem_log", S.log_cols("lineitem")))
    con.execute(S.ddl("dirty_cur_lineitem", S.cur_cols("dirty", "lineitem")))
    con.execute(S.ddl("clean_cur_lineitem", S.cur_cols("clean", "lineitem")))
    for s in S.STREAMS:
        con.execute(S.ddl(S.cur_table(s, "orders"), S.cur_cols(s, "orders")))
    con.execute(S.ddl(S.LASTCLEAN, S.lastclean_cols()))
    con.execute(S.ddl(S.REPLAY, S.COLS["lineitem"]))
    con.execute(
        "CREATE TABLE suspect_events (table_name VARCHAR, _lsn BIGINT, "
        "column_name VARCHAR, incident_id VARCHAR)"
    )
    create_static_views(con)
    batches = sorted({e[1] for e in schedule})
    # _lsn theo thứ tự (lô, vị trí trong danh sách) để mọi sự kiện của khóa đúng thứ tự.
    ordered = sorted(enumerate(schedule), key=lambda x: (x[1][1], x[0]))
    lsn = {i: n + 1 for n, (i, _) in enumerate(ordered)}
    return con, batches, lsn


def _apply_schedule(con, schedule, batches, lsn, check):
    empty_orders = to_arrow([], S.log_cols("orders"))
    for b in batches:
        rows, sus = [], []
        for i, (k, eb, op, flag, s, ship, *extra) in enumerate(schedule):
            if eb != b:
                continue
            more = extra[0] if extra else {}
            rows.append({**_row(k, flag, ship), **more, "_batch_id": b, "_lsn": lsn[i], "_op": op})
            if s:
                sus.append(
                    {
                        "table_name": "lineitem",
                        "_lsn": lsn[i],
                        "column_name": "l_returnflag",
                        "incident_id": "i1",
                    }
                )
        rows.sort(key=lambda r: r["_lsn"])
        ev = to_arrow(rows, S.log_cols("lineitem"))
        st = pa.Table.from_pylist(
            sus,
            schema=pa.schema(
                [
                    ("table_name", pa.string()),
                    ("_lsn", pa.int64()),
                    ("column_name", pa.string()),
                    ("incident_id", pa.string()),
                ]
            ),
        )
        con.register("_e", ev)
        con.execute("INSERT INTO dirty_lineitem_log SELECT * FROM _e")
        con.unregister("_e")
        if st.num_rows:
            con.register("_s", st)
            con.execute("INSERT INTO suspect_events SELECT * FROM _s")
            con.unregister("_s")
        apply_batch(con, "dirty", b, {"lineitem": ev, "orders": empty_orders}, st)
        check(b)


def _rows(con, sql: str):
    return sorted(con.execute(f"SELECT * FROM ({sql})").fetchall(), key=lambda r: (r[0], r[3]))


@pytest.mark.parametrize("one_batch", [False, True])
def test_fixture_tham_chieu_khop_tang_dan(one_batch):
    schedule = [(k, 0 if one_batch else b, op, *rest) for (k, b, op, *rest) in SPREAD]
    con, batches, lsn = _fixture_con(schedule)

    def check(b):
        assert _rows(con, R.revert_sql(b)) == _rows(con, "SELECT * FROM v_revert.lineitem")
        assert _rows(con, R.drop_sql(b)) == _rows(con, "SELECT * FROM v_drop.lineitem")
        assert _rows(con, R.current_sql("dirty", "lineitem", b)) == _rows(
            con, "SELECT * FROM v_full.lineitem"
        )
        assert revert_event_rows(con, b) == sorted(
            con.execute("SELECT * FROM v_revert_event.lineitem").fetchall()
        )

    _apply_schedule(con, schedule, batches, lsn, check)
    rev = {r[0]: (r[8], r[14]) for r in _rows(con, "SELECT * FROM v_revert.lineitem")}
    drop = {r[0]: r[8] for r in _rows(con, "SELECT * FROM v_drop.lineitem")}
    ev = {
        r[0]: (r[8], r[9], r[14], r[5]) for r in _rows(con, "SELECT * FROM v_revert_event.lineitem")
    }
    assert rev == EXPECT_REVERT
    assert drop == EXPECT_DROP
    assert ev == EXPECT_REVERT_EVENT
    # k8: hoàn tác theo cột cho (N, F, giá mới), một tổ hợp không có trong dữ liệu sạch.
    k8 = next(r for r in _rows(con, "SELECT * FROM v_revert.lineitem") if r[0] == 8)
    assert (k8[8], k8[9], k8[5]) == ("N", "F", Decimal("20.00"))


def _same(con, a: str, b: str) -> bool:
    n = con.execute(
        f"SELECT (SELECT COUNT(*) FROM (({a}) EXCEPT ALL ({b}))) + "
        f"(SELECT COUNT(*) FROM (({b}) EXCEPT ALL ({a})))"
    ).fetchone()[0]
    return n == 0


def _cols(t):
    return ", ".join(S.names(t))


@pytest.mark.parametrize(
    "drift",
    [
        DriftSpec(
            type="new_value",
            column="l_returnflag",
            start_batch=3,
            duration=5,
            rate=0.5,
            params={"new_value": "X", "true_value": "R"},
        ),
        DriftSpec(
            type="unit",
            column="l_extendedprice",
            start_batch=3,
            duration=5,
            rate=1.0,
            params={"factor": 1000},
        ),
    ],
)
def test_ngau_nhien_sf001_hai_cai_dat_khop(drift):
    sim = Simulation(Config(id="t", sf=0.01, n_batches=30, drift=drift), seed=11)
    con = sim.con
    n_sus = 0
    for b in range(0, 31):
        st = simulate_batch(sim, b)
        n_sus += st.suspects.num_rows
        if b in (5, 15, 30):
            assert _same(con, R.revert_sql(b), "SELECT * FROM v_revert.lineitem")
            assert _same(con, R.drop_sql(b), "SELECT * FROM v_drop.lineitem")
            for s in S.STREAMS:
                for t in S.LOGGED_TABLES:
                    assert _same(
                        con, R.current_sql(s, t, b), f"SELECT {_cols(t)} FROM {S.cur_table(s, t)}"
                    )
    assert n_sus > 0


def test_chi_loi_tu_insert_thi_revert_bang_drop():
    # v2 (C3): dòng chèn luôn 'N' nên drift new_value không còn đi qua INSERT; dùng unit (DECISIONS.md, v2).
    drift = DriftSpec(
        type="unit",
        column="l_extendedprice",
        start_batch=3,
        duration=10,
        rate=0.5,
        params={"factor": 1000},
    )
    cfg = Config(id="t", sf=0.01, n_batches=15, drift=drift)
    cfg.stream.update_frac = 0.0
    sim = Simulation(cfg, seed=5)
    for b in range(0, 16):
        simulate_batch(sim, b)
        assert _same(sim.con, "SELECT * FROM v_revert.lineitem", "SELECT * FROM v_drop.lineitem")
    assert (
        sim.con.execute(
            "SELECT COUNT(*) FROM dirty_cur_lineitem WHERE _sus_l_extendedprice"
        ).fetchone()[0]
        > 0
    )


def _event_rows(con):
    return sorted(con.execute("SELECT * FROM v_revert_event.lineitem").fetchall())


@pytest.mark.parametrize(
    "drift,update_frac",
    [
        (
            DriftSpec(
                type="new_value",
                column="l_returnflag",
                start_batch=3,
                duration=5,
                rate=1.0,
                params={"new_value": "X", "true_value": "R"},
            ),
            0.7,
        ),
        (
            DriftSpec(
                type="unit",
                column="l_extendedprice",
                start_batch=3,
                duration=5,
                rate=1.0,
                params={"factor": 1000},
            ),
            0.3,
        ),
    ],
    ids=["new_value_uf07", "unit"],
)
def test_revert_event_tang_dan_khop_tham_chieu(drift, update_frac):
    """C13: cài đặt tăng dần của V_revert_event khớp cài đặt tham chiếu Python, SF 0.01, 30 lô."""
    cfg = Config(id="t", sf=0.01, n_batches=30, drift=drift)
    cfg.stream.update_frac = update_frac
    sim = Simulation(cfg, seed=11, cache_dir=None)
    for b in range(0, 31):
        simulate_batch(sim, b)
        if b in (5, 9, 15, 30):
            assert revert_event_rows(sim.con, b) == _event_rows(sim.con), b


@pytest.mark.parametrize(
    "drift",
    [
        DriftSpec(
            type="unit",
            column="l_extendedprice",
            start_batch=3,
            duration=5,
            rate=1.0,
            params={"factor": 1000},
        ),
        DriftSpec(
            type="null_spike", column="l_discount", start_batch=3, duration=5, rate=0.3, params={}
        ),
    ],
    ids=["unit", "null_spike"],
)
def test_revert_event_bang_revert_khi_loi_chi_o_cot_drift(drift):
    """C13: với unit và null_spike, sự kiện gây lỗi chỉ đổi cột drift nên hai cách hoàn tác trùng nhau."""
    sim = Simulation(Config(id="t", sf=0.01, n_batches=20, drift=drift), seed=4, cache_dir=None)
    for b in range(0, 21):
        simulate_batch(sim, b)
        assert _same(
            sim.con, "SELECT * FROM v_revert.lineitem", "SELECT * FROM v_revert_event.lineitem"
        ), b
