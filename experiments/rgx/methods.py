"""Dựng cái mỗi phương pháp HIỂN THỊ từ một `Run` (Bước 5) và ghi từng cặp (phương pháp, báo cáo, lô).

ReadGuard gọi đúng `readguard.gate.decide.decide_core` của sản phẩm. Các biến thể ablation:
- noCLEAN: quyết định của ReadGuard, mọi `clean` đổi thành `pin`;
- noPASS: không phép thử độ nhạy: `clean` nếu đủ điều kiện CLEAN, không thì `pin`;
- noFULL: bỏ lọc lineage, mọi báo cáo đi qua phép thử độ nhạy với mọi sự cố đang mở.
"""

from __future__ import annotations

import json
import time
from contextlib import contextmanager

import readguard.gate.decide as D
from bench.thuc_nghiem.do_luong import lech_khong_cat
from readguard import schema as S
from readguard.gate import deviation as dv
from readguard.gate.hypotheses import report_hypotheses
from rgx.record import Run
from rgx.scenario import EPS, TAIL

TAUS = {"rg_t0": 0.0, "rg_t005": 0.005, "rg": 0.01, "rg_t02": 0.02, "rg_t05": 0.05}
CLEAN_VIEW = {**dict.fromkeys(TAUS, "revert_event"), "rg_cell": "cell", "rg_droprow": "drop"}
METHODS = [
    "warn",
    "drop",
    "wap",
    *CLEAN_VIEW,
    "rg_noclean",
    "rg_nopass",
    "rg_nofull",
    "oracle_pick",
]
INTERVENE = {"clean", "pin", "hold", "drop"}


class Shown:
    __slots__ = ("variant", "mode", "labeled", "read_batch", "env", "extra_s")

    def __init__(self, variant, mode, labeled, read_batch, env=None, extra_s=0.0):
        self.variant, self.mode, self.labeled = variant, mode, labeled
        self.read_batch, self.env, self.extra_s = read_batch, env, extra_s


@contextmanager
def no_lineage(cols):
    """Chỉ cho ablation noFULL: coi như mọi báo cáo đọc mọi cột đang có sự cố."""
    old = D.columns_read_cached
    D.columns_read_cached = lambda sql, schema: old(sql, schema) | cols
    try:
        yield
    finally:
        D.columns_read_cached = old


def hit_of(run: Run, rid: str, b: int) -> list:
    return [i for i in run.incidents[b] if (i.table, i.column) in run.reads[rid]]


def stats_for(run: Run, b: int, view: str) -> dict:
    out = {}
    for k, v in run.stats[b].items():
        if view == "cell":
            out[k] = (v.widespread, v.n_suspect_cur, run.cell_residual[b][k])
        else:
            out[k] = v.for_view(view)
    return out


def gate(run: Run, rep, b: int, tau: float, view: str, force_all: bool = False):
    """(Decision, giây của các truy vấn giả thuyết đã dùng, giây quyết định)."""
    used: list[float] = []

    def get(variant: str):
        key = (rep.id, b, variant)
        if key in run.res:
            if variant.startswith("hyp:"):
                used.append(run.sec[key])
            return run.res[key]
        return None

    incs = run.incidents[b]
    cols = frozenset((i.table, i.column) for i in incs)
    t = time.perf_counter()
    kw = dict(
        max_hold=None,
        clean_view=view,
        stats=stats_for(run, b, view),
        history=[j for j in run.closed[b]],
        hyps=lambda i, r: report_hypotheses(i, r),
    )
    if force_all:
        with no_lineage(cols):
            d = D.decide_core(rep, b, incs, get, None, tau, run.schema, **kw)
    else:
        d = D.decide_core(rep, b, incs, get, None, tau, run.schema, **kw)
    return d, sum(used), time.perf_counter() - t


def pin_batch(run: Run, rep, b: int, hit: list, force_all: bool = False) -> int:
    read = set(run.reads[rep.id])
    if force_all:
        read |= {(i.table, i.column) for i in hit}
    return D.safe_batch(hit, run.closed[b], read)


def from_decision(run, rep, b, d, view, extra, force_all=False) -> Shown:
    env = (json.loads(d.range_min), json.loads(d.range_max)) if d.range_min else None
    if d.mode == "full":
        return Shown("full", "full", False, b, None, extra)
    if d.mode in ("pass", "warn"):
        return Shown("full", d.mode, True, b, env, extra)
    if d.mode == "clean":
        return Shown(view, "clean", True, b, env, extra + run.sec[(rep.id, b, view)])
    return Shown("full", "pin", True, d.read_batch, None, extra)


