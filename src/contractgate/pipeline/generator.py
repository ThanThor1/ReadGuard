"""Bo sinh don hang - dong vai UNG DUNG CUA CONG TY (muc 6.4).

Khoi `pipeline/` la he thong co san: KHONG import gi tu contractgate.core hay contractgate.gate.
Moi lan "gui lo": sinh 100-150 don, INSERT vao Postgres nguon trong mot giao dich, dong thoi ghi
ban CHUA DRIFT cua cung cac don vao database `truth` (khong duoc CDC theo doi).
"""

from __future__ import annotations

import math
import os
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta

SCENARIOS = ("normal", "unit_change", "new_value", "null_spike")
STATUSES = (("PAID", 0.50), ("SHIPPED", 0.30), ("CANCELLED", 0.12), ("REFUNDED", 0.08))
NEW_STATUS = "HOAN_MOT_PHAN"
DEFAULT_SEED = 42
FIRST_DAY = date(2026, 1, 1)

ORDERS_DDL = """
CREATE TABLE IF NOT EXISTS orders (
    order_id        BIGINT PRIMARY KEY,
    created_at      TIMESTAMP NOT NULL,
    price           DOUBLE PRECISION,
    discount        DOUBLE PRECISION,
    status          VARCHAR(32),
    customer_email  VARCHAR(255)
)
"""
COLUMNS = ("order_id", "created_at", "price", "discount", "status", "customer_email")


@dataclass(frozen=True)
class PgConfig:
    host: str = os.environ.get("CG_PG_HOST", "localhost")
    port: int = int(os.environ.get("CG_PG_PORT", "55432"))
    user: str = os.environ.get("CG_PG_USER", "postgres")
    password: str = os.environ.get("CG_PG_PASSWORD", "postgres")
    source_db: str = os.environ.get("CG_PG_DB", "shop")
    truth_db: str = os.environ.get("CG_PG_TRUTH_DB", "truth")

    def dsn(self, db: str) -> str:
        return f"host={self.host} port={self.port} user={self.user} password={self.password} dbname={db}"


def _pick_status(rng: random.Random) -> str:
    x = rng.random()
    acc = 0.0
    for s, w in STATUSES:
        acc += w
        if x < acc:
            return s
    return STATUSES[-1][0]


def make_clean_orders(start_id: int, day: date, n: int, rng: random.Random) -> list[dict]:
    """Don binh thuong: gia nghin dong 50-2000 (trung vi ~300), giam gia 0-20%, email null ~1%."""
    out = []
    base = datetime(day.year, day.month, day.day, 8, 0, 0)
    for i in range(n):
        price = min(2000.0, max(50.0, math.exp(rng.gauss(math.log(300), 0.6))))
        price = round(price, 1)
        discount = round(price * rng.uniform(0.0, 0.20), 2)
        email = None if rng.random() < 0.01 else f"khach{start_id + i}@vidu.vn"
        out.append(
            {
                "order_id": start_id + i,
                "created_at": base + timedelta(seconds=rng.randint(0, 12 * 3600)),
                "price": price,
                "discount": discount,
                "status": _pick_status(rng),
                "customer_email": email,
            }
        )
    return out


def apply_scenario(clean: list[dict], scenario: str, rng: random.Random) -> list[dict]:
    """Ap kich ban drift O NGUON, giong loi do backend gay ra. Tra ve ban ghi vao Postgres nguon."""
    if scenario not in SCENARIOS:
        raise ValueError(f"Kịch bản không hợp lệ: {scenario}")
    out = []
    for row in clean:
        r = dict(row)
        if scenario == "unit_change":
            r["price"] = round(r["price"] * 1000, 1)
            r["discount"] = round(r["discount"] * 1000, 2)
        elif scenario == "new_value" and rng.random() < 0.30:
            r["status"] = NEW_STATUS
        elif scenario == "null_spike" and rng.random() < 0.40:
            r["customer_email"] = None
        out.append(r)
    return out


def make_batch(
    start_id: int, day: date, scenario: str = "normal", seed: int = DEFAULT_SEED, batch_no: int = 0
) -> tuple[list[dict], list[dict]]:
    """(dong ghi vao nguon, dong sach cho `truth`). Tat dinh theo (seed, batch_no)."""
    rng = random.Random(seed * 1_000_003 + batch_no)
    n = rng.randint(100, 150)
    clean = make_clean_orders(start_id, day, n, rng)
    return apply_scenario(clean, scenario, rng), clean


