"""Sinh lo don hang cho test cua ContractGate (khong can Docker, khong can demo/).

Ban chep NGUYEN VAN cac ham thuan cua bo sinh demo (`demo/src/cgdemo/nguon.py`), cung seed, de so lieu
va ma tran 8.3 y het: test cua san pham phai chay khi chi cai `contractgate`, nen khong import demo/.
"""

from __future__ import annotations

import math
import random
from datetime import date, datetime, timedelta

SCENARIOS = ("normal", "unit_change", "new_value", "null_spike")
FIX_MODES = ("sua", "xoa", "sua_mot_phan", "sua_nham")
STATUSES = (("PAID", 0.50), ("SHIPPED", 0.30), ("CANCELLED", 0.12), ("REFUNDED", 0.08))
NEW_STATUS = "HOAN_MOT_PHAN"
DEFAULT_SEED = 42
FIRST_DAY = date(2026, 1, 1)
COLUMNS = ("order_id", "created_at", "price", "discount", "status", "customer_email")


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
