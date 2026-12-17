"""Dựng lại số hiển thị theo từng chiến lược từ log (SPEC §11.1–11.3), rồi tính chỉ số (§11.4).

Vòng lặp tổ hợp × chiến lược nằm ở `overview.replay_seed`; file này lo các phần bên trong:
- `RunLog`: log của một lần chạy (results, incidents, …), đã intern kết quả để so sánh nhanh;
- `STRATEGY_RULES`: mỗi chiến lược là một hàm nhỏ "ở lần làm mới này, báo cáo hiện gì" (bảng §11.2);
- `Replayer.play`: áp một chiến lược qua mọi lô (làm mới thưa, hạn giữ, nhóm báo cáo);
- `Replayer.metrics`, `run_metrics`: chỉ số §11.4.

Không chạy lại hệ thống: mọi kết quả báo cáo cần thiết đã có trong results.parquet. Quyết định của cổng gọi
đúng `decide_core` (§8.4), có ghi nhớ theo (báo cáo, lô, trạng thái sự cố, tập giả thuyết, tau, khung nhìn sạch).

v2 (C2): hạn giữ `max_hold` áp SAU quyết định của từng chiến lược, như nhau cho mọi chiến lược có giữ.

Ablation 2×2 (DECISIONS.md): `lin_clean` (bỏ phép thử độ nhạy, giữ khung nhìn sạch) và `hyp_pin` (giữ phép thử,
thay khung nhìn sạch bằng pin) tách hai thành phần của `gate_revert_event`; `pin_only` là ô không có thành phần nào.

M14 (SPEC §21): `gate_policy` (khung nhìn sạch theo kiểu lỗi, `POLICY`), `wap_table` (Write-Audit-Publish: cách ly mọi
báo cáo đọc bảng có sự cố), chỉ số `err_now_*`, `bad_unlabeled_or_stale`, `range_coverage_*guaranteed`,
`range_width_rel`. Chiến lược và chỉ số mới được thêm vào SAU các chiến lược, chỉ số cũ, nên các dòng cũ không đổi.
"""

from __future__ import annotations

import itertools
import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from bench.config import config_reports, load_config
from readguard import schema as S
from readguard.detect.base import NO_STATS, Incident, IncidentStats
from readguard.gate import deviation as dv
from readguard.gate.decide import decide_core
from readguard.gate.hypotheses import report_hypotheses
from readguard.gate.lineage import columns_read, tables_read
from readguard.gate.policy import clean_view
from readguard.reports.registry import Report

# Chiến lược cổng → khung nhìn sạch của chế độ clean; phần dư cũng tính trên khung nhìn đó (C13).
GATE_CLEAN_VIEW = {
    "gate_drop": "drop",
    "gate_revert": "revert",
    "gate_revert_event": "revert_event",
}
# M14 (§21.2): chính sách khung nhìn sạch theo kiểu lỗi của `gate_policy`, rút ra từ mục 2d (seed 0–19): giá trị lạ thì
# loại dòng, đổi đơn vị và ô trống tăng thì hoàn tác theo sự kiện. Đánh giá trên tập seed giữ lại 20–39.
POLICY = {"new_value": "drop", "unit": "revert_event", "null_spike": "revert_event"}
TAUS = [0.0, 0.01, 0.05]  # quét đủ mọi tổ hợp với các tham số khác
# Các mức tau thêm cho đường Pareto (DECISIONS.md): chỉ ở tổ hợp có mọi tham số khác ở mặc định.
TAUS_PARETO = [0.0, 0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1]
REFRESH = [1, 3, 6]
BATCH_FP = [0.0, 0.05]
BATCH_FN = [0.0, 0.05]
HYP_SETS = ["default", "no_truth"]
MAX_HOLD = [None, 3, 8]
NO_LIMIT = -1  # cách ghi max_hold = None trong metrics.csv
HELD_MODES = {"clean", "pin", "hold"}
# Chiến lược áp nhóm báo cáo khi group_consistency (§8.4).
GROUP_STRATS = {*GATE_CLEAN_VIEW, "lin_clean", "hyp_pin", "gate_policy"}
# Generator của sự cố giả / bỏ sót mức lô (batch_fp, batch_fn): Generator(seed + 104729).
SEED_OFFSET_FPFN = 104729


