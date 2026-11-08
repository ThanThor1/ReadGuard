"""Vòng kiểm B1 -> B9 (mục 10).

Thứ tự bắt buộc: B5 và B6 xong TRƯỚC B7. Nếu chương trình dừng giữa chừng, báo cáo chỉ bị giữ
thừa, không bao giờ đọc snapshot sai chưa ghim.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from contractgate.core import decide, resolve
from contractgate.core.drift import detect, detect_structural
from contractgate.core.model import (
    DEFAULT_HOLD_MAX_BATCHES,
    DRIFT_TYPE_VI,
    Contract,
    DriftLabel,
    DriftType,
    Incident,
    Pin,
    Report,
    ReportGroup,
)
from contractgate.core.ports import LakehouseAdapter, StateStore
from contractgate.core.profile import learn_profiles

TABLE = "raw.orders"

# Một khóa cho mọi thao tác đổi sổ sách (vòng kiểm, Thả của người duyệt): Thả và B8 cùng gỡ ghim,
# không được chen giữa nhau.
GATE_LOCK = threading.RLock()


@dataclass
class SnapshotResult:
    snapshot_id: int
    seq: int
    status: str  # 'clean' | 'drift' | 'thieu_du_lieu'
    rows_changed: int
    labels: list[DriftLabel] = field(default_factory=list)
    incident_ids: list[int] = field(default_factory=list)
    released: list[int] = field(default_factory=list)
    expired: list[str] = field(default_factory=list)  # báo cáo hết hạn giữ ở B8b


@dataclass
class CheckResult:
    processed: list[SnapshotResult] = field(default_factory=list)
    message: str = ""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Gate:
    def __init__(
        self,
        adapter: LakehouseAdapter,
        state: StateStore,
        contract: Contract,
        table: str = TABLE,
        publisher: Callable[[], None] | None = None,
        hold_max_default: float = DEFAULT_HOLD_MAX_BATCHES,
    ) -> None:
        self.adapter = adapter
        self.state = state
        self.contract = contract
        self.table = table
        self.publisher = publisher
        self.hold_max_default = hold_max_default
        # B8: dòng của hồ sơ tại snapshot của hồ sơ (bất biến) - đọc một lần, dùng lại mọi lô.
        self._rows_then: dict[int, list[dict]] = {}

    def clear_cache(self) -> None:
        """Khởi tạo lại xóa sổ sách: mã hồ sơ đếm lại từ 1, dòng cache theo mã cũ không còn đúng."""
        self._rows_then.clear()

    # ---- khởi tạo (Service.khoi_tao) -----------------------------------------------------------
    def initialize(self, reports: list[Report], groups: list[ReportGroup] | None = None) -> int:
        """Học profile từ dữ liệu đang có trong bảng và đặt mốc bằng snapshot mới nhất."""
        with GATE_LOCK:
            snaps = self.adapter.list_snapshots(self.table)
            if not snaps:
                raise RuntimeError(f"Bảng {self.table} chưa có snapshot nào")
            latest = snaps[-1].id
            for r in reports:
                self.state.upsert_report(r)
            for g in groups or []:
                self.state.upsert_group(g)
            rows = self.adapter.changed_rows(self.table, None, latest)
            for p in learn_profiles(rows, self.contract).values():
                self.state.save_profile(p)
            for i, s in enumerate(snaps):
                self.state.record_snapshot(
                    self.table, s.id, i, "clean", 0, "lô khởi tạo (học profile)"
                )
            self.state.set_checked_snapshot(self.table, latest)
            self.state.log_event(
                "INIT", f"Học profile từ {len(rows)} đơn; mốc đã kiểm = snapshot {latest}"
            )
            return latest

    # ---- vòng kiểm ---------------------------------------------------------------------------
    def check_once(self) -> CheckResult:
        with GATE_LOCK:
            res = self._check_once()
            # B1 "không có snapshot mới -> dừng": không chạy B9, không ghi lại bao_cao.* thừa.
            if res.processed and self.publisher is not None:
                self.publisher()
            return res

    def pending_snapshots(self) -> list[tuple[int, int, int | None]]:
        """(seq, snapshot_id, parent_id) của các snapshot nằm SAU mốc đã kiểm trong chuỗi cha -> con."""
        snaps = self.adapter.list_snapshots(self.table)
        checked = self.state.get_checked_snapshot(self.table)
        ids = [s.id for s in snaps]
        if checked not in ids:
            return []
        i = ids.index(checked)
        return [(j, snaps[j].id, snaps[j - 1].id) for j in range(i + 1, len(snaps))]

    def _check_once(self) -> CheckResult:
        st, ad, t = self.state, self.adapter, self.table
        # B1 - snapshot nằm SAU mốc đã kiểm, theo chuỗi cha -> con (không so sánh snapshot_id).
        snaps = ad.list_snapshots(t)
        checked = st.get_checked_snapshot(t)
        ids = [s.id for s in snaps]
        if checked is None or checked not in ids:
            msg = (
                "Chưa khởi tạo mốc đã kiểm (chạy Reset)"
                if checked is None
                else f"Mốc đã kiểm {checked} không còn trong chuỗi snapshot của {t}"
            )
            st.log_event("B1", msg)
            return CheckResult(message=msg)
        start = ids.index(checked) + 1
        new = snaps[start:]
        if not new:
            st.log_event("B1", "Không có snapshot mới")
            return CheckResult(message="Không có snapshot mới")
        st.log_event(
            "B1", f"{len(new)} snapshot mới sau mốc {checked}: {', '.join(str(s.id) for s in new)}"
        )

        result = CheckResult()
        reports = st.list_reports()
        for offset, s in enumerate(new):
            seq = start + offset
            prev = ids[seq - 1]
            result.processed.append(self._check_snapshot(s.id, prev, seq, reports))
        result.message = f"Đã kiểm {len(new)} snapshot"
        return result

    def _check_snapshot(
        self, sid: int, prev: int, seq: int, reports: list[Report]
    ) -> SnapshotResult:
        st, ad, t = self.state, self.adapter, self.table
        # B2 - dòng thay đổi (ảnh sau) giữa prev(S) và S; so danh sách cột để bắt drift cấu trúc.
        rows = ad.changed_rows(t, prev, sid)
        structural = detect_structural(ad.table_columns(t, prev), ad.table_columns(t, sid))
        st.log_event("B2", f"Snapshot {sid}: {len(rows)} dòng mới/bị đổi so với {prev}")

        # B3 - gắn nhãn drift.
        det = detect(rows, st.get_profiles(), self.contract)
        labels = ([structural] if structural else []) + det.labels
        res = SnapshotResult(sid, seq, "drift" if labels else "clean", len(rows), labels)
        if not labels:
            note = det.note or "sạch"
            if det.insufficient:
                res.status = "thieu_du_lieu"
            st.log_event("B3", f"Snapshot {sid}: không có drift ({note}) → nhảy tới B7")
        else:
            desc = "; ".join(
                f"{DRIFT_TYPE_VI[lb.drift_type]} trên {lb.column or 'cả bảng'}"
                + (f" (k={lb.k:g})" if lb.k else "")
                for lb in labels
            )
            st.log_event("B3", f"Snapshot {sid}: {desc}")

            # B4 - kết luận cho mỗi báo cáo bằng phân tích SQL (không chạy lại báo cáo).
            decisions = decide.decide(labels, reports, t)
            for d in decisions:
                summary = ", ".join(f"{v.report_id}={v.verdict.vi}" for v in d.verdicts)
                st.log_event("B4", f"{DRIFT_TYPE_VI[d.group.drift_type]}: {summary}")

            # B5 + B6 trong MỘT giao dịch sổ sách: chết giữa chừng thì không còn hồ sơ nào của S
            # (lần sau làm lại từ đầu), không bao giờ có hồ sơ mà chưa ghim.
            protect: set[int] = set()
            with st.transaction():
                self._b5_b6(decisions, reports, sid, prev, seq, res, protect, rows)
            for snap in sorted(protect):
                self._protect(snap)

        # B7 - đóng dấu ĐÃ KIỂM. Chỉ đến đây khi B5, B6 đã xong.
        st.set_checked_snapshot(t, sid)
        st.record_snapshot(
            t,
            sid,
            seq,
            res.status,
            len(rows),
            det.note if not labels else f"{len(labels)} nhãn drift",
        )
        st.log_event("B7", f"Mốc đã kiểm = {sid}")

        # B8 - tự kiểm lại đúng các dòng nghi lỗi của mỗi hồ sơ đang chờ (SPEC 3.2 mục 10).
        res.released = self._b8_recheck(sid, seq)

        # B8b - hết hạn giữ (mục 11.1). Sau B8: hồ sơ vừa tự đóng ở S thì không còn cho_duyet.
        res.expired = self._b8b_expire(seq, reports)
        return res

    def _b8_recheck(self, sid: int, seq: int) -> list[int]:
        """Mọi hồ sơ 'cho_duyet' (trừ structural) mở ở snapshot trước S: đọc lại các dòng trong row_keys
        tại S; mọi dòng đã sạch hoặc đã bị xóa thì hồ sơ 'tu_dong_sach' và gỡ ghim (cả nhóm).

        Không dựa vào việc S sạch: S sạch chỉ nói các dòng MỚI của S không có drift. Nguồn chỉ sửa một
        phần, sửa nhầm hệ số, hay chỉ sửa code mà quên sửa dòng cũ thì hồ sơ vẫn mở, báo cáo vẫn giữ.
        """
        st, ad, t = self.state, self.adapter, self.table
        seen = {r["snapshot_id"]: r["seq"] for r in st.list_snapshots_seen(t)}
        released: list[int] = []
        profiles = st.get_profiles()
        for inc in st.list_incidents():
            if (
                inc.status != "cho_duyet"
                or inc.table_name != t
                or inc.drift_type is DriftType.STRUCTURAL
                or not inc.row_keys
                or seen.get(inc.snapshot_id, seq) >= seq
            ):
                continue
            sql = resolve.recheck_sql(inc, self.contract)
            now = ad.run_sql_at(sql, t, sid)
            then = self._then(inc, sql) if inc.drift_type is DriftType.UNIT_CHANGE else None
            chk = resolve.check_rows(inc, now, profiles, self.contract, then)
            if not chk.ok:
                st.log_event(
                    "B8", f"Hồ sơ #{inc.incident_id}: {chk.summary} ở snapshot {sid} → vẫn giữ"
                )
                continue
            st.update_incident(
                inc.incident_id, status="tu_dong_sach", fix_snapshot=sid, closed_at=_now()
            )
            st.log_event(
                "B8",
                f"Hồ sơ #{inc.incident_id}: mọi dòng nghi lỗi đã sạch hoặc đã bị xóa ở snapshot "
                f"{sid} ({chk.summary}) → tự đóng",
            )
            self.release_incident(inc.incident_id, f"dữ liệu nguồn đã sạch ở snapshot {sid}")
            released.append(inc.incident_id)
        if not released:
            st.log_event("B8", "Không có hồ sơ nào tự đóng")
        return released

    def _then(self, inc: Incident, sql: str) -> list[dict]:
        if inc.incident_id not in self._rows_then:
            self._rows_then[inc.incident_id] = self.adapter.run_sql_at(
                sql, self.table, inc.snapshot_id
            )
        return self._rows_then[inc.incident_id]

    def hold_limit(self, report: Report) -> float:
        n = report.hold_max_batches
        return self.hold_max_default if n is None else n

    def _b8b_expire(self, seq: int, reports: list[Report]) -> list[str]:
        st = self.state
        expired: list[str] = []
        units: dict[str, list[Report]] = {}
        for r in reports:
            units.setdefault(
                f"nhom:{r.group_id}" if r.group_id else f"bc:{r.report_id}", []
            ).append(r)

        def pending(iid: int) -> bool:
            inc = st.get_incident(iid)
            return inc is not None and inc.status == "cho_duyet"

        for members in units.values():
            pins = {r.report_id: st.get_pin(r.report_id) for r in members}
            for pin in decide.expire_holds(members, pins, seq, self.hold_limit, pending):
                old = pins[pin.report_id]
                st.set_pin(pin)
                expired.append(pin.report_id)
                if old is not None and old.snapshot_id is not None:
                    self._unprotect_if_unused(old.snapshot_id)
                n = self.hold_limit(next(r for r in members if r.report_id == pin.report_id))
                st.log_event(
                    "B8b",
                    f"{pin.report_id}: đã giữ {seq - (pin.pinned_seq or seq)} lô (hạn {n:g}) mà hồ sơ "
                    f"{pin.incident_ids} chưa được xử lý → chuyển Tạm giữ sang Cảnh báo",
                )
        if not expired:
            st.log_event("B8b", "Không có ghim nào hết hạn giữ")
        return expired

    def _b5_b6(
        self,
        decisions,
        reports: list[Report],
        sid: int,
        prev: int,
        seq: int,
        res,
        protect: set[int],
        rows: list[dict],
    ) -> None:
        st, t = self.state, self.table
        by_id = {r.report_id: r for r in reports}
        profiles = st.get_profiles()
        checked = st.get_checked_snapshot(t)
        # Hồ sơ của S đã ghi ở lần chạy trước (chết sau B6, trước B7): dùng lại, không tạo trùng.
        existing = {
            (i.drift_type, tuple(sorted(i.columns))): i.incident_id
            for i in st.list_incidents()
            if i.table_name == t and i.snapshot_id == sid
        }
        for d in decisions:
            # B5 - ghi hồ sơ (unit_change cùng k đã gộp thành một nhóm) và kết luận.
            key = (d.group.drift_type, tuple(sorted(d.group.columns)))
            iid = existing.get(key)
            if iid is None:
                inc = decide.make_incident(d, t, sid, prev, _now())
                inc.row_keys = resolve.suspect_rows(rows, d.group.labels, profiles, self.contract)
                iid = st.add_incident(inc)
                for v in d.verdicts:
                    st.add_verdict(iid, v)
                st.log_event(
                    "B5",
                    f"Hồ sơ #{iid} ({DRIFT_TYPE_VI[d.group.drift_type]}, mức {'Khẩn' if d.priority == 'khan' else 'Thấp'}),"
                    f" ảnh hưởng: {', '.join(d.affected) or 'không báo cáo nào'};"
                    f" {len(inc.row_keys)}/{len(rows)} dòng nghi lỗi",
                )
                if not inc.row_keys:
                    st.log_event(
                        "B5",
                        f"Hồ sơ #{iid}: không chọn được dòng nghi lỗi nào → không tự đóng được, "
                        "chỉ Thả hoặc hết hạn giữ",
                    )
            else:
                st.log_event(
                    "B5", f"Hồ sơ #{iid} của snapshot {sid} đã có từ lần chạy trước, dùng lại"
                )
            res.incident_ids.append(iid)

            # B6 - ghim các báo cáo bị ảnh hưởng theo chính sách chủ báo cáo.
            for rid in d.affected:
                old = st.get_pin(rid)
                pin = decide.next_pin(old, by_id[rid], iid, checked, seq)
                st.set_pin(pin)
                if pin.state == "hold" and pin.snapshot_id is not None:
                    protect.add(pin.snapshot_id)
                kept = " (giữ snapshot cũ)" if old is not None else ""
                expired = (
                    " (đã hết hạn giữ, giữ nguyên Cảnh báo)" if pin.reason == "het_han" else ""
                )
                st.log_event(
                    "B6",
                    f"{rid}: {'Tạm giữ tại snapshot ' + str(pin.snapshot_id) if pin.state == 'hold' else 'Cảnh báo'}{kept}{expired}",
                )

        # B6 (mục 9.1) - nhóm nhất quán: một báo cáo hold thì cả nhóm giữ ở cùng snapshot.
        groups: dict[str, list[Report]] = {}
        for r in reports:
            if r.group_id:
                groups.setdefault(r.group_id, []).append(r)
        for gid, members in groups.items():
            pins = {r.report_id: st.get_pin(r.report_id) for r in members}
            for pin in decide.group_hold(members, pins, self._earliest):
                st.set_pin(pin)
                if pin.snapshot_id is not None:
                    protect.add(pin.snapshot_id)
                st.log_event(
                    "B6",
                    f"{pin.report_id}: Tạm giữ theo nhóm {gid} tại snapshot {pin.snapshot_id}, hồ sơ {pin.incident_ids}",
                )

    def _earliest(self, snaps: list[int]) -> int:
        seq = {r["snapshot_id"]: r["seq"] for r in self.state.list_snapshots_seen(self.table)}
        return min(snaps, key=lambda s: seq.get(s, 10**12))

    # ---- gỡ ghim -----------------------------------------------------------------------------
    def release_incident(self, incident_id: int, reason: str) -> list[str]:
        """Xóa incident_id khỏi mọi ghim; ghim rỗng thì xóa dòng ghim (B8 tự động, và Thả)."""
        st = self.state
        freed: list[str] = []
        for pin in st.list_pins():
            if incident_id not in pin.incident_ids:
                continue
            nxt = decide.release(pin, incident_id)
            if nxt is None:
                st.delete_pin(pin.report_id)
                freed.append(pin.report_id)
                if pin.snapshot_id is not None:
                    self._unprotect_if_unused(pin.snapshot_id)
                st.log_event("B8", f"{pin.report_id}: gỡ ghim (hồ sơ #{incident_id}, {reason})")
            else:
                st.set_pin(nxt)
                st.log_event(
                    "B8",
                    f"{pin.report_id}: bỏ hồ sơ #{incident_id} khỏi ghim, vẫn còn {nxt.incident_ids}",
                )
        return freed

    def _protect(self, snapshot_id: int) -> None:
        fn = getattr(self.adapter, "protect_snapshot", None)
        if fn is not None:
            try:
                fn(self.table, snapshot_id)
            except Exception as e:  # noqa: BLE001 - bảo vệ là phòng hờ, không chặn vòng kiểm
                self.state.log_event("B6", f"Không gắn được tag bảo vệ snapshot {snapshot_id}: {e}")

    def _unprotect_if_unused(self, snapshot_id: int) -> None:
        if any(p.snapshot_id == snapshot_id for p in self.state.list_pins()):
            return
        fn = getattr(self.adapter, "release_snapshot", None)
        if fn is not None:
            try:
                fn(self.table, snapshot_id)
            except Exception as e:  # noqa: BLE001
                self.state.log_event("B8", f"Không gỡ được tag bảo vệ snapshot {snapshot_id}: {e}")

    # ---- tiện ích cho giao diện --------------------------------------------------------------
    def missing_batches(self, pin: Pin | None) -> int:
        """Số snapshot đã kiểm nằm sau snapshot đang ghim ('số lô bị thiếu')."""
        if pin is None or pin.snapshot_id is None:
            return 0
        seen = {r["snapshot_id"]: r["seq"] for r in self.state.list_snapshots_seen(self.table)}
        checked = self.state.get_checked_snapshot(self.table)
        if pin.snapshot_id not in seen or checked not in seen:
            return 0
        return seen[checked] - seen[pin.snapshot_id]
