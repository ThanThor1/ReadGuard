"""`python -m bench thuc_nghiem`: chạy, đo và sinh `bench/BAO_CAO_THUC_NGHIEM.md` (KE_HOACH_THUC_NGHIEM.md).

Ba bước, mỗi bước bỏ qua phần đã có (chạy lại được giữa chừng):
1. chạy mọi (nhánh, seed) → `bench/runs/thuc_nghiem/<nhánh>/seed=<s>/`;
2. đo → `cap.parquet` (mọi cặp báo cáo × lô trong cửa sổ), `chi_so_seed.parquet`, `ti_le.parquet`; TLC →
   `tlc/cap_tlc.parquet` (tiến trình con `python -m demo tlc-thuc-nghiem`, vì bench không import demo);
3. bảng, hình, quy tắc kết luận (mục 8), "Chỗ ReadGuard thua" (tự động), "Thay đổi so với kế hoạch" (mục 10).

Câu kết luận dưới mỗi bảng, hình đọc từ `bench/thuc_nghiem/ket_luan.yaml`, viết SAU khi có số.
"""

from __future__ import annotations

import math
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import yaml

from bench import BENCH_DIR
from bench.metrics import t975
from bench.thuc_nghiem import do_luong as D
from bench.thuc_nghiem.kich_ban import BY_ID, NHANH, SEEDS

RUNS = BENCH_DIR / "runs" / "thuc_nghiem"
OUT = BENCH_DIR / "BAO_CAO_THUC_NGHIEM.md"
HINH = BENCH_DIR / "hinh_thuc_nghiem"
KET_LUAN = BENCH_DIR / "thuc_nghiem" / "ket_luan.yaml"
KE_HOACH = BENCH_DIR.parent / "KE_HOACH_THUC_NGHIEM.md"
CACH4 = list(D.CACH)
ABL = list(D.ABLATION)
LOAI = [
    ("tn2_new_value", "Giá trị lạ (`l_returnflag` = 'X')"),
    ("tn2_unit", "Đổi đơn vị (`l_extendedprice` × 1000)"),
    ("tn2_null_spike", "NULL tăng (`l_discount`)"),
]
MUC_3B = [
    ("tn2_unit", "oracle × 1000"),
    ("tn3b_recall05", "oracle recall 0,5 × 1000"),
    ("tn3b_luat", "luật × 1000"),
    ("tn3b_luat_x2", "luật × 2"),
    ("tn3b_gx", "gx × 1000"),
    ("tn3b_gx_x2", "gx × 2"),
]
W_3A = [2, 5, 10, 20]
TAU_3C = [0.0, 0.01, 0.05]
METRICS = [
    "do_cu",
    "can_thiep_nham_giu_so_cu",
    "can_thiep_nham_khung_nhin_sach",
    "can_thiep_nham_bo_dong",
    "can_thiep_nham_tong",
    "so_sai_hien_thi",
    "so_sai_khong_nhan",
    "sai_so",
]
TEN = {
    "do_cu": "Độ cũ (lô)",
    "can_thiep_nham_giu_so_cu": "CTN: giữ số cũ",
    "can_thiep_nham_khung_nhin_sach": "CTN: khung nhìn sạch",
    "can_thiep_nham_bo_dong": "CTN: bỏ dòng",
    "can_thiep_nham_tong": "CTN: tổng",
    "so_sai_hien_thi": "Số sai hiển thị",
    "so_sai_khong_nhan": "Số sai không nhãn",
    "sai_so": "Sai số",
}
KHONG_AD = "không áp dụng"
TEN_BT = {"truoc": "trước khi xác nhận", "sau": "xác nhận sau 2 lô"}


# ---- 1. chạy ---------------------------------------------------------------------------------------------------
def _map(fn, items, jobs):
    from bench.run import _map as m

    yield from m(fn, items, jobs, per_child=4)


