"""Thế giới của một lần chạy: kết nối DuckDB, bộ sinh luồng, bộ phát hiện (SPEC §10.2).

`Simulation` giữ trạng thái và cung cấp từng bước nhỏ (`generate`, `detect`, `apply`, `incident_stats`); thứ tự các
bước trong một lô nằm ở `overview.simulate_batch`. Dùng chung cho `cg run`, cho M7 (`engines/trino.py`) và cho test.

v2 (C12, §10.4): khi có cache luồng (`cache/streams/<khóa>/`), sự kiện của mỗi lô được nạp từ log đã lưu thay vì
sinh lại; luồng sạch không cần áp nữa vì kết quả `truth` cũng lấy từ cache.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import time
import warnings
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path

import duckdb
import pandas as pd
import pyarrow as pa

from cg import schema as S
from cg.config import Config
from cg.detect.base import Incident, IncidentStats, residual
from cg.detect.oracle import OracleDetector
from cg.detect.rules import RulesDetector
from cg.gen.initial import _AUTO, default_cache_dir, load_initial
from cg.gen.streams import BatchEvents, StreamGenerator, write_log
from cg.state.incremental import apply_batch
from cg.state.views import CLEAN_VARIANTS, VARIANT_SCHEMA, create_static_views

SUS_SCHEMA = S.arrow_schema(S.SUSPECT_COLS)
TRUTH_SCHEMA = S.arrow_schema(S.TRUTH_COLS)
# Mã nguồn quyết định nội dung luồng và kết quả truth/full: đổi mã thì khóa cache đổi theo, không dùng nhầm cache cũ.
_KEY_SOURCES = [
    "cg/schema.py",
    "cg/config.py",
    "cg/gen/*.py",
    "cg/state/views.py",
    "reports/*.yaml",
]


class PhaseClock:
    """Đo thời gian theo pha (`timing.parquet`, §10.3); cùng một pha đo nhiều lần thì cộng dồn."""

    def __init__(self, *phases: str) -> None:
        self.seconds: dict[str, float] = defaultdict(float, {ph: 0.0 for ph in phases})

    @contextmanager
    def __call__(self, phase: str):
        t = time.perf_counter()
        try:
            yield
        finally:
            self.seconds[phase] += time.perf_counter() - t


def make_detector(cfg: Config, seed: int):
    if cfg.detector.kind == "oracle":
        return OracleDetector(cfg, seed)
    if cfg.detector.kind == "rules":
        return RulesDetector()
    raise ValueError(f"detector.kind không hợp lệ: {cfg.detector.kind}")


def _code_hash() -> str:
    root = Path(__file__).resolve().parents[2]
    h = hashlib.sha256()
    for pat in _KEY_SOURCES:
        for p in sorted(root.glob(pat)):
            h.update(p.name.encode())
            h.update(p.read_bytes())
    return h.hexdigest()[:16]


def stream_key(cfg: Config, seed: int) -> str:
    """Khóa cache luồng (§10.4): (sf, seed, n_batches, stream, drift), cộng tập báo cáo và phiên bản mã sinh."""
    d = {
        "sf": float(cfg.sf),
        "seed": int(seed),
        "n_batches": int(cfg.n_batches),
        "stream": asdict(cfg.stream),
        "drift": asdict(cfg.drift),
        "reports": cfg.reports,
        "code": _code_hash(),
    }
    return hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()[:20]


def stream_cache_dir(cfg: Config, seed: int, cache_dir=_AUTO) -> Path | None:
    root = default_cache_dir() if cache_dir is _AUTO else cache_dir
    return None if root is None else Path(root) / "streams" / stream_key(cfg, seed)


CACHE_FILES = [f"{S.log_table(s, t)}.parquet" for s in S.STREAMS for t in S.LOGGED_TABLES] + [
    "truth_events.parquet",
    "results_truth_full.parquet",
]


def cache_ready(d: Path | None) -> bool:
    return d is not None and all((d / f).exists() for f in CACHE_FILES)


def write_stream_cache(con, d: Path, results: list[dict]) -> None:
    """Ghi log hai luồng, nhãn thật (kèm lô) và kết quả truth/full vào `d` (thư mục tạm rồi đổi tên)."""
    if cache_ready(d):
        return
    d.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=d.name + ".", dir=d.parent))
    try:
        for s in S.STREAMS:
            for t in S.LOGGED_TABLES:
                con.execute(
                    f"COPY (SELECT * FROM {S.log_table(s, t)} ORDER BY _lsn) "
                    f"TO '{tmp / f'{S.log_table(s, t)}.parquet'}' (FORMAT parquet)"
                )
        con.execute(
            "COPY (SELECT t.table_name, t._lsn, t.column_name, l._batch_id FROM truth_events t "
            "JOIN dirty_lineitem_log l USING (_lsn) ORDER BY t._lsn, t.column_name) "
            f"TO '{tmp / 'truth_events.parquet'}' (FORMAT parquet)"
        )
        tf = [r for r in results if r["variant"] in ("truth", "full")]
        pd.DataFrame(tf, columns=["report_id", "batch", "variant", "result_json"]).to_parquet(
            tmp / "results_truth_full.parquet", index=False
        )
        os.rename(tmp, d)
    except OSError:
        shutil.rmtree(tmp, ignore_errors=True)  # tiến trình khác đã ghi xong cache này


class CachedStream:
    """Thay `StreamGenerator` khi có cache: trả sự kiện của từng lô từ log đã lưu."""

    def __init__(self, con, d: Path) -> None:
        self.con = con
        for s in S.STREAMS:
            for t in S.LOGGED_TABLES:
                con.execute(
                    f"CREATE TEMP TABLE _cache_{s}_{t} AS SELECT * FROM "
                    f"read_parquet('{d / f'{S.log_table(s, t)}.parquet'}') WHERE _batch_id > 0"
                )
        con.execute(
            "CREATE TEMP TABLE _cache_truth AS SELECT * FROM "
            f"read_parquet('{d / 'truth_events.parquet'}')"
        )
        tf = pd.read_parquet(d / "results_truth_full.parquet")
        self.results = {
            (r.report_id, int(r.batch), r.variant): r.result_json
            for r in tf.itertuples(index=False)
        }

    def _arrow(self, sql: str, schema: pa.Schema) -> pa.Table:
        # DuckDB 2.0 cảnh báo bản sao thêm; bảng mỗi lô nhỏ nên chấp nhận.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            return self.con.execute(sql).to_arrow_table().cast(schema)

    def batch(self, b: int) -> BatchEvents:
        events = {
            s: {
                t: self._arrow(
                    f"SELECT * FROM _cache_{s}_{t} WHERE _batch_id = {int(b)} ORDER BY _lsn",
                    S.arrow_schema(S.log_cols(t)),
                )
                for t in S.LOGGED_TABLES
            }
            for s in S.STREAMS
        }
        tr = self._arrow(
            "SELECT table_name, _lsn, column_name FROM _cache_truth "
            f"WHERE _batch_id = {int(b)} ORDER BY _lsn, column_name",
            TRUTH_SCHEMA,
        )
        return BatchEvents(b, events, tr)


@dataclass
class BatchState:
    """Kết quả của một lô (`overview.simulate_batch`): sự cố đang mở sau lô, sự kiện nghi lỗi của lô, thống kê."""

    batch: int
    incidents: list[Incident]
    suspects: pa.Table
    stats: dict[str, IncidentStats]  # incident_id -> trạng thái sự cố ở cuối lô
    timing: dict[str, float] = field(default_factory=dict)


class Simulation:
    def __init__(
        self, cfg: Config, seed: int, con=None, stream_cache: Path | None = None, cache_dir=_AUTO
    ) -> None:
        self.cfg = cfg
        self.seed = seed
        self.con = con or duckdb.connect()
        # Chạy song song nhiều tiến trình (run-all): mỗi kết nối chỉ dùng phần luồng của nó.
        threads = os.environ.get("CG_DUCKDB_THREADS")
        if threads:
            self.con.execute(f"SET threads = {int(threads)}")
        t = time.perf_counter()
        self.info = load_initial(self.con, cfg.sf, cache_dir)
        self.cached: CachedStream | None = None
        if cache_ready(stream_cache):
            self.cached = CachedStream(self.con, stream_cache)
            self.gen = self.cached
        else:
            self.gen = StreamGenerator(self.con, cfg, seed, self.info)
        self.detector = make_detector(cfg, seed)
        self.detector.fix_batch = cfg.fix_batch
        create_static_views(self.con)
        self.init_seconds = time.perf_counter() - t

    def __enter__(self) -> Simulation:
        return self

    def __exit__(self, *exc) -> None:
        self.con.close()

    def generate(self, B: int) -> BatchEvents | None:
        """Sự kiện của lô B ở hai luồng (sinh mới hoặc nạp từ cache), đã ghi vào *_log. Lô 0 đã nạp sẵn: None."""
        if B == 0:
            return None
        ev: BatchEvents = self.gen.batch(B)
        write_log(self.con, ev)
        return ev

    def detect(self, B: int, events: BatchEvents | None) -> pa.Table:
        """Bộ phát hiện xem sự kiện bẩn của lô B, mở sự cố, trả sự kiện nghi lỗi (đã ghi vào suspect_events)."""
        dirty = (
            events.events["dirty"]["lineitem"].to_pandas()
            if events is not None
            else pd.DataFrame(columns=["_lsn", "_op"])
        )
        _, sus_df = self.detector.observe(B, dirty, self.con)
        sus = pa.Table.from_pandas(sus_df, schema=SUS_SCHEMA, preserve_index=False)
        if sus.num_rows:
            self.con.register("_reg_sus", sus)
            self.con.execute("INSERT INTO suspect_events SELECT * FROM _reg_sus")
            self.con.unregister("_reg_sus")
        return sus

    def apply(self, B: int, events: BatchEvents | None, suspects: pa.Table) -> None:
        """Áp lô B lên trạng thái tăng dần của hai luồng (luồng bẩn kèm cờ nghi lỗi)."""
        if events is None:
            return
        # Có cache thì kết quả truth đã có sẵn, không cần duy trì luồng sạch.
        if self.cached is None:
            apply_batch(self.con, "clean", B, events.events["clean"])
        apply_batch(self.con, "dirty", B, events.events["dirty"], suspects)

    def incident_stats(self, incidents: list[Incident]) -> dict[str, IncidentStats]:
        """Lỗi lan rộng và phần dư của từng khung nhìn sạch, cho mỗi sự cố đang mở (§7.1)."""
        out = {}
        if not incidents:
            return out
        total = self.con.execute("SELECT COUNT(*) FROM dirty_cur_lineitem").fetchone()[0]
        for inc in incidents:
            n = self.con.execute(
                f"SELECT COUNT(*) FROM dirty_cur_lineitem WHERE {S.sus_col(inc.column)}"
            ).fetchone()[0]
            out[inc.incident_id] = IncidentStats(
                # Lỗi lan rộng (§7.1): hơn một nửa số dòng hiện tại nghi lỗi ở cột của sự cố.
                total > 0 and n / total > 0.5,
                int(n),
                *(residual(self.con, inc, f"{VARIANT_SCHEMA[v]}.lineitem") for v in CLEAN_VARIANTS),
            )
        return out
