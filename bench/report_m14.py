"""Các mục M14 của báo cáo benchmark (SPEC §21), theo mẫu cố định như `bench/report.py`.

Chỉ THÊM vào báo cáo: vài ý ở "Kết quả chính", hai hàng (`wap_table`, `gate_policy`) và vài cột ở bảng chính, và các
mục 12–16. Mọi dòng của báo cáo trước M14 còn nguyên (kiểm bằng `tests/bench/test_m14_benchmark.py` và `PILOT.md`, mục M14).

    12  gate_policy trên tập seed giữ lại 20–39 (runs_holdout/), so với gate_revert_event, gate_drop, cb_branch
    13  khoảng độ nhạy: phân loại bảo đảm / không bảo đảm, thí nghiệm nghĩa hỗn hợp
    14  Write-Audit-Publish theo cả bảng (wap_table)
    15  chỉ số kết hợp độ cũ và sai số (err_now_*, bad_unlabeled_or_stale)
    16  chỗ cổng thua
"""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd

from bench.configs import HOLDOUT_CONFIGS, HOLDOUT_SEEDS, m14_variants, variants
from bench.report import (
    DRIFTS,
    MAIN,
    STRAT_VI,
    Data,
    _close,
    _oracle_perfect,
    _pair_txt,
    _table,
    _tally,
    fmt,
)

NEW_STRATS = ["wap_table", "gate_policy"]
NEW_METRICS = ["err_now_mean", "err_now_max", "bad_unlabeled_or_stale", "range_width_rel"]
NEW_METRICS_ALL = ["err_now_mean_all", "bad_unlabeled_or_stale_all"]
HOLDOUT_STRATS = ["gate_policy", MAIN, "gate_drop", "cb_branch"]
MIXED_IDS = [c.id for c in m14_variants()]
SHORT = {cid: name.split(" ")[0] for cid, name in DRIFTS}


def holdout_data(runs: Path) -> Data:
    return Data(Path(runs).parent / "runs_holdout")


# ---- Kết quả chính: các ý thêm ------------------------------------------------------------------------------------
def key_items(d: Data, ho: Data) -> list[str]:
    out = []
    # 8. err_now và bad_unlabeled_or_stale
    gap = err_now_gap(d)
    seg = []
    for cid, nm in SHORT.items():
        v, t, _ = _pair_txt(d, cid, "bad_unlabeled_or_stale", MAIN, "cb_branch", dec=2)
        seg.append(f"{nm} {v} ({t})")
    out.append(
        "**Độ cũ và sai số trên cùng một thang (M14).** err_mean đã so số đang hiện với đáp án ở lô hiện tại, nên "
        "err_now_mean trùng err_mean (chênh lớn nhất qua mọi cấu hình, chiến lược, tổ hợp tham số: "
        f"{_g(gap)}): lợi thế err_mean của cổng không phải thắng theo định nghĩa của độ cũ. "
        "bad_unlabeled_or_stale (số cặp hiện số lệch đáp án hiện tại mà không nhãn hoặc đang cũ) của "
        "gate_revert_event so với cb_branch: " + "; ".join(seg) + "."
    )
    # 9. WAP
    seg = []
    for cid, nm in SHORT.items():
        v, t, _ = _pair_txt(d, cid, "unnecessary_holds", "wap_table", "cb_branch", dec=2)
        v2, t2, _ = _pair_txt(d, cid, "staleness_mean", "wap_table", MAIN, dec=2)
        seg.append(f"{nm}: unnecessary_holds {v} cb_branch ({t}), staleness_mean {v2} cổng ({t2})")
    out.append(
        "**Write-Audit-Publish theo cả bảng (wap_table, M14).** "
        + "; ".join(seg)
        + ". wap_table khác "
        "cb_single vì hai báo cáo chỉ đọc `orders` không bị giữ (mục 14)."
    )
    # 10. gate_policy trên tập giữ lại
    seg = []
    for cid, nm in SHORT.items():
        v, t, _ = _pair_txt(ho, cid, "err_mean", "gate_policy", MAIN)
        v2, t2, _ = _pair_txt(ho, cid, "err_mean", "gate_policy", "gate_drop")
        seg.append(f"{nm}: {v} gate_revert_event ({t}), {v2} gate_drop ({t2})")
    out.append(
        f"**Khung nhìn sạch theo kiểu lỗi (gate_policy, M14), tập seed giữ lại {HOLDOUT_SEEDS[0]}–"
        f"{HOLDOUT_SEEDS[-1]}.** Quy tắc (giá trị lạ → loại dòng; đổi đơn vị, ô trống → hoàn tác theo sự kiện) rút "
        "ra từ seed 0–19, đánh giá trên seed chưa dùng. err_mean của gate_policy "
        + "; ".join(seg)
        + "."
    )
    # 11. nghĩa hỗn hợp
    seg = []
    for cid in MIXED_IDS:
        g, _ = d.get(cid, "range_coverage_guaranteed", MAIN)
        n, _ = d.get(cid, "range_coverage_not_guaranteed", MAIN)
        low = [r for r, c in _cov_by_report(d, cid, MAIN).items() if c[1] == c[1] and c[1] < 1]
        seg.append(
            f"`{cid}`: bảo đảm {fmt(g, math.nan, 'range_coverage', False)}, không bảo đảm "
            f"{fmt(n, math.nan, 'range_coverage', False)}"
            + (f" (dưới 1 ở {', '.join(f'`{r}`' for r in low)})" if low else "")
        )
    out.append(
        "**Khoảng độ nhạy khi nghĩa hỗn hợp (M14).** range_coverage của gate_revert_event (tau = 0), tách theo "
        "phân loại của §21.4: "
        + "; ".join(seg)
        + ". Khoảng là khoảng độ nhạy, không phải cận chắc chắn; nhãn "
        'pass của báo cáo không bảo đảm có hậu tố "(giả định mọi dòng lỗi cùng một nghĩa)".'
    )
    return out


