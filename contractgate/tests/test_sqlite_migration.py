"""SPEC 3.2 muc 15.2 viec 2: so sach cu (co Sua/Chap nhan/Bo) mo bang ban moi."""

import json
import sqlite3

from contractgate.adapters.sqlite_state import SqliteState

# Luoc do bang incidents/pins cua SPEC 3.1 (truoc khi co row_keys, closed_at, incident_notes).
OLD = """
CREATE TABLE incidents (incident_id INTEGER PRIMARY KEY, table_name TEXT,
    snapshot_id INTEGER, prev_snapshot INTEGER, columns TEXT, drift_type TEXT, params TEXT,
    fix_snapshot INTEGER, evidence TEXT, affected TEXT, priority TEXT, status TEXT, created_at TEXT);
CREATE TABLE pins (report_id TEXT PRIMARY KEY, state TEXT, snapshot_id INTEGER,
    incident_ids TEXT, pinned_seq INTEGER, reason TEXT);
CREATE TABLE events (ts TEXT, step TEXT, message TEXT);
"""


def _old_db(path):
    db = sqlite3.connect(path)
    db.executescript(OLD)
    for iid, status in ((1, "da_sua"), (2, "da_bo"), (3, "chap_nhan"), (4, "cho_duyet")):
        db.execute(
            "INSERT INTO incidents VALUES (?, 'raw.orders', ?, 10, '[\"price\"]', 'unit_change',"
            " '{\"k\": 1000}', NULL, '{}', '[\"doanh_thu_ngay\"]', 'khan', ?, '2026-10-18T09:00:00')",
            (iid, 100 + iid, status),
        )
    # B8 cu chua kip go: ghim con tro toi ho so da sua (1) va ho so dang cho (4); ghim chi con ho so
    # da sua (2) thi phai bien mat.
    db.execute("INSERT INTO pins VALUES ('doanh_thu_ngay', 'hold', 10, '[1, 4]', 5, 'luat')")
    db.execute("INSERT INTO pins VALUES ('so_don_ngay', 'hold', 10, '[1, 4]', 5, 'nhom')")
    db.execute("INSERT INTO pins VALUES ('don_gia_tri_cao', 'warn', NULL, '[2]', 5, 'luat')")
    db.commit()
    db.close()


def test_migrate_statuses_and_orphan_pins(tmp_path):
    path = tmp_path / "cg_state.sqlite"
    _old_db(path)
    st = SqliteState(path)
    got = {i.incident_id: i.status for i in st.list_incidents()}
    assert got == {1: "tu_dong_sach", 2: "tu_dong_sach", 3: "da_tha", 4: "cho_duyet"}
    assert all(i.row_keys == [] and i.closed_at is None for i in st.list_incidents())
    pins = {p.report_id: p.incident_ids for p in st.list_pins()}
    assert pins == {"doanh_thu_ngay": [4], "so_don_ngay": [4]}
    (ev,) = [e for e in st.list_events() if e["step"] == "MIGRATE"]
    assert "#1 da_sua→tu_dong_sach" in ev["message"] and "don_gia_tri_cao" in ev["message"]
    assert st.list_notes() == []

    # Mo lai lan hai: khong doi gi, khong ghi them nhat ky.
    st2 = SqliteState(path)
    assert {i.incident_id: i.status for i in st2.list_incidents()} == got
    assert sum(e["step"] == "MIGRATE" for e in st2.list_events()) == 1


def test_new_fields_roundtrip(tmp_path):
    st = SqliteState(tmp_path / "s.sqlite")
    from contractgate.core.model import DriftType, Incident

    iid = st.add_incident(
        Incident(
            "raw.orders", 5, 4, ["status"], DriftType.NEW_VALUE, {}, {}, [], "thap", row_keys=[7, 9]
        )
    )
    assert st.get_incident(iid).row_keys == [7, 9]
    st.update_incident(iid, status="tu_dong_sach", closed_at="2026-10-18T10:00:00", row_keys=[7])
    inc = st.get_incident(iid)
    assert (inc.status, inc.closed_at, inc.row_keys) == ("tu_dong_sach", "2026-10-18T10:00:00", [7])
    st.add_note(iid, "Dũng", "Đã gọi đội app")
    (n,) = st.list_notes(iid)
    assert (n["nguoi_ghi"], n["noi_dung"]) == ("Dũng", "Đã gọi đội app")
    assert json.loads(json.dumps(st.raw("incident_notes")))[0]["incident_id"] == iid
