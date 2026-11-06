"""Báo cáo benchmark chi tiết dạng Markdown, theo MẪU CỐ ĐỊNH (`python -m cg report`).

Mọi mục, bảng, hàng và cột luôn có mặt, đúng thứ tự, kể cả khi chưa có dữ liệu (ô ghi "—"). Cách định dạng số cố
định theo loại chỉ số. Nhờ vậy hai lần đo khác nhau cho hai file so sánh được từng dòng. Số liệu (trừ thời gian
chạy) tất định theo seed.
"""

from __future__ import annotations

import math
import os
import platform
import subprocess
from datetime import datetime
from pathlib import Path

import pandas as pd

from cg.bench.configs import base_new_value, base_unit, variants
from cg.bench.plots import DEFAULT, load_summary

STRATS = ["nothing", "alert_only", "cb_single", "cb_branch", "pin_only", "gate_drop", "gate_revert"]
STRAT_VI = {
    "nothing": "Không làm gì",
    "alert_only": "Chỉ cảnh báo",
    "cb_single": "Circuit breaker một điểm",
    "cb_branch": "Circuit breaker từng nhánh",
    "pin_only": "Chỉ ghim snapshot",
    "gate_drop": "Cổng + loại dòng (drop)",
    "gate_revert": "Cổng + hoàn tác (đề tài)",
}
DRIFTS = [("base_new_value", "new_value (`l_returnflag` = 'X')"),
          ("base_unit", "unit (`l_extendedprice` × 1000)"),
          ("new_value__type_null_spike", "null_spike (`l_discount` = NULL)")]
MAIN_METRICS = ["err_mean", "err_max", "staleness_mean", "unnecessary_holds", "wrong_releases",
                "wrong_unlabeled", "hold_precision", "hold_recall", "hold_f1", "range_coverage",
                "pin_fallback_rate"]
DECIMALS = {
    "err_mean": 4, "err_max": 4, "staleness_mean": 2, "unnecessary_holds": 1, "wrong_releases": 1,
    "wrong_unlabeled": 1, "hold_precision": 3, "hold_recall": 3, "hold_f1": 3, "range_coverage": 3,
    "pin_fallback_rate": 3, "n_held": 1, "n_affected": 1, "mark_precision": 3, "mark_recall": 3,
    "storage_ratio": 3, "storage_ratio_rows": 3, "run_seconds": 1,
}


def _dec(metric: str) -> int:
    base = metric.removesuffix("_all")
    if base.startswith("cost_ms"):
        return 1
    return DECIMALS.get(base, 3)


def fmt(mean: float, ci: float, metric: str, with_ci: bool = True) -> str:
    if mean is None or (isinstance(mean, float) and math.isnan(mean)):
        return "—"
    d = _dec(metric)
    s = f"{mean:.{d}f}"
    if with_ci and ci == ci and ci is not None and not math.isnan(ci):
        s += f" ± {ci:.{d}f}"
    return s


class Data:
    def __init__(self, runs: Path) -> None:
        self.runs = Path(runs)
        self.cache: dict[str, pd.DataFrame | None] = {}

    def summ(self, cid: str) -> pd.DataFrame | None:
        if cid not in self.cache:
            self.cache[cid] = load_summary(self.runs, cid)
        return self.cache[cid]

    def get(self, cid: str, metric: str, strategy: str, **over) -> tuple[float, float]:
        df = self.summ(cid)
        if df is None:
            return math.nan, math.nan
        p = {**DEFAULT, **over}
        m = df[(df.metric == metric) & (df.strategy == strategy)]
        if strategy == "_run":
            m = m
        else:
            for k, v in p.items():
                m = m[m[k] == v]
        if m.empty:
            return math.nan, math.nan
        return float(m.iloc[0]["mean"]), float(m.iloc[0]["ci95"])

    def cell(self, cid: str, metric: str, strategy: str, with_ci: bool = True, **over) -> str:
        m, c = self.get(cid, metric, strategy, **over)
        return fmt(m, c, metric, with_ci)

    def per_seed(self, cid: str) -> pd.DataFrame | None:
        p = self.runs / cid / "metrics.csv"
        return pd.read_csv(p) if p.exists() else None

    def run_cfg(self):
        """Cấu hình thật của lần chạy (config.yaml đầu tiên tìm thấy), để nhãn SF / số lô đúng thực tế."""
        from cg.config import load_config

        for p in sorted(self.runs.glob("*/seed=*/config.yaml")):
            return load_config(p)
        return base_new_value()

    def parallel(self) -> str:
        p = self.runs / "run_all.log"
        if p.exists():
            first = p.read_text(encoding="utf-8").splitlines()[:1]
            if first and "tiến trình" in first[0]:
                return first[0].split(",", 1)[1].strip()
        return "—"

    def traces(self, cid: str) -> pd.DataFrame | None:
        frames = []
        d = self.runs / cid
        for p in sorted(d.glob("seed=*/trace.parquet")) if d.exists() else []:
            t = pd.read_parquet(p)
            t["seed"] = int(p.parent.name.split("=")[1])
            frames.append(t)
        return pd.concat(frames, ignore_index=True) if frames else None

    def seeds_done(self, cid: str) -> int:
        d = self.runs / cid
        return sum(1 for p in d.glob("seed=*") if (p / "metrics.parquet").exists()) if d.exists() else 0


