"""Dựng mọi bảng của báo cáo từ `results/` (Bước 7, 9). Không mô phỏng gì: chỉ đọc `metrics_seed.parquet`,
`runs/*` và `cost/*.json`. Ghi `results/tables/<tên>.csv` (số đầy đủ) và `<tên>.md` (đã định dạng kiểu Việt Nam);
kết luận giả thuyết tính theo đúng quy tắc PLAN.md mục 5, không chỉnh tay.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from rgx import metrics, plan, stats
from rgx.scenario import MAIN, RAND, TEN_LOI, draw


def doc_csv(path):
    """Đọc CSV, không coi chuỗi "null" (tên dạng lỗi NULL) là ô trống."""
    return pd.read_csv(path, keep_default_na=False, na_values=["", "nan", "NaN"])


LOAI = ["new_value", "unit", "null"]
PP = {
    "warn": "Cảnh báo",
    "drop": "Loại bỏ bản ghi lỗi",
    "wap": "Ngắt lan truyền",
    "rg": "ReadGuard",
    "oracle_pick": "Oracle chọn chế độ",
    "rg_noclean": "ReadGuard-noCLEAN",
    "rg_nopass": "ReadGuard-noPASS",
    "rg_nofull": "ReadGuard-noFULL",
    "rg_t0": "ReadGuard τ = 0",
    "rg_t005": "ReadGuard τ = 0,5%",
    "rg_t02": "ReadGuard τ = 2%",
    "rg_t05": "ReadGuard τ = 5%",
    "rg_cell": "CLEAN hoàn tác theo ô",
    "rg_droprow": "CLEAN loại dòng",
}
MAIN_METHODS = ["warn", "drop", "wap", "rg", "oracle_pick"]
ABLATION = ["rg", "rg_noclean", "rg_nopass", "rg_nofull"]
TAU_METHODS = [("rg_t0", 0.0), ("rg_t005", 0.005), ("rg", 0.01), ("rg_t02", 0.02), ("rg_t05", 0.05)]
# (mã, giả thuyết, độ đo, phương pháp A, phương pháp B, hướng của A − B)
CONFIRM = [
    ("H1", "Độ cũ: RG thấp hơn Ngắt lan truyền", "stale", "rg", "wap", -1),
    ("H2", "Tỷ lệ sai > ε: RG thấp hơn Ngắt lan truyền", "wrong_rate", "rg", "wap", -1),
    ("H4", "Sai số TB: RG thấp hơn Cảnh báo", "err_mean", "rg", "warn", -1),
    ("H5", "Can thiệp nhầm: RG thấp hơn Loại bỏ bản ghi lỗi", "fi_rate", "rg", "drop", -1),
    ("H6", "Can thiệp nhầm: RG thấp hơn Ngắt lan truyền", "fi_rate", "rg", "wap", -1),
    ("H7", "Vi phạm nhất quán: RG thấp hơn Ngắt lan truyền", "consistency_viol", "rg", "wap", -1),
    ("H8", "Độ cũ: noCLEAN cao hơn RG", "stale", "rg_noclean", "rg", 1),
    ("H9", "Can thiệp nhầm: noPASS cao hơn RG", "fi_rate", "rg_nopass", "rg", 1),
    ("H10", "Can thiệp nhầm: noFULL cao hơn RG", "fi_rate", "rg_nofull", "rg", 1),
]
H3_MARGIN = 0.005


def num(x, nd=3) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "k.a.d."  # không áp dụng: tập tính rỗng
    return f"{x:.{nd}f}".replace(".", ",")


def pct(x, nd=1) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "k.a.d."
    return f"{100 * x:.{nd}f}".replace(".", ",") + "%"


# độ đo -> (tên cột, hàm định dạng)
FMT = {
    "stale": ("Độ cũ (lô)", lambda x: num(x, 2)),
    "held_rate": ("Giữ số cũ", pct),
    "err_mean": ("Sai số TB", pct),
    "err_p95": ("Sai số p95", pct),
    "err_unc_p95": ("Sai số p95 không cắt", lambda x: num(x, 3)),
    "wrong_rate": ("Sai > ε", pct),
    "wrong_unlabeled_rate": ("Sai > ε không nhãn", pct),
    "fi_rate": ("Can thiệp nhầm", pct),
    "fi_a": ("CTN nhóm (a)", pct),
    "fi_b": ("CTN nhóm (b)", pct),
    "fi_c": ("CTN nhóm (c)", pct),
    "consistency_viol": ("Vi phạm nhất quán", pct),
    "pass_rate": ("Tỷ lệ PASS", pct),
    "clean_rate": ("Tỷ lệ CLEAN", pct),
    "pin_rate": ("Tỷ lệ PIN", pct),
    "pass_viol": ("Vi phạm PASS", pct),
    "cov_pass": ("Độ phủ khoảng (PASS)", pct),
    "cov_all": ("Độ phủ khoảng (PASS+CLEAN)", pct),
    "proc_ms": ("Xử lý ước lượng (ms/cặp)", lambda x: num(x, 1)),
}


def cell(values, key: str, ci: bool = True) -> str:
    m, lo, hi = stats.mean_ci(values)
    f = FMT[key][1]
    if np.isnan(m):
        return "k.a.d."
    return f"{f(m)} [{f(lo)}; {f(hi)}]" if ci else f(m)


def md_table(rows: list[dict]) -> str:
    if not rows:
        return "*(không có dữ liệu)*\n"
    cols = list(rows[0])
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join(str(r.get(c, "")) for c in cols) + " |" for r in rows]
    return "\n".join(out) + "\n"


class Ctx:
    def __init__(self, results: Path, sf: float, seeds: list[int]) -> None:
        self.results, self.sf, self.seeds = Path(results), sf, seeds
        self.m = pd.read_parquet(self.results / "metrics_seed.parquet")
        self.out = self.results / "tables"
        self.out.mkdir(exist_ok=True)

    def cid(self, sc) -> str:
        return replace(sc, sf=self.sf).id

    def get(self, sc, method: str) -> pd.DataFrame:
        x = self.m[(self.m.config == self.cid(sc)) & (self.m.method == method)]
        x = x[x.seed.isin(self.seeds)].sort_values("seed")
        assert len(x) == len(self.seeds), (self.cid(sc), method, len(x))
        return x

    def save(self, name: str, raw: list[dict], shown: list[dict]) -> None:
        pd.DataFrame(raw).to_csv(self.out / f"{name}.csv", index=False)
        (self.out / f"{name}.md").write_text(md_table(shown), encoding="utf-8")

    def summary(self, name: str, scens: list[tuple[dict, object]], methods, keys, pooled=False):
        """Bảng "trung bình [KTC 95%]" cho mỗi (kịch bản, phương pháp)."""
        raw, shown = [], []
        for tags, sc in scens:
            for me in methods:
                x = self.get(sc, me)
                r = {**tags, "method": me}
                s = {
                    **{k: v for k, v in tags.items() if not k.startswith("_")},
                    "Phương pháp": PP[me],
                }
                for k in keys:
                    r[k], r[k + "_lo"], r[k + "_hi"] = stats.mean_ci(x[k])
                    s[FMT[k][0]] = cell(x[k], k)
                if pooled:
                    for a, b, n_a, n_b in (
                        ("pass_viol_pooled", "Vi phạm PASS (gộp)", "n_pass_viol", "n_pass"),
                        ("cov_pass_pooled", "Độ phủ PASS (gộp)", "n_cov_pass", "n_range_pass"),
                        ("cov_all_pooled", "Độ phủ PASS+CLEAN (gộp)", "n_cov_all", "n_range_all"),
                    ):
                        den = x[n_b].sum()
                        r[a] = x[n_a].sum() / den if den else np.nan
                        r[a + "_den"] = int(den)
                        s[b] = (
                            f"{pct(r[a], 2)} ({int(x[n_a].sum())}/{int(den)})" if den else "k.a.d."
                        )
                raw.append(r)
                shown.append(s)
        self.save(name, raw, shown)
        return raw


E1_KEYS = ["stale", "held_rate", "err_mean", "err_p95", "wrong_rate", "wrong_unlabeled_rate"]
E1_KEYS2 = ["fi_rate", "fi_a", "fi_b", "fi_c", "consistency_viol"]


def _loai_tags(loai: str) -> dict:
    return {"Dạng lỗi": TEN_LOI[loai], "_loai": loai}


def e1(c: Ctx) -> None:
    sc = [(_loai_tags(t), MAIN[t]) for t in LOAI]
    c.summary("E1_chinh_a", sc, MAIN_METHODS, E1_KEYS)
    c.summary("E1_chinh_b", sc, MAIN_METHODS, E1_KEYS2)
    c.summary(
        "E1_pass_khoang",
        sc,
        MAIN_METHODS[3:4],
        ["pass_rate", "clean_rate", "pin_rate"],
        pooled=True,
    )
    c.summary(
        "E1_ma_ngau_nhien",
        [(_loai_tags("new_value_rand"), RAND)],
        MAIN_METHODS,
        E1_KEYS + ["fi_rate", "consistency_viol"],
    )
    c.summary("E1_khong_cat", sc, MAIN_METHODS, ["err_unc_p95"])
    # theo nhóm báo cáo + phân bố nhãn
    raw, shown, dist_raw, dist = [], [], [], []
    for t in [*LOAI, "new_value_rand"]:
        s = RAND if t == "new_value_rand" else MAIN[t]
        for me in MAIN_METHODS:
            x = c.get(s, me)
            for g in "abc":
                r = {"loai": t, "method": me, "nhom": g}
                d = {"Dạng lỗi": TEN_LOI[t], "Phương pháp": PP[me], "Nhóm": f"({g})"}
                for k, label, f in (
                    ("stale", "Độ cũ (lô)", lambda v: num(v, 2)),
                    ("wrong", "Sai > ε", pct),
                    ("err", "Sai số TB", pct),
                    ("fi", "Can thiệp nhầm", pct),
                ):
                    r[k], r[k + "_lo"], r[k + "_hi"] = stats.mean_ci(x[f"{k}_{g}"])
                    d[label] = f(r[k])
                raw.append(r)
                shown.append(d)
        x = c.get(s, "rg")
        counts = {g: (x[f"n_{g}"] / x.n_pairs * 44) for g in "abc"}
        dist_raw.append(
            {
                "loai": t,
                **{g: counts[g].mean() for g in "abc"},
                **{f"{g}_min": counts[g].min() for g in "abc"},
                **{f"{g}_max": counts[g].max() for g in "abc"},
            }
        )
        dist.append(
            {
                "Dạng lỗi": TEN_LOI[t],
                **{
                    f"Nhóm ({g}): TB [nhỏ nhất; lớn nhất]": f"{num(counts[g].mean(), 1)} [{counts[g].min():.0f}; {counts[g].max():.0f}]"
                    for g in "abc"
                },
            }
        )
    c.save("E1_theo_nhom", raw, shown)
    c.save("E1_phan_bo_nhan", dist_raw, dist)
    label_per_report(c)


def label_per_report(c: Ctx) -> None:
    """Nhãn tự động của từng báo cáo: số seed rơi vào mỗi nhóm."""
    frames = []
    for t in [*LOAI, "new_value_rand"]:
        cid = c.cid(RAND if t == "new_value_rand" else MAIN[t])
        g = metrics.load_pairs(
            c.results, cid, c.seeds, columns=["method", "report_id", "grp", "seed"]
        )
        g = g[g.method == "rg"].drop_duplicates(["seed", "report_id"])
        x = (
            g.groupby(["report_id", "grp"])
            .size()
            .unstack(fill_value=0)
            .reindex(columns=list("abc"), fill_value=0)
        )
        x["loai"] = t
        frames.append(x.reset_index())
    pd.concat(frames).to_csv(c.out / "E1_nhan_tung_bao_cao.csv", index=False)


def confirm(c: Ctx) -> None:
    rows = []
    for t in LOAI:
        for code, text, key, a, b, sign in CONFIRM:
            xa, xb = c.get(MAIN[t], a), c.get(MAIN[t], b)
            diff = xa[key].to_numpy() - xb[key].to_numpy()
            m, lo, hi = stats.mean_ci(diff)
            rows.append(
                {
                    "ma": code,
                    "gia_thuyet": text,
                    "loai": t,
                    "do_do": key,
                    "huong": sign,
                    "A": a,
                    "B": b,
                    "A_tb": np.nanmean(xa[key]),
                    "B_tb": np.nanmean(xb[key]),
                    "hieu": m,
                    "lo": lo,
                    "hi": hi,
                    "n_seed": int((~np.isnan(diff)).sum()),
                    "bang_nhau_moi_seed": bool(np.nanmax(np.abs(diff)) < 1e-12),
                    "p": stats.wilcoxon_exact(diff),
                }
            )
    for r, p in zip(rows, stats.holm([r["p"] for r in rows]), strict=True):
        r["p_holm"] = p
        ci_for = r["lo"] > 0 if r["huong"] > 0 else r["hi"] < 0
        ci_against = r["hi"] < 0 if r["huong"] > 0 else r["lo"] > 0
        if r["bang_nhau_moi_seed"]:
            r["ket_luan"] = "không kết luận được (bằng nhau ở mọi seed)"
        elif ci_for and p < 0.05:
            r["ket_luan"] = "xác nhận"
        elif ci_against and p < 0.05:
            r["ket_luan"] = "bác bỏ"
        else:
            r["ket_luan"] = "không kết luận được"
    for t in LOAI:
        xa, xb = c.get(MAIN[t], "rg"), c.get(MAIN[t], "wap")
        diff = xa.wrong_unlabeled_rate.to_numpy() - xb.wrong_unlabeled_rate.to_numpy()
        m, lo, hi = stats.mean_ci(diff)
        verdict = (
            "xác nhận" if hi <= H3_MARGIN else "bác bỏ" if lo > H3_MARGIN else "không kết luận được"
        )
        rows.append(
            {
                "ma": "H3",
                "gia_thuyet": "Sai không nhãn: RG không cao hơn Ngắt lan truyền quá 0,5 điểm",
                "loai": t,
                "do_do": "wrong_unlabeled_rate",
                "A": "rg",
                "B": "wap",
                "A_tb": xa.wrong_unlabeled_rate.mean(),
                "B_tb": xb.wrong_unlabeled_rate.mean(),
                "hieu": m,
                "lo": lo,
                "hi": hi,
                "n_seed": len(diff),
                "p": np.nan,
                "p_holm": np.nan,
                "ket_luan": verdict,
            }
        )
    rows.sort(key=lambda r: (int(r["ma"][1:]), LOAI.index(r["loai"])))
    shown = []
    for r in rows:
        f = FMT[r["do_do"]][1]
        if r["do_do"] == "stale":
            d = f"{num(r['hieu'], 2)} [{num(r['lo'], 2)}; {num(r['hi'], 2)}]"
        else:
            d = f"{pct(r['hieu'], 2)} [{pct(r['lo'], 2)}; {pct(r['hi'], 2)}]"
        shown.append(
            {
                "Mã": r["ma"],
                "Giả thuyết": r["gia_thuyet"],
                "Dạng lỗi": TEN_LOI[r["loai"]],
                "A": f(r["A_tb"]),
                "B": f(r["B_tb"]),
                "Hiệu A − B [KTC 95%]": d,
                "p (Holm)": "—"
                if np.isnan(r["p_holm"])
                else ("< 0,001" if r["p_holm"] < 0.001 else num(r["p_holm"], 3)),
                "Kết luận": r["ket_luan"],
            }
        )
    c.save("kiem_dinh_H1_H10", rows, shown)


def paired(c: Ctx) -> None:
    """Hiệu theo cặp seed của RG (và Oracle chọn chế độ) so với từng phương pháp, mọi độ đo chính (mô tả)."""
    keys = [
        "stale",
        "err_mean",
        "wrong_rate",
        "wrong_unlabeled_rate",
        "fi_rate",
        "consistency_viol",
    ]
    raw, shown = [], []
    for t in LOAI:
        base = c.get(MAIN[t], "rg")
        for other in ["warn", "drop", "wap", "oracle_pick"]:
            x = c.get(MAIN[t], other)
            r, s = {"loai": t, "B": other}, {"Dạng lỗi": TEN_LOI[t], "RG trừ": PP[other]}
            for k in keys:
                d = base[k].to_numpy() - x[k].to_numpy()
                r[k], r[k + "_lo"], r[k + "_hi"] = stats.mean_ci(d)
                f = (lambda v: num(v, 2)) if k == "stale" else (lambda v: pct(v, 2))
                s[FMT[k][0]] = f"{f(r[k])} [{f(r[k + '_lo'])}; {f(r[k + '_hi'])}]"
            raw.append(r)
            shown.append(s)
    c.save("E1_hieu_cap", raw, shown)


def e2(c: Ctx) -> None:
    sc = [(_loai_tags(t), MAIN[t]) for t in LOAI]
    c.summary(
        "E2_ablation_a", sc, ABLATION, ["stale", "held_rate", "err_mean", "wrong_rate", "fi_rate"]
    )
    c.summary(
        "E2_ablation_b",
        sc,
        ABLATION,
        ["consistency_viol", "pass_rate", "clean_rate", "pin_rate", "proc_ms"],
        pooled=True,
    )


def e3(c: Ctx) -> None:
    raw, shown = [], []
    for t in LOAI:
        for me, tau in TAU_METHODS:
            raw += c.summary(
                "_tmp",
                [({"Dạng lỗi": TEN_LOI[t], "_loai": t, "τ": pct(tau), "_tau": tau}, MAIN[t])],
                [me],
                ["pass_rate", "stale", "err_mean", "wrong_rate", "fi_rate"],
                pooled=True,
            )
            shown.append((c.out / "_tmp.md").read_text(encoding="utf-8").splitlines())
        for me in ("warn", "wap", "oracle_pick"):
            x = c.get(MAIN[t], me)
            raw.append(
                {
                    "_loai": t,
                    "method": me,
                    "_tau": np.nan,
                    **{k: x[k].mean() for k in ("stale", "err_mean", "wrong_rate")},
                }
            )
    pd.DataFrame(raw).to_csv(c.out / "E3_tau.csv", index=False)
    (c.out / "E3_tau.md").write_text(
        "\n".join(shown[0][:2] + [s[2] for s in shown]) + "\n", encoding="utf-8"
    )
    (c.out / "_tmp.md").unlink()
    (c.out / "_tmp.csv").unlink()


def e5(c: Ctx) -> None:
    raw, shown = [], []
    for t in ("unit", "new_value"):
        variants = [
            replace(MAIN[t], recall=r, precision=p) for r in plan.RECALLS for p in plan.PRECISIONS
        ]
        variants += [replace(MAIN[t], detector=d) for d in ("rules", "gx")]
        for sc in variants:
            xs = {me: c.get(sc, me) for me in ("warn", "drop", "wap", "rg")}
            name = {"rules": "bộ luật", "gx": "Great Expectations"}.get(
                sc.detector, f"oracle, recall {num(sc.recall, 2)}, precision {num(sc.precision, 2)}"
            )
            r = {"loai": t, "detector": sc.detector, "recall": sc.recall, "precision": sc.precision}
            s = {"Dạng lỗi": TEN_LOI[t], "Bộ phát hiện": name}
            d = xs["rg"].err_mean.to_numpy() - xs["wap"].err_mean.to_numpy()
            r["diff"], r["diff_lo"], r["diff_hi"] = stats.mean_ci(d)
            s["Sai số TB: RG − NLT"] = (
                f"{pct(r['diff'], 2)} [{pct(r['diff_lo'], 2)}; {pct(r['diff_hi'], 2)}]"
            )
            for me, x in xs.items():
                for k in ("err_mean", "wrong_rate", "wrong_unlabeled_rate", "stale"):
                    r[f"{me}_{k}"] = x[k].mean()
            for me in ("warn", "drop", "wap", "rg"):
                s[f"{PP[me]}: sai > ε / không nhãn"] = (
                    f"{pct(r[me + '_wrong_rate'])} / {pct(r[me + '_wrong_unlabeled_rate'])}"
                )
            r["rg_pass_viol"] = xs["rg"].n_pass_viol.sum() / max(1, xs["rg"].n_pass.sum())
            r["rg_n_pass"] = int(xs["rg"].n_pass.sum())
            s["RG: độ cũ"] = num(r["rg_stale"], 2)
            s["RG: vi phạm PASS"] = pct(r["rg_pass_viol"], 2) if r["rg_n_pass"] else "k.a.d."
            raw.append(r)
            shown.append(s)
    c.save("E5_bo_phat_hien", raw, shown)


def _variants(c: Ctx, sc) -> pd.DataFrame:
    d = c.results / "runs" / c.cid(sc)
    return pd.concat(
        [pd.read_parquet(d / f"seed={s}.variants.parquet") for s in c.seeds], ignore_index=True
    )


def e6(c: Ctx) -> None:
    raw, shown, raw2, shown2 = [], [], [], []
    names = {
        "full": "Không làm gì",
        "revert_event": "Theo sự kiện",
        "drop": "Loại dòng",
        "cell": "Theo ô",
    }
    for sc in plan.e6():
        v = _variants(c, sc)
        tag = {"loai": sc.loai, "k": sc.k if sc.loai == "unit" else np.nan, "q": sc.q}
        lead = {
            "Dạng lỗi": TEN_LOI[sc.loai],
            "k": f"{sc.k:g}" if sc.loai == "unit" else "—",
            "q": num(sc.q, 1),
        }
        per = v.groupby("seed")[[f"dev_{n}" for n in names]].mean()
        r, s = dict(tag), dict(lead)
        for n, label in names.items():
            r[f"err_{n}"], r[f"err_{n}_lo"], r[f"err_{n}_hi"] = stats.mean_ci(per[f"dev_{n}"])
            s[f"{label}: δ TB"] = pct(r[f"err_{n}"], 3)
        d = per.dev_cell - per.dev_revert_event
        r["cell_minus_event"], r["cme_lo"], r["cme_hi"] = stats.mean_ci(d)
        s["Theo ô − theo sự kiện [KTC 95%]"] = (
            f"{pct(r['cell_minus_event'], 3)} [{pct(r['cme_lo'], 3)}; {pct(r['cme_hi'], 3)}]"
        )
        raw.append(r)
        shown.append(s)
        r2, s2 = {**tag, "n_pairs": len(v)}, {**lead, "Số cặp bị ảnh hưởng": len(v)}
        for n in ("revert_event", "drop", "cell"):
            worse = v[f"unc_{n}"] > v.unc_full + 1e-9
            bad = worse & metrics.gt(v[f"dev_{n}"], 0.01) & ~metrics.gt(v.dev_full, 0.01)
            r2[f"worse_{n}"], r2[f"harm_{n}"] = worse.mean(), bad.mean()
            r2[f"wrong_{n}"] = metrics.gt(v[f"dev_{n}"], 0.01).mean()
            s2[f"{names[n]}: sai hơn / từ đúng thành sai"] = (
                f"{pct(worse.mean())} / {pct(bad.mean())}"
            )
        r2["wrong_full"] = metrics.gt(v.dev_full, 0.01).mean()
        raw2.append(r2)
        shown2.append(s2)
    c.save("E6_bien_the_clean", raw, shown)
    c.save("E6_te_hon_khong_lam_gi", raw2, shown2)
    sc = [
        (
            {
                "Dạng lỗi": TEN_LOI[s.loai],
                "k": f"{s.k:g}" if s.loai == "unit" else "—",
                "q": num(s.q, 1),
                "_loai": s.loai,
                "_k": s.k,
                "_q": s.q,
            },
            s,
        )
        for s in plan.e6()
    ]
    c.summary(
        "E6_trong_readguard",
        sc,
        ["warn", "rg", "rg_cell", "rg_droprow"],
        ["err_mean", "wrong_rate", "clean_rate", "pin_rate", "stale"],
    )


def e7(c: Ctx) -> None:
    if "E7" not in plan.EXPERIMENTS:
        return
    raw, shown = [], []
    for sc in plan.e7():
        xs = {me: c.get(sc, me) for me in ("warn", "drop", "wap", "rg")}
        r = {"loai": sc.loai, "fix_mode": sc.fix_mode, "D": sc.d, "W": sc.w}
        s = {
            "Dạng lỗi": TEN_LOI[sc.loai],
            "Nguồn sửa": "cả dữ liệu cũ" if sc.fix_mode == "backfill" else "chỉ dữ liệu mới",
            "D": sc.d,
            "W": sc.w,
        }
        d = xs["wap"].stale.to_numpy() - xs["rg"].stale.to_numpy()
        r["stale_gap"], r["stale_gap_lo"], r["stale_gap_hi"] = stats.mean_ci(d)
        for me, x in xs.items():
            for k in ("stale", "err_mean", "wrong_rate"):
                r[f"{me}_{k}"] = x[k].mean()
        s["Độ cũ NLT / RG"] = f"{num(r['wap_stale'], 2)} / {num(r['rg_stale'], 2)}"
        s["Sai số TB: CB / Loại bỏ / NLT / RG"] = " / ".join(
            pct(r[f"{me}_err_mean"], 2) for me in ("warn", "drop", "wap", "rg")
        )
        s["Sai > ε: CB / Loại bỏ / NLT / RG"] = " / ".join(
            pct(r[f"{me}_wrong_rate"]) for me in ("warn", "drop", "wap", "rg")
        )
        raw.append(r)
        shown.append(s)
    c.save("E7_thoi_gian", raw, shown)


def e8(c: Ctx) -> None:
    raw, shown = [], []
    for sc in plan.e8():
        d = c.results / "runs" / c.cid(sc)
        bl = pd.concat([pd.read_parquet(d / f"seed={s}.batches.parquet") for s in c.seeds])
        xs = {me: c.get(sc, me) for me in ("warn", "drop", "wap", "rg")}
        r = {
            "loai": sc.loai,
            "p": sc.p,
            "widespread_batches": int(bl.widespread.sum()),
            "open_batches": int((bl.n_incidents > 0).sum()),
            "max_suspect_share": float((bl.n_suspect_cur / bl.n_rows).max()),
            "n_c": float((xs["rg"].n_c / xs["rg"].n_pairs * 44).mean()),
        }
        s = {
            "Dạng lỗi": TEN_LOI[sc.loai],
            "p": pct(sc.p, 0),
            "Lô có sự cố bị cờ lan rộng": f"{r['widespread_batches']}/{r['open_batches']}",
            "Tỷ lệ dòng nghi lỗi lớn nhất trên bảng": pct(r["max_suspect_share"], 2),
            "Số báo cáo nhóm (c), TB": num(r["n_c"], 1),
        }
        for me, x in xs.items():
            for k in ("err_mean", "wrong_rate", "stale", "fi_rate"):
                r[f"{me}_{k}"] = x[k].mean()
        s["Sai > ε: CB / Loại bỏ / NLT / RG"] = " / ".join(
            pct(r[f"{me}_wrong_rate"]) for me in ("warn", "drop", "wap", "rg")
        )
        s["Sai số TB: CB / Loại bỏ / NLT / RG"] = " / ".join(
            pct(r[f"{me}_err_mean"], 2) for me in ("warn", "drop", "wap", "rg")
        )
        s["RG: độ cũ"] = num(r["rg_stale"], 2)
        raw.append(r)
        shown.append(s)
    c.save("E8_ti_le_loi", raw, shown)


def e10(c: Ctx) -> None:
    raw = []
    cols = ["method", "report_id", "batch", "shown", "seed"]
    for t in LOAI:
        g = metrics.load_pairs(c.results, c.cid(MAIN[t]), c.seeds, columns=cols)
        for me in MAIN_METHODS:
            per = []
            for seed, x in g[g.method == me].groupby("seed"):
                cons = metrics.consistency(x)
                per.append({"seed": seed, **cons.groupby("cluster").violated.mean().to_dict()})
            per = pd.DataFrame(per)
            for cl in metrics.clusters():
                m, lo, hi = stats.mean_ci(per[cl])
                raw.append({"loai": t, "method": me, "cluster": cl, "rate": m, "lo": lo, "hi": hi})
    names = {
        "sales": "Doanh thu đơn mới",
        "returns": "Trả hàng gần đây",
        "pricing": "Chiết khấu đơn mới",
    }
    shown = []
    df = pd.DataFrame(raw)
    for (t, me), x in df.groupby(["loai", "method"], sort=False):
        s = {"Dạng lỗi": TEN_LOI[t], "Phương pháp": PP[me]}
        for r in x.itertuples():
            s[names[r.cluster]] = f"{pct(r.rate)} [{pct(r.lo)}; {pct(r.hi)}]"
        shown.append(s)
    c.save("E10_nhat_quan", raw, shown)


def e4(c: Ctx) -> None:
    files = sorted((c.results / "cost").glob("*.json"))
    if not files:
        return
    recs = [json.loads(f.read_text()) for f in files]
    raw, shown = [], []
    for sf, n in sorted({(r["sf"], r["n_reports"]) for r in recs}):
        rs = [r for r in recs if (r["sf"], r["n_reports"]) == (sf, n)]
        bs = [b for r in rs for b in r["batches"]]
        step1 = np.array([b["step1_s"] for b in bs])
        step2 = np.array([b["step2_s"] for b in bs])
        base = np.array([b["base_s"] for b in bs])
        op = np.array([b["open"] > 0 for b in bs])
        per = np.concatenate([np.array(b["per_report_s"]) for b in bs if b["open"]])
        per_base = np.concatenate([np.array(b["base_per_report_s"]) for b in bs if b["open"]])
        rss = max(r["peak_rss_mb"] for r in rs)
        cur = np.mean([r["storage"]["dirty_cur_lineitem"]["bytes"] for r in rs])
        extra = np.mean(
            [
                sum(
                    r["storage"][t]["bytes"]
                    for t in ("dirty_lastclean_lineitem", "dirty_replay_lineitem", "suspect_events")
                )
                for r in rs
            ]
        )
        row = {
            "sf": sf,
            "n_reports": n,
            "seeds": len(rs),
            "n_batches_open": int(op.sum()),
            "n_batches_closed": int((~op).sum()),
            "step1_med": np.median(step1),
            "step1_p95": np.quantile(step1, 0.95),
            "step2_med": np.median(step2[op]),
            "step2_p95": np.quantile(step2[op], 0.95),
            "step2_closed_med": np.median(step2[~op]) if (~op).any() else np.nan,
            "base_med": np.median(base[op]),
            "ratio_med": np.median(step2[op] / base[op]),
            "per_report_med": np.median(per),
            "per_report_p95": np.quantile(per, 0.95),
            "per_base_med": np.median(per_base),
            "peak_rss_mb": rss,
            "cur_mb": cur / 1e6,
            "extra_mb": extra / 1e6,
            "threads": rs[0]["threads"],
        }
        raw.append(row)
        sec = lambda a, b: f"{num(a, 3)} / {num(b, 3)}"  # noqa: E731
        shown.append(
            {
                "SF": num(sf, 2 if sf < 0.1 else 1),
                "Số báo cáo": n,
                "Bước 1 (s): trung vị / p95": sec(row["step1_med"], row["step1_p95"]),
                "Bước 2 khi có sự cố (s): trung vị / p95": sec(row["step2_med"], row["step2_p95"]),
                "Bước 2 khi không có sự cố (s)": num(row["step2_closed_med"], 3),
                "Chạy báo cáo gốc (s)": num(row["base_med"], 3),
                "Bước 2 / báo cáo gốc": num(row["ratio_med"], 1) + " lần",
                "Bộ nhớ đỉnh (MB)": num(rss, 0),
                "Bảng trạng thái thêm / bảng hiện tại (MB)": f"{num(row['extra_mb'], 1)} / {num(row['cur_mb'], 1)}",
            }
        )
    c.save("E4_chi_phi", raw, shown)


def e9(c: Ctx) -> None:
    p = c.results / "tlc" / "cap_tlc.parquet"
    if not p.exists():
        return
    d = pd.read_parquet(p)
    d["cu"] = d.read_batch < d.batch
    d["can_thiep"] = d["mode"].isin(metrics.INTERVENE)
    d["sai"] = metrics.gt(d.dev, 0.01)
    d["che"] = d.can_thiep & d.sai
    d["sai_khong_nhan"] = d.sai & ~d.labeled
    per = d.groupby(["delay", "method", "mau"])[
        ["cu", "can_thiep", "che", "sai", "sai_khong_nhan"]
    ].sum()
    raw, shown = [], []
    cols = {
        "cu": "Cặp hiện số cũ",
        "can_thiep": "Cặp bị can thiệp",
        "che": "Cặp che thay đổi hợp lệ",
        "sai": "Cặp sai > ε",
        "sai_khong_nhan": "Cặp sai > ε không nhãn",
    }
    for delay in [0, 1, 2, 4, -1]:
        for me in ("warn", "drop", "wap", "rg"):
            x = per.loc[(delay, me)]
            r = {"delay": delay, "method": me, "runs": len(x)}
            s = {
                "Xác nhận sau (lô)": "không bao giờ" if delay < 0 else delay,
                "Phương pháp": PP[me],
            }
            for k, label in cols.items():
                r[k], r[k + "_lo"], r[k + "_hi"] = stats.mean_ci(x[k])
                r[k + "_min"], r[k + "_max"] = int(x[k].min()), int(x[k].max())
                s[label + " (TB [nhỏ nhất; lớn nhất])"] = (
                    f"{num(r[k], 1)} [{r[k + '_min']}; {r[k + '_max']}]"
                )
            raw.append(r)
            shown.append(s)
    c.save("E9_tlc", raw, shown)


def descriptive(c: Ctx) -> None:
    """Kết luận H11–H19 theo đúng điều kiện ghi trong PLAN.md mục 5."""
    out = []

    def add(code, text, ok, detail):
        out.append(
            {"Mã": code, "Giả thuyết": text, "Kết luận": "đúng" if ok else "sai", "Số liệu": detail}
        )

    e3df = doc_csv(c.out / "E3_tau.csv")
    mono, det = True, []
    for t in LOAI:
        x = e3df[(e3df._loai == t) & e3df._tau.notna()].sort_values("_tau")
        a = bool((np.diff(x.stale) <= 1e-12).all())
        b = bool((np.diff(x.err_mean) >= -1e-12).all())
        mono &= a and b
        det.append(
            f"{TEN_LOI[t]}: độ cũ {' → '.join(num(v, 3) for v in x.stale)}; "
            f"sai số {' → '.join(pct(v, 3) for v in x.err_mean)}"
        )
    add("H11", "τ tăng: độ cũ không tăng, sai số không giảm", mono, "; ".join(det))
    for code, text, col, test in (
        ("H12", "Vi phạm PASS ≤ 5% (τ = 1%)", "pass_viol_pooled", lambda v: v <= 0.05),
        ("H13", "Độ phủ khoảng ở PASS ≥ 95% (τ = 1%)", "cov_pass_pooled", lambda v: v >= 0.95),
    ):
        x = e3df[(e3df._tau == 0.01)].set_index("_loai")
        vals = {t: x.loc[t, col] for t in LOAI}
        add(
            code,
            text,
            all(test(v) for v in vals.values() if not np.isnan(v)),
            "; ".join(
                f"{TEN_LOI[t]}: {pct(v, 2)} (mẫu {int(x.loc[t, col + '_den'])})"
                for t, v in vals.items()
            ),
        )
    if (c.out / "E4_chi_phi.csv").exists():
        e4df = doc_csv(c.out / "E4_chi_phi.csv")
        ok, det = True, []
        for sf, x in e4df.groupby("sf"):
            v = x.set_index("n_reports").step2_med
            ratio = v[100] / v[10]
            ok &= ratio <= 12
            det.append(f"SF {num(sf, 2 if sf < 0.1 else 1)}: {num(ratio, 1)} lần")
        add("H14", "Bước 2 ở 100 báo cáo ≤ 12 lần ở 10 báo cáo", ok, "; ".join(det))
    e5df = doc_csv(c.out / "E5_bo_phat_hien.csv")
    x = e5df[(e5df.detector == "oracle") & (e5df.precision == 1.0)]
    ok, det = True, []
    for t in ("unit", "new_value"):
        v = x[x.loai == t].set_index("recall")["diff"]
        ok &= bool(v[1.0] < 0 < v[0.5])
        det.append(f"{TEN_LOI[t]}: recall 1 → {pct(v[1.0], 2)}, recall 0,5 → {pct(v[0.5], 2)}")
    add("H15", "RG − NLT (sai số) âm ở recall 1, dương ở recall 0,5", ok, "; ".join(det))
    e6df = doc_csv(c.out / "E6_bien_the_clean.csv")
    x = e6df[(e6df.loai == "unit") & (e6df.k == 1000)].set_index("q")
    ok = bool(
        (x.loc[[0.5, 1.0], "cell_minus_event"] < 0).all()
        and abs(x.loc[0.0, "cell_minus_event"]) < 1e-9
    )
    add(
        "H16",
        "q > 0: theo ô sai ít hơn theo sự kiện; q = 0: như nhau (đổi đơn vị, k = 1000)",
        ok,
        "; ".join(
            f"q = {num(q, 1)}: theo ô − theo sự kiện = {pct(r.cell_minus_event, 3)}"
            for q, r in x.iterrows()
        ),
    )
    w = doc_csv(c.out / "E6_te_hon_khong_lam_gi.csv")
    x = w[(w.loai == "unit") & (w.k == 2)]
    add(
        "H17",
        "k = 2: có cặp mà CLEAN sai hơn số hiện tại",
        bool((x.worse_revert_event > 0).any()),
        "; ".join(
            f"q = {num(r.q, 1)}: {pct(r.worse_revert_event)} cặp (từ đúng thành sai: "
            f"{pct(r.harm_revert_event)})"
            for r in x.itertuples()
        ),
    )
    if "E7" in plan.EXPERIMENTS:
        e7df = doc_csv(c.out / "E7_thoi_gian.csv")
        x = e7df[(e7df.loai == "unit") & (e7df.fix_mode == "backfill")]
        ok, det = True, []
        for d, y in x.groupby("D"):
            y = y.sort_values("W")
            ok &= bool((np.diff(y.stale_gap) > 0).all())
            det.append(f"D = {d}: " + " → ".join(num(v, 2) for v in y.stale_gap))
        add(
            "H18",
            "Chênh độ cũ NLT − RG tăng theo W (đổi đơn vị, sửa cả dữ liệu cũ)",
            ok,
            "; ".join(det),
        )
    else:
        out.append(
            {
                "Mã": "H18",
                "Giả thuyết": "Chênh độ cũ NLT − RG tăng theo W (E7)",
                "Kết luận": "không kiểm",
                "Số liệu": "E7 không chạy (CHANGES.md)",
            }
        )
    e8df = doc_csv(c.out / "E8_ti_le_loi.csv")
    add(
        "H19",
        "Cờ lan rộng không kích hoạt ở p nào",
        bool(e8df.widespread_batches.sum() == 0),
        f"số lô bị cờ: {int(e8df.widespread_batches.sum())}; tỷ lệ dòng nghi lỗi lớn nhất: "
        f"{pct(e8df.max_suspect_share.max(), 2)}",
    )
    c.save("kiem_dinh_H11_H19", out, out)


def oracle_gap(c: Ctx) -> None:
    """Cách chọn chế độ của RG so với cận trên: tỷ lệ cặp bị ảnh hưởng RG chọn số xa đáp án hơn, và chế độ nào."""
    cols = ["method", "report_id", "batch", "dev", "mode", "hit", "seed"]
    raw, shown = [], []
    for t in LOAI:
        g = metrics.load_pairs(c.results, c.cid(MAIN[t]), c.seeds, columns=cols)
        k = ["seed", "report_id", "batch"]
        a = g[(g.method == "rg") & g.hit].set_index(k)
        b = g[(g.method == "oracle_pick") & g.hit].set_index(k).loc[a.index]
        worse = a.dev > b.dev + 1e-9
        costly = metrics.gt(a.dev, 0.01) & ~metrics.gt(b.dev, 0.01)
        both = metrics.gt(a.dev, 0.01) & metrics.gt(b.dev, 0.01)
        by = (a[costly]["mode"] + " (cận trên chọn " + b[costly]["mode"] + ")").value_counts()
        raw.append(
            {
                "loai": t,
                "n_hit": len(a),
                "rg_worse": worse.mean(),
                "rg_wrong_oracle_ok": costly.mean(),
                "both_wrong": both.mean(),
                "rg_dev": a.dev.mean(),
                "oracle_dev": b.dev.mean(),
                "breakdown": json.dumps(by.to_dict(), ensure_ascii=False),
            }
        )
        shown.append(
            {
                "Dạng lỗi": TEN_LOI[t],
                "Cặp bị ảnh hưởng": len(a),
                "δ TB: RG / cận trên": f"{pct(a.dev.mean(), 2)} / {pct(b.dev.mean(), 2)}",
                "RG xa đáp án hơn": pct(worse.mean()),
                "RG sai > ε, cận trên đúng": pct(costly.mean(), 2),
                "Cả hai sai > ε": pct(both.mean()),
                "RG sai mà cận trên đúng, theo chế độ": "; ".join(
                    f"{i}: {v}" for i, v in by.items()
                )
                or "—",
            }
        )
    c.save("E1_khoang_cach_oracle", raw, shown)


def per_report(c: Ctx) -> None:
    """Từng báo cáo ở E1: tỷ lệ sai > ε của mỗi phương pháp (để tra mọi chỗ bất thường)."""
    cols = ["method", "report_id", "dev", "mode"]
    frames = []
    for t in LOAI:
        g = metrics.load_pairs(c.results, c.cid(MAIN[t]), c.seeds, columns=cols)
        g["wrong"] = metrics.gt(g.dev, 0.01)
        x = (
            g.groupby(["report_id", "method"])
            .agg(wrong=("wrong", "mean"), dev=("dev", "mean"))
            .reset_index()
        )
        modes = (
            g[g.method == "rg"]
            .groupby("report_id")["mode"]
            .agg(lambda s: json.dumps(s.value_counts().to_dict()))
        )
        x["rg_modes"] = x.report_id.map(modes)
        x["loai"] = t
        frames.append(x)
    pd.concat(frames).to_csv(c.out / "E1_tung_bao_cao.csv", index=False)


def seeds_table(c: Ctx) -> None:
    rows = [
        {"seed": s, **dict(zip(("S", "D", "W"), draw(MAIN["unit"], s), strict=True))}
        for s in c.seeds
    ]
    pd.DataFrame(rows).to_csv(c.out / "seed_S_D_W.csv", index=False)


def build(results: Path, sf: float, seeds: list[int]) -> None:
    c = Ctx(results, sf, seeds)
    for fn in (
        seeds_table,
        e1,
        confirm,
        paired,
        oracle_gap,
        per_report,
        e2,
        e3,
        e4,
        e5,
        e6,
        e7,
        e8,
        e9,
        e10,
        descriptive,
    ):
        fn(c)
        print("bảng:", fn.__name__, flush=True)
