"""Bộ nạp CDC của demo đủ đường ống (M18): Debezium nhúng (pydbzengine) đọc WAL của Postgres nguồn rồi GHI THÊM vào
nhật ký Iceberg `dirty_<bảng>_log`, mỗi lô một snapshot gắn tag `b<B>` (định dạng của `demo/load.py`, đầu vào của
`readguard.engines.trino.TrinoGate`). Chạy liên tục trong container `cdc`: `python -m demo.pipeline.cdc`.

    Postgres WAL --(Debezium, pgoutput)--> handler --ghi trước--> journal SQLite (fsync)
                                                                      |  luồng xả: gặp marker của lô B
                                                                      v
                       gán lô B, đánh `_lsn` → append orders, lineitem (mỗi bảng một commit) → tag b<B>

Vì sao có journal (học từ hệ thống cũ, NOTES.md): Debezium ghi offset ngay sau khi handler trả về, còn ta chỉ ghi
Iceberg khi đủ lô. Ghi journal trước khi trả về nên offset chỉ tiến khi sự kiện đã nằm trên đĩa. Khóa
(txId, LSN Postgres, bảng, op) chống lặp khi Debezium gửi lại sau khởi động lại. Mỗi snapshot ghi lô của nó vào
`snapshot summary`, nên nếu chết giữa lúc append và gắn tag, lần sau chỉ gắn tag, không append lần hai.

`_lsn` của nhật ký: số nguyên tăng ngặt theo thứ tự Debezium giao sự kiện (thứ tự WAL), toàn cục qua hai bảng, đánh
khi gán lô và lưu trong journal (chạy lại cho cùng số). LSN gốc của Postgres chỉ giữ trong journal.

Module này chỉ dùng `readguard` và `demo.pipeline.source` (container không có `bench`).
"""

from __future__ import annotations

import datetime as dt
import gc
import json
import logging
import os
import signal
import sqlite3
import threading
import time
from decimal import Decimal
from pathlib import Path

import pyarrow as pa

from demo.pipeline import source as P
from readguard import schema as S

log = logging.getLogger("cdc")

STATE_DIR = Path(os.environ.get("CDC_STATE_DIR", "/state"))
CHUNK = 50_000  # số dòng journal đọc mỗi lần khi dựng bảng Arrow
EPOCH = dt.date(1970, 1, 1)
BATCH_PROP = "readguard.batch"  # khóa trong snapshot summary: lô của snapshot


# ---- bản ghi Debezium → dòng nhật ký ----------------------------------------------------------------------------
def parse(value: dict) -> dict | None:
    """Một sự kiện Debezium (JSON, schema tắt) → {key, table, op, row, pg_lsn} hoặc {.., marker: B}; None nếu bỏ qua.

    `row` là list giá trị theo thứ tự cột của bảng, giữ nguyên mã hóa của Debezium (số thập phân là chuỗi, DATE là
    số ngày kể từ 1970-01-01); `typed` đổi sang kiểu thật khi dựng bảng Arrow. `r` (đọc từ snapshot) tính là `c`."""
    op = value.get("op")
    if op not in ("c", "r", "u", "d"):
        return None  # 't' (truncate), 'm' (message)
    src = value.get("source") or {}
    table = src.get("table")
    image = value.get("before") if op == "d" else value.get("after")
    if image is None:
        raise ValueError(
            f"Sự kiện {op} của {table} không có ảnh dòng (thiếu REPLICA IDENTITY FULL?)"
        )
    # Khóa chống lặp gồm cả khóa chính của dòng: COPY (lô 0) ghi nhiều dòng trong MỘT bản ghi WAL
    # (heap_multi_insert), nên nhiều sự kiện cùng (txId, LSN). Trong một giao dịch, (LSN, bảng, op, khóa) là duy nhất.
    pk = (
        [image.get("batch_id")]
        if table == P.MARKER
        else [image.get(k) for k in S.KEYS.get(table, [])]
    )
    key = f"{src.get('txId')}:{src.get('lsn')}:{table}:{op}:{json.dumps(pk)}"
    out = {"key": key, "table": table, "op": "c" if op == "r" else op, "pg_lsn": src.get("lsn")}
    if table == P.MARKER:
        out["marker"] = int(image["batch_id"])
        out["row"] = None
        return out
    if table not in S.LOGGED_TABLES:
        return None
    missing = [c for c in S.names(table) if c not in image]
    if missing:
        raise ValueError(
            f"Sự kiện {op} của {table} thiếu cột {missing} (thiếu REPLICA IDENTITY FULL?)"
        )
    out["row"] = [image[c] for c in S.names(table)]
    return out