def _table(header: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(out)


def _git() -> str:
    try:
        h = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                           check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "cg", "reports", "configs"],
                               capture_output=True, text=True, check=True).stdout.strip()
        return h + (" (có thay đổi chưa commit trong cg/, reports/, configs/)" if dirty else "")
    except Exception:  # noqa: BLE001
        return "—"


def _cpu() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return f"{line.split(':', 1)[1].strip()} × {os.cpu_count()} luồng"
    except OSError:
        pass
    return f"{platform.processor() or '—'} × {os.cpu_count()} luồng"


def _ram() -> str:
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal"):
                return f"{int(line.split()[1]) / 1024 / 1024:.1f} GB"
    except OSError:
        pass
    return "—"


def _versions() -> str:
    import duckdb
    import numpy
    import sqlglot

    return (f"Python {platform.python_version()} · DuckDB {duckdb.__version__} · "
            f"sqlglot {sqlglot.__version__} · pandas {pd.__version__} · numpy {numpy.__version__}")


# ---- các mục ------------------------------------------------------------------------------------
def sec_info(d: Data, ids: list[str]) -> str:
    n_seeds = len(base_new_value().seeds)
    done_cfg = sum(1 for c in ids if d.seeds_done(c) == n_seeds)
    done_runs = sum(d.seeds_done(c) for c in ids)
    secs = []
    for c in ids:
        ps = d.per_seed(c)
        if ps is not None:
            secs += list(ps[(ps.strategy == "_run") & (ps.metric == "run_seconds")].value)
    total = f"{sum(secs):,.0f}" if secs else "—"
    avg = f"{sum(secs) / len(secs):.1f} / {max(secs):.1f}" if secs else "—"
    rows = [
        ["Thời điểm sinh báo cáo", datetime.now().strftime("%Y-%m-%d %H:%M")],
        ["Commit git", _git()],
        ["Phần mềm", _versions()],
        ["Máy", f"{_cpu()}, RAM {_ram()}"],
        ["Cấu hình đã chạy đủ seed / dự kiến", f"{done_cfg} / {len(ids)}"],
        ["Lần chạy (cấu hình × seed) đã xong / dự kiến", f"{done_runs} / {len(ids) * n_seeds}"],
        ["Tổng thời gian chạy, cộng mọi lần chạy (giây)", total],
        [f"Một lần chạy SF {d.run_cfg().sf:g} × {d.run_cfg().n_batches} lô: trung bình / lớn nhất (giây)",
         avg],
        ["Chạy song song", d.parallel()],
        ["Lệnh tái lập", "`python -m cg gen-configs && python -m cg run-all --configs configs "
                         "--jobs 4 && python -m cg plot && python -m cg report`"],
    ]
    return "## 0. Thông tin lần đo\n\n" + _table(["Mục", "Giá trị"], rows)