DEFAULT_COMBO = (0.0, 1, 0.0, 0.0, "default", None)


def all_combos() -> list[tuple]:
    """Lưới đầy đủ trên TAUS × các tham số khác, cộng các mức tau Pareto ở tham số mặc định."""
    grid = list(itertools.product(TAUS, REFRESH, BATCH_FP, BATCH_FN, HYP_SETS, MAX_HOLD))
    _, *rest = DEFAULT_COMBO
    return grid + [(t, *rest) for t in TAUS_PARETO if t not in TAUS]


@dataclass
class Shown:
    """Cái một báo cáo đang hiển thị: kết quả nào, ở chế độ nào, có nhãn không, dữ liệu của lô nào."""

    rid: int  # id kết quả (đã intern)
    mode: str  # full | pass | clean | pin | warn | hold (giữ lần trước của circuit breaker)
    labeled: bool
    read_batch: int
    env: tuple | None = None  # khoảng [min, max] của chế độ pass/clean
    guaranteed: bool | None = None  # M14: khoảng có bảo đảm bao trọn khi nghĩa hỗn hợp (§21.4)


class RunLog:
    """Log của một lần chạy, đã intern kết quả để so sánh và tính độ lệch nhanh."""

    def __init__(self, seed_dir: Path) -> None:
        self.dir = seed_dir
        self.cfg = load_config(seed_dir / "config.yaml")
        self.seed = int(seed_dir.name.split("=")[1])
        self.reports = config_reports(self.cfg)
        self.n = self.cfg.n_batches
        res = pd.read_parquet(seed_dir / "results.parquet")
        self._ids: dict[str, int] = {}
        self._rows: list[list[dict] | None] = []
        self._json: list[str] = []
        self.res: dict[tuple[str, int, str], int] = {}
        for rid, b, var, js in res.itertuples(index=False):
            self.res[(rid, int(b), var)] = self._intern(js)
        inc = pd.read_parquet(seed_dir / "incidents.parquet")
        self.inc_df = inc
        self.open: dict[int, list[Incident]] = {}
        self.stats: dict[int, dict[str, IncidentStats]] = {}
        has = {c: c in inc.columns for c in ("residual", "residual_drop", "residual_event")}
        self.closed: list[
            Incident
        ] = []  # sự cố đã đóng (dòng có end_batch), cho lô an toàn của chế độ pin
        for r in inc.itertuples(index=False):
            if not pd.isna(r.end_batch):
                self.closed.append(
                    Incident(
                        r.incident_id,
                        S.MONITORED_TABLE,
                        r.column,
                        r.drift_type,
                        int(r.start_batch),
                        int(r.end_batch),
                        r.certainty,
                        json.loads(r.params_json),
                    )
                )
                continue
            i = Incident(
                r.incident_id,
                S.MONITORED_TABLE,
                r.column,
                r.drift_type,
                int(r.start_batch),
                None,
                r.certainty,
                json.loads(r.params_json),
            )
            self.open.setdefault(int(r.batch), []).append(i)
            res = [
                int(getattr(r, c)) if has[c] else 0
                for c in ("residual", "residual_drop", "residual_event")
            ]
            self.stats.setdefault(int(r.batch), {})[r.incident_id] = IncidentStats(
                bool(r.widespread), int(r.n_suspect_cur), *res
            )
        self.marking = pd.read_parquet(seed_dir / "marking.parquet")
        self.timing = pd.read_parquet(seed_dir / "timing.parquet")
        self.storage = json.loads((seed_dir / "storage.json").read_text(encoding="utf-8"))
        self.schema = {t: dict(S.COLS[t]) for t in S.LOGGED_TABLES}
        self.reads = {r.id: columns_read(r.sql, self.schema) for r in self.reports}
        self.tables = {r.id: tables_read(r.sql, self.schema) for r in self.reports}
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
        return eval_window(self.cfg, self.inc_df)


