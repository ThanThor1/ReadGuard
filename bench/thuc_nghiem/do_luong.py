"""Độ đo của thực nghiệm (KE_HOACH_THUC_NGHIEM.md, mục 2), ngưỡng ε = 1% cố định, không dùng τ.

Quyết định của từng cách xử lý dựng lại bằng `bench.replay.Replayer` (logic quyết định không đổi); riêng "loại khi
ghi" là luật mới ở đây. Mọi cặp (báo cáo, lô) trong cửa sổ được ghi ra `cap.parquet`, chỉ số theo seed tính từ đó
(`chi_so_seed`), nên mọi con số của báo cáo truy được về file.
"""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd
import yaml

from bench import BENCH_DIR
from bench.replay import Replayer, RunLog, Shown
from readguard import schema as S
from readguard.gate import deviation as dv

EPS = 0.01  # ε của kế hoạch
TOL = 1e-9  # so sánh số theo SPEC §0.7
NHAN_FILE = BENCH_DIR / "nhan_bao_cao.yaml"

# Tên hiển thị của bốn cách xử lý và hai bản bỏ bớt thành phần (Bảng 2b).
CACH = {
    "alert_only": "Chỉ cảnh báo",
    "cb_branch": "Circuit breaker",
    "drop_write": "Loại khi ghi",
    "gate_revert_event": "ReadGuard",
}
ABLATION = {
    "gate_revert_event": "ReadGuard đầy đủ",
    "lin_clean": "Bỏ phép thử độ nhạy",
    "hyp_pin": "Bỏ khung nhìn sạch",
}
CAN_THIEP = {"hold": "giu_so_cu", "pin": "giu_so_cu", "clean": "khung_nhin_sach", "drop": "bo_dong"}