def sec_setup(d: Data) -> str:
    nv, un = base_new_value(), base_unit()
    real = d.run_cfg()
    nv.sf, nv.n_batches = real.sf, real.n_batches
    rows = [
        ["Dữ liệu", f"TPC-H SF {nv.sf} (DuckDB `dbgen`), {nv.n_batches} lô thay đổi sau lô 0; mỗi lô "
                    f"xóa và chèn {nv.stream.rf_frac:g}·N0 đơn, cập nhật theo `update_frac` = "
                    f"{nv.stream.update_frac:g}"],
        ["Seed", f"{len(nv.seeds)} seed ({nv.seeds[0]}–{nv.seeds[-1]}), hai luồng sạch/bẩn cùng seed"],
        ["Drift gốc new_value", f"`l_returnflag`: 'R' → 'X', lô {nv.drift.start_batch}–"
                                f"{nv.drift.start_batch + nv.drift.duration - 1}, rate {nv.drift.rate:g}"],
        ["Drift gốc unit", f"`l_extendedprice` × {un.drift.factor:g}, lô {un.drift.start_batch}–"
                           f"{un.drift.start_batch + un.drift.duration - 1}, rate {un.drift.rate:g}"],
        ["Drift phụ null_spike", "`l_discount` = NULL, lô 20–24, rate 0.1"],
        ["Bộ phát hiện mặc định", "Oracle, event_precision = event_recall = 1.0"],
        ["Báo cáo", "16 báo cáo (`reports/*.yaml`), 3 dashboard: sales, finance, ops"],
        ["Tham số replay mặc định", "tau = 0, refresh_every = 1, batch_fp = 0, batch_fn = 0, "
                                    "hyp_set = default"],
        ["Cửa sổ đánh giá", "từ start_batch của drift tới lô cuối có sự cố mở, cộng 5 lô "
                            "(cắt ở lô cuối). Hậu tố `_all`: lô 1–100"],
        ["Hạn giữ", "N_MAX_HOLD = 48 lô: cổng giữ quá 48 lô thì chuyển sang `warn` (§8.4)"],
        ["Khoảng tin cậy", "trung bình ± nửa độ rộng KTC 95% t-Student qua các seed"],
    ]
    strat = [[f"`{s}`", STRAT_VI[s], d] for s, d in [
        ("nothing", "luôn `full`, không nhãn"),
        ("alert_only", "`full`; có nhãn nếu báo cáo đọc cột của sự cố đang mở"),
        ("cb_single", "có sự cố mở → mọi báo cáo giữ kết quả lần trước"),
        ("cb_branch", "báo cáo đọc cột của sự cố → giữ kết quả lần trước"),
        ("pin_only", "báo cáo đọc cột của sự cố → `full` ở lô start_batch − 1"),
        ("gate_drop", "cổng §8.4, chế độ `clean` dùng biến thể `drop`"),
        ("gate_revert", "cổng §8.4 đầy đủ (khung nhìn sạch hoàn tác)"),
    ]]
    metr = [[f"`{m}`", t] for m, t in [
        ("err_mean / err_max", "trung bình / lớn nhất của deviation(hiển thị, đáp án) trên các báo cáo "
                               "bị ảnh hưởng thật ít nhất một lần trong cửa sổ"),
        ("staleness_mean", "trung bình B − lô dữ liệu đang hiển thị"),
        ("unnecessary_holds", "số cặp (báo cáo, lô) bị giữ (clean, pin, giữ của CB) mà không bị ảnh "
                              "hưởng thật"),
        ("wrong_releases", "số cặp không giữ, bị ảnh hưởng thật, và không ở chế độ warn"),
        ("wrong_unlabeled", "số cặp hiển thị lệch đáp án quá tau mà không có nhãn"),
        ("hold_precision / recall / f1", "của quyết định giữ so với nhãn bị ảnh hưởng thật"),
        ("range_coverage", "tỉ lệ cặp pass/clean mà đáp án nằm trong [min, max] (scalar, grouped)"),
        ("pin_fallback_rate", "tỉ lệ cặp bị giữ mà chế độ là pin"),
        ("mark_precision / recall", "đánh dấu sự kiện nghi lỗi so với nhãn thật"),
        ("cost_ms_per_batch", "ms mỗi lô theo phase"),
        ("storage_ratio", "byte parquet của `dirty_lineitem_log` / `dirty_cur_lineitem`"),
    ]]
    return ("## 1. Thiết lập thí nghiệm\n\n" + _table(["Mục", "Giá trị"], rows)
            + "\n\n**Chiến lược so sánh (§11.2)**\n\n" + _table(["Mã", "Tên", "Ở mỗi lô làm mới"], strat)
            + "\n\n**Chỉ số (§11.4)**\n\n" + _table(["Chỉ số", "Định nghĩa"], metr))


def sec_main(d: Data) -> str:
    parts = ["## 2. Bảng chính: tham số mặc định, cửa sổ đánh giá"]
    for i, (cid, name) in enumerate(DRIFTS, 1):
        rows = [[STRAT_VI[s]] + [d.cell(cid, m, s) for m in MAIN_METRICS] for s in STRATS]
        parts.append(f"### 2.{i} {name} · cấu hình `{cid}` · {d.seeds_done(cid)} seed\n\n"
                     + _table(["Chiến lược"] + MAIN_METRICS, rows))
    keys = ["err_mean", "staleness_mean", "unnecessary_holds", "wrong_releases", "wrong_unlabeled"]
    for i, (cid, name) in enumerate(DRIFTS, len(DRIFTS) + 1):
        rows = [[STRAT_VI[s]] + [d.cell(cid, m + "_all", s) for m in keys] for s in STRATS]
        parts.append(f"### 2.{i} {name} · toàn bộ lô 1–100\n\n"
                     + _table(["Chiến lược"] + [k + "_all" for k in keys], rows))
    return "\n\n".join(parts)


MODES = ["full", "pass", "clean", "pin", "hold", "warn"]
MODE_STRATS = ["cb_branch", "pin_only", "gate_drop", "gate_revert"]


def _window(runs: Path, cid: str, seed: int, start: int, n: int, dur: int) -> tuple[int, int]:
    p = Path(runs) / cid / f"seed={seed}" / "incidents.parquet"
    if not p.exists():
        return start, n
    inc = pd.read_parquet(p)
    opened = inc[inc.end_batch.isna()].batch
    last = int(opened.max()) if len(opened) else start + dur - 1
    return start, min(n, max(last, start) + 5)


def _affected_pairs(d: Data, cid: str) -> pd.DataFrame | None:
    """Vết tham số mặc định, chỉ các cặp trong cửa sổ của các báo cáo bị ảnh hưởng thật ít nhất một lần
    (bị ảnh hưởng thật ở tau = 0 ⇔ chiến lược `nothing` hiển thị lệch đáp án)."""
    tr = d.traces(cid)
    if tr is None:
        return None
    cfg = d.run_cfg()
    from cg.config import load_config

    p = next(iter(sorted((d.runs / cid).glob("seed=*/config.yaml"))), None)
    if p is not None:
        cfg = load_config(p)
    parts = []
    for seed, g in tr.groupby("seed"):
        w0, w1 = _window(d.runs, cid, int(seed), cfg.drift.start_batch, cfg.n_batches,
                         cfg.drift.duration)
        g = g[(g.batch >= w0) & (g.batch <= w1)]
        nothing = g[g.strategy == "nothing"]
        aff = set(nothing[nothing.err > 1e-9].report_id)
        parts.append(g[g.report_id.isin(aff)].assign(w0=w0))
    return pd.concat(parts, ignore_index=True) if parts else None