def eval_window(cfg, inc: pd.DataFrame) -> tuple[int, int]:
    """Cửa sổ đánh giá (§11.4, v2 C9): từ start_batch tới max(lô đóng của sự cố cuối, F) + 5, cắt ở n_batches;
    còn sự cố mở ở lô cuối thì tới n_batches. Không có sự cố nào thì lấy lô cuối của drift thay cho lô đóng."""
    start, n = cfg.drift.start_batch, cfg.n_batches
    still_open = inc[inc.end_batch.isna()]
    if len(still_open) and int(still_open.batch.max()) >= n:
        return start, n
    closed = inc[inc.end_batch.notna()]
    last = int(closed.end_batch.max()) if len(closed) else start + cfg.drift.duration - 1
    end = max(last, cfg.fix_batch or 0) + 5
    return start, min(n, max(end, start))


@dataclass
class BatchIncidents:
    """Sự cố mà một chiến lược thấy ở một lô, sau nhiễu mức lô batch_fp/batch_fn (§11.1)."""

    kind: str  # 'real' | 'fake' (sự cố giả của batch_fp) | 'none' (không có, hoặc bị batch_fn che)
    incidents: list[Incident]
    stats: dict[str, IncidentStats]


NO_INCIDENTS = BatchIncidents("none", [], {})


@dataclass
class Moment:
    """Một báo cáo ở một lần làm mới: đủ thông tin để mọi chiến lược quyết định báo cáo hiện gì."""

    rep: Report
    b: int
    full: Shown  # kết quả `full` của lô b
    prev: Shown  # cái đang hiện từ lần làm mới trước (lần đầu: `full`)
    seen: BatchIncidents
    hit: list[Incident]  # sự cố đang mở mà báo cáo đọc cột (lineage)
    hyp_set: str
    tau: float


# ---- chiến lược (§11.2): ở lần làm mới này, báo cáo hiện gì -------------------------------------------------------
Rule = Callable[["Replayer", Moment], Shown]


def _nothing(rp: Replayer, m: Moment) -> Shown:
    return m.full


def _alert_only(rp: Replayer, m: Moment) -> Shown:
    return Shown(m.full.rid, "warn", True, m.b) if m.hit else m.full


def _cb_single(rp: Replayer, m: Moment) -> Shown:
    """Circuit breaker một công tắc: có sự cố ở bất kỳ đâu thì mọi báo cáo giữ lần trước."""
    return _hold_previous(m) if m.seen.incidents else m.full


def _cb_branch(rp: Replayer, m: Moment) -> Shown:
    """Circuit breaker theo nhánh: chỉ báo cáo đọc cột của sự cố giữ lần trước."""
    return _hold_previous(m) if m.hit else m.full


def _pin_only(rp: Replayer, m: Moment) -> Shown:
    return rp.pin(m) if m.hit else m.full


def _lin_clean(rp: Replayer, m: Moment) -> Shown:
    """Ablation: không phép thử độ nhạy; clean (revert_event) nếu điều kiện clean của §8.4 đạt, ngược lại pin."""
    if not m.hit:
        return m.full
    if _clean_ok(m.hit, m.seen.stats):
        rid = rp.log.res.get((m.rep.id, m.b, "revert_event"), m.full.rid)
        return Shown(rid, "clean", True, m.b)
    return rp.pin(m)


def _wap_table(rp: Replayer, m: Moment) -> Shown:
    """Write-Audit-Publish theo cả bảng (M14, §21.5): có sự cố mở trên một bảng thì mọi báo cáo đọc bảng đó (dù
    không đọc cột lỗi) giữ lần trước, như khi nhánh audit chưa được fast-forward."""
    bad = {i.table for i in m.seen.incidents}
    return _hold_previous(m) if bad & rp.log.tables[m.rep.id] else m.full


def _gate(strategy: str) -> Rule:
    """Chiến lược dùng cổng `decide_core`. `hyp_pin` dùng đúng quyết định của gate_revert_event, chỉ thay clean
    bằng pin (ablation). `gate_policy` chọn khung nhìn sạch theo kiểu lỗi của các sự cố báo cáo đọc (`POLICY`)."""
    decided_by = "gate_revert_event" if strategy == "hyp_pin" else strategy

    def rule(rp: Replayer, m: Moment) -> Shown:
        view = (
            clean_view(m.rep, m.hit, POLICY)
            if strategy == "gate_policy"
            else GATE_CLEAN_VIEW[decided_by]
        )
        mode, rb, env, g = rp.gate(m, decided_by, view)
        if mode == "clean" and strategy == "hyp_pin":
            return rp.pin(m)
        if mode == "full":
            return m.full
        if mode in ("pass", "warn"):
            return Shown(m.full.rid, mode, True, m.b, env, g)
        if mode == "clean":
            rid = rp.log.res[(m.rep.id, m.b, view)]
            return Shown(rid, "clean", True, m.b, env, g)
        return Shown(rp.full[(m.rep.id, rb)], "pin", True, rb)

    return rule