def chay_tat_ca(runs: Path, jobs: int, sf: float | None, seeds: list[int], log=print) -> None:
    from bench.thuc_nghiem.chay import _task

    os.environ.setdefault("CG_DUCKDB_THREADS", str(max(1, (os.cpu_count() or jobs) // jobs)))
    tasks = [(nh.id, s, str(runs), sf) for nh in NHANH for s in seeds]
    log(
        f"{len(tasks)} lần chạy, {jobs} tiến trình × {os.environ['CG_DUCKDB_THREADS']} luồng DuckDB"
    )
    so_loi = 0
    for i, (nh, s, sec, msg) in enumerate(_map(_task, tasks, jobs), 1):
        log(f"[{i}/{len(tasks)}] {nh} seed={s} {sec:.1f}s {msg}")
        so_loi += msg.startswith("LỖI")
    if so_loi:
        raise SystemExit(f"{so_loi} lần chạy lỗi; dừng (không đo trên kết quả thiếu)")


# ---- 2. đo -----------------------------------------------------------------------------------------------------
def _cach_cua(nhanh: str) -> tuple[list[str], list[float]]:
    if nhanh.startswith("tn2_"):
        return CACH4 + ["lin_clean", "hyp_pin"], (TAU_3C if nhanh == "tn2_null_spike" else [0.0])
    return CACH4, [0.0]


def _do_task(args):
    nhanh, seed_dir = args
    strats, taus = _cach_cua(nhanh)
    cap = D.cap_seed(Path(seed_dir), strats, taus)
    return cap, {
        "nhanh": nhanh,
        "seed": cap.seed.iloc[0],
        "ti_le_dong": D.ti_le_dong(Path(seed_dir)),
    }


def do_tat_ca(runs: Path, jobs: int, seeds: list[int], log=print) -> None:
    tasks = [(nh.id, str(runs / nh.id / f"seed={s}")) for nh in NHANH for s in seeds]
    caps, ti = [], []
    for i, (cap, t) in enumerate(_map(_do_task, tasks, jobs), 1):
        caps.append(cap)
        ti.append(t)
        if i % 20 == 0 or i == len(tasks):
            log(f"đo: {i}/{len(tasks)}")
    cap = pd.concat(caps, ignore_index=True).sort_values(
        ["nhanh", "seed", "cach", "tau", "batch", "report_id"]
    )
    cap.to_parquet(runs / "cap.parquet", index=False)
    D.chi_so_seed(cap).to_parquet(runs / "chi_so_seed.parquet", index=False)
    pd.DataFrame(ti).sort_values(["nhanh", "seed"]).to_parquet(runs / "ti_le.parquet", index=False)


def chay_tlc(runs: Path, log=print) -> None:
    out = runs / "tlc"
    if (out / "cap_tlc.parquet").exists():
        return
    log("TLC: python -m demo tlc-thuc-nghiem")
    r = subprocess.run([sys.executable, "-m", "demo", "tlc-thuc-nghiem", "--out", str(out)])
    if r.returncode != 0:
        raise SystemExit("phần TLC lỗi (cần gói demo và mẫu demo/tlc/cache/yellow_1_20.parquet)")


# ---- 3. thống kê ------------------------------------------------------------------------------------------------
class So:
    """Chỉ số theo seed đã đo, kèm hàm trung bình ± KTC và hiệu theo cặp seed."""

    def __init__(self, runs: Path) -> None:
        self.df = pd.read_parquet(runs / "chi_so_seed.parquet")
        self.ti = pd.read_parquet(runs / "ti_le.parquet")

    def vals(self, nhanh, cach, m, tau=0.0) -> pd.Series:
        d = self.df[(self.df.nhanh == nhanh) & (self.df.cach == cach) & (self.df.tau == tau)]
        return d.set_index("seed")[m]

    def tb(self, nhanh, cach, m, tau=0.0) -> tuple[float, float]:
        return mean_ci(self.vals(nhanh, cach, m, tau))

    def hieu(self, nhanh, a, b, m, ta=0.0, tb=0.0) -> tuple[float, float]:
        x, y = self.vals(nhanh, a, m, ta), self.vals(nhanh, b, m, tb)
        return mean_ci((x - y).dropna())

    def ti_le(self, nhanh) -> tuple[float, float]:
        return mean_ci(self.ti[self.ti.nhanh == nhanh].ti_le_dong)


def mean_ci(v: pd.Series) -> tuple[float, float]:
    v = v.dropna()
    n = len(v)
    if n == 0:
        return math.nan, math.nan
    ci = t975(n - 1) * float(v.std()) / math.sqrt(n) if n > 1 else math.nan
    return float(v.mean()), ci


def _dec(m: str) -> int:
    return 4 if m.startswith("sai_so") else 2 if m == "do_cu" else 1


def fmt(mc: tuple[float, float], m: str, sign: bool = False) -> str:
    x, c = mc
    if x != x:
        return KHONG_AD
    k = _dec(m)
    s = f"{x:+.{k}f}" if sign else f"{x:.{k}f}"
    if x != 0 and float(s) == 0:
        # hiệu khác 0 mà làm tròn ra 0: in 2 chữ số có nghĩa, không ghi "+0.0000" cho một hiệu có ý nghĩa
        s = f"{x:+.2g}" if sign else f"{x:.2g}"
    return s + (f" ± {c:.{k}f}" if c == c else "")


def pct(mc) -> str:
    x, c = mc
    return KHONG_AD if x != x else f"{100 * x:.1f}% ± {100 * c:.1f}%"


def ket_luan_rule_thap_hon(d: tuple[float, float]) -> str:
    x, c = d
    if x != x:
        return "không kết luận được"
    return "đúng" if x + (c if c == c else 0.0) < 0 else "không kết luận được"


def _table(head, rows) -> str:
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(str(x) for x in r) + " |" for r in rows]
    return "\n".join(out)


def _kl(key: str) -> str:
    kl = yaml.safe_load(KET_LUAN.read_text(encoding="utf-8")) if KET_LUAN.exists() else {}
    return f"**Kết luận.** {(kl or {}).get(key) or '(chưa viết)'}"


# ---- các mục của báo cáo -------------------------------------------------------------------------------------
def sec_tn1(runs: Path, cap: pd.DataFrame) -> str:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from bench.replay import Replayer, RunLog
    from bench.thuc_nghiem.kich_ban import cua_so

    sd = runs / "tn2_unit" / "seed=0"
    log = RunLog(sd)
    rp = Replayer(log)
    rid = "rev_total"
    v = lambda i: log.rows(i)[0]["v"]  # noqa: E731
    data = {
        "batch": list(range(log.n + 1)),
        "dap_an": [v(rp.truth[(rid, b)]) for b in range(log.n + 1)],
    }
    lo, hi = [], []
    for strat in ("alert_only", "cb_branch", "gate_revert_event"):
        per = {b: s for r, b, s in D.play(rp, strat, 0.0) if r == rid}
        data[strat] = [v(per[b].rid) for b in data["batch"]]
        if strat == "gate_revert_event":
            for b in data["batch"]:
                env = per[b].env
                lo.append(env[0][0]["v"] if env else math.nan)
                hi.append(env[1][0]["v"] if env else math.nan)
    data["readguard_min"], data["readguard_max"] = lo, hi
    pd.DataFrame(data).to_csv(runs / "hinh1.csv", index=False)
    s0, f0 = log.cfg.drift.start_batch, log.cfg.drift.start_batch + log.cfg.drift.duration
    HINH.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(8, 4))
    x = data["batch"]
    ax.axvspan(s0 - 0.5, f0 - 0.5, color="0.9", label="lô có lỗi")
    ax.fill_between(x, lo, hi, color="tab:green", alpha=0.2, label="ReadGuard: khoảng [min, max]")
    ax.plot(x, data["dap_an"], "k-", lw=2, label="Đáp án")
    ax.plot(x, data["alert_only"], "r--", label="Chỉ cảnh báo")
    ax.plot(x, data["cb_branch"], "b:", lw=2, label="Circuit breaker")
    ax.plot(x, data["gate_revert_event"], "g-", label="ReadGuard")
    ax.set_yscale("log")
    ax.set_xlabel("Lô")
    ax.set_ylabel("rev_total (thang log)")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(HINH / "hinh1_rev_total.png", dpi=130)
    plt.close(fig)

    g = cap[
        (cap.nhanh == "tn2_unit")
        & (cap.seed == 0)
        & (cap.cach == "gate_revert_event")
        & (cap.tau == 0.0)
    ]
    g = g[(g.batch >= s0) & (g.batch < f0)]
    ly = {
        "full": "không đọc cột lỗi",
        "pass": "phép thử độ nhạy: mọi cách hiểu cho cùng kết quả",
        "clean": "biết chắc dòng lỗi: hoàn tác theo sự kiện",
        "pin": "không làm sạch được: hiện số của lô sạch cuối",
        "warn": "chủ báo cáo chọn cảnh báo",
    }
    rows = []
    for r, gg in g.groupby("report_id", sort=True):
        modes = gg["mode"].value_counts()
        ch = ", ".join(f"{m} ({n}/{len(gg)} lô)" for m, n in modes.items())
        rows.append([f"`{r}`", gg.nhan.iloc[0], ch, "; ".join(ly.get(m, m) for m in modes.index)])
    return "\n\n".join(
        [
            "## 3. Thí nghiệm 1: ReadGuard hoạt động thế nào?",
            f"Lỗi đổi đơn vị × 1000, seed 0 (S = {s0}, W = {f0 - s0}, nguồn sửa ở lô {f0}), oracle, τ = 0. "
            f"Cửa sổ đánh giá: lô {cua_so(log.cfg)[0]}–{cua_so(log.cfg)[1]}. Số của hình: `bench/runs/thuc_nghiem/hinh1.csv`.",
            "**Hình 1.** `rev_total` theo lô (thang log). ![Hình 1](hinh_thuc_nghiem/hinh1_rev_total.png)",
            _kl("hinh1"),
            f"**Bảng 1.** Chế độ ReadGuard chọn ở các lô có lỗi (lô {s0}–{f0 - 1}). Nhãn: (a) không đọc cột lỗi, (b) đọc "
            "nhưng không nhạy, (c) đọc và nhạy.\n\n"
            + _table(["Báo cáo", "Nhãn", "Chế độ", "Lý do"], rows),
            _kl("bang1"),
        ]
    )


def _bang_cach(so: So, nhanh: str, cachs: dict, ref: str, tau=0.0, ti_le: bool = True) -> str:
    head = ["Cách"] + [TEN[m] for m in METRICS] + (["Tỉ lệ dòng bị bỏ/hoàn tác"] if ti_le else [])
    rows = []
    for c, ten in cachs.items():
        r = [ten] + [fmt(so.tb(nhanh, c, m, tau), m) for m in METRICS]
        if ti_le:
            r.append(pct(so.ti_le(nhanh)) if c in ("drop_write", "gate_revert_event") else "—")
        rows.append(r)
    for c, ten in cachs.items():
        if c == ref:
            continue
        r = [f"*{cachs[ref]} − {ten}*"] + [
            fmt(so.hieu(nhanh, ref, c, m, tau, tau), m, sign=True) for m in METRICS
        ]
        rows.append(r + (["—"] if ti_le else []))
    return _table(head, rows)


CHU_THICH_NA = (
    '"không áp dụng": tập tính rỗng ở mọi seed (ví dụ sai số khi không có báo cáo nhãn (c) nào trong '
    "cửa sổ), không ghi 0. CTN = can thiệp nhầm. Hàng in nghiêng: hiệu theo cặp seed, ± nửa KTC 95%."
)


def sec_tn2(so: So) -> str:
    parts = [
        "## 4. Thí nghiệm 2: ReadGuard có tốt hơn không?",
        "4 cách × 3 loại lỗi, oracle (điều kiện phát hiện tốt nhất), τ = 0, 20 seed (S, W rút theo seed). Ô: trung "
        "bình ± nửa KTC 95% qua seed. Độ cũ, số sai, sai số tính trên báo cáo nhãn (b), (c); can thiệp nhầm tính "
        "trên mọi báo cáo.",
    ]
    for i, (nh, ten) in enumerate(LOAI, 1):
        parts.append(f"**Bảng 2.{i}.** {ten}\n\n" + _bang_cach(so, nh, D.CACH, "gate_revert_event"))
    parts.append(
        "*Chú thích Bảng 2:* "
        + CHU_THICH_NA
        + " So với 'loại khi ghi', ReadGuard khác cùng lúc ở hai chỗ: "
        "phạm vi (từng báo cáo so với mọi báo cáo) và cách bỏ (hoàn tác theo sự kiện so với bỏ dòng). Bảng "
        "này không tách được phần nào tạo ra khác biệt."
    )
    parts.append(_kl("bang2"))
    for i, (nh, ten) in enumerate(LOAI, 1):
        parts.append(
            f"**Bảng 2b.{i}.** {ten}: bỏ bớt thành phần\n\n"
            + _bang_cach(so, nh, D.ABLATION, "gate_revert_event", ti_le=False)
        )
    parts.append(
        "*Chú thích Bảng 2b:* Bộ 16 báo cáo chỉ có một báo cáo đọc cột lỗi mà không nhạy với lỗi "
        "(nonreturned_lines với l_returnflag), nên ở τ = 0 phép thử độ nhạy gần như không có dịp hoạt động. "
        "Giá trị của nó được kiểm ở thí nghiệm 3c."
    )
    parts.append(_kl("bang2b"))
    return "\n\n".join(parts)


def sec_tn3(so: So) -> str:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    parts = ["## 5. Thí nghiệm 3: Khi nào ReadGuard hết tốt?"]
    # 3a
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.5))
    rows = []
    for ax, m in zip(axes, ("do_cu", "sai_so"), strict=True):
        for c, st in (("cb_branch", "b:o"), ("gate_revert_event", "g-s")):
            mc = [so.tb(f"tn3a_w{w}", c, m) for w in W_3A]
            ax.errorbar(
                W_3A,
                [x for x, _ in mc],
                yerr=[e if e == e else 0 for _, e in mc],
                fmt=st,
                label=D.CACH[c],
                capsize=3,
            )
        ax.set_xlabel("W (lô chờ sửa = độ dài lỗi)")
        ax.set_ylabel(TEN[m])
        ax.set_xticks(W_3A)
        ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(HINH / "hinh2_theo_W.png", dpi=130)
    plt.close(fig)
    for w in W_3A:
        nh = f"tn3a_w{w}"
        rows.append(
            [w]
            + [
                fmt(so.tb(nh, c, m), m)
                for m in ("do_cu", "sai_so")
                for c in ("cb_branch", "gate_revert_event")
            ]
            + [
                fmt(so.hieu(nh, "gate_revert_event", "cb_branch", m), m, sign=True)
                for m in ("do_cu", "sai_so")
            ]
        )
    parts.append(
        "### 3a. Thời gian chờ sửa W\n\nLỗi × 1000, W cố định, S rút theo seed, 40 lô. "
        "**Hình 2.** ![Hình 2](hinh_thuc_nghiem/hinh2_theo_W.png)\n\nSố của Hình 2:\n\n"
        + _table(
            [
                "W",
                "Độ cũ: CB",
                "Độ cũ: ReadGuard",
                "Sai số: CB",
                "Sai số: ReadGuard",
                "Hiệu độ cũ (RG − CB)",
                "Hiệu sai số (RG − CB)",
            ],
            rows,
        )
        + "\n\nW vừa là độ dài lỗi vừa là thời gian chờ sửa, nên hình không tách được ảnh hưởng của hai yếu tố."
    )
    parts.append(_kl("hinh2"))
    # 3b
    ms3 = ("so_sai_hien_thi", "so_sai_khong_nhan")
    head = ["Mức phát hiện"] + [
        f"{D.CACH[c]}: {'hiển thị' if m == ms3[0] else 'không nhãn'}" for c in CACH4 for m in ms3
    ]
    rows = [[ten] + [fmt(so.tb(nh, c, m), m) for c in CACH4 for m in ms3] for nh, ten in MUC_3B]
    diff = [
        [ten] + [fmt(so.hieu(nh, "gate_revert_event", "cb_branch", m), m, sign=True) for m in ms3]
        for nh, ten in MUC_3B
    ]
    parts.append(
        "### 3b. Chất lượng phát hiện\n\nLỗi đổi đơn vị. Bốn mức đầu: mỗi cặp liền nhau chỉ khác một yếu tố. Hai mức gx "
        "(thêm sau khi chạy, mục 10 của kế hoạch) chỉ khác mức luật cùng hệ số ở cách cài bộ phát hiện (Great Expectations). "
        "**Bảng 3.** Số sai hiển thị và số sai không nhãn.\n\n"
        + _table(head, rows)
        + "\n\nHiệu ReadGuard − circuit breaker (theo cặp seed):\n\n"
        + _table(["Mức phát hiện", "Số sai hiển thị", "Số sai không nhãn"], diff)
    )
    parts.append(_kl("bang3"))
    # 3c
    nh = "tn2_null_spike"
    ms = ("do_cu", "so_sai_hien_thi", "so_sai_khong_nhan")
    rows = [
        [f"ReadGuard, τ = {t:g}"] + [fmt(so.tb(nh, "gate_revert_event", m, t), m) for m in ms]
        for t in TAU_3C
    ]
    rows += [
        [D.CACH[c] + " (không dùng τ)"] + [fmt(so.tb(nh, c, m), m) for m in ms] for c in CACH4[:3]
    ]
    rows += [
        [f"*ReadGuard τ = {t:g} − CB*"]
        + [fmt(so.hieu(nh, "gate_revert_event", "cb_branch", m, t, 0.0), m, True) for m in ms]
        for t in TAU_3C
    ]
    parts.append(
        "### 3c. Mức lệch cho phép τ (lỗi NULL)\n\nτ là dung sai do chủ báo cáo chọn; chỉ ReadGuard đổi theo "
        "τ. Độ đo dùng ε = 1% cố định nên so được giữa các mức τ. **Bảng 4.**\n\n"
        + _table(["Cách"] + [TEN[m] for m in ms], rows)
    )
    parts.append(_kl("bang4"))
    return "\n\n".join(parts)


