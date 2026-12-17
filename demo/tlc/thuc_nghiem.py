"""Ví dụ dữ liệu thật NYC TLC cho thực nghiệm 2026-11-18 (KE_HOACH_THUC_NGHIEM.md, mục 6).

Chạy nghiên cứu M15 (`demo/tlc/study.py`) với bốn cách xử lý (`extra=True`), trước và sau khi người vận hành xác
nhận (sau 2 lô), ReadGuard ở τ của hợp đồng (0,01) và τ = 0. Đáp án = dữ liệu **có** thay đổi (mã hãng mới hợp lệ),
tức chính số trên dữ liệu đầy đủ. Ghi mọi cặp (báo cáo, lô ≥ 1) ra `cap_tlc.parquet`; bảng tính ở
`bench/thuc_nghiem/bao_cao.py` (bench không import demo, nên hai bên nối qua file).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from demo.tlc import study as ST
from readguard import config, schema
from readguard.gate.lineage import columns_read

BIEN_THE = [  # (tên, operator_delay, τ của ReadGuard)
    ("truoc", None, "contract"),
    ("truoc", None, "0"),
    ("sau", 2, "contract"),
    ("sau", 2, "0"),
]


def _cot(iid: str) -> str:
    return iid.split("@")[0].split("#")[0]


def chay(sample: Path, out: Path, log=print) -> Path:
    """Chạy bốn biến thể, ghi `out/cap_tlc.parquet`."""
    rows = []
    for ten, delay, tau in BIEN_THE:
        log(f"TLC: {ten} xác nhận, τ = {'0,01' if tau == 'contract' else '0'}")
        st = ST.run(sample, tau=tau, operator_delay=delay, extra=True)
        old = schema._cfg
        cfg = schema.use(config.load(ST.CONFIG))
        try:
            T = cfg.monitored_table
            sch = {T: dict(schema.COLS[T])}
            cols = {(T, _cot(iid)) for iid, _ in st.detector_opened}
            pham_vi = {r.id for r in ST.load_contracts(tau) if columns_read(r.sql, sch) & cols}
        finally:
            schema._cfg = old
        for r in st.rows:
            if r.batch < 1:
                continue
            # ReadGuard đổi theo τ; các cách khác không, chỉ lấy ở biến thể τ của hợp đồng.
            if r.strategy != "gate" and tau == "0":
                continue
            if r.strategy == "wap_table":
                continue
            rows.append(
                {
                    "bien_the": ten,
                    "tau": 0.01 if tau == "contract" else 0.0,
                    "cach": "gate_revert_event" if r.strategy == "gate" else r.strategy,
                    "report_id": r.report_id,
                    "batch": r.batch,
                    "mode": r.mode,
                    "labeled": bool(r.labeled),
                    "read_batch": r.read_batch,
                    "lech_hien": r.dev_vs_current,
                    "pham_vi": r.report_id in pham_vi,
                }
            )
    out.mkdir(parents=True, exist_ok=True)
    p = out / "cap_tlc.parquet"
    pd.DataFrame(rows).to_parquet(p, index=False)
    return p
