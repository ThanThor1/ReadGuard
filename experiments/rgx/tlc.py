"""E9 (P2): NYC TLC, dữ liệu thật, thay đổi HỢP LỆ (đáp án = chính số trên dữ liệu hiện tại).

5 lần chạy trên 5 mẫu con RỜI NHAU của mẫu 1/20 (mỗi mẫu khoảng 1/100 dữ liệu gốc): dòng thứ n của mẫu hệ thống vào
mẫu con n mod 5. Thời gian đến khi người vận hành xác nhận ∈ {0, 1, 2, 4, không bao giờ}. Thao tác chỉ có hiệu lực
từ lô KẾ TIẾP, nên mức 0 và 1 trùng nhau theo thiết kế của sản phẩm (demo/tlc/study.py).
"""

from __future__ import annotations

import time
from pathlib import Path

import duckdb
import pandas as pd

from demo.tlc import data as D
from demo.tlc import study as ST

DELAYS = [0, 1, 2, 4, None]
N_SAMPLES = 5
NAMES = {"alert_only": "warn", "drop_write": "drop", "cb_branch": "wap", "gate": "rg"}


def sample(i: int, out: Path) -> Path:
    p = out / f"mau_{i}.parquet"
    if not p.exists():
        out.mkdir(parents=True, exist_ok=True)
        con = duckdb.connect()
        con.execute(
            f"COPY (SELECT * FROM read_parquet('{D.STUDY_SAMPLE}') "
            f"WHERE ((trip_id % 10000000) // {D.STUDY_EVERY}) % {N_SAMPLES} = {i} ORDER BY trip_id) "
            f"TO '{p}' (FORMAT parquet)"
        )
        con.close()
    return p


def run_all(results: Path, log=print) -> None:
    out = Path(results) / "tlc"
    target = out / "cap_tlc.parquet"
    if target.exists():
        return
    if not D.STUDY_SAMPLE.exists():
        log(f"E9 bỏ qua: không có {D.STUDY_SAMPLE}")
        return
    rows = []
    for i in range(N_SAMPLES):
        p = sample(i, out)
        for delay in DELAYS:
            t = time.perf_counter()
            st = ST.run(p, tau="contract", operator_delay=delay, extra=True)
            for r in st.rows:
                if r.batch < 1 or r.strategy not in NAMES:
                    continue
                m = NAMES[r.strategy]
                rows.append(
                    {
                        "mau": i,
                        "delay": -1 if delay is None else delay,
                        "method": m,
                        "report_id": r.report_id,
                        "batch": r.batch,
                        "mode": r.mode,
                        # Theo mô tả baseline của đề bài: loại bỏ bản ghi lỗi cũng có nhãn.
                        "labeled": r.mode != "full" if m == "drop" else bool(r.labeled),
                        "read_batch": r.read_batch,
                        "dev": r.dev_vs_current,
                        "n_rows": st.n_rows,
                    }
                )
            log(f"E9 mẫu {i}, xác nhận sau {delay}: {time.perf_counter() - t:.0f} s")
    pd.DataFrame(rows).to_parquet(target, index=False)