def _g(x: float) -> str:
    return "—" if x != x else f"{x:.3g}"


def err_now_gap(d: Data) -> float:
    """|err_now_mean − err_mean| lớn nhất (trung bình qua seed) trên mọi cấu hình đã có."""
    gap = math.nan
    for c in [*variants(), *m14_variants()]:
        s = d.summ(c.id)
        if s is None:
            continue
        a = s[s.metric == "err_mean"].set_index(_grp(s))["mean"]
        b = s[s.metric == "err_now_mean"].set_index(_grp(s))["mean"]
        if b.empty:
            continue
        diff = (a - b.reindex(a.index)).abs().max()
        gap = diff if gap != gap else max(gap, diff)
    return gap


def _grp(s: pd.DataFrame) -> list[str]:
    return [
        c
        for c in ("strategy", "tau", "refresh_every", "batch_fp", "batch_fn", "hyp_set", "max_hold")
        if c in s
    ]


# ---- 12. gate_policy trên tập giữ lại ------------------------------------------------------------------------------
HO_METRICS = [
    "err_mean",
    "err_mean_scalar",
    "err_max",
    "staleness_mean",
    "unnecessary_holds",
    "wrong_unlabeled",
    "bad_unlabeled_or_stale",
]


def sec_holdout(d: Data, ho: Data) -> str:
    parts = [
        f"## 12. Khung nhìn sạch theo kiểu lỗi (gate_policy) trên tập seed giữ lại "
        f"{HOLDOUT_SEEDS[0]}–{HOLDOUT_SEEDS[-1]} (M14)",
        "Quy tắc của `gate_policy` (`new_value` → loại dòng, `unit` và `null_spike` → hoàn tác theo sự kiện, SPEC "
        "§21.2) rút ra từ mục 2d, tức từ seed 0–19. Để tránh tự khớp, nó được đánh giá trên seed 20–39, chạy riêng "
        "(`python -m bench run-holdout`, `runs_holdout/`), chưa dùng để chọn quy tắc. Tham số replay mặc định; số "
        "dạng `trung bình ± nửa KTC 95%` qua seed của tập giữ lại.",
    ]
    rows = []
    for cid in HOLDOUT_CONFIGS:
        for s in HOLDOUT_STRATS:
            rows.append(
                [f"`{cid}`", _vi(s), str(ho.seeds_done(cid))]
                + [_cell(ho, cid, m, s) for m in HO_METRICS]
            )
    parts.append(
        "### 12.1 Chỉ số trên tập giữ lại\n\n"
        + _table(["Cấu hình", "Chiến lược", "Số seed"] + HO_METRICS, rows)
    )
    rows = []
    for cid in HOLDOUT_CONFIGS:
        row = [f"`{cid}`"]
        for other in (MAIN, "gate_drop", "cb_branch"):
            v, t, _ = _pair_txt(ho, cid, "err_mean", "gate_policy", other)
            row.append(f"{v}: {t}")
        rows.append(row)
    parts.append(
        "### 12.2 err_mean của gate_policy so với từng đối chứng, theo cặp seed (tập giữ lại)\n\n"
        + _table(
            ["Cấu hình", "so với gate_revert_event", "so với gate_drop", "so với cb_branch"], rows
        )
    )
    rows = []
    for cid in HOLDOUT_CONFIGS:
        for src, dd in (("seed 0–19", d), (f"seed {HOLDOUT_SEEDS[0]}–{HOLDOUT_SEEDS[-1]}", ho)):
            row = [f"`{cid}`", src, str(dd.seeds_done(cid))]
            for other in (MAIN, "gate_drop"):
                _, t, _ = _pair_txt(dd, cid, "err_mean", "gate_policy", other)
                row.append(t)
            rows.append(row)
    parts.append(
        "### 12.3 Tập dùng để chọn quy tắc so với tập giữ lại (hiệu err_mean của gate_policy)\n\n"
        + _table(["Cấu hình", "Tập seed", "Số seed", "− gate_revert_event", "− gate_drop"], rows)
    )
    rows = []
    for cid in HOLDOUT_CONFIGS:
        for other in (MAIN, "gate_drop"):
            c = head_to_head(ho, cid, "gate_policy", other)
            rows.append(
                [f"`{cid}`", other]
                + (
                    [str(c[0]), str(c[1]), str(c[2]), str(c[3]), f"{c[4] / c[0]:+.5f}"]
                    if c[0]
                    else ["0", "—", "—", "—", "—"]
                )
            )
    parts.append(
        "### 12.4 Đối đầu từng cặp (seed, báo cáo, lô) mà cả hai đều clean (tập giữ lại)\n\n"
        "Như mục 2d: tốt hơn = sai số của gate_policy nhỏ hơn; hiệu trung bình = gate_policy − đối chứng.\n\n"
        + _table(
            ["Cấu hình", "Đối chứng", "Cặp", "Tốt hơn", "Kém hơn", "Bằng", "Hiệu trung bình"], rows
        )
    )
    inv = policy_invariants([(d, c.id) for c in variants()] + [(ho, c) for c in HOLDOUT_CONFIGS])
    rows = [
        [t, str(ok + bad), str(bad), _status(ok, bad), ", ".join(ex[:5]) or "—"]
        for t, (ok, bad, ex) in inv.items()
    ]
    parts.append(
        "### 12.5 Bất biến §11.5 cho gate_policy (seed 0–19 và tập giữ lại)\n\n"
        "Mọi cấu hình có oracle hoàn hảo, tham số replay mặc định, refresh_every 1 và 3, lô 1–n_batches.\n\n"
        + _table(
            ["Bất biến", "Số lần kiểm", "Số lần vi phạm", "Kết quả", "Ví dụ vi phạm (tối đa 5)"],
            rows,
        )
    )
    return "\n\n".join(parts)


