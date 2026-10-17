"""Chay thi nghiem dong thoi gian (13.2): cau hinh mac dinh + ba duong cong do nhay, >= 20 seed,
khoang tin cay 95%, so sanh theo cap cung seed, diem giao, bieu do PNG."""

from __future__ import annotations

import csv
import itertools
import random
import time
from dataclasses import replace
from pathlib import Path

from contractgate.bench.timeline import (
    POLICIES,
    POLICY_VI,
    Config,
    Simulator,
    bench_reports,
    mean_ci,
    pick_subset,
    sign_test_p,
)

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "bench" / "results"
TAU = 0.001  # nguong chinh 0,1%

SWEEPS = {
    "ti_le_bao_cao_dung_cot_drift": [0.1, 0.3, 0.5, 0.7, 0.9],
    "thoi_gian_cho_sua_M": [1, 2, 4, 8, 15],
    "ti_le_bao_nham": [0.0, 0.1, 0.2, 0.3, 0.5],
}
SWEEP_VI = {
    "ti_le_bao_cao_dung_cot_drift": "Tỉ lệ báo cáo dùng cột bị drift",
    "thoi_gian_cho_sua_M": "Thời gian chờ sửa M (lô)",
    "ti_le_bao_nham": "Tỉ lệ báo nhầm của bộ phát hiện",
}


def configs_for(sweep: str, value) -> Config:
    base = Config()
    if sweep == "ti_le_bao_cao_dung_cot_drift":
        # Chi su kien doi don vi tren nhom cot tien: "cot bi drift" xac dinh ro cho tham so nay.
        return replace(base, name=f"{sweep}={value}", report_frac=value, kinds=("unit_change",))
    if sweep == "thoi_gian_cho_sua_M":
        return replace(base, name=f"{sweep}={value}", m=int(value))
    return replace(base, name=f"{sweep}={value}", p_fp=float(value))


def run_all(seeds: list[int], log=print) -> list[dict]:
    reports = bench_reports()
    rows: list[dict] = []
    for seed in seeds:
        t0 = time.time()
        sim = Simulator("tpch", Config().n_lots, seed, Config())
        res = sim.run(Config(), reports, measure_latency=True)
        rows += _rows(res, "mac_dinh", None)
        for sweep, values in SWEEPS.items():
            for v in values:
                cfg = configs_for(sweep, v)
                reps = reports
                if cfg.report_frac is not None:
                    rng = random.Random(seed * 1009 + int(v * 100))
                    reps = pick_subset(reports, sim.lab.ds, v, cfg.report_subset, rng)
                rows += _rows(sim.run(cfg, reps, param=v), sweep, v)
        log(f"  seed {seed}: {time.time() - t0:.0f} giây")
    return rows


def _rows(res, sweep: str, param) -> list[dict]:
    out = []
    for p in POLICIES:
        mm = res.metrics[p]
        out.append(
            {
                "seed": res.seed,
                "duong_cong": sweep,
                "tham_so": "" if param is None else param,
                "cach_lam": p,
                "W": mm[f"W@{TAU}"],
                "S": mm[f"S@{TAU}"],
                **{f"W_tau_{t}": mm[f"W@{t}"] for t in (0.0, 0.001, 0.01, 0.05)},
                **{f"S_tau_{t}": mm[f"S@{t}"] for t in (0.0, 0.001, 0.01, 0.05)},
                "co": mm["co"],
                "co_oan": mm["co_oan@0.001"],
                "lech_nhom": mm["lech_nhom"],
                "vi_pham_an_toan": mm["vi_pham_an_toan"],
                "khoi_phuc_tb": round(mm["khoi_phuc_tb"], 3),
                "so_bao_cao": res.n_reports,
                "so_lo": res.n_lots,
                "su_kien_phat_hien": res.detected_events,
                "su_kien": res.events,
                "do_tre_ms": ";".join(f"{x:.2f}" for x in res.latency_ms) if p == "P3" else "",
            }
        )
    return out


# --------------------------------------------------------------------------------------------
# Tong hop
# --------------------------------------------------------------------------------------------

METRICS = ("W", "S", "co", "co_oan", "lech_nhom", "vi_pham_an_toan", "khoi_phuc_tb")


