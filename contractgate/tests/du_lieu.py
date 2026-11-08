"""Sinh lô đơn hàng cho test của ContractGate (không cần Docker, không cần demo/).

Bản chép NGUYÊN VĂN các hàm thuần của bộ sinh demo (`demo/src/cgdemo/nguon.py`), cùng seed, để số liệu
và ma trận 8.3 y hệt: test của sản phẩm phải chạy khi chỉ cài `contractgate`, nên không import demo/.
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
    """Đơn bình thường: giá nghìn đồng 50-2000 (trung vị ~300), giảm giá 0-20%, email null ~1%."""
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
    """Áp kịch bản drift Ở NGUỒN, giống lỗi do backend gây ra. Trả về bản ghi vào Postgres nguồn.

    touched: chỉ số các đơn bị lỗi chạm tới (lô trộn); None = mọi đơn.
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
    """(dòng ghi vào nguồn, dòng sạch cho `truth`). Tất định theo (seed, batch_no).

    ti_le_loi < 1 (lô trộn, mục 6.4): chỉ tỉ lệ đơn này bị kịch bản chạm tới, phần còn lại bình
    thường; trong các đơn bị chạm, kịch bản áp như một lô thường (new_value: 30% của số đó). Đơn bị
    chạm chọn bằng luồng ngẫu nhiên riêng: ti_le_loi = 1 cho đúng chuỗi ngẫu nhiên của bản trước.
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
    """Đội nguồn sửa gì (mục 6.4): (các dòng sau khi sửa, các order_id xóa). Hàm thuần, không chạm DB.

    current: dòng hiện có ở nguồn; truth: bản sạch (đội nguồn biết giá trị đúng của đơn mình).
    params: {"drift_type", "columns", "k"} lấy từ hồ sơ - người gọi chuyển sang, pipeline không biết hồ sơ.
      sua          unit_change: chia lại các cột tiền cho k; new_value/null_spike: trả về giá trị đúng
      xoa          DELETE các đơn đó (dữ liệu rác)
      sua_mot_phan chỉ sửa nửa đầu danh sách
      sua_nham     unit_change: chia cho k/10 thay vì k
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
            continue  # đơn đã đúng (vd đã sửa ở lần trước): đội nguồn không sửa lại, không chia lần hai
        if kind == "unit_change":
            k = float(params["k"]) / (10 if mode == "sua_nham" else 1)
            for c in cols:
                if r.get(c) is not None:
                    r[c] = r[c] / k
        else:
            if i not in truth:
                continue  # không biết giá trị đúng thì đội nguồn không sửa đơn này
            for c in cols:
                r[c] = truth[i][c]
        out.append(r)
    return out, []
