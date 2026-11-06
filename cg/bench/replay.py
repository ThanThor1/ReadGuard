"""Dựng lại số hiển thị theo từng chiến lược từ log (SPEC §11.1–11.3), rồi tính chỉ số (§11.4).

Không chạy lại hệ thống: mọi kết quả báo cáo cần thiết đã có trong results.parquet. Quyết định của cổng gọi
đúng `decide_core` (§8.4), có ghi nhớ theo (báo cáo, lô, trạng thái sự cố, tập giả thuyết, tau, quá hạn giữ).
"""

from __future__ import annotations

import itertools
import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from cg import schema as S
from cg.config import load_config
from cg.detect.base import Incident
from cg.gate import deviation as dv
from cg.gate.decide import N_MAX_HOLD, decide_core
from cg.gate.hypotheses import report_hypotheses
from cg.gate.lineage import columns_read
from cg.reports.registry import load_reports

STRATEGIES = ["nothing", "alert_only", "cb_single", "cb_branch", "pin_only", "gate_drop",
              "gate_revert"]
TAUS = [0.0, 0.01, 0.05]
REFRESH = [1, 12, 48]
BATCH_FP = [0.0, 0.05]
BATCH_FN = [0.0, 0.05]
HYP_SETS = ["default", "no_truth"]
HELD_MODES = {"clean", "pin", "hold"}
SEED_OFFSET_FPFN = 104729


@dataclass
class Shown:
    rid: int  # id kết quả (đã intern)
    mode: str
    labeled: bool
    read_batch: int
    env: tuple | None = None


class RunLog:
    """Log của một lần chạy, đã intern kết quả để so sánh và tính độ lệch nhanh."""

    def __init__(self, seed_dir: Path) -> None:
        self.dir = seed_dir
        self.cfg = load_config(seed_dir / "config.yaml")
        self.seed = int(seed_dir.name.split("=")[1])
        self.reports = load_reports(self.cfg.reports)
        self.n = self.cfg.n_batches
        res = pd.read_parquet(seed_dir / "results.parquet")
        self._ids: dict[str, int] = {}
        self._rows: list[list[dict] | None] = []
        self._json: list[str] = []
        self.res: dict[tuple[str, int, str], int] = {}
        for rid, b, var, js in res.itertuples(index=False):
            self.res[(rid, int(b), var)] = self._intern(js)
        inc = pd.read_parquet(seed_dir / "incidents.parquet")
        self.open: dict[int, list[Incident]] = {}
        self.stats: dict[int, dict[str, tuple[bool, int]]] = {}
        for r in inc.itertuples(index=False):
            if not pd.isna(r.end_batch):
                continue
            i = Incident(r.incident_id, S.MONITORED_TABLE, r.column, r.drift_type,
                         int(r.start_batch), None, r.certainty, json.loads(r.params_json))
            self.open.setdefault(int(r.batch), []).append(i)
            self.stats.setdefault(int(r.batch), {})[r.incident_id] = (bool(r.widespread),
                                                                       int(r.n_suspect_cur))
        self.marking = pd.read_parquet(seed_dir / "marking.parquet")
        self.timing = pd.read_parquet(seed_dir / "timing.parquet")
        self.storage = json.loads((seed_dir / "storage.json").read_text(encoding="utf-8"))
        self.schema = {t: dict(S.COLS[t]) for t in S.LOGGED_TABLES}
        self.reads = {r.id: columns_read(r.sql, self.schema) for r in self.reports}
        self._dev: dict[tuple[int, int, str], float] = {}
        self._kinds = {r.id: (r.kind, r.keys) for r in self.reports}

    def _intern(self, js: str) -> int:
        i = self._ids.get(js)
        if i is None:
            i = len(self._json)
            self._ids[js] = i
            self._json.append(js)
            self._rows.append(None)
        return i

    def rows(self, i: int) -> list[dict]:
        r = self._rows[i]
        if r is None:
            r = json.loads(self._json[i])
            self._rows[i] = r
        return r

    def dev(self, a: int, b: int, rep_id: str) -> float:
        if a == b:
            return 0.0
        k = (a, b, rep_id)
        v = self._dev.get(k)
        if v is None:
            kind, keys = self._kinds[rep_id]
            v = dv.deviation_rows(self.rows(a), self.rows(b), kind, keys)
            self._dev[k] = v
        return v

    def window(self) -> tuple[int, int]:
        """Cửa sổ đánh giá (§11.4): từ start_batch của drift tới lô cuối có sự cố mở, cộng 5 lô."""
        start = self.cfg.drift.start_batch
        opened = [b for b, incs in self.open.items() if incs]
        last = max(opened) if opened else start + self.cfg.drift.duration - 1
        return start, min(self.n, max(last, start) + 5)


