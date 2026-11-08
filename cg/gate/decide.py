"""Cổng quyết định (SPEC §8.4): mỗi báo cáo hiển thị kết quả nào ở lô B. Đây là lõi của đề tài.

Năm chế độ, xét theo thứ tự: `full` (không đọc cột lỗi) → `pass` (mọi cách hiểu cho kết quả gần như nhau) → `warn`
(chủ báo cáo chọn chỉ cảnh báo) → `clean` (hiện kết quả trên khung nhìn sạch) → `pin` (hiện số ở lô sạch cuối).

`decide` theo đặc tả nhận kết quả dạng DataFrame. `decide_core` là cùng luật nhưng nhận một hàm lấy kết quả
(dạng dòng chuẩn hóa) và hàm độ lệch, để replay (§11) và Trino (§14) dùng lại mà không phải dựng DataFrame.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field

import pandas as pd

from cg.detect.base import Incident
from cg.gate import deviation as dv
from cg.gate.hypotheses import Hypothesis, report_hypotheses
from cg.gate.lineage import columns_read_cached

# v2 (C2): mặc định không có hạn giữ. Benchmark áp hạn giữ ở replay, như nhau cho mọi chiến lược (§11.1).
N_MAX_HOLD: int | None = None


@dataclass
class Decision:
    report_id: str
    batch: int
    mode: str  # full | pass | clean | pin | warn
    read_batch: int  # lô dữ liệu thực sự được hiển thị
    max_dev: float | None
    range_min: str | None  # JSON
    range_max: str | None  # JSON
    label: str
    incidents: list[str] = field(default_factory=list)


def _fmt(x) -> str:
    return f"{x:,.6g}" if isinstance(x, (int, float)) else str(x)


def _range_text(env, rep) -> tuple[str, str]:
    lo, hi = env
    if rep.kind == "scalar" and lo and hi:
        nums = [c for c, v in lo[0].items() if isinstance(v, (int, float))]
        if len(nums) == 1:
            return _fmt(lo[0][nums[0]]), _fmt(hi[0][nums[0]])
    return "min theo từng ô", "max theo từng ô"


def decide_core(
    rep,
    B: int,
    incidents: list[Incident],
    get: Callable[[str], list[dict] | None],
    held_since: int | None,
    tau: float,
    schema: dict,
    hyp_filter: Callable[[Hypothesis], bool] = lambda h: True,
    stats: dict[str, tuple] | None = None,
    dev: Callable[[list[dict], list[dict]], float] | None = None,
    hyps: Callable[[Incident, object], list[Hypothesis]] | None = None,
    with_envelope: bool = True,
    max_hold: int | None = N_MAX_HOLD,
) -> Decision:
    """Luật §8.4: báo cáo `rep` ở lô B hiển thị gì. Đọc từ trên xuống, nấc đầu tiên khớp là kết quả.

    `get(variant)` trả kết quả báo cáo trên một biến thể (`views.py`). `stats[incident_id]` =
    (widespread, n_suspect_cur, residual) của khung nhìn sạch mà chiến lược dùng; thiếu residual thì coi là 0.
    """
    stats = stats or {}
    dev = dev or (lambda a, b: dv.deviation_rows(a, b, rep.kind, rep.keys))
    hyps = hyps or (lambda i, r: report_hypotheses(i, r))

    # 1. full: báo cáo không đọc cột nào của sự cố đang mở (lineage).
    read = columns_read_cached(rep.sql, schema)
    hit = [i for i in incidents if (i.table, i.column) in read]
    if not hit:
        return Decision(rep.id, B, "full", B, None, None, None, "")
    ids = [i.incident_id for i in hit]
    cols = ", ".join(sorted({i.column for i in hit}))

    # 2. pass: mọi cách hiểu (giả thuyết) cho kết quả lệch `full` không quá tau.
    full = get("full")
    outs = _hypothesis_results(rep, hit, get, hyps, hyp_filter)
    max_dev = max((dev(o, full) for o in outs), default=0.0)
    env = dv.envelope_rows([full, *outs], rep.kind, rep.keys) if with_envelope else None
    rmin = dv.to_json(env[0]) if env else None
    rmax = dv.to_json(env[1]) if env else None
    if dv.le(max_dev, tau):
        lo, hi = _range_text(env, rep) if env else ("—", "—")
        label = f"Dữ liệu có giá trị nghi lỗi ở {cols}; kết quả nằm trong [{lo}, {hi}]"
        return Decision(rep.id, B, "pass", B, max_dev, rmin, rmax, label, ids)

    # 3. warn: chủ báo cáo chọn chỉ cảnh báo, hoặc đã giữ quá hạn.
    expired = max_hold is not None and held_since is not None and B - held_since >= max_hold
    if rep.owner_mode == "warn" or expired:
        label = f"Cảnh báo: {cols} có giá trị nghi lỗi"
        return Decision(rep.id, B, "warn", B, max_dev, None, None, label, ids)

    # 4. clean: biết chắc dòng nào lỗi (v2, C5: khung nhìn sạch không còn dòng vi phạm, phần dư = 0).
    if all(_clean_allowed(i, stats) for i in hit):
        n = sum(_stat(stats, i)[1] for i in hit)
        label = f"Đã hoàn tác {n} dòng nghi lỗi ở {cols} về giá trị trước đó"
        return Decision(rep.id, B, "clean", B, max_dev, rmin, rmax, label, ids)

    # 5. pin: còn lại thì hiện kết quả ở lô sạch cuối cùng, trước sự cố sớm nhất.
    rb = min(i.start_batch for i in hit) - 1
    label = f"Đang hiển thị số liệu đến lô {rb}"
    return Decision(rep.id, B, "pin", rb, max_dev, None, None, label, ids)


def _hypothesis_results(rep, hit, get, hyps, hyp_filter) -> list[list[dict]]:
    """Kết quả của báo cáo dưới mọi giả thuyết của các sự cố mà nó đọc (biến thể chưa chạy thì bỏ qua)."""
    outs = []
    for i in hit:
        for h in hyps(i, rep):
            if hyp_filter(h):
                # v2 (C8): biến thể đặt tên theo cột; tên cũ `hyp:<tên>` vẫn nhận khi không có tên mới.
                o = get(f"hyp:{i.column}:{h.name}")
                if o is None:
                    o = get(f"hyp:{h.name}")
                if o is not None:
                    outs.append(o)
    return outs


def _stat(stats: dict, i: Incident) -> tuple[bool, int, int]:
    s = tuple(stats.get(i.incident_id, (False, 0, 0)))
    return (bool(s[0]), int(s[1]), int(s[2]) if len(s) > 2 else 0)


def _clean_allowed(i: Incident, stats: dict) -> bool:
    """Điều kiện clean của một sự cố: mức chắc chắn exact/high, không lan rộng, phần dư bằng 0."""
    widespread, _, residual = _stat(stats, i)
    return i.certainty in ("exact", "high") and not widespread and residual == 0


def decide(
    rep,
    B,
    incidents,
    results: dict[str, pd.DataFrame],
    held_since: int | None,
    tau: float,
    hyp_filter: Callable[[Hypothesis], bool] = lambda h: True,
    schema: dict | None = None,
    stats: dict | None = None,
    max_hold: int | None = N_MAX_HOLD,
) -> Decision:
    """Theo đặc tả §8.4. `results` có các khóa 'full', 'revert', 'drop' và 'hyp:<cột>:<name>' (hoặc 'hyp:<name>'). `schema` là schema
    sqlglot cho lineage (mặc định suy ra từ cột của các DataFrame không đủ, nên phải truyền)."""
    keys = tuple(rep.keys)
    rows = {k: dv.df_rows(v, keys) for k, v in results.items()}
    return decide_core(
        rep,
        B,
        incidents,
        rows.get,
        held_since,
        tau,
        schema or {},
        hyp_filter,
        stats,
        max_hold=max_hold,
    )


def envelope_json(d: Decision):
    if d.range_min is None:
        return None
    return json.loads(d.range_min), json.loads(d.range_max)
