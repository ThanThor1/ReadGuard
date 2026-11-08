"""Bộ nạp CDC: Debezium nhúng (pydbzengine) -> Iceberg `raw.orders` qua Trino MERGE (mục 6.5).

Thành phần riêng (folder cdc/, SPEC 3.3 mục 5), đóng vai pipeline có sẵn của công ty: không biết
ContractGate tồn tại, không import gì của các folder khác.

Luồng dữ liệu:
    Postgres WAL --(Debezium, pgoutput)--> handleJsonBatch --ghi--> nhật ký SQLite (fsync)
                                                                      |
                     luồng xả: hết FLUSH_IDLE_SECONDS không có sự kiện mới
                                                                      v
                                     MỘT câu MERGE = MỘT snapshot Iceberg

Vì sao có nhật ký: Debezium đánh dấu offset ngay sau khi handler trả về, còn ta gom sự kiện theo
khoảng lặng. Ghi nhật ký trước khi trả về nên offset chỉ tiến khi sự kiện đã nằm trên đĩa (không
mất). Khóa (txId, lsn, op, order_id) chống lặp khi Debezium gửi lại sau khi khởi động lại. Nếu chết
giữa lúc MERGE xong mà chưa đánh dấu, lần sau so ảnh sau với bảng: đã áp rồi thì chỉ đánh dấu.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import signal
import sqlite3
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import trino

from cdc_ingest.nguon import COLUMNS, ORDERS_DDL, PgConfig

log = logging.getLogger("cdc_ingest")

FLUSH_IDLE_SECONDS = float(os.environ.get("FLUSH_IDLE_SECONDS", "3"))
STATE_DIR = Path(os.environ.get("CDC_STATE_DIR", "/state"))
TRINO_HOST = os.environ.get("TRINO_HOST", "trino")
TRINO_PORT = int(os.environ.get("TRINO_PORT", "8080"))
ICEBERG_TABLE = os.environ.get("ICEBERG_TABLE", "iceberg.raw.orders")

TYPES = {
    "order_id": "BIGINT",
    "created_at": "TIMESTAMP(6)",
    "price": "DOUBLE",
    "discount": "DOUBLE",
    "status": "VARCHAR",
    "customer_email": "VARCHAR",
    "_cdc_ts": "TIMESTAMP(6)",
}
ALL_COLS = (*COLUMNS, "_cdc_ts")


# --------------------------------------------------------------------------------------------
# Nhật ký sự kiện
# --------------------------------------------------------------------------------------------


class Journal:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=FULL")
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS events (
                seq INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE, op TEXT,
                order_id INTEGER, row TEXT, flushed INTEGER DEFAULT 0, received_at REAL)"""
        )
        self._lock = threading.Lock()

    def append(self, events: list[dict]) -> int:
        with self._lock:
            before = self._db.total_changes
            self._db.execute("BEGIN")
            for e in events:
                self._db.execute(
                    "INSERT OR IGNORE INTO events (key, op, order_id, row, received_at) VALUES (?,?,?,?,?)",
                    (e["key"], e["op"], e["order_id"], json.dumps(e["row"]), time.time()),
                )
            self._db.execute("COMMIT")
            return self._db.total_changes - before

    def pending(self) -> list[dict]:
        with self._lock:
            cur = self._db.execute(
                "SELECT seq, op, order_id, row FROM events WHERE flushed = 0 ORDER BY seq"
            )
            return [
                {"seq": s, "op": op, "order_id": oid, "row": json.loads(row)}
                for s, op, oid, row in cur
            ]

    def mark_flushed(self, max_seq: int) -> None:
        with self._lock:
            self._db.execute(
                "UPDATE events SET flushed = 1 WHERE seq <= ? AND flushed = 0", (max_seq,)
            )

    def last_received(self) -> float | None:
        with self._lock:
            return self._db.execute(
                "SELECT MAX(received_at) FROM events WHERE flushed = 0"
            ).fetchone()[0]


# --------------------------------------------------------------------------------------------
# Chuyển sự kiện Debezium -> dòng Iceberg
# --------------------------------------------------------------------------------------------


def _micros_to_dt(v) -> datetime | None:
    if v is None:
        return None
    return datetime.fromtimestamp(v / 1_000_000, tz=UTC).replace(tzinfo=None)