def _vi(s: str) -> str:
    return STRAT_VI[s]


def _cell(d: Data, cid: str, m: str, s: str) -> str:
    mean, ci = d.get(cid, m, s)
    return fmt(mean, ci, m)


def _status(ok: int, bad: int) -> str:
    return "—" if ok + bad == 0 else ("ĐẠT" if bad == 0 else "KHÔNG ĐẠT")


def head_to_head(d: Data, cid: str, a: str, b: str) -> list:
    """[cặp cả hai clean, a tốt hơn, a kém hơn, bằng, tổng hiệu] trên vết mặc định."""
    tr = d.traces(cid)
    out = [0, 0, 0, 0, 0.0]
    if tr is None:
        return out
    x = (
        tr[(tr.strategy == a) & (tr["mode"] == "clean")]
        .set_index(["seed", "report_id", "batch"])
        .err
    )
    y = (
        tr[(tr.strategy == b) & (tr["mode"] == "clean")]
        .set_index(["seed", "report_id", "batch"])
        .err
    )
    both = x.index.intersection(y.index)
    for k in both:
        ea, eb = float(x[k]), float(y[k])
        out[0] += 1
        if _close(ea, eb):
            out[3] += 1
        elif ea < eb:
            out[1] += 1
        else:
            out[2] += 1
        out[4] += ea - eb
    return out


