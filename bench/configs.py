"""Sinh configs/*.yaml (SPEC §12): hai cấu hình gốc, mỗi cấu hình khác chỉ đổi MỘT tham số.

v2 (C10): `start_batch = 10`, `fix_after = 5`, và `n_batches = start_batch + duration + (fix_after hoặc 20) + 10`
tính lại cho từng cấu hình sau khi đổi tham số.
"""

from __future__ import annotations

import copy
from pathlib import Path

from bench.config import Config, DetectorCfg, DriftSpec, StreamCfg, dump_config

SEEDS = list(range(20))
START = 10
FIX_AFTER = 5
TAIL = 10  # số lô quan sát thêm sau lô sửa
NO_FIX_SPAN = 20  # thay cho fix_after khi không có lô sửa


def n_batches_for(drift: DriftSpec) -> int:
    span = drift.fix_after if drift.fix_after is not None else NO_FIX_SPAN
    return drift.start_batch + drift.duration + int(span) + TAIL


def _finish(c: Config) -> Config:
    c.n_batches = n_batches_for(c.drift)
    return c


def base_new_value() -> Config:
    return _finish(
        Config(
            id="base_new_value",
            sf=0.1,
            seeds=list(SEEDS),
            stream=StreamCfg(rf_frac=0.001, update_frac=0.3),
            drift=DriftSpec(
                type="new_value",
                column="l_returnflag",
                start_batch=START,
                duration=5,
                # v2 (quyết định bậc 2): mọi lần trả hàng 'R' trong cửa sổ drift mang giá trị mới.
                rate=1.0,
                params={"new_value": "X", "true_value": "R"},
                fix_after=FIX_AFTER,
            ),
            detector=DetectorCfg(kind="oracle", event_precision=1.0, event_recall=1.0),
        )
    )


def base_unit() -> Config:
    return _finish(
        Config(
            id="base_unit",
            sf=0.1,
            seeds=list(SEEDS),
            stream=StreamCfg(rf_frac=0.001, update_frac=0.3),
            drift=DriftSpec(
                type="unit",
                column="l_extendedprice",
                start_batch=START,
                duration=5,
                rate=1.0,
                params={"factor": 1000},
                fix_after=FIX_AFTER,
            ),
            detector=DetectorCfg(kind="oracle", event_precision=1.0, event_recall=1.0),
        )
    )


def _fmt(v) -> str:
    if v is None:
        return "null"
    return f"{v:g}" if isinstance(v, float) else str(v)


def variants() -> list[Config]:
    out: list[Config] = []
    for base, short in ((base_new_value(), "new_value"), (base_unit(), "unit")):
        out.append(base)

        def mk(param: str, value, fn, base=base, short=short):
            c = copy.deepcopy(base)
            fn(c)
            c.id = f"{short}__{param}_{_fmt(value)}"
            out.append(_finish(c))

        rates = [0.1, 0.5]  # mức gốc 1.0 ở cả hai kiểu drift
        for r in rates:
            mk("rate", r, lambda c, r=r: setattr(c.drift, "rate", r))
        # v2 (C3): drift new_value chỉ đi qua UPDATE, nên update_frac = 0 không còn sự kiện đủ điều kiện.
        ufs = (0.7,) if short == "new_value" else (0.0, 0.7)
        for uf in ufs:
            mk("update_frac", uf, lambda c, uf=uf: setattr(c.stream, "update_frac", uf))
        for d in (1, 20):
            mk("duration", d, lambda c, d=d: setattr(c.drift, "duration", d))
        for fa in (2, 20, None):
            mk("fix_after", fa, lambda c, fa=fa: setattr(c.drift, "fix_after", fa))
        if short == "unit":
            for f in (1.1, 2, 10):
                mk("factor", f, lambda c, f=f: c.drift.params.__setitem__("factor", f))
        for p in (0.9, 0.7, 0.5):
            mk("precision", p, lambda c, p=p: setattr(c.detector, "event_precision", p))
        for r in (0.9, 0.7, 0.5):
            mk("recall", r, lambda c, r=r: setattr(c.detector, "event_recall", r))
        mk("detector", "sql", lambda c: setattr(c.detector, "kind", "sql"))
        if short == "unit":
            # Chốt khóa luận (DECISIONS.md, 2026-11-10): giá nhân 2 với bộ phát hiện của sản phẩm (luật SQL của khối
            # checks, chạy bằng SqlDetector), để đo trường hợp luật khó thấy (ngưỡng r ≥ 5); so cổng với circuit
            # breaker từng nhánh.
            c = copy.deepcopy(base)
            c.drift.params["factor"] = 2
            c.detector.kind = "sql"
            c.id = "unit__factor_2__detector_sql"
            out.append(_finish(c))
        if short == "new_value":

            def to_null(c):
                c.drift = DriftSpec(
                    type="null_spike",
                    column="l_discount",
                    start_batch=START,
                    duration=5,
                    rate=0.1,
                    params={},
                    fix_after=FIX_AFTER,
                )

            mk("type", "null_spike", to_null)
    return out


# ---- M14 (SPEC §21) --------------------------------------------------------------------------------------------
# Tập seed giữ lại để đánh giá `gate_policy` (quy tắc rút ra từ seed 0–19, §21.2), và các cấu hình chạy trên nó: ba
# kiểu lỗi của bảng chính, cộng ba cấu hình dùng bộ phát hiện của sản phẩm (cùng luồng dữ liệu, cache dùng lại được).
HOLDOUT_SEEDS = list(range(20, 40))
HOLDOUT_CONFIGS = [
    "base_new_value",
    "base_unit",
    "new_value__type_null_spike",
    "new_value__detector_sql",
    "unit__detector_sql",
    "unit__factor_2__detector_sql",
]
# Nghĩa hỗn hợp (§21.4): mỗi dòng lỗi mang một nghĩa thật trong {R, A} theo trọng số.
MIXED = {"70_30": {"R": 0.7, "A": 0.3}, "50_50": {"R": 0.5, "A": 0.5}}


def m14_variants() -> list[Config]:
    """Cấu hình thêm ở M14: thí nghiệm nghĩa hỗn hợp (§21.4). Không nằm trong `variants()`, để mọi bảng, mọi phép gộp
    của báo cáo benchmark cũ giữ nguyên tập cấu hình."""
    out = []
    for name, tv in MIXED.items():
        c = base_new_value()
        c.id = f"new_value__mixed_{name}"
        c.drift.params = {"new_value": "X", "true_value": dict(tv)}
        out.append(_finish(c))
    return out


def gen_configs(out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    all_cfgs = variants() + m14_variants()
    keep = {f"{c.id}.yaml" for c in all_cfgs}
    for old in out.glob("*.yaml"):  # cấu hình đã bỏ ở v2 (ví dụ new_value__update_frac_0)
        if old.name not in keep:
            old.unlink()
    paths = []
    for c in all_cfgs:
        p = out / f"{c.id}.yaml"
        dump_config(c, p)
        paths.append(p)
    return paths