def tlc_bang(cap: pd.DataFrame) -> pd.DataFrame:
    rows = []
    vuot = cap.lech_hien.map(D._gt)
    cap = cap.assign(vuot=vuot, ct=cap["mode"].isin(["hold", "pin", "clean", "drop"]))
    for (bt, cach, tau), g in cap.groupby(["bien_the", "cach", "tau"], sort=False):
        pv = g[g.pham_vi]
        rows.append(
            {
                "bien_the": bt,
                "cach": cach,
                "tau": tau,
                "cu": int((g.read_batch < g.batch).sum()),
                "can_thiep": int(g.ct.sum()),
                "che": int((g.ct & g.vuot).sum()),
                "sai_hien_thi": int(pv.vuot.sum()),
                "sai_khong_nhan": int((pv.vuot & ~pv.labeled).sum()),
            }
        )
    return pd.DataFrame(rows)


def sec_tlc(runs: Path) -> tuple[str, pd.DataFrame]:
    p = runs / "tlc" / "cap_tlc.parquet"
    t = tlc_bang(pd.read_parquet(p))
    t.to_csv(runs / "tlc" / "bang5.csv", index=False)
    head = [
        "Cách",
        "Cặp hiện số cũ",
        "Cặp bị can thiệp",
        "Cặp che thay đổi hợp lệ",
        "Số sai hiển thị",
        "Số sai không nhãn",
    ]
    parts = [
        "## 6. Ví dụ dữ liệu thật: NYC TLC",
        "Mẫu 1/20, 35 lô theo tuần, 8 báo cáo (ngưỡng 0,01 đặt từ M15), bộ phát hiện theo luật. Đáp án = dữ liệu "
        "có thay đổi (mã hãng mới hợp lệ). Cặp (báo cáo, lô ≥ 1); số sai tính trên các báo cáo đọc cột của sự "
        "cố (lineage). Một lần chạy, không có KTC. Số: `bench/runs/thuc_nghiem/tlc/bang5.csv`.",
    ]
    for bt, ten in (
        ("truoc", "trước khi người vận hành xác nhận"),
        ("sau", "người vận hành xác nhận sau 2 lô"),
    ):
        rows = []
        for c in CACH4:
            for tau in (0.01, 0.0) if c == "gate_revert_event" else (0.01,):
                r = t[(t.bien_the == bt) & (t.cach == c) & (t.tau == tau)].iloc[0]
                ten_c = D.CACH[c] + (f", τ = {tau:g}" if c == "gate_revert_event" else "")
                rows.append([ten_c, r.cu, r.can_thiep, r.che, r.sai_hien_thi, r.sai_khong_nhan])
        parts.append(f"**Bảng 5 ({ten}).**\n\n" + _table(head, rows))
    parts.append(
        "*Chú thích Bảng 5:* τ = 0,01 ở đây là ngoại lệ duy nhất của quy tắc τ = 0; τ chỉ ảnh hưởng tới "
        "ReadGuard."
    )
    parts.append(_kl("bang5"))
    return "\n\n".join(parts), t


