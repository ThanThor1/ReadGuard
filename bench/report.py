"""Báo cáo benchmark chi tiết dạng Markdown, theo MẪU CỐ ĐỊNH (`python -m bench report`).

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

from bench import BENCH_DIR
from bench.configs import base_new_value, variants
from bench.plots import DEFAULT, load_summary

STRATS = [
    "nothing",
    "alert_only",
    "cb_single",
    "cb_branch",
    "pin_only",
    "gate_drop",
    "gate_revert",
    "gate_revert_event",
    "lin_clean",
    "hyp_pin",
]
ABL = ["lin_clean", "hyp_pin"]  # hai chiến lược ablation 2×2, thêm vào mọi bảng tổng hợp chiến lược
MAIN = (
    "gate_revert_event"  # chiến lược chính của đề tài (C13); gate_revert và gate_drop là đối chứng
)
STRAT_VI = {
    "nothing": "Không làm gì",
    "alert_only": "Chỉ cảnh báo",
    "cb_single": "Circuit breaker một điểm",
    "cb_branch": "Circuit breaker từng nhánh",
    "pin_only": "Chỉ ghim snapshot",
    "gate_drop": "Cổng + loại dòng (drop)",
    "gate_revert": "Cổng + hoàn tác theo cột",
    "gate_revert_event": "Cổng + hoàn tác theo sự kiện (đề tài)",
    "lin_clean": "Ablation: lineage + hoàn tác theo sự kiện, không phép thử",
    "hyp_pin": "Ablation: phép thử độ nhạy + pin, không làm sạch",
    # M14 (SPEC §21): chỉ có ở bảng chính và các mục 12–16 (bench/report_m14.py)
    "wap_table": "Write-Audit-Publish theo cả bảng (đối chứng, M14)",
    "gate_policy": "Cổng + khung nhìn sạch theo kiểu lỗi (M14)",
}
DRIFTS = [
    ("base_new_value", "new_value (`l_returnflag` = 'X')"),
    ("base_unit", "unit (`l_extendedprice` × 1000)"),
    ("new_value__type_null_spike", "null_spike (`l_discount` = NULL)"),
]
MAIN_METRICS = [
    "err_mean",
    "err_max",
    "err_mean_scalar",
    "err_max_scalar",
    "staleness_mean",
    "unnecessary_holds",
    "wrong_releases",
    "wrong_unlabeled",
    "stale_unlabeled",
    "hold_precision",
    "hold_recall",
    "hold_f1",
    "range_coverage",
    "pin_fallback_rate",
]
DECIMALS = {
    "err_mean": 4,
    "err_max": 4,
    "err_mean_scalar": 4,
    "err_max_scalar": 4,
    "stale_unlabeled": 1,
    "staleness_mean": 2,
    "unnecessary_holds": 1,
    "wrong_releases": 1,
    "wrong_unlabeled": 1,
    "hold_precision": 3,
    "hold_recall": 3,
    "hold_f1": 3,
    "range_coverage": 3,
    "pin_fallback_rate": 3,
    "n_held": 1,
    "n_affected": 1,
    "mark_precision": 3,
    "mark_recall": 3,
    "storage_ratio": 3,
    "storage_ratio_rows": 3,
    "run_seconds": 1,
    "err_mean_fixed": 4,
    "err_mean_scalar_fixed": 4,
    # M14
    "err_now_mean": 4,
    "err_now_max": 4,
    "bad_unlabeled_or_stale": 1,
    "range_coverage_guaranteed": 3,
    "range_coverage_not_guaranteed": 3,
    "range_width_rel": 4,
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


def _close(a: float, b: float) -> bool:
    """So sánh số theo SPEC §0.7."""
    return abs(a - b) <= 1e-9 * max(1.0, abs(b))


SEED_CACHE = 3  # số cấu hình giữ metrics.csv theo seed trong bộ nhớ cùng lúc


class Data:
    def __init__(self, runs: Path) -> None:
        self.runs = Path(runs)
        self.cache: dict[str, pd.DataFrame | None] = {}
        self._traces: dict[str, pd.DataFrame | None] = {}
        self._seeds: dict[str, pd.DataFrame | None] = {}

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

    def seed_vals(self, cid: str, metric: str, strategy: str, **over) -> pd.Series:
        """Giá trị theo seed (chỉ số `metric`, chiến lược `strategy`, tham số replay mặc định trừ `over`)."""
        if cid not in self._seeds:
            # Giữ tối đa vài cấu hình gần nhất: metrics.csv mỗi cấu hình ~150 MB (M14), giữ cả 40 thì tràn RAM.
            while len(self._seeds) >= SEED_CACHE:
                self._seeds.pop(next(iter(self._seeds)))
            m = self.per_seed(cid)
            if m is not None:
                for c in ("strategy", "metric"):
                    m[c] = m[c].astype("category")
                if "max_hold" not in m.columns:
                    m["max_hold"] = -1
                for c in ("tau", "refresh_every", "batch_fp", "batch_fn", "max_hold"):
                    m[c] = m[c].fillna(-1)
                m["hyp_set"] = m["hyp_set"].fillna("")
            self._seeds[cid] = m
        m = self._seeds[cid]
        if m is None:
            return pd.Series(dtype=float)
        m = m[(m.metric == metric) & (m.strategy == strategy)]
        if strategy != "_run":
            for k, v in {**DEFAULT, **over}.items():
                m = m[m[k] == v]
        return m.set_index("seed").value

    def paired(
        self, cid: str, metric: str, a: str, b: str, **over
    ) -> tuple[float, float, float, float]:
        """(trung bình a, trung bình b, hiệu a − b, nửa KTC 95% của hiệu theo cặp seed)."""
        from bench.metrics import t975

        x, y = self.seed_vals(cid, metric, a, **over), self.seed_vals(cid, metric, b, **over)
        dd = (x - y).dropna()
        n = len(dd)
        ci = t975(n - 1) * float(dd.std()) / math.sqrt(n) if n > 1 else math.nan
        return (
            float(x.mean()) if len(x) else math.nan,
            float(y.mean()) if len(y) else math.nan,
            float(dd.mean()) if n else math.nan,
            ci,
        )

    def run_cfg(self):
        """Cấu hình thật của lần chạy (config.yaml đầu tiên tìm thấy), để nhãn SF / số lô đúng thực tế."""
        from bench.config import load_config

        for p in sorted(self.runs.glob("*/seed=*/config.yaml")):
            return load_config(p)
        return base_new_value()

    def parallel(self) -> str:
        logs = sorted(self.runs.glob("run_all*.log"))
        p = logs[-1] if logs else self.runs / "run_all.log"
        if p.exists():
            first = p.read_text(encoding="utf-8").splitlines()[:1]
            if first and "tiến trình" in first[0]:
                return first[0].split(",", 1)[1].strip()
        return "—"

    def traces(self, cid: str) -> pd.DataFrame | None:
        if cid not in self._traces:
            self._traces[cid] = self._load_traces(cid)
        return self._traces[cid]

    def _load_traces(self, cid: str) -> pd.DataFrame | None:
        frames = []
        d = self.runs / cid
        for p in sorted(d.glob("seed=*/trace.parquet")) if d.exists() else []:
            t = pd.read_parquet(p)
            t["seed"] = int(p.parent.name.split("=")[1])
            frames.append(t)
        return pd.concat(frames, ignore_index=True) if frames else None

    def cfg(self, cid: str):
        """Cấu hình thật của một cấu hình đã chạy (config.yaml của seed đầu), hoặc cấu hình sinh ra nếu chưa chạy."""
        from bench.config import load_config

        p = next(iter(sorted((self.runs / cid).glob("seed=*/config.yaml"))), None)
        if p is not None:
            return load_config(p)
        return next((c for c in variants() if c.id == cid), base_new_value())

    def seeds_info(self) -> dict | None:
        import json

        p = self.runs / "seeds_needed.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def seeds_done(self, cid: str) -> int:
        d = self.runs / cid
        return (
            sum(1 for p in d.glob("seed=*") if (p / "metrics.parquet").exists())
            if d.exists()
            else 0
        )


def _table(header: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(out)


def _git() -> str:
    try:
        # B1: kiểm từ gốc repo, trên mọi mã và cấu hình sinh ra số (readguard/, bench/; đầu ra runs*/ bị .gitignore bỏ
        # qua). Trước B1 lệnh kiểm `reports`, `configs` ở thư mục hiện tại, không còn đúng sau khi tách bốn folder.
        root = str(BENCH_DIR.parent)
        h = subprocess.run(
            ["git", "-C", root, "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "-C", root, "status", "--porcelain", "--", "readguard", "bench"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        return h + (" (có thay đổi chưa commit trong readguard/ hoặc bench/)" if dirty else "")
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

    return (
        f"Python {platform.python_version()} · DuckDB {duckdb.__version__} · "
        f"sqlglot {sqlglot.__version__} · pandas {pd.__version__} · numpy {numpy.__version__}"
    )


# ---- các mục ------------------------------------------------------------------------------------


# ---- các mục ------------------------------------------------------------------------------------
def _n_target(d: Data) -> int:
    info = d.seeds_info()
    return int(info["n_star"]) if info else len(base_new_value().seeds)


def _verdict(diff: float, ci: float) -> str:
    """Chiều so sánh theo KTC 95% của hiệu theo cặp seed: KTC chứa 0 (hoặc hiệu bằng 0) thì "ngang"."""
    if diff != diff:
        return "chưa so được với"
    if _close(diff, 0.0) or (ci == ci and abs(diff) <= ci):
        return "ngang"
    return "thấp hơn" if diff < 0 else "cao hơn"


def _pair_txt(
    d: Data, cid: str, metric: str, a: str, b: str, dec: int = 4, **over
) -> tuple[str, str, float]:
    """(chiều so sánh, "x so với y; hiệu h, KTC 95% [lo, hi]", hiệu)."""
    x, y, dd, ci = d.paired(cid, metric, a, b, **over)
    if dd != dd:
        return "chưa so được với", "—", dd
    ci0 = 0.0 if ci != ci else ci
    txt = (
        f"{x:.{dec}f} so với {y:.{dec}f}; hiệu {dd:+.{dec}f}, KTC 95% "
        f"[{dd - ci0:+.{dec}f}, {dd + ci0:+.{dec}f}]"
    )
    return _verdict(dd, ci), txt, dd


def _size(diffs: list[float], small: float) -> str:
    v = [abs(x) for x in diffs if x == x]
    if not v:
        return "chưa so được"
    return (
        f"nhỏ (|hiệu| ≤ {max(v):.4f}, dưới {small:g})"
        if max(v) < small
        else f"đáng kể (|hiệu| tới {max(v):.4f})"
    )


def sec_key(d: Data, h: dict, ids: list[str], extra: list[str] | None = None) -> str:
    """Kết quả chính: mỗi câu một kết quả, số kèm KTC 95% của hiệu theo cặp seed (cùng seed = cùng luồng dữ liệu).
    Chiều so sánh chọn theo KTC: KTC chứa 0 thì ghi "ngang"."""
    drifts = [(cid, name.split(" ")[0]) for cid, name in DRIFTS]
    out = []

    # 1. Sai số so với cb_branch
    seg, diffs = [], []
    for cid, nm in drifts:
        v, t, dd = _pair_txt(d, cid, "err_mean", MAIN, "cb_branch")
        seg.append(f"{v} ở {nm} ({t})")
        diffs.append(dd)
    out.append(
        "**Sai số, tham số mặc định.** err_mean của gate_revert_event "
        + "; ".join(seg)
        + " so với cb_branch; chênh lệch tuyệt đối "
        + _size(diffs, 0.01)
        + " vì khi nguồn sửa sau 5 lô, cb_branch cũng chỉ giữ số cũ trong thời gian ngắn."
    )

    # 2. Độ cũ
    seg = []
    for cid, nm in drifts + [("unit__duration_20", "unit, drift 20 lô")]:
        v, t, _ = _pair_txt(d, cid, "staleness_mean", MAIN, "cb_branch", dec=2)
        seg.append(f"{nm}: {t}")
    out.append(
        "**Độ cũ.** staleness_mean (số lô cũ trung bình của số hiển thị) của gate_revert_event so với "
        "cb_branch, "
        + "; ".join(seg)
        + "; đây là chỗ cổng hơn rõ nhất, và khoảng cách tăng theo thời "
        "gian sự cố mở."
    )

    # 3. Giữ không cần thiết theo tau
    seg, v0 = [], {}
    for tau in (0.0, 0.01):
        part = []
        for cid, nm in drifts:
            v, t, _ = _pair_txt(d, cid, "unnecessary_holds", MAIN, "cb_branch", dec=2, tau=tau)
            part.append(f"{nm} {v} ({t})")
            if tau == 0.0:
                v0[nm] = v
        seg.append(f"ở tau = {tau:g}: " + ", ".join(part))
    same0 = [nm for nm, v in v0.items() if v == "ngang"]
    note = (
        f"; ở tau = 0, {', '.join(same0)} không bớt được lần giữ nào, nên phần lợi thế này đến từ ngưỡng tau"
        if same0
        else ""
    )
    out.append(
        "**Giữ không cần thiết (CH1).** unnecessary_holds (số lần mỗi lần chạy) của gate_revert_event so "
        "với cb_branch " + "; ".join(seg) + note + "."
    )

    # 4. Ba cách làm sạch
    seg = []
    for cid, nm in drifts[:2]:
        v, t, _ = _pair_txt(d, cid, "err_mean", MAIN, "gate_drop")
        seg.append(f"{nm} {v} gate_drop ({t})")
    cnt = []
    for dt in ("new_value", "unit"):
        c, lose, win = [0, 0, 0, 0, 0.0], [], []
        for rid in h["reports"]:
            x = h["acc"].get(("gate_drop", dt, rid))
            if not x:
                continue
            c = [a + b for a, b in zip(c, x, strict=True)]
            (lose if x[2] > x[1] else win if x[1] > x[2] else []).append((rid, abs(x[4] / x[0])))
        if c[0] == 0:
            continue
        side = (
            f"loại dòng hơn ở nhiều cặp hơn, ở {', '.join(f'`{r}`' for r, _ in lose)} (hiệu trung bình mỗi "
            f"báo cáo ≤ {max(m for _, m in lose):.4f})"
            if c[2] > c[1]
            else "hoàn tác theo sự kiện hơn ở nhiều cặp hơn"
            if c[1] > c[2]
            else "hai cách hơn số cặp bằng nhau"
        )
        cnt.append(
            f"{dt}: tốt hơn {c[1]}, kém hơn {c[2]}, bằng {c[3]} trên {c[0]} cặp cả hai clean, hiệu "
            f"trung bình {c[4] / c[0]:+.4f}, {side}"
        )
    _, tc, _ = _pair_txt(d, "base_new_value", "err_max", MAIN, "gate_revert")
    out.append(
        "**Ba cách làm sạch.** So với loại dòng, err_mean của gate_revert_event "
        + "; ".join(seg)
        + ". Đối đầu từng cặp (mục 2d) — "
        + "; ".join(cnt)
        + ". So với hoàn tác theo cột, hoàn tác theo "
        "sự kiện tránh được tổ hợp (N, F) ở q1 của new_value (err_max "
        + tc
        + ") và trùng hoàn toàn ở "
        "unit."
    )

    # 5. Bộ phát hiện không hoàn hảo, thả nhầm
    perfect = [c for c in ids if _oracle_perfect(d.cfg(c))]
    zero = sum(
        1
        for c in perfect
        if _close(d.get(c, "wrong_releases", MAIN)[0], 0)
        and _close(d.get(c, "wrong_unlabeled", MAIN)[0], 0)
    )
    vp, tp, _ = _pair_txt(d, "unit__precision_0.5", "err_mean", MAIN, "cb_branch")
    vr, tr_, _ = _pair_txt(d, "unit__recall_0.5", "err_mean", MAIN, "cb_branch")
    _, tw, _ = _pair_txt(d, "unit__recall_0.5", "wrong_releases", MAIN, "cb_branch", dec=2)
    out.append(
        f"**Bộ phát hiện không hoàn hảo.** Với oracle hoàn hảo, wrong_releases và wrong_unlabeled của "
        f"gate_revert_event bằng 0 ở {zero}/{len(perfect)} cấu hình; ở unit, khi event_precision = 0.5 "
        f"err_mean {vp} cb_branch ({tp}), nhưng khi event_recall = 0.5 err_mean {vr} cb_branch ({tr_}) và "
        f"cổng thả nhầm một số lần (wrong_releases {tw}), vì sự kiện lỗi không được đánh dấu thì không "
        "giả thuyết nào thấy."
    )

    # 6. Nguồn không sửa
    seg, diffs = [], []
    for cid, nm in (("new_value__fix_after_null", "new_value"), ("unit__fix_after_null", "unit")):
        v, t, dd = _pair_txt(d, cid, "err_mean", MAIN, "cb_branch")
        seg.append(f"{nm} {v} ({t})")
        diffs.append(dd)
    out.append(
        "**Khi nguồn không bao giờ sửa (`fix_after = null`).** err_mean của gate_revert_event so với "
        "cb_branch "
        + "; ".join(seg)
        + "; chênh lệch "
        + _size(diffs, 0.01)
        + ", lớn hơn so với ở tham số mặc định vì cb_branch giữ số cũ tới hết lần chạy."
    )

    # 7. Chi phí
    cid = "base_unit"
    vals = {
        p: d.get(cid, f"cost_ms_per_batch_{p}", "_run")
        for p in ("run_full", "run_views", "run_hyp")
    }
    sr = d.get(cid, "storage_ratio", "_run")
    out.append(
        f"**Chi phí (unit, SF {d.cfg(cid).sf:g}, chạy song song).** Chạy lại các báo cáo bị ảnh hưởng trên "
        f"ba khung nhìn sạch tốn {fmt(*vals['run_views'], 'cost_ms')} ms/lô và trên các view giả thuyết "
        f"{fmt(*vals['run_hyp'], 'cost_ms')} ms/lô, so với {fmt(*vals['run_full'], 'cost_ms')} ms/lô chạy "
        f"mọi báo cáo trên dữ liệu đầy đủ (phần đọc thêm gấp "
        f"{(vals['run_views'][0] + vals['run_hyp'][0]) / vals['run_full'][0]:.2f} lần phần chạy thường); log CDC chiếm {fmt(*sr, 'storage_ratio')} lần dung lượng bảng "
        "hiện tại (byte)."
    )
    return (
        "## Kết quả chính\n\n"
        "Mỗi ý một kết quả; số dạng `gate_revert_event so với đối chứng; hiệu, KTC 95%`, KTC tính theo cặp seed "
        f'({_n_target(d)} seed, cùng seed thì cùng luồng dữ liệu). "Ngang" nghĩa là KTC của hiệu chứa 0. Chữ '
        "nhận xét cố định theo mẫu; chiều so sánh và độ lớn tính từ số.\n\n"
        + "\n".join(f"{i}. {x}" for i, x in enumerate(out + (extra or []), 1))
    )


def config_count(configs: Path | None = None) -> tuple[int, int]:
    """(số file trong `configs` (mặc định `bench/configs/`), số cấu hình của `variants()`): đếm, không gõ tay (B1).
    Bộ cấu hình của thực nghiệm thử nghiệm đã lưu ở `archive/2026-11-18_pilot/configs/`."""
    d = configs if configs is not None else BENCH_DIR / "configs"
    return len(list(d.glob("*.yaml"))), len(variants())


def config_count_text() -> str:
    """Số cấu hình cho mục 0: tổng đếm từ `bench/configs/`, tách phần của `variants()` (mục 1–11) và phần thêm."""
    total, base = config_count()
    return f"{total} ({base} của `variants()` dùng ở mục 1–11, {total - base} thêm ở M14: nghĩa hỗn hợp)"


def sec_info(d: Data, ids: list[str]) -> str:
    n_seeds = _n_target(d)
    done_cfg = sum(1 for c in ids if d.seeds_done(c) >= n_seeds)
    done_runs = sum(min(d.seeds_done(c), n_seeds) for c in ids)
    secs = []
    for c in ids:
        ps = d.per_seed(c)
        if ps is not None:
            secs += list(ps[(ps.strategy == "_run") & (ps.metric == "run_seconds")].value)
    total = f"{sum(secs):,.0f}" if secs else "—"
    avg = f"{sum(secs) / len(secs):.1f} / {max(secs):.1f}" if secs else "—"
    info = d.seeds_info()
    if info:
        why = (
            f"n* = {info['n_star']} (n* thô lớn nhất = {info['n_star_raw']}, kẹp trong [5, 20]): số seed để "
            "nửa độ rộng KTC 95% của err_mean, err_mean_scalar, staleness_mean, unnecessary_holds "
            "(gate_revert_event, cb_branch) nhỏ hơn 10% chênh lệch giữa hai chiến lược, ước lượng từ 5 seed "
            "(`python -m bench seeds-needed`, `runs/seeds_needed.json`)"
        )
    else:
        why = "— (chưa chạy `python -m bench seeds-needed`)"
    rows = [
        ["Thời điểm sinh báo cáo", datetime.now().strftime("%Y-%m-%d %H:%M")],
        ["Commit git", _git()],
        ["Phần mềm", _versions()],
        ["Máy", f"{_cpu()}, RAM {_ram()}"],
        ["Số seed mỗi cấu hình và lý do", why],
        ["Cấu hình trong `bench/configs/`", config_count_text()],
        ["Cấu hình đã chạy đủ seed / dự kiến", f"{done_cfg} / {len(ids)}"],
        ["Lần chạy (cấu hình × seed) đã xong / dự kiến", f"{done_runs} / {len(ids) * n_seeds}"],
        ["Tổng thời gian chạy, cộng mọi lần chạy (giây)", total],
        [f"Một lần chạy SF {d.run_cfg().sf:g}: trung bình / lớn nhất (giây)", avg],
        ["Chạy song song", d.parallel()],
        [
            "Lệnh tái lập",
            "`python -m bench gen-configs && python -m bench run-all --jobs 4 "
            f"--seeds {n_seeds} && python -m bench plot && python -m bench report`",
        ],
    ]
    return "## 0. Thông tin lần đo\n\n" + _table(["Mục", "Giá trị"], rows)


def _span(c) -> str:
    return f"lô {c.drift.start_batch}–{c.drift.start_batch + c.drift.duration - 1}"


def sec_setup(d: Data) -> str:
    nv, un, ns = d.cfg("base_new_value"), d.cfg("base_unit"), d.cfg("new_value__type_null_spike")
    rows = [
        [
            "Dữ liệu",
            f"TPC-H SF {nv.sf:g} (DuckDB `dbgen`), {nv.n_batches} lô thay đổi sau lô 0 ở cấu hình gốc "
            "(`n_batches = start_batch + duration + (fix_after hoặc 20) + 10`); mỗi lô xóa và chèn "
            f"{nv.stream.rf_frac:g}·N0 đơn, cập nhật theo `update_frac` = {nv.stream.update_frac:g}; dòng "
            "chèn luôn N/O, giá chèn có nhiễu ε ~ N(0, 0.08), đổi bảng giá với xác suất 0.02 mỗi lô",
        ],
        ["Seed", f"{_n_target(d)} seed đầu của 0–19, hai luồng sạch/bẩn cùng seed"],
        [
            "Drift gốc new_value",
            f"`l_returnflag`: 'R' → 'X' khi trả hàng, {_span(nv)}, rate {nv.drift.rate:g}; "
            f"đội nguồn sửa ở lô F = {nv.fix_batch}",
        ],
        [
            "Drift gốc unit",
            f"`l_extendedprice` × {un.drift.factor:g}, {_span(un)}, rate {un.drift.rate:g}; "
            f"F = {un.fix_batch}",
        ],
        [
            "Drift phụ null_spike",
            f"`l_discount` = NULL, {_span(ns)}, rate {ns.drift.rate:g}; F = {ns.fix_batch}",
        ],
        [
            "Bộ phát hiện mặc định",
            "Oracle, event_precision = event_recall = 1.0; `clean` chỉ khi phần dư = 0",
        ],
        ["Báo cáo", "16 báo cáo (`reports/*.yaml`), 3 dashboard: sales, finance, ops"],
        [
            "Tham số replay mặc định",
            "tau = 0, refresh_every = 1, batch_fp = 0, batch_fn = 0, "
            "hyp_set = default, max_hold = None (vô hạn)",
        ],
        [
            "Cửa sổ đánh giá",
            "từ start_batch tới max(lô đóng của sự cố cuối, F) + 5, cắt ở lô cuối; còn sự cố "
            "mở ở lô cuối thì tới lô cuối. Hậu tố `_all`: mọi lô 1–n_batches",
        ],
        [
            "Hạn giữ",
            "max_hold ∈ {None, 3, 8} lần làm mới, áp như nhau cho mọi chiến lược có giữ (mục 5.6)",
        ],
        ["Khoảng tin cậy", "trung bình ± nửa độ rộng KTC 95% t-Student qua các seed"],
    ]
    strat = [
        [f"`{s}`", STRAT_VI[s], t]
        for s, t in [
            ("nothing", "luôn `full`, không nhãn"),
            ("alert_only", "`full`; có nhãn nếu báo cáo đọc cột của sự cố đang mở"),
            ("cb_single", "có sự cố mở → mọi báo cáo giữ kết quả lần trước"),
            ("cb_branch", "báo cáo đọc cột của sự cố → giữ kết quả lần trước"),
            ("pin_only", "báo cáo đọc cột của sự cố → `full` ở lô start_batch − 1"),
            ("gate_drop", "cổng §8.4, chế độ `clean` dùng biến thể `drop`"),
            (
                "gate_revert",
                "cổng §8.4, chế độ `clean` dùng hoàn tác theo cột (V_revert, §6); đối chứng",
            ),
            (
                "gate_revert_event",
                "cổng §8.4, chế độ `clean` dùng hoàn tác theo sự kiện (V_revert_event, §6.4); "
                "chiến lược chính",
            ),
            (
                "lin_clean",
                "ablation: báo cáo đọc cột của sự cố → `clean` (V_revert_event) nếu điều kiện clean của "
                "§8.4 đạt (certainty, widespread, phần dư), ngược lại `pin`; không chạy phép thử độ nhạy",
            ),
            (
                "hyp_pin",
                "ablation: như gate_revert_event (phép thử độ nhạy, `pass`) nhưng chế độ `clean` thay "
                "bằng `pin`",
            ),
        ]
    ]
    metr = [
        [f"`{m}`", t]
        for m, t in [
            (
                "err_mean / err_max",
                "trung bình / lớn nhất của deviation(hiển thị, đáp án) trên các báo cáo "
                "bị ảnh hưởng thật ít nhất một lần trong cửa sổ",
            ),
            (
                "err_mean_scalar / err_max_scalar",
                "như trên, chỉ báo cáo `kind = scalar` (grouped/topk bị phạt 1.0 khi lệch nhóm)",
            ),
            (
                "err_mean_fixed / err_mean_scalar_fixed",
                "như err_mean / err_mean_scalar nhưng trên tập báo cáo cố "
                "định: bị ảnh hưởng thật ít nhất một lần ở tau = 0 (không đổi "
                "theo tau; dùng cho đường cong theo tau, mục 4b)",
            ),
            ("staleness_mean", "trung bình B − lô dữ liệu đang hiển thị"),
            (
                "unnecessary_holds",
                "số cặp (báo cáo, lô) bị giữ (clean, pin, giữ của CB) mà không bị ảnh hưởng thật",
            ),
            (
                "wrong_releases",
                "số cặp (r, B) mà ¬held ∧ mode ≠ warn ∧ affected_true(r, read_batch): số đang hiện "
                "không giữ, không cảnh báo, và sai ở chính lô dữ liệu của nó. **Khác v1:** v1 xét "
                "affected_true(r, B) ở lô hiện tại, nên khi làm mới thưa số cũ nhưng đúng ở lô của nó "
                "cũng bị tính. Ở refresh_every = 1 hai định nghĩa trùng nhau",
            ),
            (
                "wrong_unlabeled",
                "số cặp mà deviation(hiển thị, truth[read_batch]) > tau ∧ ¬labeled (lỗi do drift). "
                "**Khác v1:** v1 so với truth[B] của lô hiện tại, lẫn cả lỗi do độ cũ",
            ),
            (
                "stale_unlabeled",
                "số cặp mà deviation(hiển thị, truth[B]) > tau ∧ ¬labeled và không bị tính trong "
                "wrong_unlabeled (lỗi do độ cũ khi làm mới thưa). **Mới ở v2**, v1 không có",
            ),
            ("hold_precision / recall / f1", "của quyết định giữ so với nhãn bị ảnh hưởng thật"),
            (
                "range_coverage",
                "tỉ lệ cặp pass/clean mà đáp án nằm trong [min, max] (scalar, grouped)",
            ),
            ("pin_fallback_rate", "tỉ lệ cặp bị giữ mà chế độ là pin"),
            ("mark_precision / recall", "đánh dấu sự kiện nghi lỗi so với nhãn thật"),
            ("cost_ms_per_batch", "ms mỗi lô theo phase"),
            ("storage_ratio", "byte parquet của `dirty_lineitem_log` / `dirty_cur_lineitem`"),
        ]
    ]
    return (
        "## 1. Thiết lập thí nghiệm\n\n"
        + _table(["Mục", "Giá trị"], rows)
        + "\n\n**Chiến lược so sánh (§11.2)**\n\n"
        + _table(["Mã", "Tên", "Ở mỗi lô làm mới"], strat)
        + "\n\n**Chỉ số (§11.4)**\n\n"
        + _table(["Chỉ số", "Định nghĩa"], metr)
    )


def sec_main(d: Data) -> str:
    # M14: hai hàng (wap_table, gate_policy) và các cột mới thêm vào CUỐI bảng, nên mọi dòng cũ là tiền tố của dòng mới.
    from bench.report_m14 import NEW_METRICS, NEW_METRICS_ALL, NEW_STRATS

    parts = ["## 2. Bảng chính: tham số mặc định, cửa sổ đánh giá"]
    cols = MAIN_METRICS + NEW_METRICS
    for i, (cid, name) in enumerate(DRIFTS, 1):
        rows = [[STRAT_VI[s]] + [d.cell(cid, m, s) for m in cols] for s in STRATS + NEW_STRATS]
        parts.append(
            f"### 2.{i} {name} · cấu hình `{cid}` · {d.seeds_done(cid)} seed\n\n"
            + _table(["Chiến lược"] + cols, rows)
        )
    keys = [
        "err_mean",
        "err_mean_scalar",
        "staleness_mean",
        "unnecessary_holds",
        "wrong_releases",
        "wrong_unlabeled",
        "stale_unlabeled",
    ]
    for i, (cid, name) in enumerate(DRIFTS, len(DRIFTS) + 1):
        rows = [
            [STRAT_VI[s]]
            + [d.cell(cid, m + "_all", s) for m in keys]
            + [d.cell(cid, m, s) for m in NEW_METRICS_ALL]
            for s in STRATS + NEW_STRATS
        ]
        parts.append(
            f"### 2.{i} {name} · toàn bộ lô 1–{d.cfg(cid).n_batches}\n\n"
            + _table(["Chiến lược"] + [k + "_all" for k in keys] + NEW_METRICS_ALL, rows)
        )
    return "\n\n".join(parts)


MODES = ["full", "pass", "clean", "pin", "hold", "warn"]
MODE_STRATS = ["cb_branch", "pin_only", "gate_drop", "gate_revert", "gate_revert_event", *ABL]


def _affected_pairs(d: Data, cid: str) -> pd.DataFrame | None:
    """Vết tham số mặc định, chỉ các cặp trong cửa sổ của các báo cáo bị ảnh hưởng thật ít nhất một lần
    (bị ảnh hưởng thật ở tau = 0 ⇔ chiến lược `nothing` hiển thị lệch đáp án)."""
    from bench.replay import eval_window

    tr = d.traces(cid)
    if tr is None:
        return None
    cfg = d.cfg(cid)
    parts = []
    for seed, g in tr.groupby("seed"):
        inc = pd.read_parquet(d.runs / cid / f"seed={int(seed)}" / "incidents.parquet")
        w0, w1 = eval_window(cfg, inc)
        g = g[(g.batch >= w0) & (g.batch <= w1)]
        nothing = g[g.strategy == "nothing"]
        aff = set(nothing[nothing.err > 1e-9].report_id)
        parts.append(g[g.report_id.isin(aff)])
    return pd.concat(parts, ignore_index=True) if parts else None


def sec_modes(d: Data) -> str:
    parts = [
        "## 2b. Sai số theo chế độ hiển thị (vết từng lô, tham số mặc định)",
        "Chỉ tính các cặp (báo cáo, lô) trong cửa sổ đánh giá của các báo cáo bị ảnh hưởng thật ít nhất "
        "một lần (cùng tập với err_mean). Ô dạng `số cặp trung bình mỗi seed · err trung bình`.",
    ]
    for i, (cid, name) in enumerate(DRIFTS, 1):
        a = _affected_pairs(d, cid)
        rows = []
        for s in MODE_STRATS:
            cells = []
            for m in MODES:
                g = None if a is None else a[(a.strategy == s) & (a["mode"] == m)]
                if g is None or g.empty:
                    cells.append("—")
                    continue
                cells.append(f"{len(g) / a.seed.nunique():.1f} · {g.err.mean():.4f}")
            rows.append([STRAT_VI[s]] + cells)
        parts.append(f"### 2b.{i} Theo chế độ · {name}\n\n" + _table(["Chiến lược"] + MODES, rows))
    return "\n\n".join(parts)


GATES = ["gate_drop", "gate_revert", "gate_revert_event"]


def clean_notable(d: Data, cids: list[str]) -> dict[tuple[str, str], dict]:
    """Cặp (báo cáo, lô) ở chế độ clean đáng ghi lại, cho mỗi chiến lược gate_*, hai loại:
    "sai hơn nothing" (sai số > nothing cùng cặp) và "> 0.1" (sai số tuyệt đối > 0.1). Kèm sai số lớn nhất, sai số
    của `nothing` và `gate_drop` trên cùng các cặp đó (lớn nhất), các báo cáo liên quan. Vết tham số mặc định."""
    kinds = ("sai hơn nothing", "> 0.1")
    out = {
        (g, k): {
            "n_clean": 0,
            "n": 0,
            "err": math.nan,
            "nothing": math.nan,
            "drop": math.nan,
            "reports": set(),
        }
        for g in GATES
        for k in kinds
    }

    def mx(a, b):
        return b if a != a else (a if b != b else max(a, b))

    for cid in cids:
        tr = d.traces(cid)
        if tr is None:
            continue
        no = tr[tr.strategy == "nothing"].set_index(["seed", "report_id", "batch"]).err
        dr = tr[tr.strategy == "gate_drop"].set_index(["seed", "report_id", "batch"]).err
        for g in GATES:
            c = tr[(tr.strategy == g) & (tr["mode"] == "clean")]
            if c.empty:
                continue
            idx = list(zip(c.seed, c.report_id, c.batch, strict=True))
            vn, vd, e = no.reindex(idx).to_numpy(), dr.reindex(idx).to_numpy(), c.err.to_numpy()
            for k, sel in (("sai hơn nothing", e > vn + 1e-9), ("> 0.1", e > 0.1 + 1e-12)):
                o = out[(g, k)]
                o["n_clean"] += len(c)
                if sel.any():
                    o["n"] += int(sel.sum())
                    o["err"] = mx(o["err"], float(e[sel].max()))
                    o["nothing"] = mx(o["nothing"], float(vn[sel].max()))
                    o["drop"] = mx(o["drop"], float(vd[sel].max()))
                    o["reports"] |= set(c.report_id[sel])
    return out


def sec_clean_vs_nothing(d: Data, ids: list[str]) -> str:
    rows = []
    for scope, cids in [(name.split(" (")[0], [cid]) for cid, name in DRIFTS] + [
        ("mọi cấu hình", ids)
    ]:
        res = clean_notable(d, cids)
        for k in ("sai hơn nothing", "> 0.1"):
            for g in GATES:
                o = res[(g, k)]
                rows.append(
                    [
                        scope,
                        k,
                        STRAT_VI[g],
                        str(o["n_clean"]),
                        str(o["n"]),
                        fmt(o["err"], math.nan, "err_mean"),
                        fmt(o["nothing"], math.nan, "err_mean"),
                        fmt(o["drop"], math.nan, "err_mean"),
                        ", ".join(f"`{r}`" for r in sorted(o["reports"])) or "—",
                    ]
                )
    return (
        '## 2c. Cặp ở chế độ clean đáng ghi lại: sai hơn "không làm gì", hoặc sai số > 0.1\n\n'
        'Vết tham số mặc định, mọi lô, mọi seed. Loại "sai hơn nothing": sai số của chiến lược ở chế độ clean '
        'lớn hơn sai số của `nothing` trên cùng cặp (báo cáo, lô). Loại "> 0.1": sai số tuyệt đối > 0.1. Ba cột '
        "sai số là giá trị lớn nhất trên các cặp được đếm. Đây là đánh đổi của việc làm sạch, không phải lỗi; xem "
        "mục 11.\n\n"
        + _table(
            [
                "Phạm vi",
                "Loại",
                "Chiến lược",
                "Số cặp clean",
                "Số cặp được đếm",
                "Sai số lớn nhất",
                "Sai số nothing cùng cặp",
                "Sai số gate_drop cùng cặp",
                "Báo cáo",
            ],
            rows,
        )
    )


H2H_OTHERS = [
    ("gate_drop", "loại dòng (gate_drop)"),
    ("gate_revert", "hoàn tác theo cột (gate_revert)"),
]
DRIFT_TYPES = ["new_value", "unit", "null_spike"]


def headtohead(d: Data, ids: list[str]) -> dict:
    """Đối đầu từng cặp (seed, báo cáo, lô) giữa gate_revert_event và một đối chứng, chỉ trên các cặp mà cả hai
    đều ở chế độ clean; gộp mọi cấu hình cùng kiểu drift, tham số replay mặc định, mọi lô. Bằng nhau theo §0.7.
    Kèm số cặp clean của gate_revert_event vi phạm điều kiện cổng (SPEC §12.1) theo (cấu hình, báo cáo)."""
    acc: dict = {}
    reports: set[str] = set()
    n_cfg = {t: 0 for t in DRIFT_TYPES}
    viol: dict[tuple[str, str], list[int]] = {}
    key = ["seed", "report_id", "batch"]
    for cid in ids:
        tr = d.traces(cid)
        if tr is None:
            continue
        dt = d.cfg(cid).drift.type
        n_cfg[dt] = n_cfg.get(dt, 0) + 1
        reports |= set(tr.report_id)
        e = tr[tr.strategy == MAIN].set_index(key)[["mode", "err"]]
        for other, _ in H2H_OTHERS:
            o = tr[tr.strategy == other].set_index(key)[["mode", "err"]]
            j = e.join(o.rename(columns={"mode": "mode_o", "err": "err_o"}), how="inner")
            j = j[(j["mode"] == "clean") & (j["mode_o"] == "clean")]
            a, b = j.err.to_numpy(), j.err_o.to_numpy()
            same = abs(a - b) <= 1e-9 * pd.Series(abs(b)).clip(lower=1.0).to_numpy()
            g = pd.DataFrame(
                {
                    "report_id": j.index.get_level_values("report_id"),
                    "better": ~same & (a < b),
                    "worse": ~same & (a > b),
                    "equal": same,
                    "diff": a - b,
                }
            )
            for rid, x in g.groupby("report_id"):
                c = acc.setdefault((other, dt, rid), [0, 0, 0, 0, 0.0])
                c[0] += len(x)
                c[1] += int(x.better.sum())
                c[2] += int(x.worse.sum())
                c[3] += int(x.equal.sum())
                c[4] += float(x["diff"].sum())
        no = tr[tr.strategy == "nothing"].set_index(key).err
        dr = tr[tr.strategy == "gate_drop"].set_index(key).err
        c = e[e["mode"] == "clean"]
        vn, vd = no.reindex(c.index).to_numpy(), dr.reindex(c.index).to_numpy()
        ev = c.err.to_numpy()
        va, vb = ev > vn + 0.01, (ev > 0.1) & (ev > vd + 0.01)
        for rid, x, y in zip(c.index.get_level_values("report_id"), va, vb, strict=True):
            if x or y:
                v = viol.setdefault((cid, rid), [0, 0])
                v[0] += int(x)
                v[1] += int(y)
    return {"acc": acc, "reports": sorted(reports), "n_cfg": n_cfg, "viol": viol}


def _h2h_cells(c) -> list[str]:
    if c is None or c[0] == 0:
        return ["0", "0", "0", "0", "—"]
    return [str(c[0]), str(c[1]), str(c[2]), str(c[3]), f"{c[4] / c[0]:+.4f}"]


def sec_headtohead(h: dict) -> str:
    parts = [
        "## 2d. Đối đầu từng cặp: hoàn tác theo sự kiện so với loại dòng và hoàn tác theo cột",
        "Bằng chứng chính cho khung nhìn sạch. Mỗi cặp là (seed, báo cáo, lô) mà **cả** gate_revert_event và "
        "chiến lược đối chứng đều ở chế độ clean; gộp mọi cấu hình cùng kiểu drift, tham số replay mặc định, "
        'mọi lô. "Tốt hơn" là sai số của gate_revert_event nhỏ hơn đối chứng; bằng nhau theo dung sai §0.7 '
        "(`abs(a−b) ≤ 1e-9·max(1, abs(b))`). Hiệu trung bình = sai số gate_revert_event − sai số đối chứng "
        "(âm là hoàn tác theo sự kiện tốt hơn). Số cấu hình mỗi kiểu drift: "
        + ", ".join(f"{t} {h['n_cfg'].get(t, 0)}" for t in DRIFT_TYPES)
        + ".",
    ]
    hdr = [
        "Kiểu drift",
        "Báo cáo",
        "Số cặp cả hai clean",
        "Sự kiện tốt hơn",
        "Sự kiện kém hơn",
        "Bằng nhau",
        "Hiệu sai số trung bình",
    ]
    for i, (other, name) in enumerate(H2H_OTHERS, 1):
        rows = []
        for dt in DRIFT_TYPES:
            tot = [0, 0, 0, 0, 0.0]
            for rid in h["reports"]:
                c = h["acc"].get((other, dt, rid))
                rows.append([dt, f"`{rid}`"] + _h2h_cells(c))
                if c:
                    tot = [x + y for x, y in zip(tot, c, strict=True)]
            rows.append([f"**{dt}**", "**tổng**"] + [f"**{x}**" for x in _h2h_cells(tot)])
        parts.append(f"### 2d.{i} gate_revert_event so với {name}\n\n" + _table(hdr, rows))
    return "\n\n".join(parts)


ABL_CFGS = [
    ("base_new_value", "new_value"),
    ("base_unit", "unit"),
    ("new_value__type_null_spike", "null_spike"),
    ("unit__fix_after_null", "unit, không sửa"),
]
ABL_STRATS = ["pin_only", "lin_clean", "hyp_pin", MAIN]
ABL_METRICS = [
    "err_mean",
    "err_mean_scalar",
    "staleness_mean",
    "unnecessary_holds",
    "wrong_releases",
]
ABL_DIFFS = [
    ("lin_clean", "pin_only"),
    ("hyp_pin", "pin_only"),
    (MAIN, "lin_clean"),
    (MAIN, "hyp_pin"),
]
ABL_TAUS = [0.0, 0.01]


def _diff_cell(d: Data, cid: str, m: str, a: str, b: str, **over) -> str:
    _, _, dd, ci = d.paired(cid, m, a, b, **over)
    if dd != dd:
        return "—"
    k = _dec(m)
    return f"{dd:+.{k}f} ± {ci:.{k}f}" if ci == ci else f"{dd:+.{k}f}"


def sec_ablation(d: Data) -> str:
    """Ablation 2×2: {không, có} phép thử độ nhạy × {pin, khung nhìn sạch}."""
    parts = [
        "## 2e. Ablation 2×2: phép thử độ nhạy × khung nhìn sạch",
        "Hai thành phần của gate_revert_event được bật/tắt riêng. **Phép thử giả thuyết** (§8.4): báo cáo mà "
        "mọi giả thuyết cho kết quả lệch `full` không quá tau thì `pass` (hiện số mới, có nhãn). **Khung nhìn "
        "sạch**: khi phải giữ và điều kiện clean đạt (certainty exact/high, không widespread, phần dư của "
        "V_revert_event bằng 0) thì hiện V_revert_event; không thì `pin` về lô start_batch − 1.\n\n"
        + _table(
            ["", "Không làm sạch (pin)", "Khung nhìn sạch"],
            [
                ["Không phép thử", "`pin_only`", "`lin_clean`"],
                ["Có phép thử", "`hyp_pin`", "`gate_revert_event`"],
            ],
        )
        + "\n\nTham số replay khác ở mặc định. Ô dạng `trung bình ± nửa KTC 95%` qua seed; bảng hiệu là hiệu "
        "theo cặp seed `A − B` kèm nửa KTC 95% của hiệu (t-Student, n − 1 bậc tự do). `—`: tập tính rỗng "
        "(ví dụ err_mean khi không báo cáo nào lệch quá tau).",
    ]
    k = 1
    for cid, name in ABL_CFGS:
        for t in ABL_TAUS:
            rows = [
                [f"`{s}`"] + [d.cell(cid, m, s, tau=t) for m in ABL_METRICS] for s in ABL_STRATS
            ]
            diffs = [
                [f"`{a}` − `{b}`"] + [_diff_cell(d, cid, m, a, b, tau=t) for m in ABL_METRICS]
                for a, b in ABL_DIFFS
            ]
            parts.append(
                f"### 2e.{k} {name} · `{cid}` · tau = {t:g} · {d.seeds_done(cid)} seed\n\n"
                + _table(["Chiến lược"] + ABL_METRICS, rows)
                + "\n\n**Hiệu theo cặp seed**\n\n"
                + _table(["Hiệu"] + ABL_METRICS, diffs)
            )
            k += 1
    return "\n\n".join(parts)


def sec_pareto(d: Data) -> str:
    """Bảng số của runs/figures/pareto_tau.png."""
    from bench.replay import TAUS_PARETO

    ms = ["unnecessary_holds", "err_mean_fixed", "err_mean_scalar_fixed", "wrong_releases"]
    parts = [
        "## 4b. Đường Pareto theo tau (gate_revert_event; cb_branch làm mốc)",
        "Các mức tau "
        + ", ".join(f"{t:g}" for t in TAUS_PARETO)
        + " chỉ được replay ở tổ hợp có mọi tham "
        "số khác ở mặc định. Trục sai số dùng `err_mean_fixed` / `err_mean_scalar_fixed`: cùng định nghĩa với "
        "err_mean / err_mean_scalar nhưng trên **tập báo cáo cố định** (bị ảnh hưởng thật ít nhất một lần ở "
        "tau = 0, cùng seed, cùng cấu hình), nên so được giữa các mức tau; ở tau = 0 hai chỉ số trùng nhau. "
        'Trục unnecessary_holds đếm lần giữ báo cáo không lệch đáp án quá tau, tức là "không cần giữ" theo '
        "đúng dung sai tau mà chủ báo cáo chọn. cb_branch không dùng tau nên trên hình là một điểm (tau = 0); "
        "bảng ghi sai số của nó (không đổi theo tau) và số lần giữ của nó tính theo dung sai tau. Hình: "
        "`runs/figures/pareto_tau.png`.",
    ]
    for i, (cid, name) in enumerate(DRIFTS, 1):
        rows = [
            [f"{t:g}"]
            + [d.cell(cid, m, MAIN, tau=t) for m in ms]
            + [d.cell(cid, m, "cb_branch", tau=t) for m in ms[:3]]
            for t in TAUS_PARETO
        ]
        parts.append(
            f"### 4b.{i} {name}\n\n"
            + _table(
                ["tau"] + [f"{m} ({MAIN})" for m in ms] + [f"{m} (cb_branch)" for m in ms[:3]], rows
            )
        )
    return "\n\n".join(parts)


def _cmp(a, b) -> str:
    if a != a or b != b:
        return "chưa so được"
    return "thấp hơn" if a < b else ("cao hơn" if a > b else "bằng")


def sec_quick(d: Data) -> str:
    """Đọc nhanh: câu theo mẫu, chỉ điền số và chiều so sánh (không diễn giải)."""
    lines = ["## 3. Đọc nhanh (câu theo mẫu, số lấy từ mục 2)"]
    for cid, name in DRIFTS:
        g = {m: d.get(cid, m, MAIN)[0] for m in MAIN_METRICS}
        gc = {m: d.get(cid, m, "gate_revert")[0] for m in MAIN_METRICS}
        c = {m: d.get(cid, m, "cb_branch")[0] for m in MAIN_METRICS}
        p = {m: d.get(cid, m, "pin_only")[0] for m in MAIN_METRICS}

        def f(x, m):
            return fmt(x, math.nan, m)

        lines.append(
            f"- **{name}:** gate_revert_event có err_mean {f(g['err_mean'], 'err_mean')} (hoàn tác theo cột: "
            f"{f(gc['err_mean'], 'err_mean')}), "
            f"{_cmp(g['err_mean'], c['err_mean'])} cb_branch ({f(c['err_mean'], 'err_mean')}) và "
            f"{_cmp(g['err_mean'], p['err_mean'])} pin_only ({f(p['err_mean'], 'err_mean')}); err_mean_scalar "
            f"{f(g['err_mean_scalar'], 'err_mean_scalar')} so với {f(c['err_mean_scalar'], 'err_mean_scalar')} "
            f"của cb_branch ({_cmp(g['err_mean_scalar'], c['err_mean_scalar'])}); staleness_mean "
            f"{f(g['staleness_mean'], 'staleness_mean')} so với {f(c['staleness_mean'], 'staleness_mean')} của "
            f"cb_branch; unnecessary_holds {f(g['unnecessary_holds'], 'unnecessary_holds')} so với "
            f"{f(c['unnecessary_holds'], 'unnecessary_holds')} của cb_branch; wrong_releases "
            f"{f(g['wrong_releases'], 'wrong_releases')}; wrong_unlabeled "
            f"{f(g['wrong_unlabeled'], 'wrong_unlabeled')}; hold_recall {f(g['hold_recall'], 'hold_recall')}; "
            f"pin_fallback_rate {f(g['pin_fallback_rate'], 'pin_fallback_rate')}."
        )
    return "\n".join(lines)


def sec_ch1(d: Data) -> str:
    parts = ["## 4. CH1: giữ không cần thiết theo ngưỡng tau"]
    taus = [0.0, 0.01, 0.05]
    strats = ["cb_single", "cb_branch", "pin_only", "gate_drop", "gate_revert", MAIN, *ABL]
    for i, (cid, name) in enumerate(DRIFTS, 1):
        rows = [
            [STRAT_VI[s]]
            + [d.cell(cid, "unnecessary_holds", s, tau=t) for t in taus]
            + [d.cell(cid, "wrong_releases", s, tau=t) for t in taus]
            for s in strats
        ]
        hdr = (
            ["Chiến lược"]
            + [f"unnecessary_holds, tau={t:g}" for t in taus]
            + [f"wrong_releases, tau={t:g}" for t in taus]
        )
        parts.append(f"### 4.{i} {name}\n\n" + _table(hdr, rows))
    return "\n\n".join(parts)


def _sweep(
    d: Data, title: str, ids: list[tuple[str, str]], strats: list[str], metrics: list[str], **over
) -> str:
    rows = []
    for label, cid in ids:
        for s in strats:
            rows.append(
                [label, STRAT_VI[s], str(d.seeds_done(cid))]
                + [d.cell(cid, m, s, **over) for m in metrics]
            )
    return title + "\n\n" + _table(["Mức", "Chiến lược", "Seed"] + metrics, rows)


def sec_ch2(d: Data) -> str:
    parts = ["## 5. CH2: sai số và độ cũ theo thời gian lỗi tồn tại"]
    st = ["cb_branch", "pin_only", "gate_drop", "gate_revert", MAIN, *ABL]
    m = [
        "err_mean",
        "err_mean_scalar",
        "err_max",
        "staleness_mean",
        "unnecessary_holds",
        "pin_fallback_rate",
    ]
    k = 1
    for base in ("new_value", "unit"):
        ids = [
            ("duration = 1", f"{base}__duration_1"),
            ("duration = 5 (gốc)", f"base_{base}"),
            ("duration = 20", f"{base}__duration_20"),
        ]
        parts.append(_sweep(d, f"### 5.{k} Theo drift.duration · {base}", ids, st, m))
        k += 1
    for base in ("new_value", "unit"):
        ids = [
            ("fix_after = 2", f"{base}__fix_after_2"),
            ("fix_after = 5 (gốc)", f"base_{base}"),
            ("fix_after = 20", f"{base}__fix_after_20"),
            ("fix_after = null (không sửa)", f"{base}__fix_after_null"),
        ]
        parts.append(
            _sweep(
                d,
                f"### 5.{k} Theo drift.fix_after (đội nguồn sửa sau bao nhiêu lô) · {base}",
                ids,
                st,
                m,
            )
        )
        k += 1
    rows = []
    for base, levels in (
        ("new_value", (("0.3 (gốc)", "base_new_value"), ("0.7", "new_value__update_frac_0.7"))),
        (
            "unit",
            (
                ("0.0", "unit__update_frac_0"),
                ("0.3 (gốc)", "base_unit"),
                ("0.7", "unit__update_frac_0.7"),
            ),
        ),
    ):
        for label, cid in levels:
            a = d.get(cid, "err_mean", "gate_drop")
            b = d.get(cid, "err_mean", "gate_revert")
            e = d.get(cid, "err_mean", MAIN)

            def df(x, y):
                return x[0] - y[0] if x[0] == x[0] and y[0] == y[0] else math.nan

            rows.append(
                [
                    base,
                    label,
                    str(d.seeds_done(cid)),
                    fmt(*a, "err_mean"),
                    fmt(*b, "err_mean"),
                    fmt(*e, "err_mean"),
                    fmt(df(a, b), math.nan, "err_mean"),
                    fmt(df(a, e), math.nan, "err_mean"),
                ]
            )
    parts.append(
        f"### 5.{k} Ba cách làm sạch theo update_frac (CH2c): loại dòng, hoàn tác theo cột, theo sự kiện"
        "\n\n"
        + _table(
            [
                "Drift",
                "update_frac",
                "Seed",
                "err_mean gate_drop",
                "err_mean gate_revert",
                "err_mean gate_revert_event",
                "drop − theo cột",
                "drop − theo sự kiện",
            ],
            rows,
        )
    )
    k += 1
    m2 = ["err_mean", "err_mean_scalar", "unnecessary_holds", "wrong_releases", "pin_fallback_rate"]
    parts.append(
        _sweep(
            d,
            f"### 5.{k} Theo drift.rate · new_value",
            [
                ("rate = 0.1", "new_value__rate_0.1"),
                ("rate = 0.5", "new_value__rate_0.5"),
                ("rate = 1.0 (gốc)", "base_new_value"),
            ],
            ["cb_branch", "gate_revert", MAIN, *ABL],
            m2,
        )
    )
    k += 1
    parts.append(
        _sweep(
            d,
            f"### 5.{k} Theo drift.rate · unit",
            [
                ("rate = 0.1", "unit__rate_0.1"),
                ("rate = 0.5", "unit__rate_0.5"),
                ("rate = 1.0 (gốc)", "base_unit"),
            ],
            ["cb_branch", "gate_revert", MAIN, *ABL],
            m2,
        )
    )
    k += 1
    parts.append(
        _sweep(
            d,
            f"### 5.{k} Theo hệ số đổi đơn vị · unit",
            [
                ("factor = 1.1", "unit__factor_1.1"),
                ("factor = 2", "unit__factor_2"),
                ("factor = 10", "unit__factor_10"),
                ("factor = 1000 (gốc)", "base_unit"),
            ],
            ["cb_branch", "pin_only", "gate_revert", MAIN, *ABL],
            [
                "err_mean",
                "err_mean_scalar",
                "staleness_mean",
                "unnecessary_holds",
                "wrong_releases",
                "pin_fallback_rate",
            ],
        )
    )
    k += 1
    rows = []
    for cid, name in DRIFTS[:2]:
        for r in (1, 3, 6):
            for s in ("nothing", "cb_branch", MAIN, *ABL):
                rows.append(
                    [name.split(" ")[0], str(r), STRAT_VI[s]]
                    + [
                        d.cell(cid, mm, s, refresh_every=r)
                        for mm in (
                            "err_mean",
                            "staleness_mean",
                            "wrong_unlabeled",
                            "stale_unlabeled",
                        )
                    ]
                )
    parts.append(
        f"### 5.{k} Theo refresh_every (replay)\n\n"
        + _table(
            [
                "Drift",
                "refresh_every",
                "Chiến lược",
                "err_mean",
                "staleness_mean",
                "wrong_unlabeled",
                "stale_unlabeled",
            ],
            rows,
        )
    )
    k += 1
    rows = []
    for cid, name in DRIFTS + [
        ("new_value__fix_after_null", "new_value, không sửa (fix_after = null)"),
        ("unit__fix_after_null", "unit, không sửa (fix_after = null)"),
    ]:
        for mh, label in ((-1, "None"), (3, "3"), (8, "8")):
            for s in ("cb_single", "cb_branch", "pin_only", "gate_drop", "gate_revert", MAIN, *ABL):
                rows.append(
                    [name.split(" (")[0], label, STRAT_VI[s]]
                    + [
                        d.cell(cid, mm, s, max_hold=mh)
                        for mm in (
                            "err_mean",
                            "err_mean_scalar",
                            "staleness_mean",
                            "wrong_releases",
                            "wrong_unlabeled",
                            "hold_recall",
                        )
                    ]
                )
    parts.append(
        f"### 5.{k} Theo hạn giữ max_hold (replay, áp như nhau cho mọi chiến lược có giữ)\n\n"
        + _table(
            [
                "Drift",
                "max_hold",
                "Chiến lược",
                "err_mean",
                "err_mean_scalar",
                "staleness_mean",
                "wrong_releases",
                "wrong_unlabeled",
                "hold_recall",
            ],
            rows,
        )
    )
    return "\n\n".join(parts)


def sec_ch3(d: Data) -> str:
    parts = ["## 6. CH3: bộ phát hiện không hoàn hảo"]
    m = [
        "err_mean",
        "err_mean_scalar",
        "wrong_releases",
        "wrong_unlabeled",
        "unnecessary_holds",
        "pin_fallback_rate",
    ]
    k = 1
    for base in ("new_value", "unit"):
        for axis in ("precision", "recall"):
            ids = [(f"{axis} = 1.0 (gốc)", f"base_{base}")] + [
                (f"{axis} = {lv:g}", f"{base}__{axis}_{lv:g}") for lv in (0.9, 0.7, 0.5)
            ]
            parts.append(
                _sweep(
                    d,
                    f"### 6.{k} Theo event_{axis} · {base}",
                    ids,
                    ["cb_branch", "gate_revert", MAIN, *ABL],
                    m,
                )
            )
            k += 1
    rows = []
    for cid, name in DRIFTS[:2]:
        for fp, fn in ((0.0, 0.0), (0.05, 0.0), (0.0, 0.05), (0.05, 0.05)):
            for s in ("alert_only", "cb_single", "cb_branch", MAIN, *ABL):
                rows.append(
                    [name.split(" ")[0], f"{fp:g}", f"{fn:g}", STRAT_VI[s]]
                    + [
                        d.cell(cid, mm, s, batch_fp=fp, batch_fn=fn)
                        for mm in ("unnecessary_holds", "wrong_unlabeled", "err_mean")
                    ]
                )
    parts.append(
        f"### 6.{k} Báo nhầm / bỏ sót cả lô (batch_fp, batch_fn; replay)\n\n"
        + _table(
            [
                "Drift",
                "batch_fp",
                "batch_fn",
                "Chiến lược",
                "unnecessary_holds",
                "wrong_unlabeled",
                "err_mean",
            ],
            rows,
        )
    )
    k += 1
    rows = []
    for cid, name in DRIFTS:
        for hs in ("default", "no_truth"):
            rows.append(
                [name.split(" ")[0], hs]
                + [
                    d.cell(cid, mm, MAIN, hyp_set=hs)
                    for mm in ("wrong_releases", "err_mean", "unnecessary_holds", "range_coverage")
                ]
            )
    parts.append(
        f"### 6.{k} Tập giả thuyết thiếu cách hiểu đúng (hyp_set = no_truth) · gate_revert_event\n\n"
        + _table(
            [
                "Drift",
                "hyp_set",
                "wrong_releases",
                "err_mean",
                "unnecessary_holds",
                "range_coverage",
            ],
            rows,
        )
    )
    k += 1
    rows = []
    for base in ("new_value", "unit"):
        for label, cid in (("oracle", f"base_{base}"), ("sql", f"{base}__detector_sql")):
            rows.append(
                [
                    base,
                    label,
                    str(d.seeds_done(cid)),
                    d.cell(cid, "mark_precision", "_run"),
                    d.cell(cid, "mark_recall", "_run"),
                    d.cell(cid, "err_mean", MAIN),
                    d.cell(cid, "wrong_unlabeled", MAIN),
                    d.cell(cid, "pin_fallback_rate", MAIN),
                ]
            )
    parts.append(
        f"### 6.{k} Luật SQL của sản phẩm (SqlDetector) so với oracle (CH4: đánh dấu dòng)\n\n"
        + _table(
            [
                "Drift",
                "Bộ phát hiện",
                "Seed",
                "mark_precision",
                "mark_recall",
                "err_mean gate_revert_event",
                "wrong_unlabeled gate_revert_event",
                "pin_fallback_rate gate_revert_event",
            ],
            rows,
        )
    )
    return "\n\n".join(parts)


def sec_cost(d: Data) -> str:
    phases = ["gen", "apply", "detect", "run_full", "run_views", "run_hyp"]
    rows = []
    for cid, name in DRIFTS:
        rows.append(
            [name.split(" ")[0]]
            + [d.cell(cid, f"cost_ms_per_batch_{p}", "_run") for p in phases]
            + [
                d.cell(cid, "cost_ms_per_batch", "_run"),
                d.cell(cid, "run_seconds", "_run"),
                d.cell(cid, "storage_ratio", "_run"),
                d.cell(cid, "storage_ratio_rows", "_run"),
            ]
        )
    return (
        f"## 7. Chi phí và lưu trữ (SF {d.run_cfg().sf:g}, DuckDB)\n\n"
        + _table(
            ["Drift"]
            + [f"ms/lô {p}" for p in phases]
            + ["ms/lô tổng", "giây/lần chạy", "storage_ratio (byte)", "storage_ratio (dòng)"],
            rows,
        )
        + f"\n\nThời gian đo khi nhiều lần chạy song song trên cùng máy ({d.parallel()}); "
        "không phải số đo khi chạy một mình. Ba cấu hình trên không dùng cache luồng; các cấu hình chỉ "
        "khác bộ phát hiện nạp log và kết quả truth/full từ cache nên có phase gen, apply, run_full "
        "thấp hơn (§10.4)."
    )


TRINO_CFGS = ["base_unit", "base_new_value"]
TRINO_PHASES = [
    ("full", "16 báo cáo trên `full`"),
    ("clean_views", "`revert_event` × báo cáo đọc cột của sự cố"),
    ("hyp", "Giả thuyết × báo cáo đọc cột của sự cố"),
    ("revert_event_update", "Cập nhật `revert_event_lineitem` (áp lô, ghi đè bảng Iceberg, tag)"),
    ("views", "Tạo view của lô"),
    ("decide", "Quyết định (`decide_core`)"),
    ("write", "Ghi `report_results`"),
    ("total", "**Tổng một lô**"),
]


def t4_path(runs: Path, cfg_id: str) -> Path:
    """File số đo T4 (chi phí trên Trino) mà demo ghi (`python -m demo serve-trino --production`) và mục 7b đọc."""
    return Path(runs) / "m7" / f"t4_production_{cfg_id}.json"


def sec_trino_cost(runs: Path) -> str:
    """Chi phí trên Trino (M7, `python -m demo serve-trino --production`), đọc runs/m7/t4_production_<cấu hình>.json."""
    import json

    parts = [
        "## 7b. Chi phí trên Trino (chế độ production)",
        "Đo bằng `python -m demo serve-trino --production` (M7, SPEC §14): chỉ chạy những gì sản phẩm cần để quyết định và "
        "hiển thị (16 báo cáo trên `full`; `revert_event` và các giả thuyết cho báo cáo đọc cột của sự cố đang "
        "mở), Trino một nút, 4 truy vấn song song, seed 0, mọi lô 0–30. Lô có sự cố: có ít nhất một sự cố mở. "
        'Cột "÷ full" là tỉ lệ so với chạy 16 báo cáo trên `full` ở cùng loại lô. Nguồn: '
        "`runs/m7/t4_production_<cấu hình>.json`.",
    ]
    hdr = ["Phần", "Lô có sự cố: ms/lô", "÷ full", "Lô không có sự cố: ms/lô", "÷ full"]
    for i, cid in enumerate(TRINO_CFGS, 1):
        p = t4_path(Path(runs), cid)
        rec = json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
        k = rec["ms_by_kind"] if rec else {}
        rows = []
        for key, label in TRINO_PHASES:
            row = [label]
            for kind in ("co_su_co", "khong_su_co"):
                d = k.get(kind)
                if not d:
                    row += ["—", "—"]
                    continue
                v, f = d.get(key, 0.0), d["full"]
                row += [f"{v:.0f}", f"{v / f:.2f}" if f else "—"]
            rows.append(row)
        info = (
            "chưa đo"
            if rec is None
            else f"SF {rec['sf']:g}, {k.get('co_su_co', {}).get('n', 0)} lô có sự cố, "
            f"{k.get('khong_su_co', {}).get('n', 0)} lô không có; so với DuckDB: {rec['n_checked']} kết quả, "
            f"lệch {rec['mismatch']}; quyết định lệch {rec['decision_mismatch']}"
        )
        parts.append(f"### 7b.{i} `{cid}` ({info})\n\n" + _table(hdr, rows))
    return "\n\n".join(parts)


def sec_all(d: Data, ids: list[str]) -> str:
    cols = [
        ("err_mean", MAIN),
        ("err_mean", "gate_revert"),
        ("err_mean", "gate_drop"),
        ("err_mean", "cb_branch"),
        ("err_mean_scalar", MAIN),
        ("err_mean_scalar", "cb_branch"),
        ("staleness_mean", MAIN),
        ("staleness_mean", "cb_branch"),
        ("unnecessary_holds", MAIN),
        ("unnecessary_holds", "cb_branch"),
        ("wrong_releases", MAIN),
        ("wrong_unlabeled", MAIN),
        ("hold_recall", MAIN),
        ("pin_fallback_rate", MAIN),
    ]
    rows = []
    for cid in ids:
        rows.append(
            [f"`{cid}`", str(d.seeds_done(cid))]
            + [d.cell(cid, m, s, with_ci=False) for m, s in cols]
            + [
                d.cell(cid, "mark_precision", "_run", with_ci=False),
                d.cell(cid, "mark_recall", "_run", with_ci=False),
            ]
        )
    hdr = ["Cấu hình", "Seed"] + [f"{m} ({s})" for m, s in cols] + ["mark_precision", "mark_recall"]
    return (
        "## 8. Toàn bộ cấu hình (tham số mặc định, trung bình qua seed, không ghi KTC)\n\n"
        + _table(hdr, rows)
    )


def _oracle_perfect(cfg) -> bool:
    det = cfg.detector
    return det.kind == "oracle" and det.event_precision == 1.0 and det.event_recall == 1.0


INV_REFRESH = (1, 3)


def invariant_checks(runs: Path, cfg_ids: list[str] | None = None) -> dict:
    """Bất biến §11.5 trên dữ liệu đã chạy, ở refresh_every 1 và 3 (v2). Trả {mã: [đạt, vi phạm, ví dụ]}."""
    d = Data(runs)
    cfgs = [d.cfg(c) for c in cfg_ids] if cfg_ids else [c for c in variants()]
    cfgs = [c for c in cfgs if _oracle_perfect(c)]
    checks = {k: [0, 0, []] for k in ("wu", "wr", "pass", "uh", "lc")}
    for c in cfgs:
        ps = d.per_seed(c.id)
        if ps is None:
            continue
        if "max_hold" not in ps.columns:
            ps["max_hold"] = -1
        base = ps[
            (ps.tau == 0)
            & (ps.batch_fp == 0)
            & (ps.batch_fn == 0)
            & (ps.hyp_set == "default")
            & (ps.max_hold == -1)
        ]
        for r in INV_REFRESH:
            m = base[base.refresh_every == r]
            for seed, g in m.groupby("seed"):
                v = {(x.strategy, x.metric): x.value for x in g.itertuples()}
                tag = f"{c.id}/seed={seed}/refresh={r}"
                ok = all(
                    v.get((s, "wrong_unlabeled_all"), 1) == 0
                    for s in (
                        "cb_single",
                        "cb_branch",
                        "pin_only",
                        "gate_drop",
                        "gate_revert",
                        MAIN,
                    )
                )
                _tally(checks["wu"], ok, tag)
                _tally(
                    checks["wr"],
                    all(v.get((s, "wrong_releases_all"), 1) == 0 for s in ("gate_revert", MAIN)),
                    tag,
                )
                _tally(
                    checks["uh"],
                    v.get((MAIN, "unnecessary_holds_all"), 1)
                    <= v.get(("cb_branch", "unnecessary_holds_all"), 0),
                    tag,
                )
        for sd in sorted((d.runs / c.id).glob("seed=*")):
            p = sd / "trace.parquet"
            if not p.exists():
                continue
            tr = pd.read_parquet(p)
            _tally(
                checks["pass"],
                bool((tr[tr["mode"] == "pass"].err <= 1e-9).all()),
                f"{c.id}/{sd.name}",
            )
            if c.drift.type == "new_value":
                t = tr[
                    tr.strategy.isin(["cb_branch", "gate_revert", MAIN])
                    & tr.report_id.isin(["line_count", "orders_total"])
                ]
                _tally(checks["lc"], set(t["mode"]) <= {"full"}, f"{c.id}/{sd.name}")
    return checks


INV_NAMES = {
    "wu": "wrong_unlabeled = 0 với cb_single, cb_branch, pin_only, gate_drop, gate_revert, gate_revert_event "
    "(refresh 1 và 3)",
    "wr": "wrong_releases = 0 với gate_revert và gate_revert_event (refresh 1 và 3)",
    "pass": "mọi cặp ở chế độ pass có deviation(hiển thị, đáp án) ≤ 1e-9 (refresh 1)",
    "uh": "unnecessary_holds(gate_revert_event) ≤ unnecessary_holds(cb_branch) (refresh 1 và 3)",
    "lc": "line_count, orders_total không bao giờ bị giữ (cb_branch, gate_revert, gate_revert_event; "
    "drift new_value)",
}


def sec_invariants(d: Data) -> str:
    checks = invariant_checks(d.runs)
    rows = []
    for k, title in INV_NAMES.items():
        ok, bad, ex = checks[k]
        n = ok + bad
        status = "—" if n == 0 else ("ĐẠT" if bad == 0 else "KHÔNG ĐẠT")
        rows.append([title, str(n), str(bad), status, ", ".join(ex[:5]) or "—"])
    return (
        "## 9. Kiểm tra bất biến §11.5 trên dữ liệu benchmark\n\n"
        "Áp cho mọi cấu hình có oracle hoàn hảo, tham số replay mặc định (tau = 0, batch_fp = batch_fn = 0, "
        "hyp_set = default, max_hold = None), refresh_every 1 và 3, tính trên mọi lô 1–n_batches. Một "
        "dòng kiểm = một (cấu hình, seed, refresh_every).\n\n"
        + _table(
            ["Bất biến", "Số lần kiểm", "Số lần vi phạm", "Kết quả", "Ví dụ vi phạm (tối đa 5)"],
            rows,
        )
    )


def _tally(slot, ok: bool, name: str) -> None:
    if ok:
        slot[0] += 1
    else:
        slot[1] += 1
        slot[2].append(name)


def sec_figures(runs: Path, out: Path) -> str:
    figs = [
        ("CH1: unnecessary_holds theo tau", "ch1_unnecessary_holds_theo_tau"),
        ("CH2a: err_mean theo duration", "ch2a_err_mean_theo_duration"),
        ("CH2a': err_mean theo fix_after", "ch2a_err_mean_theo_fix_after"),
        ("CH2b: sai số từng lô, new_value, seed 0", "ch2b_sai_so_theo_lo_base_new_value"),
        ("CH2b: sai số từng lô, unit, seed 0", "ch2b_sai_so_theo_lo_base_unit"),
        ("CH2c: drop − revert theo update_frac", "ch2c_drop_tru_revert_theo_update_frac"),
        ("CH3: theo precision / recall", "ch3_theo_precision_recall"),
        (
            "Pareto theo tau: unnecessary_holds / err_mean_fixed, err_mean_scalar_fixed",
            "pareto_tau",
        ),
        ("Chi phí và lưu trữ", "chi_phi_va_luu_tru"),
    ]
    rows = []
    for title, name in figs:
        p = Path(runs) / "figures" / f"{name}.png"
        rel = os.path.relpath(p, Path(out).parent)
        rows.append(
            [title, f"[{rel}]({rel})" if p.exists() else "— (chưa vẽ: `python -m bench plot`)"]
        )
    return "## 10. Biểu đồ\n\n" + _table(["Biểu đồ", "File"], rows)


def _viol_txt(h: dict) -> str:
    v = h["viol"]
    na, nb = sum(x[0] for x in v.values()), sum(x[1] for x in v.values())
    where = (
        ", ".join(f"`{c}`/`{r}` ({x[1]})" for (c, r), x in sorted(v.items()) if x[1]) or "không có"
    )
    return (
        f"Trên mọi cấu hình (tham số mặc định), số cặp clean của gate_revert_event vi phạm vế (a) "
        f'"> nothing + 0.01" là {na}, vế (b) "> 0.1 và > gate_drop + 0.01" là {nb}: {where}.'
    )


def sec_limits(h: dict) -> str:
    items = [
        "Kết quả mặc định dùng bộ phát hiện oracle hoàn hảo nên là **cận trên**; mục 6 cho thấy kết quả khi "
        "bộ phát hiện báo nhầm, bỏ sót, hoặc dùng luật thống kê.",
        "Khung nhìn sạch (`clean`) làm số **thiếu** chứ không làm số **đúng**: dòng chưa từng có giá trị "
        "sạch bị loại, dòng bị đổi nghĩa quay về giá trị sạch trước đó. err_mean của các cổng ở chế độ "
        "clean vì thế khác 0.",
        "Hoàn tác theo cột (gate_revert) chỉ đúng khi sự kiện gây lỗi chỉ đổi cột drift. Với new_value, sự kiện "
        "trả hàng đổi cả `l_returnflag` và `l_linestatus`: hoàn tác theo cột cho tổ hợp (N, F) không có trong dữ "
        "liệu sạch. Hoàn tác theo sự kiện (gate_revert_event, §6.4) bỏ qua cả sự kiện gây lỗi; nó đúng dưới các "
        "giả định của §6.4 (sự kiện không nghi lỗi được tin cả dòng).",
        "Hoàn tác có thể làm số **tệ hơn** không làm gì. Ví dụ `nonreturned_lines` (`COUNT(*) WHERE "
        "l_returnflag IN ('A', 'N')`): giá trị lỗi 'X' và giá trị đúng 'R' đều bị bộ lọc loại, nên báo cáo đúng tuyệt "
        "đối trên dữ liệu bẩn; hoàn tác (theo cột hay theo sự kiện) đưa dòng về giá trị trước lỗi 'N' nên đếm thêm, "
        "sai số tới 0.0036 (`new_value__duration_20`, 20 seed). Báo cáo này được `pass` khi tau ≥ 0.01. Mục 2c đếm mọi cặp như vậy.",
        "Với drift unit, `top10_parts` (top 10 part theo doanh thu) có thể lệch tới 0.5 ở chế độ clean: dòng chèn "
        "trong cửa sổ drift không có giá trị sạch nên mọi cách làm sạch đều loại nó, làm đổi thứ hạng ở biên top 10; "
        "độ lệch topk rời rạc theo bậc 1/k nên một lần đổi chỗ đã là 0.1. `nothing` lệch 0.9–1.0, cb_branch lệch tới "
        "0.6. Mục 2c liệt kê các cặp này.",
        "**Giữ giá cũ** (hoàn tác theo sự kiện và theo cột, không có ở loại dòng). Khi sự kiện gây lỗi là một lần "
        "cập nhật thật (đổi giá) bị nhân hệ số, hoàn tác bỏ qua cả phần thay đổi thật bên trong sự kiện đó, nên dòng "
        "giữ giá trước lần cập nhật; loại dòng thì bỏ hẳn dòng. Đây là tính chất của định nghĩa (§6.4: khung nhìn "
        '"thiếu hoặc cũ" nhưng không chứa giá trị sai), không phải lỗi. Ví dụ `unit__duration_20`, seed 11, lô 22: '
        "`v_revert_event` có 1 206 dòng mà `l_extendedprice` lệch đáp án với tỉ lệ 0.91–1.11 (đều bằng một giá trị "
        "sạch có trước, không dòng nào mang giá × 1000), thiếu thêm 7 683 dòng chèn trong cửa sổ drift; ở "
        "`top10_parts`, hoàn tác trượt 3/10 part còn loại dòng trượt 1/10. "
        + _viol_txt(h)
        + " Đây là đánh đổi, không "
        "phải một bên luôn hơn: ở `unit__duration_20`, `top10_parts`, trên 500 cặp mà cả hai cổng đều clean, hoàn tác "
        "thua loại dòng hơn 0.01 ở 17 cặp và hơn loại dòng hơn 0.01 ở 51 cặp; gộp mọi cấu hình unit, xem mục 2d.",
        "Đội nguồn trong mô phỏng sửa **mọi** dòng lỗi ở đúng một lô F (§5.6). Ngoài đời, sửa có thể từng phần "
        "hoặc không bao giờ xảy ra; cấu hình `fix_after = null` đo trường hợp không sửa.",
        "Kiểm tra phần dư (`residual`) dùng chính luật của kiểu drift (giá trị lạ, r ≥ 5). Lỗi mà luật không "
        "thấy (ví dụ đổi đơn vị với hệ số nhỏ) không làm phần dư > 0; khi đó cổng dựa vào mức chắc chắn của "
        "sự cố (`low` → `pin`).",
        "Với batch_fn > 0, một lô bị bỏ sót đưa báo cáo về `full` (không nhãn), nên chuỗi giữ liên tục bị cắt và "
        "bộ đếm hạn giữ tính lại từ đầu; circuit breaker ở lô bỏ sót làm mới ra số sai rồi giữ luôn số đó.",
        "`wrong_releases` và `wrong_unlabeled` xét tại lô dữ liệu đang hiện (v2): số cũ nhưng đúng ở lô của nó "
        "khi làm mới thưa không bị tính là thả nhầm; lỗi do độ cũ nằm ở `stale_unlabeled`.",
        "Khi bộ phát hiện bỏ sót sự kiện (event_recall < 1), sự kiện lỗi không được đánh dấu nằm trong khung nhìn "
        "sạch và trong mọi view giả thuyết như nhau, nên phép thử độ nhạy có thể `pass` một báo cáo đang sai: "
        "wrong_releases của gate_revert_event > 0 ở `unit__recall_0.5` (mục 6), trong khi circuit breaker không "
        "thả nhầm vì không dựa vào nhãn từng dòng.",
        "err_mean, err_max (và bản `_scalar`) là trung bình trên các báo cáo bị ảnh hưởng thật; khi không báo cáo "
        "nào lệch quá tau (null_spike với tau ≥ 0.01, hoặc không có báo cáo scalar nào bị ảnh hưởng ở new_value) "
        "tập này rỗng và ô ghi `—` (NaN), không phải lỗi.",
        "Circuit breaker được dựng lại từ log theo đúng cơ chế (giữ kết quả lần làm mới trước), không chạy "
        "sản phẩm thương mại nào.",
        "Phép thử độ nhạy chỉ đảm bảo với các giả thuyết đã khai báo; mục 6 (hyp_set = no_truth) "
        "đo trường hợp thiếu cách hiểu đúng.",
        "Mỗi sự cố được xét riêng, không tổ hợp chéo giả thuyết giữa nhiều sự cố (§17).",
        "Dữ liệu là TPC-H có chèn lỗi; tập 16 báo cáo do đặc tả chọn. Thời gian đo trên một máy, chạy song song.",
    ]
    from bench.report_m14 import limits_items

    items += limits_items()
    return "## 11. Giới hạn của kết quả\n\n" + "\n".join(f"- {s}" for s in items)


def write_report(runs: Path, out: Path) -> Path:
    d = Data(runs)
    ids = [c.id for c in variants()]
    head = (
        "# Báo cáo benchmark ReadGuard (v2): cách ly theo từng báo cáo ở tầng đọc\n\n"
        "> Sinh tự động bằng `python -m bench report` từ `runs/`. **Mẫu cố định:** mọi mục, bảng, hàng, cột "
        "luôn có mặt theo cùng thứ tự qua mọi lần đo; ô chưa có dữ liệu ghi `—`. Số dạng "
        "`trung bình ± nửa KTC 95%`. Số liệu, trừ thời gian chạy, tất định theo seed. Đặc tả: "
        "`SPEC.md` (v2); quyết định: `DECISIONS.md`; nhật ký các bậc chạy: `PILOT.md`; kết quả v1: "
        "`BAO_CAO_BENCHMARK_v1.md`."
    )
    from bench import report_b4 as b4
    from bench import report_m14 as m14

    ho = m14.holdout_data(runs)
    h = headtohead(d, ids)
    body = [
        head,
        sec_key(d, h, ids, m14.key_items(d, ho)),
        sec_info(d, ids),
        sec_setup(d),
        sec_main(d),
        sec_modes(d),
        sec_clean_vs_nothing(d, ids),
        sec_headtohead(h),
        sec_ablation(d),
        sec_quick(d),
        sec_ch1(d),
        sec_pareto(d),
        sec_ch2(d),
        sec_ch3(d),
        sec_cost(d),
        sec_trino_cost(runs),
        sec_all(d, ids),
        sec_invariants(d),
        sec_figures(runs, out),
        sec_limits(h),
        m14.sec_holdout(d, ho),
        m14.sec_mixed(d),
        m14.sec_wap(d),
        m14.sec_err_now(d),
        m14.sec_losses(d, ho),
        b4.sec_attribution(d),
    ]
    Path(out).write_text("\n\n".join(body) + "\n", encoding="utf-8")
    return Path(out)