def _hits(log: RunLog, rep, incs: list[Incident]) -> list[Incident]:
    read = log.reads[rep.id]
    return [i for i in incs if (i.table, i.column) in read]


def replay_seed(log: RunLog, combos=None, trace: bool = True) -> tuple[list[dict], pd.DataFrame]:
    """Mọi tổ hợp tham số × chiến lược cho một seed → dòng metrics.csv (+ vết từng lô ở tham số mặc định)."""
    cfg = log.cfg
    rng = np.random.Generator(np.random.PCG64(log.seed + SEED_OFFSET_FPFN))
    u_fp = rng.random(log.n + 1)
    u_fn = rng.random(log.n + 1)
    true_value = cfg.drift.true_value if cfg.drift.type == "new_value" else None
    true_factor = cfg.drift.factor if cfg.drift.type == "unit" else None
    known = ["A", "N", "R"]
    for incs in log.open.values():
        for i in incs:
            if i.drift_type == "new_value":
                known = list(i.params["known_values"])
    memo: dict = {}

    def incidents_at(b: int, fp: float, fn: float) -> tuple[str, list[Incident], dict]:
        real = log.open.get(b, [])
        if real:
            if u_fn[b] < fn:
                return "none", [], {}
            return "real", real, log.stats.get(b, {})
        if b > 0 and u_fp[b] < fp:
            fake = Incident(f"fake@{b}", S.MONITORED_TABLE, "l_returnflag", "new_value", b, None,
                            "exact", {"known_values": known})
            return "fake", [fake], {fake.incident_id: (False, 0)}
        return "none", [], {}

    def gate(rep, b, kind, incs, stats, hyp_set, tau, over48):
        key = (rep.id, b, kind, hyp_set, tau, over48)
        d = memo.get(key)
        if d is not None:
            return d
        full_id = log.res[(rep.id, b, "full")]

        def get(var: str):
            i = log.res.get((rep.id, b, var))
            if i is None:
                if kind == "fake":  # sự cố giả không có dòng nghi lỗi: mọi biến thể bằng full
                    i = full_id
                else:
                    return None
            return log.rows(i)

        ids_of = {id(log.rows(i)): i for i in [full_id]}

        def dev(a, bb):
            ia = ids_of.get(id(a))
            ib = ids_of.get(id(bb))
            if ia is not None and ib is not None:
                return log.dev(ia, ib, rep.id)
            return dv.deviation_rows(a, bb, rep.kind, rep.keys)

        def get_tracked(var: str):
            rows = get(var)
            if rows is not None:
                i = log.res.get((rep.id, b, var), full_id)
                ids_of[id(rows)] = i
            return rows

        def hyps(i, r):
            return report_hypotheses(i, r, true_value, true_factor)

        flt = (lambda h: True) if hyp_set == "default" else (lambda h: not h.is_truth)
        held_since = (b - N_MAX_HOLD) if over48 else None
        d = decide_core(rep, b, incs, get_tracked, held_since, tau, log.schema, flt, stats, dev,
                        hyps)
        env = (json.loads(d.range_min), json.loads(d.range_max)) if d.range_min else None
        d = (d.mode, d.read_batch, env, d.max_dev)
        memo[key] = d
        return d

    if combos is None:
        combos = list(itertools.product(TAUS, REFRESH, BATCH_FP, BATCH_FN, HYP_SETS))
    w0, w1 = log.window()
    out: list[dict] = []
    traces: list[dict] = []
    reps = log.reports
    truth = {(r.id, b): log.res[(r.id, b, "truth")] for r in reps for b in range(log.n + 1)}
    full = {(r.id, b): log.res[(r.id, b, "full")] for r in reps for b in range(log.n + 1)}
    for tau, refresh, fp, fn, hyp_set in combos:
        inc_at = [incidents_at(b, fp, fn) for b in range(log.n + 1)]
        aff = {(r.id, b): log.dev(full[(r.id, b)], truth[(r.id, b)], r.id) > tau + dv.EPS
               for r in reps for b in range(log.n + 1)}
        for strat in STRATEGIES:
            shown: dict[str, Shown] = {}
            held_since: dict[str, int | None] = {r.id: None for r in reps}
            per: list[tuple] = []
            for b in range(log.n + 1):
                kind, incs, stats = inc_at[b]
                if b % refresh == 0:
                    new: dict[str, Shown] = {}
                    for rep in reps:
                        f = Shown(full[(rep.id, b)], "full", False, b)
                        hit = _hits(log, rep, incs)
                        prev = shown.get(rep.id, f)
                        if strat == "nothing":
                            s = f
                        elif strat == "alert_only":
                            s = Shown(f.rid, "warn", True, b) if hit else f
                        elif strat == "cb_single":
                            s = Shown(prev.rid, "hold", True, prev.read_batch) if incs else f
                        elif strat == "cb_branch":
                            s = Shown(prev.rid, "hold", True, prev.read_batch) if hit else f
                        elif strat == "pin_only":
                            if hit:
                                rb = min(i.start_batch for i in hit) - 1
                                s = Shown(full[(rep.id, rb)], "pin", True, rb)
                            else:
                                s = f
                        else:
                            hs = held_since[rep.id]
                            over = hs is not None and b - hs >= N_MAX_HOLD
                            mode, rb, env, _ = gate(rep, b, kind, incs, stats, hyp_set, tau, over)
                            if mode == "full":
                                s = f
                            elif mode in ("pass", "warn"):
                                s = Shown(f.rid, mode, True, b, env)
                            elif mode == "clean":
                                var = "drop" if strat == "gate_drop" else "revert"
                                s = Shown(log.res[(rep.id, b, var)], "clean", True, b, env)
                            else:
                                s = Shown(full[(rep.id, rb)], "pin", True, rb)
                            if mode in ("clean", "pin"):
                                held_since[rep.id] = hs if hs is not None else b
                            elif mode != "warn" or hs is None:
                                held_since[rep.id] = None
                        new[rep.id] = s
                    if cfg.group_consistency and strat in ("gate_drop", "gate_revert"):
                        _group_pin(log, reps, new, full)
                    shown = new
                for rep in reps:
                    s = shown[rep.id]
                    per.append((rep.id, b, s))
            out.extend(_metrics(log, per, truth, aff, tau, (w0, w1), strat,
                                (tau, refresh, fp, fn, hyp_set)))
            if trace and (tau, refresh, fp, fn, hyp_set) == (0.0, 1, 0.0, 0.0, "default"):
                for rid, b, s in per:
                    traces.append({"strategy": strat, "report_id": rid, "batch": b, "mode": s.mode,
                                   "labeled": s.labeled, "read_batch": s.read_batch,
                                   "err": log.dev(s.rid, truth[(rid, b)], rid)})
    out.extend(_run_metrics(log))
    return out, pd.DataFrame(traces)


