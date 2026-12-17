"""Lớp ghi đè ở cổng (SPEC §19.3): đặt giữa đầu ra của bộ phát hiện và `decide_core`, dùng chung cho hai đường
(`overview.ReadGuard` trên DuckDB, `engines/trino.py::TrinoGate`). `decide_core` không đổi.

Mỗi lô B, cổng gọi theo thứ tự:

    begin(B, sự cố cuối lô B−1)   áp dụng thao tác đang chờ, hiệu lực từ B (readguard/ops/actions.py)
    (bộ phát hiện, áp lô, như cũ)
    view(B, sự cố, thống kê)        sự cố khớp chữ ký đã xác nhận → bỏ qua; giá trị lạ mới → sự cố dẫn xuất
    (decide_core, như cũ)
    annotate(B, quyết định)         nhãn "kiểm tra SQL" trong K lô kể từ lô hiệu lực

Không có thao tác nào thì `view` trả lại đúng danh sách sự cố và thống kê nhận vào, `annotate` không đổi gì: quyết
định giống hệt trước M12.

Trạng thái của cổng (cờ nghi lỗi, khung nhìn sạch) không bị sửa: thao tác chỉ đổi cách cổng đọc đầu ra của bộ phát
hiện. Hệ quả ghi ở DECISIONS.md (M12).
"""

from __future__ import annotations

import dataclasses
import json
from dataclasses import dataclass, field

from readguard.detect.base import Incident, IncidentStats
from readguard.gate.decide import Decision
from readguard.ops import settings as ST
from readguard.ops.actions import Accepted, accepted_at, apply_pending
from readguard.ops.signature import DRIFT_TEXT, Signature, flagged_values, signature_of
from readguard.reports.registry import Report

LABEL_BATCHES = 5  # K: số lô giữ nhãn "kiểm tra SQL" kể từ lô hiệu lực
IGNORED = "_cg_ignored"  # bộ nhớ của cổng: mã sự cố đã từng bị bỏ qua vì được xác nhận hợp lệ (để lọc lịch sử pin)
DERIVED = "_cg_derived"  # bộ nhớ của cổng: sự cố dẫn xuất (giá trị lạ mới trên cột đã xác nhận) bắt đầu từ lô nào


@dataclass
class GateView:
    """Sự cố mà cổng dùng ở lô B sau khi áp thao tác của người vận hành."""

    batch: int
    incidents: list[Incident]  # đưa vào decide_core
    stats: dict[str, IncidentStats]
    accepted: dict[str, Accepted] = field(default_factory=dict)  # thao tác đang hiệu lực ở lô B
    ignored: dict[str, list[str]] = field(
        default_factory=dict
    )  # mã sự cố bị bỏ qua → mã thao tác khớp
    ignored_cols: dict[str, tuple[str, str]] = field(
        default_factory=dict
    )  # mã sự cố bị bỏ qua → (bảng, cột)
    derived: dict[str, list[str]] = field(
        default_factory=dict
    )  # mã dẫn xuất → giá trị lạ chưa xác nhận