def parse_event(value: dict) -> dict | None:
    """Sự kiện Debezium (schema tắt) -> {key, op, order_id, row}. None với sự kiện bỏ qua."""
    op = value.get("op")
    if op not in ("c", "r", "u", "d"):
        return None  # 't' (truncate), 'm' (message)...
    src = value.get("source") or {}
    image = value.get("after") if op != "d" else value.get("before")
    if not image:
        return None
    oid = image["order_id"]
    row = None
    if op != "d":
        row = {c: image.get(c) for c in COLUMNS}
        row["created_at"] = _micros_to_dt(row["created_at"]).isoformat(sep=" ")
        row["_cdc_ts"] = (
            datetime.fromtimestamp(src.get("ts_ms", 0) / 1000, tz=UTC)
            .replace(tzinfo=None)
            .isoformat(sep=" ")
        )
    key = f"{src.get('txId')}:{src.get('lsn')}:{op}:{oid}"
    return {"key": key, "op": "d" if op == "d" else "u", "order_id": oid, "row": row}


def _lit(col: str, v) -> str:
    t = TYPES[col]
    if v is None:
        return f"CAST(NULL AS {t})"
    if t == "BIGINT":
        return f"BIGINT '{int(v)}'"
    if t == "DOUBLE":
        return f"DOUBLE '{float(v)!r}'"
    if t.startswith("TIMESTAMP"):
        return f"CAST(TIMESTAMP '{v}' AS TIMESTAMP(6))"
    s = str(v).replace("'", "''")
    return f"CAST('{s}' AS VARCHAR)"


def latest_per_order(events: list[dict]) -> list[dict]:
    """MERGE không cho một dòng đích khớp nhiều dòng nguồn: giữ sự kiện cuối của mỗi order_id."""
    last: dict[int, dict] = {}
    for e in events:
        last[e["order_id"]] = e
    return list(last.values())


def build_merge(events: list[dict], table: str = ICEBERG_TABLE) -> str:
    rows = []
    for e in latest_per_order(events):
        r = e["row"] or {}
        vals = [f"'{e['op']}'", _lit("order_id", e["order_id"])]
        vals += [_lit(c, r.get(c)) for c in ALL_COLS if c != "order_id"]
        rows.append("(" + ", ".join(vals) + ")")
    cols = ", ".join(["op", *ALL_COLS])
    upd = ", ".join(f"{c} = s.{c}" for c in ALL_COLS if c != "order_id")
    ins = ", ".join(f"s.{c}" for c in ALL_COLS)
    return (
        f"MERGE INTO {table} t USING (VALUES\n  " + ",\n  ".join(rows) + f"\n) AS s({cols})\n"
        "ON t.order_id = s.order_id\n"
        "WHEN MATCHED AND s.op = 'd' THEN DELETE\n"
        f"WHEN MATCHED THEN UPDATE SET {upd}\n"
        f"WHEN NOT MATCHED AND s.op <> 'd' THEN INSERT VALUES ({ins})"
    )


# --------------------------------------------------------------------------------------------
# Ghi vào Iceberg
# --------------------------------------------------------------------------------------------


class IcebergWriter:
    def __init__(self) -> None:
        self._conn = trino.dbapi.connect(
            host=TRINO_HOST, port=TRINO_PORT, user="cdc_ingest", catalog="iceberg"
        )

    def _exec(self, sql: str):
        cur = self._conn.cursor()
        cur.execute(sql)
        return cur.fetchall()

    def ensure_table(self) -> None:
        catalog, schema, _ = ICEBERG_TABLE.split(".")
        self._exec(f"CREATE SCHEMA IF NOT EXISTS {catalog}.{schema}")
        cols = ", ".join(f"{c} {TYPES[c]}" for c in ALL_COLS)
        self._exec(f"CREATE TABLE IF NOT EXISTS {ICEBERG_TABLE} ({cols}) WITH (format_version = 2)")

    def already_applied(self, events: list[dict]) -> bool:
        """Lần MERGE trước có thể đã xong mà chưa kịp đánh dấu: ảnh sau trùng bảng thì đã áp."""
        latest = latest_per_order(events)
        ids = ", ".join(str(int(e["order_id"])) for e in latest)
        cur_rows = self._exec(
            f"SELECT {', '.join(ALL_COLS)} FROM {ICEBERG_TABLE} WHERE order_id IN ({ids})"
        )
        table = {r[0]: r for r in cur_rows}
        for e in latest:
            have = table.get(e["order_id"])
            if e["op"] == "d":
                if have is not None:
                    return False
                continue
            if have is None:
                return False
            ts = have[ALL_COLS.index("_cdc_ts")]
            if ts is None or ts.isoformat(sep=" ") != e["row"]["_cdc_ts"]:
                return False
        return True

    def merge(self, events: list[dict]) -> None:
        self._exec(build_merge(events))


# --------------------------------------------------------------------------------------------
# Chương trình chính
# --------------------------------------------------------------------------------------------


