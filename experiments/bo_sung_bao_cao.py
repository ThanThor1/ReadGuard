"""Bảng của phân tích bổ sung ngoài kế hoạch → `experiments/BO_SUNG.md` (gọi qua `bo_sung.py bao_cao`).

Độ đo theo seed tính bằng `rgx.metrics.one` (đúng hàm của báo cáo chính), cộng vài độ đo mới (`them`). Thống kê như
Bảng 4.13: hiệu theo cặp seed, KTC 95% bootstrap (`rgx.stats.mean_ci`), Wilcoxon dấu hạng chính xác, hiệu chỉnh Holm
trong từng bảng.
"""

from __future__ import annotations

import json
import multiprocessing as mp
import platform
import subprocess
import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
from rgx import metrics, stats
from rgx.metrics import INTERVENE, gt
from rgx.scenario import EPS, MAIN, RAND, TEN_LOI
from rgx.tables import num, pct

EXP = Path(__file__).resolve().parent
MAIN_RES = EXP / "results"
OUT = EXP / "results_bosung"
SEEDS = list(range(30))
LOAI = ["new_value", "unit", "null"]
THRS = [0.005, 0.01, 0.02]
COLS = [
    "method", "report_id", "grp", "batch", "mode", "labeled", "read_batch", "shown", "current",
    "covered", "dev", "dev_unc", "dev_current", "hit", "proc_s", "config", "seed",
]  # fmt: skip
PP = {
    "warn": "Cảnh báo",
    "wap": "Ngắt lan truyền",
    "drop": "Loại bỏ bản ghi lỗi",
    "rg": "ReadGuard",
    "oracle_pick": "Oracle",
    "drop_lin": "Loại bỏ bản ghi + lineage",
    "rg_bodong": "ReadGuard bỏ dòng",
    "rg_cell": "ReadGuard, CLEAN theo cột",
}
OLD4 = ["warn", "wap", "drop", "rg"]
SHOW_CURRENT = ["full", "pass", "warn"]  # chế độ hiển thị số trên dữ liệu hiện tại


# ---- độ đo theo seed -------------------------------------------------------------------------------------------
def them(x: pd.DataFrame) -> dict:
    """Độ đo mới của Việc 1b, 1c, 4 cho một (cấu hình, seed, cách xử lý)."""
    mode = x["mode"].to_numpy()
    dev = x.dev.to_numpy(dtype=float)
    cur = x.dev_current.to_numpy(dtype=float)
    inter = np.isin(mode, INTERVENE)
    cur_wrong = gt(cur, EPS)
    show_cur = np.isin(mode, SHOW_CURRENT)
    out = {
        "n_cur_wrong": int(cur_wrong.sum()),
        "n_leak": int((cur_wrong & show_cur).sum()),
        "n_leak_unl": int((cur_wrong & (mode == "full")).sum()),
        "n_clean": int((mode == "clean").sum()),
        "n_clean_wrong": int(((mode == "clean") & gt(dev, EPS)).sum()),
    }
    out["leak"] = out["n_leak"] / out["n_cur_wrong"] if out["n_cur_wrong"] else np.nan
    out["leak_unl"] = out["n_leak_unl"] / out["n_cur_wrong"] if out["n_cur_wrong"] else np.nan
    for t in THRS:
        ok = ~gt(cur, t)
        out[f"fi_{t:g}"] = (inter & ok).sum() / ok.sum() if ok.sum() else np.nan
    return out


def ghep(by: dict) -> dict:
    """Hai cách xử lý dựng lại từ kết quả đã lưu (Việc 1d), dòng thẳng hàng theo (lô, báo cáo)."""
    drop, warn, rg = by["drop"], by["warn"], by["rg"]
    for x in (warn, rg):
        assert (x.batch.to_numpy() == drop.batch.to_numpy()).all()
        assert (x.report_id.to_numpy() == drop.report_id.to_numpy()).all()
    # Loại bỏ bản ghi + lineage: nhóm (a) lấy số hiện tại (dòng của Cảnh báo: báo cáo nhóm (a) không đọc cột lỗi
    # nên Cảnh báo hiện số hiện tại, chế độ full, không nhãn); nhóm khác lấy số của Loại bỏ bản ghi lỗi.
    a = (drop.grp == "a").to_numpy()
    assert (warn["mode"].to_numpy()[a] == "full").all()
    dl = pd.concat([drop[~a], warn[a]]).sort_index()
    # ReadGuard bỏ dòng: ở cặp ReadGuard chọn CLEAN, thay bằng số của Loại bỏ bản ghi lỗi.
    c = (rg["mode"] == "clean").to_numpy()
    rb = pd.concat([rg[~c], drop[c]]).sort_index()
    dl["method"], rb["method"] = "drop", "rg"  # ngưỡng τ của độ đo PASS: ε
    for x in (dl, rb):
        for k in ("labeled", "hit"):
            x[k] = x[k].astype(bool)
        for k in ("batch", "read_batch"):
            x[k] = x[k].astype(int)
    return {"drop_lin": dl, "rg_bodong": rb}


def per_file(path: str) -> list[dict]:
    g = pd.read_parquet(path, columns=COLS)
    by = {
        m: x.sort_values(["batch", "report_id"], kind="stable").reset_index(drop=True)
        for m, x in g.groupby("method", sort=False)
        if m in PP
    }
    # Quy ước của khóa luận (Bảng 4.4): Loại bỏ bản ghi lỗi không gắn nhãn cho người đọc, nên mọi
    # số sai của nó là sai không nhãn. "ReadGuard bỏ dòng" vẫn gắn nhãn CLEAN của ReadGuard ở các cặp được thay.
    d = by["drop"]
    d["labeled"] = d["labeled"].astype(bool) & (d["mode"] != "drop")
    by.update(ghep(by))
    rb = by["rg_bodong"]
    rb.loc[rb["mode"] == "drop", "labeled"] = True
    rows = []
    for m, x in by.items():
        rows.append(
            {
                "config": x.config.iloc[0],
                "seed": int(x.seed.iloc[0]),
                "method": m,
                **metrics.one(x),
                **them(x),
            }
        )
    metrics._rows.cache_clear()
    return rows