def _mean_ci(vals: list[float]) -> tuple[float, float]:
    from cg.bench.metrics import t975

    v = [x for x in vals if x == x]
    if not v:
        return math.nan, math.nan
    m = sum(v) / len(v)
    if len(v) < 2:
        return m, math.nan
    sd = (sum((x - m) ** 2 for x in v) / (len(v) - 1)) ** 0.5
    return m, t975(len(v) - 1) * sd / math.sqrt(len(v))


def split_hold(d: Data, cid: str, strat: str) -> tuple[tuple, tuple]:
    """err_mean trước mốc hạn giữ (lô start … start+47) và từ mốc trở đi, trung bình ± KTC qua seed."""
    from cg.gate.decide import N_MAX_HOLD

    a = _affected_pairs(d, cid)
    if a is None:
        return (math.nan, math.nan), (math.nan, math.nan)
    a = a[a.strategy == strat]
    before, after = [], []
    for _, g in a.groupby("seed"):
        cut = g.w0.iloc[0] + N_MAX_HOLD
        b, f = g[g.batch < cut].err, g[g.batch >= cut].err
        before.append(float(b.mean()) if len(b) else math.nan)
        after.append(float(f.mean()) if len(f) else math.nan)
    return _mean_ci(before), _mean_ci(after)


def sec_modes(d: Data) -> str:
    parts = ["## 2b. Sai số theo chế độ hiển thị và theo mốc hạn giữ (vết từng lô, tham số mặc định)",
             "Chỉ tính các cặp (báo cáo, lô) trong cửa sổ đánh giá của các báo cáo bị ảnh hưởng thật ít nhất "
             "một lần (cùng tập với err_mean). Ô dạng `số cặp trung bình mỗi seed · err trung bình`."]
    for i, (cid, name) in enumerate(DRIFTS, 1):
        a = _affected_pairs(d, cid)
        rows = []
        for s in MODE_STRATS:
            cells = []
            for m in MODES:
                if a is None:
                    cells.append("—")
                    continue
                g = a[(a.strategy == s) & (a["mode"] == m)]
                if g.empty:
                    cells.append("—")
                    continue
                n = len(g) / a.seed.nunique()
                cells.append(f"{n:.1f} · {g.err.mean():.4f}")
            rows.append([STRAT_VI[s]] + cells)
        parts.append(f"### 2b.{i} Theo chế độ · {name}\n\n" + _table(["Chiến lược"] + MODES, rows))
    rows = []
    for cid, name in DRIFTS:
        for s in MODE_STRATS:
            (b, bc), (f, fc) = split_hold(d, cid, s)
            rows.append([name.split(" ")[0], STRAT_VI[s], fmt(b, bc, "err_mean"), fmt(f, fc, "err_mean")])
    parts.append("### 2b.4 Trước và sau mốc hạn giữ N_MAX_HOLD = 48 lô (tính từ start_batch)\n\n"
                 "Cổng chuyển báo cáo đang giữ sang `warn` (số mới, có cờ) khi giữ quá 48 lô; circuit "
                 "breaker và pin_only không có hạn giữ.\n\n"
                 + _table(["Drift", "Chiến lược", "err_mean trước mốc", "err_mean từ mốc"], rows))
    return "\n\n".join(parts)


def sec_quick(d: Data) -> str:
    """Đọc nhanh: câu theo mẫu, chỉ điền số và chiều so sánh (không diễn giải)."""
    lines = ["## 3. Đọc nhanh (câu theo mẫu, số lấy từ mục 2)"]
    for cid, name in DRIFTS:
        g = {m: d.get(cid, m, "gate_revert")[0] for m in MAIN_METRICS}
        c = {m: d.get(cid, m, "cb_branch")[0] for m in MAIN_METRICS}
        p = {m: d.get(cid, m, "pin_only")[0] for m in MAIN_METRICS}

        def cmp(a, b):
            if a != a or b != b:
                return "chưa so được"
            return "thấp hơn" if a < b else ("cao hơn" if a > b else "bằng")

        lines.append(
            f"- **{name}:** gate_revert có err_mean {fmt(g['err_mean'], math.nan, 'err_mean')}, "
            f"{cmp(g['err_mean'], c['err_mean'])} cb_branch ({fmt(c['err_mean'], math.nan, 'err_mean')}) và "
            f"{cmp(g['err_mean'], p['err_mean'])} pin_only ({fmt(p['err_mean'], math.nan, 'err_mean')}); "
            f"staleness_mean {fmt(g['staleness_mean'], math.nan, 'staleness_mean')} so với "
            f"{fmt(c['staleness_mean'], math.nan, 'staleness_mean')} của cb_branch; unnecessary_holds "
            f"{fmt(g['unnecessary_holds'], math.nan, 'unnecessary_holds')} so với "
            f"{fmt(c['unnecessary_holds'], math.nan, 'unnecessary_holds')} của cb_branch; wrong_releases "
            f"{fmt(g['wrong_releases'], math.nan, 'wrong_releases')}; wrong_unlabeled "
            f"{fmt(g['wrong_unlabeled'], math.nan, 'wrong_unlabeled')}; pin_fallback_rate "
            f"{fmt(g['pin_fallback_rate'], math.nan, 'pin_fallback_rate')}."
        )
        (gb, _), (ga, _) = split_hold(d, cid, "gate_revert")
        (cb, _), (ca, _) = split_hold(d, cid, "cb_branch")
        lines.append(
            f"  - Trước mốc hạn giữ 48 lô: err_mean gate_revert {fmt(gb, math.nan, 'err_mean')} so với "
            f"cb_branch {fmt(cb, math.nan, 'err_mean')} ({cmp(gb, cb)}); từ mốc trở đi: "
            f"{fmt(ga, math.nan, 'err_mean')} so với {fmt(ca, math.nan, 'err_mean')} ({cmp(ga, ca)})."
        )
    return "\n".join(lines)