def typed(value, sql_type: str):
    """Giá trị theo mã hóa của Debezium → giá trị Python đúng kiểu cột (`decimal.handling.mode=string`, DATE ngày)."""
    if value is None:
        return None
    if sql_type.startswith("DECIMAL"):
        return Decimal(value)
    if sql_type == "DATE":
        return EPOCH + dt.timedelta(days=int(value))
    return value


def to_arrow(table: str, rows: list[tuple[list, int, int, str]]) -> pa.Table:
    """Các dòng (row, _batch_id, _lsn, _op) của một bảng → bảng Arrow đúng `readguard.schema.log_cols`."""
    cols = S.COLS[table]
    data = {c: [typed(r[0][i], t) for r in rows] for i, (c, t) in enumerate(cols)}
    data["_batch_id"] = [r[1] for r in rows]
    data["_lsn"] = [r[2] for r in rows]
    data["_op"] = [r[3] for r in rows]
    return pa.table(data, schema=S.arrow_schema(S.log_cols(table)))


# ---- journal ------------------------------------------------------------------------------------------------------
class Journal:
    """Sự kiện đã nhận, trên đĩa (SQLite, `synchronous=FULL`). Một dòng cho mỗi sự kiện, giữ lại sau khi xả để chống
    lặp. `markers` ghi lô nào đã thấy marker, đã gán lô, đã xả."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS events (
                seq INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE, tbl TEXT, op TEXT, row TEXT,
                pg_lsn INTEGER, batch INTEGER, out_lsn INTEGER, received REAL);
            CREATE INDEX IF NOT EXISTS events_batch ON events (batch, tbl, out_lsn);
            CREATE TABLE IF NOT EXISTS markers (
                batch INTEGER PRIMARY KEY, seq INTEGER, received REAL, first_received REAL,
                n_events INTEGER, assigned_at REAL, flushed_at REAL);
            CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v INTEGER);
            """
        )
        self.lock = threading.Lock()

    def append(self, events: list[dict]) -> int:
        """Ghi một lượt sự kiện (một giao dịch SQLite). Trả số sự kiện mới (đã có thì bỏ qua)."""
        now = time.time()
        with self.lock:
            added = 0
            self.db.execute("BEGIN")
            for e in events:
                cur = self.db.execute(
                    "INSERT OR IGNORE INTO events (key, tbl, op, row, pg_lsn, received) VALUES (?,?,?,?,?,?)",
                    (
                        e["key"],
                        e["table"],
                        e["op"],
                        None if e["row"] is None else json.dumps(e["row"]),
                        e["pg_lsn"],
                        now,
                    ),
                )
                added += cur.rowcount
                if "marker" in e and cur.rowcount:
                    self.db.execute(
                        "INSERT OR IGNORE INTO markers (batch, seq, received) VALUES (?, ?, ?)",
                        (e["marker"], cur.lastrowid, now),
                    )
            self.db.execute("COMMIT")
            return added

    def next_marker(self) -> int | None:
        """Lô nhỏ nhất đã thấy marker mà chưa xả."""
        with self.lock:
            r = self.db.execute(
                "SELECT min(batch) FROM markers WHERE flushed_at IS NULL"
            ).fetchone()
        return r[0]

    def assign(self, batch: int) -> int:
        """Gán lô `batch` cho mọi sự kiện chưa có lô đứng trước marker của nó, và đánh `_lsn` nối tiếp. Chạy lại không
        đổi gì (đã gán thì thôi). Trả số sự kiện của lô."""
        with self.lock:
            m = self.db.execute(
                "SELECT seq, assigned_at FROM markers WHERE batch = ?", (batch,)
            ).fetchone()
            if m[1] is None:
                self.db.execute("BEGIN")
                last = self.db.execute("SELECT v FROM meta WHERE k = 'last_lsn'").fetchone()
                last = 0 if last is None else last[0]
                # Số thứ tự tính một lần trong truy vấn con của FROM (SQLite ≥ 3.33), trước khi cập nhật.
                self.db.execute(
                    "UPDATE events SET batch = ?, out_lsn = ? + r.rn FROM (SELECT seq, row_number() "
                    "OVER (ORDER BY seq) AS rn FROM events WHERE batch IS NULL AND tbl <> ? AND seq < ?) AS r "
                    "WHERE events.seq = r.seq",
                    (batch, last, P.MARKER, m[0]),
                )
                n, first, top = self.db.execute(
                    "SELECT COUNT(*), min(received), max(out_lsn) FROM events WHERE batch = ?",
                    (batch,),
                ).fetchone()
                self.db.execute(
                    "INSERT OR REPLACE INTO meta VALUES ('last_lsn', ?)", (top if n else last,)
                )
                self.db.execute(
                    "UPDATE markers SET assigned_at = ?, n_events = ?, first_received = ? WHERE batch = ?",
                    (time.time(), n, first, batch),
                )
                self.db.execute("COMMIT")
            return self.db.execute(
                "SELECT n_events FROM markers WHERE batch = ?", (batch,)
            ).fetchone()[0]

    def rows(self, batch: int, table: str):
        """Các dòng (row, _batch_id, _lsn, _op) của một lô, một bảng, theo `_lsn`, từng khúc `CHUNK` dòng.

        Đọc bằng kết nối riêng (WAL cho đọc song song), để handler của Debezium vẫn ghi được trong lúc xả."""
        db = sqlite3.connect(self.path)
        try:
            cur = db.execute(
                "SELECT row, out_lsn, op FROM events WHERE batch = ? AND tbl = ? ORDER BY out_lsn",
                (batch, table),
            )
            while chunk := cur.fetchmany(CHUNK):
                yield [(json.loads(r), batch, lsn, op) for r, lsn, op in chunk]
        finally:
            db.close()

    def flushed(self, batch: int) -> None:
        with self.lock:
            self.db.execute(
                "UPDATE markers SET flushed_at = ? WHERE batch = ?", (time.time(), batch)
            )

    def status(self) -> dict:
        with self.lock:
            pending = self.db.execute(
                "SELECT COUNT(*) FROM events WHERE batch IS NULL AND tbl <> ?", (P.MARKER,)
            ).fetchone()[0]
            loaded = self.db.execute(
                "SELECT max(batch) FROM markers WHERE flushed_at IS NOT NULL"
            ).fetchone()[0]
            recent = self.db.execute(
                "SELECT batch, n_events, first_received, received, flushed_at FROM markers "
                "ORDER BY batch DESC LIMIT 40"
            ).fetchall()
        return {
            "loaded_batch": -1 if loaded is None else loaded,
            "pending_events": pending,
            "batches": [
                {
                    "batch": b,
                    "events": n,
                    "first_event": f,
                    "marker": m,
                    "tagged": t,
                }
                for b, n, f, m, t in recent
            ],
        }