def theo_report(path: str) -> pd.DataFrame:
    """Sai số trung bình theo báo cáo (Việc 5)."""
    g = pd.read_parquet(
        path, columns=["method", "report_id", "grp", "dev", "dev_current", "mode", "config", "seed"]
    )
    return g[g.method.isin(OLD4)]


def files_of(res: Path, cid: str) -> list[str]:
    return [str(res / "runs" / cid / f"seed={s}.pairs.parquet") for s in SEEDS]


def tinh(jobs: int) -> None:
    """Độ đo theo seed của mọi cấu hình cần dùng → results_bosung/bo_sung_seed.parquet."""
    files = [f for t in LOAI for f in files_of(MAIN_RES, MAIN[t].id)]
    files += files_of(MAIN_RES, RAND.id)
    from bo_sung import DETECTORS

    for loai in (
        "new_value",
        "unit",
    ):  # Bảng 4.17 gốc (phần dư bằng luật SQL), để đối chiếu với Việc 2
        for r, p in DETECTORS:
            if (r, p) != (1.0, 1.0):
                files += files_of(MAIN_RES, replace(MAIN[loai], recall=r, precision=p).id)
    files += sorted(str(p) for p in (OUT / "runs").glob("*/seed=*.pairs.parquet"))
    t = time.time()
    with mp.get_context("spawn").Pool(jobs, maxtasksperchild=20) as p:
        rows = [r for rs in p.imap_unordered(per_file, files) for r in rs]
    pd.DataFrame(rows).to_parquet(OUT / "bo_sung_seed.parquet", index=False)
    rep = pd.concat(
        [theo_report(f) for t in ("new_value",) for f in files_of(MAIN_RES, MAIN[t].id)]
    )
    rep = pd.concat([rep, *(theo_report(f) for f in files_of(MAIN_RES, RAND.id))])
    rep.to_parquet(OUT / "viec5_theo_bao_cao.parquet", index=False)
    (OUT / "tinh.json").write_text(json.dumps({"files": len(files), "giay": time.time() - t}))


# ---- dựng bảng -------------------------------------------------------------------------------------------------
class Data:
    def __init__(self) -> None:
        self.m = pd.read_parquet(OUT / "bo_sung_seed.parquet")
        self.old = pd.read_parquet(MAIN_RES / "metrics_seed.parquet")

    def get(self, cid: str, method: str, old: bool = False) -> pd.DataFrame:
        src = self.old if old else self.m
        x = src[(src.config == cid) & (src.method == method) & src.seed.isin(SEEDS)].sort_values(
            "seed"
        )
        assert len(x) == len(SEEDS), (cid, method, len(x))
        return x.reset_index(drop=True)


def fmt(key: str):
    return (lambda v: num(v, 2)) if key.startswith("stale") else (lambda v: pct(v, 1))


def ci(values, key: str) -> str:
    m, lo, hi = stats.mean_ci(values)
    f = fmt(key)
    return "k.a.d." if np.isnan(m) else f"{f(m)} [{f(lo)}; {f(hi)}]"


def pooled(x: pd.DataFrame, a: str, b: str) -> str:
    den = int(x[b].sum())
    return f"{pct(x[a].sum() / den, 1)} ({int(x[a].sum())}/{den})" if den else "k.a.d."


def p_str(p: float) -> str:
    return "—" if np.isnan(p) else ("< 0,001" if p < 0.001 else num(p, 3))


class Tests:
    """Một họ kiểm định (một bảng): hiệu theo cặp seed A − B, KTC bootstrap, Wilcoxon, Holm trong họ."""

    def __init__(self) -> None:
        self.rows: list[dict] = []

    def add(self, key: str, a: pd.DataFrame, b: pd.DataFrame, **tags) -> dict:
        assert (a.seed.to_numpy() == b.seed.to_numpy()).all()
        d = a[key].to_numpy(dtype=float) - b[key].to_numpy(dtype=float)
        m, lo, hi = stats.mean_ci(d)
        same = bool(np.nanmax(np.abs(d)) < 1e-12) if (~np.isnan(d)).any() else True
        r = {
            **tags,
            "key": key,
            "diff": m,
            "lo": lo,
            "hi": hi,
            "p": stats.wilcoxon_exact(d),
            "same": same,
        }
        self.rows.append(r)
        return r

    def finish(self) -> list[dict]:
        for r, p in zip(self.rows, stats.holm([r["p"] for r in self.rows]), strict=True):
            r["p_holm"] = p
        return self.rows


def diff_str(r: dict) -> str:
    if r["same"]:
        return "0 (bằng nhau ở mọi seed)"
    f = (lambda v: num(v, 2)) if r["key"].startswith("stale") else (lambda v: num(100 * v, 2))
    sig = "" if r["p_holm"] < 0.05 else ", không có ý nghĩa"
    return f"{f(r['diff'])} [{f(r['lo'])}; {f(r['hi'])}] (p = {p_str(r['p_holm'])}{sig})"


def md(rows: list[dict]) -> str:
    cols = list(rows[0])
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join(str(r.get(c, "")) for c in cols) + " |" for r in rows]
    return "\n".join(out) + "\n"