def sec_ch1(d: Data) -> str:
    parts = ["## 4. CH1: giữ không cần thiết theo ngưỡng tau"]
    taus = [0.0, 0.01, 0.05]
    strats = ["cb_single", "cb_branch", "pin_only", "gate_drop", "gate_revert"]
    for i, (cid, name) in enumerate(DRIFTS, 1):
        rows = [[STRAT_VI[s]] + [d.cell(cid, "unnecessary_holds", s, tau=t) for t in taus]
                + [d.cell(cid, "wrong_releases", s, tau=t) for t in taus] for s in strats]
        hdr = (["Chiến lược"] + [f"unnecessary_holds, tau={t:g}" for t in taus]
               + [f"wrong_releases, tau={t:g}" for t in taus])
        parts.append(f"### 4.{i} {name}\n\n" + _table(hdr, rows))
    return "\n\n".join(parts)


def _sweep(d: Data, title: str, ids: list[tuple[str, str]], strats: list[str],
           metrics: list[str], **over) -> str:
    rows = []
    for label, cid in ids:
        for s in strats:
            rows.append([label, STRAT_VI[s], str(d.seeds_done(cid))]
                        + [d.cell(cid, m, s, **over) for m in metrics])
    return title + "\n\n" + _table(["Mức", "Chiến lược", "Seed"] + metrics, rows)


def sec_ch2(d: Data) -> str:
    parts = ["## 5. CH2: sai số và độ cũ khi lỗi kéo dài"]
    st = ["cb_branch", "pin_only", "gate_drop", "gate_revert"]
    m = ["err_mean", "err_max", "staleness_mean", "unnecessary_holds", "pin_fallback_rate"]
    for i, base in enumerate(("new_value", "unit"), 1):
        ids = [("duration = 1", f"{base}__duration_1"), ("duration = 5 (gốc)", f"base_{base}"),
               ("duration = 20", f"{base}__duration_20")]
        parts.append(_sweep(d, f"### 5.{i} Theo drift.duration · {base}", ids, st, m))
    rows = []
    for base in ("new_value", "unit"):
        for label, cid in (("0.0", f"{base}__update_frac_0"), ("0.3 (gốc)", f"base_{base}"),
                           ("0.7", f"{base}__update_frac_0.7")):
            a = d.get(cid, "err_mean", "gate_drop")
            b = d.get(cid, "err_mean", "gate_revert")
            diff = a[0] - b[0] if a[0] == a[0] and b[0] == b[0] else math.nan
            rows.append([base, label, str(d.seeds_done(cid)), fmt(*a, "err_mean"), fmt(*b, "err_mean"),
                         fmt(diff, math.nan, "err_mean")])
    parts.append("### 5.3 Loại dòng (drop) so với hoàn tác (revert) theo update_frac (CH2c)\n\n"
                 + _table(["Drift", "update_frac", "Seed", "err_mean gate_drop",
                           "err_mean gate_revert", "Hiệu drop − revert"], rows))
    m2 = ["err_mean", "unnecessary_holds", "wrong_releases", "pin_fallback_rate"]
    parts.append(_sweep(d, "### 5.4 Theo drift.rate · new_value", [
        ("rate = 0.05", "new_value__rate_0.05"), ("rate = 0.1 (gốc)", "base_new_value"),
        ("rate = 0.5", "new_value__rate_0.5"), ("rate = 1.0", "new_value__rate_1")],
        ["cb_branch", "gate_revert"], m2))
    parts.append(_sweep(d, "### 5.5 Theo drift.rate · unit", [
        ("rate = 0.1", "unit__rate_0.1"), ("rate = 0.5", "unit__rate_0.5"),
        ("rate = 1.0 (gốc)", "base_unit")], ["cb_branch", "gate_revert"], m2))
    parts.append(_sweep(d, "### 5.6 Theo hệ số đổi đơn vị · unit", [
        ("factor = 1.1", "unit__factor_1.1"), ("factor = 10", "unit__factor_10"),
        ("factor = 1000 (gốc)", "base_unit")], ["cb_branch", "pin_only", "gate_revert"],
        ["err_mean", "staleness_mean", "unnecessary_holds", "pin_fallback_rate"]))
    rows = []
    for cid, name in DRIFTS[:2]:
        for r in (1, 12, 48):
            for s in ("nothing", "cb_branch", "gate_revert"):
                rows.append([name.split(" ")[0], str(r), STRAT_VI[s]]
                            + [d.cell(cid, mm, s, refresh_every=r)
                               for mm in ("err_mean", "staleness_mean", "wrong_unlabeled")])
    parts.append("### 5.7 Theo refresh_every (replay)\n\n" + _table(
        ["Drift", "refresh_every", "Chiến lược", "err_mean", "staleness_mean", "wrong_unlabeled"], rows))
    return "\n\n".join(parts)