def policy_invariants(items: list[tuple[Data, str]]) -> dict[str, list]:
    """Bất biến §11.5 áp cho gate_policy: wrong_unlabeled = 0, wrong_releases = 0, unnecessary_holds ≤ cb_branch
    (refresh 1, 3), pass có sai số ≤ 1e-9 (vết)."""
    names = {
        "wu": "wrong_unlabeled = 0 với gate_policy (refresh 1 và 3)",
        "wr": "wrong_releases = 0 với gate_policy (refresh 1 và 3)",
        "uh": "unnecessary_holds(gate_policy) ≤ unnecessary_holds(cb_branch) (refresh 1 và 3)",
        "pass": "mọi cặp pass của gate_policy có deviation(hiển thị, đáp án) ≤ 1e-9 (refresh 1)",
    }
    res = {k: [0, 0, []] for k in names}
    for d, cid in items:
        cfg = d.cfg(cid)
        if not _oracle_perfect(cfg):
            continue
        ps = d.per_seed(cid)
        if ps is None or "gate_policy" not in set(ps.strategy):
            continue
        base = ps[
            (ps.tau == 0)
            & (ps.batch_fp == 0)
            & (ps.batch_fn == 0)
            & (ps.hyp_set == "default")
            & (ps.max_hold == -1)
        ]
        for r in (1, 3):
            for seed, g in base[base.refresh_every == r].groupby("seed"):
                v = {(x.strategy, x.metric): x.value for x in g.itertuples()}
                tag = f"{cid}/seed={seed}/refresh={r}"
                _tally(res["wu"], v.get(("gate_policy", "wrong_unlabeled_all"), 1) == 0, tag)
                _tally(res["wr"], v.get(("gate_policy", "wrong_releases_all"), 1) == 0, tag)
                _tally(
                    res["uh"],
                    v.get(("gate_policy", "unnecessary_holds_all"), 1)
                    <= v.get(("cb_branch", "unnecessary_holds_all"), 0),
                    tag,
                )
        tr = d.traces(cid)
        if tr is not None:
            p = tr[(tr.strategy == "gate_policy") & (tr["mode"] == "pass")]
            for seed in sorted(set(tr[tr.strategy == "gate_policy"].seed)):
                gp = p[p.seed == seed]
                _tally(res["pass"], bool((gp.err <= 1e-9).all()), f"{cid}/seed={seed}")
    return {names[k]: v for k, v in res.items()}


# ---- 13. Khoảng độ nhạy và nghĩa hỗn hợp --------------------------------------------------------------------------
def _coverage(d: Data, cid: str) -> pd.DataFrame | None:
    frames = []
    for p in sorted((d.runs / cid).glob("seed=*/coverage.parquet")):
        t = pd.read_parquet(p)
        t["seed"] = int(p.parent.name.split("=")[1])
        frames.append(t)
    return pd.concat(frames, ignore_index=True) if frames else None


