"""Dựng bảng và kết luận giả thuyết của v3 CHỈ từ `results_v3/*.parquet` (quy tắc plan_v3.md mục 3).

Ghi `results_v3/tables/<tên>.csv` (số đầy đủ, tỉ lệ dạng thập phân) và `<tên>.md` (đã định dạng kiểu Việt Nam).
"""

from __future__ import annotations

import ast
import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
from rgx import stats
from rgx.scenario import TEN_LOI
from rgx.tables import md_table, num, pct

from rgx3 import methods3, scen3, tlc3

SEEDS = scen3.SEEDS
LAN = [
    ("Cảnh báo", False, "warn"),
    ("Loại bỏ bản ghi lỗi", False, "drop"),
    ("Ngắt lan truyền", False, "wap"),
    ("ReadGuard v2", False, "rg"),
    ("ReadGuard v2+B", False, "rg_b"),
    ("ReadGuard v3 (A+B)", True, "rg_b"),
]
BON = {
    "stale": ("Độ cũ (lô)", lambda x: num(x, 2)),
    "err_mean": ("Sai số TB", lambda x: pct(x, 2)),
    "fi_rate": ("Can thiệp nhầm", lambda x: pct(x, 2)),
    "wrong_unlabeled_rate": ("Sai không nhãn", lambda x: pct(x, 2)),
}
EXTRA = {
    "wrong_rate": ("Sai > ε", lambda x: pct(x, 2)),
    "clean_rate": ("Tỷ lệ CLEAN", lambda x: pct(x, 1)),
    "clean_wrong_all": ("Sai dưới nhãn CLEAN", lambda x: pct(x, 2)),
    "n_reflag": ("Sự kiện đánh dấu bổ sung (TB/seed)", lambda x: num(x, 1)),
    "warnauto_rate": ("Tỷ lệ WARN_AUTO", lambda x: pct(x, 2)),
}
FMT = BON | EXTRA
TEN_NHOM = {
    "sales": "Doanh thu đơn mới",
    "returns": "Trả hàng gần đây",
    "pricing": "Chiết khấu đơn mới",
}
H_NI_A2, H_NI_B2 = 0.005, 0.001


def cell(values, key: str) -> str:
    m, lo, hi = stats.mean_ci(values)
    f = FMT[key][1]
    return "k.a.d." if np.isnan(m) else f"{f(m)} [{f(lo)}; {f(hi)}]"


class Ctx:
    def __init__(self, results: Path) -> None:
        self.results = Path(results)
        self.m = pd.read_parquet(self.results / "metrics_seed.parquet")
        self.out = self.results / "tables"
        self.out.mkdir(exist_ok=True)

    def get(self, cid: str, method: str, scope: str = "all") -> pd.DataFrame:
        m = self.m
        x = m[(m.config == cid) & (m.method == method) & (m.scope == scope)].sort_values("seed")
        assert list(x.seed) == SEEDS, (cid, method, scope, len(x))
        return x

    def save(self, name: str, raw: list[dict], shown: list[dict]) -> None:
        pd.DataFrame(raw).to_csv(self.out / f"{name}.csv", index=False)
        (self.out / f"{name}.md").write_text(md_table(shown), encoding="utf-8")

    def rows(self, name: str, items: list[tuple[dict, str, str, str]], keys) -> None:
        """Mỗi mục: (nhãn cột đầu, mã cấu hình, phương pháp, phạm vi) → một dòng "TB [KTC 95%]"."""
        raw, shown = [], []
        for tags, cid, method, scope in items:
            x = self.get(cid, method, scope)
            r = tags | {"config": cid, "method": method, "scope": scope}
            s = dict(tags)
            for k in keys:
                r[k], r[k + "_lo"], r[k + "_hi"] = stats.mean_ci(x[k])
                s[FMT[k][0]] = cell(x[k], k)
            raw.append(r)
            shown.append(s)
        self.save(name, raw, shown)