# ---- ghi Iceberg --------------------------------------------------------------------------------------------------
def _done(tbl, batch: int) -> bool:
    """Snapshot hiện tại của bảng đã là snapshot của lô `batch` (lần trước append xong mà chưa kịp gắn tag)."""
    snap = tbl.current_snapshot()
    return (
        snap is not None and snap.summary is not None and snap.summary.get(BATCH_PROP) == str(batch)
    )


def _append(tbl, a: pa.Table, batch: int) -> None:
    if not _done(tbl, batch):
        tbl.append(a, snapshot_properties={BATCH_PROP: str(batch)})


PG_ARROW = {
    "bigint": pa.int64(),
    "integer": pa.int32(),
    "smallint": pa.int16(),
    "double precision": pa.float64(),
    "real": pa.float32(),
    "character varying": pa.string(),
    "text": pa.string(),
    "character": pa.string(),
    "date": pa.date32(),
    "boolean": pa.bool_(),
}


def pg_arrow(data_type: str, precision, scale) -> pa.DataType:
    """Kiểu cột Postgres (information_schema) → kiểu Arrow; numeric(p,s) → decimal128(p,s) để không lệch số."""
    if data_type == "numeric":
        return pa.decimal128(int(precision), int(scale))
    return PG_ARROW[data_type]


