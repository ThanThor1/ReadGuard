"""Kịch bản và cấu hình của thực nghiệm (KE_HOACH_THUC_NGHIEM.md, mục 1, 4, 5).

Mỗi seed rút lô bắt đầu lỗi S và số lô chờ sửa W bằng `numpy.random.Generator(seed)`; lỗi chèn liên tục từ S tới
F − 1, nguồn sửa ở F = S + W (`duration = W`, `fix_after = 0`). Lô 0 là lô nạp ban đầu, sau đó lô 1 … N.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from bench.config import Config, DetectorCfg, DriftSpec, StreamCfg

SEEDS = list(range(20))
S_MIN, S_MAX = 5, 15
W_CHOICES = (3, 5, 8)
RATE = 0.3  # mô phỏng một luồng xử lý bị lỗi, phần còn lại vẫn đúng (ví dụ VNPay, ~29% đơn mới)
N_MAIN = 30  # cửa sổ muộn nhất: 15 + 8 + 5 = 28
N_3A = 40  # cửa sổ muộn nhất: 15 + 20 + 5 = 40
TAIL = 5  # cửa sổ đánh giá: S … F + 5

LOI = {
    "new_value": ("l_returnflag", {"new_value": "X", "true_value": "R"}),
    "unit": ("l_extendedprice", {"factor": 1000}),
    "null_spike": ("l_discount", {}),
}


def rut(seed: int) -> tuple[int, int]:
    """(S, W) của một seed. Cùng seed thì cùng S, W ở mọi nhánh và mọi cách xử lý."""
    rng = np.random.Generator(np.random.PCG64(seed))
    s = int(rng.integers(S_MIN, S_MAX + 1))
    w = int(rng.choice(W_CHOICES))
    return s, w


@dataclass(frozen=True)
class Nhanh:
    """Một nhánh thí nghiệm: một loại lỗi với một tổ hợp tham số, chạy cho mọi seed."""

    id: str
    loai: str  # new_value | unit | null_spike
    w: int | None = None  # None: W rút theo seed
    n: int = N_MAIN
    detector: str = "oracle"  # oracle | rules | gx
    recall: float = 1.0
    factor: float = 1000


NHANH = [
    Nhanh("tn2_new_value", "new_value"),
    Nhanh("tn2_unit", "unit"),
    Nhanh("tn2_null_spike", "null_spike"),
    *[Nhanh(f"tn3a_w{w}", "unit", w=w, n=N_3A) for w in (2, 5, 10, 20)],
    Nhanh("tn3b_recall05", "unit", recall=0.5),
    Nhanh("tn3b_luat", "unit", detector="rules"),
    Nhanh("tn3b_luat_x2", "unit", detector="rules", factor=2),
    # Thêm sau khi chạy (2026-11-21; KE_HOACH_THUC_NGHIEM.md mục 10): cùng luật qua Great
    # Expectations (SPEC §7.5), mỗi mức chỉ khác mức "luật" tương ứng ở cách cài bộ phát hiện.
    Nhanh("tn3b_gx", "unit", detector="gx"),
    Nhanh("tn3b_gx_x2", "unit", detector="gx", factor=2),
]
BY_ID = {n.id: n for n in NHANH}


def cau_hinh(nh: Nhanh, seed: int) -> Config:
    """Cấu hình của một nhánh ở một seed (drift theo S, W của seed)."""
    s, w = rut(seed)
    if nh.w is not None:
        w = nh.w
    col, params = LOI[nh.loai]
    params = dict(params)
    if nh.loai == "unit":
        params["factor"] = nh.factor
    return Config(
        id=nh.id,
        sf=0.1,
        n_batches=nh.n,
        seeds=[seed],
        stream=StreamCfg(rf_frac=0.001, update_frac=0.3),
        drift=DriftSpec(
            type=nh.loai,
            column=col,
            start_batch=s,
            duration=w,
            rate=RATE,
            params=params,
            fix_after=0,
        ),
        detector=DetectorCfg(kind=nh.detector, event_precision=1.0, event_recall=nh.recall),
    )


def cua_so(cfg: Config) -> tuple[int, int]:
    """Cửa sổ đánh giá S … F + 5 (cắt ở N; theo kế hoạch luôn nằm trọn)."""
    s = cfg.drift.start_batch
    f = s + cfg.drift.duration
    return s, min(cfg.n_batches, f + TAIL)
