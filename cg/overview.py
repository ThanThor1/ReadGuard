"""ContractGate trong một trang. Đọc file này trước; mỗi bước có chú thích chỉ tới file chi tiết của nó.

Bài toán (SPEC §1): dữ liệu của bảng nguồn đến theo lô, dưới dạng nhật ký CDC chỉ-thêm. Thỉnh thoảng một cột bị drift
ngữ nghĩa: kiểu không đổi nhưng nghĩa của giá trị đổi (giá trị lạ 'X', giá nhân 1000, NULL tăng vọt). Sau mỗi lô,
ContractGate quyết định mỗi báo cáo SQL hiển thị gì:

    full   báo cáo không đọc cột lỗi              → số hiện tại đầy đủ
    pass   mọi cách hiểu cho kết quả gần như nhau  → số hiện tại, kèm khoảng [min, max]
    clean  biết chắc dòng nào lỗi                  → số trên khung nhìn sạch (bỏ qua sự kiện gây lỗi)
    pin    không chắc dòng nào lỗi                 → số ở lô sạch cuối cùng
    warn   chủ báo cáo chọn chỉ cảnh báo           → số hiện tại, kèm cờ

ContractGate không sửa dữ liệu nguồn; nó chỉ chọn mỗi báo cáo đọc phiên bản dữ liệu nào ("cách ly ở tầng đọc").

Một lô đi qua hai bước, là hai phương thức của `ContractGate` dưới đây:

    ingest(B, events)   nhận sự kiện của lô: phát hiện → áp lô → đóng sự cố → thống kê sự cố
    decide(B, state)    với mỗi báo cáo: lineage → giả thuyết → độ lệch → chọn chế độ

Lớp này chạy trên DuckDB trong tiến trình. `engines/trino.py::TrinoGate` làm đúng các bước đó với dữ liệu nằm trong
Iceberg và báo cáo chạy trên Trino. Bản đồ đầy đủ: ARCHITECTURE.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd
import pyarrow as pa

from cg import schema as S
from cg.clock import PhaseClock
from cg.detect.base import Detector, Incident, IncidentStats, incident_stats, record_suspects
from cg.engines.duck import run_report
from cg.gate.decide import Decision, decide_core
from cg.gate.hypotheses import default_hypotheses
from cg.reports.registry import Report
from cg.state.incremental import apply_batch
from cg.state.views import create_hyp_view, create_static_views, hyp_variant, schema_of


@dataclass
class BatchState:
    """Kết quả của `ingest`: sự cố đang mở sau lô, sự kiện nghi lỗi của lô, trạng thái từng sự cố."""

    batch: int
    incidents: list[Incident]
    suspects: pa.Table
    stats: dict[str, IncidentStats]  # incident_id -> lan rộng, số dòng nghi lỗi, phần dư
    timing: dict[str, float] = field(default_factory=dict)  # giây theo pha: detect, apply


class ContractGate:
    """Cổng của một bảng nguồn trên một kết nối DuckDB.

    Kết nối phải có sẵn: trạng thái lô 0 (`state/incremental.py::init_state`), nhật ký `dirty_*_log` do nguồn CDC
    ghi, và các bảng tĩnh (`part`, `partsupp`, …) trong schema `main`.
    """

    def __init__(self, con, detector: Detector) -> None:
        self.con = con
        self.detector = (
            detector  # detect/rules.py, hoặc bộ phát hiện khác theo interface `Detector`
        )
        # state/views.py: full và ba khung nhìn sạch (revert, drop, revert_event), là view nên luôn theo lô mới nhất
        create_static_views(con)
        self._hyp_views: set[str] = set()

    # ---- bước 1: nhận một lô ----------------------------------------------------------------------------------
    def ingest(self, B: int, events: dict[str, pa.Table] | None) -> BatchState:
        """Lô B đã được ghi vào nhật ký; `events[bảng]` là sự kiện của lô (None ở lô 0, đã có trong trạng thái)."""
        clock = PhaseClock()
        with clock("detect"):
            # detect/: bộ phát hiện xem sự kiện của lô, đánh dấu sự kiện nghi lỗi, mở sự cố (§7)
            _, suspects = self.detector.observe(B, _lineitem_events(events), self.con)
            # detect/base.py: ghi vào suspect_events
            sus = record_suspects(self.con, suspects)
        with clock("apply"):
            # state/incremental.py: cập nhật trạng thái tăng dần cur, lastclean, replay (§6.2, §6.4)
            if events is not None:
                apply_batch(self.con, "dirty", B, events, sus)
        with clock("detect"):
            # detect/base.py: đóng sự cố khi dữ liệu đã sạch (§7.1)
            incidents = self.detector.after_apply(B, self.con)
            # detect/base.py: lỗi lan rộng, phần dư của mỗi khung nhìn sạch
            stats = incident_stats(self.con, incidents)
        return BatchState(B, incidents, sus, stats, dict(clock.seconds))

    # ---- bước 2: quyết định cho từng báo cáo ------------------------------------------------------------------
    def decide(self, B: int, st: BatchState, reports: list[Report]) -> dict[str, Decision]:
        """Chế độ của mỗi báo cáo ở lô B (§8.4), ngưỡng tau = `threshold` của báo cáo; chế độ clean dùng hoàn tác
        theo sự kiện (`revert_event`). Chỉ chạy những biến thể mà luật cần tới."""
        schema = S.sqlglot_schema(self.con)
        for inc in st.incidents:
            # gate/hypotheses.py + state/views.py: mỗi cách hiểu giá trị nghi lỗi là một biến thể
            self.ensure_hyp_views(inc)
        stats = {k: v.for_view("revert_event") for k, v in st.stats.items()}
        out = {}
        for rep in reports:
            # gate/decide.py: lineage → giả thuyết → độ lệch → full | pass | warn | clean | pin
            out[rep.id] = decide_core(
                rep, B, st.incidents, self._runner(rep), None, rep.threshold, schema, stats=stats
            )
        return out

    # ---- chi tiết ---------------------------------------------------------------------------------------------
    def ensure_hyp_views(self, inc: Incident) -> list[str]:
        """Tạo view cho mọi giả thuyết mặc định của sự cố (nếu chưa có); trả tên các biến thể."""
        variants = []
        for h in default_hypotheses(inc):
            variant = hyp_variant(inc.column, h.name)
            if variant not in self._hyp_views:
                create_hyp_view(self.con, h.name, inc.column, h.kind, h.sql_expr)
                self._hyp_views.add(variant)
            variants.append(variant)
        return variants

    def _runner(self, rep: Report):
        """Hàm `get(variant)` cho decide_core: chạy báo cáo trên biến thể khi cần, mỗi biến thể một lần."""
        cache: dict[str, list[dict] | None] = {}

        def get(variant: str) -> list[dict] | None:
            if variant not in cache:
                known = not variant.startswith("hyp:") or variant in self._hyp_views
                cache[variant] = (
                    run_report(self.con, schema_of(variant), rep.sql, rep.keys) if known else None
                )
            return cache[variant]

        return get


def _lineitem_events(events: dict[str, pa.Table] | None) -> pd.DataFrame:
    """Sự kiện lineitem của lô dạng DataFrame (dạng `Detector.observe` nhận); lô 0 thì rỗng."""
    if events is None:
        return pd.DataFrame(columns=["_lsn", "_op"])
    return events[S.MONITORED_TABLE].to_pandas()
