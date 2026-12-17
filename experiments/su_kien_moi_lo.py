"""E4, bổ sung sau khi xem kết quả: số sự kiện mỗi lô theo SF (để biết E4 có tách được kích thước bảng không).

.venv-cg/bin/python experiments/su_kien_moi_lo.py
"""

from __future__ import annotations

import os
import sys
from dataclasses import replace
from pathlib import Path

EXP = Path(__file__).resolve().parent
ROOT = EXP.parent
sys.path[:0] = [str(EXP), str(ROOT)]
os.environ.setdefault("CG_CACHE_DIR", str(ROOT / "bench" / "cache"))

import pandas as pd  # noqa: E402
from rgx.gen import ExpGenerator  # noqa: E402
from rgx.scenario import MAIN, config  # noqa: E402

from bench.run import simulate_batch  # noqa: E402
from bench.sim import Simulation  # noqa: E402
from readguard import schema as S  # noqa: E402

OUT = EXP / "results" / "tables" / "bo_sung_e4_su_kien_moi_lo"
COLS = ["SF", "Sự kiện lineitem mỗi lô (TB lô 1–3, seed 0)", "Số dòng lineitem sau lô 3"]


def main() -> None:
    rows = []
    for sf in (0.1, 0.5, 1.0):
        sc = replace(MAIN["unit"], sf=sf, d=5, w=5)
        cfg = config(sc, 0)
        with Simulation(cfg, 0) as sim:
            sim.gen = ExpGenerator(sim.con, cfg, 0, sim.info, sc.q)
            for b in range(4):
                simulate_batch(sim, b)
            log = S.log_table("dirty", "lineitem")
            n = sim.con.execute(
                f"SELECT COUNT(*) FROM {log} WHERE _batch_id BETWEEN 1 AND 3"
            ).fetchone()[0]
            total = sim.con.execute("SELECT COUNT(*) FROM dirty_cur_lineitem").fetchone()[0]
        rows.append((f"{sf:.1f}".replace(".", ","), round(n / 3), total))
        print(rows[-1], flush=True)
    df = pd.DataFrame(rows, columns=COLS)
    df.to_csv(OUT.with_suffix(".csv"), index=False)
    md = ["| " + " | ".join(COLS) + " |", "|---|---|---|"]
    md += ["| " + " | ".join(map(str, r)) + " |" for r in rows]
    OUT.with_suffix(".md").write_text("\n".join(md) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
