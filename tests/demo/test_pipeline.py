"""M18, demo đủ đường ống: phần chạy được không cần Docker (sự kiện → SQL, bản ghi Debezium → dòng nhật ký, gom lô
theo marker, đánh `_lsn`, phát lại journal, ghi Iceberg không lặp khi chạy lại)."""

import datetime as dt
import json
from decimal import Decimal
from types import SimpleNamespace

import duckdb
import pyarrow as pa
import pytest

import bench  # noqa: F401 - nạp cấu hình TPC-H (readguard.schema.use)
from demo.pipeline import app as A
from demo.pipeline import cdc as C
from demo.pipeline import source as P
from readguard import schema as S

LI = dict(
    l_orderkey=7,
    l_partkey=11,
    l_suppkey=3,
    l_linenumber=2,
    l_quantity=Decimal("17.00"),
    l_extendedprice=Decimal("21168.23"),
    l_discount=Decimal("0.04"),
    l_tax=Decimal("0.02"),
    l_returnflag="N",
    l_linestatus="O",
    l_shipdate=dt.date(1996, 3, 13),
    l_commitdate=dt.date(1996, 2, 12),
    l_receiptdate=dt.date(1996, 3, 22),
    l_shipinstruct="DELIVER IN PERSON",
    l_shipmode="TRUCK",
    l_comment="x",
)


# ---- sự kiện → SQL --------------------------------------------------------------------------------------------------
def test_event_sql_theo_op():
    cols = S.names("lineitem")
    ins = P.event_sql("lineitem", "c")
    assert ins.startswith("INSERT INTO lineitem (") and ins.count("%s") == len(cols)
    upd = P.event_sql("lineitem", "u")
    assert upd.startswith("UPDATE lineitem SET l_partkey = %s")
    assert upd.endswith("WHERE l_orderkey = %s AND l_linenumber = %s")
    assert "l_orderkey = %s," not in upd  # khóa không nằm trong SET
    assert P.event_sql("orders", "d") == "DELETE FROM orders WHERE o_orderkey = %s"
    with pytest.raises(ValueError):
        P.event_sql("lineitem", "r")


def test_event_params_khop_thu_tu_tham_so():
    assert P.event_params("lineitem", "c", LI) == tuple(LI[c] for c in S.names("lineitem"))
    p = P.event_params("lineitem", "u", LI)
    assert p[-2:] == (7, 2) and p[0] == 11 and len(p) == len(S.names("lineitem"))
    assert P.event_params("lineitem", "d", LI) == (7, 2)


def test_runs_gom_lien_tiep_va_giu_thu_tu():
    o = {c: 1 for c in S.names("orders")}
    ev = [
        ("lineitem", "u", LI),
        ("lineitem", "u", {**LI, "l_linenumber": 3}),
        ("orders", "u", o),
        ("lineitem", "u", LI),
        ("lineitem", "d", LI),
    ]
    out = P.runs(ev)
    assert [len(x[1]) for x in out] == [2, 1, 1, 1]
    assert out[0][0] == out[2][0] and out[0][0] != out[1][0]  # không gom qua nhóm khác bảng
    assert out[0][1][1][-1] == 3


def test_create_sql_replica_identity_full_va_slot_truoc_lo_0():
    sql = P.create_sql()
    assert sum("REPLICA IDENTITY FULL" in x for x in sql) == len(S.LOGGED_TABLES)
    assert "PRIMARY KEY (l_orderkey, l_linenumber)" in sql[S.LOGGED_TABLES.index("lineitem")]
    assert "l_extendedprice DECIMAL(15,2)" in P.table_ddl("lineitem")
    pub = next(x for x in sql if x.startswith("CREATE PUBLICATION"))
    assert "batch_marker" in pub and "app_run" not in pub
    assert sql[-1].startswith("SELECT pg_create_logical_replication_slot")