def _get(rows, sweep, param, policy, key):
    return {
        r["seed"]: float(r[key])
        for r in rows
        if r["duong_cong"] == sweep and str(r["tham_so"]) == str(param) and r["cach_lam"] == policy
    }


def summarize(rows: list[dict]) -> list[dict]:
    out = []
    keys = sorted({(r["duong_cong"], str(r["tham_so"])) for r in rows})
    for sweep, param in keys:
        for p in POLICIES:
            row = {"duong_cong": sweep, "tham_so": param, "cach_lam": p}
            for k in METRICS:
                vals = list(_get(rows, sweep, param, p, k).values())
                mu, lo, hi = mean_ci(vals)
                row[f"{k}_tb"], row[f"{k}_ci_duoi"], row[f"{k}_ci_tren"] = (
                    round(mu, 2),
                    round(lo, 2),
                    round(hi, 2),
                )
            row["so_seed"] = len(_get(rows, sweep, param, p, "W"))
            out.append(row)
    return out


def paired(rows: list[dict], sweep="mac_dinh", param="", base="P3") -> list[dict]:
    """So sanh theo cap cung seed: hieu (cach khac - P3) cho W va S."""
    out = []
    for other in POLICIES:
        if other == base:
            continue
        for k in ("W", "S", "lech_nhom"):
            a, b = _get(rows, sweep, param, other, k), _get(rows, sweep, param, base, k)
            diffs = [a[s] - b[s] for s in sorted(a) if s in b]
            mu, lo, hi = mean_ci(diffs)
            out.append(
                {
                    "so_voi": f"{other} - {base}",
                    "chi_so": k,
                    "hieu_tb": round(mu, 2),
                    "ci_duoi": round(lo, 2),
                    "ci_tren": round(hi, 2),
                    "co_y_nghia_95": (lo > 0 or hi < 0),
                    "seed_khac_lon_hon": sum(1 for d in diffs if d > 0),
                    "seed_bang": sum(1 for d in diffs if d == 0),
                    "seed_nho_hon": sum(1 for d in diffs if d < 0),
                    "p_kiem_dinh_dau": round(sign_test_p(diffs), 6),
                    "so_seed": len(diffs),
                }
            )
    return out


def crossings(rows: list[dict]) -> list[dict]:
    """Loi the cua P3 so voi P1 = S(P1) - S(P3) (theo cap). Diem giao: noi loi the bien mat."""
    out = []
    for sweep, values in SWEEPS.items():
        pts = []
        for v in values:
            a, b = _get(rows, sweep, v, "P1", "S"), _get(rows, sweep, v, "P3", "S")
            wa, wb = _get(rows, sweep, v, "P1", "W"), _get(rows, sweep, v, "P3", "W")
            diffs = [(a[s] + wa[s]) - (b[s] + wb[s]) for s in sorted(a) if s in b]
            pts.append((v, *mean_ci(diffs)))
        cross, ci_cross = None, None
        for (v0, m0, _, _), (v1, m1, _, _) in itertools.pairwise(pts):
            if cross is None and m0 > 0 >= m1:
                cross = v0 + (v1 - v0) * m0 / (m0 - m1)
        for v, _, lo, _ in pts:
            if ci_cross is None and lo <= 0:
                ci_cross = v
        out.append(
            {
                "duong_cong": sweep,
                "diem": "; ".join(f"{v}: {m:.1f} [{lo:.1f}, {hi:.1f}]" for v, m, lo, hi in pts),
                "diem_giao_trung_binh": "" if cross is None else round(cross, 3),
                "gia_tri_nho_nhat_ci_cham_0": "" if ci_cross is None else ci_cross,
            }
        )
    return out


# --------------------------------------------------------------------------------------------
# Bieu do (bang mau da kiem bang validate_palette.js cua skill dataviz, che do sang)
# --------------------------------------------------------------------------------------------

COLORS = {
    "P0": "#2a78d6",
    "P1": "#eb6834",
    "P2": "#1baf7a",
    "P3": "#eda100",
    "P3a": "#e87ba4",
    "P3b": "#008300",
}
MARKERS = {"P0": "o", "P1": "s", "P2": "^", "P3": "D", "P3a": "v", "P3b": "P"}
SURFACE, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e6e5e0"