def kiem_tra(d: Data) -> str:
    """So độ đo theo seed tính lại với `results/metrics_seed.parquet` (bản đã dùng cho Bảng 4.13)."""
    keys = [
        "stale",
        "err_mean",
        "wrong_rate",
        "fi_rate",
        "wrong_unlabeled_rate",
        "consistency_viol",
    ]
    worst, rows = 0.0, []
    for t in LOAI:
        for me in [*OLD4, "oracle_pick"]:
            a, b = d.get(MAIN[t].id, me), d.get(MAIN[t].id, me, old=True)
            for k in keys:
                # Loại bỏ bản ghi lỗi: sai không nhãn = sai quá ε theo quy ước của Bảng 4.4.
                kb = "wrong_rate" if (me == "drop" and k == "wrong_unlabeled_rate") else k
                worst = max(worst, float(np.nanmax(np.abs(a[k].to_numpy() - b[kb].to_numpy()))))
            rows.append(
                {
                    "Dạng lỗi": TEN_LOI[t],
                    "Cách xử lý": PP[me],
                    "Độ cũ": num(a.stale.mean(), 2),
                    "Sai số TB": pct(a.err_mean.mean()),
                    "Sai quá ε": pct(a.wrong_rate.mean()),
                    "Can thiệp nhầm": pct(a.fi_rate.mean()),
                    "Sai không nhãn": pct(a.wrong_unlabeled_rate.mean()),
                    "Vi phạm nhất quán": pct(a.consistency_viol.mean()),
                }
            )
    return (
        f"Độ lệch lớn nhất giữa số tính lại và số đã lưu, trên mọi seed, cách xử lý và độ đo: {worst:.1e} (sai không "
        "nhãn của Loại bỏ bản ghi lỗi so với sai quá ε của nó, theo quy ước của Bảng 4.4: cách này không gắn nhãn). "
        "Bảng dưới là trung bình qua 30 seed, dùng để đối chiếu với Bảng 4.13 và 4.14.\n\n"
        + md(rows)
    )


def viec1a(d: Data) -> str:
    rows, T = [], Tests()
    for t in LOAI:
        cid = MAIN[t].id
        rg = d.get(cid, "rg")
        for me in OLD4:
            x = d.get(cid, me)
            r = {"Dạng lỗi": TEN_LOI[t], "Cách xử lý": PP[me]}
            for g in "abc":
                r[f"({g}): số cặp"] = f"{x[f'n_{g}'].sum() / x.n_pairs.sum():.1%}".replace(".", ",")
                r[f"({g}): sai số TB"] = ci(x[f"err_{g}"], "err")
                r[f"({g}): can thiệp nhầm"] = ci(x[f"fi_{g}"], "fi")
                if me != "rg":
                    T.add(f"err_{g}", rg, x, loai=t, other=me, g=g)
            rows.append(r)
    tests = T.finish()
    trows = []
    for t in LOAI:
        for me in ("warn", "wap", "drop"):
            r = {"Dạng lỗi": TEN_LOI[t], "ReadGuard trừ": PP[me]}
            for g in "abc":
                x = next(z for z in tests if z["loai"] == t and z["other"] == me and z["g"] == g)
                r[f"Hiệu sai số TB, nhóm ({g}), điểm %"] = diff_str(x)
            trows.append(r)
    return (
        md(rows)
        + "\n*Hiệu theo cặp seed (ReadGuard − cách khác), điểm phần trăm, KTC 95% bootstrap, p Wilcoxon "
        f"hiệu chỉnh Holm trên {len(tests)} kiểm định của bảng này:*\n\n" + md(trows)
    )


def viec1b(d: Data) -> str:
    rows, T = [], Tests()
    for t in LOAI:
        cid = MAIN[t].id
        rg = d.get(cid, "rg")
        for me in OLD4:
            x = d.get(cid, me)
            rows.append(
                {
                    "Dạng lỗi": TEN_LOI[t],
                    "Cách xử lý": PP[me],
                    "Hiển thị lệch quá 1%": ci(x.wrong_rate, "wrong"),
                    "Để lọt (TB theo seed)": ci(x.leak, "leak"),
                    "Để lọt (gộp)": pooled(x, "n_leak", "n_cur_wrong"),
                    "Để lọt không nhãn (gộp)": pooled(x, "n_leak_unl", "n_cur_wrong"),
                }
            )
            if me != "rg":
                T.add("wrong_rate", rg, x, loai=t, other=me)
                T.add("leak", rg, x, loai=t, other=me)
    tests = T.finish()
    trows = [
        {
            "Dạng lỗi": TEN_LOI[r["loai"]],
            "ReadGuard trừ": PP[r["other"]],
            "Độ đo": {"wrong_rate": "Hiển thị lệch quá 1%", "leak": "Để lọt"}[r["key"]],
            "Hiệu, điểm % [KTC 95%] (p Holm)": diff_str(r),
        }
        for r in tests
    ]
    return md(rows) + f"\n*Hiệu theo cặp seed, Holm trên {len(tests)} kiểm định:*\n\n" + md(trows)


def viec1c(d: Data) -> str:
    rows, T = [], Tests()
    for t in LOAI:
        cid = MAIN[t].id
        rg = d.get(cid, "rg")
        for me in OLD4:
            x = d.get(cid, me)
            r = {"Dạng lỗi": TEN_LOI[t], "Cách xử lý": PP[me]}
            for th in THRS:
                r[f"Ngưỡng số đúng {pct(th, 1)}"] = ci(x[f"fi_{th:g}"], "fi")
                if me in ("wap", "drop"):
                    T.add(f"fi_{th:g}", rg, x, loai=t, other=me, th=th)
            rows.append(r)
    tests = T.finish()
    trows = []
    for t in LOAI:
        for me in ("wap", "drop"):
            r = {"Dạng lỗi": TEN_LOI[t], "ReadGuard trừ": PP[me]}
            for th in THRS:
                x = next(z for z in tests if z["loai"] == t and z["other"] == me and z["th"] == th)
                r[f"Ngưỡng {pct(th, 1)}"] = diff_str(x)
            trows.append(r)
    return (
        md(rows)
        + f"\n*Hiệu can thiệp nhầm theo cặp seed, điểm %, Holm trên {len(tests)} kiểm định:*\n\n"
        + md(trows)
    )


