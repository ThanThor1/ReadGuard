"""Dịch vụ ReadGuard chạy liên tục (SPEC §19.5): `python -m readguard serve`.

Vòng lặp: có lô mới đã nạp vào Iceberg thì xử lý (`engines/trino.py::TrinoGate.serve_batch`, cùng năm bước như M7,
chỉ chạy những gì sản phẩm cần), đầu mỗi lô áp dụng thao tác đang chờ của người vận hành; hết lô thì chờ `poll` giây
rồi xem lại. Trạng thái (sổ sách cục bộ, `incident_actions`, `report_results`) nằm ngoài tiến trình, nên dừng rồi
chạy lại thì làm tiếp từ lô chưa xử lý.
"""

from __future__ import annotations

import gc
import time
from collections.abc import Callable
from pathlib import Path

from readguard.ops.override import LABEL_BATCHES
from readguard.reports.registry import Report


def serve(
    reports: list[Report],
    state_path: Path,
    *,
    until: int | None = None,
    once: bool = False,
    poll: float = 10.0,
    reset: bool = False,
    label_batches: int = LABEL_BATCHES,
    store=None,
    log: Callable[[str], None] | None = None,
    detector=None,
) -> int:
    """Xử lý các lô đã nạp; `once` thì dừng khi hết lô đang chờ, `until` thì dừng sau lô đó. Trả lô cuối đã xử lý.

    `store`: nơi lưu thao tác (mặc định bảng Iceberg `incident_actions` của namespace hiện tại). `detector`: bộ phát
    hiện chạy trong dịch vụ (ví dụ `SqlDetector()`); None thì đọc sự cố, sự kiện nghi lỗi từ Iceberg (SPEC §20.3).
    Cấu hình (`readguard.schema.use`) phải nạp trước."""
    from readguard.engines.trino import TrinoGate
    from readguard.ops.iceberg import IcebergActions

    store = store if store is not None else IcebergActions()
    log = log or (lambda s: print(s, flush=True))
    # Chưa có sổ sách cục bộ thì đầu ra cũ (report_results, gate_incidents) không còn khớp gì: bắt đầu lại từ lô 0
    # như --reset, để không ghi chồng hai lần cùng một lô. Nhật ký thao tác thì giữ.
    reset = reset or not Path(state_path).exists()
    gate = TrinoGate(
        reports,
        Path(state_path),
        reset,
        actions=store,
        label_batches=label_batches,
        detector=detector,
    )
    try:
        while True:
            for b in gate.pending(until):
                try:
                    served = gate.serve_batch(b)
                except Exception as e:
                    # Ghi rõ lô nào hỏng rồi dừng, không tự bỏ qua lô (lô sau dựa vào trạng thái của lô trước).
                    # Lô hỏng giữa chừng có thể đã áp một phần vào sổ sách cục bộ, nên cách chạy lại an toàn là
                    # --reset: xử lý lại từ lô 0, nhật ký thao tác của người vận hành vẫn giữ (SPEC §23.3).
                    log(
                        f"lô {b}: LỖI {type(e).__name__}: {e}. Dịch vụ dừng; sửa nguyên nhân rồi chạy lại "
                        "với --reset để xử lý lại từ lô 0."
                    )
                    raise
                log(summary(served))
            done = gate.state.last()
            if once or (until is not None and done >= until):
                return done
            # Mỗi lần hỏi lô mới đều nạp bảng Iceberg: dọn các hệ thống tệp S3 cũ (vòng tham chiếu), nếu không dịch vụ
            # chạy lâu sẽ hết số file được mở (DECISIONS.md 2026-11-29).
            gc.collect()
            time.sleep(poll)
    finally:
        gate.close()


def summary(served) -> str:
    """Một dòng nhật ký cho mỗi lô: số báo cáo theo chế độ, sự cố đang dùng, thao tác đang hiệu lực."""
    modes: dict[str, int] = {}
    for d in served.decisions.values():
        modes[d.mode] = modes.get(d.mode, 0) + 1
    parts = [f"lô {served.batch}", ", ".join(f"{m} {n}" for m, n in sorted(modes.items()))]
    if served.incidents:
        parts.append("sự cố " + ", ".join(i.incident_id for i in served.incidents))
    v = served.view
    if v is not None and v.accepted:
        parts.append(
            "đã xác nhận "
            + ", ".join(f"{a.incident_id} (từ lô {a.since})" for a in v.accepted.values())
        )
    return "; ".join(parts)