STRATEGY_RULES: dict[str, Rule] = {
    "nothing": _nothing,
    "alert_only": _alert_only,
    "cb_single": _cb_single,
    "cb_branch": _cb_branch,
    "pin_only": _pin_only,
    "gate_drop": _gate("gate_drop"),
    "gate_revert": _gate("gate_revert"),
    "gate_revert_event": _gate("gate_revert_event"),  # chiến lược chính của đề tài (C13)
    "lin_clean": _lin_clean,
    "hyp_pin": _gate("hyp_pin"),
    # M14 (§21.2, §21.5): thêm sau, để thứ tự dòng của các chiến lược cũ không đổi.
    "wap_table": _wap_table,
    "gate_policy": _gate("gate_policy"),
}
STRATEGIES = list(STRATEGY_RULES)


def _hold_previous(m: Moment) -> Shown:
    return Shown(m.prev.rid, "hold", True, m.prev.read_batch)


def _clean_ok(hit: list[Incident], stats: dict[str, IncidentStats]) -> bool:
    """Điều kiện clean của §8.4 với phần dư của v_revert_event (C13): mọi sự cố có certainty exact/high, không
    widespread và phần dư bằng 0."""
    for i in hit:
        st = stats.get(i.incident_id, NO_STATS)
        if (
            i.certainty not in ("exact", "high")
            or bool(st.widespread)
            or int(st.residual_event) != 0
        ):
            return False
    return True