def viec1d(d: Data) -> str:
    rows, T = [], Tests()
    keys = ["err_mean", "fi_rate", "consistency_viol"]
    for t in LOAI:
        cid = MAIN[t].id
        rg = d.get(cid, "rg")
        for me in ("rg", "drop", "drop_lin", "rg_bodong"):
            x = d.get(cid, me)
            rows.append(
                {
                    "Dạng lỗi": TEN_LOI[t],
                    "Cách xử lý": PP[me],
                    "Độ cũ": num(x.stale.mean(), 2),
                    "Sai số TB": ci(x.err_mean, "err"),
                    "Sai quá ε": pct(x.wrong_rate.mean()),
                    "Sai không nhãn": pct(x.wrong_unlabeled_rate.mean()),
                    "Can thiệp nhầm": ci(x.fi_rate, "fi"),
                    "Vi phạm nhất quán": ci(x.consistency_viol, "cons"),
                }
            )
            if me in ("drop_lin", "rg_bodong"):
                for k in keys:
                    T.add(k, x, rg, loai=t, other=me)
    tests = T.finish()
    trows = []
    for t in LOAI:
        for me in ("drop_lin", "rg_bodong"):
            r = {"Dạng lỗi": TEN_LOI[t], "Cách xử lý trừ ReadGuard": PP[me]}
            for k, name in zip(
                keys, ["Sai số TB", "Can thiệp nhầm", "Vi phạm nhất quán"], strict=True
            ):
                x = next(z for z in tests if z["loai"] == t and z["other"] == me and z["key"] == k)
                r[name] = diff_str(x)
            trows.append(r)
    return (
        md(rows)
        + f"\n*Hiệu theo cặp seed (cách mới − ReadGuard), điểm %, Holm trên {len(tests)} kiểm định:*\n\n"
        + md(trows)
    )


def viec2(d: Data) -> tuple[str, list[dict]]:
    from bo_sung import DETECTORS

    rows, T, raw = [], Tests(), []
    for t in ("new_value", "unit"):
        for r_, p_ in DETECTORS:
            rule = replace(MAIN[t], recall=r_, precision=p_)
            self_ = replace(rule, residual="self")
            wap, rg, rg_rule = d.get(self_.id, "wap"), d.get(self_.id, "rg"), d.get(rule.id, "rg")
            a = T.add("err_mean", rg, wap, loai=t, det=(r_, p_), cmp="wap")
            b = T.add("err_mean", rg, rg_rule, loai=t, det=(r_, p_), cmp="rule")
            raw.append((t, (r_, p_), wap, rg, rg_rule, a, b))
    T.finish()
    for t, (r_, p_), wap, rg, rg_rule, a, b in raw:
        name = (
            "Biết đáp án"
            if (r_, p_) == (1.0, 1.0)
            else (f"Precision {num(p_, 2)}" if p_ < 1 else f"Recall {num(r_, 2)}")
        )
        rows.append(
            {
                "Dạng lỗi": TEN_LOI[t],
                "Bộ phát hiện": name,
                "Sai quá ε: NLT": pct(wap.wrong_rate.mean()),
                "Sai quá ε: RG": pct(rg.wrong_rate.mean()),
                "Sai không nhãn: RG": pct(rg.wrong_unlabeled_rate.mean()),
                "Cặp ở CLEAN": pct(rg.clean_rate.mean(), 2),
                "Sai số TB: RG": pct(rg.err_mean.mean(), 2),
                "Sai số: RG − NLT, điểm %": diff_str(a),
                "Vi phạm PASS (gộp)": pooled(rg, "n_pass_viol", "n_pass"),
                "Cặp CLEAN lệch quá 1% (gộp)": pooled(rg, "n_clean_wrong", "n_clean"),
                "Đối chiếu, phần dư bằng luật SQL: RG sai quá ε / cặp CLEAN / sai số TB": (
                    f"{pct(rg_rule.wrong_rate.mean())} / {pct(rg_rule.clean_rate.mean(), 2)} / "
                    f"{pct(rg_rule.err_mean.mean(), 2)}"
                ),
                "Sai số RG: tự kiểm − luật SQL, điểm %": diff_str(b),
            }
        )
    return md(rows), raw


def _batches(res: Path, cid: str) -> pd.DataFrame:
    return pd.concat(
        [pd.read_parquet(res / "runs" / cid / f"seed={s}.batches.parquet") for s in SEEDS],
        ignore_index=True,
    )


def mo_ta_loi(res: Path, cid: str) -> dict:
    """Số sự kiện sửa bị ghi lỗi mỗi lần chạy, số dòng nghi lỗi lớn nhất trong bảng hiện tại."""
    b = _batches(res, cid)
    one = b.groupby("seed").first()
    fu = [json.loads(x)["fault_updates"] for x in one.gen_counts]
    return {
        "sua_loi": float(np.mean(fu)),
        "nghi_max": float(b.groupby("seed").n_suspect_cur.max().mean()),
        "lan_rong": int(b.widespread.sum()),
    }


def bang_413(d: Data, cid: str, methods: list[str]) -> tuple[str, list[dict]]:
    rows, T = [], Tests()
    keys = [
        "stale",
        "err_mean",
        "wrong_rate",
        "fi_rate",
        "wrong_unlabeled_rate",
        "consistency_viol",
    ]
    rg = d.get(cid, "rg")
    for me in methods:
        x = d.get(cid, me)
        rows.append(
            {
                "Cách xử lý": PP[me],
                "Độ cũ (lô)": ci(x.stale, "stale"),
                "Sai số TB": ci(x.err_mean, "err"),
                "Sai quá ε": pct(x.wrong_rate.mean()),
                "Can thiệp nhầm": pct(x.fi_rate.mean()),
                "Sai không nhãn": pct(x.wrong_unlabeled_rate.mean()),
                "Vi phạm nhất quán": pct(x.consistency_viol.mean()),
                "CLEAN / PIN / PASS": f"{pct(x.clean_rate.mean())} / {pct(x.pin_rate.mean())} / {pct(x.pass_rate.mean())}",
            }
        )
        if me in ("warn", "wap", "drop"):
            for k in keys[:4]:
                T.add(k, rg, x, other=me)
    tests = T.finish()
    trows = []
    for me in ("warn", "wap", "drop"):
        r = {"ReadGuard trừ": PP[me]}
        for k, name in zip(
            keys[:4],
            ["Độ cũ (lô)", "Sai số TB, điểm %", "Sai quá ε, điểm %", "Can thiệp nhầm, điểm %"],
            strict=True,
        ):
            r[name] = diff_str(next(z for z in tests if z["other"] == me and z["key"] == k))
        trows.append(r)
    return md(rows) + f"\n*Hiệu theo cặp seed, Holm trên {len(tests)} kiểm định:*\n\n" + md(
        trows
    ), rows


