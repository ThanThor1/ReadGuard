"""Kịch bản (Bước 2, 4): một `Scen` là một cấu hình; seed rút lô bắt đầu S (và D = W khi cấu hình để trống).

Mọi phương pháp chạy trên cùng một lần mô phỏng của (cấu hình, seed), nên so sánh được theo cặp.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from pathlib import Path

import numpy as np

from bench.config import Config, DetectorCfg, DriftSpec, StreamCfg

EXP = Path(__file__).resolve().parents[1]
REPORTS = str(EXP / "reports" / "*.yaml")
EPS = 0.01
S_MIN, S_MAX = 5, 15
DW_MAIN = (3, 5, 8)
TAIL = 5
SEED_OFFSET_SCEN = 15485863  # Generator rút S, D/W: tách khỏi Generator của bộ sinh dữ liệu
LOI = {
    "new_value": "l_returnflag",  # 'X' thay 'R'
    "new_value_rand": "l_returnflag",  # 'X' thay một mã trong {A, N, R}
    "unit": "l_extendedprice",
    "null": "l_discount",
}
TEN_LOI = {
    "new_value": "Giá trị mới",
    "new_value_rand": "Giá trị mới (mã ngẫu nhiên)",
    "unit": "Thay đổi đơn vị",
    "null": "Gia tăng NULL",
}


@dataclass(frozen=True)
class Scen:
    loai: str = "unit"
    k: float = 1000
    p: float = 0.3  # xác suất một thao tác đủ điều kiện bị ghi lỗi
    q: float = 0.5  # tỉ lệ sự kiện CẬP NHẬT gây lỗi có kèm thay đổi hợp lệ ở cột khác
    d: int | None = None  # số lô có lỗi (None: rút theo seed từ {3, 5, 8})
    w: int | None = None  # số lô từ lúc lỗi bắt đầu tới lúc nguồn sửa (None: = D)
    fix_mode: str = "backfill"  # backfill: sửa cả dữ liệu cũ | new_only: chỉ dữ liệu mới đúng
    detector: str = "oracle"  # oracle | rules | gx
    recall: float = 1.0
    precision: float = 1.0
    sf: float = 0.1
    # Phân tích bổ sung ngoài kế hoạch (bo_sung.py); giá trị mặc định giữ nguyên hành vi và id cũ.
    null_mode: str = "random"  # random: NULL rút ngẫu nhiên theo p | zero: mọi thao tác có l_discount = 0,00 thành NULL
    residual: str = "rule"  # rule: phần dư theo luật SQL | self: phần dư theo chính bộ phát hiện (sự kiện nó đánh dấu)

    @property
    def id(self) -> str:
        parts = [self.loai, f"p{self.p:g}", f"q{self.q:g}"]
        if self.loai == "unit":
            parts.insert(1, f"k{self.k:g}")
        parts.append("DWseed" if self.d is None else f"D{self.d}W{self.w}")
        if self.fix_mode != "backfill":
            parts.append(self.fix_mode)
        if self.detector != "oracle":
            parts.append(self.detector)
        if (self.recall, self.precision) != (1.0, 1.0):
            parts.append(f"r{self.recall:g}pr{self.precision:g}")
        if self.sf != 0.1:
            parts.append(f"sf{self.sf:g}")
        if self.null_mode != "random":
            parts.append(f"null{self.null_mode}")
        if self.residual != "rule":
            parts.append(f"res{self.residual}")
        return "_".join(parts)

    def to_dict(self) -> dict:
        return asdict(self)


def draw(sc: Scen, seed: int) -> tuple[int, int, int]:
    """(S, D, W) của một seed. D = W rút cân bằng: seed 0..29 cho đúng 10 seed mỗi giá trị."""
    rng = np.random.Generator(np.random.PCG64(seed + SEED_OFFSET_SCEN))
    s = int(rng.integers(S_MIN, S_MAX + 1))
    if sc.d is not None:
        return s, sc.d, sc.w
    block = np.random.Generator(np.random.PCG64(SEED_OFFSET_SCEN + 1 + seed // 3))
    d = int(block.permutation(DW_MAIN)[seed % 3])
    return s, d, d


def config(sc: Scen, seed: int) -> Config:
    s, d, w = draw(sc, seed)
    assert w >= d, sc
    loai = {"new_value": "new_value", "new_value_rand": "new_value", "unit": "unit"}.get(
        sc.loai, "null_spike"
    )
    params: dict = {}
    if sc.loai == "new_value":
        params = {"new_value": "X", "true_value": "R"}
    elif sc.loai == "new_value_rand":
        params = {"new_value": "X", "true_value": {"A": 1.0, "N": 1.0, "R": 1.0}}
    elif sc.loai == "unit":
        params = {"factor": sc.k}
    return Config(
        id=sc.id,
        sf=sc.sf,
        n_batches=s + w + TAIL,  # cửa sổ đánh giá: S … lô sửa + 5
        seeds=[seed],
        stream=StreamCfg(rf_frac=0.001, update_frac=0.3),
        drift=DriftSpec(
            type=loai,
            column=LOI[sc.loai],
            start_batch=s,
            duration=d,
            rate=sc.p,
            params=params,
            fix_after=(w - d) if sc.fix_mode == "backfill" else None,
        ),
        detector=DetectorCfg(
            kind=sc.detector, event_precision=sc.precision, event_recall=sc.recall
        ),
        reports=REPORTS,
    )


BASE = Scen()
MAIN = {t: replace(BASE, loai=t) for t in ("new_value", "unit", "null")}
RAND = replace(BASE, loai="new_value_rand")
