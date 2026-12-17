"""Giá trị dữ liệu có ký tự đặc biệt (dấu nháy đơn, dấu cách) không được làm hỏng SQL của view giả thuyết.

Lỗi tìm thấy khi rà soát trước bảo vệ: giá trị ở lô 0 như `O'Brien` được ghép thẳng vào SQL nên `decide` hỏng (và dữ
liệu chèn được mã SQL). Sửa ở `readguard/gate/hypotheses.py::sql_str`, `readguard/state/views.py::hyp_schema`.
"""

import duckdb
import pyarrow as pa

from readguard import config
from readguard import schema as S
from readguard.detect.checks import SqlDetector
from readguard.engines.duck import run_report
from readguard.gate.hypotheses import sql_str
from readguard.overview import ReadGuard
from readguard.reports.registry import Report
from readguard.state.incremental import init_state
from readguard.state.views import hyp_schema, hyp_variant, schema_of


def gia_tri_moi(*cols: str) -> dict:
    """Khối `checks` cho các cột kiểu new_value: giá trị chưa có ở lô 0 là vi phạm."""
    rows = (
        "SELECT * FROM {{batch}} WHERE {c} IS NOT NULL AND {c} NOT IN "
        "(SELECT {c} FROM {{log}} WHERE _batch_id = 0 AND {c} IS NOT NULL)"
    )
    return {"rules": {c: {"rows": rows.format(c=c)} for c in cols}}


CFG = {
    "tables": {"t": {"key": ["id"], "columns": {"id": "BIGINT", "name": "VARCHAR"}}},
    "monitor": {"table": "t", "columns": {"name": {"rule": "new_value"}}},
    "checks": gia_tri_moi("name"),
}
SHARE = Report(
    "share", "d", "scalar", "SELECT AVG(CASE WHEN name = 'web' THEN 1.0 ELSE 0 END) AS v FROM t"
)


def _write(con, B, rows, lsn0):
    a = pa.Table.from_pylist(
        [
            {"id": i, "name": n, "_batch_id": B, "_lsn": lsn0 + k, "_op": "c"}
            for k, (i, n) in enumerate(rows)
        ],
        schema=S.arrow_schema(S.log_cols("t")),
    )
    con.register("_n", a)
    con.execute("INSERT INTO dirty_t_log SELECT * FROM _n")
    con.unregister("_n")
    return {"t": a}


def test_gia_tri_co_dau_nhay_va_dau_cach():
    old = S._cfg
    S.use(config.from_dict(CFG))
    try:
        con = duckdb.connect()
        con.execute(S.ddl(S.log_table("dirty", "t"), S.log_cols("t")))
        known = ["O'Brien", "in store", "in_store", "x'; DROP TABLE dirty_t_log; --", "web"]
        _write(con, 0, list(enumerate(known)), 1)
        init_state(con, {"t": "(SELECT * FROM dirty_t_log WHERE _batch_id = 0)"})
        gate = ReadGuard(con, SqlDetector())
        st = gate.ingest(0, None)
        assert {d.mode for d in gate.decide(0, st, [SHARE]).values()} == {"full"}
        st = gate.ingest(1, _write(con, 1, [(10, "kiosk")], 100))
        dec = gate.decide(1, st, [SHARE])["share"]
        assert dec.mode != "full" and [i.incident_id for i in st.incidents] == ["name@1"]
        # Mỗi giá trị đã biết có một view riêng, và view thay đúng giá trị đó vào dòng nghi lỗi.
        schemas = {v: schema_of(hyp_variant("name", f"as:{v}")) for v in known}
        assert len(set(schemas.values())) == len(known)
        for v, sch in schemas.items():
            got = run_report(con, sch, "SELECT name AS v FROM t WHERE id = 10")
            assert got[0]["v"] == v
        assert con.execute("SELECT COUNT(*) FROM dirty_t_log").fetchall()[0][0] == len(known) + 1
        con.close()
    finally:
        S._cfg = old


def test_ten_schema_cu_khong_doi():
    """Giá trị chỉ gồm chữ, số (mọi cấu hình benchmark) giữ đúng tên schema trước khi sửa."""
    assert hyp_schema("channel:as:web") == "v_hyp_channel_as_web"
    assert hyp_schema("l_extendedprice:div:1000") == "v_hyp_l_extendedprice_div_1000"
    assert hyp_schema("name:as:in store") != hyp_schema("name:as:in_store")
    assert sql_str("O'Brien") == "'O''Brien'" and sql_str("R") == "'R'"


