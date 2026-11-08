"""StateStore bằng SQLite (mục 9). Sổ sách riêng của ContractGate: data/cg_state.sqlite."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from contractgate.core.model import (
    ColumnProfile,
    DriftType,
    Incident,
    Pin,
    Report,
    ReportGroup,
    ReportVerdict,
    Verdict,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS reports   (report_id TEXT PRIMARY KEY, name TEXT, sql_text TEXT,
                        policy TEXT CHECK (policy IN ('hold','warn')), owner TEXT);
CREATE TABLE IF NOT EXISTS profiles  (column_name TEXT PRIMARY KEY, median REAL, null_rate REAL,
                        categories TEXT);
CREATE TABLE IF NOT EXISTS state     (table_name TEXT PRIMARY KEY,
                        checked_snapshot INTEGER,
                        auto_check INTEGER);
CREATE TABLE IF NOT EXISTS snapshots_seen (table_name TEXT, snapshot_id INTEGER, seq INTEGER,
                        status TEXT, rows_changed INTEGER, note TEXT,
                        PRIMARY KEY (table_name, snapshot_id));
CREATE TABLE IF NOT EXISTS incidents (incident_id INTEGER PRIMARY KEY, table_name TEXT,
                        snapshot_id INTEGER, prev_snapshot INTEGER,
                        columns TEXT, drift_type TEXT, params TEXT,
                        fix_snapshot INTEGER, evidence TEXT,
                        affected TEXT,
                        row_keys TEXT,
                        priority TEXT,
                        status TEXT,
                        closed_at TEXT,
                        created_at TEXT);
CREATE TABLE IF NOT EXISTS incident_notes (incident_id INTEGER, ts TEXT,
                        nguoi_ghi TEXT,
                        noi_dung TEXT);
CREATE TABLE IF NOT EXISTS verdicts  (incident_id INTEGER, report_id TEXT,
                        verdict TEXT,
                        rule_ids TEXT, trace TEXT);
CREATE TABLE IF NOT EXISTS pins      (report_id TEXT PRIMARY KEY,
                        state TEXT,
                        snapshot_id INTEGER,
                        incident_ids TEXT,
                        pinned_seq INTEGER,
                        reason TEXT);
CREATE TABLE IF NOT EXISTS events    (ts TEXT, step TEXT, message TEXT);
CREATE TABLE IF NOT EXISTS groups    (group_id TEXT PRIMARY KEY, name TEXT);
CREATE TABLE IF NOT EXISTS renders   (ts TEXT, report_id TEXT, snapshot_id INTEGER,
                        state TEXT,
                        incident_ids TEXT);
-- Them ngoai muc 9: lan xuat bao cao gan nhat, de B9 bo qua bao cao hold da dung snapshot ghim.
CREATE TABLE IF NOT EXISTS published (report_id TEXT PRIMARY KEY, snapshot_id INTEGER,
                        trang_thai TEXT, published_at TEXT);
"""
TABLES = (
    "reports",
    "profiles",
    "state",
    "snapshots_seen",
    "incidents",
    "incident_notes",
    "verdicts",
    "pins",
    "events",
    "published",
    "groups",
    "renders",
)