def plot(summary: list[dict], out_dir: Path) -> list[Path]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    paths = []
    for sweep, values in SWEEPS.items():
        fig, axes = plt.subplots(1, 2, figsize=(12, 4.6), facecolor=SURFACE)
        for ax, (key, title) in zip(
            axes,
            (("W", "W: báo cáo-lô hiện số sai, không cờ"), ("S", "S: báo cáo-lô bị giữ oan")),
            strict=True,
        ):
            ax.set_facecolor(SURFACE)
            for p in POLICIES:
                pts = [r for r in summary if r["duong_cong"] == sweep and r["cach_lam"] == p]
                pts.sort(key=lambda r: float(r["tham_so"]))
                xs = [float(r["tham_so"]) for r in pts]
                mu = [r[f"{key}_tb"] for r in pts]
                lo = [r[f"{key}_ci_duoi"] for r in pts]
                hi = [r[f"{key}_ci_tren"] for r in pts]
                ax.fill_between(xs, lo, hi, color=COLORS[p], alpha=0.07, linewidth=0)
                ax.plot(
                    xs,
                    mu,
                    color=COLORS[p],
                    linewidth=2,
                    marker=MARKERS[p],
                    markersize=8,
                    markeredgecolor=SURFACE,
                    markeredgewidth=1.5,
                    label=POLICY_VI[p],
                )
            ax.set_title(title, color=INK, fontsize=12, loc="left")
            ax.set_xlabel(SWEEP_VI[sweep], color=INK2)
            ax.set_xticks(values)
            ax.grid(True, color=GRID, linewidth=0.8)
            ax.set_axisbelow(True)
            for side in ("top", "right"):
                ax.spines[side].set_visible(False)
            for side in ("left", "bottom"):
                ax.spines[side].set_color(GRID)
            ax.tick_params(colors=INK2)
            ax.set_ylim(bottom=0)
            _direct_labels(ax, summary, sweep, key, values)
        handles, labels = axes[0].get_legend_handles_labels()
        fig.legend(handles, labels, loc="lower center", ncol=3, frameon=False, labelcolor=INK)
        fig.suptitle(
            f"Đường cong độ nhạy: {SWEEP_VI[sweep]} (trung bình, dải = KTC 95%)",
            color=INK,
            x=0.01,
            ha="left",
        )
        fig.tight_layout(rect=(0, 0.12, 1, 0.95))
        path = out_dir / f"timeline_{sweep}.png"
        fig.savefig(path, dpi=130, facecolor=SURFACE)
        plt.close(fig)
        paths.append(path)
    return paths