def viec3(d: Data) -> str:
    from bo_sung import viec3_configs

    sc = viec3_configs()[0]
    t_new, _ = bang_413(d, sc.id, [*OLD4, "oracle_pick"])
    t_old, _ = bang_413(d, MAIN["null"].id, [*OLD4, "oracle_pick"])
    a, b = mo_ta_loi(OUT, sc.id), mo_ta_loi(MAIN_RES, MAIN["null"].id)
    mo_ta = md(
        [
            {
                "Kịch bản": name,
                "Sự kiện sửa bị ghi NULL mỗi lần chạy (TB)": num(x["sua_loi"], 1),
                "Dòng nghi lỗi lớn nhất trong bảng (TB theo seed)": num(x["nghi_max"], 0),
                "Lô có lỗi lan rộng": x["lan_rong"],
            }
            for name, x in (
                ("NULL ngẫu nhiên (thí nghiệm chính)", b),
                ("NULL có hệ thống (chiết khấu 0,00)", a),
            )
        ]
    )
    return (
        mo_ta
        + "\n**NULL có hệ thống** (cấu hình `"
        + sc.id
        + "`):\n\n"
        + t_new
        + "\n**Đối chiếu: NULL ngẫu nhiên** (thí nghiệm chính, tính lại từ Parquet, trùng Bảng 4.13):\n\n"
        + t_old
    )


def viec4(d: Data) -> str:
    rows, T = [], Tests()
    keys = ["err_mean", "fi_rate", "wrong_rate", "consistency_viol"]
    for t in ("new_value", "unit"):
        cid = MAIN[t].id
        rg, cell = d.get(cid, "rg"), d.get(cid, "rg_cell")
        for me, x in (("rg", rg), ("rg_cell", cell)):
            rows.append(
                {
                    "Dạng lỗi": TEN_LOI[t],
                    "Cách xử lý": PP[me],
                    "Độ cũ": num(x.stale.mean(), 2),
                    "Sai số TB": ci(x.err_mean, "err"),
                    "Sai quá ε": pct(x.wrong_rate.mean()),
                    "Can thiệp nhầm": ci(x.fi_rate, "fi"),
                    "Vi phạm nhất quán": pct(x.consistency_viol.mean()),
                    "Cặp ở CLEAN": pct(x.clean_rate.mean(), 2),
                    "Cặp CLEAN lệch quá 1% (gộp)": pooled(x, "n_clean_wrong", "n_clean"),
                }
            )
        for k in keys:
            T.add(k, cell, rg, loai=t)
    tests = T.finish()
    trows = []
    for t in ("new_value", "unit"):
        r = {"Dạng lỗi": TEN_LOI[t]}
        for k, name in zip(
            keys, ["Sai số TB", "Can thiệp nhầm", "Sai quá ε", "Vi phạm nhất quán"], strict=True
        ):
            r[name] = diff_str(next(z for z in tests if z["loai"] == t and z["key"] == k))
        trows.append(r)
    return (
        md(rows)
        + f"\n*Hiệu theo cặp seed (CLEAN theo cột − ReadGuard), điểm %, Holm trên {len(tests)} kiểm định:*\n\n"
        + md(trows)
    )


def viec5(d: Data) -> str:
    rep = pd.read_parquet(OUT / "viec5_theo_bao_cao.parquet")
    rep = rep[rep.method == "drop"]
    piv = rep.groupby(["report_id", "config"]).dev.mean().unstack()
    a, b = MAIN["new_value"].id, RAND.id
    piv["tang"] = piv[b] - piv[a]
    n_rep = rep.report_id.nunique()
    piv["dong_gop"] = (
        piv["tang"] / n_rep
    )  # phần đóng góp vào hiệu sai số TB (mọi báo cáo cùng số cặp)
    top = piv.sort_values("tang", ascending=False).head(10)
    tong = d.get(b, "drop").err_mean.mean() - d.get(a, "drop").err_mean.mean()
    rows = [
        {
            "Báo cáo": f"`{i}`",
            "Sai số TB: X thay R": pct(r[a], 2),
            "Sai số TB: mã ngẫu nhiên": pct(r[b], 2),
            "Đóng góp vào mức tăng (điểm %)": num(100 * r["dong_gop"], 3),
        }
        for i, r in top.iterrows()
    ]
    ma, mb = mo_ta_loi(MAIN_RES, a), mo_ta_loi(MAIN_RES, b)
    g = rep[rep.config == b].groupby("grp").dev.mean()
    return (
        f"Sai số TB của Loại bỏ bản ghi lỗi: {pct(d.get(a, 'drop').err_mean.mean(), 2)} (X thay R) và "
        f"{pct(d.get(b, 'drop').err_mean.mean(), 2)} (mã ngẫu nhiên), tăng {num(100 * tong, 2)} điểm. "
        f"Mười báo cáo đóng góp nhiều nhất chiếm {num(100 * top.dong_gop.sum(), 2)} điểm của mức tăng đó.\n\n"
        + md(rows)
        + f"\nSố dòng nghi lỗi lớn nhất trong bảng hiện tại (TB theo seed): {num(ma['nghi_max'], 0)} (X thay R) và "
        f"{num(mb['nghi_max'], 0)} (mã ngẫu nhiên). Sự kiện sửa bị ghi lỗi mỗi lần chạy: {num(ma['sua_loi'], 1)} và "
        f"{num(mb['sua_loi'], 1)}. Sai số TB của Loại bỏ theo nhóm ở cấu hình mã ngẫu nhiên: "
        + ", ".join(f"({k}) {pct(v, 2)}" for k, v in g.items())
        + ".\n"
    )