def pair_diff(c: Ctx, cid_a, ma, cid_b, mb, key) -> tuple[float, float, float, float, np.ndarray]:
    d = c.get(cid_a, ma)[key].to_numpy() - c.get(cid_b, mb)[key].to_numpy()
    mean, lo, hi = stats.mean_ci(d)
    return mean, lo, hi, stats.wilcoxon_exact(d), d


def pp(x: float, nd: int = 3) -> str:
    return num(100 * x, nd)


def ten(sc) -> str:
    return TEN_LOI[sc.loai]


# ---- giả thuyết ------------------------------------------------------------------------------------------------
def hypotheses(c: Ctx) -> None:
    confirm = []
    for t in scen3.A_FAULTS:
        for level in (0.9, 0.75):
            off, on = scen3.both(replace(scen3.MAIN3[t], recall=level))
            confirm.append(
                (
                    "H-A1",
                    f"{ten(off)}, M1, phát hiện {level:.0%}: độ cũ v2+A − v2",
                    "stale",
                    on.id,
                    "rg",
                    off.id,
                    "rg",
                )
            )
    for sc in (scen3.MAIN3["null"], replace(scen3.MAIN3["unit"], k=2)):
        name = "Gia tăng NULL" if sc.loai == "null" else "Đổi đơn vị k = 2"
        confirm.append(
            ("H-B1", f"{name}: sai số TB v2+B − v2", "err_mean", sc.id, "rg_b", sc.id, "rg")
        )
    res = [pair_diff(c, a, ma, b, mb, key) for _, _, key, a, ma, b, mb in confirm]
    adj = stats.holm([r[3] for r in res])
    raw, shown = [], []
    for (code, desc, key, *_), (mean, lo, hi, p, d), ph in zip(confirm, res, adj, strict=True):
        if hi < 0 and ph < 0.05:
            verdict = "xác nhận"
        elif lo > 0 and ph < 0.05:
            verdict = "bác bỏ"
        elif np.all(np.abs(d) <= 1e-12):
            verdict = "không kết luận được (bằng nhau ở mọi seed)"
        else:
            verdict = "không kết luận được"
        raw.append(
            {
                "ma": code,
                "so_sanh": desc,
                "hieu": mean,
                "lo": lo,
                "hi": hi,
                "p": p,
                "p_holm": ph,
                "ket_luan": verdict,
            }
        )
        f = (lambda x: num(x, 3)) if key == "stale" else pp
        unit = "lô" if key == "stale" else "điểm %"
        shown.append(
            {
                "Mã": code,
                "So sánh": desc,
                "Hiệu [KTC 95%]": f"{f(mean)} [{f(lo)}; {f(hi)}] {unit}",
                "p": f"{p:.2g}".replace(".", ","),
                "p sau Holm": f"{ph:.2g}".replace(".", ","),
                "Kết luận": verdict,
            }
        )
    c.save("kiem_dinh_holm", raw, shown)

    ni = []
    for t in scen3.A_FAULTS:
        for level in scen3.LEVELS[1:]:
            off, on = scen3.both(replace(scen3.MAIN3[t], miss_m2=round(1 - level, 2)))
            ni.append(
                (
                    "H-A2",
                    f"{ten(off)}, M2, phát hiện {level:.0%}: Sai không nhãn v2+A − v2",
                    "wrong_unlabeled_rate",
                    on.id,
                    "rg",
                    off.id,
                    "rg",
                    H_NI_A2,
                )
            )
    for sc, name in (
        (scen3.MAIN3["unit"], "Đổi đơn vị k = 1000"),
        (scen3.MAIN3["new_value"], "Giá trị mới"),
    ):
        ni.append(
            (
                "H-B2",
                f"{name}: sai số TB v2+B − v2",
                "err_mean",
                sc.id,
                "rg_b",
                sc.id,
                "rg",
                H_NI_B2,
            )
        )
    raw, shown = [], []
    for code, desc, key, a, ma, b, mb, margin in ni:
        mean, lo, hi, p, d = pair_diff(c, a, ma, b, mb, key)
        verdict = (
            "xác nhận" if hi <= margin else ("bác bỏ" if lo > margin else "không kết luận được")
        )
        same = int(np.sum(np.abs(d) <= 1e-12))
        raw.append(
            {
                "ma": code,
                "so_sanh": desc,
                "hieu": mean,
                "lo": lo,
                "hi": hi,
                "bien": margin,
                "seed_bang_nhau": same,
                "ket_luan": verdict,
            }
        )
        shown.append(
            {
                "Mã": code,
                "So sánh": desc,
                "Hiệu [KTC 95%] (điểm %)": f"{pp(mean)} [{pp(lo)}; {pp(hi)}]",
                "Biên (điểm %)": pp(margin, 1),
                "Seed có hiệu = 0": f"{same}/{len(d)}",
                "Kết luận": verdict,
            }
        )
    c.save("kiem_dinh_khong_kem_hon", raw, shown)

    cum = pd.read_parquet(c.results / "cum.parquet")
    raw, shown = [], []
    for sc in scen3.MAIN3.values():
        x = c.get(sc.id, methods3.GROUP_METHOD)
        y = cum[(cum.config == sc.id) & (cum.method == methods3.GROUP_METHOD)]
        r = {
            "dang_loi": ten(sc),
            "seed_co_vi_pham": int((x.consistency_viol > 0).sum()),
            "cap_cum_lo_vi_pham": int(y.n_viol.sum()),
            "cap_cum_lo": int(y.n.sum()),
        }
        raw.append(r)
        shown.append(
            {
                "Dạng lỗi": r["dang_loi"],
                "Seed có vi phạm": f"{r['seed_co_vi_pham']}/{len(x)}",
                "(cụm, lô) vi phạm": f"{r['cap_cum_lo_vi_pham']}/{r['cap_cum_lo']}",
            }
        )
    c.save("kiem_dinh_H_C", raw, shown)