# --------------------------------------------------------------------------------------------
# Ghi vao Postgres (nguon) va database `truth`
# --------------------------------------------------------------------------------------------

BATCHES_DDL = """
CREATE TABLE IF NOT EXISTS batches (
    batch_no   INTEGER PRIMARY KEY,
    scenario   VARCHAR(32) NOT NULL,
    start_id   BIGINT NOT NULL,
    n_orders   INTEGER NOT NULL,
    sent_at    TIMESTAMP NOT NULL DEFAULT now()
)
"""


def ensure_tables(cfg: PgConfig | None = None) -> None:
    import psycopg

    cfg = cfg or PgConfig()
    with psycopg.connect(cfg.dsn(cfg.source_db), autocommit=True) as c:
        c.execute(ORDERS_DDL)
    with psycopg.connect(cfg.dsn(cfg.truth_db), autocommit=True) as c:
        c.execute(ORDERS_DDL)
        c.execute(BATCHES_DDL)


def _insert(cur, rows: list[dict]) -> None:
    cur.executemany(
        "INSERT INTO orders (order_id, created_at, price, discount, status, customer_email) "
        "VALUES (%s, %s, %s, %s, %s, %s)",
        [tuple(r[c] for c in COLUMNS) for r in rows],
    )


def send_batch(
    scenario: str = "normal", seed: int = DEFAULT_SEED, cfg: PgConfig | None = None
) -> dict:
    """Gui mot lo: ban sach vao `truth`, ban (co the) drift vao nguon - moi ben MOT giao dich."""
    import psycopg

    cfg = cfg or PgConfig()
    ensure_tables(cfg)
    with (
        psycopg.connect(cfg.dsn(cfg.truth_db)) as tc,
        psycopg.connect(cfg.dsn(cfg.source_db)) as sc,
    ):
        batch_no = tc.execute("SELECT COALESCE(MAX(batch_no) + 1, 0) FROM batches").fetchone()[0]
        # Ma don lay theo ca hai phia: don bi Bo o nguon van con trong truth, khong duoc dung lai ma.
        max_t = tc.execute("SELECT COALESCE(MAX(order_id), 0) FROM orders").fetchone()[0]
        max_s = sc.execute("SELECT COALESCE(MAX(order_id), 0) FROM orders").fetchone()[0]
        start_id = max(max_t, max_s) + 1
        day = FIRST_DAY + timedelta(days=batch_no)
        source_rows, clean_rows = make_batch(start_id, day, scenario, seed, batch_no)
        with tc.cursor() as cur:
            _insert(cur, clean_rows)
            cur.execute(
                "INSERT INTO batches (batch_no, scenario, start_id, n_orders) VALUES (%s, %s, %s, %s)",
                (batch_no, scenario, start_id, len(clean_rows)),
            )
        tc.commit()
        with sc.cursor() as cur:
            _insert(cur, source_rows)
        sc.commit()
    return {
        "batch_no": batch_no,
        "scenario": scenario,
        "start_id": start_id,
        "n_orders": len(source_rows),
        "day": day.isoformat(),
    }


def reset_source(cfg: PgConfig | None = None) -> None:
    """Xoa sach du lieu nguon va truth (lenh reset cua demo)."""
    import psycopg

    cfg = cfg or PgConfig()
    ensure_tables(cfg)
    with psycopg.connect(cfg.dsn(cfg.source_db), autocommit=True) as c:
        # DELETE (khong TRUNCATE) de CDC thay su kien xoa tung dong nhu moi thay doi khac.
        c.execute("DELETE FROM orders")
    with psycopg.connect(cfg.dsn(cfg.truth_db), autocommit=True) as c:
        c.execute("TRUNCATE orders")
        c.execute("TRUNCATE batches")


def main() -> None:
    import argparse
    import json

    ap = argparse.ArgumentParser(description="Bộ sinh đơn hàng: gửi một lô vào Postgres nguồn")
    ap.add_argument("scenario", nargs="?", default="normal", choices=SCENARIOS)
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--count", type=int, default=1, help="số lô gửi liên tiếp")
    args = ap.parse_args()
    for _ in range(args.count):
        print(json.dumps(send_batch(args.scenario, args.seed), ensure_ascii=False))


if __name__ == "__main__":
    main()
