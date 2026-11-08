"""Biểu đồ (SPEC §13) → runs/figures/*.png và *.pdf.

Đọc runs/<config_id>/metrics_summary.csv (trung bình qua seed) và trace.parquet (từng lô, một seed). Tham số
replay mặc định: tau = 0, refresh_every = 1, batch_fp = batch_fn = 0, hyp_set = default, max_hold = None (-1).
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

DEFAULT = {
    "tau": 0.0,
    "refresh_every": 1,
    "batch_fp": 0.0,
    "batch_fn": 0.0,
    "hyp_set": "default",
    "max_hold": -1,
}
COLORS = {
    "nothing": "#9e9e9e",
    "alert_only": "#bdbdbd",
    "cb_single": "#8d6e63",
    "cb_branch": "#e65100",
    "pin_only": "#6a1b9a",
    "gate_drop": "#1565c0",
    "gate_revert": "#81c784",
    "gate_revert_event": "#1b5e20",
    "lin_clean": "#00838f",
    "hyp_pin": "#ad1457",
}
MAIN = "gate_revert_event"
DRIFTS = [
    ("base_new_value", "new_value"),
    ("base_unit", "unit"),
    ("new_value__type_null_spike", "null_spike"),
]


def load_summary(runs: Path, cfg_id: str) -> pd.DataFrame | None:
    p = Path(runs) / cfg_id / "metrics_summary.csv"
    return pd.read_csv(p) if p.exists() else None


def pick(df: pd.DataFrame, metric: str, strategy: str, **over) -> tuple[float, float]:
    """(mean, ci95) của một chỉ số ở tham số mặc định (ghi đè được)."""
    if df is None:
        return float("nan"), float("nan")
    p = {**DEFAULT, **over}
    m = df[(df.metric == metric) & (df.strategy == strategy)]
    for k, v in p.items():
        if k in m.columns:
            m = m[m[k] == v]
    if m.empty:
        return float("nan"), float("nan")
    r = m.iloc[0]
    return float(r["mean"]), float(r["ci95"])


def pick_run(df: pd.DataFrame, metric: str) -> tuple[float, float]:
    if df is None:
        return float("nan"), float("nan")
    m = df[(df.metric == metric) & (df.strategy == "_run")]
    if m.empty:
        return float("nan"), float("nan")
    return float(m.iloc[0]["mean"]), float(m.iloc[0]["ci95"])


def _save(fig, out: Path, name: str) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for ext in ("png", "pdf"):
        p = out / f"{name}.{ext}"
        fig.savefig(p, dpi=150, bbox_inches="tight")
        paths.append(p)
    plt.close(fig)
    return paths


def _errbar(ax, xs, ms, cs, strat, label=None):
    ax.errorbar(
        xs,
        ms,
        yerr=[0 if c != c else c for c in cs],
        marker="o",
        capsize=3,
        color=COLORS.get(strat),
        label=label or strat,
    )


def plot_ch1(runs: Path, out: Path) -> list[Path]:
    fig, axes = plt.subplots(1, 3, figsize=(13, 3.6), sharey=False)
    taus = [0.0, 0.01, 0.05]
    for ax, (cid, name) in zip(axes, DRIFTS, strict=True):
        df = load_summary(runs, cid)
        for s in ("cb_branch", "gate_revert", MAIN):
            v = [pick(df, "unnecessary_holds", s, tau=t) for t in taus]
            _errbar(ax, taus, [a for a, _ in v], [b for _, b in v], s)
        ax.set_title(f"CH1 · {name}")
        ax.set_xlabel("tau")
        ax.set_ylabel("unnecessary_holds (cặp báo cáo-lô)")
        ax.legend(fontsize=8)
    return _save(fig, out, "ch1_unnecessary_holds_theo_tau")


def plot_ch2a(runs: Path, out: Path) -> list[Path]:
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.6))
    durs = [1, 5, 20]
    for ax, base in zip(axes, ("new_value", "unit"), strict=True):
        ids = {1: f"{base}__duration_1", 5: f"base_{base}", 20: f"{base}__duration_20"}
        for s in ("cb_branch", "pin_only", "gate_drop", "gate_revert", MAIN):
            v = [pick(load_summary(runs, ids[d]), "err_mean", s) for d in durs]
            _errbar(ax, durs, [a for a, _ in v], [b for _, b in v], s)
        ax.set_title(f"CH2a · {base}")
        ax.set_xlabel("drift.duration (lô)")
        ax.set_ylabel("err_mean")
        ax.legend(fontsize=8)
    return _save(fig, out, "ch2a_err_mean_theo_duration")


def plot_ch2a_fix(runs: Path, out: Path) -> list[Path]:
    """v2: err_mean theo fix_after (đội nguồn sửa sau bao nhiêu lô); 'null' (không sửa) vẽ ở x = 40."""
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.6))
    levels = [(2, "fix_after_2"), (5, None), (20, "fix_after_20"), (40, "fix_after_null")]
    for ax, base in zip(axes, ("new_value", "unit"), strict=True):
        ids = {x: (f"{base}__{n}" if n else f"base_{base}") for x, n in levels}
        xs = [x for x, _ in levels]
        for s in ("cb_branch", "pin_only", "gate_drop", "gate_revert", MAIN):
            v = [pick(load_summary(runs, ids[x]), "err_mean", s) for x in xs]
            _errbar(ax, xs, [a for a, _ in v], [b for _, b in v], s)
        ax.set_xticks(xs, ["2", "5", "20", "không sửa"])
        ax.set_title(f"CH2a' · {base}")
        ax.set_xlabel("drift.fix_after (lô)")
        ax.set_ylabel("err_mean")
        ax.legend(fontsize=8)
    return _save(fig, out, "ch2a_err_mean_theo_fix_after")


def plot_ch2b(runs: Path, out: Path) -> list[Path]:
    paths = []
    for base in ("base_new_value", "base_unit"):
        p = Path(runs) / base / "seed=0" / "trace.parquet"
        if not p.exists():
            continue
        tr = pd.read_parquet(p)
        inc = pd.read_parquet(Path(runs) / base / "seed=0" / "incidents.parquet")
        opened = inc[inc.end_batch.isna()].batch
        fig, axes = plt.subplots(1, 2, figsize=(12, 3.6))
        for ax, rid in zip(axes, ("rev_total", "return_rate"), strict=True):
            if len(opened):
                ax.axvspan(opened.min(), opened.max(), color="#fff3e0", label="sự cố mở")
            for s in ("nothing", "cb_branch", "pin_only", "gate_drop", "gate_revert", MAIN):
                t = tr[(tr.strategy == s) & (tr.report_id == rid)].sort_values("batch")
                ax.plot(t.batch, t.err, color=COLORS[s], label=s, lw=1.2)
            ax.set_title(f"CH2b · {base} · {rid} (seed 0)")
            ax.set_xlabel("lô")
            ax.set_ylabel("deviation(displayed, truth)")
            ax.set_yscale("symlog", linthresh=1e-4)
            ax.legend(fontsize=7)
        paths += _save(fig, out, f"ch2b_sai_so_theo_lo_{base}")
    return paths


def plot_ch2c(runs: Path, out: Path) -> list[Path]:
    fig, ax = plt.subplots(figsize=(5.5, 3.6))
    for base, col in (("new_value", "#1565c0"), ("unit", "#2e7d32")):
        # v2 (C3): new_value không có mức update_frac = 0 (drift chỉ đi qua UPDATE).
        ids = {0.3: f"base_{base}", 0.7: f"{base}__update_frac_0.7"}
        if base == "unit":
            ids = {0.0: "unit__update_frac_0", **ids}
        ufs = sorted(ids)
        for strat, ls in (("gate_revert", "--"), (MAIN, "-")):
            ys = []
            for u in ufs:
                df = load_summary(runs, ids[u])
                ys.append(pick(df, "err_mean", "gate_drop")[0] - pick(df, "err_mean", strat)[0])
            ax.plot(ufs, ys, ls, marker="o", color=col, label=f"{base}: drop − {strat}")
    ax.axhline(0, color="#999", lw=0.8)
    ax.set_title("CH2c · err_mean(gate_drop) − err_mean(hoàn tác)")
    ax.set_xlabel("stream.update_frac")
    ax.legend(fontsize=8)
    return _save(fig, out, "ch2c_drop_tru_revert_theo_update_frac")


def plot_ch3(runs: Path, out: Path) -> list[Path]:
    fig, axes = plt.subplots(2, 2, figsize=(11, 7))
    levels = [1.0, 0.9, 0.7, 0.5]
    for col, base in enumerate(("new_value", "unit")):
        for axis in ("precision", "recall"):
            ids = {lv: (f"base_{base}" if lv == 1.0 else f"{base}__{axis}_{lv:g}") for lv in levels}
            for row, metric in enumerate(("err_mean", "wrong_releases")):
                ax = axes[row][col]
                for s in ("cb_branch", MAIN):
                    v = [pick(load_summary(runs, ids[lv]), metric, s) for lv in levels]
                    ls = "-" if axis == "precision" else "--"
                    ax.plot(
                        levels,
                        [a for a, _ in v],
                        ls,
                        marker="o",
                        color=COLORS[s],
                        label=f"{s} · theo {axis}",
                    )
                if metric == "wrong_releases" and axis == "precision":
                    v = [
                        pick(load_summary(runs, ids[lv]), metric, MAIN, hyp_set="no_truth")
                        for lv in levels
                    ]
                    ax.plot(
                        levels,
                        [a for a, _ in v],
                        ":",
                        marker="s",
                        color="#c62828",
                        label=f"{MAIN} · no_truth",
                    )
                ax.set_title(f"CH3 · {base} · {metric}")
                ax.set_xlabel("event_precision (—) / event_recall (--)")
                ax.invert_xaxis()
                ax.legend(fontsize=7)
    return _save(fig, out, "ch3_theo_precision_recall")


def plot_cost(runs: Path, out: Path) -> list[Path]:
    phases = ["gen", "apply", "detect", "run_full", "run_views", "run_hyp"]
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.6))
    labels = [name for _, name in DRIFTS]
    bottom = [0.0] * len(DRIFTS)
    for ph in phases:
        vals = [
            pick_run(load_summary(runs, cid), f"cost_ms_per_batch_{ph}")[0] for cid, _ in DRIFTS
        ]
        vals = [0 if v != v else v for v in vals]
        axes[0].bar(labels, vals, bottom=bottom, label=ph)
        bottom = [a + b for a, b in zip(bottom, vals, strict=True)]
    axes[0].set_ylabel("ms / lô")
    axes[0].set_title("Chi phí theo phase (cấu hình gốc, không cache)")
    axes[0].legend(fontsize=7)
    sr = [pick_run(load_summary(runs, cid), "storage_ratio")[0] for cid, _ in DRIFTS]
    axes[1].bar(labels, [0 if v != v else v for v in sr], color="#455a64")
    axes[1].set_title("storage_ratio (byte log / byte cur)")
    return _save(fig, out, "chi_phi_va_luu_tru")


# Đường Pareto theo tau: mỗi kiểu drift một màu (thứ tự cố định) và một dấu điểm, để không dựa vào màu đơn thuần.
PARETO_STYLE = {
    "new_value": ("#2a78d6", "o"),
    "unit": ("#eb6834", "s"),
    "null_spike": ("#1baf7a", "^"),
}


def pareto_points(runs: Path) -> dict[str, list[tuple[float, float, float, float]]]:
    """{kiểu drift: [(tau, unnecessary_holds, err_mean_fixed, err_mean_scalar_fixed)]} của gate_revert_event ở các
    mức TAUS_PARETO, tham số khác mặc định. Sai số tính trên tập báo cáo cố định (bị ảnh hưởng thật ở tau = 0)."""
    from cg.bench.replay import TAUS_PARETO

    out = {}
    for cid, name in DRIFTS:
        df = load_summary(runs, cid)
        out[name] = [
            (
                t,
                pick(df, "unnecessary_holds", MAIN, tau=t)[0],
                pick(df, "err_mean_fixed", MAIN, tau=t)[0],
                pick(df, "err_mean_scalar_fixed", MAIN, tau=t)[0],
            )
            for t in TAUS_PARETO
        ]
    return out


def _tau_groups(p, k: int) -> list[tuple[float, float, float, float]]:
    """Gộp các mức tau liên tiếp cho điểm gần như trùng nhau (x lệch < 0.05, y lệch < 3%) thành một nhãn."""
    out: list[list[float]] = []
    for t, uh, *v in p:
        y = v[k - 2]
        if out and abs(uh - out[-1][2]) < 0.05 and abs(y - out[-1][3]) <= 0.03 * max(abs(y), 1e-12):
            out[-1][1] = t
        else:
            out.append([t, t, uh, y])
    return [tuple(g) for g in out]


def plot_pareto_tau(runs: Path, out: Path) -> list[Path]:
    """Đánh đổi giữ không cần thiết / sai số (tập báo cáo cố định) của gate_revert_event khi tăng tau. cb_branch
    không dùng tau nên là một điểm (tau = 0)."""
    pts = pareto_points(runs)
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.4))
    for ax, (k, metric) in zip(
        axes, ((2, "err_mean_fixed"), (3, "err_mean_scalar_fixed")), strict=True
    ):
        for cid, name in DRIFTS:
            col, mk = PARETO_STYLE[name]
            p = [x for x in pts[name] if x[1] == x[1] and x[k] == x[k]]
            if p:
                ax.plot(
                    [x[1] for x in p],
                    [x[k] for x in p],
                    "-",
                    marker=mk,
                    ms=7,
                    lw=2,
                    color=col,
                    label=f"{MAIN} · {name}",
                )
                for j, (t0, t1, uh, y) in enumerate(_tau_groups(p, k)):
                    lab = f"τ={t0:g}" if t0 == t1 else f"τ={t0:g}–{t1:g}"
                    ax.annotate(
                        lab,
                        (uh, y),
                        textcoords="offset points",
                        xytext=(6, 5 if j % 2 == 0 else -11),
                        fontsize=7,
                        color="#333333",
                    )
            df = load_summary(runs, cid)
            cx, cy = pick(df, "unnecessary_holds", "cb_branch")[0], pick(df, metric, "cb_branch")[0]
            if cx == cx and cy == cy:
                ax.plot(
                    [cx],
                    [cy],
                    marker="X",
                    ms=10,
                    ls="none",
                    color=col,
                    markeredgecolor="#222222",
                    label=f"cb_branch · {name}",
                )
        ax.set_xlabel("unnecessary_holds (cặp báo cáo-lô mỗi lần chạy)")
        ax.set_ylabel(metric)
        ax.set_yscale("symlog", linthresh=1e-4)
        ax.grid(alpha=0.25, lw=0.6)
        ax.set_title(f"Pareto theo tau · {metric}")
        ax.legend(fontsize=7)
    return _save(fig, out, "pareto_tau")


def plot_all(runs: Path) -> list[Path]:
    out = Path(runs) / "figures"
    paths: list[Path] = []
    for fn in (
        plot_ch1,
        plot_ch2a,
        plot_ch2a_fix,
        plot_ch2b,
        plot_ch2c,
        plot_ch3,
        plot_cost,
        plot_pareto_tau,
    ):
        paths += fn(Path(runs), out)
    return paths