# ---- bảng A, B, C ----------------------------------------------------------------------------------------------
def table_a(c: Ctx) -> None:
    keys = [
        "stale",
        "err_mean",
        "wrong_unlabeled_rate",
        "clean_rate",
        "n_reflag",
        "wrong_rate",
        "clean_wrong_all",
    ]
    for model in ("M1", "M2"):
        items = []
        for t in scen3.A_FAULTS:
            for level in scen3.LEVELS:
                if model == "M1":
                    sc = replace(scen3.MAIN3[t], recall=level)
                else:
                    sc = replace(scen3.MAIN3[t], miss_m2=round(1 - level, 2))
                for name, x in zip(("v2", "v2+A"), scen3.both(sc), strict=True):
                    items.append(
                        (
                            {"Dạng lỗi": ten(sc), "Phát hiện": f"{level:.0%}", "Biến thể": name},
                            x.id,
                            "rg",
                            "all",
                        )
                    )
        c.rows(f"A_{model}", items, keys)
    # Mốc mô tả: các cách khác ở cùng mức phát hiện.
    items = []
    for t in scen3.A_FAULTS:
        for model in ("M1", "M2"):
            for level in scen3.LEVELS[1:]:
                sc = (
                    replace(scen3.MAIN3[t], recall=level)
                    if model == "M1"
                    else replace(scen3.MAIN3[t], miss_m2=round(1 - level, 2))
                )
                for name, flag, me in LAN:
                    x = replace(sc, reflag=flag)
                    items.append(
                        (
                            {
                                "Dạng lỗi": ten(sc),
                                "Mô hình": model,
                                "Phát hiện": f"{level:.0%}",
                                "Phương pháp": name,
                            },
                            x.id,
                            me,
                            "all",
                        )
                    )
    c.rows("A_phu_sau_cach", items, [*BON, "wrong_rate"])
    # M2: v2+A có trùng v2 ở mọi cặp không (đọc thẳng file cặp).
    raw = []
    cols = ["report_id", "batch", "mode", "read_batch", "shown"]
    for t in scen3.A_FAULTS:
        for level in scen3.LEVELS[1:]:
            off, on = scen3.both(replace(scen3.MAIN3[t], miss_m2=round(1 - level, 2)))
            n = diff = 0
            for s in SEEDS:
                frames = []
                for x in (off, on):
                    f = pd.read_parquet(
                        c.results / "runs" / x.id / f"seed={s}.pairs.parquet",
                        columns=["method", *cols],
                    )
                    frames.append(
                        f[f.method == "rg"]
                        .sort_values(["report_id", "batch"])[cols]
                        .reset_index(drop=True)
                    )
                n += len(frames[0])
                diff += int((frames[0] != frames[1]).any(axis=1).sum())
            info = c.get(off.id, "rg")
            raw.append(
                {
                    "Dạng lỗi": ten(off),
                    "Phát hiện": f"{level:.0%}",
                    "Cặp so": n,
                    "Cặp khác nhau": diff,
                    "Lỗi ngụy trang / lỗi mới chèn": f"{int(info.sneaky.sum())}/{int(info.new_faults.sum())}",
                }
            )
    c.save("A_M2_trung_nhau", raw, raw)


