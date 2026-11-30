"""Hình D: sai số trung bình và độ cũ theo hệ số k (trục x log), vẽ CHỈ từ `results_v3/tables/D*.csv`."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import FuncFormatter, NullFormatter  # noqa: E402
from rgx.figures import COLOR, COMMA, INK, MUTED, style, vn  # noqa: E402

from rgx3 import scen3, tables3  # noqa: E402

# nhãn → (màu, ký hiệu, kiểu nét, cỡ ký hiệu): đường trùng nhau vẫn phân biệt được nhờ cỡ và kiểu nét.
KIEU = {
    "Cảnh báo": (COLOR["warn"], "o", "-", 6),
    "Loại bỏ bản ghi lỗi": (COLOR["drop"], "s", "-", 6),
    "Ngắt lan truyền": (COLOR["wap"], "^", "-", 7),
    "ReadGuard v2": (COLOR["rg"], "D", "-", 8),
    "ReadGuard v2+B": (COLOR["oracle_pick"], "P", "--", 8),
    "ReadGuard v3 (A+B)": (INK, "x", ":", 7),
}


def one(results: Path, table: str, out: Path, title: str) -> None:
    df = pd.read_csv(Path(results) / "tables" / f"{table}.csv")
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.3))
    for ax, key, ylabel, scale in (
        (axes[0], "err_mean", "Sai số trung bình (%)", 100.0),
        (axes[1], "stale", "Độ cũ (lô)", 1.0),
    ):
        for name, _flag, _method in tables3.LAN:
            color, marker, line, size = KIEU[name]
            x = df[df["Phương pháp"] == name].sort_values("k")
            ax.plot(
                x.k,
                x[key] * scale,
                color=color,
                marker=marker,
                ls=line,
                ms=size,
                lw=1.6,
                label=name,
                mfc="none" if name == "ReadGuard v2+B" else color,
            )
            ax.fill_between(
                x.k, x[key + "_lo"] * scale, x[key + "_hi"] * scale, color=color, alpha=0.08, lw=0
            )
        ax.set_xscale("log")
        ax.set_xticks(scen3.D_K)
        ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: vn(v)))
        ax.xaxis.set_minor_formatter(NullFormatter())
        ax.yaxis.set_major_formatter(COMMA)
        style(ax, ylabel=ylabel, xlabel="Hệ số nhân đơn giá k (thang log)")
        ax.set_ylim(bottom=0)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=3, frameon=False)
    fig.suptitle(title, color=INK, fontsize=11)
    fig.text(0.99, 0.005, "Dải mờ: KTC 95% (30 seed)", ha="right", color=MUTED, fontsize=8)
    fig.text(
        0.01,
        0.005,
        "Cách không có đường riêng ở ô độ cũ trùng với đường khác (ví dụ cùng bằng 0).",
        ha="left",
        color=MUTED,
        fontsize=8,
    )
    fig.tight_layout(rect=(0, 0.13, 1, 0.95))
    fig.savefig(out, dpi=300)
    plt.close(fig)


def build(results: Path, figs: Path) -> None:
    figs = Path(figs)
    figs.mkdir(exist_ok=True)
    one(results, "D", figs / "hinh_D_theo_k.png", "Đổi đơn vị theo độ lớn lỗi (oracle)")
    one(
        results,
        "D_bo_luat",
        figs / "hinh_D_theo_k_bo_luat.png",
        "Đổi đơn vị theo độ lớn lỗi (bộ luật)",
    )