def _cov_by_report(d: Data, cid: str, strategy: str) -> dict[str, tuple]:
    """report_id → (bảo đảm, coverage, số cặp mỗi seed, độ rộng trung bình) ở tham số mặc định."""
    cv = _coverage(d, cid)
    if cv is None:
        return {}
    cv = cv[cv.strategy == strategy]
    n = cv.seed.nunique() or 1
    out = {}
    for rid, g in cv.groupby("report_id"):
        c = g.covered.dropna().astype(float)
        out[rid] = (
            bool(g.guaranteed.iloc[0]) if g.guaranteed.notna().any() else None,
            float(c.mean()) if len(c) else math.nan,
            len(g) / n,
            float(g.width_rel.dropna().mean()) if g.width_rel.notna().any() else math.nan,
        )
    return out


def sec_mixed(d: Data) -> str:
    from bench.config import config_reports
    from readguard import schema as S
    from readguard.gate.guarantee import range_guaranteed

    cfg = d.cfg("base_new_value")
    reports = config_reports(cfg)
    schema = {t: dict(c) for t, c in S.COLS.items()}
    drift_cols = [
        ("new_value", "l_returnflag"),
        ("unit", "l_extendedprice"),
        ("null_spike", "l_discount"),
    ]
    rows = [
        [f"`{r.id}`"]
        + [
            "bảo đảm" if range_guaranteed(r.sql, schema, [(S.MONITORED_TABLE, c, t)]) else "không"
            for t, c in drift_cols
        ]
        for r in reports
    ]
    parts = [
        "## 13. Khoảng độ nhạy: khi nào bao trọn đáp án, thí nghiệm nghĩa hỗn hợp (M14)",
        "Khoảng [min, max] của cổng lấy min, max qua các giả thuyết, mỗi giả thuyết gán **cùng** một cách hiểu cho "
        "mọi dòng lỗi (§18). Nó là **khoảng độ nhạy**, không phải cận chắc chắn. SPEC §21.4 chứng minh khoảng bao "
        "trọn đáp án ngay cả khi mỗi dòng lỗi mang một nghĩa khác, với báo cáo chỉ dùng COUNT/SUM theo các dạng cho "
        "phép (không chia, không AVG, không HAVING, không top-k); phân loại bằng sqlglot (`readguard/gate/guarantee.py`). "
        "Thí nghiệm: `new_value__mixed_70_30`, `new_value__mixed_50_50` như `base_new_value` nhưng mỗi lần trả hàng "
        "R hoặc A bị ghi thành 'X' với xác suất rate × trọng số, nên các dòng 'X' mang nghĩa thật R hoặc A.",
        "### 13.1 Phân loại 16 báo cáo theo cột lỗi của từng kiểu drift\n\n"
        + _table(
            [
                "Báo cáo",
                "new_value (`l_returnflag`)",
                "unit (`l_extendedprice`)",
                "null_spike (`l_discount`)",
            ],
            rows,
        ),
    ]
    rows = []
    for cid in ["base_new_value", *MIXED_IDS]:
        for rid, (g, c, n, w) in sorted(_cov_by_report(d, cid, MAIN).items()):
            rows.append(
                [
                    f"`{cid}`",
                    f"`{rid}`",
                    "bảo đảm" if g else "không",
                    f"{n:.1f}",
                    fmt(c, math.nan, "range_coverage", False),
                    fmt(w, math.nan, "range_width_rel", False),
                ]
            )
    parts.append(
        "### 13.2 Theo từng báo cáo · gate_revert_event, tham số mặc định (tau = 0)\n\n"
        "Cặp = (seed, lô) ở chế độ pass hoặc clean có khoảng. coverage = tỉ lệ cặp mà đáp án nằm trong khoảng theo "
        "từng ô. range_width_rel = (max − min) / |full|, lớn nhất theo ô.\n\n"
        + _table(
            ["Cấu hình", "Báo cáo", "Phân loại", "Cặp mỗi seed", "coverage", "range_width_rel"],
            rows,
        )
    )
    rows = []
    for cid in ["base_new_value", *MIXED_IDS, "base_unit", "new_value__type_null_spike"]:
        for tau in (0.0, 0.01, 0.05):
            rows.append(
                [f"`{cid}`", f"{tau:g}"]
                + [
                    _cell_tau(d, cid, m, tau)
                    for m in (
                        "range_coverage",
                        "range_coverage_guaranteed",
                        "range_coverage_not_guaranteed",
                        "range_width_rel",
                    )
                ]
            )
    parts.append(
        "### 13.3 Gộp theo phân loại · gate_revert_event, cửa sổ đánh giá\n\n"
        + _table(
            [
                "Cấu hình",
                "tau",
                "range_coverage",
                "range_coverage_guaranteed",
                "range_coverage_not_guaranteed",
                "range_width_rel",
            ],
            rows,
        )
    )
    return "\n\n".join(parts)