class SqliteState:
    def __init__(self, path: str | Path = "data/cg_state.sqlite") -> None:
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._lock = threading.RLock()
        self._db.executescript(SCHEMA)
        # File sổ sách tạo từ SPEC v1 chưa có cột reports.group_id (mục 9 v2): thêm vào chỗ.
        # File sổ sách cũ (SPEC v1/v2) thiếu cột của bản sau: thêm tại chỗ, không mất dữ liệu.
        for table, col, typ in (
            ("reports", "group_id", "TEXT"),
            ("reports", "hold_max_batches", "REAL"),  # REAL để lưu được vô hạn (N = inf)
            ("pins", "pinned_seq", "INTEGER"),
            ("pins", "reason", "TEXT"),
            ("incidents", "row_keys", "TEXT"),  # SPEC 3.2
            ("incidents", "closed_at", "TEXT"),
        ):
            cols = {r[1] for r in self._db.execute(f"PRAGMA table_info({table})")}
            if col not in cols:
                self._db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ} NULL")
        self._migrate_v32()

    def _migrate_v32(self) -> None:
        """Sổ sách từ bản trước 3.2 (có Sửa/Chấp nhận/Bỏ): đổi trạng thái hồ sơ (mục 15.2 việc 2).

        da_sua/da_bo -> tu_dong_sach, chap_nhan -> da_tha. Hồ sơ đã đóng mà còn nằm trong ghim (B8 cũ
        chưa kịp gỡ) thì B8 mới không bao giờ xét lại: gỡ incident_id đó khỏi mọi ghim ngay tại đây.
        Hồ sơ cũ không có row_keys (NULL = rỗng): không tự đóng, chỉ Thả hoặc hết hạn.
        """
        old = {"da_sua": "tu_dong_sach", "da_bo": "tu_dong_sach", "chap_nhan": "da_tha"}
        with self.transaction():
            rows = self._db.execute(
                "SELECT incident_id, status FROM incidents WHERE status IN (?, ?, ?)", tuple(old)
            ).fetchall()
            if not rows:
                return
            for r in rows:
                self._db.execute(
                    "UPDATE incidents SET status = ? WHERE incident_id = ?",
                    (old[r["status"]], r["incident_id"]),
                )
            closed = {r["incident_id"] for r in rows}
            freed = []
            for p in self._db.execute("SELECT report_id, incident_ids FROM pins").fetchall():
                ids = json.loads(p["incident_ids"])
                left = [i for i in ids if i not in closed]
                if left == ids:
                    continue
                if left:
                    self._db.execute(
                        "UPDATE pins SET incident_ids = ? WHERE report_id = ?",
                        (json.dumps(left), p["report_id"]),
                    )
                else:
                    self._db.execute("DELETE FROM pins WHERE report_id = ?", (p["report_id"],))
                    freed.append(p["report_id"])
            moved = ", ".join(f"#{r['incident_id']} {r['status']}→{old[r['status']]}" for r in rows)
            msg = f"Chuyển sổ sách sang 3.2: {moved}"
            if freed:
                msg += f"; gỡ ghim mồ côi: {', '.join(freed)}"
            self.log_event("MIGRATE", msg)

    @contextmanager
    def transaction(self):
        """B5 + B6 trong một giao dịch: chết giữa chừng thì không để lại hồ sơ mà chưa ghim."""
        with self._lock:
            if self._db.in_transaction:  # lồng nhau: giao dịch ngoài lo
                yield
                return
            self._db.execute("BEGIN")
            try:
                yield
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")

    def _q(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    def _x(self, sql: str, args: tuple = ()) -> int:
        with self._lock:
            return self._db.execute(sql, args).lastrowid

    def raw(self, table: str) -> list[dict]:
        if table not in TABLES:
            raise ValueError(table)
        return [dict(r) for r in self._q(f"SELECT * FROM {table}")]

    # ---- reports -----------------------------------------------------------------------------
    def list_reports(self) -> list[Report]:
        return [
            Report(
                r["report_id"],
                r["name"],
                r["sql_text"],
                r["policy"],
                r["owner"] or "",
                r["group_id"],
                r["hold_max_batches"],
            )
            for r in self._q("SELECT * FROM reports ORDER BY rowid")
        ]

    def upsert_report(self, report: Report) -> None:
        self._x(
            "INSERT INTO reports (report_id, name, sql_text, policy, owner, group_id, hold_max_batches) "
            "VALUES (?,?,?,?,?,?,?) "
            "ON CONFLICT(report_id) DO UPDATE SET name=excluded.name, sql_text=excluded.sql_text, "
            "policy=excluded.policy, owner=excluded.owner, group_id=excluded.group_id, "
            "hold_max_batches=excluded.hold_max_batches",
            (
                report.report_id,
                report.name,
                report.sql,
                report.policy,
                report.owner,
                report.group_id,
                report.hold_max_batches,
            ),
        )

    def list_groups(self) -> list[ReportGroup]:
        return [
            ReportGroup(r["group_id"], r["name"])
            for r in self._q("SELECT * FROM groups ORDER BY rowid")
        ]

    def upsert_group(self, group: ReportGroup) -> None:
        self._x("INSERT OR REPLACE INTO groups VALUES (?,?)", (group.group_id, group.name))

    # ---- profiles ----------------------------------------------------------------------------
    def get_profiles(self) -> dict[str, ColumnProfile]:
        return {
            r["column_name"]: ColumnProfile(
                r["column_name"], r["median"], r["null_rate"], json.loads(r["categories"] or "[]")
            )
            for r in self._q("SELECT * FROM profiles")
        }

    def save_profile(self, p: ColumnProfile) -> None:
        self._x(
            "INSERT OR REPLACE INTO profiles VALUES (?,?,?,?)",
            (p.column, p.median, p.null_rate, json.dumps(p.categories, ensure_ascii=False)),
        )

    # ---- state -------------------------------------------------------------------------------
    def get_checked_snapshot(self, table: str) -> int | None:
        r = self._q("SELECT checked_snapshot FROM state WHERE table_name = ?", (table,))
        return r[0][0] if r else None

    def set_checked_snapshot(self, table: str, snapshot_id: int | None) -> None:
        self._x(
            "INSERT INTO state (table_name, checked_snapshot, auto_check) VALUES (?, ?, 0) "
            "ON CONFLICT(table_name) DO UPDATE SET checked_snapshot = excluded.checked_snapshot",
            (table, snapshot_id),
        )

    def get_auto_check(self, table: str) -> bool:
        r = self._q("SELECT auto_check FROM state WHERE table_name = ?", (table,))
        return bool(r and r[0][0])

    def set_auto_check(self, table: str, on: bool) -> None:
        self._x(
            "INSERT INTO state (table_name, checked_snapshot, auto_check) VALUES (?, NULL, ?) "
            "ON CONFLICT(table_name) DO UPDATE SET auto_check = excluded.auto_check",
            (table, int(on)),
        )

    # ---- snapshots_seen ----------------------------------------------------------------------
    def record_snapshot(
        self, table: str, snapshot_id: int, seq: int, status: str, rows_changed: int, note: str
    ) -> None:
        self._x(
            "INSERT OR REPLACE INTO snapshots_seen VALUES (?,?,?,?,?,?)",
            (table, snapshot_id, seq, status, rows_changed, note),
        )

    def list_snapshots_seen(self, table: str) -> list[dict]:
        return [
            dict(r)
            for r in self._q(
                "SELECT * FROM snapshots_seen WHERE table_name = ? ORDER BY seq", (table,)
            )
        ]

    # ---- incidents ---------------------------------------------------------------------------
    @staticmethod
    def _inc(r: sqlite3.Row) -> Incident:
        return Incident(
            table_name=r["table_name"],
            snapshot_id=r["snapshot_id"],
            prev_snapshot=r["prev_snapshot"],
            columns=json.loads(r["columns"]),
            drift_type=DriftType(r["drift_type"]),
            params=json.loads(r["params"]),
            evidence=json.loads(r["evidence"]),
            affected=json.loads(r["affected"]),
            priority=r["priority"],
            status=r["status"],
            fix_snapshot=r["fix_snapshot"],
            created_at=r["created_at"],
            incident_id=r["incident_id"],
            row_keys=json.loads(r["row_keys"] or "[]"),
            closed_at=r["closed_at"],
        )

    def add_incident(self, i: Incident) -> int:
        return self._x(
            "INSERT INTO incidents (table_name, snapshot_id, prev_snapshot, columns, drift_type, params,"
            " fix_snapshot, evidence, affected, row_keys, priority, status, closed_at, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                i.table_name,
                i.snapshot_id,
                i.prev_snapshot,
                json.dumps(i.columns),
                i.drift_type.value,
                json.dumps(i.params, ensure_ascii=False),
                i.fix_snapshot,
                json.dumps(i.evidence, ensure_ascii=False),
                json.dumps(i.affected),
                json.dumps(i.row_keys),
                i.priority,
                i.status,
                i.closed_at,
                i.created_at,
            ),
        )

    def get_incident(self, incident_id: int) -> Incident | None:
        r = self._q("SELECT * FROM incidents WHERE incident_id = ?", (incident_id,))
        return self._inc(r[0]) if r else None

    def list_incidents(self) -> list[Incident]:
        return [self._inc(r) for r in self._q("SELECT * FROM incidents ORDER BY incident_id")]

    def update_incident(self, incident_id: int, **fields) -> None:
        allowed = {"status", "fix_snapshot", "affected", "priority", "row_keys", "closed_at"}
        sets, args = [], []
        for k, v in fields.items():
            if k not in allowed:
                raise ValueError(k)
            sets.append(f"{k} = ?")
            args.append(json.dumps(v) if k in ("affected", "row_keys") else v)
        if sets:
            self._x(
                f"UPDATE incidents SET {', '.join(sets)} WHERE incident_id = ?",
                (*args, incident_id),
            )

    def add_verdict(self, incident_id: int, v: ReportVerdict) -> None:
        self._x(
            "INSERT INTO verdicts VALUES (?,?,?,?,?)",
            (incident_id, v.report_id, v.verdict.value, json.dumps(v.rule_ids), v.trace),
        )

    def list_verdicts(self, incident_id: int) -> list[ReportVerdict]:
        return [
            ReportVerdict(
                r["report_id"], Verdict(r["verdict"]), json.loads(r["rule_ids"]), r["trace"]
            )
            for r in self._q(
                "SELECT * FROM verdicts WHERE incident_id = ? ORDER BY rowid", (incident_id,)
            )
        ]

    # ---- incident_notes (SPEC 3.2 mục 11: Ghi chú) -------------------------------------------
    def add_note(self, incident_id: int, nguoi_ghi: str, noi_dung: str) -> None:
        self._x(
            "INSERT INTO incident_notes VALUES (?,?,?,?)",
            (incident_id, datetime.now().isoformat(timespec="seconds"), nguoi_ghi, noi_dung),
        )

    def list_notes(self, incident_id: int | None = None) -> list[dict]:
        if incident_id is None:
            rows = self._q("SELECT * FROM incident_notes ORDER BY rowid")
        else:
            rows = self._q(
                "SELECT * FROM incident_notes WHERE incident_id = ? ORDER BY rowid", (incident_id,)
            )
        return [dict(r) for r in rows]

    # ---- pins --------------------------------------------------------------------------------
    @staticmethod
    def _pin(r: sqlite3.Row) -> Pin:
        return Pin(
            r["report_id"],
            r["state"],
            r["snapshot_id"],
            json.loads(r["incident_ids"]),
            r["pinned_seq"],
            r["reason"],
        )

    def get_pin(self, report_id: str) -> Pin | None:
        r = self._q("SELECT * FROM pins WHERE report_id = ?", (report_id,))
        return self._pin(r[0]) if r else None

    def set_pin(self, p: Pin) -> None:
        self._x(
            "INSERT OR REPLACE INTO pins (report_id, state, snapshot_id, incident_ids, pinned_seq, "
            "reason) VALUES (?,?,?,?,?,?)",
            (
                p.report_id,
                p.state,
                p.snapshot_id,
                json.dumps(p.incident_ids),
                p.pinned_seq,
                p.reason,
            ),
        )

    def delete_pin(self, report_id: str) -> None:
        self._x("DELETE FROM pins WHERE report_id = ?", (report_id,))

    def list_pins(self) -> list[Pin]:
        return [self._pin(r) for r in self._q("SELECT * FROM pins ORDER BY report_id")]

    # ---- events ------------------------------------------------------------------------------
    def log_event(self, step: str, message: str) -> None:
        self._x(
            "INSERT INTO events VALUES (?,?,?)",
            (datetime.now().isoformat(timespec="milliseconds"), step, message),
        )

    def list_events(self, limit: int = 200) -> list[dict]:
        rows = self._q("SELECT rowid AS id, * FROM events ORDER BY rowid DESC LIMIT ?", (limit,))
        return [dict(r) for r in reversed(rows)]

    # ---- renders (B9): báo cáo đã hiện snapshot nào ----------------------------------------
    def add_render(
        self, report_id: str, snapshot_id: int | None, state: str, incident_ids: list[int]
    ) -> None:
        self._x(
            "INSERT INTO renders VALUES (?,?,?,?,?)",
            (
                datetime.now().isoformat(timespec="milliseconds"),
                report_id,
                snapshot_id,
                state,
                json.dumps(incident_ids),
            ),
        )

    def list_renders(self, limit: int = 1000) -> list[dict]:
        rows = self._q("SELECT * FROM renders ORDER BY rowid DESC LIMIT ?", (limit,))
        return [{**dict(r), "incident_ids": json.loads(r["incident_ids"])} for r in reversed(rows)]

    # ---- published (B9) ----------------------------------------------------------------------
    def get_published(self, report_id: str) -> dict | None:
        r = self._q("SELECT * FROM published WHERE report_id = ?", (report_id,))
        return dict(r[0]) if r else None

    def set_published(self, report_id: str, snapshot_id: int | None, trang_thai: str) -> None:
        self._x(
            "INSERT OR REPLACE INTO published VALUES (?,?,?,?)",
            (report_id, snapshot_id, trang_thai, datetime.now().isoformat(timespec="seconds")),
        )

    def reset(self) -> None:
        with self._lock:
            for t in TABLES:
                self._db.execute(f"DELETE FROM {t}")