def _group_pin(log: RunLog, reps, new: dict[str, Shown], full) -> None:
    """Nhóm báo cáo (§8.4): một báo cáo ở chế độ pin kéo mọi báo cáo cùng dashboard, đọc chung bảng."""
    tables = {r.id: {t for t, _ in log.reads[r.id]} for r in reps}
    for r in reps:
        s = new[r.id]
        if s.mode != "pin":
            continue
        for o in reps:
            if o.id == r.id or o.dashboard != r.dashboard or not (tables[o.id] & tables[r.id]):
                continue
            cur = new[o.id]
            if cur.mode == "pin" and cur.read_batch <= s.read_batch:
                continue
            new[o.id] = Shown(full[(o.id, s.read_batch)], "pin", True, s.read_batch)


def _metrics(log: RunLog, per, truth, aff, tau, window, strat, params) -> list[dict]:
    w0, w1 = window
    rows = []
    for scope, (lo, hi) in (("", (w0, w1)), ("_all", (1, log.n))):
        sel = [(rid, b, s) for rid, b, s in per if lo <= b <= hi]
        affected_reports = {rid for rid, b, s in sel if aff[(rid, b)]}
        errs = [log.dev(s.rid, truth[(rid, b)], rid) for rid, b, s in sel if rid in affected_reports]
        held = [s.mode in HELD_MODES for _, _, s in sel]
        a = [aff[(rid, b)] for rid, b, _ in sel]
        tp = sum(h and x for h, x in zip(held, a, strict=True))
        fp_ = sum(h and not x for h, x in zip(held, a, strict=True))
        fn_ = sum((not h) and x for h, x in zip(held, a, strict=True))
        prec = tp / (tp + fp_) if tp + fp_ else math.nan
        rec = tp / (tp + fn_) if tp + fn_ else math.nan
        f1 = 2 * prec * rec / (prec + rec) if tp else (0.0 if tp + fp_ + fn_ else math.nan)
        wrong_rel = sum((not h) and x and s.mode != "warn"
                        for h, x, (_, _, s) in zip(held, a, sel, strict=True))
        wrong_unl = sum(log.dev(s.rid, truth[(rid, b)], rid) > tau + dv.EPS and not s.labeled
                        for rid, b, s in sel)
        cov = [dv.covered(log.rows(truth[(rid, b)]), s.env, next(r.keys for r in log.reports
                                                                  if r.id == rid))
               for rid, b, s in sel if s.mode in ("pass", "clean") and s.env is not None]
        cov = [c for c in cov if c is not None]
        n_held = sum(held)
        n_pin = sum(s.mode == "pin" for _, _, s in sel)
        vals = {
            "err_mean": float(np.mean(errs)) if errs else math.nan,
            "err_max": float(np.max(errs)) if errs else math.nan,
            "staleness_mean": float(np.mean([b - s.read_batch for _, b, s in sel])) if sel
            else math.nan,
            "unnecessary_holds": fp_,
            "wrong_releases": wrong_rel,
            "hold_precision": prec,
            "hold_recall": rec,
            "hold_f1": f1,
            "wrong_unlabeled": wrong_unl,
            "range_coverage": float(np.mean(cov)) if cov else math.nan,
            "pin_fallback_rate": n_pin / n_held if n_held else math.nan,
            "n_held": n_held,
            "n_affected": sum(a),
        }
        for m, v in vals.items():
            rows.append(_row(log.seed, strat, params, m + scope, v))
    return rows


