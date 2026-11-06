"""Sinh configs/*.yaml (SPEC §12): hai cấu hình gốc, mỗi cấu hình khác chỉ đổi MỘT tham số."""

from __future__ import annotations

import copy
from pathlib import Path

from cg.config import Config, DetectorCfg, DriftSpec, StreamCfg, dump_config

SEEDS = list(range(20))


def base_new_value() -> Config:
    return Config(
        id="base_new_value", sf=0.1, n_batches=100, seeds=list(SEEDS),
        stream=StreamCfg(rf_frac=0.001, update_frac=0.3),
        drift=DriftSpec(type="new_value", column="l_returnflag", start_batch=20, duration=5,
                        rate=0.1, params={"new_value": "X", "true_value": "R"}),
        detector=DetectorCfg(kind="oracle", event_precision=1.0, event_recall=1.0),
    )


def base_unit() -> Config:
    return Config(
        id="base_unit", sf=0.1, n_batches=100, seeds=list(SEEDS),
        stream=StreamCfg(rf_frac=0.001, update_frac=0.3),
        drift=DriftSpec(type="unit", column="l_extendedprice", start_batch=20, duration=5,
                        rate=1.0, params={"factor": 1000}),
        detector=DetectorCfg(kind="oracle", event_precision=1.0, event_recall=1.0),
    )


def _fmt(v) -> str:
    return f"{v:g}" if isinstance(v, float) else str(v)


def variants() -> list[Config]:
    out: list[Config] = []
    for base, short in ((base_new_value(), "new_value"), (base_unit(), "unit")):
        out.append(base)

        def mk(param: str, value, fn, base=base, short=short):
            c = copy.deepcopy(base)
            fn(c)
            c.id = f"{short}__{param}_{_fmt(value)}"
            out.append(c)

        rates = [0.05, 0.5, 1.0] if short == "new_value" else [0.1, 0.5]
        for r in rates:
            mk("rate", r, lambda c, r=r: setattr(c.drift, "rate", r))
        for uf in (0.0, 0.7):
            mk("update_frac", uf, lambda c, uf=uf: setattr(c.stream, "update_frac", uf))
        for d in (1, 20):
            mk("duration", d, lambda c, d=d: setattr(c.drift, "duration", d))
        if short == "unit":
            for f in (1.1, 10):
                mk("factor", f, lambda c, f=f: c.drift.params.__setitem__("factor", f))
        for p in (0.9, 0.7, 0.5):
            mk("precision", p, lambda c, p=p: setattr(c.detector, "event_precision", p))
        for r in (0.9, 0.7, 0.5):
            mk("recall", r, lambda c, r=r: setattr(c.detector, "event_recall", r))
        mk("detector", "rules", lambda c: setattr(c.detector, "kind", "rules"))
        if short == "new_value":
            def to_null(c):
                c.drift = DriftSpec(type="null_spike", column="l_discount", start_batch=20,
                                    duration=5, rate=0.1, params={})
            mk("type", "null_spike", to_null)
    return out


def gen_configs(out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for c in variants():
        p = out / f"{c.id}.yaml"
        dump_config(c, p)
        paths.append(p)
    return paths