def test_batch_events_tron_theo_lsn():
    con = duckdb.connect()
    for t in S.LOGGED_TABLES:
        con.execute(S.ddl(S.log_table("dirty", t), S.log_cols(t)))
    o = {c: None for c in S.names("orders")} | {"o_orderkey": 1}
    li = dict(LI)
    con.execute(
        "INSERT INTO dirty_orders_log SELECT * FROM (VALUES "
        + "(1, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, 5, 12, 'u'))"
    )
    vals = ", ".join("?" for _ in S.log_cols("lineitem"))
    for lsn in (11, 13):
        con.execute(f"INSERT INTO dirty_lineitem_log VALUES ({vals})", [*li.values(), 5, lsn, "u"])
    out = list(A.batch_events(con, 5))
    assert [(t, op) for t, op, _ in out] == [("lineitem", "u"), ("orders", "u"), ("lineitem", "u")]
    assert out[1][2]["o_orderkey"] == o["o_orderkey"]


# ---- bản ghi Debezium → dòng nhật ký -------------------------------------------------------------------------------
def dbz(op, table, before=None, after=None, lsn=100, tx=7):
    return {
        "op": op,
        "before": before,
        "after": after,
        "source": {"table": table, "lsn": lsn, "txId": tx, "ts_ms": 1},
    }


def dbz_row(**over):
    """Dòng lineitem theo mã hóa của Debezium: số thập phân là chuỗi, DATE là số ngày kể từ 1970-01-01."""
    r = {
        c: (
            str(v)
            if isinstance(v, Decimal)
            else (v - dt.date(1970, 1, 1)).days
            if isinstance(v, dt.date)
            else v
        )
        for c, v in LI.items()
    }
    return r | over


def test_parse_c_u_d_r_va_marker():
    c = C.parse(dbz("c", "lineitem", after=dbz_row()))
    assert c["op"] == "c" and c["row"][S.names("lineitem").index("l_extendedprice")] == "21168.23"
    assert C.parse(dbz("r", "lineitem", after=dbz_row()))["op"] == "c"
    u = C.parse(dbz("u", "lineitem", before=dbz_row(), after=dbz_row(l_returnflag="X"), lsn=101))
    assert u["row"][S.names("lineitem").index("l_returnflag")] == "X"
    d = C.parse(dbz("d", "lineitem", before=dbz_row(l_discount=None), lsn=102))
    assert d["op"] == "d" and d["row"][S.names("lineitem").index("l_discount")] is None
    m = C.parse(dbz("c", "batch_marker", after={"batch_id": 4, "ts": 0}, lsn=103))
    assert m["marker"] == 4 and m["row"] is None
    assert len({c["key"], u["key"], d["key"], m["key"]}) == 4
    assert C.parse({"op": "t", "source": {"table": "lineitem"}}) is None


def test_nhieu_dong_chung_mot_lsn_khong_bi_coi_la_trung(tmp_path):
    """COPY ghi nhiều dòng trong một bản ghi WAL: các sự kiện cùng (txId, LSN) vẫn phải được giữ đủ."""
    ev = [C.parse(dbz("c", "lineitem", after=dbz_row(l_linenumber=i), lsn=500)) for i in range(5)]
    j = C.Journal(tmp_path / "j.sqlite")
    assert len({e["key"] for e in ev}) == 5 and j.append(ev) == 5
    assert j.append(ev) == 0


def test_parse_bao_loi_khi_xoa_chi_co_khoa():
    with pytest.raises(ValueError, match="REPLICA IDENTITY FULL"):
        C.parse(dbz("d", "lineitem", before={"l_orderkey": 7, "l_linenumber": 2}))