def test_ten_cot_chu_hoa():
    """Tên cột có chữ hoa trong cấu hình (`VendorID`): lineage phải khớp với cột của sự cố, không thì cổng coi mọi
    báo cáo là không đọc cột lỗi. Lỗi tìm thấy khi chạy dữ liệu NYC TLC (M15)."""
    from readguard.gate.lineage import columns_read, tables_read

    sch = {"Trips": {"trip_id": "BIGINT", "VendorID": "BIGINT"}}
    sql = "SELECT vendorid, COUNT(*) AS n FROM trips GROUP BY VendorID"
    assert columns_read(sql, sch) == {("Trips", "VendorID")}
    assert tables_read("SELECT COUNT(*) FROM TRIPS", sch) == {"Trips"}

    old = S._cfg
    S.use(
        config.from_dict(
            {
                "tables": {
                    "Trips": {"key": ["id"], "columns": {"id": "BIGINT", "VendorID": "BIGINT"}}
                },
                "monitor": {"table": "Trips", "columns": {"VendorID": {"rule": "new_value"}}},
                "checks": gia_tri_moi("VendorID"),
            }
        )
    )
    try:
        con = duckdb.connect()
        log = S.log_table("dirty", "Trips")
        con.execute(S.ddl(log, S.log_cols("Trips")))

        def write(B, rows, lsn0):
            a = pa.Table.from_pylist(
                [
                    {"id": i, "VendorID": v, "_batch_id": B, "_lsn": lsn0 + k, "_op": "c"}
                    for k, (i, v) in enumerate(rows)
                ],
                schema=S.arrow_schema(S.log_cols("Trips")),
            )
            con.register("_n", a)
            con.execute(f"INSERT INTO {log} SELECT * FROM _n")
            con.unregister("_n")
            return {"Trips": a}

        write(0, [(i, 1 + i % 2) for i in range(20)], 1)
        init_state(con, {"Trips": f"(SELECT * FROM {log} WHERE _batch_id = 0)"})
        gate = ReadGuard(con, SqlDetector())
        gate.ingest(0, None)
        reps = [
            Report("by_vendor", "d", "grouped", sql, keys=("VendorID",)),
            Report("n", "d", "scalar", "SELECT COUNT(*) AS v FROM trips"),
        ]
        st = gate.ingest(1, write(1, [(100, 6), (101, 1)], 100))
        dec = gate.decide(1, st, reps)
        assert [i.incident_id for i in st.incidents] == ["VendorID@1"]
        assert dec["by_vendor"].mode == "clean" and dec["by_vendor"].incidents == ["VendorID@1"]
        assert dec["n"].mode == "full"
        con.close()
    finally:
        S._cfg = old


def test_khung_nhin_sach_theo_pham_vi_su_co():
    """M16 (SPEC §23.5): hai sự cố mở ở hai cột. Báo cáo chỉ đọc cột A ở chế độ clean không được mất dòng chỉ nghi
    lỗi ở cột B. Lỗi tìm thấy khi chạy dữ liệu NYC TLC: `chuyen_theo_hang` mất hơn 100.000 chuyến có RatecodeID
    trống dù nó không đọc cột đó."""
    old = S._cfg
    S.use(
        config.from_dict(
            {
                "tables": {
                    "t": {
                        "key": ["id"],
                        "columns": {"id": "BIGINT", "a": "VARCHAR", "b": "VARCHAR", "x": "BIGINT"},
                    }
                },
                "monitor": {
                    "table": "t",
                    "columns": {"a": {"rule": "new_value"}, "b": {"rule": "new_value"}},
                },
                "checks": gia_tri_moi("a", "b"),
            }
        )
    )
    try:
        con = duckdb.connect()
        con.execute(S.ddl(S.log_table("dirty", "t"), S.log_cols("t")))
        lsn = [0]

        def write(B, rows):
            out = []
            for op, i, a, b, x in rows:
                lsn[0] += 1
                out.append(
                    {"id": i, "a": a, "b": b, "x": x, "_batch_id": B, "_lsn": lsn[0], "_op": op}
                )
            t = pa.Table.from_pylist(out, schema=S.arrow_schema(S.log_cols("t")))
            con.register("_n", t)
            con.execute("INSERT INTO dirty_t_log SELECT * FROM _n")
            con.unregister("_n")
            return {"t": t}

        write(0, [("c", i, "a1", "b1", 1) for i in range(10)])
        init_state(con, {"t": "(SELECT * FROM dirty_t_log WHERE _batch_id = 0)"})
        gate = ReadGuard(con, SqlDetector())
        gate.ingest(0, None)
        by_a = Report(
            "by_a", "d", "grouped", "SELECT a, SUM(x) AS n FROM t GROUP BY a", keys=("a",)
        )
        by_b = Report(
            "by_b", "d", "grouped", "SELECT b, SUM(x) AS n FROM t GROUP BY b", keys=("b",)
        )
        # Lô 1: chèn 1 dòng lạ ở a, 3 dòng lạ ở b; cập nhật dòng 0 thành lạ ở b (x đổi 1 → 5 trong cùng sự kiện).
        ev = write(
            1,
            [
                ("c", 100, "aX", "b1", 1),
                ("c", 101, "a1", "bX", 1),
                ("c", 102, "a1", "bX", 1),
                ("c", 103, "a1", "bX", 1),
                ("u", 0, "a1", "bX", 5),
            ],
        )
        st = gate.ingest(1, ev)
        assert sorted(i.incident_id for i in st.incidents) == ["a@1", "b@1"]
        dec = gate.decide(1, st, [by_a, by_b])
        assert dec["by_a"].mode == dec["by_b"].mode == "clean"
        # by_a: chỉ bỏ dòng 100 (lạ ở a); 3 dòng chèn lạ ở b và bản cập nhật của dòng 0 vẫn tính: 9 + 3 + 5 = 17.
        assert gate.shown(by_a, dec["by_a"]) == [{"a": "a1", "n": 17.0}]
        assert gate.clean_schemas["by_a"] == "v_revert_event__a"
        # by_b: bỏ 3 dòng chèn lạ ở b, dòng 0 về trước sự kiện gây lỗi (x = 1); dòng 100 (lạ ở a) vẫn tính: 11.
        assert gate.shown(by_b, dec["by_b"]) == [{"b": "b1", "n": 11.0}]
        # Khung nhìn chung (trước M16) bỏ cả hai loại: 10.
        assert run_report(con, "v_revert_event", by_a.sql, by_a.keys) == [{"a": "a1", "n": 10.0}]
        con.close()
    finally:
        S._cfg = old
