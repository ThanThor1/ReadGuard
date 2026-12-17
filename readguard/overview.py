"""ReadGuard trong một trang. Đọc file này trước; mỗi bước có chú thích chỉ tới file chi tiết của nó.

Bài toán (SPEC §1): dữ liệu của bảng nguồn đến theo lô, dưới dạng nhật ký CDC chỉ-thêm. Thỉnh thoảng một cột bị drift
ngữ nghĩa: kiểu không đổi nhưng nghĩa của giá trị đổi (giá trị lạ 'X', giá nhân 1000, NULL tăng vọt). Sau mỗi lô,
ReadGuard quyết định mỗi báo cáo SQL hiển thị gì:

    full   báo cáo không đọc cột lỗi              → số hiện tại đầy đủ
    pass   mọi cách hiểu cho kết quả gần như nhau  → số hiện tại, kèm khoảng [min, max]
    clean  biết chắc dòng nào lỗi                  → số trên khung nhìn sạch (bỏ qua sự kiện gây lỗi)
    pin    không chắc dòng nào lỗi                 → số ở lô sạch cuối cùng
    warn   chủ báo cáo chọn chỉ cảnh báo           → số hiện tại, kèm cờ

ReadGuard không sửa dữ liệu nguồn; nó chỉ chọn mỗi báo cáo đọc phiên bản dữ liệu nào ("cách ly ở tầng đọc").

Cách dùng (một kết nối DuckDB; ví dụ đầy đủ trên dữ liệu không phải TPC-H: tests/readguard/test_shop.py):

    S.use(config.load("readguard.yaml"))    # một lần: bảng, cột giám sát, luật (config.py, SPEC §20)
    init_state(con, ...)                       # một lần: trạng thái lô 0 (state/incremental.py)
    gate = ReadGuard(con, SqlDetector())    # tạo cổng; luật phát hiện là SQL của khối checks (detect/checks.py)
    for B in các lô:                           # nguồn CDC đã ghi lô B vào dirty_*_log
        st = gate.ingest(B, events)            # bước 1: nhận lô  → sự cố đang mở và trạng thái của chúng
        quyet_dinh = gate.decide(B, st, reports)  # bước 2: mỗi báo cáo hiện gì

Bước 1, `ingest`: phát hiện → ghi nghi lỗi → áp lô → đóng sự cố → thống kê sự cố.
Bước 2, `decide`: với mỗi báo cáo: lineage → giả thuyết → độ lệch → chọn chế độ.

Lớp này chạy trên DuckDB trong tiến trình. `engines/trino.py::TrinoGate` làm đúng các bước đó với dữ liệu nằm trong
Iceberg và báo cáo chạy trên Trino; `python -m readguard serve` chạy nó liên tục (ops/service.py). Bản đồ: ARCHITECTURE.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd
import pyarrow as pa

from readguard import schema as S
from readguard.clock import PhaseClock
from readguard.detect.base import Detector, Incident, IncidentStats, incident_stats, record_suspects
from readguard.engines.duck import run_report
from readguard.gate.decide import Decision, decide_core
from readguard.gate.hypotheses import default_hypotheses
from readguard.gate.lineage import columns_read_cached
from readguard.gate.policy import clean_view
from readguard.ops.override import GateView, Overrides
from readguard.reports.registry import Report
from readguard.state.incremental import apply_batch
from readguard.state.views import (
    clean_schema_for,
    create_hyp_view,
    create_static_views,
    hyp_variant,
    schema_of,
)


@dataclass
class BatchState:
    """Kết quả của bước 1 (`ingest`), là đầu vào của bước 2 (`decide`).

    Mục đích: gói mọi thứ bước 2 cần biết về lô vừa nhận, để `decide` không phải hỏi lại bộ phát hiện hay cơ sở dữ
    liệu: sự cố nào đang mở, và với mỗi sự cố, dữ liệu sạch tới đâu (lan rộng chưa, khung nhìn sạch còn dòng sai không).
    """

    batch: int
    incidents: list[Incident]  # sự cố đang mở sau lô (mỗi cột giám sát tối đa một sự cố)
    suspects: pa.Table  # sự kiện nghi lỗi của riêng lô này (đã ghi vào suspect_events)
    stats: dict[str, IncidentStats]  # incident_id -> lan rộng, số dòng nghi lỗi, phần dư
    timing: dict[str, float] = field(default_factory=dict)  # giây theo pha: detect, apply
    view: GateView | None = (
        None  # có thao tác của người vận hành: sự cố mà cổng dùng (readguard/ops/override.py)
    )


class ReadGuard:
    """Cổng của một bảng nguồn trên một kết nối DuckDB: nhận từng lô (`ingest`) và quyết định từng báo cáo (`decide`).

    Kết nối phải có sẵn: trạng thái lô 0 (`state/incremental.py::init_state`), nhật ký `dirty_*_log` do nguồn CDC
    ghi, và các bảng tĩnh (`part`, `partsupp`, …) trong schema `main`. Cổng không sửa bảng nguồn hay nhật ký; nó chỉ
    duy trì trạng thái của riêng nó (cur, lastclean, replay, suspect_events) và các view.
    """

    def __init__(self, con, detector: Detector, actions=None) -> None:
        """Gắn cổng vào kết nối và tạo các view không phụ thuộc sự cố.

        Mục đích: các biến thể `full`, `revert`, `drop`, `revert_event` là view trên trạng thái tăng dần, nên tạo một
        lần là đủ, lô nào cũng dùng lại (view luôn phản ánh trạng thái mới nhất). View giả thuyết thì phụ thuộc sự
        cố, nên tạo khi cần (`ensure_hyp_views`).
        """
        self.con = con
        # Bộ phát hiện: interface `Detector` (detect/base.py). Sản phẩm: `SqlDetector`, `GXDetector` (detect/checks.py);
        # benchmark: `OracleDetector`. `observe` nằm ở lớp cụ thể đó, `after_apply` ở lớp cha `BaseDetector`.
        self.detector = detector
        # state/views.py: full và ba khung nhìn sạch (revert, drop, revert_event), là view nên luôn theo lô mới nhất
        create_static_views(con)
        self._hyp_views: set[str] = set()  # tên biến thể giả thuyết đã có view, để không tạo lại
        # report_id → schema của khung nhìn sạch mà báo cáo hiện ở chế độ clean, theo lần `decide` gần nhất (§23.5)
        self.clean_schemas: dict[str, str] = {}
        # Thao tác của người vận hành (SPEC §19): nơi lưu `incident_actions`; None = không có (benchmark)
        self.ops = Overrides(actions, con) if actions is not None else None
        self._last_incidents: list[
            Incident
        ] = []  # sự cố cuối lô trước: thao tác chờ tính chữ ký trên đó

    # ---- bước 1: nhận một lô ----------------------------------------------------------------------------------
    def ingest(self, B: int, events: dict[str, pa.Table] | None) -> BatchState:
        """Bước 1: nhận lô B. Sau bước này, trạng thái của cổng phản ánh dữ liệu tới hết lô B.

        Mục đích: biết lô B có làm hỏng cột nào không (mở sự cố), dòng nào bị nghi (để khung nhìn sạch hoàn tác
        đúng dòng đó), và sự cố cũ nào đã hết (đóng sự cố). Bước 2 dựa hoàn toàn vào kết quả này.

        Thứ tự bắt buộc: phát hiện TRƯỚC khi áp lô (áp lô cần biết sự kiện nào nghi lỗi để gắn cờ và để bỏ qua nó
        trong khung nhìn sạch); đóng sự cố SAU khi áp lô (điều kiện đóng nói về dữ liệu sau lô B).

        Vào: `events[bảng]` = sự kiện của lô B (cột bảng + _batch_id, _lsn, _op), đã có trong nhật ký; None ở lô 0
        (lô 0 đã nằm trong trạng thái từ `init_state`). Ra: `BatchState`.
        """
        clock = PhaseClock()
        if self.ops is not None:
            # ops/override.py: áp dụng thao tác đang chờ, hiệu lực từ lô B (§19.2)
            self.ops.begin(B, self._last_incidents)
        with clock("detect"):
            # detect/checks.py::CheckDetector.observe: chạy luật trên sự kiện của lô, đánh dấu nghi lỗi, mở sự cố (§7)
            _, suspects = self.detector.observe(B, _monitored_events(events), self.con)
            # detect/base.py: ghi vào suspect_events (bảng mà mọi khung nhìn sạch dựa vào)
            sus = record_suspects(self.con, suspects)
        with clock("apply"):
            # state/incremental.py: cập nhật trạng thái tăng dần cur, lastclean, replay (§6.2, §6.4)
            if events is not None:
                apply_batch(self.con, "dirty", B, events, sus)
        with clock("detect"):
            # detect/base.py::BaseDetector.after_apply: đóng sự cố khi dữ liệu đã sạch (§7.1)
            incidents = self.detector.after_apply(B, self.con)
            # detect/base.py: lỗi lan rộng, phần dư của mỗi khung nhìn sạch (bước 2 dùng để chọn clean hay pin)
            stats = incident_stats(self.con, incidents, self.detector)
        st = BatchState(B, incidents, sus, stats, dict(clock.seconds))
        self._last_incidents = list(incidents)
        if self.ops is not None:
            # ops/override.py: bỏ qua sự cố khớp chữ ký lỗi đã xác nhận (§19.3)
            st.view = self.ops.view(B, incidents, stats)
        return st

    # ---- bước 2: quyết định cho từng báo cáo ------------------------------------------------------------------
    def decide(self, B: int, st: BatchState, reports: list[Report]) -> dict[str, Decision]:
        """Bước 2: với mỗi báo cáo, chọn chế độ hiển thị ở lô B (§8.4).

        Mục đích: chỉ cách ly đúng những báo cáo thật sự bị ảnh hưởng, và cách ly nhẹ nhất có thể (pass trước clean,
        clean trước pin), thay vì chặn mọi thứ khi có sự cố.

        Ngưỡng tau = `threshold` của từng báo cáo, chủ báo cáo đổi được trên trang theo dõi (ops/settings.py); clean
        dùng khung nhìn theo `clean_variant` của hợp đồng, không thì theo `clean_policy` của cấu hình (gate/policy.py,
        §21.2; mặc định `revert_event`). Báo cáo chỉ chạy trên biến thể mà luật cần tới (`_runner` chạy khi được hỏi).

        Vào: lô B, kết quả của `ingest`, danh sách báo cáo. Ra: report_id → `Decision` (chế độ, lô dữ liệu, nhãn).
        """
        # gate/lineage.py cần schema để giải `*`, alias, CTE trong SQL báo cáo
        schema = S.sqlglot_schema(self.con)
        incidents, st_stats = (
            (st.view.incidents, st.view.stats) if st.view else (st.incidents, st.stats)
        )
        for inc in incidents:
            # gate/hypotheses.py + state/views.py: mỗi cách hiểu giá trị nghi lỗi là một biến thể
            self.ensure_hyp_views(inc)
        policy = S.config().clean_policy
        history = self.ops.history(self.detector.closed) if self.ops else self.detector.closed
        out, reports = {}, [self.ops.report(r) for r in reports] if self.ops else reports
        for rep in reports:
            # gate/policy.py: khung nhìn sạch của báo cáo (theo kiểu lỗi của các sự cố nó đọc)
            read = columns_read_cached(rep.sql, schema)
            hit = [i for i in incidents if (i.table, i.column) in read]
            view = clean_view(rep, hit, policy)
            # state/views.py: chỉ làm sạch lỗi ở cột của sự cố mà báo cáo đọc; dòng nghi lỗi ở cột khác giữ nguyên
            self.clean_schemas[rep.id] = clean_schema_for(
                self.con, view, sorted({i.column for i in hit})
            )
            # Phần dư của khung nhìn đó, dạng (lan rộng, số dòng nghi lỗi, phần dư)
            stats = {k: v.for_view(view) for k, v in st_stats.items()}
            # gate/decide.py: lineage → giả thuyết → độ lệch → full | pass | warn | clean | pin
            d = decide_core(
                rep,
                B,
                incidents,
                self._runner(rep),
                None,
                rep.threshold,
                schema,
                stats=stats,
                clean_view=view,
                history=history,
            )
            if st.view is not None:
                # ops/override.py: nhãn "kiểm tra SQL" sau khi xác nhận
                d = self.ops.annotate(st.view, d, columns_read_cached(rep.sql, schema))
            out[rep.id] = d
        return out

    # ---- chi tiết ---------------------------------------------------------------------------------------------
    def ensure_hyp_views(self, inc: Incident) -> list[str]:
        """Bảo đảm mỗi giả thuyết mặc định của sự cố có một view; trả tên các biến thể đó.

        Mục đích: phép thử "mọi cách hiểu cho kết quả gần như nhau" (chế độ pass) cần chạy báo cáo dưới từng cách
        hiểu giá trị nghi lỗi, ví dụ 'X' là 'R', là 'A', là 'N', hay bỏ dòng. Mỗi cách hiểu là một view
        `v_hyp_<cột>_<tên>` thay giá trị ở dòng nghi lỗi. View chỉ tạo lần đầu gặp sự cố, các lô sau dùng lại.
        """
        variants = []
        for h in default_hypotheses(inc):
            variant = hyp_variant(inc.column, h.name)
            if variant not in self._hyp_views:
                create_hyp_view(self.con, h.name, inc.column, h.kind, h.sql_expr)
                self._hyp_views.add(variant)
            variants.append(variant)
        return variants

    def shown(self, rep: Report, d: Decision) -> list[dict] | None:
        """Kết quả báo cáo hiển thị theo quyết định `d` của lần `decide` gần nhất: dữ liệu đầy đủ (full, pass, warn)
        hoặc khung nhìn sạch của báo cáo (clean). Chế độ pin hiện kết quả một lô trước (nơi gọi giữ lịch sử): None."""
        if d.mode == "pin":
            return None
        sch = self.clean_schemas[rep.id] if d.mode == "clean" else "v_full"
        return run_report(self.con, sch, rep.sql, rep.keys)

    def _runner(self, rep: Report):
        """Tạo hàm `get(variant)` cho `decide_core`: kết quả của báo cáo `rep` trên một biến thể.

        Mục đích: `decide_core` không biết dữ liệu nằm ở đâu (DuckDB, Trino hay log đã ghi); nó chỉ hỏi "kết quả trên
        biến thể X là gì". Ở đây câu trả lời là chạy SQL báo cáo trên DuckDB, lười (chỉ khi được hỏi) và mỗi biến thể
        một lần. Biến thể giả thuyết chưa có view thì trả None (`decide_core` bỏ qua).
        """
        cache: dict[str, list[dict] | None] = {}

        def get(variant: str) -> list[dict] | None:
            if variant not in cache:
                known = not variant.startswith("hyp:") or variant in self._hyp_views
                cache[variant] = (
                    run_report(self.con, schema_of(variant), rep.sql, rep.keys) if known else None
                )
            return cache[variant]

        return get


def _monitored_events(events: dict[str, pa.Table] | None) -> pd.DataFrame:
    """Sự kiện của bảng giám sát trong lô, dạng DataFrame mà `Detector.observe` nhận; lô 0 thì rỗng.

    Bộ phát hiện chỉ xem bảng có cột giám sát (cấu hình `monitor.table`, SPEC §20).
    """
    if events is None:
        return pd.DataFrame(columns=["_lsn", "_op"])
    return events[S.MONITORED_TABLE].to_pandas()