def static_tables(pg: P.PgConfig) -> dict[str, pa.Table]:
    """Bảng tĩnh đọc thẳng từ Postgres nguồn (không qua CDC; chỉ nạp ở lô 0, như `demo/load.py::_load_batch`)."""
    import psycopg

    out = {}
    with psycopg.connect(pg.dsn()) as conn, conn.cursor() as cur:
        for t in S.STATIC_TABLES:
            cur.execute(
                "SELECT column_name, data_type, numeric_precision, numeric_scale FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = %s ORDER BY ordinal_position",
                [t],
            )
            cols = cur.fetchall()
            schema = pa.schema([(c, pg_arrow(d, p, s)) for c, d, p, s in cols])
            cur.execute(f"SELECT {', '.join(c for c, *_ in cols)} FROM {t}")
            rows = cur.fetchall()
            out[t] = pa.table(
                {c: [r[i] for r in rows] for i, (c, *_) in enumerate(cols)}, schema=schema
            )
    return out


class Loader:
    """Xả từng lô đã đủ (đã thấy marker) từ journal vào Iceberg, đúng thứ tự lô."""

    def __init__(self, journal: Journal, pg: P.PgConfig, cat=None) -> None:
        from readguard.engines.trino import iceberg_catalog

        self.journal, self.pg = journal, pg
        self.cat = cat or iceberg_catalog()
        self.last_error: str | None = None

    def flush(self, batch: int) -> None:
        from pyiceberg.exceptions import NamespaceAlreadyExistsError

        from readguard.engines.trino import ns, table, tag

        n = self.journal.assign(batch)
        try:
            self.cat.create_namespace(ns())
        except NamespaceAlreadyExistsError:
            pass
        if batch == 0:
            for t, a in static_tables(self.pg).items():
                ident = f"{ns()}.{t}"
                if self.cat.table_exists(ident):
                    if _done(self.cat.load_table(ident), 0):
                        continue
                    self.cat.drop_table(ident)
                _append(self.cat.create_table(ident, schema=a.schema), a, 0)
        # orders trước, bảng giám sát sau: tag của bảng giám sát là tín hiệu "lô đã nạp" mà ReadGuard đọc.
        order = [t for t in S.LOGGED_TABLES if t != S.MONITORED_TABLE] + [S.MONITORED_TABLE]
        for t in order:
            name = S.log_table("dirty", t)
            parts = [to_arrow(t, rows) for rows in self.journal.rows(batch, t)]
            tbl = table(self.cat, name, S.arrow_schema(S.log_cols(t)))
            if parts:
                _append(tbl, pa.concat_tables(parts), batch)
                tbl = self.cat.load_table(tbl.name())
            del parts
            tag(tbl, batch)
        self.journal.flushed(batch)
        log.info("Lô %d: %d sự kiện đã ghi vào Iceberg, gắn tag b%d", batch, n, batch)

    def loop(self, stop: threading.Event) -> None:
        last_status = 0.0
        while not stop.is_set():
            b = self.journal.next_marker()
            if b is not None:
                try:
                    self.flush(b)
                    self.last_error = None
                    gc.collect()  # dọn hệ thống tệp S3 của các bảng vừa nạp (giữ socket)
                except Exception as e:  # noqa: BLE001 - ghi lỗi rồi thử lại, không mất sự kiện (đã ở journal)
                    self.last_error = f"lô {b}: {type(e).__name__}: {e}"[:500]
                    log.exception("Ghi Iceberg lô %s thất bại, sẽ thử lại", b)
                    time.sleep(3)
                continue
            if time.time() - last_status > 2:
                self.write_status()
                last_status = time.time()
            time.sleep(0.3)

    def write_status(self) -> None:
        st = self.journal.status() | {
            "last_error": self.last_error,
            "updated_at": time.time(),
            "namespace": os.environ.get("CG_NAMESPACE", ""),
        }
        tmp = STATE_DIR / "status.json.tmp"
        tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
        tmp.replace(STATE_DIR / "status.json")


