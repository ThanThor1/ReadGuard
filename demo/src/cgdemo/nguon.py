"""Bo sinh don hang - dong vai UNG DUNG CUA CONG TY (muc 6.4). Thuoc demo/, khong import contractgate.

Moi lan "gui lo": sinh 100-150 don, INSERT vao Postgres nguon trong mot giao dich, dong thoi ghi
ban CHUA DRIFT cua cung cac don vao database `truth` (khong duoc CDC theo doi).
Cac ham thuan (make_batch, plan_source_fix...) duoc chep nguyen van sang contractgate/tests/du_lieu.py
de test san pham tu dung duoc; sua o day thi sua ca ban chep (test cua demo/ kiem hai ban khop nhau).

`apply_source_fix` dong vai DOI NGUON sua du lieu o nguon sau khi data engineer lien he (SPEC 3.2
muc 6.4): nhan danh sach order_id tu ben ngoai, khong biet gi ve ho so cua ContractGate.
"""

from __future__ import annotations

import math
import os
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta

SCENARIOS = ("normal", "unit_change", "new_value", "null_spike")
FIX_MODES = ("sua", "xoa", "sua_mot_phan", "sua_nham")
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


def apply_scenario(
    clean: list[dict], scenario: str, rng: random.Random, touched: set[int] | None = None
) -> list[dict]:
    """Ap kich ban drift O NGUON, giong loi do backend gay ra. Tra ve ban ghi vao Postgres nguon.

    touched: chi so cac don bi loi cham toi (lo tron); None = moi don.
    """
    if scenario not in SCENARIOS:
        raise ValueError(f"Kịch bản không hợp lệ: {scenario}")
    out = []
    for i, row in enumerate(clean):
        r = dict(row)
        if touched is not None and i not in touched:
            out.append(r)
            continue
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
    start_id: int,
    day: date,
    scenario: str = "normal",
    seed: int = DEFAULT_SEED,
    batch_no: int = 0,
    ti_le_loi: float = 1.0,
) -> tuple[list[dict], list[dict]]:
    """(dong ghi vao nguon, dong sach cho `truth`). Tat dinh theo (seed, batch_no).

    ti_le_loi < 1 (lo tron, muc 6.4): chi ti le don nay bi kich ban cham toi, phan con lai binh
    thuong; trong cac don bi cham, kich ban ap nhu mot lo thuong (new_value: 30% cua so do). Don bi
    cham chon bang luong ngau nhien rieng: ti_le_loi = 1 cho dung chuoi ngau nhien cua ban truoc.
    """
    if not 0.0 <= ti_le_loi <= 1.0:
        raise ValueError(f"ti_le_loi phải trong [0, 1]: {ti_le_loi}")
    rng = random.Random(seed * 1_000_003 + batch_no)
    n = rng.randint(100, 150)
    clean = make_clean_orders(start_id, day, n, rng)
    touched = None
    if ti_le_loi < 1.0:
        pick = random.Random(seed * 1_000_033 + batch_no)
        touched = {i for i in range(n) if pick.random() < ti_le_loi}
    return apply_scenario(clean, scenario, rng, touched), clean