class Overrides:
    """Thao tác của người vận hành, nhìn từ một cổng. `store`: nơi lưu `incident_actions` (`DuckActions`,
    `IcebergActions`); `con`: kết nối DuckDB chứa trạng thái của cổng (`dirty_cur_<T>`)."""

    def __init__(self, store, con, label_batches: int = LABEL_BATCHES, settings=None) -> None:
        self.store = store
        self.con = con
        self.label_batches = label_batches
        self.accepted: dict[str, Accepted] = {}
        # Cài đặt của chủ báo cáo (τ, cách xử lý; M19): mặc định lưu cạnh `store`; None = theo hợp đồng báo cáo
        self.settings = settings if settings is not None else ST.companion(store)
        self.settings_now: dict[str, ST.Setting] = {}

    # ---- đầu lô ---------------------------------------------------------------------------------------------------
    def begin(self, B: int, last_incidents: list[Incident]) -> dict[str, Accepted]:
        """Đầu lô B, trước khi nhận lô: áp dụng yêu cầu đang chờ (lô hiệu lực = B), rồi đọc trạng thái ở lô B.

        `last_incidents`: sự cố của bộ phát hiện ở cuối lô B − 1. Chữ ký lỗi tính trên trạng thái cuối lô B − 1,
        tức đúng dữ liệu người vận hành nhìn thấy khi bấm. Yêu cầu ghi trong lúc lô B đang chạy chờ tới lô B + 1.
        """
        by_id = {i.incident_id: i for i in last_incidents}

        def resolve(incident_id: str) -> Signature | None:
            inc = by_id.get(incident_id.split("#")[0])
            return signature_of(self.con, inc) if inc is not None else None

        apply_pending(self.store, B, resolve)
        self.accepted = accepted_at(self.store.read(), B)
        if self.settings is not None:
            # Cài đặt của chủ báo cáo đang chờ cũng có hiệu lực từ lô B (M19)
            ST.apply_pending(self.settings, B)
            self.settings_now = ST.current(self.settings.read(), B)
        return self.accepted

    def report(self, rep: Report) -> Report:
        """Báo cáo với τ và cách xử lý mà chủ báo cáo đang chọn ở lô hiện tại (không đổi thì đúng hợp đồng)."""
        return ST.effective(rep, self.settings_now)

    # ---- sau bộ phát hiện -----------------------------------------------------------------------------------------
    def view(self, B: int, incidents: list[Incident], stats: dict[str, IncidentStats]) -> GateView:
        """Sự cố mà cổng quyết định trên đó ở lô B.

        - Không khớp chữ ký nào: giữ nguyên.
        - Khớp, kiểu đổi đơn vị hoặc ô trống tăng: bỏ qua cả sự cố.
        - Khớp, kiểu giá trị lạ: bỏ qua nếu mọi giá trị lạ đang mang cờ nghi lỗi đều đã được xác nhận; còn giá trị
          lạ chưa xác nhận ('Y') thì thay bằng sự cố dẫn xuất `<mã>#<lô>` bắt đầu từ lô đầu tiên thấy giá trị đó,
          để báo cáo xử lý như có lỗi mới và người vận hành xác nhận riêng được.
        """
        if not self.accepted:
            return GateView(B, incidents, stats)
        out, st = [], dict(stats)
        ignored: dict[str, list[str]] = {}
        cols: dict[str, tuple[str, str]] = {}
        derived: dict[str, list[str]] = {}
        for inc in incidents:
            hits = [a for a in self.accepted.values() if a.signature.matches(inc)]
            if not hits:
                out.append(inc)
                continue
            ignored[inc.incident_id] = [a.incident_id for a in hits]
            cols[inc.incident_id] = (inc.table, inc.column)
            if inc.drift_type != "new_value":
                continue
            ok = {v for a in hits for v in a.signature.values}
            new = [v for v in flagged_values(self.con, inc) if v not in ok]
            start = self._derived_start(inc.incident_id, B, bool(new))
            if new:
                d = dataclasses.replace(
                    inc, incident_id=f"{inc.incident_id}#{start}", start_batch=start
                )
                out.append(d)
                st[d.incident_id] = stats[inc.incident_id]
                derived[d.incident_id] = new
        self._remember_ignored(list(ignored))
        return GateView(B, out, st, dict(self.accepted), ignored, cols, derived)

    def _remember_ignored(self, ids: list[str]) -> None:
        """Ghi nhớ các sự cố vừa bị bỏ qua (nằm trong trạng thái của cổng, còn sau khởi động lại)."""
        if not ids:
            return
        con = self.con
        con.execute(f"CREATE TABLE IF NOT EXISTS {IGNORED} (incident_id VARCHAR)")
        have = {r[0] for r in con.execute(f"SELECT incident_id FROM {IGNORED}").fetchall()}
        for i in ids:
            if i not in have:
                con.execute(f"INSERT INTO {IGNORED} VALUES (?)", [i])

    def history(self, closed: list[Incident]) -> list[Incident]:
        """Lịch sử sự cố đã đóng cho chế độ pin (`gate/decide.py::safe_batch`): bỏ những sự cố người vận hành đã xác
        nhận là hợp lệ (từng bị `view` bỏ qua), vì dữ liệu đó không lỗi nên không bắt pin lùi lô.

        `closed`: sự cố đã đóng của bộ phát hiện. Không có thao tác nào thì trả đúng `closed`."""
        if not closed or self.store is None:
            return closed
        try:
            ign = {r[0] for r in self.con.execute(f"SELECT incident_id FROM {IGNORED}").fetchall()}
        except Exception:  # bảng chưa tạo: chưa từng xác nhận gì
            return closed
        return [j for j in closed if j.incident_id not in ign]

    def _derived_start(self, base: str, B: int, active: bool) -> int:
        """Lô bắt đầu của sự cố dẫn xuất từ `base` (nhớ trong trạng thái của cổng, còn sau khởi động lại)."""
        con = self.con
        con.execute(
            f"CREATE TABLE IF NOT EXISTS {DERIVED} "
            "(base_id VARCHAR, start_batch INTEGER, end_batch INTEGER)"
        )
        row = con.execute(
            f"SELECT start_batch FROM {DERIVED} WHERE base_id = ? AND end_batch IS NULL", [base]
        ).fetchall()
        if active and not row:
            con.execute(f"INSERT INTO {DERIVED} VALUES (?, ?, NULL)", [base, B])
            return B
        if not active and row:
            con.execute(
                f"UPDATE {DERIVED} SET end_batch = ? WHERE base_id = ? AND end_batch IS NULL",
                [B, base],
            )
        return row[0][0] if row else B

    # ---- sau decide_core ------------------------------------------------------------------------------------------
    def annotate(self, view: GateView, d: Decision, reads: set[tuple[str, str]]) -> Decision:
        """Thêm nhãn "kiểm tra SQL" cho báo cáo đọc cột của một chữ ký đã xác nhận, trong K lô kể từ lô hiệu lực."""
        notes = [
            accepted_note(a)
            for a in sorted(view.accepted.values(), key=lambda a: (a.since, a.incident_id))
            if (a.signature.table, a.signature.column) in reads
            and a.since <= view.batch < a.since + self.label_batches
        ]
        if not notes:
            return d
        return dataclasses.replace(d, label=" ".join([d.label, *notes]).strip())