def test_to_arrow_giu_dung_decimal_va_date():
    row = C.parse(dbz("c", "lineitem", after=dbz_row()))["row"]
    a = C.to_arrow("lineitem", [(row, 3, 42, "c")])
    assert a.schema == S.arrow_schema(S.log_cols("lineitem"))
    r = a.to_pylist()[0]
    assert r["l_extendedprice"] == Decimal("21168.23") and r["l_shipdate"] == dt.date(1996, 3, 13)
    assert (r["_batch_id"], r["_lsn"], r["_op"]) == (3, 42, "c")
    assert C.pg_arrow("numeric", 15, 2) == pa.decimal128(15, 2)


# ---- journal: gom lô theo marker, `_lsn`, phát lại ---------------------------------------------------------------
def lot(batch, n, lsn0, tx):
    ev = [
        C.parse(dbz("c", "lineitem", after=dbz_row(l_linenumber=i), lsn=lsn0 + i, tx=tx))
        for i in range(n)
    ]
    ev.append(
        C.parse(dbz("c", "batch_marker", after={"batch_id": batch, "ts": 0}, lsn=lsn0 + n, tx=tx))
    )
    return ev


def test_journal_gom_lo_va_danh_lsn(tmp_path):
    j = C.Journal(tmp_path / "j.sqlite")
    assert j.append(lot(0, 3, 1000, 1)) == 4
    assert j.append(lot(1, 2, 2000, 2)[:-1]) == 2  # lô 1 chưa có marker
    assert j.next_marker() == 0
    assert j.assign(0) == 3
    rows0 = [r for ch in j.rows(0, "lineitem") for r in ch]
    assert [r[2] for r in rows0] == [1, 2, 3]
    j.flushed(0)
    assert j.next_marker() is None
    assert j.status()["pending_events"] == 2
    j.append(lot(1, 2, 2000, 2))  # Debezium gửi lại cả lô (offset chưa lưu) cùng marker
    assert j.next_marker() == 1 and j.assign(1) == 2
    assert [r[2] for ch in j.rows(1, "lineitem") for r in ch] == [4, 5]


def test_journal_phat_lai_khong_lap(tmp_path):
    j = C.Journal(tmp_path / "j.sqlite")
    ev = lot(0, 5, 1000, 1)
    j.append(ev)
    assert j.append(ev) == 0
    j.assign(0)
    assert j.assign(0) == 5  # gán lại không đổi gì
    j2 = C.Journal(tmp_path / "j.sqlite")  # khởi động lại tiến trình
    assert j2.append(ev[:2]) == 0
    assert [r[2] for ch in j2.rows(0, "lineitem") for r in ch] == [1, 2, 3, 4, 5]


# ---- ghi Iceberg không lặp ------------------------------------------------------------------------------------------
class FakeTable:
    def __init__(self, name, schema):
        self._name, self.schema, self.snaps, self.metadata = (
            name,
            schema,
            [],
            SimpleNamespace(refs={}),
        )
        self.fail_tag = False

    def name(self):
        return tuple(self._name.split("."))

    def append(self, a, snapshot_properties=None):
        self.snaps.append(
            SimpleNamespace(
                snapshot_id=len(self.snaps) + 1, summary=dict(snapshot_properties or {}), data=a
            )
        )

    def current_snapshot(self):
        return self.snaps[-1] if self.snaps else None

    def manage_snapshots(self):
        t = self

        class M:
            def remove_tag(self, n):
                t.metadata.refs.pop(n, None)
                return self

            def create_tag(self, snapshot_id, tag_name):
                if t.fail_tag:
                    raise RuntimeError("chết giữa append và gắn tag")
                t.metadata.refs[tag_name] = snapshot_id
                return self

            def commit(self):
                pass

        return M()


class FakeCatalog:
    def __init__(self):
        self.t = {}

    def create_namespace(self, ns):
        pass

    def table_exists(self, i):
        return i in self.t

    def load_table(self, i):
        return self.t[".".join(i) if isinstance(i, tuple) else i]

    def create_table(self, i, schema):
        self.t[i] = FakeTable(i, schema)
        return self.t[i]

    def drop_table(self, i):
        del self.t[i]