def _cell_tau(d: Data, cid: str, m: str, tau: float) -> str:
    mean, ci = d.get(cid, m, MAIN, tau=tau)
    return fmt(mean, ci, m)


# ---- 14. WAP --------------------------------------------------------------------------------------------------------
WAP_STRATS = ["cb_single", "wap_table", "cb_branch", MAIN]
WAP_METRICS = [
    "unnecessary_holds",
    "staleness_mean",
    "err_mean",
    "n_held",
    "wrong_unlabeled",
    "bad_unlabeled_or_stale",
]


def sec_wap(d: Data) -> str:
    from bench.config import config_reports
    from readguard import schema as S
    from readguard.gate.lineage import tables_read

    reps = config_reports(d.cfg("base_new_value"))
    schema = {t: dict(c) for t, c in S.COLS.items()}
    other = [r.id for r in reps if S.MONITORED_TABLE not in tables_read(r.sql, schema)]
    parts = [
        "## 14. Write-Audit-Publish theo cả bảng (wap_table, M14)",
        "`wap_table` mô phỏng Write-Audit-Publish trên nhánh Iceberg: khi có sự cố mở trên một bảng, nhánh audit "
        "không được fast-forward, nên **mọi** báo cáo đọc bảng đó (dù không đọc cột lỗi) giữ kết quả lần làm mới "
        "trước, có nhãn. Khác `cb_single` (giữ mọi báo cáo khi có sự cố ở bất kỳ đâu) và `cb_branch` (chỉ giữ báo "
        f"cáo đọc cột của sự cố). Trong 16 báo cáo, {len(reps) - len(other)} báo cáo đọc `{S.MONITORED_TABLE}`; "
        f"{len(other)} báo cáo không đọc ({', '.join(f'`{r}`' for r in other) or 'không có'}), nên "
        + (
            "wap_table **không** trùng cb_single trên TPC-H: hai chiến lược khác nhau đúng ở các báo cáo đó."
            if other
            else "wap_table trùng cb_single trên TPC-H."
        ),
    ]
    for cid, name in DRIFTS:
        rows = [[_vi(s)] + [_cell(d, cid, m, s) for m in WAP_METRICS] for s in WAP_STRATS]
        parts.append(
            f"### 14.{len(parts) - 1} {name} · `{cid}`\n\n"
            + _table(["Chiến lược"] + WAP_METRICS, rows)
        )
    return "\n\n".join(parts)


# ---- 15. err_now ----------------------------------------------------------------------------------------------------
NOW_STRATS = [
    "nothing",
    "alert_only",
    "cb_single",
    "wap_table",
    "cb_branch",
    "pin_only",
    MAIN,
    "gate_policy",
]
NOW_METRICS = [
    "err_mean",
    "err_now_mean",
    "err_now_max",
    "staleness_mean",
    "wrong_unlabeled",
    "stale_unlabeled",
    "bad_unlabeled_or_stale",
]


