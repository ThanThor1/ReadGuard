"""Nhóm nhất quán (SPEC v2 mục 9.1), bảng renders và cột _tinh_den_lo (B9)."""

from memsys import MemSystem, T

from contractgate import publish
from contractgate.core import decide
from contractgate.core.model import Pin, Report

GROUP = ("doanh_thu_ngay", "so_don_ngay")


def make(groups=True):
    holder = {}
    s = MemSystem(
        publisher=lambda: publish.refresh_all(holder["s"].lake, holder["s"].state, T), groups=groups
    )
    holder["s"] = s
    return s


def pins(s):
    return {p.report_id: p for p in s.state.list_pins()}


def group_lag(s) -> int:
    """Số lần B9 hai báo cáo cùng nhóm đọc hai snapshot khác nhau (chỉ số 'lệch nhóm')."""
    renders = s.state.list_renders(10_000)
    by_round: dict[int, dict[str, int]] = {}
    rnd, seen = 0, set()
    for r in renders:
        if r["report_id"] in seen:  # bắt đầu một lần B9 mới
            rnd, seen = rnd + 1, set()
        seen.add(r["report_id"])
        by_round.setdefault(rnd, {})[r["report_id"]] = r["snapshot_id"]
    return sum(1 for snaps in by_round.values() if len({snaps.get(g) for g in GROUP}) > 1)


def test_unit_change_holds_whole_group_at_same_snapshot():
    s = make()
    base = s.init()
    s.send("unit_change")
    s.gate.check_once()
    p = pins(s)
    (inc,) = s.state.list_incidents()
    assert "so_don_ngay" not in inc.affected  # bộ luật vẫn kết luận Không sai (ma trận 8.3)
    assert p["doanh_thu_ngay"].state == p["so_don_ngay"].state == "hold"
    assert p["doanh_thu_ngay"].snapshot_id == p["so_don_ngay"].snapshot_id == base
    assert p["doanh_thu_ngay"].incident_ids == p["so_don_ngay"].incident_ids == [inc.incident_id]
    assert p["don_gia_tri_cao"].state == "warn"  # không thuộc nhóm
    by_id = {r.report_id: r for r in s.state.list_reports()}
    assert publish.held_by_group(s.state, by_id["so_don_ngay"], p["so_don_ngay"])
    assert not publish.held_by_group(s.state, by_id["doanh_thu_ngay"], p["doanh_thu_ngay"])
    out = s.lake.results["so_don_ngay"]
    assert {r["_trang_thai"] for r in out} == {"Tạm giữ"}
    assert {r["_snapshot_id"] for r in out} == {str(base)}
    assert "theo nhóm ban_hang_ngay" in out[0]["_ly_do"]
    assert any("Tạm giữ theo nhóm" in e["message"] for e in s.state.list_events())


def test_group_released_together_after_fix():
    s = make()
    s.init()
    s.send("unit_change")
    s.gate.check_once()
    (inc,) = s.state.list_incidents()
    s.source_fix(
        inc.row_keys, "sua", {"drift_type": "unit_change", "columns": inc.columns, **inc.params}
    )
    s.gate.check_once()
    assert not ({"doanh_thu_ngay", "so_don_ngay"} & set(pins(s)))
    latest = str(s.state.get_checked_snapshot(T))
    assert {r["_snapshot_id"] for r in s.lake.results["so_don_ngay"]} == {latest}
    assert {r["_snapshot_id"] for r in s.lake.results["doanh_thu_ngay"]} == {latest}


def test_group_lag_zero_with_groups_positive_without():
    lags = {}
    for groups in (True, False):
        s = make(groups)
        s.init()
        for sc in ("unit_change", "normal", "normal"):
            s.send(sc)
            s.gate.check_once()
        lags[groups] = group_lag(s)
    assert lags[True] == 0
    assert lags[False] > 0


def test_tinh_den_lo_and_renders_each_b9():
    s = make()
    base = s.init()
    publish.refresh_all(s.lake, s.state, T)
    seq = {r["snapshot_id"]: r["seq"] for r in s.state.list_snapshots_seen(T)}
    assert {r["_tinh_den_lo"] for r in s.lake.results["so_don_ngay"]} == {seq[base]}
    n0 = len(s.state.list_renders())
    assert n0 == 5
    s.send("unit_change")
    s.gate.check_once()
    renders = s.state.list_renders()
    assert len(renders) == n0 + 5  # mỗi báo cáo một dòng mỗi lần B9
    last = {r["report_id"]: r for r in renders[-5:]}
    assert last["doanh_thu_ngay"]["state"] == "hold" and last["so_don_ngay"]["state"] == "hold"
    assert (
        last["don_gia_tri_cao"]["state"] == "warn" and last["ti_le_khuyen_mai"]["state"] == "normal"
    )
    assert last["so_don_ngay"]["incident_ids"] == last["doanh_thu_ngay"]["incident_ids"] != []


def test_hold_skips_rewrite_but_still_renders():
    s = make()
    s.init()
    s.send("unit_change")
    s.gate.check_once()
    n_runs, n_renders = len(s.lake.sql_runs), len(s.state.list_renders())
    s.send("normal")
    s.gate.check_once()
    reran = [q for q, _ in s.lake.sql_runs[n_runs:]]
    group_sql = {r.sql for r in s.state.list_reports() if r.report_id in GROUP}
    assert not (set(reran) & group_sql)  # hai báo cáo đang giữ không chạy lại
    assert len(s.state.list_renders()) == n_renders + 5


def test_no_new_snapshot_does_not_run_b9():
    s = make()
    s.init()
    publish.refresh_all(s.lake, s.state, T)
    n = len(s.state.list_renders())
    s.gate.check_once()
    assert len(s.state.list_renders()) == n


def test_group_hold_rule_pure():
    a = Report("a", "A", "", "hold", group_id="g")
    b = Report("b", "B", "", "warn", group_id="g")
    # b đang bị cảnh báo vì hồ sơ khác: khi a bị giữ, b bị giữ cùng snapshot và gộp incident_ids.
    got = decide.group_hold(
        [a, b], {"a": Pin("a", "hold", 5, [1]), "b": Pin("b", "warn", None, [2])}, min
    )
    assert got == [Pin("a", "hold", 5, [1, 2]), Pin("b", "hold", 5, [1, 2])]
    # Không ai hold: không đổi gì.
    assert decide.group_hold([a, b], {"a": None, "b": Pin("b", "warn", None, [2])}, min) == []
    # Hai snapshot giữ khác nhau: lấy snapshot sớm nhất theo chuỗi.
    got = decide.group_hold(
        [a, b], {"a": Pin("a", "hold", 9, [1]), "b": Pin("b", "hold", 7, [2])}, lambda xs: 7
    )
    assert {p.snapshot_id for p in got} == {7}