# ---- Debezium -----------------------------------------------------------------------------------------------------
def debezium_props(pg: P.PgConfig, state: Path) -> dict:
    """Thuộc tính Debezium nhúng (cú pháp đã kiểm ở NOTES.md việc 5; khác: no_data, publication và slot có sẵn,
    số thập phân dạng chuỗi)."""
    return {
        "name": "readguard-cdc",
        "connector.class": "io.debezium.connector.postgresql.PostgresConnector",
        "offset.storage": "org.apache.kafka.connect.storage.FileOffsetBackingStore",
        "offset.storage.file.filename": str(state / "offsets.dat"),
        "offset.flush.interval.ms": "1000",
        "database.hostname": pg.host,
        "database.port": str(pg.port),
        "database.user": pg.user,
        "database.password": pg.password,
        "database.dbname": pg.dbname,
        "topic.prefix": "readguard",
        "table.include.list": ",".join(f"public.{t}" for t in [*S.LOGGED_TABLES, P.MARKER]),
        "plugin.name": "pgoutput",
        "slot.name": P.SLOT,
        "publication.name": P.PUBLICATION,
        "publication.autocreate.mode": "disabled",
        # Slot do ứng dụng tạo trước lô 0 nên mọi thay đổi đều nằm trong WAL: không cần (và không được) snapshot.
        "snapshot.mode": "no_data",
        "decimal.handling.mode": "string",
        "tombstones.on.delete": "false",
        "max.batch.size": "2048",
        "max.queue.size": "8192",
        "key.converter.schemas.enable": "false",
        "value.converter.schemas.enable": "false",
    }


def wait_source(pg: P.PgConfig) -> None:
    """Đợi ứng dụng dựng xong Postgres nguồn (publication và slot là điều kiện để Debezium chạy với no_data)."""
    import psycopg

    while True:
        try:
            with psycopg.connect(pg.dsn(), connect_timeout=5) as c, c.cursor() as cur:
                cur.execute(
                    "SELECT (SELECT COUNT(*) FROM pg_publication WHERE pubname = %s), "
                    "(SELECT COUNT(*) FROM pg_replication_slots WHERE slot_name = %s)",
                    [P.PUBLICATION, P.SLOT],
                )
                if cur.fetchone() == (1, 1):
                    return
        except psycopg.OperationalError:
            pass
        log.info(
            "Đợi ứng dụng dựng Postgres nguồn (publication %s, slot %s)...", P.PUBLICATION, P.SLOT
        )
        time.sleep(5)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    from readguard import config

    S.use(config.load(os.environ.get("CG_CONFIG", "/app/readguard.yaml")))
    from pydbzengine import BasePythonChangeHandler, DebeziumJsonEngine

    pg = P.PgConfig()
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    journal = Journal(STATE_DIR / "journal.sqlite")
    loader = Loader(journal, pg)
    stop = threading.Event()
    # Luồng xả chạy ngay (status.json cho healthcheck), cả khi còn đợi ứng dụng dựng Postgres nguồn.
    threading.Thread(target=loader.loop, args=(stop,), daemon=True).start()
    wait_source(pg)

    class Handler(BasePythonChangeHandler):
        def handleJsonBatch(self, records):
            events = []
            for r in records:
                v = r.value()
                if v is None:
                    continue
                e = parse(json.loads(str(v)))
                if e is not None:
                    events.append(e)
            if events:
                added = journal.append(events)
                log.info("Nhận %d sự kiện (%d mới)", len(events), added)

    engine = DebeziumJsonEngine(
        properties=debezium_props(pg, STATE_DIR),
        handler=Handler(),
        jvm_opts=[f"-Xmx{os.environ.get('CDC_JVM_HEAP', '192m')}", "-Xms64m"],
    )

    def shutdown(*_):
        log.info("Dừng bộ nạp CDC")
        stop.set()
        engine.close()
        os._exit(0)  # JVM còn luồng non-daemon (NOTES.md, việc 5)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    log.info("Bộ nạp CDC chạy, namespace %s", os.environ.get("CG_NAMESPACE", ""))
    engine.run()
    shutdown()


if __name__ == "__main__":
    main()
