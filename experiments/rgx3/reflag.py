"""Cải tiến A: đánh dấu bổ sung từ phần dư (nguyên mẫu ở tầng thực nghiệm, plan_v3.md mục 1).

Sau khi áp lô và trước khi xét đóng sự cố: chạy lại luật trên khung nhìn sạch (hoàn tác theo sự kiện); với mỗi dòng còn
vi phạm, đánh dấu sự kiện đã đưa giá trị đó vào, rồi tính lại trạng thái của khóa (cờ ở bảng hiện tại, `lastclean`,
bảng phát lại). Lặp tối đa `MAX_ROUNDS` vòng.
"""

from __future__ import annotations

import pyarrow as pa

from cg import schema as S
from cg.detect.base import Incident, _ensure_ppu, ppu_table
from cg.state.reference import replay_event

MAX_ROUNDS = 3
VIEW = "v_revert_event"


def violating_rows(con, inc: Incident) -> list[tuple]:
    """(khóa..., giá trị) của mọi dòng khung nhìn sạch còn vi phạm luật (cùng điều kiện với `violations`)."""
    T, col = S.MONITORED_TABLE, inc.column
    keys = ", ".join(f"t.{k}" for k in S.KEYS[T])
    if inc.drift_type == "new_value":
        known = list(inc.params.get("known_values", []))
        if not known:
            return []
        marks = ", ".join("?" for _ in known)
        return con.execute(
            f"SELECT {keys}, t.{col} FROM {VIEW}.{T} t WHERE t.{col} IS NOT NULL "
            f"AND t.{col} NOT IN ({marks}) ORDER BY ALL",
            known,
        ).fetchall()
    m = S.monitor(col)
    _ensure_ppu(con, col)
    per, group = m.p("per"), m.p("group")
    return con.execute(
        f"SELECT {keys}, t.{col} FROM {VIEW}.{T} t JOIN {ppu_table(col)} p USING ({group}) "
        f"WHERE t.{per} <> 0 AND p.ppu > 0 AND (CAST(t.{col} AS DOUBLE) / "
        f"CAST(t.{per} AS DOUBLE)) / p.ppu >= {m.p('ratio')} ORDER BY ALL"
    ).fetchall()


def key_events(con, B: int, keys: list[tuple]) -> dict[tuple, list[dict]]:
    """Mọi sự kiện (tới hết lô B) của các khóa, theo thứ tự `_lsn`."""
    T = S.MONITORED_TABLE
    kc, types = S.KEYS[T], S.types(T)
    con.register(
        "_rfk",
        pa.table(
            {
                f"k{i}": pa.array([k[i] for k in keys], S.arrow_type(types[c]))
                for i, c in enumerate(kc)
            }
        ),
    )
    try:
        names = [*S.names(T), "_lsn", "_op"]
        on = " AND ".join(f"l.{c} = k.k{i}" for i, c in enumerate(kc))
        rows = con.execute(
            f"SELECT {', '.join(f'l.{c}' for c in names)} FROM {S.log_table('dirty', T)} l "
            f"JOIN _rfk k ON {on} WHERE l._batch_id <= {int(B)} ORDER BY l._lsn"
        ).fetchall()
    finally:
        con.unregister("_rfk")
    out: dict[tuple, list[dict]] = {k: [] for k in keys}
    for r in rows:
        d = dict(zip(names, r, strict=True))
        out[tuple(d[c] for c in kc)].append(d)
    return out


def suspects_of(con, lsns: list[int]) -> dict[int, set[str]]:
    con.register("_rfl", pa.table({"lsn": pa.array(lsns, pa.int64())}))
    try:
        rows = con.execute(
            "SELECT s._lsn, s.column_name FROM suspect_events s JOIN _rfl x ON x.lsn = s._lsn "
            "WHERE s.table_name = ?",
            [S.MONITORED_TABLE],
        ).fetchall()
    finally:
        con.unregister("_rfl")
    out: dict[int, set[str]] = {}
    for lsn, col in rows:
        out.setdefault(int(lsn), set()).add(col)
    return out


def to_mark(events: list[dict], col: str, value, flagged: set[int]) -> list[int]:
    """Chuỗi sự kiện cuối cùng mà `col` mang `value`: sự kiện đầu chuỗi; nếu nó đã bị đánh dấu thì mọi sự kiện mang
    theo trong chuỗi chưa bị đánh dấu."""
    run: list[int] = []
    last: list[int] = []
    for e in events:
        if e["_op"] != "d" and S.same_value(e[col], value):
            run.append(int(e["_lsn"]))
            last = run
        else:
            run = []
    if not last:
        return []
    if last[0] not in flagged:
        return [last[0]]
    return [x for x in last if x not in flagged]