# ---- áp một chiến lược qua mọi lô -----------------------------------------------------------------------------
class Replayer:
    """Dựng lại mọi chiến lược trên log của một seed, có ghi nhớ quyết định của cổng giữa các tổ hợp tham số."""

    def __init__(self, log: RunLog) -> None:
        self.log = log
        cfg = log.cfg
        rng = np.random.Generator(np.random.PCG64(log.seed + SEED_OFFSET_FPFN))
        self.u_fp = rng.random(log.n + 1)
        self.u_fn = rng.random(log.n + 1)
        self.true_value = cfg.drift.true_value if cfg.drift.type == "new_value" else None
        self.true_factor = cfg.drift.factor if cfg.drift.type == "unit" else None
        self.known = ["A", "N", "R"]
        for incs in log.open.values():
            for i in incs:
                if i.drift_type == "new_value":
                    self.known = list(i.params["known_values"])
        batches = range(log.n + 1)
        self.truth = {(r.id, b): log.res[(r.id, b, "truth")] for r in log.reports for b in batches}
        self.full = {(r.id, b): log.res[(r.id, b, "full")] for r in log.reports for b in batches}
        # Nhãn bị ảnh hưởng ở tau = 0: tập báo cáo cố định cho err_mean_fixed (đường cong theo tau, DECISIONS.md).
        self.aff0 = self.affected(0.0, strict=True)
        self._affected: dict[float, dict] = {}
        self._gate_memo: dict = {}

    def affected(self, tau: float, strict: bool = False) -> dict[tuple[str, int], bool]:
        """`affected_true(r, B)` (§11.3): kết quả full lệch đáp án quá tau. `strict`: ngưỡng là đúng EPS (tau = 0)."""
        if not strict and tau in self._affected:
            return self._affected[tau]
        limit = dv.EPS if strict else tau + dv.EPS
        log = self.log
        out = {
            (r.id, b): log.dev(self.full[(r.id, b)], self.truth[(r.id, b)], r.id) > limit
            for r in log.reports
            for b in range(log.n + 1)
        }
        if not strict:
            self._affected[tau] = out
        return out

    def incidents_at(self, b: int, fp: float, fn: float) -> BatchIncidents:
        """Sự cố mà chiến lược thấy ở lô b: thật (có thể bị batch_fn che), hoặc sự cố giả (batch_fp)."""
        real = self.log.open.get(b, [])
        if real:
            if self.u_fn[b] < fn:
                return NO_INCIDENTS
            return BatchIncidents("real", real, self.log.stats.get(b, {}))
        if b > 0 and self.u_fp[b] < fp:
            # Sự cố giả: certainty exact, không có dòng nghi lỗi, nên mọi giả thuyết bằng `full` (§11.1).
            fake = Incident(
                f"fake@{b}",
                S.MONITORED_TABLE,
                "l_returnflag",
                "new_value",
                b,
                None,
                "exact",
                {"known_values": self.known},
            )
            return BatchIncidents("fake", [fake], {fake.incident_id: NO_STATS})
        return NO_INCIDENTS

    def pin(self, m: Moment) -> Shown:
        """Chế độ pin: kết quả `full` ở lô sạch cuối cùng, trước sự cố sớm nhất mà báo cáo đọc."""
        rb = min(i.start_batch for i in m.hit) - 1
        return Shown(self.full[(m.rep.id, rb)], "pin", True, rb)

    def gate(
        self, m: Moment, strategy: str, view: str | None = None
    ) -> tuple[str, int, tuple | None, bool | None]:
        """(chế độ, read_batch, khoảng, khoảng có bảo đảm) theo `decide_core`, với phần dư của khung nhìn sạch `view`
        (mặc định: khung nhìn của chiến lược)."""
        log, rep, b = self.log, m.rep, m.b
        view = view or GATE_CLEAN_VIEW[strategy]
        key = (rep.id, b, m.seen.kind, m.hyp_set, m.tau, view)
        d = self._gate_memo.get(key)
        if d is not None:
            return d
        stats = {k: v.for_view(view) for k, v in m.seen.stats.items()}
        full_id = log.res[(rep.id, b, "full")]
        # Độ lệch giữa hai kết quả đã intern dùng bộ nhớ đệm của RunLog; `tracked` nối danh sách dòng với id intern.
        tracked = {id(log.rows(full_id)): full_id}

        def get(variant: str):
            i = log.res.get((rep.id, b, variant))
            if i is None:
                if m.seen.kind != "fake":
                    return None
                i = full_id  # sự cố giả không có dòng nghi lỗi: mọi biến thể bằng full
            rows = log.rows(i)
            tracked[id(rows)] = i
            return rows

        def dev(a, bb):
            ia, ib = tracked.get(id(a)), tracked.get(id(bb))
            if ia is not None and ib is not None:
                return log.dev(ia, ib, rep.id)
            return dv.deviation_rows(a, bb, rep.kind, rep.keys)

        def hyps(i, r):
            return report_hypotheses(i, r, self.true_value, self.true_factor)

        flt = (lambda h: True) if m.hyp_set == "default" else (lambda h: not h.is_truth)
        dec = decide_core(
            rep,
            b,
            m.seen.incidents,
            get,
            None,
            m.tau,
            log.schema,
            flt,
            stats,
            dev,
            hyps,
            max_hold=None,
            clean_view=view,
            history=[j for j in log.closed if j.end_batch <= b],
        )
        env = (json.loads(dec.range_min), json.loads(dec.range_max)) if dec.range_min else None
        d = (dec.mode, dec.read_batch, env, dec.range_guaranteed)
        self._gate_memo[key] = d
        return d

    def play(self, strategy: str, combo: tuple) -> list[tuple[str, int, Shown]]:
        """Một chiến lược qua mọi lô với một tổ hợp tham số → (báo cáo, lô, cái đang hiện), theo lô rồi báo cáo.

        Dashboard chỉ làm mới ở lô `B % refresh_every == 0`; giữa hai lần làm mới hiện kết quả lần trước.
        """
        tau, refresh, fp, fn, hyp_set, max_hold = combo
        log, reps = self.log, self.log.reports
        rule = STRATEGY_RULES[strategy]
        shown: dict[str, Shown] = {}
        held_cnt = {r.id: 0 for r in reps}  # số lần làm mới giữ liên tục
        per: list[tuple[str, int, Shown]] = []
        for b in range(log.n + 1):
            seen = self.incidents_at(b, fp, fn)
            if b % refresh == 0:
                new: dict[str, Shown] = {}
                for rep in reps:
                    full = Shown(self.full[(rep.id, b)], "full", False, b)
                    hit = [i for i in seen.incidents if (i.table, i.column) in log.reads[rep.id]]
                    m = Moment(rep, b, full, shown.get(rep.id, full), seen, hit, hyp_set, tau)
                    new[rep.id] = _hold_limit(rule(self, m), full, held_cnt, rep.id, max_hold)
                if log.cfg.group_consistency and strategy in GROUP_STRATS:
                    _group_pin(log, reps, new, self.full)
                shown = new
            per.extend((rep.id, b, shown[rep.id]) for rep in reps)
        return per

    def metrics(self, per, strategy: str, combo: tuple) -> list[dict]:
        return _metrics(
            self.log,
            per,
            self.truth,
            self.affected(combo[0]),
            combo[0],
            self.log.window(),
            strategy,
            combo,
            self.aff0,
            self.full,
        )

    def coverage(self, per, strategy: str) -> list[dict]:
        """Từng cặp (báo cáo, lô) ở chế độ pass/clean có khoảng: đáp án có nằm trong khoảng không, khoảng có bảo đảm
        không, độ rộng tương đối (§21.4). Ghi vào coverage.parquet để báo cáo tách theo báo cáo."""
        keys = {r.id: r.keys for r in self.log.reports}
        out = []
        for rid, b, s in per:
            if s.mode not in ("pass", "clean") or s.env is None:
                continue
            out.append(
                {
                    "strategy": strategy,
                    "report_id": rid,
                    "batch": b,
                    "mode": s.mode,
                    "guaranteed": s.guaranteed,
                    "covered": dv.covered(self.log.rows(self.truth[(rid, b)]), s.env, keys[rid]),
                    "width_rel": dv.width_rel(s.env, self.log.rows(self.full[(rid, b)]), keys[rid]),
                }
            )
        return out

    def trace(self, per, strategy: str) -> list[dict]:
        """Vết từng lô (trace.parquet): chế độ, nhãn, lô dữ liệu và sai số so với đáp án."""
        return [
            {
                "strategy": strategy,
                "report_id": rid,
                "batch": b,
                "mode": s.mode,
                "labeled": s.labeled,
                "read_batch": s.read_batch,
                "err": self.log.dev(s.rid, self.truth[(rid, b)], rid),
            }
            for rid, b, s in per
        ]


