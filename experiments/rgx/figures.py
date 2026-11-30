"""Vẽ hình CHỈ từ `results/tables/*.csv` (PNG 300 dpi, chữ tiếng Việt, số thập phân dùng dấu phẩy).

Màu theo thực thể, cố định ở mọi hình (bảng màu đã kiểm an toàn mù màu; kèm kiểu nét/ký hiệu làm mã phụ).
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

from rgx.scenario import TEN_LOI  # noqa: E402


def doc_csv(path):
    """Đọc CSV, không coi chuỗi "null" (tên dạng lỗi NULL) là ô trống."""
    return pd.read_csv(path, keep_default_na=False, na_values=["", "nan", "NaN"])


LOAI = ["new_value", "unit", "null"]
METHODS = ["warn", "drop", "wap", "rg", "oracle_pick"]
COLOR = {
    "warn": "#2a78d6",
    "drop": "#eb6834",
    "wap": "#1baa75",
    "rg": "#4a3aa7",
    "oracle_pick": "#e87ba4",
}
NAME = {
    "warn": "Cảnh báo",
    "drop": "Loại bỏ bản ghi lỗi",
    "wap": "Ngắt lan truyền",
    "rg": "ReadGuard",
    "oracle_pick": "Oracle chọn chế độ",
}
MARK = {"warn": "o", "drop": "s", "wap": "^", "rg": "D", "oracle_pick": "v"}
INK, MUTED, GRID = "#191919", "#666666", "#e3e3e3"


def vn(x, nd=None) -> str:
    s = f"{x:.{nd}f}" if nd is not None else f"{x:g}"
    return s.replace(".", ",")


COMMA = FuncFormatter(lambda x, _: vn(round(x, 6)))


def style(ax, ylabel=None, xlabel=None, title=None):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#b0b0b0")
    ax.tick_params(colors=MUTED, labelsize=8)
    ax.grid(axis="y", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.yaxis.set_major_formatter(COMMA)
    if ylabel:
        ax.set_ylabel(ylabel, color=INK, fontsize=8.5)
    if xlabel:
        ax.set_xlabel(xlabel, color=INK, fontsize=8.5)
    if title:
        ax.set_title(title, color=INK, fontsize=9.5)


def save(fig, figs: Path, name: str):
    figs.mkdir(parents=True, exist_ok=True)
    fig.savefig(figs / f"{name}.png", dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def fig_e1(t: Path, figs: Path):
    d = doc_csv(t / "E1_theo_nhom.csv")
    rows = [
        ("wrong", "Tỷ lệ cặp sai quá 1% (%)", 100),
        ("stale", "Độ cũ trung bình (lô)", 1),
        ("fi", "Tỷ lệ can thiệp nhầm (%)", 100),
    ]
    fig, axes = plt.subplots(3, 3, figsize=(10.5, 7.8), sharey="row")
    w = 0.16
    for i, (key, label, scale) in enumerate(rows):
        for j, loai in enumerate(LOAI):
            ax = axes[i, j]
            for k, m in enumerate(METHODS):
                x = d[(d.loai == loai) & (d.method == m)].set_index("nhom").reindex(list("abc"))
                pos = np.arange(3) + (k - 2) * (w + 0.015)
                y = scale * x[key].to_numpy()
                err = [y - scale * x[key + "_lo"].to_numpy(), scale * x[key + "_hi"].to_numpy() - y]
                ax.bar(pos, np.nan_to_num(y), w, color=COLOR[m], label=NAME[m])
                ax.errorbar(pos, y, yerr=err, fmt="none", ecolor="#444444", elinewidth=0.7)
            ax.set_xticks(range(3), ["Nhóm (a)", "Nhóm (b)", "Nhóm (c)"])
            style(ax, ylabel=label if j == 0 else None, title=TEN_LOI[loai] if i == 0 else None)
    fig.legend(
        *axes[0, 0].get_legend_handles_labels(),
        loc="lower center",
        ncol=5,
        frameon=False,
        fontsize=8.5,
        bbox_to_anchor=(0.5, -0.025),
    )
    fig.tight_layout()
    save(fig, figs, "hinh_E1_theo_nhom")


def fig_e3(t: Path, figs: Path):
    d = doc_csv(t / "E3_tau.csv")
    fig, axes = plt.subplots(1, 3, figsize=(10.5, 3.4))
    for ax, loai in zip(axes, LOAI, strict=True):
        x = d[(d._loai == loai) & d._tau.notna()].sort_values("_tau")
        ax.plot(
            x.stale,
            100 * x.err_mean,
            "-",
            color=COLOR["rg"],
            linewidth=2,
            marker="D",
            markersize=5,
            label="ReadGuard, τ từ 0 đến 5%",
        )
        marks_at = [
            (m, x_m, y_m)
            for m, x_m, y_m in (
                (m, *d[(d._loai == loai) & (d.method == m)][["stale", "err_mean"]].iloc[0])
                for m in ("warn", "wap", "oracle_pick")
            )
        ]
        sx_span = max([x.stale.max(), *[v for _, v, _ in marks_at]]) or 1.0
        sy_span = 100 * max([x.err_mean.max(), *[v for _, _, v in marks_at]]) or 1.0
        # nhiều mức τ trùng hoặc sát nhau: gộp thành một nhãn
        groups: list = []
        for _, r in x.iterrows():
            px, py = float(r["stale"]), 100 * float(r["err_mean"])
            lab = vn(100 * float(r["_tau"])) + "%"
            for g in groups:
                if abs(g[0] - px) < 0.12 * sx_span and abs(g[1] - py) < 0.08 * sy_span:
                    g[2].append(lab)
                    break
            else:
                groups.append([px, py, [lab]])
        for i, (px, py, labs) in enumerate(groups):
            ax.annotate(
                "τ = " + "; ".join(labs),
                (px, py),
                fontsize=6.5,
                color=MUTED,
                textcoords="offset points",
                xytext=(4, 7 if i % 2 == 0 else -13),
            )
        for m in ("warn", "wap", "oracle_pick"):
            y = d[(d._loai == loai) & (d.method == m)].iloc[0]
            ax.scatter(
                y.stale,
                100 * y.err_mean,
                color=COLOR[m],
                marker=MARK[m],
                s=48,
                label=NAME[m],
                zorder=3,
                edgecolor="white",
                linewidth=0.8,
            )
        style(
            ax,
            ylabel="Sai số trung bình (%)" if loai == LOAI[0] else None,
            xlabel="Độ cũ trung bình (lô)",
            title=TEN_LOI[loai],
        )
        ax.xaxis.set_major_formatter(COMMA)
        ax.margins(0.15)
    fig.legend(
        *axes[0].get_legend_handles_labels(),
        loc="lower center",
        ncol=4,
        frameon=False,
        fontsize=8.5,
        bbox_to_anchor=(0.5, -0.09),
    )
    fig.tight_layout()
    save(fig, figs, "hinh_E3_danh_doi_tau")


def fig_e4(t: Path, figs: Path):
    if not (t / "E4_chi_phi.csv").exists():
        return
    d = doc_csv(t / "E4_chi_phi.csv")
    sfs = sorted(d.sf.unique())
    fig, axes = plt.subplots(1, len(sfs), figsize=(3.5 * len(sfs), 3.3), squeeze=False, sharey=True)
    for ax, sf in zip(axes[0], sfs, strict=True):
        x = d[d.sf == sf].sort_values("n_reports")
        for col, label, color, mk in (
            ("step2_med", "Bước 2 (quyết định)", COLOR["rg"], "D"),
            ("base_med", "Chạy báo cáo gốc", COLOR["warn"], "o"),
            ("step1_med", "Bước 1 (tiếp nhận lô)", COLOR["drop"], "s"),
        ):
            ax.plot(
                x.n_reports, x[col], marker=mk, color=color, linewidth=2, markersize=5, label=label
            )
        ax.set_yscale("log")
        ax.set_xticks(x.n_reports)
        style(
            ax,
            ylabel="Giây mỗi lô (trung vị, thang log)" if sf == sfs[0] else None,
            xlabel="Số báo cáo",
            title=f"SF {vn(sf)}",
        )
    fig.legend(
        *axes[0, 0].get_legend_handles_labels(),
        loc="lower center",
        ncol=3,
        frameon=False,
        fontsize=8.5,
        bbox_to_anchor=(0.5, -0.09),
    )
    fig.tight_layout()
    save(fig, figs, "hinh_E4_chi_phi")


def fig_e5(t: Path, figs: Path):
    d = doc_csv(t / "E5_bo_phat_hien.csv")
    d = d[d.detector == "oracle"]
    lim = max(0.01, float(np.abs(d["diff"]).max())) * 100
    cmap = LinearSegmentedColormap.from_list("div", ["#2a78d6", "#f0efec", "#e34948"])
    norm = TwoSlopeNorm(vcenter=0, vmin=-lim, vmax=lim)
    fig, axes = plt.subplots(1, 2, figsize=(8.4, 3.4), layout="constrained")
    for ax, loai in zip(axes, ("unit", "new_value"), strict=True):
        x = d[d.loai == loai].pivot(index="recall", columns="precision", values="diff")
        x = x.sort_index(ascending=False)[sorted(x.columns, reverse=True)] * 100
        im = ax.imshow(x.to_numpy(), cmap=cmap, norm=norm, aspect="auto")
        for i in range(x.shape[0]):
            for j in range(x.shape[1]):
                v = x.iat[i, j]
                ax.text(
                    j,
                    i,
                    vn(v, 2),
                    ha="center",
                    va="center",
                    fontsize=8,
                    color="white" if abs(v) > 0.65 * lim else INK,
                )
        ax.set_xticks(range(x.shape[1]), [vn(c) for c in x.columns])
        ax.set_yticks(range(x.shape[0]), [vn(i) for i in x.index])
        ax.set_xlabel("Precision", fontsize=8.5)
        ax.set_ylabel("Recall", fontsize=8.5)
        ax.set_title(TEN_LOI[loai], fontsize=9.5)
        ax.tick_params(labelsize=8, length=0)
    cb = fig.colorbar(im, ax=axes, shrink=0.9)
    cb.set_label(
        "Sai số TB: ReadGuard − Ngắt lan truyền\n(điểm %; âm: ReadGuard tốt hơn)", fontsize=8
    )
    cb.ax.tick_params(labelsize=7.5)
    cb.ax.yaxis.set_major_formatter(COMMA)
    save(fig, figs, "hinh_E5_bo_phat_hien")


def fig_e6(t: Path, figs: Path):
    d = doc_csv(t / "E6_bien_the_clean.csv")
    d = d[(d.loai == "unit") & d.k.isin([2, 10, 1000])]
    series = [
        ("full", "Không làm gì", COLOR["warn"]),
        ("revert_event", "Hoàn tác theo sự kiện", COLOR["rg"]),
        ("drop", "Loại dòng", COLOR["drop"]),
        ("cell", "Hoàn tác theo ô", COLOR["wap"]),
    ]
    fig, axes = plt.subplots(1, 3, figsize=(10.5, 3.3))
    for ax, k in zip(axes, [2, 10, 1000], strict=True):
        x = d[d.k == k].sort_values("q")
        for i, (key, label, color) in enumerate(series):
            pos = np.arange(len(x)) + (i - 1.5) * 0.2
            y = 100 * x[f"err_{key}"].to_numpy()
            ax.bar(pos, y, 0.18, color=color, label=label)
            ax.errorbar(
                pos,
                y,
                yerr=[y - 100 * x[f"err_{key}_lo"], 100 * x[f"err_{key}_hi"] - y],
                fmt="none",
                ecolor="#444444",
                elinewidth=0.7,
            )
        ax.set_xticks(range(len(x)), [f"q = {vn(q)}" for q in x.q])
        style(
            ax,
            ylabel="δ trung bình trên cặp bị ảnh hưởng (%)" if k == 2 else None,
            title=f"k = {k}",
        )
    fig.legend(
        *axes[0].get_legend_handles_labels(),
        loc="lower center",
        ncol=4,
        frameon=False,
        fontsize=8.5,
        bbox_to_anchor=(0.5, -0.08),
    )
    fig.tight_layout()
    save(fig, figs, "hinh_E6_bien_the_clean")


def fig_e7(t: Path, figs: Path):
    if not (t / "E7_thoi_gian.csv").exists():
        return
    d = doc_csv(t / "E7_thoi_gian.csv")
    d = d[d.loai == "unit"]
    fig, axes = plt.subplots(2, 4, figsize=(11, 5.6), sharex=True, sharey="row")
    for j, D in enumerate([1, 3, 5, 8]):
        for i, (key, label, scale) in enumerate(
            (("stale", "Độ cũ trung bình (lô)", 1), ("err_mean", "Sai số trung bình (%)", 100))
        ):
            ax = axes[i, j]
            for m in ("warn", "drop", "wap", "rg"):
                for fm, ls in (("backfill", "-"), ("new_only", "--")):
                    x = d[(d.D == D) & (d.fix_mode == fm)].sort_values("W")
                    label_ = NAME[m] + (
                        ", sửa cả dữ liệu cũ" if fm == "backfill" else ", chỉ sửa dữ liệu mới"
                    )
                    ax.plot(
                        x.W,
                        scale * x[f"{m}_{key}"],
                        ls,
                        color=COLOR[m],
                        marker=MARK[m],
                        markersize=4,
                        linewidth=1.8,
                        label=label_,
                    )
            ax.set_xticks([3, 5, 8, 12])
            style(
                ax,
                ylabel=label if j == 0 else None,
                xlabel="W (lô)" if i == 1 else None,
                title=f"D = {D}" if i == 0 else None,
            )
    fig.legend(
        *axes[0, 0].get_legend_handles_labels(),
        loc="lower center",
        ncol=4,
        frameon=False,
        fontsize=8,
        bbox_to_anchor=(0.5, -0.07),
    )
    fig.tight_layout()
    save(fig, figs, "hinh_E7_thoi_gian")


def fig_e8(t: Path, figs: Path):
    d = doc_csv(t / "E8_ti_le_loi.csv")
    fig, axes = plt.subplots(1, 3, figsize=(10.5, 3.2), sharey=True)
    for ax, loai in zip(axes, LOAI, strict=True):
        x = d[d.loai == loai].sort_values("p")
        for m in ("warn", "drop", "wap", "rg"):
            ax.plot(
                range(len(x)),
                100 * x[f"{m}_wrong_rate"],
                color=COLOR[m],
                marker=MARK[m],
                linewidth=2,
                markersize=5,
                label=NAME[m],
            )
        ax.set_xticks(range(len(x)), [f"{vn(100 * p)}%" for p in x.p])
        style(
            ax,
            ylabel="Tỷ lệ cặp sai quá 1% (%)" if loai == LOAI[0] else None,
            xlabel="Tỷ lệ lỗi p",
            title=TEN_LOI[loai],
        )
    fig.legend(
        *axes[0].get_legend_handles_labels(),
        loc="lower center",
        ncol=4,
        frameon=False,
        fontsize=8.5,
        bbox_to_anchor=(0.5, -0.08),
    )
    fig.tight_layout()
    save(fig, figs, "hinh_E8_ti_le_loi")


def build(results: Path, figs: Path, sf: float):
    t = Path(results) / "tables"
    for fn in (fig_e1, fig_e3, fig_e4, fig_e5, fig_e6, fig_e7, fig_e8):
        fn(t, Path(figs))
        print("hình:", fn.__name__, flush=True)
