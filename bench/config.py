"""Cấu hình thí nghiệm (SPEC §12): dataclass + nạp YAML."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

from bench import BENCH_DIR
from cg.reports.registry import Report, load_reports


@dataclass
class StreamCfg:
    rf_frac: float = 0.001
    update_frac: float = 0.3


@dataclass
class DriftSpec:
    type: str = "none"  # none | new_value | unit | null_spike
    column: str = "l_returnflag"
    start_batch: int = 20
    duration: int = 5
    rate: float = 0.1
    params: dict = field(default_factory=dict)
    # v2 (C1): đội nguồn sửa dữ liệu ở lô F = start_batch + duration + fix_after; None = không sửa.
    fix_after: int | None = 5

    def active(self, batch: int) -> bool:
        return self.type != "none" and self.start_batch <= batch < self.start_batch + self.duration

    @property
    def new_value(self) -> str:
        return str(self.params.get("new_value", "X"))

    @property
    def true_value(self) -> str:
        """Nghĩa thật của giá trị mới (new_value). Nghĩa hỗn hợp (M14, §21.4): khóa có trọng số lớn nhất."""
        tv = self.params.get("true_value", "R")
        if isinstance(tv, dict):
            return max(self.true_values.items(), key=lambda kv: (kv[1], kv[0]))[0]
        return str(tv)

    @property
    def true_values(self) -> dict[str, float]:
        """Mọi nghĩa thật của giá trị mới kèm trọng số (§21.4): `params.true_value` là một giá trị (trọng số 1) hoặc
        ánh xạ {giá trị: trọng số}, ví dụ {R: 0.7, A: 0.3}: mỗi dòng lỗi mang một nghĩa thật."""
        tv = self.params.get("true_value", "R")
        if isinstance(tv, dict):
            return {str(k): float(v) for k, v in tv.items()}
        return {str(tv): 1.0}

    @property
    def mixed_meaning(self) -> bool:
        return isinstance(self.params.get("true_value"), dict)

    @property
    def factor(self) -> float:
        return float(self.params.get("factor", 1000))


@dataclass
class DetectorCfg:
    kind: str = "oracle"  # oracle | rules | gx | sql
    event_precision: float = 1.0
    event_recall: float = 1.0


@dataclass
class Config:
    id: str
    sf: float = 0.1
    n_batches: int = 100
    seeds: list[int] = field(default_factory=lambda: list(range(20)))
    stream: StreamCfg = field(default_factory=StreamCfg)
    drift: DriftSpec = field(default_factory=DriftSpec)
    detector: DetectorCfg = field(default_factory=DetectorCfg)
    group_consistency: bool = False
    reports: str = "reports/*.yaml"

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def fix_batch(self) -> int | None:
        """Lô sửa F (§5.6); None khi không có drift, `fix_after` là null hoặc F vượt quá `n_batches`."""
        d = self.drift
        if d.type == "none" or d.fix_after is None:
            return None
        f = d.start_batch + d.duration + int(d.fix_after)
        return f if f <= self.n_batches else None


def from_dict(d: dict) -> Config:
    d = dict(d)
    return Config(
        id=d.pop("id"),
        sf=float(d.pop("sf", 0.1)),
        n_batches=int(d.pop("n_batches", 100)),
        seeds=[int(s) for s in d.pop("seeds", list(range(20)))],
        stream=StreamCfg(**(d.pop("stream", None) or {})),
        drift=DriftSpec(**(d.pop("drift", None) or {})),
        detector=DetectorCfg(**(d.pop("detector", None) or {})),
        group_consistency=bool(d.pop("group_consistency", False)),
        reports=str(d.pop("reports", "reports/*.yaml")),
    )


def load_config(path: str | Path) -> Config:
    with open(path, encoding="utf-8") as f:
        return from_dict(yaml.safe_load(f))


def dump_config(cfg: Config, path: str | Path) -> None:
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg.to_dict(), f, sort_keys=False, allow_unicode=True)


def config_reports(cfg: Config) -> list[Report]:
    """Báo cáo của cấu hình (`cfg.reports`, mặc định `reports/*.yaml`); đường dẫn tương đối tính từ folder bench/."""
    pattern = Path(cfg.reports)
    return (
        load_reports(str(pattern))
        if pattern.is_absolute()
        else load_reports(cfg.reports, BENCH_DIR)
    )