def sec_ch3(d: Data) -> str:
    parts = ["## 6. CH3: bộ phát hiện không hoàn hảo"]
    m = ["err_mean", "wrong_releases", "wrong_unlabeled", "unnecessary_holds", "pin_fallback_rate"]
    k = 1
    for base in ("new_value", "unit"):
        for axis in ("precision", "recall"):
            ids = [(f"{axis} = 1.0 (gốc)", f"base_{base}")] + [
                (f"{axis} = {lv:g}", f"{base}__{axis}_{lv:g}") for lv in (0.9, 0.7, 0.5)]
            parts.append(_sweep(d, f"### 6.{k} Theo event_{axis} · {base}", ids,
                                ["cb_branch", "gate_revert"], m))
            k += 1
    rows = []
    for cid, name in DRIFTS[:2]:
        for fp, fn in ((0.0, 0.0), (0.05, 0.0), (0.0, 0.05), (0.05, 0.05)):
            for s in ("alert_only", "cb_single", "cb_branch", "gate_revert"):
                rows.append([name.split(" ")[0], f"{fp:g}", f"{fn:g}", STRAT_VI[s]]
                            + [d.cell(cid, mm, s, batch_fp=fp, batch_fn=fn)
                               for mm in ("unnecessary_holds", "wrong_unlabeled", "err_mean")])
    parts.append(f"### 6.{k} Báo nhầm / bỏ sót cả lô (batch_fp, batch_fn; replay)\n\n" + _table(
        ["Drift", "batch_fp", "batch_fn", "Chiến lược", "unnecessary_holds", "wrong_unlabeled",
         "err_mean"], rows))
    k += 1
    rows = []
    for cid, name in DRIFTS:
        for hs in ("default", "no_truth"):
            rows.append([name.split(" ")[0], hs]
                        + [d.cell(cid, mm, "gate_revert", hyp_set=hs)
                           for mm in ("wrong_releases", "err_mean", "unnecessary_holds",
                                      "range_coverage")])
    parts.append(f"### 6.{k} Tập giả thuyết thiếu cách hiểu đúng (hyp_set = no_truth) · gate_revert\n\n"
                 + _table(["Drift", "hyp_set", "wrong_releases", "err_mean", "unnecessary_holds",
                           "range_coverage"], rows))
    k += 1
    rows = []
    for base in ("new_value", "unit"):
        for label, cid in (("oracle", f"base_{base}"), ("rules", f"{base}__detector_rules")):
            rows.append([base, label, str(d.seeds_done(cid)),
                         d.cell(cid, "mark_precision", "_run"), d.cell(cid, "mark_recall", "_run"),
                         d.cell(cid, "err_mean", "gate_revert"),
                         d.cell(cid, "wrong_unlabeled", "gate_revert"),
                         d.cell(cid, "pin_fallback_rate", "gate_revert")])
    parts.append(f"### 6.{k} RulesDetector so với oracle (CH4: đánh dấu dòng)\n\n" + _table(
        ["Drift", "Bộ phát hiện", "Seed", "mark_precision", "mark_recall", "err_mean gate_revert",
         "wrong_unlabeled gate_revert", "pin_fallback_rate gate_revert"], rows))
    return "\n\n".join(parts)


def sec_cost(d: Data) -> str:
    phases = ["gen", "apply", "detect", "run_full", "run_views", "run_hyp"]
    rows = []
    for cid, name in DRIFTS:
        rows.append([name.split(" ")[0]]
                    + [d.cell(cid, f"cost_ms_per_batch_{p}", "_run") for p in phases]
                    + [d.cell(cid, "cost_ms_per_batch", "_run"), d.cell(cid, "run_seconds", "_run"),
                       d.cell(cid, "storage_ratio", "_run"), d.cell(cid, "storage_ratio_rows", "_run")])
    return (f"## 7. Chi phí và lưu trữ (SF {d.run_cfg().sf:g}, DuckDB)\n\n"
            + _table(["Drift"] + [f"ms/lô {p}" for p in phases]
                     + ["ms/lô tổng", "giây/lần chạy", "storage_ratio (byte)", "storage_ratio (dòng)"],
                     rows)
            + f"\n\nThời gian đo khi nhiều lần chạy song song trên cùng máy ({d.parallel()}); "
              "không phải số đo khi chạy một mình.")