def table_b(c: Ctx) -> None:
    configs = [
        (scen3.MAIN3["new_value"], "Giá trị mới"),
        (scen3.MAIN3["unit"], "Đổi đơn vị k = 1000"),
        (scen3.MAIN3["null"], "Gia tăng NULL"),
        (replace(scen3.MAIN3["unit"], k=2), "Đổi đơn vị k = 2"),
    ]
    for table, variants in (
        ("B", [("ReadGuard v2", "rg"), ("ReadGuard v2+B", "rg_b")]),
        (
            "B_lambda",
            [
                ("v2 (không lùi)", "rg"),
                ("λ = 1", "rg_b_l1"),
                ("λ = 3", "rg_b"),
                ("λ = 10", "rg_b_l10"),
            ],
        ),
    ):
        raw, shown = [], []
        for sc, name in configs:
            for label, me in variants:
                x = c.get(sc.id, me)
                r = {"dang_loi": name, "bien_the": label}
                s = {"Dạng lỗi": name, "Biến thể": label}
                for k in [*BON, "wrong_rate", "warnauto_rate"]:
                    r[k], r[k + "_lo"], r[k + "_hi"] = stats.mean_ci(x[k])
                    s[FMT[k][0]] = cell(x[k], k)
                n, over = int(x.n_warnauto.sum()), int(x.n_warnauto_over.sum())
                r |= {"n_warnauto": n, "n_warnauto_over": over}
                s["WARN_AUTO có sai số thật > θ"] = f"{over}/{n}" + (
                    f" ({pct(over / n, 1)})" if n else ""
                )
                raw.append(r)
                shown.append(s)
        c.save(table, raw, shown)
    items = [
        ({"Dạng lỗi": name, "Phương pháp": label}, sc.id, me, "all")
        for sc, name in configs
        for label, flag, me in LAN[:3]
    ]
    c.rows("B_moc", items, [*BON, "wrong_rate"])
    raw, shown = [], []
    for sc, name in configs:
        r, s = {"dang_loi": name}, {"Dạng lỗi": name}
        for k in BON:
            mean, lo, hi, _, _ = pair_diff(c, sc.id, "rg_b", sc.id, "rg", k)
            r[k], r[k + "_lo"], r[k + "_hi"] = mean, lo, hi
            f = (lambda v: num(v, 3)) if k == "stale" else pp
            s[BON[k][0] + ("" if k == "stale" else " (điểm %)")] = f"{f(mean)} [{f(lo)}; {f(hi)}]"
        raw.append(r)
        shown.append(s)
    c.save("B_hieu", raw, shown)


