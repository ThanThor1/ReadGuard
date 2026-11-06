"""Mô phỏng một lần chạy: sinh lô → ghi log → bộ phát hiện → áp lô lên cur/lastclean (SPEC §10.2).

Dùng chung cho `bench/run.py` (thí nghiệm, kèm chạy báo cáo) và cho test (không chạy báo cáo).
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field

import duckdb
import pyarrow as pa

from cg import schema as S
from cg.config import Config
from cg.detect.base import Incident
from cg.detect.oracle import OracleDetector
from cg.detect.rules import RulesDetector
from cg.gen.initial import load_initial
from cg.gen.streams import BatchEvents, StreamGenerator, write_log
from cg.state.incremental import apply_batch
from cg.state.views import create_static_views

SUS_SCHEMA = pa.schema([("table_name", pa.string()), ("_lsn", pa.int64()),
                        ("column_name", pa.string()), ("incident_id", pa.string())])


def make_detector(cfg: Config, seed: int):
    if cfg.detector.kind == "oracle":
        return OracleDetector(cfg, seed)
    if cfg.detector.kind == "rules":
        return RulesDetector()
    raise ValueError(f"detector.kind không hợp lệ: {cfg.detector.kind}")


@dataclass
class BatchState:
    batch: int
    incidents: list[Incident]
    suspects: pa.Table
    stats: dict[str, tuple[bool, int]]  # incident_id -> (widespread, n_suspect_cur)
    timing: dict[str, float] = field(default_factory=dict)


class Simulation:
    def __init__(self, cfg: Config, seed: int, con=None) -> None:
        self.cfg = cfg
        self.seed = seed
        self.con = con or duckdb.connect()
        # Chạy song song nhiều tiến trình (run-all): mỗi kết nối chỉ dùng phần luồng của nó.
        threads = os.environ.get("CG_DUCKDB_THREADS")
        if threads:
            self.con.execute(f"SET threads = {int(threads)}")
        t = time.perf_counter()
        self.info = load_initial(self.con, cfg.sf)
        self.gen = StreamGenerator(self.con, cfg, seed, self.info)
        self.detector = make_detector(cfg, seed)
        create_static_views(self.con)
        self.init_seconds = time.perf_counter() - t

    def step(self, b: int) -> BatchState:
        con, timing = self.con, {}
        t = time.perf_counter()
        if b == 0:
            ev = None
            events_df = None
        else:
            ev: BatchEvents = self.gen.batch(b)
            write_log(con, ev)
            events_df = ev.events["dirty"]["lineitem"].to_pandas()
        timing["gen"] = time.perf_counter() - t

        t = time.perf_counter()
        import pandas as pd

        _, sus_df = self.detector.observe(
            b, events_df if events_df is not None else pd.DataFrame(columns=["_lsn", "_op"]), con)
        sus = pa.Table.from_pandas(sus_df, schema=SUS_SCHEMA, preserve_index=False)
        if sus.num_rows:
            con.register("_reg_sus", sus)
            con.execute("INSERT INTO suspect_events SELECT * FROM _reg_sus")
            con.unregister("_reg_sus")
        timing["detect"] = time.perf_counter() - t

        t = time.perf_counter()
        if ev is not None:
            apply_batch(con, "clean", b, ev.events["clean"])
            apply_batch(con, "dirty", b, ev.events["dirty"], sus)
        timing["apply"] = time.perf_counter() - t

        t = time.perf_counter()
        incidents = self.detector.after_apply(b, con)
        stats = self.incident_stats(incidents)
        timing["detect"] += time.perf_counter() - t
        return BatchState(b, incidents, sus, stats, timing)

    def incident_stats(self, incidents: list[Incident]) -> dict[str, tuple[bool, int]]:
        out = {}
        if not incidents:
            return out
        total = self.con.execute("SELECT COUNT(*) FROM dirty_cur_lineitem").fetchone()[0]
        for inc in incidents:
            n = self.con.execute(
                f"SELECT COUNT(*) FROM dirty_cur_lineitem WHERE {S.sus_col(inc.column)}"
            ).fetchone()[0]
            # Lỗi lan rộng (§7.1): hơn một nửa số dòng hiện tại nghi lỗi ở cột của sự cố.
            out[inc.incident_id] = (total > 0 and n / total > 0.5, int(n))
        return out