def sec_quy_tac(so: So) -> str:
    rows = []
    for nh, ten in LOAI:
        for m, ten_m in (
            ("do_cu", "độ cũ thấp hơn"),
            ("can_thiep_nham_tong", "can thiệp nhầm (tổng) ít hơn"),
        ):
            d = so.hieu(nh, "gate_revert_event", "cb_branch", m)
            rows.append([f"TN2, {ten}", ten_m, fmt(d, m, True), ket_luan_rule_thap_hon(d)])
        d = so.hieu(nh, "gate_revert_event", "cb_branch", "so_sai_khong_nhan")
        ok = d[0] == d[0] and d[0] + (d[1] if d[1] == d[1] else 0.0) <= 0.5
        rows.append(
            [
                f"TN2, {ten}",
                "số sai không nhãn không nhiều hơn (cận trên ≤ 0,5)",
                fmt(d, "so_sai_khong_nhan", True),
                "đúng" if ok else "không kết luận được",
            ]
        )
    for m in ("do_cu", "sai_so"):
        ds = [so.hieu(f"tn3a_w{w}", "gate_revert_event", "cb_branch", m)[0] for w in W_3A]
        ok = all(a == a for a in ds) and all(b < a for a, b in zip(ds, ds[1:], strict=False))
        rows.append(
            [
                "3a",
                f"hiệu {TEN[m].lower()} (RG − CB) giảm dần qua W = 2, 5, 10, 20",
                ", ".join(f"{x:+.{_dec(m)}f}" for x in ds),
                "đúng" if ok else "không kết luận được",
            ]
        )
    ok3b = []
    for nh in ("tn3b_recall05", "tn3b_luat_x2"):
        x, c = so.hieu(nh, "gate_revert_event", "cb_branch", "so_sai_khong_nhan")
        c = c if c == c else 0.0
        ok3b.append(x == x and (x - c <= 0 <= x + c or x - c > 0))
        rows.append(
            [
                "3b",
                f"mất lợi thế ở {dict(MUC_3B)[nh]}: KTC hiệu số sai không nhãn chứa 0 hoặc RG tệ hơn",
                fmt((x, c), "so_sai_khong_nhan", True),
                "đúng" if ok3b[-1] else "không đúng ở mức này",
            ]
        )
    rows.append(
        [
            "3b",
            "tổng hợp (đúng nếu đúng ở recall 0,5 HOẶC luật × 2)",
            "",
            "đúng" if any(ok3b) else "không kết luận được",
        ]
    )
    return (
        "## 7. Kết luận theo quy tắc của kế hoạch (mục 8)\n\nHiệu = ReadGuard − circuit breaker theo cặp seed, "
        "± nửa KTC 95%. Kết luận tính tự động từ số, không chỉnh tay.\n\n"
        + _table(["Thí nghiệm", "Giả thuyết", "Hiệu", "Kết luận"], rows)
    )