def sec_all(d: Data, ids: list[str]) -> str:
    cols = [("err_mean", "gate_revert"), ("err_mean", "cb_branch"), ("staleness_mean", "gate_revert"),
            ("staleness_mean", "cb_branch"), ("unnecessary_holds", "gate_revert"),
            ("unnecessary_holds", "cb_branch"), ("wrong_releases", "gate_revert"),
            ("wrong_unlabeled", "gate_revert"), ("pin_fallback_rate", "gate_revert")]
    rows = []
    for cid in ids:
        rows.append([f"`{cid}`", str(d.seeds_done(cid))]
                    + [d.cell(cid, m, s, with_ci=False) for m, s in cols]
                    + [d.cell(cid, "mark_precision", "_run", with_ci=False),
                       d.cell(cid, "mark_recall", "_run", with_ci=False)])
    hdr = ["Cấu hình", "Seed"] + [f"{m} ({s})" for m, s in cols] + ["mark_precision", "mark_recall"]
    return ("## 8. Toàn bộ cấu hình (tham số mặc định, trung bình qua seed, không ghi KTC)\n\n"
            + _table(hdr, rows))


def _oracle_perfect(cfg) -> bool:
    det = cfg.detector
    return det.kind == "oracle" and det.event_precision == 1.0 and det.event_recall == 1.0


def sec_invariants(d: Data) -> str:
    cfgs = [c for c in variants() if _oracle_perfect(c)]
    checks = {k: [0, 0, []] for k in ("wu", "wr", "pass", "uh", "lc")}
    for c in cfgs:
        ps = d.per_seed(c.id)
        if ps is None:
            continue
        m = ps[(ps.tau == 0) & (ps.refresh_every == 1) & (ps.batch_fp == 0) & (ps.batch_fn == 0)
               & (ps.hyp_set == "default")]
        for seed, g in m.groupby("seed"):
            v = {(r.strategy, r.metric): r.value for r in g.itertuples()}
            ok = all(v.get((s, "wrong_unlabeled_all"), 1) == 0
                     for s in ("cb_single", "cb_branch", "pin_only", "gate_drop", "gate_revert"))
            _tally(checks["wu"], ok, f"{c.id}/seed={seed}")
            _tally(checks["wr"], v.get(("gate_revert", "wrong_releases_all"), 1) == 0,
                   f"{c.id}/seed={seed}")
            _tally(checks["uh"], v.get(("gate_revert", "unnecessary_holds_all"), 1)
                   <= v.get(("cb_branch", "unnecessary_holds_all"), 0), f"{c.id}/seed={seed}")
        for sd in sorted((d.runs / c.id).glob("seed=*")):
            p = sd / "trace.parquet"
            if not p.exists():
                continue
            tr = pd.read_parquet(p)
            ok = bool((tr[tr["mode"] == "pass"].err <= 1e-9).all())
            _tally(checks["pass"], ok, f"{c.id}/{sd.name}")
            if c.drift.type == "new_value":
                t = tr[tr.strategy.isin(["cb_branch", "gate_revert"])
                       & tr.report_id.isin(["line_count", "orders_total"])]
                _tally(checks["lc"], set(t["mode"]) <= {"full"}, f"{c.id}/{sd.name}")
    names = {
        "wu": "wrong_unlabeled = 0 với cb_single, cb_branch, pin_only, gate_drop, gate_revert",
        "wr": "wrong_releases = 0 với gate_revert",
        "pass": "mọi cặp ở chế độ pass có deviation(hiển thị, đáp án) ≤ 1e-9",
        "uh": "unnecessary_holds(gate_revert) ≤ unnecessary_holds(cb_branch)",
        "lc": "line_count, orders_total không bao giờ bị giữ (cb_branch, gate_revert; drift new_value)",
    }
    rows = []
    for k, title in names.items():
        ok, bad, ex = checks[k]
        n = ok + bad
        status = "—" if n == 0 else ("ĐẠT" if bad == 0 else "KHÔNG ĐẠT")
        rows.append([title, str(n), str(bad), status, ", ".join(ex[:5]) or "—"])
    return ("## 9. Kiểm tra bất biến §11.5 trên dữ liệu benchmark\n\n"
            "Áp cho mọi cấu hình có oracle hoàn hảo, tham số replay mặc định (tau = 0, refresh_every = 1, "
            "batch_fp = batch_fn = 0, hyp_set = default), tính trên lô 1–100.\n\n"
            + _table(["Bất biến", "Số lần chạy được kiểm", "Số lần vi phạm", "Kết quả",
                      "Ví dụ vi phạm (tối đa 5)"], rows))


def _tally(slot, ok: bool, name: str) -> None:
    if ok:
        slot[0] += 1
    else:
        slot[1] += 1
        slot[2].append(name)


