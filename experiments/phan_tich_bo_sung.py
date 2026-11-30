"""Phân tích bổ sung, làm SAU KHI đã xem kết quả (không thuộc kế hoạch đã khóa, không đổi độ đo nào).

Chỉ đọc `results/` và `reports/`; ghi `results/tables/bo_sung_*.{csv,md}` để mọi con số trong REPORT.md đều có file.

    .venv-cg/bin/python experiments/phan_tich_bo_sung.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

EXP = Path(__file__).resolve().parent
sys.path[:0] = [str(EXP), str(EXP.parent)]

from rgx import metrics, plan, stats  # noqa: E402
from rgx.scenario import MAIN, draw  # noqa: E402
from rgx.tables import num, pct  # noqa: E402

RES = EXP / "results"
OUT = RES / "tables"
SEEDS = range(30)


def save(name: str, rows: list[dict]) -> None:
    df = pd.DataFrame(rows)
    df.to_csv(OUT / f"{name}.csv", index=False)
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(str(v) for v in r) + " |" for r in df.itertuples(index=False)]
    (OUT / f"{name}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"== {name}\n" + "\n".join(lines))


def pairs(config: str, seed: int) -> pd.DataFrame:
    return pd.read_parquet(RES / "runs" / config / f"seed={seed}.pairs.parquet")


def null_rg_wap() -> None:
    """E1, NULL: vì sao hiệu sai số TB (RG − NLT) hiện là 0,00%."""
    cid = "null_p0.3_q0.5_DWseed"
    diffs, n, nd, kinds = [], 0, 0, {}
    for s in SEEDS:
        g = pairs(cid, s)
        a = g[g.method == "rg"].set_index(["report_id", "batch"])
        b = g[g.method == "wap"].set_index(["report_id", "batch"]).loc[a.index]
        d = a.dev - b.dev
        diffs.append(d.mean())
        n += len(d)
        nd += int((d.abs() > 1e-9).sum())
        for k, c in pd.Series(list(zip(a["mode"], b["mode"], strict=True))).value_counts().items():
            kinds[k] = kinds.get(k, 0) + int(c)
    m, lo, hi = stats.mean_ci(diffs)
    save(
        "bo_sung_null_rg_nlt",
        [
            {
                "Số cặp": n,
                "Số cặp khác độ lệch": nd,
                "Cặp RG = PASS, NLT giữ số cũ": kinds.get(("pass", "hold"), 0),
                "Cặp RG = PIN, NLT giữ số cũ": kinds.get(("pin", "hold"), 0),
                "Sai số TB RG − NLT [KTC 95%]": f"{pct(m, 5)} [{pct(lo, 5)}; {pct(hi, 5)}]",
            }
        ],
    )


def both_columns() -> None:
    """Báo cáo nào đọc cả cột lỗi lẫn cột của thay đổi hợp lệ đi kèm (`l_linestatus`)."""
    import yaml

    reps = [yaml.safe_load(f.read_text()) for f in sorted((EXP / "reports").glob("*.yaml"))]
    rows = []
    for col, ten in (("l_extendedprice", "Thay đổi đơn vị"), ("l_returnflag", "Giá trị mới")):
        ids = [r["id"] for r in reps if col in r["sql"] and "l_linestatus" in r["sql"]]
        rows.append(
            {
                "Dạng lỗi": ten,
                "Cột lỗi": col,
                "Báo cáo đọc cả cột lỗi và l_linestatus": len(ids),
                "Tên": ", ".join(ids) or "—",
            }
        )
    save("bo_sung_doc_hai_cot", rows)


def clean_variants_by_report() -> None:
    """E6: các báo cáo mà hoàn tác theo ô và theo sự kiện lệch nhau hơn 0,001 điểm (δ trung bình trên cặp bị ảnh hưởng)."""
    rows = []
    for cid, ten in (
        ("new_value_p0.3_q0_DWseed", "Giá trị mới, q = 0"),
        ("new_value_p0.3_q1_DWseed", "Giá trị mới, q = 1"),
        ("null_p0.3_q0.5_DWseed", "Gia tăng NULL, q = 0,5"),
    ):
        v = pd.concat(
            [pd.read_parquet(RES / "runs" / cid / f"seed={s}.variants.parquet") for s in SEEDS]
        )
        t = v.groupby("report_id")[["dev_full", "dev_revert_event", "dev_drop", "dev_cell"]].mean()
        t = t[(t.dev_cell - t.dev_revert_event).abs() > 1e-5]
        if t.empty:
            rows.append(
                {"Cấu hình": ten, "Báo cáo": "không báo cáo nào"} | dict.fromkeys(NAMES, "—")
            )
        for rid, r in t.iterrows():
            rows.append(
                {"Cấu hình": ten, "Báo cáo": rid}
                | {label: pct(r[c], 3) for label, c in NAMES.items()}
            )
    save("bo_sung_e6_theo_bao_cao", rows)


NAMES = {
    "Không làm gì": "dev_full",
    "Theo sự kiện": "dev_revert_event",
    "Loại dòng": "dev_drop",
    "Theo ô": "dev_cell",
}


def detectors() -> None:
    """E5: bộ luật, GX có cho đúng cùng kết quả với oracle; và tỷ lệ CLEAN/PIN theo recall."""
    rows = []
    for base, ten in (
        ("unit_k1000_p0.3_q0.5_DWseed", "Thay đổi đơn vị"),
        ("new_value_p0.3_q0.5_DWseed", "Giá trị mới"),
    ):
        for det, label in (("rules", "Bộ luật"), ("gx", "Great Expectations")):
            same = 0
            for s in SEEDS:
                a, b = pairs(base, s), pairs(f"{base}_{det}", s)
                cols = [c for c in a.columns if c not in ("proc_s", "config")]
                same += int(a[cols].equals(b[cols]))
            rows.append(
                {
                    "Dạng lỗi": ten,
                    "So với oracle": label,
                    "Seed trùng khít mọi cột (trừ thời gian)": f"{same}/30",
                }
            )
    save("bo_sung_e5_trung_oracle", rows)
    m = pd.read_parquet(RES / "metrics_seed.parquet")
    m = m[m.method == "rg"].set_index(["config", "seed"])
    rows = []
    for base, ten in (
        ("unit_k1000_p0.3_q0.5_DWseed", "Thay đổi đơn vị"),
        ("new_value_p0.3_q0.5_DWseed", "Giá trị mới"),
    ):
        for r in ("1", "0.9", "0.75", "0.5"):
            cid = base if r == "1" else f"{base}_r{r}pr1"
            x = m.loc[cid]
            rows.append(
                {
                    "Dạng lỗi": ten,
                    "Recall (precision 1)": r.replace(".", ","),
                    "Tỷ lệ CLEAN": pct(x.clean_rate.mean(), 2),
                    "Tỷ lệ PIN": pct(x.pin_rate.mean(), 2),
                    "Độ cũ (lô)": num(x.stale.mean(), 3),
                    "Vi phạm PASS (gộp)": f"{int(x.n_pass_viol.sum())}/{int(x.n_pass.sum())}",
                }
            )
    save("bo_sung_e5_theo_recall", rows)


def cost_spread() -> None:
    """E4: độ ổn định giữa 3 seed (trung vị mỗi seed)."""
    recs = [json.loads(f.read_text()) for f in sorted((RES / "cost").glob("*.json"))]
    rows = []
    for sf, n in sorted({(r["sf"], r["n_reports"]) for r in recs}):
        rs = [r for r in recs if (r["sf"], r["n_reports"]) == (sf, n)]
        s1 = [np.median([b["step1_s"] for b in r["batches"]]) for r in rs]
        s2 = [np.median([b["step2_s"] for b in r["batches"] if b["open"]]) for r in rs]
        rows.append(
            {
                "SF": num(sf, 1),
                "Số báo cáo": n,
                "Bước 1, trung vị từng seed (s): nhỏ nhất–lớn nhất": f"{num(min(s1), 3)}–{num(max(s1), 3)}",
                "Bước 2, trung vị từng seed (s): nhỏ nhất–lớn nhất": f"{num(min(s2), 3)}–{num(max(s2), 3)}",
                "Số dòng lineitem": rs[0]["storage"]["dirty_cur_lineitem"]["rows"],
            }
        )
    save("bo_sung_e4_on_dinh", rows)


def tlc_size() -> None:
    d = pd.read_parquet(RES / "tlc" / "cap_tlc.parquet")
    x = d[(d.mau == 0) & (d.delay == 0) & (d.method == "rg")]
    n = d.groupby("mau").n_rows.first()
    save(
        "bo_sung_e9_kich_thuoc",
        [
            {
                "Số mẫu con": d.mau.nunique(),
                "Số dòng mỗi mẫu: nhỏ nhất–lớn nhất": f"{n.min()}–{n.max()}",
                "Báo cáo": x.report_id.nunique(),
                "Lô": x.batch.nunique(),
                "Cặp mỗi lần chạy": len(x),
            }
        ],
    )


def repeated_cells() -> None:
    """Các con số lặp lại nhiều lần (45,3%; 15,1%; 1,53 lô) so với công thức chỉ phụ thuộc W."""
    w = np.array([plan_draw(s) for s in SEEDS], dtype=float)
    save(
        "bo_sung_o_trung",
        [
            {
                "Công thức (trung bình trên 30 seed)": "W / (W + 6): tỷ lệ lô của cửa sổ còn sự cố",
                "Giá trị": pct((w / (w + 6)).mean(), 1),
            },
            {
                "Công thức (trung bình trên 30 seed)": "(W / (W + 6)) / 3: một trong ba cụm bị vi phạm đúng ở các lô đó",
                "Giá trị": pct((w / (w + 6)).mean() / 3, 1),
            },
            {
                "Công thức (trung bình trên 30 seed)": "[W (W + 1) / 2] / (W + 6): độ cũ khi giữ số suốt W lô",
                "Giá trị": num((w * (w + 1) / 2 / (w + 6)).mean(), 2),
            },
        ],
    )


def plan_draw(seed: int) -> int:
    return draw(MAIN["unit"], seed)[2]


def consistency_causes() -> None:
    """E10: ràng buộc nào bị vi phạm, và các báo cáo trong ràng buộc đang ở chế độ nào."""
    cl = metrics.clusters()
    rows = []
    for cid, ten in (
        ("new_value_p0.3_q0.5_DWseed", "Giá trị mới"),
        ("unit_k1000_p0.3_q0.5_DWseed", "Thay đổi đơn vị"),
        ("null_p0.3_q0.5_DWseed", "Gia tăng NULL"),
    ):
        count: dict = {}
        for s in SEEDS:
            g = pairs(cid, s)
            for method, label in (("rg", "ReadGuard"), ("warn", "Cảnh báo")):
                x = g[g.method == method]
                for _, y in x.groupby("batch"):
                    val = dict(zip(y.report_id, y.shown, strict=True))
                    mode = dict(zip(y.report_id, y["mode"], strict=True))
                    for name, cs in cl.items():
                        for c in cs:
                            if metrics.check_constraint(c, val):
                                ids = [v for k, v in c.items() if k != "type"]
                                text = "; ".join(f"{i}={mode[i]}" for i in ids)
                                key = (label, name, c["type"], text)
                                count[key] = count.get(key, 0) + 1
        for (label, name, kind, text), n in sorted(count.items()):
            rows.append(
                {
                    "Dạng lỗi": ten,
                    "Phương pháp": label,
                    "Cụm": name,
                    "Ràng buộc": kind,
                    "Chế độ của các báo cáo": text,
                    "Số lần": n,
                }
            )
    save("bo_sung_e10_nguyen_nhan", rows)


def null_coverage() -> None:
    """E3, NULL: báo cáo nào có cặp PASS mà khoảng [min; max] không phủ đáp án, và độ rộng khoảng ở đó."""
    g = pd.concat([pairs("null_p0.3_q0.5_DWseed", s) for s in SEEDS])
    g = g[(g.method == "rg") & (g["mode"] == "pass")]
    rows = []
    for rid, x in g.groupby("report_id"):
        miss = x[~x.covered.astype(bool)]
        rows.append(
            {
                "Báo cáo": rid,
                "Cặp PASS": len(x),
                "Cặp không phủ đáp án": len(miss),
                "Trong số đó, khoảng co thành một điểm (min = max = số đang hiện)": int(
                    ((miss.range_min == miss.range_max) & (miss.range_min == miss.shown)).sum()
                ),
            }
        )
    save("bo_sung_e3_do_phu_null", rows)


if __name__ == "__main__":
    assert len(plan.SEEDS_FULL) == 30
    null_rg_wap()
    both_columns()
    clean_variants_by_report()
    detectors()
    cost_spread()
    tlc_size()
    repeated_cells()
    consistency_causes()
    null_coverage()