def _hold_limit(
    s: Shown, full: Shown, held_cnt: dict[str, int], rid: str, max_hold: int | None
) -> Shown:
    """Hạn giữ (§11.1, C2), như nhau cho mọi chiến lược: giữ liên tục từ max_hold lần làm mới trở lên thì hiện số
    mới có nhãn, cho tới khi chiến lược không còn muốn giữ báo cáo."""
    if s.mode not in HELD_MODES:
        held_cnt[rid] = 0
        return s
    if max_hold is not None and held_cnt[rid] >= max_hold:
        return Shown(full.rid, "warn", True, full.read_batch)
    held_cnt[rid] += 1
    return s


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


def _metrics(
    log: RunLog, per, truth, aff, tau, window, strat, params, aff0=None, full=None
) -> list[dict]:
    w0, w1 = window
    rows = []
    for scope, (lo, hi) in (("", (w0, w1)), ("_all", (1, log.n))):
        sel = [(rid, b, s) for rid, b, s in per if lo <= b <= hi]
        affected_reports = {rid for rid, b, s in sel if aff[(rid, b)]}
        errs = [
            log.dev(s.rid, truth[(rid, b)], rid) for rid, b, s in sel if rid in affected_reports
        ]
        errs_sc = [
            log.dev(s.rid, truth[(rid, b)], rid)
            for rid, b, s in sel
            if rid in affected_reports and log._kinds[rid][0] == "scalar"
        ]
        # Như trên nhưng trên tập báo cáo cố định: bị ảnh hưởng thật ít nhất một lần ở tau = 0, không đổi theo tau.
        fixed = {rid for rid, b, s in sel if (aff0 or aff)[(rid, b)]}
        errs_fx = [log.dev(s.rid, truth[(rid, b)], rid) for rid, b, s in sel if rid in fixed]
        errs_fx_sc = [
            e
            for e, (rid, _, _) in zip(errs_fx, [x for x in sel if x[0] in fixed], strict=True)
            if log._kinds[rid][0] == "scalar"
        ]
        held = [s.mode in HELD_MODES for _, _, s in sel]
        a = [aff[(rid, b)] for rid, b, _ in sel]
        tp = sum(h and x for h, x in zip(held, a, strict=True))
        fp_ = sum(h and not x for h, x in zip(held, a, strict=True))
        fn_ = sum((not h) and x for h, x in zip(held, a, strict=True))
        prec = tp / (tp + fp_) if tp + fp_ else math.nan
        rec = tp / (tp + fn_) if tp + fn_ else math.nan
        f1 = 2 * prec * rec / (prec + rec) if tp else (0.0 if tp + fp_ + fn_ else math.nan)
        # Thả nhầm: số đang hiện (không giữ, không cảnh báo) sai ở chính lô dữ liệu của nó. Ở refresh_every = 1
        # read_batch = B nên trùng định nghĩa v1; làm mới thưa thì số cũ đúng không bị tính (DECISIONS.md, v2).
        wrong_rel = sum(
            (not h) and aff[(rid, s.read_batch)] and s.mode != "warn"
            for h, (rid, _, s) in zip(held, sel, strict=True)
        )
        # v2 (C6): lỗi do drift so với đáp án ở lô dữ liệu đang hiện; phần còn lại là lỗi do độ cũ.
        drift_err = [
            log.dev(s.rid, truth[(rid, s.read_batch)], rid) > tau + dv.EPS and not s.labeled
            for rid, b, s in sel
        ]
        wrong_unl = sum(drift_err)
        stale_unl = sum(
            log.dev(s.rid, truth[(rid, b)], rid) > tau + dv.EPS and not s.labeled and not de
            for (rid, b, s), de in zip(sel, drift_err, strict=True)
        )
        cov = [
            dv.covered(
                log.rows(truth[(rid, b)]), s.env, next(r.keys for r in log.reports if r.id == rid)
            )
            for rid, b, s in sel
            if s.mode in ("pass", "clean") and s.env is not None
        ]
        cov = [c for c in cov if c is not None]
        n_held = sum(held)
        n_pin = sum(s.mode == "pin" for _, _, s in sel)
        vals = {
            "err_mean": float(np.mean(errs)) if errs else math.nan,
            "err_max": float(np.max(errs)) if errs else math.nan,
            "err_mean_scalar": float(np.mean(errs_sc)) if errs_sc else math.nan,
            "err_max_scalar": float(np.max(errs_sc)) if errs_sc else math.nan,
            "err_mean_fixed": float(np.mean(errs_fx)) if errs_fx else math.nan,
            "err_mean_scalar_fixed": float(np.mean(errs_fx_sc)) if errs_fx_sc else math.nan,
            "staleness_mean": float(np.mean([b - s.read_batch for _, b, s in sel]))
            if sel
            else math.nan,
            "unnecessary_holds": fp_,
            "wrong_releases": wrong_rel,
            "hold_precision": prec,
            "hold_recall": rec,
            "hold_f1": f1,
            "wrong_unlabeled": wrong_unl,
            "stale_unlabeled": stale_unl,
            "range_coverage": float(np.mean(cov)) if cov else math.nan,
            "pin_fallback_rate": n_pin / n_held if n_held else math.nan,
            "n_held": n_held,
            "n_affected": sum(a),
        }
        # ---- M14 (§21.4, §21.6): thêm sau các chỉ số cũ ----
        # err_now: so số đang hiện với đáp án ở LÔ HIỆN TẠI B, cùng tập báo cáo như err_mean (phạt cả số cũ).
        errs_now = [
            log.dev(s.rid, truth[(rid, b)], rid) for rid, b, s in sel if rid in affected_reports
        ]
        # Lệch đáp án hiện tại quá tau mà không có nhãn, hoặc đang hiện số cũ (độ cũ > 0).
        bad_now = sum(
            log.dev(s.rid, truth[(rid, b)], rid) > tau + dv.EPS
            and (not s.labeled or b - s.read_batch > 0)
            for rid, b, s in sel
        )
        cov_all = _cov(log, sel, truth)
        cov_yes = [c for c, g in cov_all if c is not None and g is True]
        cov_no = [c for c, g in cov_all if c is not None and g is False]
        widths = [
            w
            for rid, b, s in sel
            if s.mode in ("pass", "clean") and s.env is not None and full is not None
            for w in [dv.width_rel(s.env, log.rows(full[(rid, b)]), log._kinds[rid][1])]
            if w is not None
        ]
        vals.update(
            {
                "err_now_mean": float(np.mean(errs_now)) if errs_now else math.nan,
                "err_now_max": float(np.max(errs_now)) if errs_now else math.nan,
                "bad_unlabeled_or_stale": bad_now,
                "range_coverage_guaranteed": float(np.mean(cov_yes)) if cov_yes else math.nan,
                "range_coverage_not_guaranteed": float(np.mean(cov_no)) if cov_no else math.nan,
                "range_width_rel": float(np.mean(widths)) if widths else math.nan,
            }
        )
        for m, v in vals.items():
            rows.append(_row(log.seed, strat, params, m + scope, v))
    return rows