def play(run: Run, method: str) -> dict:
    """(report, lô) → Shown, cho mọi lô từ `run.first`."""
    out: dict = {}
    prev: dict = {}
    for b in range(run.first, run.n + 1):
        for rep in run.reports:
            rid = rep.id
            full = Shown("full", "full", False, b)
            incs = run.incidents[b]
            hit = hit_of(run, rid, b)
            if method == "warn":
                s = Shown("full", "warn", True, b) if hit else full
            elif method == "drop":
                # Loại bỏ bản ghi lỗi khi ghi: mọi báo cáo đọc bảng giám sát thấy bảng đã loại dòng, có nhãn.
                if incs and S.MONITORED_TABLE in run.tables[rid]:
                    s = Shown("drop", "drop", True, b, None, run.sec[(rid, b, "drop")])
                else:
                    s = full
            elif method == "wap":
                if hit:
                    p = prev.get(rid) or Shown("full", "full", False, max(run.first, b - 1))
                    s = Shown(p.variant, "hold", True, p.read_batch)
                else:
                    s = full
            elif method in CLEAN_VIEW:
                view = CLEAN_VIEW[method]
                d, hs, ds = gate(run, rep, b, TAUS.get(method, EPS), view)
                s = from_decision(run, rep, b, d, view, hs + ds)
            elif method == "rg_noclean":
                d, hs, ds = gate(run, rep, b, EPS, "revert_event")
                s = from_decision(run, rep, b, d, "revert_event", hs + ds)
                if s.mode == "clean":
                    s = Shown("full", "pin", True, pin_batch(run, rep, b, hit), None, hs + ds)
            elif method == "rg_nopass":
                if not hit:
                    s = full
                elif all(D._clean_allowed(i, stats_for(run, b, "revert_event")) for i in hit):
                    s = Shown(
                        "revert_event", "clean", True, b, None, run.sec[(rid, b, "revert_event")]
                    )
                else:
                    s = Shown("full", "pin", True, pin_batch(run, rep, b, hit))
            elif method == "rg_nofull":
                if not incs:
                    s = full
                else:
                    d, hs, ds = gate(run, rep, b, EPS, "revert_event", force_all=True)
                    s = from_decision(run, rep, b, d, "revert_event", hs + ds, True)
            elif method == "oracle_pick":
                s = _oracle_pick(run, rep, b, hit)
            else:
                raise ValueError(method)
            prev[rid] = s
            out[(rid, b)] = s
    return out


def _oracle_pick(run: Run, rep, b: int, hit: list) -> Shown:
    """Cận trên: trong {số hiện tại, CLEAN, PIN} chọn số gần đáp án nhất (hòa thì theo thứ tự đó)."""
    full = Shown("full", "full", False, b)
    if not hit:
        return full
    truth = run.res[(rep.id, b, "truth")]
    cands = [
        full,
        Shown("revert_event", "clean", True, b),
        Shown("full", "pin", True, pin_batch(run, rep, b, hit)),
    ]

    def err(s):
        rows = run.res[(rep.id, s.read_batch, s.variant)]
        return (
            dv.deviation_rows(rows, truth, rep.kind, rep.keys),
            lech_khong_cat(rows, truth, rep.kind, rep.keys),
        )

    return min(cands, key=err)


def groups(run: Run) -> dict[str, str]:
    """Nhãn (a)/(b)/(c) tính tự động cho một lần chạy (Bước 3)."""
    col = (S.MONITORED_TABLE, run.column)
    out = {}
    for rep in run.reports:
        if col not in run.reads[rep.id]:
            out[rep.id] = "a"
            continue
        worst = max(
            dv.deviation_rows(
                run.res[(rep.id, b, "full")], run.res[(rep.id, b, "truth")], rep.kind, rep.keys
            )
            for b in window(run)
        )
        out[rep.id] = "b" if dv.le(worst, EPS) else "c"
    return out


def window(run: Run) -> range:
    return range(run.S, min(run.n, run.S + run.W + TAIL) + 1)


def pairs(run: Run, methods: list[str] = METHODS) -> list[dict]:
    grp = groups(run)
    memo: dict = {}

    def js(rows) -> str:
        k = ("js", id(rows))
        if k not in memo:
            memo[k] = dv.to_json(rows)
        return memo[k]

    def dev(rep, a, b):
        k = (rep.id, id(a), id(b))
        if k not in memo:
            memo[k] = (
                dv.deviation_rows(a, b, rep.kind, rep.keys),
                lech_khong_cat(a, b, rep.kind, rep.keys),
            )
        return memo[k]

    out = []
    for m in methods:
        shown = play(run, m)
        for b in window(run):
            for rep in run.reports:
                s = shown[(rep.id, b)]
                disp = run.res[(rep.id, s.read_batch, s.variant)]
                truth = run.res[(rep.id, b, "truth")]
                cur = run.res[(rep.id, b, "full")]
                d_s, u_s = dev(rep, disp, truth)
                d_c, _ = dev(rep, cur, truth)
                cov = None if s.env is None else dv.covered(truth, s.env, rep.keys)
                out.append(
                    {
                        "method": m,
                        "report_id": rep.id,
                        "grp": grp[rep.id],
                        "batch": b,
                        "mode": s.mode,
                        "labeled": s.labeled,
                        "read_batch": s.read_batch,
                        "shown": js(disp),
                        "truth": js(truth),
                        "current": js(cur),
                        "range_min": None if s.env is None else dv.to_json(s.env[0]),
                        "range_max": None if s.env is None else dv.to_json(s.env[1]),
                        "covered": cov,
                        "dev": d_s,
                        "dev_unc": u_s,
                        "dev_current": d_c,
                        "hit": bool(hit_of(run, rep.id, b)),
                        # giây xử lý: truy vấn số hiện tại + các truy vấn thêm mà phương pháp cần + quyết định
                        "proc_s": run.sec[(rep.id, b, "full")] + s.extra_s,
                    }
                )
    return out


def variant_rows(run: Run) -> list[dict]:
    """Sai số của số hiện tại và của TỪNG cách CLEAN ở mọi cặp bị ảnh hưởng, không phụ thuộc cổng chọn gì (E6)."""
    grp = groups(run)
    out = []
    for b in window(run):
        for rep in run.reports:
            if not hit_of(run, rep.id, b):
                continue
            truth = run.res[(rep.id, b, "truth")]
            row = {"report_id": rep.id, "grp": grp[rep.id], "batch": b}
            for v in ("full", "revert_event", "drop", "cell"):
                rows = run.res[(rep.id, b, v)]
                row[f"dev_{v}"] = dv.deviation_rows(rows, truth, rep.kind, rep.keys)
                row[f"unc_{v}"] = lech_khong_cat(rows, truth, rep.kind, rep.keys)
            out.append(row)
    return out