def sec_thua(so: So, tlc: pd.DataFrame) -> str:
    """Mọi ô ReadGuard tệ hơn một cách khác với KTC 95% của hiệu không chứa 0 (tự động, không lọc tay)."""
    items = []
    nhanhs = [n.id for n in NHANH]
    for nh in nhanhs:
        taus = TAU_3C if nh == "tn2_null_spike" else [0.0]
        others = [
            c
            for c in (CACH4 + (["lin_clean", "hyp_pin"] if nh.startswith("tn2_") else []))
            if c != "gate_revert_event"
        ]
        for t in taus:
            for c in others:
                for m in METRICS:
                    x, ci = so.hieu(nh, "gate_revert_event", c, m, t, 0.0)
                    if x != x:
                        continue
                    lo = x - (ci if ci == ci else 0.0)
                    if lo > 0:
                        items.append(
                            f"`{nh}`, τ = {t:g}: {TEN[m]} của ReadGuard cao hơn "
                            f"{D.CACH.get(c) or D.ABLATION.get(c)} ({fmt((x, ci), m, True)})"
                        )
    tl = []
    for bt in ("truoc", "sau"):
        for tau in (0.01, 0.0):
            g = tlc[
                (tlc.bien_the == bt) & (tlc.cach == "gate_revert_event") & (tlc.tau == tau)
            ].iloc[0]
            for c in CACH4[:3]:
                o = tlc[(tlc.bien_the == bt) & (tlc.cach == c)].iloc[0]
                for k, ten in (
                    ("cu", "cặp hiện số cũ"),
                    ("can_thiep", "cặp bị can thiệp"),
                    ("che", "cặp che thay đổi hợp lệ"),
                    ("sai_hien_thi", "số sai hiển thị"),
                    ("sai_khong_nhan", "số sai không nhãn"),
                ):
                    if g[k] > o[k]:
                        tl.append(
                            f"TLC, {TEN_BT[bt]}, τ = {tau:g}: {ten} của ReadGuard {g[k]} > {D.CACH[c]} {o[k]}"
                        )
    return (
        "## 8. Chỗ ReadGuard thua\n\nLiệt kê tự động, không lọc tay: mọi ô mà ReadGuard tệ hơn một cách khác "
        "(gồm cả hai bản bỏ bớt thành phần) với KTC 95% của hiệu theo cặp seed nằm hẳn trên 0. Mọi độ đo ở đây "
        "thấp hơn là tốt hơn.\n\n"
        + ("\n".join(f"- {s}" for s in items) or "- (không có ô nào)")
        + "\n\n**TLC** (một lần chạy, không có KTC: liệt kê mọi ô ReadGuard có số lớn hơn):\n\n"
        + ("\n".join(f"- {s}" for s in tl) or "- (không có ô nào)")
    )


