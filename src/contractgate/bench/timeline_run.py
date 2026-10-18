"""Chay thi nghiem dong thoi gian (SPEC v3 muc 13.2): cau hinh mac dinh + nam duong cong do nhay,
>= 20 seed (chay song song theo seed), khoang tin cay 95%, so sanh theo cap cung seed, diem giao,
bieu do PNG. Chi so: W0 (sai khong co), W1 (sai co co), S (giu oan), D (do tre), Wp = W0 + p*W1."""

from __future__ import annotations

import csv
import itertools
import math
import os
import random
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

from contractgate.bench.timeline import (
    POLICIES,
    POLICY_VI,
    TAUS,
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
PS = (0.0, 0.5, 1.0)  # ti le nguoi xem bo qua co (Wp)
INF = math.inf

# Nam tham so cua muc 13.2, moi lan doi mot tham so tu cau hinh mac dinh.
SWEEPS = {
    "ti_le_bao_cao_dung_cot_drift": [0.1, 0.3, 0.5, 0.7, 0.9],
    "thoi_gian_cho_sua_M": [1, 2, 4, 8, 15],
    "ti_le_bao_nham": [0.0, 0.1, 0.2, 0.3, 0.5],
    "ti_le_bo_sot": [0.0, 0.1, 0.2, 0.3, 0.5],
    "han_giu_N": [5, 10, 15, INF],
}
# Bo sung: o M = 4 mac dinh, nguoi duyet luon sua truoc han N >= 5 nen duong cong N phang; xem N khi
# nguoi duyet cham (M = 15).
EXTRA_SWEEPS = {"han_giu_N_khi_M15": [5, 10, 15, INF]}
SWEEP_VI = {
    "ti_le_bao_cao_dung_cot_drift": "Tỉ lệ báo cáo dùng cột bị drift",
    "thoi_gian_cho_sua_M": "Thời gian chờ sửa M (lô)",
    "ti_le_bao_nham": "Tỉ lệ báo nhầm của bộ phát hiện",
    "ti_le_bo_sot": "Tỉ lệ bỏ sót của bộ phát hiện",
    "han_giu_N": "Hạn giữ N (lô)",
    "han_giu_N_khi_M15": "Hạn giữ N (lô), khi M = 15",
}
DEFAULT_PARAM = {
    "thoi_gian_cho_sua_M": 4,
    "ti_le_bao_nham": 0.0,
    "ti_le_bo_sot": 0.0,
    "han_giu_N": 10,
}
# Bo sung: drift cham mot phan lo, dung BO PHAT HIEN THAT (muc 8.1) thay cho nhan biet truoc.
DRIFT_FRACS = [1.0, 0.5, 0.1]


def configs_for(sweep: str, value) -> Config:
    base = Config()
    name = f"{sweep}={value}"
    if sweep == "ti_le_bao_cao_dung_cot_drift":
        # Chi su kien doi don vi tren nhom cot tien: "cot bi drift" xac dinh ro cho tham so nay.
        return replace(base, name=name, report_frac=value, kinds=("unit_change",))
    if sweep == "thoi_gian_cho_sua_M":
        return replace(base, name=name, m=int(value))
    if sweep == "ti_le_bao_nham":
        return replace(base, name=name, p_fp=float(value))
    if sweep == "ti_le_bo_sot":
        return replace(base, name=name, p_miss=float(value))
    if sweep == "han_giu_N":
        return replace(base, name=name, hold_n=float(value))
    if sweep == "han_giu_N_khi_M15":
        return replace(base, name=name, hold_n=float(value), m=15)
    raise ValueError(sweep)


def _pval(v) -> str:
    return "inf" if v == INF else str(v)


def run_seed(seed: int) -> tuple[list[dict], list[dict], float]:
    """Moi cau hinh cho mot seed (chay trong tien trinh con)."""
    t0 = time.time()
    reports = bench_reports()
    sim = Simulator("tpch", Config().n_lots, seed, Config())
    rows: list[dict] = []
    cases: list[dict] = []

    def add(res, sweep, param):
        rows.extend(_rows(res, sweep, param))
        cases.extend(
            {"seed": seed, "duong_cong": sweep, "tham_so": "" if param is None else param, **c}
            for c in res.cases
        )

    base = sim.run(Config(), reports, measure_latency=True)
    add(base, "mac_dinh", None)
    for sweep, values in {**SWEEPS, **EXTRA_SWEEPS}.items():
        for v in values:
            cfg = configs_for(sweep, v)
            if DEFAULT_PARAM.get(sweep) == v:
                add(base, sweep, _pval(v))  # dung lai ket qua mac dinh (cung cau hinh)
                continue
            reps = reports
            if cfg.report_frac is not None:
                rng = random.Random(seed * 1009 + int(v * 100))
                reps = pick_subset(reports, sim.lab.ds, v, cfg.report_subset, rng)
            add(sim.run(cfg, reps, param=v), sweep, _pval(v))
    for f in DRIFT_FRACS:
        cfg = replace(Config(), name=f"phat_hien,drift_frac={f}", drift_frac=f, labels="phat_hien")
        add(sim.run(cfg, reports, param=f), "drift_mot_phan_phat_hien", f)
    add(
        sim.run(replace(Config(), name="tron", policy_mix="tron"), reports), "chinh_sach_tron", None
    )
    return rows, cases, time.time() - t0


def run_all(seeds: list[int], log=print) -> tuple[list[dict], list[dict]]:
    rows: list[dict] = []
    cases: list[dict] = []
    workers = min(len(seeds), max(1, (os.cpu_count() or 2) - 1))
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for seed, (r, c, dt) in zip(seeds, ex.map(run_seed, seeds), strict=True):
            rows += r
            cases += c
            log(f"  seed {seed}: {dt:.0f} giây")
    return rows, cases


def _sf_seed(args) -> list[dict]:
    seed, sf = args
    cfg = replace(Config(), name=f"sf={sf}", sf=sf)
    sim = Simulator("tpch", cfg.n_lots, seed, cfg)
    return _rows(sim.run(cfg, bench_reports()), f"sf_{sf}", None)


def run_sf(seeds: list[int], sf: float = 0.1, log=print) -> list[dict]:
    """Kiem tra do ben: cau hinh mac dinh o TPC-H SF lon hon, it seed."""
    rows: list[dict] = []
    with ProcessPoolExecutor(max_workers=min(len(seeds), os.cpu_count() or 2)) as ex:
        for seed, r in zip(seeds, ex.map(_sf_seed, [(s, sf) for s in seeds]), strict=True):
            rows += r
            log(f"  SF {sf} seed {seed}: xong")
    return rows


def _rows(res, sweep: str, param) -> list[dict]:
    out = []
    for p in POLICIES:
        mm = res.metrics[p]
        w0, w1 = mm[f"W0@{TAU}"], mm[f"W1@{TAU}"]
        out.append(
            {
                "seed": res.seed,
                "duong_cong": sweep,
                "tham_so": "" if param is None else param,
                "cach_lam": p,
                "W0": w0,
                "W1": w1,
                "S": mm[f"S@{TAU}"],
                "D": mm["D"],
                "D_max": mm["D_max"],
                **{f"Wp_{q}": w0 + q * w1 for q in PS},
                **{f"W0_tau_{t}": mm[f"W0@{t}"] for t in TAUS},
                **{f"W1_tau_{t}": mm[f"W1@{t}"] for t in TAUS},
                **{f"S_tau_{t}": mm[f"S@{t}"] for t in TAUS},
                "co": mm["co"],
                "co_oan": mm["co_oan@0.001"],
                "lech_nhom": mm["lech_nhom"],
                "het_han": mm["het_han"],
                "vi_pham_an_toan": mm["vi_pham_an_toan"],
                "vi_pham_thieu_nhan": mm["vi_pham_thieu_nhan"],
                "vi_pham_bo_luat": mm["vi_pham_bo_luat"],
                "so_bao_cao": res.n_reports,
                "so_lo": res.n_lots,
                "su_kien_phat_hien": res.detected_events,
                "su_kien": res.events,
                "su_kien_bo_sot": res.events - res.detected_events,
                "lo_drift": res.drift_lots,
                "lo_drift_bo_sot": res.missed_lots,
                "do_tre_ms": ";".join(f"{x:.2f}" for x in res.latency_ms) if p == "P3" else "",
            }
        )
    return out


# --------------------------------------------------------------------------------------------
# Tong hop
# --------------------------------------------------------------------------------------------

METRICS = (
    "W0",
    "W1",
    "S",
    "D",
    "D_max",
    "Wp_0.5",
    "Wp_1.0",
    "co",
    "co_oan",
    "lech_nhom",
    "het_han",
    "vi_pham_an_toan",
    "vi_pham_thieu_nhan",
    "vi_pham_bo_luat",
    "su_kien_bo_sot",
    "lo_drift_bo_sot",
)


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
            row["so_seed"] = len(_get(rows, sweep, param, p, "W0"))
            out.append(row)
    return out


def _paired_stats(a: dict, b: dict) -> dict:
    diffs = [a[s] - b[s] for s in sorted(a) if s in b]
    mu, lo, hi = mean_ci(diffs)
    return {
        "hieu_tb": round(mu, 2),
        "ci_duoi": round(lo, 2),
        "ci_tren": round(hi, 2),
        "co_y_nghia_95": (lo > 0 or hi < 0),
        "seed_lon_hon": sum(1 for d in diffs if d > 0),
        "seed_bang": sum(1 for d in diffs if d == 0),
        "seed_nho_hon": sum(1 for d in diffs if d < 0),
        "p_kiem_dinh_dau": round(sign_test_p(diffs), 6),
        "so_seed": len(diffs),
    }


PAIR_KEYS = ("W0", "W1", "S", "D", "Wp_0.5", "Wp_1.0", "lech_nhom")


def paired(rows: list[dict], sweep="mac_dinh", param="", base="P3") -> list[dict]:
    """So sanh theo cap cung seed: hieu (cach khac - P3)."""
    out = []
    for other in POLICIES:
        if other == base:
            continue
        for k in PAIR_KEYS:
            st = _paired_stats(
                _get(rows, sweep, param, other, k), _get(rows, sweep, param, base, k)
            )
            out.append({"so_voi": f"{other} - {base}", "chi_so": k, **st})
    return out


# Diem giao (muc 13.2): loi the cua P3 = chi so cua cach kia - chi so cua P3 (lon hon 0 la P3 hon).
CROSS = (("P1", "S"), ("P1", "D"), ("P2", "W1"), ("P2", "Wp_0.5"), ("P2", "Wp_1.0"))


def _order(values):
    return sorted(values, key=lambda v: float(v))


def crossings(rows: list[dict]) -> list[dict]:
    out = []
    for sweep, values in {**SWEEPS, **EXTRA_SWEEPS}.items():
        for other, k in CROSS:
            pts = []
            for v in _order(values):
                st = _paired_stats(
                    _get(rows, sweep, _pval(v), other, k), _get(rows, sweep, _pval(v), "P3", k)
                )
                pts.append((v, st["hieu_tb"], st["ci_duoi"], st["ci_tren"]))
            cross, ci_cross = None, None
            for (v0, m0, _, _), (v1, m1, _, _) in itertools.pairwise(pts):
                if cross is None and m0 > 0 >= m1:
                    cross = (
                        f"giữa {_pval(v0)} và {_pval(v1)}"
                        if INF in (v0, v1)
                        else round(v0 + (v1 - v0) * m0 / (m0 - m1), 3)
                    )
            if cross is None and pts and pts[0][1] <= 0:
                cross = f"≤ {_pval(pts[0][0])} (không có lợi thế ngay từ đầu)"
            for v, _, lo, _ in pts:
                if ci_cross is None and lo <= 0:
                    ci_cross = _pval(v)
            out.append(
                {
                    "duong_cong": sweep,
                    "so_voi": other,
                    "chi_so": k,
                    "diem": "; ".join(
                        f"{_pval(v)}: {m:.1f} [{lo:.1f}, {hi:.1f}]" for v, m, lo, hi in pts
                    ),
                    "diem_giao_trung_binh": "" if cross is None else cross,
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
PANELS = (
    ("W0", "W0: hiện số sai, không cờ"),
    ("W1", "W1: hiện số sai, có cờ"),
    ("S", "S: giữ oan (số mới đúng mà bị giữ)"),
    ("D", "D: độ trễ (báo cáo-lô bị giữ)"),
)


def _xpos(values) -> dict:
    """Vi tri truc x; vo han ve o ben phai gia tri huu han lon nhat."""
    finite = [float(v) for v in values if v != INF]
    pos = {_pval(v): float(v) for v in values if v != INF}
    if INF in values:
        pos["inf"] = max(finite) + 0.35 * (max(finite) - min(finite))
    return pos


def plot(summary: list[dict], out_dir: Path) -> list[Path]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    paths = []
    for sweep, values in {**SWEEPS, **EXTRA_SWEEPS}.items():
        pos = _xpos(values)
        fig, axes = plt.subplots(2, 2, figsize=(12, 8.4), facecolor=SURFACE)
        for ax, (key, title) in zip(axes.flat, PANELS, strict=True):
            ax.set_facecolor(SURFACE)
            for p in POLICIES:
                pts = [r for r in summary if r["duong_cong"] == sweep and r["cach_lam"] == p]
                pts.sort(key=lambda r: pos[str(r["tham_so"])])
                xs = [pos[str(r["tham_so"])] for r in pts]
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
            ax.set_xticks(list(pos.values()))
            ax.set_xticklabels(["∞" if k == "inf" else k for k in pos])
            ax.grid(True, color=GRID, linewidth=0.8)
            ax.set_axisbelow(True)
            for side in ("top", "right"):
                ax.spines[side].set_visible(False)
            for side in ("left", "bottom"):
                ax.spines[side].set_color(GRID)
            ax.tick_params(colors=INK2)
            ax.set_ylim(bottom=0)
            _direct_labels(ax, summary, sweep, key, pos)
        handles, labels = axes.flat[0].get_legend_handles_labels()
        fig.legend(handles, labels, loc="lower center", ncol=3, frameon=False, labelcolor=INK)
        fig.suptitle(
            f"Đường cong độ nhạy: {SWEEP_VI[sweep]} (trung bình, dải = KTC 95%)",
            color=INK,
            x=0.01,
            ha="left",
        )
        fig.tight_layout(rect=(0, 0.07, 1, 0.96))
        path = out_dir / f"timeline_{sweep}.png"
        fig.savefig(path, dpi=120, facecolor=SURFACE)
        plt.close(fig)
        paths.append(path)
    return paths


def _direct_labels(ax, summary, sweep, key, pos) -> None:
    """Nhan truc tiep o dau phai moi duong; cac duong cung gia tri gom thanh mot nhan; gian cach
    toi thieu de khong de chu len nhau."""
    last_key = max(pos, key=pos.get)
    last = pos[last_key]
    by_val: dict[float, list[str]] = {}
    for p in POLICIES:
        r = next(
            r
            for r in summary
            if r["duong_cong"] == sweep and r["cach_lam"] == p and str(r["tham_so"]) == last_key
        )
        by_val.setdefault(round(r[f"{key}_tb"], 1), []).append(p)
    items = sorted((y, ", ".join(ps)) for y, ps in by_val.items())
    top = ax.get_ylim()[1] or 1.0
    gap, placed = 0.07 * top, []
    for y, txt in items:
        yy = max(y, placed[-1] + gap) if placed else y
        placed.append(yy)
        color = COLORS.get(txt.split(",")[0], INK2)
        ax.annotate(
            txt,
            (last, y),
            xytext=(8, (yy - y) / top * 230),
            textcoords="offset points",
            va="center",
            fontsize=9,
            color=INK,
            fontweight="bold" if txt in COLORS else "normal",
            arrowprops={"arrowstyle": "-", "color": color, "lw": 0.8} if yy != y else None,
        )
    xs = list(pos.values())
    span = max(xs) - min(xs)
    ax.set_xlim(min(xs) - 0.03 * span, max(xs) + 0.30 * span)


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


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    for r in rows:
        r["seed"] = int(r["seed"])
    return rows


def _num(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


def _fmt(r, k):
    return f"{_num(r[k + '_tb'])} [{_num(r[k + '_ci_duoi'])}; {_num(r[k + '_ci_tren'])}]"


def _policy_table(summary, sweep, param, cols) -> list[str]:
    head = "| Cách làm | " + " | ".join(t for _, t in cols) + " |"
    out = [head, "|---" * (len(cols) + 1) + "|"]
    for p in POLICIES:
        r = next(
            x
            for x in summary
            if x["duong_cong"] == sweep and str(x["tham_so"]) == str(param) and x["cach_lam"] == p
        )
        out.append(f"| {POLICY_VI[p]} | " + " | ".join(_fmt(r, k) for k, _ in cols) + " |")
    return out


MAIN_COLS = [
    ("W0", "W0 sai, không cờ"),
    ("W1", "W1 sai, có cờ"),
    ("S", "S giữ oan"),
    ("D", "D độ trễ"),
    ("D_max", "D lớn nhất"),
    ("Wp_0.5", "Wp, p = 0,5"),
    ("Wp_1.0", "Wp, p = 1"),
]
SIDE_COLS = [
    ("lech_nhom", "Lệch nhóm"),
    ("het_han", "Hết hạn giữ"),
    ("co_oan", "Cờ oan"),
    ("vi_pham_an_toan", "Vi phạm an toàn"),
    ("vi_pham_thieu_nhan", "(a) thiếu nhãn"),
    ("vi_pham_bo_luat", "(b) do bộ luật"),
]
PAIR_VI = {"Wp_0.5": "Wp (p = 0,5)", "Wp_1.0": "Wp (p = 1)"}


def _pair_lines(pair: list[dict], only: str | None = None) -> list[str]:
    L = [
        "| So với | Chỉ số | Hiệu TB [KTC 95%] | Có ý nghĩa | Seed lớn hơn / bằng / nhỏ hơn | p (kiểm định dấu) |",
        "|---|---|---|---|---|---|",
    ]
    for r in pair:
        if only and r["so_voi"] != only:
            continue
        if r["hieu_tb"] == 0 and r["ci_duoi"] == 0 and r["ci_tren"] == 0:
            continue
        L.append(
            f"| {r['so_voi']} | {PAIR_VI.get(r['chi_so'], r['chi_so'])} | {_num(r['hieu_tb'])} "
            f"[{_num(r['ci_duoi'])}; {_num(r['ci_tren'])}] | {'có' if r['co_y_nghia_95'] else 'không'} | "
            f"{r['seed_lon_hon']} / {r['seed_bang']} / {r['seed_nho_hon']} | {r['p_kiem_dinh_dau']} |"
        )
    return L


def report(rows: list[dict], sf_rows: list[dict], seeds: list[int], elapsed: float) -> str:
    summary = summarize(rows)
    pair = paired(rows)
    cross = crossings(rows)
    write_csv(OUT / "timeline_summary.csv", summary)
    write_csv(OUT / "timeline_paired.csv", pair)
    write_csv(OUT / "timeline_crossings.csv", cross)
    pngs = plot(summary, OUT)
    p50, p95, n_lat = latency_stats(rows)
    n_rep = next(int(r["so_bao_cao"]) for r in rows if r["duong_cong"] == "mac_dinh")
    n_lot = next(int(r["so_lo"]) for r in rows if r["duong_cong"] == "mac_dinh")
    L = [
        "# Thí nghiệm dòng thời gian (SPEC v3 mục 13.2)",
        "",
        f"{len(seeds)} seed. Cấu hình mặc định: TPC-H SF 0,01, 200 lô (10 lô đầu học profile), {n_rep} báo cáo "
        "(chính sách hold, 5 nhóm nhất quán), 6 sự kiện drift chạm toàn bộ lô, người duyệt sửa sau M = 4 lô, hạn giữ "
        "N = 10, 10% lô có thay đổi hợp lệ, τ = 0,1%. **Nhãn drift biết trước** (đúng cột, đúng hệ số), **báo nhầm 0%, "
        f"bỏ sót 0%**: kết quả mặc định là **cận trên**, với giả định bộ phát hiện tốt. Mỗi seed {n_rep * n_lot} "
        "báo cáo-lô. Số liệu: trung bình [KTC 95%] theo seed.",
        "",
        "Chỉ số (đơn vị báo cáo-lô): **W0** hiện số sai, không cờ; **W1** hiện số sai, có cờ; **S** bị giữ ở số cũ "
        "trong khi số mới đúng; **D** bị giữ (số đang hiện cũ hơn mốc đã kiểm mới nhất, giữ đúng lẫn giữ oan), "
        "**D lớn nhất** = số lô lâu nhất một báo cáo bị giữ liên tục; **Wp = W0 + p·W1** là số sai người xem dùng khi bỏ "
        "qua cờ với tỉ lệ p. Hạn giữ N áp cho P3, P3a, P3b (vòng đời mục 11.1); P1 (kiểu WAP) giữ tới khi sửa.",
        "",
        "## Bảng chính (cấu hình mặc định)",
        "",
    ]
    L += _policy_table(summary, "mac_dinh", "", MAIN_COLS)
    L += ["", "### Chỉ số phụ (cấu hình mặc định)", ""]
    L += _policy_table(summary, "mac_dinh", "", SIDE_COLS)
    L += [
        "",
        "Tính chất đúng theo cách xây, không phải kết quả thí nghiệm: báo cáo đang Tạm giữ không bao giờ hiện số sai "
        "(kiểm bằng `tests/test_timeline.py`).",
        "",
        "## Phần lợi của bộ luật: P3 so với P3b (lineage cột), theo cặp",
        "",
    ]
    L += _pair_lines(pair, only="P3b - P3")
    L += [
        "",
        "## So sánh theo cặp khác (cùng seed, cấu hình mặc định; hiệu = cách khác − P3)",
        "",
    ]
    L += _pair_lines([r for r in pair if r["so_voi"] != "P3b - P3"])
    L += [
        "",
        "(Các cặp có hiệu bằng 0 ở mọi seed không ghi lại; xem `timeline_paired.csv`.)",
        "",
        "## Điểm giao",
        "",
        "Lợi thế của P3 = chỉ số của cách kia − chỉ số của P3, theo cặp (dương là P3 hơn). Điểm giao: giá trị tham số "
        "mà lợi thế trung bình về 0 (nội suy tuyến tính); cột cuối: giá trị nhỏ nhất mà KTC 95% chạm 0.",
        "",
        "| Đường cong | So với | Chỉ số | Lợi thế TB [KTC 95%] theo giá trị | Điểm giao | KTC chạm 0 từ |",
        "|---|---|---|---|---|---|",
    ]
    for r in cross:
        L.append(
            f"| {SWEEP_VI[r['duong_cong']]} | {r['so_voi']} | {PAIR_VI.get(r['chi_so'], r['chi_so'])} | "
            f"{r['diem'].replace('.', ',')} | {r['diem_giao_trung_binh'] or 'không có trong khoảng'} | "
            f"{r['gia_tri_nho_nhat_ci_cham_0'] or 'không'} |"
        )
    L += ["", "## Đường cong độ nhạy (bảng số)", ""]
    for sweep, values in {**SWEEPS, **EXTRA_SWEEPS}.items():
        L += [f"### {SWEEP_VI[sweep]}", ""]
        for v in _order(values):
            L += [f"**{'∞' if v == INF else str(v).replace('.', ',')}**", ""]
            L += _policy_table(summary, sweep, _pval(v), [*MAIN_COLS[:4], ("het_han", "Hết hạn")])
            L.append("")
    L += [
        "## Bảng bổ sung",
        "",
        "### Drift chạm một phần lô, dùng bộ phát hiện thật (mục 8.1) thay cho nhãn biết trước",
        "",
    ]
    for f in DRIFT_FRACS:
        miss = next(
            x
            for x in summary
            if x["duong_cong"] == "drift_mot_phan_phat_hien"
            and str(x["tham_so"]) == str(f)
            and x["cach_lam"] == "P0"
        )
        tot_lots = next(
            int(r["lo_drift"])
            for r in rows
            if r["duong_cong"] == "drift_mot_phan_phat_hien" and str(r["tham_so"]) == str(f)
        )
        L += [
            f"**{round(f * 100)}% đơn trong lô bị drift.** Sự kiện bỏ sót hoàn toàn: "
            f"{_fmt(miss, 'su_kien_bo_sot')} / 6; lô drift không có nhãn: {_fmt(miss, 'lo_drift_bo_sot')} / {tot_lots}.",
            "",
        ]
        L += _policy_table(
            summary,
            "drift_mot_phan_phat_hien",
            f,
            [
                *MAIN_COLS[:4],
                ("vi_pham_an_toan", "Vi phạm an toàn"),
                ("vi_pham_thieu_nhan", "(a) thiếu nhãn"),
                ("vi_pham_bo_luat", "(b) do bộ luật"),
            ],
        )
        L.append("")
    L += ["### Trộn chính sách: nửa báo cáo hold, nửa warn (chọn theo seed)", ""]
    L += _policy_table(summary, "chinh_sach_tron", "", [*MAIN_COLS[:4], ("lech_nhom", "Lệch nhóm")])
    L += [
        "",
        "P1 và P2 không dùng chính sách chủ báo cáo nên không đổi so với bảng chính.",
        "",
    ]
    if sf_rows:
        sf_seeds = sorted({r["seed"] for r in sf_rows})
        base = [r for r in rows if r["duong_cong"] == "mac_dinh" and r["seed"] in sf_seeds]
        L += [
            f"### Độ bền theo quy mô dữ liệu: SF 0,1 so với SF 0,01 (cấu hình mặc định, cùng seed {sf_seeds})",
            "",
            "| Cách làm | W0 SF 0,01 | W0 SF 0,1 | W1 SF 0,01 | W1 SF 0,1 | S SF 0,01 | S SF 0,1 | D SF 0,01 | D SF 0,1 |",
            "|---|---|---|---|---|---|---|---|---|",
        ]

        def mc(rs, p, k):
            return mean_ci([float(r[k]) for r in rs if r["cach_lam"] == p])

        def f3(t):
            return f"{_num(t[0])} [{_num(t[1])}; {_num(t[2])}]"

        for p in POLICIES:
            cells = [f3(mc(x, p, k)) for k in ("W0", "W1", "S", "D") for x in (base, sf_rows)]
            L.append(f"| {POLICY_VI[p]} | " + " | ".join(cells) + " |")
        L.append("")
    L += [
        "## Khác",
        "",
        f"- Độ trễ cổng (bộ phát hiện + bộ luật cho {n_rep} báo cáo, ở lô có nhãn, {n_lat} mẫu): p50 = "
        f"{_num(p50)} ms, p95 = {_num(p95)} ms.",
        "- Bỏ chỉ số thời gian khôi phục (SPEC v3): theo cách xây hệ thống nó luôn bằng 0.",
        "- Từng ca vi phạm an toàn của P3: `timeline_vi_pham_an_toan.csv`.",
        "",
        "Biểu đồ: "
        + ", ".join(p.name for p in pngs)
        + f". Thời gian tổng hợp: {elapsed:.0f} giây.",
        "",
    ]
    notes = OUT / "timeline_nhan_xet.md"
    if notes.exists():
        L += [notes.read_text(encoding="utf-8")]
    return "\n".join(L)


def main(seeds: list[int], phan: str = "tat_ca", sf_seeds: list[int] | None = None) -> None:
    """phan: 'chinh' (moi cau hinh) | 'sf01' (SF 0,1, 5 seed) | 'tong_hop' (chi dung bang) | 'tat_ca'."""
    t0 = time.time()
    sf_seeds = sf_seeds or [1, 2, 3, 4, 5]
    if phan in ("chinh", "tat_ca"):
        print(f"Thí nghiệm dòng thời gian: {len(seeds)} seed")
        rows, cases = run_all(seeds)
        write_csv(OUT / "timeline_runs.csv", rows)
        write_csv(OUT / "timeline_vi_pham_an_toan.csv", cases)
    if phan in ("sf01", "tat_ca"):
        print(f"Kiểm tra độ bền SF 0,1: seed {sf_seeds}")
        write_csv(OUT / "timeline_sf01_runs.csv", run_sf(sf_seeds))
    if phan in ("chinh", "sf01"):
        return
    rows, sf_rows = _read(OUT / "timeline_runs.csv"), _read(OUT / "timeline_sf01_runs.csv")
    text = report(rows, sf_rows, sorted({r["seed"] for r in rows}), time.time() - t0)
    (OUT / "timeline_summary.md").write_text(text, encoding="utf-8")
    print(text)