def _row(seed, strat, params, metric, value) -> dict:
    tau, refresh, fp, fn, hyp = params
    return {"seed": seed, "strategy": strat, "tau": tau, "refresh_every": refresh, "batch_fp": fp,
            "batch_fn": fn, "hyp_set": hyp, "metric": metric, "value": float(value)}


def _run_metrics(log: RunLog) -> list[dict]:
    """Chỉ số không phụ thuộc chiến lược: đánh dấu dòng, chi phí, dung lượng (strategy = '_run')."""
    params = (math.nan, math.nan, math.nan, math.nan, "")
    rows = []
    m = log.marking
    w0, w1 = log.window()
    for scope, part in (("", m[(m.batch >= w0) & (m.batch <= w1)]), ("_all", m)):
        for col in S.MONITORED:
            p = part[part.column == col]
            tp, fp, fn = int(p.tp.sum()), int(p.fp.sum()), int(p.fn.sum())
            if tp + fp + fn == 0:
                continue
            rows.append(_row(log.seed, "_run", params, f"mark_precision{scope}",
                             tp / (tp + fp) if tp + fp else math.nan))
            rows.append(_row(log.seed, "_run", params, f"mark_recall{scope}",
                             tp / (tp + fn) if tp + fn else math.nan))
    t = log.timing
    tb = t[t.batch >= 1]
    for ph, sec in tb.groupby("phase").seconds.mean().items():
        rows.append(_row(log.seed, "_run", params, f"cost_ms_per_batch_{ph}", sec * 1000))
    rows.append(_row(log.seed, "_run", params, "cost_ms_per_batch",
                     tb.groupby("batch").seconds.sum().mean() * 1000))
    tot = t[t.phase == "total"].seconds
    if len(tot):
        rows.append(_row(log.seed, "_run", params, "run_seconds", float(tot.iloc[0])))
    rows.append(_row(log.seed, "_run", params, "storage_ratio", log.storage["ratio_bytes"]))
    rows.append(_row(log.seed, "_run", params, "storage_ratio_rows", log.storage["ratio_rows"]))
    return rows


def _replay_one(seed_dir: str) -> str:
    d = Path(seed_dir)
    log = RunLog(d)
    rows, tr = replay_seed(log)
    pd.DataFrame(rows).to_parquet(d / "metrics.parquet", index=False)
    if len(tr):
        tr.to_parquet(d / "trace.parquet", index=False)
    return seed_dir


def replay_config(cfg_dir: Path, jobs: int = 1) -> Path:
    """Replay mọi seed của một cấu hình → runs/<config_id>/metrics.csv."""
    seeds = sorted(p for p in Path(cfg_dir).glob("seed=*") if (p / "results.parquet").exists())
    todo = [str(p) for p in seeds
            if not (p / "metrics.parquet").exists()
            or (p / "metrics.parquet").stat().st_mtime < (p / "results.parquet").stat().st_mtime]
    if todo:
        if jobs > 1 and len(todo) > 1:
            import multiprocessing as mp

            with mp.get_context("spawn").Pool(min(jobs, len(todo))) as pool:
                list(pool.imap_unordered(_replay_one, todo))
        else:
            for s in todo:
                _replay_one(s)
    frames = [pd.read_parquet(p / "metrics.parquet") for p in seeds]
    out = Path(cfg_dir) / "metrics.csv"
    pd.concat(frames, ignore_index=True).to_csv(out, index=False)
    return out