def nhan(path: Path = NHAN_FILE) -> dict[str, dict[str, str]]:
    """cột lỗi → {báo cáo → 'b' | 'c'}; báo cáo không có mặt là (a)."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {col: {r: k for k in ("b", "c") for r in (v.get(k) or [])} for col, v in raw.items()}


# ---- lệch không cắt (giá trị cắt dùng readguard.gate.deviation.deviation_rows) -------------------------------------
def _max_rel(ra: dict, rb: dict, cols: list[str]) -> float:
    m = 0.0
    for c in cols:
        a, b = ra.get(c), rb.get(c)
        if (a is not None and not dv._isnum(a)) or (b is not None and not dv._isnum(b)):
            continue
        m = max(m, dv.rel(a, b))
    return m


def lech_khong_cat(res: list[dict], ref: list[dict], kind: str, keys) -> float:
    """Như `deviation_rows` (cùng định nghĩa ở mục 2) nhưng không cắt ở 1."""
    keys = tuple(keys or ())
    if kind == "topk":
        return dv.deviation_rows(res, ref, kind, keys)
    cols = dv._num_cols(res, ref, keys)
    if kind == "scalar":
        if not res and not ref:
            return 0.0
        if not res or not ref:
            return 1.0
        return _max_rel(res[0], ref[0], cols)
    ia = {tuple(r.get(x) for x in keys): r for r in res}
    ib = {tuple(r.get(x) for x in keys): r for r in ref}
    if set(ia) != set(ib):
        return 1.0
    return max((_max_rel(ia[k], rb, cols) for k, rb in ib.items()), default=0.0)


# ---- dựng lại cái đang hiện -------------------------------------------------------------------------------
def play_drop_write(rp: Replayer) -> list[tuple[str, int, Shown]]:
    """Loại khi ghi: khi có sự cố mở, mọi báo cáo đọc bảng giám sát hiện kết quả trên v_drop (bỏ dòng nghi lỗi khỏi
    bảng), không nhãn; không có sự cố thì như dữ liệu đầy đủ."""
    log = rp.log
    out = []
    for b in range(log.n + 1):
        seen = rp.incidents_at(b, 0.0, 0.0)
        for rep in log.reports:
            full = Shown(rp.full[(rep.id, b)], "full", False, b)
            key = (rep.id, b, "drop")
            if seen.incidents and S.MONITORED_TABLE in log.tables[rep.id] and key in log.res:
                out.append((rep.id, b, Shown(log.res[key], "drop", False, b)))
            else:
                out.append((rep.id, b, full))
    return out


def play(rp: Replayer, strategy: str, tau: float) -> list[tuple[str, int, Shown]]:
    if strategy == "drop_write":
        return play_drop_write(rp)
    return rp.play(strategy, (tau, 1, 0.0, 0.0, "default", None))


def cap_seed(
    seed_dir: Path, strategies: list[str], taus: list[float], labels: dict | None = None
) -> pd.DataFrame:
    """Mọi cặp (cách xử lý, τ, báo cáo, lô) trong cửa sổ của một lần chạy."""
    from bench.thuc_nghiem.kich_ban import cua_so

    labels = labels or nhan()
    log = RunLog(seed_dir)
    rp = Replayer(log)
    cfg = log.cfg
    col = cfg.drift.column
    lab = labels.get(col, {})
    w0, w1 = cua_so(cfg)
    kinds = {r.id: (r.kind, r.keys) for r in log.reports}
    rows = []
    for strat in strategies:
        for tau in taus if strat in ("gate_revert_event", "lin_clean", "hyp_pin") else [0.0]:
            for rid, b, s in play(rp, strat, tau):
                if not (w0 <= b <= w1):
                    continue
                kind, keys = kinds[rid]
                shown, truth, full = (
                    log.rows(s.rid),
                    log.rows(rp.truth[(rid, b)]),
                    log.rows(rp.full[(rid, b)]),
                )
                rows.append(
                    {
                        "nhanh": cfg.id,
                        "loai": cfg.drift.type,
                        "seed": log.seed,
                        "S": cfg.drift.start_batch,
                        "W": cfg.drift.duration,
                        "cach": strat,
                        "tau": tau,
                        "report_id": rid,
                        "nhan": lab.get(rid, "a"),
                        "batch": b,
                        "mode": s.mode,
                        "labeled": bool(s.labeled),
                        "read_batch": int(s.read_batch),
                        "lech_hien": dv.deviation_rows(shown, truth, kind, keys),
                        "lech_hien_khong_cat": lech_khong_cat(shown, truth, kind, keys),
                        "lech_goc": dv.deviation_rows(full, truth, kind, keys),
                        "lech_goc_khong_cat": lech_khong_cat(full, truth, kind, keys),
                        "can_thiep": CAN_THIEP.get(s.mode, ""),
                        "min": None if s.env is None else str(s.env[0]),
                        "max": None if s.env is None else str(s.env[1]),
                    }
                )
    return pd.DataFrame(rows)


def ti_le_dong(seed_dir: Path) -> float:
    """Trung bình qua các lô của cửa sổ có sự cố mở: số dòng nghi lỗi / số dòng thay đổi kể từ lô S."""
    from bench.thuc_nghiem.kich_ban import cua_so

    log = RunLog(seed_dir)
    w0, w1 = cua_so(log.cfg)
    doi = pd.read_parquet(seed_dir / "doi.parquet").set_index("batch").n_doi_tu_S
    vals = []
    for b in range(w0, w1 + 1):
        st = log.stats.get(b, {})
        if not st:
            continue
        n = int(doi.get(b, 0))
        if n > 0:
            vals.append(sum(int(x.n_suspect_cur) for x in st.values()) / n)
    return sum(vals) / len(vals) if vals else math.nan


def _gt(x: float) -> bool:
    return x > EPS + TOL * max(1.0, EPS)


def chi_so(cap: pd.DataFrame) -> dict[str, float]:
    """Chỉ số của mục 2 trên các cặp của MỘT (nhánh, seed, cách, τ). NaN = tập tính rỗng ("không áp dụng")."""
    bc = cap[cap.nhan.isin(["b", "c"])]
    c = cap[cap.nhan == "c"]
    wrong = bc.lech_hien.map(_gt)
    nham = cap[(cap.can_thiep != "") & ~cap.lech_goc.map(_gt)]
    out = {
        "do_cu": float((bc.batch - bc.read_batch).mean()) if len(bc) else math.nan,
        "so_sai_hien_thi": float(wrong.sum()) if len(bc) else math.nan,
        "so_sai_khong_nhan": float((wrong & ~bc.labeled).sum()) if len(bc) else math.nan,
        "sai_so": float(c.lech_hien.mean()) if len(c) else math.nan,
        "sai_so_khong_cat": float(c.lech_hien_khong_cat.mean()) if len(c) else math.nan,
    }
    for k in ("giu_so_cu", "khung_nhin_sach", "bo_dong"):
        out[f"can_thiep_nham_{k}"] = float((nham.can_thiep == k).sum())
    out["can_thiep_nham_tong"] = float(len(nham))
    return out


def chi_so_seed(cap: pd.DataFrame) -> pd.DataFrame:
    """Một dòng cho mỗi (nhánh, seed, cách, τ)."""
    rows = []
    for (nh, seed, cach, tau), g in cap.groupby(["nhanh", "seed", "cach", "tau"], sort=True):
        rows.append({"nhanh": nh, "seed": seed, "cach": cach, "tau": tau, **chi_so(g)})
    return pd.DataFrame(rows)