def table_c(c: Ctx) -> None:
    cum = pd.read_parquet(c.results / "cum.parquet")
    mem = pd.read_parquet(c.results / "thanh_vien.parquet")
    groups = methods3.groups_of()
    cluster_group = {
        "sales": "doanh_thu_chiet_khau",
        "pricing": "doanh_thu_chiet_khau",
        "returns": "tra_hang",
    }
    keys = ["stale", "err_mean", "fi_rate"]
    raw, shown, mraw, mshown = [], [], [], []
    for sc in scen3.MAIN3.values():
        for cl, gname in cluster_group.items():
            for label, me in (("Quyết định riêng", "rg"), ("Theo nhóm", methods3.GROUP_METHOD)):
                v = cum[
                    (cum.config == sc.id) & (cum.method == me) & (cum.cluster == cl)
                ].sort_values("seed")
                assert len(v) == len(SEEDS)
                x = mem[
                    (mem.config == sc.id) & (mem.method == me) & mem.report_id.isin(groups[gname])
                ]
                per_seed = x.groupby("seed")[keys].mean()
                r = {"dang_loi": ten(sc), "cum": TEN_NHOM[cl], "nhom": gname, "cach": label}
                s = {"Dạng lỗi": ten(sc), "Cụm": TEN_NHOM[cl], "Cách": label}
                r["viol"], r["viol_lo"], r["viol_hi"] = stats.mean_ci(v.viol)
                s["Vi phạm nhất quán"] = (
                    f"{pct(r['viol'], 1)} [{pct(r['viol_lo'], 1)}; {pct(r['viol_hi'], 1)}]"
                )
                for k in keys:
                    r[k], r[k + "_lo"], r[k + "_hi"] = stats.mean_ci(per_seed[k])
                    s[FMT[k][0] + " (TB thành viên của nhóm)"] = cell(per_seed[k], k)
                raw.append(r)
                shown.append(s)
        for gname, members in groups.items():
            for rid in members:
                r = {"dang_loi": ten(sc), "nhom": gname, "bao_cao": rid}
                s = {"Dạng lỗi": ten(sc), "Nhóm": gname, "Báo cáo": rid}
                for k in keys:
                    for label, me in (("riêng", "rg"), ("nhóm", methods3.GROUP_METHOD)):
                        x = mem[(mem.config == sc.id) & (mem.method == me) & (mem.report_id == rid)]
                        r[f"{k}_{label}"] = float(x[k].mean())
                        s[f"{FMT[k][0]}: {label}"] = FMT[k][1](r[f"{k}_{label}"])
                mraw.append(r)
                mshown.append(s)
    c.save("C_theo_cum", raw, shown)
    c.save("C_thanh_vien", mraw, mshown)
    items = []
    for sc in scen3.MAIN3.values():
        for label, me in (("Quyết định riêng", "rg"), ("Theo nhóm", methods3.GROUP_METHOD)):
            items.append(({"Dạng lỗi": ten(sc), "Cách": label}, sc.id, me, "all"))
    c.rows("C_tong", items, [*BON, "wrong_rate"])


# ---- D ---------------------------------------------------------------------------------------------------------
def table_d(c: Ctx) -> None:
    for name, det in (("D", "oracle"), ("D_bo_luat", "rules")):
        items = []
        for k in scen3.D_K:
            for label, flag, me in LAN:
                sc = replace(scen3.MAIN3["unit"], k=k, detector=det, reflag=flag)
                items.append(({"k": k, "Phương pháp": label}, sc.id, me, "all"))
        c.rows(name, items, [*BON, "wrong_rate", "clean_rate"])
    raw = []
    for det, dname in (("oracle", "oracle (như v2)"), ("rules", "bộ luật")):
        for k in scen3.D_K:
            sc = replace(scen3.MAIN3["unit"], k=k, detector=det)
            x = c.get(sc.id, "rg")
            lists = [json.loads(v) for v in x.certainties]
            count = Counter(v for items_ in lists for v in items_)
            raw.append(
                {
                    "Bộ phát hiện": dname,
                    "k": k,
                    "Seed không mở sự cố nào": f"{sum(not v for v in lists)}/{len(lists)}",
                    "Số sự cố đã mở theo mức chắc chắn": ", ".join(
                        f"{a}: {b}" for a, b in sorted(count.items())
                    )
                    or "—",
                }
            )
    c.save("D_muc_chac_chan", raw, raw)