def _direct_labels(ax, summary, sweep, key, values) -> None:
    """Nhan truc tiep o dau phai moi duong (mau tuong phan thap can nhan, khong chi dua vao mau);
    cac duong cung bang 0 gom thanh mot nhan; gian cach toi thieu de khong de chu len nhau."""
    last = max(values)
    ends = []
    for p in POLICIES:
        r = next(
            r
            for r in summary
            if r["duong_cong"] == sweep and r["cach_lam"] == p and float(r["tham_so"]) == last
        )
        ends.append((r[f"{key}_tb"], p))
    zeros = [p for y, p in ends if y == 0]
    items = [(y, p) for y, p in ends if y != 0]
    if zeros:
        items.append((0.0, ", ".join(zeros) + " = 0"))
    items.sort()
    top = ax.get_ylim()[1]
    gap, placed = 0.06 * top, []
    for y, txt in items:
        yy = max(y, placed[-1] + gap) if placed else y
        placed.append(yy)
        color = COLORS.get(txt, INK2)
        ax.annotate(
            txt,
            (last, y),
            xytext=(8, (yy - y) / top * 300),
            textcoords="offset points",
            va="center",
            fontsize=9,
            color=INK,
            fontweight="bold" if txt in COLORS else "normal",
            arrowprops={"arrowstyle": "-", "color": color, "lw": 0.8} if yy != y else None,
        )
    span = max(values) - min(values)
    ax.set_xlim(min(values) - 0.03 * span, max(values) + 0.22 * span)


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    keys: list[str] = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def latency_stats(rows: list[dict]) -> tuple[float, float, int]:
    xs = sorted(
        float(x)
        for r in rows
        if r["duong_cong"] == "mac_dinh" and r["cach_lam"] == "P3" and r["do_tre_ms"]
        for x in r["do_tre_ms"].split(";")
    )
    if not xs:
        return (0.0, 0.0, 0)
    return (xs[len(xs) // 2], xs[min(len(xs) - 1, int(0.95 * len(xs)))], len(xs))


def main(seeds: list[int]) -> None:
    t0 = time.time()
    print(
        f"Thí nghiệm dòng thời gian: {len(seeds)} seed, cấu hình mặc định + 3 đường cong × 5 giá trị"
    )
    rows = run_all(seeds)
    summary = summarize(rows)
    pair = paired(rows)
    cross = crossings(rows)
    write_csv(OUT / "timeline_runs.csv", rows)
    write_csv(OUT / "timeline_summary.csv", summary)
    write_csv(OUT / "timeline_paired.csv", pair)
    write_csv(OUT / "timeline_crossings.csv", cross)
    pngs = plot(summary, OUT)
    p50, p95, n_lat = latency_stats(rows)

    d = [r for r in summary if r["duong_cong"] == "mac_dinh"]
    n_rep = next(int(r["so_bao_cao"]) for r in rows if r["duong_cong"] == "mac_dinh")
    n_lot = next(int(r["so_lo"]) for r in rows if r["duong_cong"] == "mac_dinh")
    lines = [
        "# Thí nghiệm dòng thời gian (SPEC v2 mục 13.2)",
        "",
        f"{len(seeds)} seed; cấu hình mặc định: TPC-H SF 0,01, N = 200 lô (10 lô đầu học profile), {n_rep} báo cáo "
        f"(chính sách hold), 6 sự kiện drift, M = 4, 10% lô có thay đổi hợp lệ, báo nhầm 10%, τ = 0,1%. "
        f"Tổng {n_rep * n_lot} báo cáo-lô mỗi seed. Trung bình [KTC 95%].",
        "",
        "| Cách làm | W (sai, không cờ) | S (giữ oan) | Có cờ | Cờ oan | Lệch nhóm | Vi phạm an toàn | Khôi phục (lô) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in d:

        def f(k, r=r):
            return f"{r[k + '_tb']:.1f} [{r[k + '_ci_duoi']:.1f}, {r[k + '_ci_tren']:.1f}]"

        lines.append(
            f"| {POLICY_VI[r['cach_lam']]} | {f('W')} | {f('S')} | {f('co')} | {f('co_oan')} | {f('lech_nhom')} | "
            f"{f('vi_pham_an_toan')} | {f('khoi_phuc_tb')} |"
        )
    lines += [
        "",
        "## So sánh theo cặp (cùng seed), cấu hình mặc định",
        "",
        "| So với | Chỉ số | Hiệu TB [KTC 95%] | Có ý nghĩa | Seed lớn hơn / bằng / nhỏ hơn | p (kiểm định dấu) |",
        "|---|---|---|---|---|---|",
    ]
    for r in pair:
        lines.append(
            f"| {r['so_voi']} | {r['chi_so']} | {r['hieu_tb']} [{r['ci_duoi']}, {r['ci_tren']}] | "
            f"{'có' if r['co_y_nghia_95'] else 'không'} | {r['seed_khac_lon_hon']} / {r['seed_bang']} / {r['seed_nho_hon']} | {r['p_kiem_dinh_dau']} |"
        )
    lines += [
        "",
        "## Điểm giao: lợi thế (W+S)(P1) − (W+S)(P3) theo cặp",
        "",
        "| Đường cong | Giá trị: lợi thế TB [KTC 95%] | Điểm giao (nội suy TB) | Giá trị nhỏ nhất có KTC chạm 0 |",
        "|---|---|---|---|",
    ]
    for r in cross:
        lines.append(
            f"| {SWEEP_VI[r['duong_cong']]} | {r['diem']} | {r['diem_giao_trung_binh'] or 'không có trong khoảng'} | "
            f"{r['gia_tri_nho_nhat_ci_cham_0'] or 'không có'} |"
        )
    lines += [
        "",
        f"Độ trễ cổng (phát hiện + bộ luật cho {n_rep} báo cáo, lô có nhãn, {n_lat} mẫu): "
        f"p50 = {p50:.1f} ms, p95 = {p95:.1f} ms.",
        "",
        "Biểu đồ: "
        + ", ".join(p.name for p in pngs)
        + f". Thời gian chạy: {time.time() - t0:.0f} giây.",
    ]
    (OUT / "timeline_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
