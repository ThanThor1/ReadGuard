"""B9 tren adapter bo nho: hold chay tai snapshot ghim, khac chay tai moc da kiem."""

from memsys import MemSystem, T

from contractgate import publish


def make(groups: bool = True):
    holder = {}
    s = MemSystem(
        publisher=lambda: publish.refresh_all(holder["s"].lake, holder["s"].state, T), groups=groups
    )
    holder["s"] = s
    return s


def test_publish_hold_uses_pinned_snapshot_and_skips_rewrite_khong_nhom():
    """Cấu hình không nhóm (P3a), KHÔNG phải hành vi chính: so_don_ngay không bị kéo theo
    doanh_thu_ngay nên vẫn làm mới ở mốc mới. Hành vi có nhóm: tests/test_groups.py."""
    s = make(groups=False)
    base = s.init()
    publish.refresh_all(s.lake, s.state, T)
    before = s.lake.results["doanh_thu_ngay"]
    assert {r["_trang_thai"] for r in before} == {"Bình thường"}
    s.send("unit_change")
    s.gate.check_once()
    held = s.lake.results["doanh_thu_ngay"]
    assert {r["_snapshot_id"] for r in held} == {str(base)}
    assert {r["_trang_thai"] for r in held} == {"Tạm giữ"}
    assert [r["doanh_thu"] for r in held] == [r["doanh_thu"] for r in before]
    # Bao cao warn: chay tai moc moi, gan co.
    warn = s.lake.results["don_gia_tri_cao"]
    assert warn[0]["_trang_thai"] == "Cảnh báo" and warn[0]["_snapshot_id"] == str(
        s.state.get_checked_snapshot(T)
    )
    # Lan kiem sau: hold da ung voi snapshot ghim -> khong chay lai.
    n_runs = len(s.lake.sql_runs)
    s.send("normal")
    s.gate.check_once()
    reran = [sql for sql, _ in s.lake.sql_runs[n_runs:]]
    assert not any("SUM(price)" in q for q in reran)
    assert s.lake.results["so_don_ngay"][0]["_snapshot_id"] == str(s.state.get_checked_snapshot(T))


def test_never_reads_unchecked_snapshot():
    s = make()
    s.init()
    publish.refresh_all(s.lake, s.state, T)
    unchecked = s.send("unit_change")
    publish.refresh_all(s.lake, s.state, T, force=True)
    assert all(snap != unchecked for _, snap in s.lake.sql_runs)
