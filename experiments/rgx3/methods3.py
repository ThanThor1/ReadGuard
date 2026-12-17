"""Phương pháp mới của v3, dựng trên cùng `Run` và cùng đường đánh giá của v2 (`rgx.methods`).

- `rg_b`, `rg_b_l1`, `rg_b_l10`: ReadGuard + lùi theo độ lệch (cải tiến B) với λ = 3, 1, 10.
- `rg_c`: ReadGuard + nhóm báo cáo (cải tiến C).
Trên lần mô phỏng có cờ A, `rg` là ReadGuard v2+A và `rg_b` là ReadGuard v3 (A+B).
"""

from __future__ import annotations

import functools
from contextlib import contextmanager
from pathlib import Path

import yaml
from rgx import methods as M
from rgx.scenario import EPS, EXP

import readguard.gate.decide as D
from readguard.gate import deviation as dv
from readguard.gate.hypotheses import report_hypotheses

LAMBDAS = {"rg_b": 3.0, "rg_b_l1": 1.0, "rg_b_l10": 10.0}
GROUP_METHOD = "rg_c"
METHODS3 = ["warn", "drop", "wap", "rg", *LAMBDAS, GROUP_METHOD]
REPORTS_V3 = EXP / "reports_v3"

NOTE_B = "lỗi ước lượng nhỏ, chưa gỡ được"
NOTE_C = "đồng bộ theo nhóm"
NOTE_A = "{n} sự kiện được đánh dấu bổ sung từ phần dư"


@functools.cache
def groups_of(directory: Path = REPORTS_V3) -> dict[str, list[str]]:
    """Trường `group` của hợp đồng báo cáo → các báo cáo thành viên."""
    out: dict[str, list[str]] = {}
    for p in sorted(Path(directory).glob("*.yaml")):
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
        if d.get("group"):
            out.setdefault(d["group"], []).append(d["id"])
    return out


def _fallback(run, rep, b: int, lam: float) -> M.Shown:
    """Quyết định của v2; riêng chỗ v2 trả PIN: WARN_AUTO nếu T ≠ ∅ ở mọi sự cố và d_r ≤ λ·max(τ, 1%)."""
    d, hs, ds = M.gate(run, rep, b, EPS, "revert_event")
    if d.mode == "pin" and d.reason != D.NO_ALTERNATIVE and dv.le(d.max_dev, lam * max(EPS, 0.01)):

        def get(variant):
            return run.res.get((rep.id, b, variant))

        named = D._hypothesis_results(
            rep, M.hit_of(run, rep.id, b), get, lambda i, r: report_hypotheses(i, r), lambda h: True
        )
        env = dv.envelope_rows([get("full"), *[x for _, _, x in named]], rep.kind, rep.keys)
        return M.Shown("full", "warn_auto", True, b, env, hs + ds)
    return M.from_decision(run, rep, b, d, "revert_event", hs + ds)


def _play_groups(run, base: dict, synced: set) -> dict:
    """Đồng bộ phiên bản dữ liệu trong từng nhóm, theo thành viên cần can thiệp mạnh nhất."""
    out = dict(base)
    ids = {r.id for r in run.reports}
    for b in range(run.first, run.n + 1):
        for members in groups_of().values():
            members = [m for m in members if m in ids]
            pins = [base[(m, b)] for m in members if base[(m, b)].mode == "pin"]
            if pins:
                rb = min(s.read_batch for s in pins)
                for m in members:
                    out[(m, b)] = M.Shown("full", "pin", True, rb, None, base[(m, b)].extra_s)
                    synced.add((m, b))
            elif any(base[(m, b)].mode == "clean" for m in members):
                for m in members:
                    s = base[(m, b)]
                    if s.mode != "clean":
                        s = M.Shown("revert_event", "clean", True, b, None, s.extra_s)
                    out[(m, b)] = s
                    synced.add((m, b))
    return out


@contextmanager
def extended(synced: set):
    """Cho `rgx.methods.pairs` biết cách dựng các phương pháp mới."""
    original = M.play

    def play(run, method):
        if method in LAMBDAS:
            return {
                (r.id, b): _fallback(run, r, b, LAMBDAS[method])
                for b in range(run.first, run.n + 1)
                for r in run.reports
            }
        if method == GROUP_METHOD:
            return _play_groups(run, original(run, "rg"), synced)
        return original(run, method)

    M.play = play
    try:
        yield
    finally:
        M.play = original


def pairs(run, methods: list[str] = METHODS3, reflag_total: int = 0, flag_a: bool = False):
    synced: set = set()
    with extended(synced):
        rows = M.pairs(run, methods)
    for r in rows:
        notes = []
        if r["mode"] == "warn_auto":
            notes.append(NOTE_B)
        if r["method"] == GROUP_METHOD and (r["report_id"], r["batch"]) in synced:
            notes.append(NOTE_C)
        if flag_a and r["mode"] == "clean" and r["method"].startswith("rg"):
            n = sum(x["n_reflag"] for x in run.batch_log if x["batch"] <= r["batch"])
            notes.append(NOTE_A.format(n=n))
        r["note"] = "; ".join(notes)
    return rows