def rebuild(con, keys: list[tuple], events: dict[tuple, list[dict]]) -> None:
    """Tính lại từ nhật ký, cho các khóa: cờ `_sus_*` ở bảng hiện tại, `lastclean`, và dòng phát lại."""
    T = S.MONITORED_TABLE
    cols, kc = S.names(T), S.KEYS[T]
    sus = suspects_of(con, [int(e["_lsn"]) for k in keys for e in events[k]])
    where = " AND ".join(f"{k} = ?" for k in kc)
    replay_rows = []
    for key in keys:
        R = prev = None
        clean: dict = {}  # cột giám sát → giá trị ở sự kiện không nghi lỗi gần nhất (từ lần xóa cuối)
        latest = None
        for e in events[key]:
            marked = sus.get(int(e["_lsn"]), set())
            R, prev = replay_event(R, prev, e["_op"], {c: e[c] for c in cols}, marked)
            if e["_op"] == "d":
                clean, latest = {}, None
                continue
            latest = e
            for c in S.MONITORED:
                if c not in marked:
                    clean[c] = e[c]
        con.execute(f"DELETE FROM {S.REPLAY} WHERE {where}", list(key))
        if R is not None:
            replay_rows.append(R)
        if latest is not None:
            marked = sus.get(int(latest["_lsn"]), set())
            sets = ", ".join(f"{S.sus_col(c)} = ?" for c in S.MONITORED)
            con.execute(
                f"UPDATE {S.cur_table('dirty', T)} SET {sets} WHERE {where}",
                [c in marked for c in S.MONITORED] + list(key),
            )
        for c in S.MONITORED:
            if c in clean:
                if not con.execute(
                    f"SELECT 1 FROM {S.LASTCLEAN} WHERE {where}", list(key)
                ).fetchall():
                    nulls = ", ".join("NULL" for _ in S.MONITORED)
                    falses = ", ".join("false" for _ in S.MONITORED)
                    marks = ", ".join("?" for _ in kc)
                    con.execute(
                        f"INSERT INTO {S.LASTCLEAN} SELECT {marks}, {nulls}, {falses}", list(key)
                    )
                con.execute(
                    f"UPDATE {S.LASTCLEAN} SET {c} = ?, {S.has_col(c)} = true WHERE {where}",
                    [clean[c], *key],
                )
            else:
                con.execute(
                    f"UPDATE {S.LASTCLEAN} SET {c} = NULL, {S.has_col(c)} = false WHERE {where}",
                    list(key),
                )
    if replay_rows:
        con.register("_rfr", pa.Table.from_pylist(replay_rows, schema=S.arrow_schema(S.COLS[T])))
        con.execute(f"INSERT INTO {S.REPLAY} SELECT * FROM _rfr")
        con.unregister("_rfr")


def reflag(con, detector, B: int) -> int:
    """Một lượt của lô B cho mọi sự cố đang mở. Trả số sự kiện được đánh dấu bổ sung."""
    T = S.MONITORED_TABLE
    con.execute(
        "CREATE TABLE IF NOT EXISTS reflag_events "
        "(batch INTEGER, _lsn BIGINT, column_name VARCHAR, round INTEGER)"
    )
    total = 0
    for col, inc in sorted(detector.open.items()):
        if inc.drift_type not in ("new_value", "unit"):
            continue
        for rnd in range(1, MAX_ROUNDS + 1):
            bad = violating_rows(con, inc)
            if not bad:
                break
            nk = len(S.KEYS[T])
            value = {tuple(r[:nk]): r[nk] for r in bad}
            keys = sorted(value)
            events = key_events(con, B, keys)
            flagged = {
                lsn
                for lsn, cs in suspects_of(
                    con, [int(e["_lsn"]) for k in keys for e in events[k]]
                ).items()
                if col in cs
            }
            new = sorted({x for k in keys for x in to_mark(events[k], col, value[k], flagged)})
            if not new:
                break
            for lsn in new:
                con.execute(
                    "INSERT INTO suspect_events VALUES (?, ?, ?, ?)", [T, lsn, col, inc.incident_id]
                )
                con.execute("INSERT INTO reflag_events VALUES (?, ?, ?, ?)", [B, lsn, col, rnd])
            total += len(new)
            rebuild(con, keys, events)
            in_batch = con.execute(
                f"SELECT COUNT(*) FROM {S.log_table('dirty', T)} WHERE _batch_id = ? AND _lsn IN "
                f"({', '.join(str(x) for x in new)})",
                [B],
            ).fetchall()[0][0]
            if (
                in_batch
            ):  # sự kiện của chính lô này: tính là tín hiệu mới, để sự cố không bị đóng nhầm
                detector._signal.add(col)
                detector._marked.add(col)
    return total


def install(con, detector, counts: dict[int, int]) -> None:
    """Gắn lượt đánh dấu bổ sung vào trước bước đóng sự cố của bộ phát hiện."""
    original = detector.after_apply

    def after_apply(B, c):
        counts[B] = reflag(c, detector, B)
        return original(B, c)

    detector.after_apply = after_apply