# Câu đọc kết quả, viết SAU khi đã có số; mọi số trích từ các bảng phía trên của BO_SUNG.md.
NHAN_XET: dict[str, str] = {
    "Kiểm tra": "Độ đo tính lại từ Parquet trùng tuyệt đối với số đã lưu của Bảng 4.13 và 4.14, nên các phân tích "
    "dưới đây đọc đúng dữ liệu của thí nghiệm chính.",
    "Việc 1a": "Nhóm (a) không có sai số ở mọi cách, trừ Loại bỏ bản ghi lỗi (0,7% ở đổi đơn vị, 1,2% ở gia tăng "
    "NULL): bỏ dòng làm lệch cả báo cáo không đọc cột lỗi. Lợi thế về sai số của ReadGuard nằm gần hết ở nhóm (c) "
    "của giá trị mới và đổi đơn vị (2,6% và 1,8%, so với 18,1% và 35,1% của Cảnh báo). Ở nhóm (c) của gia tăng NULL, "
    "ReadGuard bằng Ngắt lan truyền (10,5%) và kém Cảnh báo (3,9%). Can thiệp nhầm của ReadGuard chỉ khác 0 ở nhóm "
    "(b) của gia tăng NULL (7,6%).",
    "Việc 1b": "Tỷ lệ để lọt của ReadGuard, Ngắt lan truyền và Loại bỏ bản ghi lỗi bằng 0 ở cả ba dạng lỗi: không cặp "
    "nào có số hiện tại lệch quá 1% mà vẫn được hiển thị. Với ReadGuard đây là hệ quả của thiết kế: PASS chỉ cho khi "
    "mọi giả thuyết lệch không quá τ = 1%, còn nhóm (a) không bao giờ lệch. Cảnh báo để lọt 100% theo định nghĩa, "
    "nhưng có nhãn.",
    "Việc 1c": "Kết luận về can thiệp nhầm không phụ thuộc ngưỡng: ở 0,5%, 1% và 2%, ReadGuard vẫn thấp hơn Ngắt lan "
    "truyền 2,8–5,5 điểm và Loại bỏ bản ghi lỗi 34–40 điểm (mọi hiệu có ý nghĩa sau Holm). Ở ngưỡng 2%, can thiệp "
    "nhầm của ReadGuard tăng nhẹ (0,4% ở giá trị mới) vì vài cặp có số hiện tại lệch 1–2% bị ReadGuard xử lý.",
    "Việc 1d": "Loại bỏ bản ghi + lineage cho sai số và vi phạm nhất quán như ReadGuard ở giá trị mới và đổi đơn vị "
    "(hiệu sai số không có ý nghĩa), nhưng can thiệp nhầm cao hơn 3,0–5,2 điểm và mọi số sai không có nhãn. Ở gia "
    "tăng NULL, nó có sai số thấp hơn ReadGuard 0,99 điểm (0,4% so với 1,4%), đổi lại can thiệp nhầm cao hơn 5,5 "
    "điểm và 5,1% cặp sai không nhãn. ReadGuard bỏ dòng trùng ReadGuard ở giá trị mới và gia tăng NULL, khác không "
    "đáng kể ở đổi đơn vị: với bộ phát hiện biết đáp án, khung nhìn loại dòng và hoàn tác theo sự kiện cho gần như "
    "cùng kết quả (khớp Bảng 4.18). So với hai cách ghép này, phần riêng của ReadGuard là PASS (ít can thiệp nhầm) "
    "và nhãn, không phải cách dựng khung nhìn.",
    "Việc 2": "Khi phần dư do chính bộ phát hiện bỏ sót kiểm, CLEAN vẫn được chọn ở 4,7–13,1% số cặp (luật SQL: "
    "0–0,13%) và 95–98% số cặp CLEAN đó lệch quá 1%. ReadGuard khi đó kém Ngắt lan truyền rõ rệt: sai số cao hơn "
    "1,2–1,3 điểm ở giá trị mới và 5,9–6,4 điểm ở đổi đơn vị; sai quá ε 5,3–5,4% (giá trị mới) và 12,5–13,1% (đổi "
    "đơn vị), so với 4,4% và 7,3%. Các số sai này vẫn mang nhãn CLEAN (sai không nhãn 0%), nhưng nhãn nói đã gỡ lỗi "
    "trong khi lỗi còn đó. Với bộ phát hiện biết đáp án hoặc chỉ báo nhầm (precision 0,75), kết quả trùng bản dùng "
    "luật SQL ở mọi seed. Vậy điều kiện phần dư bằng 0 chỉ bảo vệ được khi phần dư do một luật độc lập với bộ phát "
    "hiện kiểm.",
    "Việc 3": "Với NULL có hệ thống, lỗi gần như không làm lệch báo cáo: sai số của Cảnh báo chỉ 0,1%. ReadGuard vẫn "
    "giữ số cũ như ở NULL ngẫu nhiên (độ cũ 0,24 lô, sai số 1,4%), nên kém Cảnh báo ở mọi độ đo chính: sai số cao "
    "hơn 1,33 điểm, sai quá ε cao hơn 2,22 điểm (5,1% so với 2,9%), can thiệp nhầm 4,2% so với 0. ReadGuard chỉ hơn "
    "Ngắt lan truyền rất ít về sai số (0,02 điểm) và hơn rõ về can thiệp nhầm (5,6 điểm). Với lỗi NULL, ReadGuard "
    "không phân biệt được lỗi làm lệch nhiều hay ít, vì bộ phát hiện chỉ cho mức `approx` và CLEAN bị khóa.",
    "Việc 4": "CLEAN theo cột trùng ReadGuard ở đổi đơn vị. Ở giá trị mới, sai số cao hơn 0,02 điểm và sai quá ε cao "
    "hơn 0,15 điểm (có ý nghĩa nhưng nhỏ); tỷ lệ cặp CLEAN lệch quá 1% là 81,0% so với 78,3%, vì giữ cờ trả hàng cũ "
    "cùng trạng thái F mới tạo dòng không có ở nguồn (như Bảng 4.18). Điểm đáng chú ý: vi phạm nhất quán giảm từ "
    "12,3% về 0, vì khung nhìn theo cột không bỏ dòng nào nên báo cáo ở CLEAN đếm cùng tập dòng với báo cáo ở FULL.",
    "Việc 5": 'Cấu hình "mã ngẫu nhiên" không thay X bằng một mã khác, mà cho X thay một mã thật bất kỳ trong '
    "{A, N, R} (trọng số bằng nhau). Mọi dòng hàng mới đều mang N, nên trong cửa sổ lỗi khoảng 30% dòng mới bị ghi "
    "thành X; ở thí nghiệm chính chỉ sự kiện trả hàng về R bị lỗi. Dòng nghi lỗi vì vậy tăng gần 10 lần (1214 so với "
    "129). Loại bỏ bản ghi lỗi bỏ các dòng này khỏi mọi báo cáo, kể cả báo cáo không đọc cờ trả hàng, nên các báo "
    "cáo trên dữ liệu mới (`recent_*`, phần lớn thuộc nhóm (a)) lệch khoảng 4–4,6%; mười báo cáo này đóng góp 0,94 "
    "trong 0,98 điểm tăng. ReadGuard không bị ảnh hưởng vì báo cáo nhóm (a) đi qua lọc lineage. Câu ở mục 4.5.2 "
    '("dùng mã ngẫu nhiên thay cho X") nên sửa thành "X thay cho một mã thật bất kỳ, kể cả mã N của dòng mới".',
}