def sec_thay_doi() -> str:
    s = KE_HOACH.read_text(encoding="utf-8")
    i = s.find("## 10. Thay đổi so với kế hoạch")
    body = s[i:].split("\n", 1)[1].strip() if i >= 0 else "(không tìm thấy mục 10)"
    return (
        "## 9. Thay đổi so với kế hoạch\n\nChép nguyên mục 10 của `KE_HOACH_THUC_NGHIEM.md`:\n\n"
        + body
    )


def viet_bao_cao(runs: Path, out: Path) -> Path:
    from bench.report import _git

    so = So(runs)
    cap = pd.read_parquet(runs / "cap.parquet")
    tlc_md, tlc = sec_tlc(runs)
    head = (
        "# Báo cáo thực nghiệm ReadGuard\n\n"
        f"Sinh bằng `python -m bench thuc_nghiem` lúc {datetime.now():%Y-%m-%d %H:%M}, commit {_git()}. Kế hoạch: "
        "`KE_HOACH_THUC_NGHIEM.md` (đã khóa). Mọi số truy được về `bench/runs/thuc_nghiem/`: `cap.parquet` (mọi cặp "
        "báo cáo × lô trong cửa sổ), `chi_so_seed.parquet` (chỉ số theo seed), `ti_le.parquet`, `hinh1.csv`, "
        "`tlc/cap_tlc.parquet`, `tlc/bang5.csv`.\n\n"
        "## 1. Thiết lập\n\n"
        f"TPC-H SF 0,1, `lineitem`, 20 seed; S ∈ {{5..15}}, W ∈ {{3, 5, 8}} rút theo seed; rate = 0,3; ε = 1%. "
        f"Nhãn báo cáo: `bench/nhan_bao_cao.yaml`. Số (nhánh × seed) đã đo: {so.df.groupby(['nhanh', 'seed']).ngroups}.\n\n"
        "## 2. Độ đo\n\nNhư mục 2 của kế hoạch: độ cũ, can thiệp nhầm (CTN, tách ba loại + tổng), số sai hiển thị, "
        "số sai không nhãn, sai số; ε = 1%, không dùng τ."
    )
    body = [
        head,
        sec_tn1(runs, cap),
        sec_tn2(so),
        sec_tn3(so),
        tlc_md,
        sec_quy_tac(so),
        sec_thua(so, tlc),
        sec_thay_doi(),
    ]
    out.write_text("\n\n".join(body) + "\n", encoding="utf-8")
    return out


def main(
    runs: Path = RUNS,
    out: Path = OUT,
    jobs: int = 2,
    sf: float | None = None,
    seeds=None,
    chi_bao_cao: bool = False,
    log=print,
) -> int:
    seeds = list(SEEDS if seeds is None else seeds)
    runs.mkdir(parents=True, exist_ok=True)
    if not chi_bao_cao:
        chay_tat_ca(runs, jobs, sf, seeds, log)
        do_tat_ca(runs, jobs, seeds, log)
        chay_tlc(runs, log)
    viet_bao_cao(runs, out)
    log(f"Đã ghi {out}")
    return 0


__all__ = ["BY_ID", "main"]