class Ingest:
    def __init__(self) -> None:
        self.journal = Journal(STATE_DIR / "journal.sqlite")
        self.writer = IcebergWriter()
        self.flushes = 0
        self.last_flush_at: str | None = None
        self.last_error: str | None = None
        self.stop = threading.Event()
        self._recovered = False

    def write_status(self) -> None:
        pend = self.journal.pending()
        status = {
            "pending": len(pend),
            "flushes": self.flushes,
            "last_flush_at": self.last_flush_at,
            "last_error": self.last_error,
            "updated_at": datetime.now(UTC).isoformat(),
            "flush_idle_seconds": FLUSH_IDLE_SECONDS,
        }
        tmp = STATE_DIR / "status.json.tmp"
        tmp.write_text(json.dumps(status))
        tmp.replace(STATE_DIR / "status.json")

    def flush_if_idle(self) -> None:
        last = self.journal.last_received()
        if last is None or time.time() - last < FLUSH_IDLE_SECONDS:
            return
        pend = self.journal.pending()
        if not pend:
            return
        max_seq = pend[-1]["seq"]
        try:
            self.writer.ensure_table()
            if not self._recovered and self.writer.already_applied(pend):
                log.info(
                    "Lô %d sự kiện đã có trong Iceberg (khởi động lại), chỉ đánh dấu", len(pend)
                )
            else:
                self.writer.merge(pend)
                self.flushes += 1
                log.info(
                    "Đã ghi %d sự kiện (%d đơn) thành một commit",
                    len(pend),
                    len(latest_per_order(pend)),
                )
            self._recovered = True
            self.journal.mark_flushed(max_seq)
            self.last_flush_at = datetime.now(UTC).isoformat()
            self.last_error = None
        except Exception as e:
            self.last_error = str(e)[:500]
            log.exception("Ghi Iceberg thất bại, sẽ thử lại")
            time.sleep(2)

    def flusher(self) -> None:
        while not self.stop.is_set():
            self.flush_if_idle()
            with contextlib.suppress(OSError):
                self.write_status()
            time.sleep(0.5)


def debezium_props(cfg: PgConfig) -> dict:
    return {
        "name": "cg-orders-cdc",
        "connector.class": "io.debezium.connector.postgresql.PostgresConnector",
        "offset.storage": "org.apache.kafka.connect.storage.FileOffsetBackingStore",
        "offset.storage.file.filename": str(STATE_DIR / "offsets.dat"),
        "offset.flush.interval.ms": "1000",
        "database.hostname": cfg.host,
        "database.port": str(cfg.port),
        "database.user": cfg.user,
        "database.password": cfg.password,
        "database.dbname": cfg.source_db,
        "topic.prefix": "cg",
        "table.include.list": "public.orders",
        "plugin.name": "pgoutput",
        "slot.name": "cg_orders_slot",
        "publication.name": "cg_orders_pub",
        "publication.autocreate.mode": "filtered",
        "snapshot.mode": "initial",
        "tombstones.on.delete": "false",
        "decimal.handling.mode": "double",
        "key.converter.schemas.enable": "false",
        "value.converter.schemas.enable": "false",
    }


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    import psycopg
    from pydbzengine import BasePythonChangeHandler, DebeziumJsonEngine

    cfg = PgConfig()
    # Publication kiểu `filtered` cần bảng nguồn tồn tại lúc Debezium khởi động.
    for _ in range(60):
        try:
            with psycopg.connect(cfg.dsn(cfg.source_db), autocommit=True) as c:
                c.execute(ORDERS_DDL)
            break
        except psycopg.OperationalError:
            time.sleep(2)

    ingest = Ingest()
    for _ in range(60):
        try:
            ingest.writer.ensure_table()
            break
        except Exception:  # noqa: BLE001 - Trino chưa sẵn sàng
            time.sleep(3)

    class Handler(BasePythonChangeHandler):
        def handleJsonBatch(self, records):
            events = []
            for r in records:
                v = r.value()
                if v is None:
                    continue
                e = parse_event(json.loads(str(v)))
                if e is not None:
                    events.append(e)
            if events:
                added = ingest.journal.append(events)
                log.info("Nhận %d sự kiện (%d mới)", len(events), added)

    t = threading.Thread(target=ingest.flusher, daemon=True)
    t.start()
    engine = DebeziumJsonEngine(
        properties=debezium_props(cfg),
        handler=Handler(),
        jvm_opts=["-Xmx256m", "-Xms64m"],
    )

    def _shutdown(*_):
        log.info("Dừng bộ nạp CDC")
        ingest.stop.set()
        engine.close()
        os._exit(0)  # JVM còn luồng non-daemon (xem NOTES.md, giai đoạn 0)

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)
    log.info("Bộ nạp CDC chạy, FLUSH_IDLE_SECONDS=%s", FLUSH_IDLE_SECONDS)
    engine.run()
    _shutdown()


if __name__ == "__main__":
    main()