# ---- E ---------------------------------------------------------------------------------------------------------
def table_e(c: Ctx) -> None:
    items, items_all, items_none = [], [], []
    for fault in tlc3.FAULTS:
        for label, flag, me in LAN:
            cid = tlc3.TlcScen(fault, flag).id
            tags = {"Dạng lỗi": tlc3.NAMES[fault], "Phương pháp": label}
            items.append((tags | {"Báo cáo": tlc3.AFFECTED[fault]}, cid, me, "affected"))
            items_all.append((tags, cid, me, "all"))
    for label, flag, me in LAN:
        cid = tlc3.TlcScen(tlc3.NONE, flag).id
        for scope, rep in (
            ("all", "cả 8 báo cáo"),
            ("report:gia_moi_dam", "gia_moi_dam"),
            ("report:ti_le_the", "ti_le_the"),
        ):
            items_none.append(({"Phạm vi": rep, "Phương pháp": label}, cid, me, scope))
    keys = [*BON, "wrong_rate", "clean_rate"]
    c.rows("E_bao_cao_bi_cham", items, keys)
    c.rows("E_ca_8_bao_cao", items_all, keys)
    c.rows("E_khong_chen_loi", items_none, keys)
    raw = []
    for fault in [*tlc3.FAULTS, tlc3.NONE]:
        cid = tlc3.TlcScen(fault).id
        opened: dict[str, list] = {}
        runs = 0
        certs: dict[str, Counter] = {}
        faults = 0
        for s in SEEDS:
            bl = pd.read_parquet(c.results / "runs" / cid / f"seed={s}.batches.parquet")
            for _, g in bl.groupby("mau"):
                runs += 1
                faults += int(g.n_fault_rows.iloc[0])
                inc = ast.literal_eval(g.incidents.iloc[0])
                for col in {i[0] for i in inc}:
                    first = min(i[1] for i in inc if i[0] == col)
                    opened.setdefault(col, []).append(first)
                    certs.setdefault(col, Counter()).update(i[2] for i in inc if i[0] == col)
        col = tlc3.COLUMN[fault]
        starts = opened.get(col, [])
        raw.append(
            {
                "Dạng lỗi": tlc3.NAMES[fault],
                "Cột bị chèn": "—" if fault == tlc3.NONE else col,
                "Dòng bị chèn (TB mỗi mẫu)": "0" if fault == tlc3.NONE else num(faults / runs, 0),
                "Lần chạy có sự cố ở cột đó": f"{len(starts)}/{runs}",
                "Lô mở sớm nhất (trung vị)": num(float(np.median(starts)), 1) if starts else "—",
                "Mọi cột có sự cố (số lần chạy; mức chắc chắn)": "; ".join(
                    f"{k}: {len(v)} ({', '.join(f'{a} {b}' for a, b in sorted(certs[k].items()))})"
                    for k, v in sorted(opened.items())
                ),
            }
        )
    c.save("E_phat_hien", raw, raw)
    ref = []
    for fault in [*tlc3.FAULTS, tlc3.NONE]:
        x = c.get(tlc3.TlcScen(fault, True).id, "rg")
        ref.append(
            {
                "Dạng lỗi": tlc3.NAMES[fault],
                "Sự kiện đánh dấu bổ sung (TB/seed, tổng 5 mẫu)": cell(x.n_reflag, "n_reflag"),
            }
        )
    c.save("E_danh_dau_bo_sung", ref, ref)


def timing(c: Ctx) -> None:
    t = pd.read_csv(c.results / "thoi_gian.csv")
    raw = [
        {
            "Phần": r.phan,
            "Số việc": int(r.so_viec),
            "Phút": num(r.giay / 60, 1),
            "Tiến trình": int(r.jobs),
            "Bắt đầu": r.bat_dau,
        }
        for r in t.itertuples()
    ]
    c.save("thoi_gian", raw, raw)


def build(results: Path) -> None:
    c = Ctx(results)
    for fn in (hypotheses, table_a, table_b, table_c, table_d, table_e, timing):
        fn(c)
