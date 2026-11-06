"""Độ lệch giữa hai kết quả báo cáo (SPEC §8.3).

Phần lõi làm việc trên "dòng chuẩn hóa" (list[dict], số đã thành float) để replay chạy nhanh; hàm theo đặc tả
nhận `pd.DataFrame` và đổi sang dạng đó trước.
"""

from __future__ import annotations

import datetime as dt
import json
import math
from decimal import Decimal

import pandas as pd

EPS = 1e-9


def num_equal(a: float, b: float) -> bool:
    """Quy ước so sánh số (§0.7)."""
    return abs(a - b) <= EPS * max(1.0, abs(b))


def le(x: float, tau: float) -> bool:
    """x ≤ tau với dung sai §0.7 ("ngưỡng 0%" nghĩa là ≤ 1e-9)."""
    return x <= tau + EPS * max(1.0, abs(tau))


def norm_value(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, float):
        return None if math.isnan(v) else v
    if isinstance(v, (dt.datetime, dt.date)):
        return v.isoformat()
    if hasattr(v, "item"):  # numpy scalar
        return norm_value(v.item())
    return v


def _sort_key(row: dict, keys) -> tuple:
    return tuple((row.get(k) is None, str(type(row.get(k))), row.get(k)) for k in keys)


def normalize(rows: list[dict], keys) -> list[dict]:
    rows = [{k: norm_value(v) for k, v in r.items()} for r in rows]
    if keys:
        rows.sort(key=lambda r: _sort_key(r, keys))
    return rows


def to_json(rows: list[dict]) -> str:
    return json.dumps(rows, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def df_rows(df: pd.DataFrame, keys) -> list[dict]:
    return normalize(df.to_dict(orient="records"), keys)


def _isnum(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def rel(a, b) -> float:
    if a is None and b is None:
        return 0.0
    if a is None or b is None:
        return 1.0
    if num_equal(a, b):
        return 0.0
    return abs(a - b) / max(abs(b), 1e-12)


def _num_cols(rows_a: list[dict], rows_b: list[dict], keys) -> list[str]:
    cols = []
    for r in (*rows_a, *rows_b):
        for c, v in r.items():
            if c not in keys and c not in cols and _isnum(v):
                cols.append(c)
    return cols


def _max_rel(ra: dict, rb: dict, cols: list[str]) -> float:
    m = 0.0
    for c in cols:
        a, b = ra.get(c), rb.get(c)
        if a is not None and not _isnum(a) or b is not None and not _isnum(b):
            continue
        m = max(m, rel(a, b))
        if m >= 1.0:
            return 1.0
    return m


def deviation_rows(res: list[dict], ref: list[dict], kind: str, keys) -> float:
    keys = tuple(keys or ())
    if kind == "topk":
        k = len(ref)
        if k == 0:
            return 0.0 if not res else 1.0
        sa = {tuple(r.get(x) for x in keys) for r in res}
        sb = {tuple(r.get(x) for x in keys) for r in ref}
        return min(1.0, 1.0 - len(sa & sb) / k)
    cols = _num_cols(res, ref, keys)
    if kind == "scalar":
        ra = res[0] if res else {}
        rb = ref[0] if ref else {}
        if not res and not ref:
            return 0.0
        if not res or not ref:
            return 1.0
        return min(1.0, _max_rel(ra, rb, cols))
    ia = {tuple(r.get(x) for x in keys): r for r in res}
    ib = {tuple(r.get(x) for x in keys): r for r in ref}
    if set(ia) != set(ib):
        return 1.0
    m = 0.0
    for k, rb in ib.items():
        m = max(m, _max_rel(ia[k], rb, cols))
        if m >= 1.0:
            return 1.0
    return min(1.0, m)


def deviation(res: pd.DataFrame, ref: pd.DataFrame, rep) -> float:
    keys = tuple(rep.keys)
    return deviation_rows(df_rows(res, keys), df_rows(ref, keys), rep.kind, keys)


def envelope_rows(
    results: list[list[dict]], kind: str, keys
) -> tuple[list[dict], list[dict]] | None:
    """Min/max theo từng ô (ghép theo keys). `topk` thì trả None."""
    if kind == "topk":
        return None
    keys = tuple(keys or ())
    lo: dict[tuple, dict] = {}
    hi: dict[tuple, dict] = {}
    order: list[tuple] = []
    for rows in results:
        for r in rows:
            k = tuple(r.get(x) for x in keys)
            if k not in lo:
                order.append(k)
                lo[k] = dict(r)
                hi[k] = dict(r)
                continue
            for c, v in r.items():
                if c in keys or not _isnum(v):
                    continue
                a, b = lo[k].get(c), hi[k].get(c)
                lo[k][c] = v if not _isnum(a) else min(a, v)
                hi[k][c] = v if not _isnum(b) else max(b, v)
    mins = normalize([lo[k] for k in order], keys)
    maxs = normalize([hi[k] for k in order], keys)
    return mins, maxs


def envelope(results: list[pd.DataFrame], rep):
    keys = tuple(rep.keys)
    env = envelope_rows([df_rows(d, keys) for d in results], rep.kind, keys)
    if env is None:
        return None
    return pd.DataFrame(env[0]), pd.DataFrame(env[1])


def covered(truth: list[dict], env: tuple[list[dict], list[dict]] | None, keys) -> bool | None:
    """truth nằm trong [min, max] theo từng ô (dùng cho range_coverage, §11.4)."""
    if env is None:
        return None
    keys = tuple(keys or ())
    lo = {tuple(r.get(x) for x in keys): r for r in env[0]}
    hi = {tuple(r.get(x) for x in keys): r for r in env[1]}
    for r in truth:
        k = tuple(r.get(x) for x in keys)
        if k not in lo:
            return False
        for c, v in r.items():
            if c in keys or not _isnum(v):
                continue
            a, b = lo[k].get(c), hi[k].get(c)
            if not _isnum(a) or not _isnum(b):
                return False
            if v < a and not num_equal(v, a) or v > b and not num_equal(v, b):
                return False
    return True