def _same(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= 1e-6 * max(abs(b), 1.0)
    return a == b


def plan_source_fix(
    current: dict[int, dict],
    truth: dict[int, dict],
    order_ids: list[int],
    mode: str,
    params: dict,
) -> tuple[list[dict], list[int]]:
    """Doi nguon sua gi (muc 6.4): (cac dong sau khi sua, cac order_id xoa). Ham thuan, khong cham DB.

    current: dong hien co o nguon; truth: ban sach (doi nguon biet gia tri dung cua don minh).
    params: {"drift_type", "columns", "k"} lay tu ho so - nguoi goi chuyen sang, pipeline khong biet ho so.
      sua          unit_change: chia lai cac cot tien cho k; new_value/null_spike: tra ve gia tri dung
      xoa          DELETE cac don do (du lieu rac)
      sua_mot_phan chi sua nua dau danh sach
      sua_nham     unit_change: chia cho k/10 thay vi k
    """
    if mode not in FIX_MODES:
        raise ValueError(f"Chế độ sửa không hợp lệ: {mode}")
    kind, cols = params.get("drift_type"), list(params.get("columns") or [])
    if mode != "xoa" and (kind == "structural" or not cols):
        raise ValueError("Drift cấu trúc phải sửa ở schema nguồn, không sửa theo đơn")
    unknown = set(cols) - set(COLUMNS[1:])
    if unknown:
        raise ValueError(f"Cột không hợp lệ: {', '.join(sorted(unknown))}")
    if mode == "sua_nham" and kind != "unit_change":
        raise ValueError("Sửa nhầm chỉ áp dụng cho đổi đơn vị (chia sai hệ số)")
    ids = [i for i in order_ids if i in current]
    if mode == "xoa":
        return [], ids
    if mode == "sua_mot_phan":
        ids = ids[: len(ids) // 2]
    out = []
    for i in ids:
        r = dict(current[i])
        if i in truth and all(_same(r.get(c), truth[i].get(c)) for c in cols):
            continue  # don da dung (vd da sua o lan truoc): doi nguon khong sua lai, khong chia lan hai
        if kind == "unit_change":
            k = float(params["k"]) / (10 if mode == "sua_nham" else 1)
            for c in cols:
                if r.get(c) is not None:
                    r[c] = r[c] / k
        else:
            if i not in truth:
                continue  # khong biet gia tri dung thi doi nguon khong sua don nay
            for c in cols:
                r[c] = truth[i][c]
        out.append(r)
    return out, []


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
    scenario: str = "normal",
    seed: int = DEFAULT_SEED,
    cfg: PgConfig | None = None,
    ti_le_loi: float = 1.0,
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
        source_rows, clean_rows = make_batch(start_id, day, scenario, seed, batch_no, ti_le_loi)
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
        "ti_le_loi": ti_le_loi,
    }


def _rows(cur, ids: list[int]) -> dict[int, dict]:
    if not ids:
        return {}
    cur.execute(f"SELECT {', '.join(COLUMNS)} FROM orders WHERE order_id = ANY(%s)", (ids,))
    return {r[0]: dict(zip(COLUMNS, r, strict=True)) for r in cur.fetchall()}


def apply_source_fix(
    order_ids: list[int], mode: str, params: dict, cfg: PgConfig | None = None
) -> dict:
    """Doi nguon sua o Postgres nguon (muc 6.4), MOT giao dich: CDC mang sang thanh MOT snapshot.

    `truth` von da giu gia tri dung nen khong doi, tru che do `xoa`: don rac khong duoc tinh vao
    dap an nen xoa ca o `truth`.
    """
    import psycopg

    cfg = cfg or PgConfig()
    ids = [int(i) for i in order_ids]
    with (
        psycopg.connect(cfg.dsn(cfg.source_db)) as sc,
        psycopg.connect(cfg.dsn(cfg.truth_db)) as tc,
    ):
        with sc.cursor() as cur:
            current = _rows(cur, ids)
        with tc.cursor() as cur:
            truth = _rows(cur, ids)
        updates, deletes = plan_source_fix(current, truth, ids, mode, params)
        cols = list(params.get("columns") or [])
        with sc.cursor() as cur:
            if updates:
                sets = ", ".join(f"{c} = %s" for c in cols)
                cur.executemany(
                    f"UPDATE orders SET {sets} WHERE order_id = %s",
                    [(*(r[c] for c in cols), r["order_id"]) for r in updates],
                )
            if deletes:
                cur.execute("DELETE FROM orders WHERE order_id = ANY(%s)", (deletes,))
        sc.commit()
        if deletes:
            with tc.cursor() as cur:
                cur.execute("DELETE FROM orders WHERE order_id = ANY(%s)", (deletes,))
            tc.commit()
    if deletes:
        what = f"DELETE {len(deletes)} đơn"
    else:
        what = f"UPDATE {', '.join(cols)} của {len(updates)} đơn"
    return {
        "mode": mode,
        "n_updated": len(updates),
        "n_deleted": len(deletes),
        "n_requested": len(ids),
        "message": f"Đội nguồn ({mode}): {what} ở Postgres nguồn",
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


def source_count(cfg: PgConfig | None = None) -> int:
    """So don dang co o Postgres nguon (seed cua demo: da co don thi khong gui them)."""
    import psycopg

    cfg = cfg or PgConfig()
    ensure_tables(cfg)
    with psycopg.connect(cfg.dsn(cfg.source_db)) as c:
        return c.execute("SELECT COUNT(*) FROM orders").fetchone()[0]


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
