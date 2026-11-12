"""Độ lệch giữa hai kết quả báo cáo (SPEC §8.3), và khoảng [min, max] qua nhiều kết quả.

Mục đích: phép đo mà cổng dùng để nói "kết quả thay đổi bao nhiêu". Nấc pass của `decide_core` so kết quả dưới mỗi
giả thuyết với `full`: độ lệch lớn nhất ≤ tau thì báo cáo không phụ thuộc giá trị lỗi. Benchmark dùng cùng phép đo để
so số hiển thị với đáp án.

Độ lệch nằm trong [0, 1], theo loại báo cáo:
    scalar    một dòng: max qua các cột số của |a - b| / |b|
    grouped   ghép theo khóa nhóm; khóa chỉ có ở một bên → 1; còn lại max |a - b| / |b| qua mọi ô
    topk      1 - (số khóa chung) / k

Kết quả báo cáo được chuẩn hóa thành "dòng chuẩn hóa" (list[dict], số thành float, sắp theo khóa) một lần khi chạy
(`engines/duck.py`), rồi mọi phép so làm trên dạng đó; hàm theo đặc tả nhận `pd.DataFrame` và đổi sang dạng đó trước.
"""

from __future__ import annotations

import datetime as dt
import json
import math
from decimal import Decimal

import pandas as pd

EPS = 1e-9


def num_equal(a: float, b: float) -> bool:
    """Hai số coi là bằng nhau (§0.7): lệch không quá 1e-9 tương đối."""
    return abs(a - b) <= EPS * max(1.0, abs(b))


def le(x: float, tau: float) -> bool:
    """x ≤ tau với dung sai §0.7 ("ngưỡng 0%" nghĩa là ≤ 1e-9)."""
    return x <= tau + EPS * max(1.0, abs(tau))


def norm_value(v):
    """Một giá trị của kết quả báo cáo → dạng so sánh được và ghi JSON được (Decimal → float, ngày → chuỗi ISO,
    NaN → None, số numpy → số Python)."""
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
    """Khóa sắp xếp theo các cột khóa, chịu được NULL và giá trị khác kiểu."""
    return tuple((row.get(k) is None, str(type(row.get(k))), row.get(k)) for k in keys)


def normalize(rows: list[dict], keys) -> list[dict]:
    """Dòng kết quả thô → "dòng chuẩn hóa": giá trị qua `norm_value`, sắp theo khóa (để so hai kết quả theo thứ
    tự dòng không phụ thuộc engine)."""
    rows = [{k: norm_value(v) for k, v in r.items()} for r in rows]
    if keys:
        rows.sort(key=lambda r: _sort_key(r, keys))
    return rows


def to_json(rows: list[dict]) -> str:
    """Dòng chuẩn hóa → JSON ổn định (khóa sắp xếp, không khoảng trắng): cùng kết quả thì cùng chuỗi."""
    return json.dumps(rows, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def df_rows(df: pd.DataFrame, keys) -> list[dict]:
    """DataFrame → dòng chuẩn hóa."""
    return normalize(df.to_dict(orient="records"), keys)


def _isnum(v) -> bool:
    """Là số (không tính bool)."""
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def rel(a, b) -> float:
    """Sai số tương đối của a so với b: 0 nếu bằng nhau (§0.7), 1 nếu đúng một bên NULL, ngược lại |a - b| / |b|."""
    if a is None and b is None:
        return 0.0
    if a is None or b is None:
        return 1.0
    if num_equal(a, b):
        return 0.0
    return abs(a - b) / max(abs(b), 1e-12)


def _num_cols(rows_a: list[dict], rows_b: list[dict], keys) -> list[str]:
    """Các cột số (không phải khóa) xuất hiện trong hai kết quả: cột được so."""
    cols = []
    for r in (*rows_a, *rows_b):
        for c, v in r.items():
            if c not in keys and c not in cols and _isnum(v):
                cols.append(c)
    return cols


def _max_rel(ra: dict, rb: dict, cols: list[str]) -> float:
    """Sai số tương đối lớn nhất giữa hai dòng qua các cột số (dừng sớm khi đã chạm 1)."""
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
    """Độ lệch của kết quả `res` so với kết quả tham chiếu `ref`, trong [0, 1], theo loại báo cáo (đầu file)."""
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
    """Hàm theo chữ ký của đặc tả §8.3: như `deviation_rows` nhưng nhận DataFrame."""
    keys = tuple(rep.keys)
    return deviation_rows(df_rows(res, keys), df_rows(ref, keys), rep.kind, keys)


def envelope_rows(
    results: list[list[dict]], kind: str, keys
) -> tuple[list[dict], list[dict]] | None:
    """Khoảng [min, max] theo từng ô qua nhiều kết quả (ghép theo keys). `topk` thì trả None.

    Mục đích: ở chế độ pass và clean, cổng hiện kèm khoảng mà kết quả có thể rơi vào dưới mọi cách hiểu giá trị lỗi.
    """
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
    """Hàm theo chữ ký của đặc tả §8.3: như `envelope_rows` nhưng nhận DataFrame."""
    keys = tuple(rep.keys)
    env = envelope_rows([df_rows(d, keys) for d in results], rep.kind, keys)
    if env is None:
        return None
    return pd.DataFrame(env[0]), pd.DataFrame(env[1])


def covered(truth: list[dict], env: tuple[list[dict], list[dict]] | None, keys) -> bool | None:
    """Kết quả `truth` có nằm trong [min, max] theo từng ô không. Benchmark dùng để đo khoảng có chứa đáp án không
    (chỉ số range_coverage, §11.4)."""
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


def width_rel(
    env: tuple[list[dict], list[dict]] | None, ref: list[dict] | None, keys
) -> float | None:
    """Độ rộng tương đối của khoảng [min, max] (SPEC §21.1, §21.4): lớn nhất theo ô số của (max − min) / |giá trị ở
    `ref`| (kết quả `full`); ô không có trong `ref` chia cho max(|min|, |max|). Không có khoảng (topk) thì None.

    Dùng cho `max_range_rel` của hợp đồng báo cáo (cổng) và chỉ số `range_width_rel` (benchmark)."""
    if env is None:
        return None
    keys = tuple(keys or ())
    base = {tuple(r.get(x) for x in keys): r for r in (ref or [])}
    out = 0.0
    for lo, hi in zip(env[0], env[1], strict=True):
        k = tuple(lo.get(x) for x in keys)
        for c, a in lo.items():
            b = hi.get(c)
            if c in keys or not _isnum(a) or not _isnum(b):
                continue
            r = base.get(k, {}).get(c)
            den = abs(r) if _isnum(r) else max(abs(a), abs(b))
            span = abs(b - a)
            if span <= EPS * max(1.0, abs(b)):
                continue
            out = max(out, span / max(den, 1e-12))
    return out
