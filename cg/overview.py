"""ContractGate trong một trang. Đọc file này trước; mỗi dòng có chú thích chỉ tới file chi tiết của bước đó.

Hệ thống (SPEC §1): dữ liệu chảy theo lô dưới dạng nhật ký CDC. Thỉnh thoảng một cột bị drift ngữ nghĩa. Sau mỗi lô,
ContractGate quyết định mỗi báo cáo SQL hiển thị gì:

    full   báo cáo không đọc cột lỗi              → số hiện tại đầy đủ
    pass   mọi cách hiểu cho kết quả gần như nhau  → số hiện tại, kèm khoảng [min, max]
    clean  biết chắc dòng nào lỗi                  → số trên khung nhìn sạch (hoàn tác giá trị lỗi)
    pin    không chắc dòng nào lỗi                 → số ở lô sạch cuối cùng
    warn   chủ báo cáo chọn chỉ cảnh báo           → số hiện tại, kèm cờ

Luật chọn chế độ ở `gate/decide.py::decide_core`. Để đánh giá, mỗi lần chạy sinh hai luồng cùng seed: luồng sạch
(đáp án) và luồng bẩn (có drift). Thí nghiệm có ba tầng, tương ứng ba hàm dưới đây:

    run_all       mọi cấu hình × seed  → chạy, rồi replay, rồi gộp chỉ số       (`cg run-all`)
    run_one       một cấu hình × seed  → lặp `simulate_batch` qua mọi lô, ghi log (`cg run`)
    replay_seed   log của một seed     → dựng lại 10 chiến lược, tính chỉ số     (`cg replay`)

Ngoài ba tầng này: `cg plot`, `cg report` (bench/plots.py, bench/report.py) đọc chỉ số đã gộp; `cg load-trino`,
`cg serve-trino` (engines/trino.py) chạy lại cùng logic trên Trino + Iceberg (M7). Bản đồ đầy đủ: ARCHITECTURE.md.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pandas as pd

from cg.bench.metrics import summarize
from cg.bench.replay import DEFAULT_COMBO, STRATEGIES, Replayer, RunLog, all_combos, run_metrics
from cg.bench.run import RunRecorder, is_done, run_dir
from cg.bench.sim import BatchState, PhaseClock, Simulation, stream_cache_dir
from cg.config import Config, load_config
from cg.gen.initial import _AUTO
from cg.reports.registry import load_reports


# ---- 1. Hệ thống: một lô -----------------------------------------------------------------------------------------
def simulate_batch(sim: Simulation, B: int) -> BatchState:
    """Một lô của hệ thống được thử (SPEC §10.2). Chưa chạy báo cáo: việc đó ở `run_one`."""
    clock = PhaseClock()
    with clock("gen"):
        # gen/: thao tác nghiệp vụ → áp lên hai luồng → chèn drift vào luồng bẩn → nhãn thật; ghi *_log (§5)
        events = sim.generate(B)
    with clock("detect"):
        # detect/: bộ phát hiện đánh dấu sự kiện nghi lỗi, mở sự cố (§7)
        suspects = sim.detect(B, events)
    with clock("apply"):
        # state/incremental.py: cập nhật trạng thái tăng dần cur, lastclean, replay (§6.2, §6.4)
        sim.apply(B, events, suspects)
    with clock("detect"):
        # detect/base.py: đóng sự cố khi dữ liệu đã sạch (§7.1)
        incidents = sim.detector.after_apply(B, sim.con)
        # bench/sim.py: lỗi lan rộng, phần dư của mỗi khung nhìn sạch
        stats = sim.incident_stats(incidents)
    return BatchState(B, incidents, suspects, stats, dict(clock.seconds))


# ---- 2. Một lần chạy: một cấu hình × một seed --------------------------------------------------------------------
def run_one(
    cfg: Config, seed: int, runs: Path = Path("runs"), quiet: bool = True, cache_dir=_AUTO
) -> Path:
    """`cg run` (SPEC §10): mọi lô, mọi báo cáo trên mọi biến thể cần thiết → runs/<id>/seed=<s>/.

    Cổng chưa quyết định ở đây: kết quả của mọi biến thể được ghi lại, để replay dựng lại mọi chiến lược và mọi
    mức tham số mà không chạy lại. Có cache luồng (§10.4) thì sự kiện và kết quả truth/full nạp từ cache.
    """
    started = time.perf_counter()
    stream_cache = stream_cache_dir(cfg, seed, cache_dir)
    # bench/sim.py: nạp lô 0, dựng bộ sinh luồng (hoặc cache) và bộ phát hiện
    with Simulation(cfg, seed, stream_cache=stream_cache, cache_dir=cache_dir) as sim:
        # bench/run.py: chạy báo cáo và gom đầu ra; reports/*.yaml: 16 báo cáo
        rec = RunRecorder(sim, load_reports(cfg.reports), started)
        for B in range(cfg.n_batches + 1):
            # ↑ một lô của hệ thống
            st = simulate_batch(sim, B)
            # sự cố đang mở và vừa đóng, đánh dấu dòng so với nhãn thật, thời gian
            rec.record_batch(B, st)
            # mọi báo cáo trên truth, full; báo cáo ứng viên thêm khung nhìn sạch và giả thuyết
            rec.run_reports(B, st)
            if not quiet and B % 10 == 0:
                elapsed = time.perf_counter() - started
                print(f"[{cfg.id} seed={seed}] lô {B}/{cfg.n_batches} ({elapsed:.1f}s)", flush=True)
        # 6 file đầu ra (§10.3)
        return rec.write(run_dir(runs, cfg.id, seed), stream_cache)


# ---- 3. Replay: dựng lại chiến lược từ log -----------------------------------------------------------------------
def replay_seed(log: RunLog, combos=None, trace=True) -> tuple[list[dict], pd.DataFrame]:
    """Mọi tổ hợp tham số × chiến lược cho một seed → dòng metrics (+ vết từng lô) (SPEC §11).

    `trace = True` ghi vết ở tham số mặc định; truyền một tổ hợp (tuple) để ghi vết của tổ hợp đó; False để bỏ.
    """
    trace_combo = DEFAULT_COMBO if trace is True else (trace or None)
    # bench/replay.py: ghi nhớ quyết định của cổng giữa các tổ hợp tham số
    rp = Replayer(log)
    rows: list[dict] = []
    traces: list[dict] = []
    # combo = (tau, refresh_every, batch_fp, batch_fn, hyp_set, max_hold), §11.1
    for combo in all_combos() if combos is None else combos:
        # nothing, alert_only, cb_single, cb_branch, pin_only, gate_*, lin_clean, hyp_pin (§11.2)
        for strategy in STRATEGIES:
            # mỗi lô, mỗi báo cáo đang hiện gì (cổng: gate/decide.py::decide_core)
            shown = rp.play(strategy, combo)
            # err_mean, unnecessary_holds, wrong_unlabeled, … (§11.4)
            rows += rp.metrics(shown, strategy, combo)
            if trace_combo is not None and combo == trace_combo:
                traces += rp.trace(shown, strategy)
    # chỉ số không theo chiến lược: đánh dấu dòng, chi phí, dung lượng
    rows += run_metrics(log)
    return rows, pd.DataFrame(traces)


def replay_config(cfg_dir: Path, jobs: int = 1, force: bool = False) -> Path:
    """`cg replay`: replay mọi seed của một cấu hình → runs/<config_id>/metrics.csv.

    Seed đã có metrics.parquet mới hơn log thì bỏ qua; `force` replay lại cả seed đó (khi mã replay đổi).
    """
    seeds = sorted(p for p in Path(cfg_dir).glob("seed=*") if (p / "results.parquet").exists())
    todo = [
        str(p)
        for p in seeds
        if force
        or not (p / "metrics.parquet").exists()
        or (p / "metrics.parquet").stat().st_mtime < (p / "results.parquet").stat().st_mtime
    ]
    for _ in _map(_replay_one, todo, jobs):
        pass
    frames = [pd.read_parquet(p / "metrics.parquet") for p in seeds]
    out = Path(cfg_dir) / "metrics.csv"
    pd.concat(frames, ignore_index=True).to_csv(out, index=False)
    return out


def _replay_one(seed_dir: str) -> str:
    d = Path(seed_dir)
    rows, trace = replay_seed(RunLog(d))
    pd.DataFrame(rows).to_parquet(d / "metrics.parquet", index=False)
    if len(trace):
        trace.to_parquet(d / "trace.parquet", index=False)
    return seed_dir


# ---- 4. Thí nghiệm: mọi cấu hình × seed --------------------------------------------------------------------------
def run_all(
    configs: Path,
    runs: Path,
    jobs: int = 4,
    sf: float | None = None,
    n_batches: int | None = None,
    n_seeds: int | None = None,
) -> None:
    """`cg run-all` (SPEC §12): chạy mọi cấu hình × seed (bỏ qua lần chạy đã đủ file), rồi replay và gộp chỉ số."""
    tasks, ids = [], []
    # configs/*.yaml: sinh bằng `cg gen-configs` (bench/configs.py)
    for p in sorted(Path(configs).glob("*.yaml")):
        cfg = load_config(p)
        ids.append(cfg.id)
        seeds = cfg.seeds[:n_seeds] if n_seeds else cfg.seeds
        tasks += [(str(p), s, Path(runs), sf, n_batches) for s in seeds]
    tasks.sort(key=_task_order)
    os.environ.setdefault("CG_DUCKDB_THREADS", str(max(1, (os.cpu_count() or jobs) // jobs)))
    print(
        f"{len(tasks)} lần chạy, {jobs} tiến trình × {os.environ['CG_DUCKDB_THREADS']} luồng DuckDB",
        flush=True,
    )
    t0 = time.perf_counter()
    for i, (cid, seed, sec, msg) in enumerate(_map(_run_task, tasks, jobs, per_child=4), 1):
        print(
            f"[{i}/{len(tasks)} {time.perf_counter() - t0:7.0f}s] {cid} seed={seed} {sec:6.1f}s {msg}",
            flush=True,
        )
    for cid in ids:
        # ↑ replay mọi seed của cấu hình
        replay_config(Path(runs) / cid, jobs)
        # bench/metrics.py: trung bình + KTC 95% → metrics_summary.csv
        summarize(Path(runs) / cid)
        print(f"replay + metrics: {cid}", flush=True)


def _task_order(task) -> tuple:
    """Cấu hình tạo cache luồng (bộ phát hiện mặc định) chạy trước, để các cấu hình chỉ khác bộ phát hiện dùng lại
    cache (§10.4); trong mỗi nhóm, lần chạy dài (nhiều lô) xếp trước để các tiến trình xong gần cùng lúc."""
    c = load_config(task[0])
    det = c.detector
    default_det = det.kind == "oracle" and det.event_precision == 1 and det.event_recall == 1
    return (not default_det, -c.n_batches, task[0], task[1])


def _run_task(args) -> tuple[str, int, float, str]:
    path, seed, runs, sf, n_batches = args
    cfg = load_config(path)
    if sf is not None:
        cfg.sf = sf
    if n_batches is not None:
        cfg.n_batches = n_batches
    if is_done(run_dir(runs, cfg.id, seed)):
        return cfg.id, seed, 0.0, "đã có"
    t = time.perf_counter()
    try:
        run_one(cfg, seed, runs)
    except Exception as e:  # noqa: BLE001 - ghi lỗi của một lần chạy, các lần khác vẫn chạy tiếp
        return cfg.id, seed, time.perf_counter() - t, f"LỖI: {type(e).__name__}: {e}"
    return cfg.id, seed, time.perf_counter() - t, "xong"


def _map(fn, items: list, jobs: int, per_child: int | None = None):
    """`fn` trên từng phần tử, trả kết quả ngay khi xong (để in tiến độ). jobs > 1: nhiều tiến trình, mỗi tiến
    trình một kết nối DuckDB riêng."""
    if jobs <= 1 or len(items) <= 1:
        yield from map(fn, items)
        return
    import multiprocessing as mp

    with mp.get_context("spawn").Pool(min(jobs, len(items)), maxtasksperchild=per_child) as pool:
        yield from pool.imap_unordered(fn, items)
