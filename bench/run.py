"""Chạy báo cáo trên các biến thể và ghi đầu ra parquet của một lần chạy (SPEC §10.2, §10.3).

Vòng lặp theo lô nằm ở `bench/overview.py::run_one`; file này lo hai việc của mỗi lô:
- `RunRecorder.run_reports`: mọi báo cáo chạy trên `truth` và `full`; báo cáo ứng viên (đọc cột của một sự cố đang
  mở) chạy thêm ba khung nhìn sạch và mọi giả thuyết, để replay (§11) dựng lại được mọi chiến lược mà không chạy lại;
- `RunRecorder.record_batch` và `write`: gom sự cố, đánh dấu dòng, thời gian, rồi ghi vào
  `runs/<config_id>/seed=<s>/`: results.parquet, incidents.parquet, marking.parquet, timing.parquet, storage.json,
  config.yaml.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path

import pandas as pd

from bench.config import dump_config
from bench.sim import Simulation, cache_ready, variant_schema, write_stream_cache
from readguard import schema as S
from readguard.clock import PhaseClock
from readguard.detect.base import NO_STATS, Incident, IncidentStats
from readguard.engines.duck import run_report_json
from readguard.gate.lineage import columns_read, tables_read
from readguard.overview import BatchState
from readguard.state.views import CLEAN_VARIANTS

OUTPUT_FILES = [
    "results.parquet",
    "incidents.parquet",
    "marking.parquet",
    "timing.parquet",
    "storage.json",
    "config.yaml",
]
INCIDENT_COLS = [
    "batch",
    "incident_id",
    "column",
    "drift_type",
    "start_batch",
    "end_batch",
    "certainty",
    "params_json",
    "widespread",
    "n_suspect_cur",
    "residual",
    "residual_drop",
    "residual_event",
]


def run_dir(runs: Path, cfg_id: str, seed: int) -> Path:
    return Path(runs) / cfg_id / f"seed={seed}"


def is_done(out: Path) -> bool:
    return all((out / f).exists() for f in OUTPUT_FILES)


class RunRecorder:
    """Chạy báo cáo của một lần chạy và gom mọi đầu ra cho tới khi `write`."""

    def __init__(
        self, sim: Simulation, reports: list, started: float, drop_all: bool = False
    ) -> None:
        self.sim = sim
        self.reports = reports
        self.started = started
        self.schema = S.sqlglot_schema(sim.con)
        self.reads = {r.id: columns_read(r.sql, self.schema) for r in reports}
        # Thực nghiệm 2026-11-18 (KE_HOACH_THUC_NGHIEM.md, đối chứng "loại khi ghi"): khi có sự cố mở, chạy thêm v_drop cho
        # MỌI báo cáo đọc bảng giám sát, kể cả báo cáo không đọc cột lỗi. Mặc định tắt: đầu ra cũ không đổi.
        self.drop_all = drop_all
        self.tables = {r.id: tables_read(r.sql, self.schema) for r in reports}
        self.results: list[dict] = []
        self.incidents: list[dict] = []
        self.marking: list[dict] = []
        self.timing: list[dict] = [{"batch": -1, "phase": "init", "seconds": sim.init_seconds}]

    # ---- chạy báo cáo ------------------------------------------------------------------------
    def run_reports(self, B: int, st: BatchState) -> None:
        """Mọi báo cáo trên `truth`, `full`; báo cáo ứng viên thêm khung nhìn sạch và giả thuyết (§10.2)."""
        clock = PhaseClock("run_full", "run_views", "run_hyp")
        with clock("run_full"):
            for rep in self.reports:
                self._run(rep, B, "truth")
                self._run(rep, B, "full")
        # Ở lô 0 chỉ ghi truth và full (§10.2).
        candidates = self._candidates(st.incidents) if B > 0 else {}
        for rep in self.reports:
            if rep.id not in candidates:
                continue
            with clock("run_views"):
                for variant in CLEAN_VARIANTS:
                    self._run(rep, B, variant)
            with clock("run_hyp"):
                for variant in dict.fromkeys(candidates[rep.id]):
                    self._run(rep, B, variant)
        if self.drop_all and B > 0 and st.incidents:
            for rep in self.reports:
                if rep.id not in candidates and S.MONITORED_TABLE in self.tables[rep.id]:
                    with clock("run_views"):
                        self._run(rep, B, "drop")
        self._add_timing(B, clock.seconds)

    def _candidates(self, incidents: list[Incident]) -> dict[str, list[str]]:
        """Báo cáo ứng viên → biến thể giả thuyết cần chạy (view giả thuyết do cổng tạo)."""
        cand: dict[str, list[str]] = {}
        for inc in incidents:
            # v2 (C8): view giả thuyết theo (cột, tên), để hai sự cố cùng có `keep`/`drop` không dùng
            # chung một view của cột đầu tiên.
            variants = self.sim.gate.ensure_hyp_views(inc)
            for rep in self.reports:
                if (inc.table, inc.column) in self.reads[rep.id]:
                    cand.setdefault(rep.id, []).extend(variants)
        return cand

    def _run(self, rep, B: int, variant: str) -> None:
        cached = self.sim.cached
        if cached is not None and variant in ("truth", "full"):
            js = cached.results[(rep.id, B, variant)]
        else:
            js = run_report_json(self.sim.con, variant_schema(variant), rep.sql, rep.keys)
        self.results.append(
            {"report_id": rep.id, "batch": B, "variant": variant, "result_json": js}
        )

    # ---- ghi nhận ----------------------------------------------------------------------------
    def record_batch(self, B: int, st: BatchState) -> None:
        """Sự cố đang mở và vừa đóng ở lô B, đánh dấu dòng so với nhãn thật, thời gian của các pha."""
        self._add_timing(B, st.timing)
        for inc in st.incidents:
            self.incidents.append(incident_row(B, inc, st.stats.get(inc.incident_id, NO_STATS)))
        for inc in self.sim.detector.closed:
            if inc.end_batch == B:
                self.incidents.append(incident_row(B, inc, NO_STATS))
        if B > 0:
            self.marking.extend(_marking(self.sim.con, B, st.suspects))

    def _add_timing(self, B: int, seconds: dict[str, float]) -> None:
        self.timing.extend({"batch": B, "phase": ph, "seconds": sec} for ph, sec in seconds.items())

    def write(self, out: Path, stream_cache: Path | None) -> Path:
        """Ghi 6 file đầu ra; lần chạy không dùng cache thì ghi cache luồng cho cấu hình khác dùng lại (§10.4)."""
        out.mkdir(parents=True, exist_ok=True)
        con = self.sim.con
        cols = ["report_id", "batch", "variant", "result_json"]
        pd.DataFrame(self.results, columns=cols).to_parquet(out / "results.parquet", index=False)
        inc_df = pd.DataFrame(self.incidents, columns=INCIDENT_COLS)
        inc_df["end_batch"] = inc_df["end_batch"].astype("Int64")
        inc_df.to_parquet(out / "incidents.parquet", index=False)
        pd.DataFrame(self.marking, columns=["batch", "column", "tp", "fp", "fn"]).to_parquet(
            out / "marking.parquet", index=False
        )
        total = time.perf_counter() - self.started
        self.timing.append({"batch": -1, "phase": "total", "seconds": total})
        pd.DataFrame(self.timing, columns=["batch", "phase", "seconds"]).to_parquet(
            out / "timing.parquet", index=False
        )
        (out / "storage.json").write_text(json.dumps(_storage(con), indent=2), encoding="utf-8")
        if self.sim.cached is None and stream_cache is not None and not cache_ready(stream_cache):
            write_stream_cache(con, stream_cache, self.results)
        dump_config(self.sim.cfg, out / "config.yaml")
        return out


def incident_row(B: int, inc: Incident, s: IncidentStats) -> dict:
    """Một dòng của incidents.parquet (§10.3): sự cố ở lô B kèm trạng thái của nó."""
    return {
        "batch": B,
        "incident_id": inc.incident_id,
        "column": inc.column,
        "drift_type": inc.drift_type,
        "start_batch": inc.start_batch,
        "end_batch": inc.end_batch if inc.end_batch == B else None,
        "certainty": inc.certainty,
        "params_json": json.dumps(inc.params, sort_keys=True),
        "widespread": bool(s.widespread),
        "n_suspect_cur": int(s.n_suspect_cur),
        "residual": int(s.residual),
        "residual_drop": int(s.residual_drop),
        "residual_event": int(s.residual_event),
    }


def _marking(con, b: int, sus) -> list[dict]:
    """tp, fp, fn của sự kiện nghi lỗi lô b so với nhãn thật, theo từng cột giám sát (marking.parquet)."""
    lo_hi = con.execute(
        "SELECT MIN(_lsn), MAX(_lsn) FROM dirty_lineitem_log WHERE _batch_id = ?", [b]
    ).fetchone()
    rows = []
    for c in S.MONITORED:
        s = {
            int(x)
            for x, col in zip(
                sus.column("_lsn").to_pylist(), sus.column("column_name").to_pylist(), strict=True
            )
            if col == c
        }
        t = set()
        if lo_hi[0] is not None:
            t = {
                int(r[0])
                for r in con.execute(
                    "SELECT _lsn FROM truth_events WHERE column_name = ? AND _lsn BETWEEN ? AND ?",
                    [c, lo_hi[0], lo_hi[1]],
                ).fetchall()
            }
        rows.append({"batch": b, "column": c, "tp": len(s & t), "fp": len(s - t), "fn": len(t - s)})
    return rows


def _storage(con) -> dict:
    """Dung lượng log so với trạng thái hiện tại (storage.json): số dòng và byte khi xuất parquet."""
    out = {}
    with tempfile.TemporaryDirectory() as d:
        for name in ("dirty_lineitem_log", "dirty_cur_lineitem"):
            p = os.path.join(d, f"{name}.parquet")
            con.execute(f"COPY {name} TO '{p}' (FORMAT parquet)")
            out[name] = {
                "rows": con.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0],
                "bytes": os.path.getsize(p),
            }
    out["ratio_rows"] = out["dirty_lineitem_log"]["rows"] / out["dirty_cur_lineitem"]["rows"]
    out["ratio_bytes"] = out["dirty_lineitem_log"]["bytes"] / out["dirty_cur_lineitem"]["bytes"]
    return out


# ---- dùng chung với bench/overview.py ---------------------------------------------------------------------
def simulate_batch(sim: Simulation, B: int) -> BatchState:
    """Một lô (SPEC §10.2): nguồn giả lập sinh dữ liệu, rồi sản phẩm nhận lô. Chưa chạy báo cáo: việc đó ở
    `run_one`."""
    clock = PhaseClock()
    with clock("gen"):
        # bench/gen/: thao tác nghiệp vụ → hai luồng → chèn drift vào luồng bẩn → nhãn thật; ghi nhật ký như CDC
        events = sim.generate(B)
    with clock("apply"):
        # bench/sim.py: luồng sạch (đáp án) cập nhật song song
        sim.apply_truth(B, events)
    # readguard/overview.py: sản phẩm nhận lô của luồng bẩn: phát hiện → áp lô → đóng sự cố → thống kê
    st = sim.gate.ingest(B, events.events["dirty"] if events is not None else None)
    st.timing = {
        "gen": clock.seconds["gen"],
        "detect": st.timing["detect"],
        "apply": clock.seconds["apply"] + st.timing["apply"],
    }
    return st


def _map(fn, items: list, jobs: int, per_child: int | None = None):
    """`fn` trên từng phần tử, trả kết quả ngay khi xong (để in tiến độ). jobs > 1: nhiều tiến trình, mỗi tiến
    trình một kết nối DuckDB riêng."""
    if jobs <= 1 or len(items) <= 1:
        yield from map(fn, items)
        return
    import multiprocessing as mp

    with mp.get_context("spawn").Pool(min(jobs, len(items)), maxtasksperchild=per_child) as pool:
        yield from pool.imap_unordered(fn, items)
