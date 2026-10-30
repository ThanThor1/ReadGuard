"""Vong kiem B1 -> B9 (muc 10).

Thu tu bat buoc: B5 va B6 xong TRUOC B7. Neu chuong trinh dung giua chung, bao cao chi bi giu
thua, khong bao gio doc snapshot sai chua ghim.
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

# Mot khoa cho moi thao tac doi so sach (vong kiem, Tha cua nguoi duyet): Tha va B8 cung go ghim,
# khong duoc chen giua nhau.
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
    expired: list[str] = field(default_factory=list)  # bao cao het han giu o B8b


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
        # B8: dong cua ho so tai snapshot cua ho so (bat bien) - doc mot lan, dung lai moi lo.
        self._rows_then: dict[int, list[dict]] = {}

    def clear_cache(self) -> None:
        """Khoi tao lai xoa so sach: ma ho so dem lai tu 1, dong cache theo ma cu khong con dung."""
        self._rows_then.clear()

    # ---- khoi tao (Service.khoi_tao) -----------------------------------------------------------
    def initialize(self, reports: list[Report], groups: list[ReportGroup] | None = None) -> int:
        """Hoc profile tu du lieu dang co trong bang va dat moc bang snapshot moi nhat."""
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

    # ---- vong kiem ---------------------------------------------------------------------------
    def check_once(self) -> CheckResult:
        with GATE_LOCK:
            res = self._check_once()
            # B1 "khong co snapshot moi -> dung": khong chay B9, khong ghi lai bao_cao.* thua.
            if res.processed and self.publisher is not None:
                self.publisher()
            return res

    def pending_snapshots(self) -> list[tuple[int, int, int | None]]:
        """(seq, snapshot_id, parent_id) cua cac snapshot nam SAU moc da kiem trong chuoi cha -> con."""
        snaps = self.adapter.list_snapshots(self.table)
        checked = self.state.get_checked_snapshot(self.table)
        ids = [s.id for s in snaps]
        if checked not in ids:
            return []
        i = ids.index(checked)
        return [(j, snaps[j].id, snaps[j - 1].id) for j in range(i + 1, len(snaps))]

    def _check_once(self) -> CheckResult:
        st, ad, t = self.state, self.adapter, self.table
        # B1 - snapshot nam SAU moc da kiem, theo chuoi cha -> con (khong so sanh snapshot_id).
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
        # B2 - dong thay doi (anh sau) giua prev(S) va S; so danh sach cot de bat drift cau truc.
        rows = ad.changed_rows(t, prev, sid)
        structural = detect_structural(ad.table_columns(t, prev), ad.table_columns(t, sid))
        st.log_event("B2", f"Snapshot {sid}: {len(rows)} dòng mới/bị đổi so với {prev}")

        # B3 - gan nhan drift.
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

            # B4 - ket luan cho moi bao cao bang phan tich SQL (khong chay lai bao cao).
            decisions = decide.decide(labels, reports, t)
            for d in decisions:
                summary = ", ".join(f"{v.report_id}={v.verdict.vi}" for v in d.verdicts)
                st.log_event("B4", f"{DRIFT_TYPE_VI[d.group.drift_type]}: {summary}")

            # B5 + B6 trong MOT giao dich so sach: chet giua chung thi khong con ho so nao cua S
            # (lan sau lam lai tu dau), khong bao gio co ho so ma chua ghim.
            protect: set[int] = set()
            with st.transaction():
                self._b5_b6(decisions, reports, sid, prev, seq, res, protect, rows)
            for snap in sorted(protect):
                self._protect(snap)

        # B7 - dong dau DA KIEM. Chi den day khi B5, B6 da xong.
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

        # B8 - tu kiem lai dung cac dong nghi loi cua moi ho so dang cho (SPEC 3.2 muc 10).
        res.released = self._b8_recheck(sid, seq)

        # B8b - het han giu (muc 11.1). Sau B8: ho so vua tu dong o S thi khong con cho_duyet.
        res.expired = self._b8b_expire(seq, reports)
        return res

    def _b8_recheck(self, sid: int, seq: int) -> list[int]:
        """Moi ho so 'cho_duyet' (tru structural) mo o snapshot truoc S: doc lai cac dong trong row_keys
        tai S; moi dong da sach hoac da bi xoa thi ho so 'tu_dong_sach' va go ghim (ca nhom).

        Khong dua vao viec S sach: S sach chi noi cac dong MOI cua S khong co drift. Nguon chi sua mot
        phan, sua nham he so, hay chi sua code ma quen sua dong cu thi ho so van mo, bao cao van giu.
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
        # Ho so cua S da ghi o lan chay truoc (chet sau B6, truoc B7): dung lai, khong tao trung.
        existing = {
            (i.drift_type, tuple(sorted(i.columns))): i.incident_id
            for i in st.list_incidents()
            if i.table_name == t and i.snapshot_id == sid
        }
        for d in decisions:
            # B5 - ghi ho so (unit_change cung k da gop thanh mot nhom) va ket luan.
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

            # B6 - ghim cac bao cao bi anh huong theo chinh sach chu bao cao.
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

        # B6 (muc 9.1) - nhom nhat quan: mot bao cao hold thi ca nhom giu o cung snapshot.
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

    # ---- go ghim -----------------------------------------------------------------------------
    def release_incident(self, incident_id: int, reason: str) -> list[str]:
        """Xoa incident_id khoi moi ghim; ghim rong thi xoa dong ghim (B8 tu dong, va Tha)."""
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
            except Exception as e:  # noqa: BLE001 - bao ve la phong ho, khong chan vong kiem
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

    # ---- tien ich cho giao dien --------------------------------------------------------------
    def missing_batches(self, pin: Pin | None) -> int:
        """So snapshot da kiem nam sau snapshot dang ghim ('so lo bi thieu')."""
        if pin is None or pin.snapshot_id is None:
            return 0
        seen = {r["snapshot_id"]: r["seq"] for r in self.state.list_snapshots_seen(self.table)}
        checked = self.state.get_checked_snapshot(self.table)
        if pin.snapshot_id not in seen or checked not in seen:
            return 0
        return seen[checked] - seen[pin.snapshot_id]