def test_loader_chay_lai_sau_khi_chet_khong_append_lan_hai(tmp_path, monkeypatch):
    monkeypatch.setenv("CG_NAMESPACE", "t")
    j = C.Journal(tmp_path / "j.sqlite")
    j.append(lot(1, 4, 1000, 1))
    cat = FakeCatalog()
    ld = C.Loader(j, P.PgConfig(), cat)
    li = cat.create_table("t.dirty_lineitem_log", S.arrow_schema(S.log_cols("lineitem")))
    li.fail_tag = True
    with pytest.raises(RuntimeError):
        ld.flush(1)
    li.fail_tag = False
    ld.flush(1)
    assert len(li.snaps) == 1 and li.snaps[0].data.num_rows == 4
    assert li.metadata.refs == {"b1": 1}
    assert (
        cat.t["t.dirty_orders_log"].metadata.refs == {}
    )  # bảng không có sự kiện, chưa có snapshot nào
    assert j.next_marker() is None


def test_status_json(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "STATE_DIR", tmp_path)
    j = C.Journal(tmp_path / "j.sqlite")
    j.append(lot(0, 2, 1000, 1))
    C.Loader(j, P.PgConfig(), FakeCatalog()).write_status()
    st = json.loads((tmp_path / "status.json").read_text())
    assert st["loaded_batch"] == -1 and st["batches"][0]["batch"] == 0


def test_debezium_props_khong_snapshot_va_decimal_chuoi(tmp_path):
    p = C.debezium_props(P.PgConfig(), tmp_path)
    assert p["snapshot.mode"] == "no_data" and p["decimal.handling.mode"] == "string"
    assert p["publication.autocreate.mode"] == "disabled"
    assert p["table.include.list"] == "public.orders,public.lineitem,public.batch_marker"


# ---- trang điều khiển ---------------------------------------------------------------------------------------------
def test_trang_dieu_khien_dung_tu_trang_thai():
    from demo.pipeline import app as App
    from demo.pipeline import web as W

    cfg = App.load(App.DEFAULT_CONFIG)
    st = {
        "errors": [],
        "pg": 12,
        "iceberg": 12,
        "served": 11,
        "incidents": [
            {
                "column_name": "l_returnflag",
                "drift_type": "new_value",
                "certainty": "exact",
                "n_suspect_cur": 242,
            }
        ],
        "rows": [
            {
                "id": "rev_total",
                "mode": "clean",
                "read_batch": 11,
                "value": 1.5e10,
                "truth": 1.5e10,
                "nothing": 1.6e10,
                "label": "<nhãn>",
            },
            {
                "id": "q1",
                "mode": "pin",
                "read_batch": 9,
                "value": None,
                "truth": None,
                "nothing": None,
                "label": "",
            },
        ],
        "timing": [
            {"batch": 11, "events": 1796, "app_s": 0.1, "cdc_tag_s": 1.9, "readguard_s": 16.6}
        ],
    }
    job = W.Job()
    job.log("thử <script>")
    html = W.render(cfg, 0, st, job, {"superset": "1", "readguard": "2", "minio": "3"})
    assert "lô 12" in html and "Đang xử lý" in html and "242 dòng nghi lỗi" in html
    assert "Đã loại dòng nghi lỗi" in html and "số của lô 9" in html and "+6,67%" in html
    assert (
        "&lt;script&gt;" in html and "&lt;nhãn&gt;" in html and "$" not in html.split("<style>")[0]
    )
    assert html.count('class="tag') == 2 and "Ghi lô tiếp theo (lô 13)" in html
    assert W.names()["rev_total"] == "Doanh thu thực thu (trừ hàng trả)"