def accepted_ids(view: GateView | None, reads: set[tuple[str, str]]) -> list[str]:
    """Mã các thao tác xác nhận đang làm cổng bỏ qua một sự cố mà báo cáo đọc cột của nó (cột
    `report_results.accepted_incidents`). Không có thao tác thì rỗng."""
    if view is None or not view.ignored:
        return []
    out = {a for iid, acc in view.ignored.items() if view.ignored_cols[iid] in reads for a in acc}
    return sorted(out)


def accepted_note(a: Accepted) -> str:
    """Nhãn cho báo cáo đọc cột của một lỗi đã được xác nhận hợp lệ (SPEC §19.3)."""
    s = a.signature
    if s.drift_type == "new_value" and s.values:
        vals = ", ".join(f"'{v}'" for v in s.values)
        return (
            f"Giá trị {vals} được xác nhận hợp lệ từ lô {a.since}. "
            "Kiểm tra SQL báo cáo có cần xử lý giá trị này không."
        )
    return (
        f"Thay đổi ở {s.column} ({DRIFT_TEXT.get(s.drift_type, s.drift_type)}) được xác nhận hợp lệ "
        f"từ lô {a.since}. "
        "Kiểm tra SQL báo cáo có cần xử lý thay đổi này không."
    )


def ids_json(ids: list[str]) -> str:
    return json.dumps(sorted(ids), ensure_ascii=False)