def _cov(log: RunLog, sel, truth) -> list[tuple[bool | None, bool | None]]:
    """(đáp án nằm trong khoảng?, khoảng có bảo đảm?) cho từng cặp của `sel`; (None, None) nếu không có khoảng."""
    out = []
    for rid, b, s in sel:
        if s.mode in ("pass", "clean") and s.env is not None:
            c = dv.covered(log.rows(truth[(rid, b)]), s.env, log._kinds[rid][1])
            out.append((c, s.guaranteed))
        else:
            out.append((None, None))
    return out


def _row(seed, strat, params, metric, value) -> dict:
    tau, refresh, fp, fn, hyp, mh = params
    mh = NO_LIMIT if mh is None else mh
    return {
        "seed": seed,
        "strategy": strat,
        "tau": tau,
        "refresh_every": refresh,
        "batch_fp": fp,
        "batch_fn": fn,
        "hyp_set": hyp,
        "max_hold": mh,
        "metric": metric,
        "value": float(value),
    }


def run_metrics(log: RunLog) -> list[dict]:
    """Chỉ số không phụ thuộc chiến lược: đánh dấu dòng, chi phí, dung lượng (strategy = '_run')."""
    params = (math.nan, math.nan, math.nan, math.nan, "", math.nan)
    rows = []
    m = log.marking
    w0, w1 = log.window()
    for scope, part in (("", m[(m.batch >= w0) & (m.batch <= w1)]), ("_all", m)):
        for col in S.MONITORED:
            p = part[part.column == col]
            tp, fp, fn = int(p.tp.sum()), int(p.fp.sum()), int(p.fn.sum())
            if tp + fp + fn == 0:
                continue
            rows.append(
                _row(
                    log.seed,
                    "_run",
                    params,
                    f"mark_precision{scope}",
                    tp / (tp + fp) if tp + fp else math.nan,
                )
            )
            rows.append(
                _row(
                    log.seed,
                    "_run",
                    params,
                    f"mark_recall{scope}",
                    tp / (tp + fn) if tp + fn else math.nan,
                )
            )
    t = log.timing
    tb = t[t.batch >= 1]
    for ph, sec in tb.groupby("phase").seconds.mean().items():
        rows.append(_row(log.seed, "_run", params, f"cost_ms_per_batch_{ph}", sec * 1000))
    rows.append(
        _row(
            log.seed,
            "_run",
            params,
            "cost_ms_per_batch",
            tb.groupby("batch").seconds.sum().mean() * 1000,
        )
    )
    tot = t[t.phase == "total"].seconds
    if len(tot):
        rows.append(_row(log.seed, "_run", params, "run_seconds", float(tot.iloc[0])))
    rows.append(_row(log.seed, "_run", params, "storage_ratio", log.storage["ratio_bytes"]))
    rows.append(_row(log.seed, "_run", params, "storage_ratio_rows", log.storage["ratio_rows"]))
    return rows
