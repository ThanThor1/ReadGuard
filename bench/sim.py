"""Nguồn dữ liệu giả lập của một lần chạy (SPEC §10.2): kết nối DuckDB, bộ sinh luồng, bộ phát hiện, cổng.

`Simulation` đóng vai hệ thống thật quanh ReadGuard: sinh sự kiện của lô ở hai luồng và ghi nhật ký (như nguồn
CDC), duy trì luồng sạch làm đáp án. Phần cổng là `cg.overview.ReadGuard` (`self.gate`), đúng như sản phẩm.
Thứ tự các bước trong một lô nằm ở `bench/run.py::simulate_batch` (gọi từ `bench/overview.py::run_one`).

v2 (C12, §10.4): khi có cache luồng (`bench/cache/streams/<khóa>/`), sự kiện của mỗi lô được nạp từ log đã lưu thay
vì sinh lại; luồng sạch không cần áp nữa vì kết quả `truth` cũng lấy từ cache.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import time
import warnings
from dataclasses import asdict
from pathlib import Path

import duckdb
import pandas as pd
import pyarrow as pa

from bench import BENCH_DIR
from bench.config import Config
from bench.gen.initial import _AUTO, TRUTH_COLS, default_cache_dir, load_initial
from bench.gen.streams import BatchEvents, StreamGenerator, write_log
from bench.oracle import OracleDetector
from cg import schema as S
from cg.detect.rules import RulesDetector
from cg.overview import ReadGuard
from cg.state.incremental import apply_batch
from cg.state.views import create_variant, schema_of

TRUTH_ARROW = S.arrow_schema(TRUTH_COLS)
# Biến thể đáp án: báo cáo chạy trên luồng sạch. Chỉ benchmark có (sản phẩm không biết dữ liệu đúng).
TRUTH_VIEW = "v_truth"
# Mã nguồn quyết định nội dung luồng và kết quả truth/full: đổi mã thì khóa cache đổi theo, không dùng nhầm cache cũ.
_KEY_SOURCES = [
    (BENCH_DIR.parent, "cg/schema.py"),
    (BENCH_DIR, "readguard.yaml"),
    (BENCH_DIR.parent, "cg/state/views.py"),
    (BENCH_DIR, "config.py"),
    (BENCH_DIR, "gen/*.py"),
    (BENCH_DIR, "reports/*.yaml"),
]


def variant_schema(variant: str) -> str:
    """Schema DuckDB của một biến thể: `truth` của benchmark, hoặc biến thể của sản phẩm (`cg/state/views.py`)."""
    return TRUTH_VIEW if variant == "truth" else schema_of(variant)


def make_detector(cfg: Config, seed: int):
    if cfg.detector.kind == "oracle":
        return OracleDetector(cfg, seed)
    if cfg.detector.kind == "rules":
        return RulesDetector()
    if cfg.detector.kind == "gx":
        # Luật SQL của khối checks chạy bằng Great Expectations (SPEC §7.5), cần cài cg[gx].
        from cg.detect.gx import GXDetector

        return GXDetector()
    if cfg.detector.kind == "sql":
        # Cùng luật đó chạy thẳng trên DuckDB (SPEC §7.5).
        from cg.detect.checks import SqlDetector

        return SqlDetector()
    raise ValueError(f"detector.kind không hợp lệ: {cfg.detector.kind}")


def _code_hash() -> str:
    h = hashlib.sha256()
    for root, pat in _KEY_SOURCES:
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
            TRUTH_ARROW,
        )
        return BatchEvents(b, events, tr)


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
        # Sản phẩm: cổng trên cùng kết nối, đọc luồng bẩn như đọc dữ liệu thật.
        self.gate = ReadGuard(self.con, self.detector)
        create_variant(
            self.con,
            TRUTH_VIEW,
            {
                "lineitem": f"SELECT {S.col_list('lineitem')} FROM main.clean_cur_lineitem",
                "orders": f"SELECT {S.col_list('orders')} FROM main.clean_cur_orders",
            },
        )
        self.init_seconds = time.perf_counter() - t

    def __enter__(self) -> Simulation:
        return self

    def __exit__(self, *exc) -> None:
        self.con.close()

    def generate(self, B: int) -> BatchEvents | None:
        """Sự kiện của lô B ở hai luồng (sinh mới hoặc nạp từ cache), đã ghi vào *_log và truth_events như một nguồn
        CDC. Lô 0 đã nạp sẵn: None."""
        if B == 0:
            return None
        ev: BatchEvents = self.gen.batch(B)
        write_log(self.con, ev)
        return ev

    def apply_truth(self, B: int, events: BatchEvents | None) -> None:
        """Áp lô B lên luồng sạch (đáp án). Có cache thì kết quả truth đã có sẵn, không cần duy trì luồng sạch."""
        if events is not None and self.cached is None:
            apply_batch(self.con, "clean", B, events.events["clean"])
