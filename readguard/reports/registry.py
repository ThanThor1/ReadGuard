"""Báo cáo: định dạng khai báo và cách nạp từ file YAML (SPEC §9, §21.1).

Mục đích: file YAML của một báo cáo là **hợp đồng báo cáo**: hợp đồng phía người dùng dữ liệu, bổ sung cho data
contract phía người sinh dữ liệu. Ngoài SQL, chủ báo cáo khai báo kết quả có dạng gì (để đo độ lệch đúng cách), họ
muốn cổng xử lý ra sao (ngưỡng, chỉ cảnh báo, thu hẹp giả thuyết, khung nhìn sạch, độ rộng khoảng chấp nhận được) và ai
chịu trách nhiệm. Kiểm một bộ hợp đồng: `python -m readguard contract check` (`reports/contract.py`).
"""

from __future__ import annotations

import glob
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Report:
    """Một báo cáo SQL đã đăng ký với cổng."""

    id: str
    dashboard: str  # dashboard chứa báo cáo (nhóm báo cáo đọc cùng một màn hình)
    kind: str  # scalar (một dòng) | grouped (nhiều nhóm) | topk (k khóa đứng đầu): quyết định cách đo độ lệch
    sql: str  # SQL gốc của chủ báo cáo, đọc bảng không ghi schema (ví dụ `FROM sales`)
    keys: tuple[str, ...] = ()  # cột khóa nhóm (grouped, topk)
    threshold: float = (
        0.0  # tau: độ lệch giữa các cách hiểu chấp nhận được mà vẫn hiện số mới (chế độ pass)
    )
    owner_mode: str = (
        "auto"  # auto: cổng tự chọn chế độ | warn: chỉ cảnh báo, không bao giờ thay số
    )
    # Thu hẹp giả thuyết: {"<bảng>.<cột>": [tên giả thuyết giữ lại]}
    hypothesis_overrides: dict = field(default_factory=dict, hash=False, compare=False)
    # M14 (§21.1), mọi trường tùy chọn; thiếu thì giữ đúng hành vi cũ.
    owner: str = field(default="", compare=False)  # người chịu trách nhiệm báo cáo
    description: str = field(default="", compare=False)  # báo cáo trả lời câu hỏi gì
    # Khung nhìn sạch ở chế độ clean: default (theo `clean_policy` của cấu hình, §21.2) | revert_event | drop
    clean_variant: str = field(default="default", compare=False)
    # Khoảng [min, max] rộng hơn mức này (tương đối so với `full`) thì không pass; None = không giới hạn
    max_range_rel: float | None = field(default=None, compare=False)


CLEAN_CHOICES = ("default", "revert_event", "drop")
OWNER_MODES = ("auto", "warn")
KINDS = ("scalar", "grouped", "topk")


def from_dict(d: dict) -> Report:
    """Nội dung một file YAML → `Report` (kiểm `kind` và các trường M14 hợp lệ, điền giá trị mặc định)."""
    kind = d["kind"]
    if kind not in KINDS:
        raise ValueError(f"{d['id']}: kind không hợp lệ: {kind}")
    clean = d.get("clean_variant", "default")
    if clean not in CLEAN_CHOICES:
        raise ValueError(f"{d['id']}: clean_variant phải là một trong {CLEAN_CHOICES}: {clean!r}")
    mrr = d.get("max_range_rel")
    return Report(
        id=d["id"],
        dashboard=d["dashboard"],
        kind=kind,
        sql=d["sql"].strip(),
        keys=tuple(d.get("keys") or ()),
        threshold=float(d.get("threshold", 0.0)),
        owner_mode=d.get("owner_mode", "auto"),
        hypothesis_overrides=dict(d.get("hypothesis_overrides") or {}),
        owner=str(d.get("owner") or ""),
        description=str(d.get("description") or ""),
        clean_variant=clean,
        max_range_rel=None if mrr is None else float(mrr),
    )


def load_reports(pattern: str = "reports/*.yaml", base: str | Path | None = None) -> list[Report]:
    """Mọi báo cáo khớp mẫu đường dẫn (tương đối với `base` nếu có), sắp theo id. Không có báo cáo nào thì lỗi."""
    pat = str(Path(base) / pattern) if base is not None else pattern
    out = []
    for p in sorted(glob.glob(pat)):
        with open(p, encoding="utf-8") as f:
            out.append(from_dict(yaml.safe_load(f)))
    if not out:
        raise FileNotFoundError(f"Không có báo cáo nào khớp {pat}")
    return sorted(out, key=lambda r: r.id)