# ---- ba kịch bản lỗi chọn được (2026-12-13) -------------------------------------------------------------------------
def test_ba_kich_ban_tro_toi_cau_hinh_co_that():
    from demo.pipeline import app as App

    assert App.scenario_of(App.load(App.DEFAULT_CONFIG)) == App.DEFAULT_SCENARIO
    drifts = {}
    for k in App.SCENARIOS:
        cfg = App.scenario_cfg(k)
        assert App.scenario_of(cfg) == k
        assert (cfg.drift.start_batch, cfg.drift.duration, cfg.fix_batch) == (10, 5, 20)
        drifts[k] = (cfg.drift.type, cfg.drift.column, cfg.drift.params)
    assert drifts["gia_x1000"][2]["factor"] == 1000 and drifts["gia_x2"][2]["factor"] == 2
    assert drifts["gia_tri_la"][:2] == ("new_value", "l_returnflag")
    assert App.scenario_cfg("gia_x2", 0.01).sf == 0.01


def test_kich_ban_chon_duoc_luu_qua_lan_khoi_dong_lai(tmp_path, monkeypatch):
    from demo.pipeline import app as App
    from demo.pipeline import web as W

    monkeypatch.setattr(App, "DATA_DIR", tmp_path)
    base = App.load(App.DEFAULT_CONFIG, 0.01)
    cur = W.Current(base)
    assert cur.cfg is base and App.saved_scenario() is None
    assert cur.pick("khong_co") is base and cur.pick("") is base
    new = cur.pick("gia_tri_la")
    assert App.scenario_of(new) == "gia_tri_la" and new.sf == 0.01
    cur.switch(new)
    assert App.saved_scenario() == "gia_tri_la"
    again = W.Current(base)  # container khởi động lại với cấu hình mặc định
    assert App.scenario_of(again.cfg) == "gia_tri_la" and again.cfg.sf == 0.01
    (tmp_path / ".kich_ban").write_text("rac", encoding="utf-8")
    assert App.saved_scenario() is None and W.Current(base).cfg is base


def test_trang_dieu_khien_hien_kich_ban_va_bao_cao_nhieu_dong():
    from html import escape

    from demo.pipeline import app as App
    from demo.pipeline import web as W

    cfg = App.scenario_cfg("gia_tri_la")
    groups = {
        "shown": [{"l_returnflag": "A", "v": 100}, {"l_returnflag": "R", "v": 50}],
        "truth": [{"l_returnflag": "A", "v": 100}, {"l_returnflag": "R", "v": 52}],
        "nothing": [
            {"l_returnflag": "A", "v": 100},
            {"l_returnflag": "R", "v": 50},
            {"l_returnflag": "X", "v": 2},
        ],
    }
    row = {
        "id": "lines_by_flag",
        "mode": "clean",
        "read_batch": 12,
        "value": None,
        "truth": float("nan"),  # pandas đọc NULL của báo cáo nhiều dòng thành NaN
        "nothing": float("nan"),
        "label": "",
        "groups": groups,
    }
    st = {
        "errors": [],
        "pg": 12,
        "iceberg": 12,
        "served": 12,
        "incidents": [],
        "rows": [row],
        "timing": [],
    }
    html = W.render(cfg, 0, st, W.Job(), {"superset": "1", "readguard": "2", "minio": "3"})
    assert '<option value="gia_tri_la" selected>Cờ trả hàng có giá trị lạ</option>' in html
    assert escape(App.SCENARIOS["gia_tri_la"].story) in html and "Đặt lại và chạy" in html
    assert 'name="den" min="0" max="30" value="9"' in html
    assert (
        "X: 2 (nhóm lạ)" in html and html.count("nhóm lạ") == 1
    )  # chỉ cột "không làm gì" có nhóm X
    assert "R: 50 <small" in html and "-3,85%" in html
    # cấu hình không thuộc ba kịch bản: vẫn chọn được, mặc định giữ nguyên
    other = App.load(App.CONFIG_DIR / "unit__factor_10.yaml")
    html = W.render(other, 0, st, W.Job(), {"superset": "1", "readguard": "2", "minio": "3"})
    assert '<option value="" selected>Giữ cấu hình hiện tại (unit__factor_10)</option>' in html