def build() -> None:
    d = Data()
    meta = json.loads((MAIN_RES / "meta.json").read_text())
    head = subprocess.run(
        ["git", "log", "-1", "--format=%h %ad", "--date=iso"],
        capture_output=True,
        text=True,
        cwd=EXP,
    ).stdout.strip()
    dirty = subprocess.run(
        ["git", "status", "--porcelain", "--", "rgx", "bo_sung.py", "bo_sung_bao_cao.py"],
        capture_output=True,
        text=True,
        cwd=EXP,
    ).stdout.strip()
    log = (OUT / "chay.log").read_text(encoding="utf-8") if (OUT / "chay.log").exists() else ""
    tinh_s = json.loads((OUT / "tinh.json").read_text())
    from bo_sung import viec2_configs, viec3_configs

    t2, _ = viec2(d)
    parts = [
        "# Phân tích bổ sung ngoài kế hoạch",
        "",
        "> **Phân tích bổ sung ngoài kế hoạch.** Không thuộc kế hoạch đã khóa (`PLAN.md`), không thay số nào của "
        "báo cáo chính; kết quả cũ, kế hoạch và hành vi mặc định của `decide_core` giữ nguyên. Sinh tự động bằng "
        "`python experiments/bo_sung.py bao_cao`.",
        "",
        "## 0. Cách chạy",
        "",
        "| Mục | Giá trị |",
        "|---|---|",
        f"| Thí nghiệm chính (Việc 1, 4, 5 đọc lại) | `experiments/results/runs/`, commit `{meta['commit']}`, "
        f"chạy từ {meta['started']}, SF {num(meta['sf'], 1)}, seed 0–29 |",
        f"| Mã của phân tích bổ sung | commit `{head}`"
        + (" (có thay đổi chưa commit)" if dirty else "")
        + " |",
        "| Mô phỏng mới (Việc 2, 3) | "
        + ", ".join(f"`{c.id}`" for c in viec2_configs() + viec3_configs())
        + "; seed 0–29; `experiments/results_bosung/runs/` |",
        f"| Máy | {platform.processor() or platform.machine()}, Python {platform.python_version()}, "
        "3 tiến trình song song, DuckDB 2 luồng mỗi tiến trình |",
        f"| Tính độ đo và bảng | {num(tinh_s['giay'] / 60, 1)} phút cho {tinh_s['files']} file Parquet |",
        "",
        "Diễn biến: lần chạy đầu (14:36) dừng ở 112/330 lần để giải phóng CPU, chạy tiếp lúc 15:35 (bỏ qua lần đã "
        'có). Sau khi xem kết quả đầu, định nghĩa phần dư "theo chính bộ phát hiện" được sửa (Việc 2) và 60 lần '
        "chạy của hai cấu hình precision 0,75 được chạy lại lúc 16:02. Tổng thời gian mô phỏng khoảng 46 phút.",
        "",
        "Nhật ký mô phỏng (`results_bosung/chay.log`):",
        "",
        "```",
        log.strip(),
        "```",
        "",
        "Lệnh:",
        "",
        "```bash",
        ".venv-cg/bin/python experiments/bo_sung.py chay --jobs 3   # Việc 2, 3: 330 lần mô phỏng",
        ".venv-cg/bin/python experiments/bo_sung.py bao_cao         # tính lại từ Parquet, dựng file này",
        "```",
        "",
        '**Định nghĩa dùng chung.** ε = 1%. Một cặp là (báo cáo, lô) trong cửa sổ đánh giá. "Lệch quá 1%": độ lệch '
        'giữa số hiển thị và đáp án lớn hơn ε (cùng hàm độ lệch của báo cáo chính). "Hiển thị số hiện tại": chế độ '
        "full, pass hoặc warn. Can thiệp: chế độ clean, pin, hold (Ngắt lan truyền) hoặc drop (Loại bỏ bản ghi lỗi). "
        "Thống kê như Bảng 4.13: trung bình qua 30 seed, KTC 95% bootstrap theo seed (10 000 lần lặp); hiệu theo "
        "cặp seed, p của kiểm định dấu hạng Wilcoxon chính xác, hiệu chỉnh Holm trong từng bảng kiểm định. "
        '"Gộp": tổng tử số trên tổng mẫu số qua 30 seed.',
        "",
        "## Kiểm tra: tính lại Bảng 4.13 từ Parquet",
        "",
        kiem_tra(d),
        "## Việc 1a. Sai số và can thiệp nhầm theo nhóm báo cáo",
        "",
        "Nhóm (mục 4.5.1, tính tự động cho từng cấu hình và seed): (a) không đọc cột lỗi; (b) có đọc, nhưng số trên "
        'dữ liệu lỗi lệch đáp án không quá 1% ở mọi lô; (c) còn lại. "Số cặp": tỷ lệ cặp của nhóm. Can thiệp nhầm '
        "của một nhóm = số cặp bị can thiệp mà số hiện tại đúng / số cặp có số hiện tại đúng, trong nhóm đó.",
        "",
        viec1a(d),
        "## Việc 1b. Hiển thị lệch quá 1% và tỷ lệ để lọt",
        "",
        '"Để lọt": trong các cặp mà số hiện tại lệch đáp án quá 1%, tỷ lệ cặp cách xử lý vẫn hiển thị số hiện tại '
        '(full, pass hoặc warn). "Không nhãn": chỉ tính chế độ full. TB theo seed bỏ seed không có cặp nào số hiện '
        "tại lệch quá 1%.",
        "",
        viec1b(d),
        '## Việc 1c. Can thiệp nhầm theo ngưỡng "số đúng"',
        "",
        "Số hiện tại được coi là đúng khi lệch đáp án không quá ngưỡng (0,5%, 1% như báo cáo chính, 2%). Can thiệp "
        "nhầm = cặp bị can thiệp trong số cặp có số hiện tại đúng.",
        "",
        viec1c(d),
        "## Việc 1d. Hai cách xử lý dựng từ kết quả đã lưu",
        "",
        "- **Loại bỏ bản ghi + lineage:** báo cáo nhóm (a) hiển thị số hiện tại, báo cáo khác hiển thị số của Loại bỏ "
        "bản ghi lỗi.\n- **ReadGuard bỏ dòng:** ở các cặp ReadGuard chọn CLEAN, thay bằng số của Loại bỏ bản ghi lỗi "
        "(chế độ drop); cặp khác giữ số của ReadGuard.",
        "",
        viec1d(d),
        "## Việc 2. Bộ phát hiện kém, phần dư tính bằng chính bộ phát hiện",
        "",
        "Như Bảng 4.17 (giá trị mới và đổi đơn vị; precision 0,75; recall 0,9 / 0,75 / 0,5; thêm dòng biết đáp án). "
        "Khác duy nhất: phần dư của khung nhìn sạch không kiểm bằng luật SQL mà bằng chính bộ phát hiện "
        "(`residual = self`, `rgx/record.py::SelfResidualOracle`): số dòng của khung nhìn vẫn mang giá trị mà một sự "
        "kiện được bộ phát hiện đánh dấu đã ghi. Bộ phát hiện không biết sự kiện nó bỏ sót, và khung nhìn sạch đã gỡ "
        "mọi sự kiện nó đánh dấu, nên phần dư này gần như luôn bằng 0. Đóng sự cố vẫn dùng luật SQL. **Sửa sau lần "
        "chạy đầu:** bản đầu đếm cả dòng của sự kiện bị báo nhầm mà không đổi cột giám sát (giá trị trùng giá trị "
        "sạch), làm CLEAN gần như không được chọn ở precision 0,75 (0,6% và 0%); bản cuối chỉ đếm dòng có giá trị "
        "khác giá trị sạch gần nhất. Với precision 1, mọi sự kiện được đánh dấu đều là lỗi thật và đổi giá trị, nên "
        "hai bản trùng nhau (đã kiểm lại 3 seed mỗi cấu hình recall 0,9). NLT: Ngắt lan "
        "truyền. Cột đối chiếu lấy từ lần chạy gốc của Bảng 4.17 (cùng seed, phần dư bằng luật SQL). Holm trên "
        "20 kiểm định của bảng.",
        "",
        t2,
        "## Việc 3. Gia tăng NULL có hệ thống",
        "",
        "Trong cửa sổ lỗi, **mọi** thao tác đủ điều kiện (dòng mới, sự kiện trả hàng, đổi giá) có chiết khấu thật "
        "đúng bằng 0,00 bị ghi thành NULL; thao tác có chiết khấu khác 0 không bị lỗi. Thí nghiệm chính rút NULL "
        "ngẫu nhiên với xác suất p = 30% bất kể giá trị. Các thiết lập khác giữ nguyên (cùng seed, cùng luồng dữ "
        "liệu sạch; Generator chèn lỗi vẫn rút đủ số như thí nghiệm chính để phần còn lại của dữ liệu trùng). "
        "Chiết khấu sinh đều trong {0,00; 0,01; …; 0,10}, nên khoảng 1/11 số thao tác bị lỗi, ít hơn 30% của thí "
        "nghiệm chính, nhưng tất cả đều là giá trị 0.",
        "",
        viec3(d),
        "## Việc 4. ReadGuard với CLEAN theo cột",
        "",
        'Biến thể đã có trong thí nghiệm chính, bật bằng tùy chọn `clean_view="cell"` của `decide_core` (phương '
        "pháp `rg_cell`, khung nhìn `v_cell` trong `rgx/record.py::cell_select`): sự kiện sửa bị nghi vẫn được áp ở "
        "các cột không bị nghi, cột bị nghi giữ giá trị sạch gần nhất; dòng mới bị nghi giữ dòng, cột bị nghi để "
        "NULL. Phần dư kiểm trên chính `v_cell`. Số dưới đây đọc lại từ Parquet của thí nghiệm chính (seed 0–29), "
        "không chạy lại.",
        "",
        viec4(d),
        "## Việc 5. Vì sao sai số của Loại bỏ bản ghi lỗi tăng khi dùng mã ngẫu nhiên",
        "",
        viec5(d),
    ]
    if NHAN_XET:
        parts += ["## Đọc kết quả (viết sau khi có số)", ""] + [
            f"- **{k}.** {v}" for k, v in NHAN_XET.items()
        ]
    (EXP / "BO_SUNG.md").write_text("\n".join(parts) + "\n", encoding="utf-8")