def sec_err_now(d: Data) -> str:
    parts = [
        "## 15. Chỉ số kết hợp độ cũ và sai số (M14)",
        "Kiểm mã (`bench/replay.py::_metrics`): err_mean lấy `deviation(hiển thị, truth[B])` với B là **lô hiện "
        "tại**, không phải lô dữ liệu đang hiện (`read_batch`). Vì vậy err_mean đã phạt số cũ, và err_now_mean "
        "(định nghĩa trong đề bài M14: so với đáp án ở lô hiện tại, cùng tập báo cáo) trùng err_mean. Chênh lớn "
        f"nhất giữa hai chỉ số qua mọi cấu hình, chiến lược, tổ hợp tham số: {_g(err_now_gap(d))}. "
        "bad_unlabeled_or_stale đếm cặp (r, B) hiện số lệch đáp án hiện tại quá tau mà **không có nhãn hoặc đang "
        "cũ** (B − read_batch > 0): số cũ có nhãn vẫn bị tính, số đã làm sạch có nhãn và mới thì không.",
    ]
    for i, (cid, name) in enumerate(DRIFTS, 1):
        rows = [[_vi(s)] + [_cell(d, cid, m, s) for m in NOW_METRICS] for s in NOW_STRATS]
        parts.append(
            f"### 15.{i} {name} · `{cid}`\n\n" + _table(["Chiến lược"] + NOW_METRICS, rows)
        )
    return "\n\n".join(parts)


# ---- 16. Chỗ cổng thua ----------------------------------------------------------------------------------------------
LOSS_METRICS = [
    "err_mean",
    "err_max",
    "wrong_releases",
    "wrong_unlabeled",
    "bad_unlabeled_or_stale",
    "unnecessary_holds",
]


def sec_losses(d: Data, ho: Data) -> str:
    rows = []
    for c in [*variants(), *m14_variants()]:
        for other in ("cb_branch", "wap_table", "gate_drop"):
            for m in LOSS_METRICS:
                v, t, _ = _pair_txt(d, c.id, m, MAIN, other, dec=4)
                if v == "cao hơn":
                    rows.append([f"`{c.id}`", "seed 0–19", "gate_revert_event", other, m, t])
    for cid in HOLDOUT_CONFIGS:
        for other in (MAIN, "gate_drop", "cb_branch"):
            for m in LOSS_METRICS:
                v, t, _ = _pair_txt(ho, cid, m, "gate_policy", other, dec=4)
                if v == "cao hơn":
                    rows.append([f"`{cid}`", "seed 20–39", "gate_policy", other, m, t])
    return (
        "## 16. Chỗ cổng thua (M14)\n\n"
        "Mọi (cấu hình, đối chứng, chỉ số) mà cổng **cao hơn** đối chứng (chỉ số càng thấp càng tốt) với KTC 95% "
        "của hiệu theo cặp seed không chứa 0, tham số replay mặc định. Cổng chính gate_revert_event so với "
        "cb_branch, wap_table, gate_drop trên seed 0–19; gate_policy so với gate_revert_event, gate_drop, "
        "cb_branch trên tập giữ lại. Bảng sinh tự động, không lọc tay.\n\n"
        + _table(
            ["Cấu hình", "Tập seed", "Cổng", "Đối chứng", "Chỉ số", "Cổng so với đối chứng"],
            rows or [["—"] * 6],
        )
    )


def limits_items() -> list[str]:
    return [
        '(M14) Khoảng [min, max] là **khoảng độ nhạy** theo giả định §18 "mỗi sự cố có một cách hiểu chung cho mọi '
        'dòng". Chỉ báo cáo được phân loại "bảo đảm" (§21.4) mới bao trọn đáp án khi nghĩa hỗn hợp; chứng minh cần '
        "giả định A5 (giá trị được cộng không âm). Mục 13 đo coverage khi giả định §18 sai.",
        "(M14) `gate_policy` dùng một chính sách cố định rút ra từ seed 0–19 của chính benchmark này; tập giữ lại "
        "20–39 cùng bộ sinh dữ liệu, nên chỉ chống tự khớp theo seed, không chống tự khớp theo kịch bản.",
        "(M14) `wap_table` là mô phỏng từ log (giữ kết quả lần làm mới trước), không chạy nhánh Iceberg thật.",
    ]