def sec_figures(runs: Path, out: Path) -> str:
    figs = [("CH1: unnecessary_holds theo tau", "ch1_unnecessary_holds_theo_tau"),
            ("CH2a: err_mean theo duration", "ch2a_err_mean_theo_duration"),
            ("CH2b: sai số từng lô, new_value, seed 0", "ch2b_sai_so_theo_lo_base_new_value"),
            ("CH2b: sai số từng lô, unit, seed 0", "ch2b_sai_so_theo_lo_base_unit"),
            ("CH2c: drop − revert theo update_frac", "ch2c_drop_tru_revert_theo_update_frac"),
            ("CH3: theo precision / recall", "ch3_theo_precision_recall"),
            ("Chi phí và lưu trữ", "chi_phi_va_luu_tru")]
    rows = []
    for title, name in figs:
        p = Path(runs) / "figures" / f"{name}.png"
        rel = os.path.relpath(p, Path(out).parent)
        rows.append([title, f"[{rel}]({rel})" if p.exists() else "— (chưa vẽ: `python -m cg plot`)"])
    return "## 10. Biểu đồ\n\n" + _table(["Biểu đồ", "File"], rows)


def sec_limits() -> str:
    items = [
        "Kết quả mặc định dùng bộ phát hiện oracle hoàn hảo nên là **cận trên**; mục 6 cho thấy kết quả khi "
        "bộ phát hiện báo nhầm, bỏ sót, hoặc dùng luật thống kê.",
        "Khung nhìn sạch (`clean`) làm số **thiếu** chứ không làm số **đúng**: dòng chưa từng có giá trị "
        "sạch bị loại, dòng bị đổi nghĩa quay về giá trị sạch trước đó. err_mean của gate_revert ở chế độ "
        "clean vì thế khác 0.",
        "Dòng bẩn nằm lại trong trạng thái sau cửa sổ drift (§5.4), nên với new_value và unit sự cố "
        "thường mở tới hết 100 lô; khi đó cổng chuyển sang `warn` sau N_MAX_HOLD = 48 lô và hiện số "
        "chưa kiểm chứng, còn circuit breaker giữ mãi. Điều này ảnh hưởng mạnh tới err_mean trên cửa sổ dài.",
        "Ngưỡng hạ `certainty` của oracle là p hoặc r < 0.9 (§7.2). Ở đúng mức r = 0.9, sự cố vẫn "
        "`exact`/`high` nên cổng chọn `clean`, nhưng khoảng 10% dòng lỗi không được đánh dấu vẫn nằm trong "
        "khung nhìn sạch: báo cáo nhóm theo cột lỗi có cả nhóm lạ, sai số có thể lên tới 1 mà vẫn mang nhãn "
        "đã làm sạch. Vì vậy ở mục 6, err_mean của cổng tại r = 0.9 có thể cao hơn tại r = 0.7 "
        "(khi đó cổng hạ xuống `pin`). Chế độ `clean` chỉ đúng khi bộ phát hiện đánh dấu đủ dòng lỗi.",
        "Với batch_fn > 0, một lô bị bỏ sót đưa báo cáo về `full` (không nhãn), nên chuỗi lô giữ liên tục "
        "bị cắt và mốc N_MAX_HOLD tính lại từ đầu; cổng vì thế ít sang `warn` hơn và err_mean có thể thấp "
        "hơn khi không bỏ sót. Circuit breaker thì ngược lại: ở lô bỏ sót nó làm mới ra số sai rồi giữ "
        "luôn số đó. So sánh ở mục 6.5 chịu ảnh hưởng của cả hai cơ chế này.",
        "Circuit breaker được dựng lại từ log theo đúng cơ chế (giữ kết quả lần làm mới trước), không chạy "
        "sản phẩm thương mại nào.",
        "Phép thử thay giả thuyết chỉ đảm bảo với các giả thuyết đã khai báo; mục 6 (hyp_set = no_truth) "
        "đo trường hợp thiếu cách hiểu đúng.",
        "Mỗi sự cố được xét riêng, không tổ hợp chéo giả thuyết giữa nhiều sự cố (§17).",
        "Dữ liệu là TPC-H có chèn lỗi; tập 16 báo cáo do đặc tả chọn. Thời gian đo trên một máy, chạy song song.",
    ]
    return "## 11. Giới hạn của kết quả\n\n" + "\n".join(f"- {s}" for s in items)


def write_report(runs: Path, out: Path) -> Path:
    d = Data(runs)
    ids = [c.id for c in variants()]
    head = ("# Báo cáo benchmark ContractGate: cách ly theo từng báo cáo ở tầng đọc\n\n"
            "> Sinh tự động bằng `python -m cg report` từ `runs/`. **Mẫu cố định:** mọi mục, bảng, hàng, cột "
            "luôn có mặt theo cùng thứ tự qua mọi lần đo; ô chưa có dữ liệu ghi `—`. Số dạng "
            "`trung bình ± nửa KTC 95%`. Số liệu, trừ thời gian chạy, tất định theo seed. Đặc tả: "
            "`SPEC.md`; quyết định: `DECISIONS.md`.")
    body = [head, sec_info(d, ids), sec_setup(d), sec_main(d), sec_modes(d), sec_quick(d), sec_ch1(d), sec_ch2(d),
            sec_ch3(d), sec_cost(d), sec_all(d, ids), sec_invariants(d), sec_figures(runs, out),
            sec_limits()]
    Path(out).write_text("\n\n".join(body) + "\n", encoding="utf-8")
    return Path(out)
