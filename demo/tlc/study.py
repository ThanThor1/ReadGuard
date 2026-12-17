"""Nghiên cứu trường hợp NYC TLC (M15, SPEC §22): dữ liệu thật đi qua sản phẩm, không có đáp án, không chèn lỗi.

Mỗi lô (một tuần chuyến đi) đi qua đúng đường của sản phẩm: `readguard.overview.ReadGuard` với `SqlDetector`, cấu hình
`demo/tlc/readguard.yaml`, tám hợp đồng báo cáo `demo/tlc/reports/`. Ghi lại theo từng lô: sự cố bộ phát hiện mở,
chế độ và nhãn của từng báo cáo, và số mỗi cách làm đang hiện.

Ba cách làm được so trên cùng danh sách sự cố (sau thao tác của người vận hành):

    cổng        quyết định của ReadGuard
    cb_branch   báo cáo đọc cột của sự cố đang mở giữ kết quả của lần làm mới trước khi sự cố mở
    wap_table   báo cáo đọc bảng có sự cố đang mở giữ kết quả của lần làm mới trước khi sự cố mở

Không có đáp án nên không có chỉ số sai số so với đáp án. Đo được ba thứ không cần đáp án: số cặp (báo cáo, lô) đang
hiện số cũ, độ cũ (số lô), và **độ lệch so với dữ liệu hiện tại** = deviation(số đang hiện, số trên dữ liệu đầy đủ
của lô đó). Với thay đổi hợp lệ (mã hãng mới), dữ liệu đầy đủ chính là số đúng, nên độ lệch này là cái giá của việc
cách ly nhầm một thay đổi hợp lệ.

Kịch bản người vận hành: `operator_delay = k` nghĩa là mỗi sự cố được "Xác nhận không phải lỗi" sau khi đã hiện k lô
(hiệu lực từ lô mở + k); None = không ai thao tác.
"""

from __future__ import annotations

import dataclasses
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb

from demo.tlc import data as D
from readguard import config, schema
from readguard.detect.checks import SqlDetector
from readguard.engines.duck import run_report
from readguard.gate.deviation import deviation_rows
from readguard.gate.lineage import columns_read, tables_read
from readguard.ops import actions as A
from readguard.ops.signature import flagged_values
from readguard.overview import ReadGuard
from readguard.reports.registry import Report, load_reports
from readguard.state.incremental import init_state

CONFIG = D.TLC_DIR / "readguard.yaml"
REPORTS = str(D.TLC_DIR / "reports" / "*.yaml")
STRATEGIES = ("gate", "cb_branch", "wap_table")
ACTOR = "Người vận hành"
REASON = "Thay đổi có thật ở nguồn, không phải lỗi"


@dataclass
class Row:
    """Một (báo cáo, lô) của một cách làm: đang hiện gì."""

    strategy: str
    report_id: str
    batch: int
    mode: str  # cổng: full | pass | clean | pin | warn; đối chứng: full | hold
    read_batch: int  # lô dữ liệu của số đang hiện
    dev_vs_current: float  # deviation(số đang hiện, số trên dữ liệu đầy đủ của lô này)
    label: str = ""
    incidents: tuple[str, ...] = ()
    # Thực nghiệm 2026-11-18: số đang hiện có kèm nhãn hay cảnh báo không (None ở nghiên cứu M15, không ghi).
    labeled: bool | None = None


@dataclass
class Study:
    tau: str  # "contract" (ngưỡng của hợp đồng báo cáo) | "0"
    operator_delay: int | None
    n_rows: int  # số chuyến trong mẫu
    last_batch: int
    rows: list[Row] = field(default_factory=list)
    # lô → [(mã sự cố cổng dùng, cột, kiểu lỗi, mức chắc chắn, số dòng nghi lỗi, giá trị lạ)]
    incidents: dict[int, list[tuple]] = field(default_factory=dict)
    actions: list[str] = field(default_factory=list)  # nhật ký thao tác, dạng chữ
    detector_opened: list[tuple[str, int]] = field(default_factory=list)  # (mã sự cố, lô mở)
    shown: dict[tuple[str, str, int], list[dict]] = field(default_factory=dict)
    full: dict[tuple[str, int], list[dict]] = field(default_factory=dict)


def load_contracts(tau: str) -> list[Report]:
    reps = load_reports(REPORTS)
    if tau == "0":
        reps = [dataclasses.replace(r, threshold=0.0) for r in reps]
    return reps


def run(
    sample: Path, tau: str = "contract", operator_delay: int | None = None, extra: bool = False
) -> Study:
    """Chạy cả nghiên cứu trên một file mẫu; tất định (không có lựa chọn ngẫu nhiên nào).

    `extra` (thực nghiệm 2026-11-18, KE_HOACH_THUC_NGHIEM.md mục 6): thêm hai cách xử lý `alert_only` (hiện số hiện tại
    kèm cảnh báo khi báo cáo đọc cột của sự cố) và `drop_write` (mọi báo cáo đọc bảng có sự cố hiện số trên v_drop,
    không nhãn), và ghi `labeled` cho mọi cách. Mặc định tắt: nghiên cứu M15 không đổi."""
    old = schema._cfg
    cfg = schema.use(config.load(CONFIG))
    T = cfg.monitored_table
    try:
        with tempfile.TemporaryDirectory() as tmp:
            return _run(sample, tau, operator_delay, T, Path(tmp), extra)
    finally:
        schema._cfg = old


