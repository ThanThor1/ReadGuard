"""Chọn khung nhìn sạch cho chế độ clean theo kiểu lỗi (SPEC §21.2).

Mục đích: benchmark (mục 2d của báo cáo) cho thấy với lỗi giá trị lạ (`new_value`) loại dòng (`drop`) sai ít hơn hoàn
tác theo sự kiện ở nhiều cặp hơn, còn với lỗi đổi đơn vị (`unit`) thì ngược lại. Cấu hình (`clean_policy` trong
`contractgate.yaml`) nói kiểu lỗi nào dùng khung nhìn nào; hợp đồng báo cáo (`clean_variant`) được ưu tiên hơn.

Một báo cáo đọc nhiều sự cố khác kiểu mà chính sách chỉ tới hai khung nhìn khác nhau: dùng khung nhìn mặc định của
sản phẩm (`revert_event`), cách đơn giản nhất (DECISIONS.md, M14). Mỗi khung nhìn sạch là một schema áp cho mọi cột
nghi lỗi cùng lúc, nên một báo cáo chỉ đọc được một khung nhìn.
"""

from __future__ import annotations

DEFAULT_CLEAN = "revert_event"


def clean_view(rep, hit: list, policy: dict[str, str] | None) -> str:
    """Khung nhìn sạch (`revert_event` | `drop`) mà báo cáo `rep` dùng ở chế độ clean, khi đọc các sự cố `hit`."""
    chosen = getattr(rep, "clean_variant", "default") or "default"
    if chosen != "default":
        return chosen
    views = {(policy or {}).get(i.drift_type, DEFAULT_CLEAN) for i in hit}
    return views.pop() if len(views) == 1 else DEFAULT_CLEAN