def _run(
    sample: Path, tau: str, delay: int | None, T: str, tmp: Path, extra: bool = False
) -> Study:
    con = duckdb.connect()
    log = schema.log_table("dirty", T)
    con.execute(schema.ddl(log, schema.log_cols(T)))
    events = D.load_events(con, sample, log, schema.names(T))
    init_state(con, {T: f"(SELECT * FROM {log} WHERE _batch_id = 0)"})
    store = A.DuckActions(tmp / "actions.duckdb") if delay is not None else None
    gate = ReadGuard(con, SqlDetector(), actions=store)
    reports = load_contracts(tau)
    sch = schema.sqlglot_schema(con)
    reads = {r.id: columns_read(r.sql, sch) for r in reports}
    tables = {r.id: tables_read(r.sql, sch) for r in reports}
    n = con.execute(f"SELECT COUNT(*) FROM {log}").fetchall()[0][0]
    st_ = Study(tau, delay, int(n), max(events))
    seen_open: set[str] = set()
    requested: set[str] = set()
    hold_since: dict[tuple[str, str], int] = {}  # (cách làm, báo cáo) → lô dữ liệu đang giữ
    t0 = datetime(2025, 1, 1, tzinfo=UTC)  # mốc giờ cố định cho nhật ký thao tác (tất định)
    for B in range(st_.last_batch + 1):
        st = gate.ingest(B, None if B == 0 else {T: events[B]})
        dec = gate.decide(B, st, reports)
        for i in st.incidents:
            if i.incident_id not in seen_open:
                seen_open.add(i.incident_id)
                st_.detector_opened.append((i.incident_id, i.start_batch))
        used = st.view.incidents if st.view else st.incidents
        stats = st.view.stats if st.view else st.stats
        st_.incidents[B] = [
            (
                i.incident_id,
                i.column,
                i.drift_type,
                i.certainty,
                stats[i.incident_id].n_suspect_cur,
                tuple(
                    (st.view.derived.get(i.incident_id) if st.view else None)
                    or (flagged_values(con, i) if i.drift_type == "new_value" else [])
                ),
            )
            for i in used
        ]
        hit_cols = {(i.table, i.column) for i in used}
        hit_tabs = {i.table for i in used}
        for r in reports:
            full = run_report(con, "v_full", r.sql, r.keys)
            st_.full[(r.id, B)] = full
            d = dec[r.id]
            # Số cổng đang hiện: dữ liệu đầy đủ, khung nhìn sạch của báo cáo, hoặc kết quả của lô đã ghim.
            shown = gate.shown(r, d) if d.mode != "pin" else st_.full[(r.id, d.read_batch)]
            _add(st_, "gate", r, B, d.mode, d.read_batch, shown, full, d.label, tuple(d.incidents))
            if extra:
                st_.rows[-1].labeled = d.mode != "full"
            for strat, held in (
                ("cb_branch", bool(reads[r.id] & hit_cols)),
                ("wap_table", bool(tables[r.id] & hit_tabs)),
            ):
                key = (strat, r.id)
                if held:
                    rb = hold_since.setdefault(key, B - 1)
                    _add(st_, strat, r, B, "hold", rb, st_.full[(r.id, rb)], full)
                else:
                    hold_since.pop(key, None)
                    _add(st_, strat, r, B, "full", B, full, full)
                if extra:
                    st_.rows[-1].labeled = held
            if extra:
                hit = bool(reads[r.id] & hit_cols)
                _add(st_, "alert_only", r, B, "warn" if hit else "full", B, full, full)
                st_.rows[-1].labeled = hit
                if used and T in tables[r.id]:
                    drop = run_report(con, "v_drop", r.sql, r.keys)
                    _add(st_, "drop_write", r, B, "drop", B, drop, full)
                else:
                    _add(st_, "drop_write", r, B, "full", B, full, full)
                st_.rows[-1].labeled = False
        if store is not None:
            for iid, _col, kind, _cert, _n, values in st_.incidents[B]:
                start = int(iid.split("#")[1]) if "#" in iid else int(iid.split("@")[1])
                if iid not in requested and B >= start + delay - 1:
                    requested.add(iid)
                    act, _ = A.request(
                        store,
                        iid,
                        "accept",
                        ACTOR,
                        REASON,
                        now=t0 + timedelta(hours=B),
                        seen_values=list(values) if kind == "new_value" else None,
                    )
                    st_.actions.append(f"sau lô {B}: {A.describe(act)}")
    con.close()
    return st_


def _add(st_: Study, strat, r: Report, B, mode, rb, shown, full, label="", incs=()) -> None:
    dev = deviation_rows(shown, full, r.kind, r.keys)
    st_.rows.append(Row(strat, r.id, B, mode, rb, float(dev), label, incs))
    st_.shown[(strat, r.id, B)] = shown


def summary(st_: Study) -> dict[str, dict[str, float]]:
    """Chỉ số không cần đáp án của từng cách làm, trên các lô 1…lô cuối."""
    out = {}
    for s in STRATEGIES:
        rows = [r for r in st_.rows if r.strategy == s and r.batch >= 1]
        stale = [r for r in rows if r.read_batch < r.batch]
        touched = [r for r in rows if r.mode != "full"]
        out[s] = {
            "pairs": len(rows),
            "not_full": len(touched),
            "stale_pairs": len(stale),
            "staleness_mean": sum(r.batch - r.read_batch for r in rows) / len(rows),
            "staleness_max": max(r.batch - r.read_batch for r in rows),
            "dev_mean": sum(r.dev_vs_current for r in rows) / len(rows),
            "dev_max": max(r.dev_vs_current for r in rows),
            "reports_ever_stale": len({r.report_id for r in stale}),
        }
    return out


def mode_counts(st_: Study) -> dict[str, int]:
    """Số cặp (báo cáo, lô ≥ 1) của cổng theo chế độ."""
    out: dict[str, int] = {}
    for r in st_.rows:
        if r.strategy == "gate" and r.batch >= 1:
            out[r.mode] = out.get(r.mode, 0) + 1
    return out
