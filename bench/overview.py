"""Benchmark trong một trang. Đọc `cg/overview.py` trước (sản phẩm), rồi file này (cách đánh giá sản phẩm).

Để biết ContractGate tốt tới đâu cần đáp án, mà dữ liệu thật không có. Benchmark tự sinh dữ liệu (SPEC §5): mỗi lần
chạy sinh hai luồng cùng seed, luồng sạch (đáp án) và luồng bẩn (có drift chèn vào). ContractGate chỉ thấy luồng bẩn,
như thấy dữ liệu thật; báo cáo chạy trên luồng sạch cho đáp án `truth`. Rồi so ContractGate với các cách làm hiện có
(không làm gì, cảnh báo, circuit breaker, …) trên cùng log.

Bốn tầng, tương ứng các hàm dưới đây:

    run_all          mọi cấu hình × seed  → chạy, rồi replay, rồi gộp chỉ số          (`python -m bench run-all`)
    run_one          một cấu hình × seed  → lặp `simulate_batch` qua mọi lô, ghi log   (`python -m bench run`)
    simulate_batch   một lô               → sinh dữ liệu, rồi sản phẩm nhận lô
    replay_seed      log của một seed     → dựng lại 12 chiến lược, tính chỉ số        (`python -m bench replay`)

Sau đó `python -m bench plot`, `python -m bench report` (bench/plots.py, bench/report.py) đọc chỉ số đã gộp.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pandas as pd

from bench import BENCH_DIR
from bench.config import Config, config_reports, load_config
from bench.gen.initial import _AUTO
from bench.metrics import summarize
from bench.replay import DEFAULT_COMBO, STRATEGIES, Replayer, RunLog, all_combos, run_metrics
from bench.run import RunRecorder, is_done, run_dir
from bench.sim import Simulation, stream_cache_dir
from cg.clock import PhaseClock
from cg.overview import BatchState

RUNS = BENCH_DIR / "runs"


# ---- 1. Một lô ---------------------------------------------------------------------------------------------------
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
    # cg/overview.py: sản phẩm nhận lô của luồng bẩn: phát hiện → áp lô → đóng sự cố → thống kê
    st = sim.gate.ingest(B, events.events["dirty"] if events is not None else None)
    st.timing = {
        "gen": clock.seconds["gen"],
        "detect": st.timing["detect"],
        "apply": clock.seconds["apply"] + st.timing["apply"],
    }
    return st


# ---- 2. Một lần chạy: một cấu hình × một seed --------------------------------------------------------------------
def run_one(cfg: Config, seed: int, runs: Path = RUNS, quiet: bool = True, cache_dir=_AUTO) -> Path:
    """`python -m bench run` (SPEC §10): mọi lô, mọi báo cáo trên mọi biến thể cần thiết → runs/<id>/seed=<s>/.

    Cổng chưa quyết định ở đây: kết quả của mọi biến thể được ghi lại, để replay dựng lại mọi chiến lược và mọi
    mức tham số mà không chạy lại. Có cache luồng (§10.4) thì sự kiện và kết quả truth/full nạp từ cache.
    """
    started = time.perf_counter()
    stream_cache = stream_cache_dir(cfg, seed, cache_dir)
    # bench/sim.py: nạp lô 0, dựng bộ sinh luồng (hoặc cache) và bộ phát hiện
    with Simulation(cfg, seed, stream_cache=stream_cache, cache_dir=cache_dir) as sim:
        # bench/run.py: chạy báo cáo và gom đầu ra; bench/reports/*.yaml: 16 báo cáo
        rec = RunRecorder(sim, config_reports(cfg), started)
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
def replay_seed(
    log: RunLog, combos=None, trace=True, coverage: list | None = None
) -> tuple[list[dict], pd.DataFrame]:
    """Mọi tổ hợp tham số × chiến lược cho một seed → dòng metrics (+ vết từng lô) (SPEC §11).

    `trace = True` ghi vết ở tham số mặc định; truyền một tổ hợp (tuple) để ghi vết của tổ hợp đó; False để bỏ.
    `coverage` (danh sách): thêm vào đó từng cặp có khoảng [min, max] ở tổ hợp của vết (M14, §21.4).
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
            # mỗi lô, mỗi báo cáo đang hiện gì (cổng: cg/gate/decide.py::decide_core)
            shown = rp.play(strategy, combo)
            # err_mean, unnecessary_holds, wrong_unlabeled, … (§11.4)
            rows += rp.metrics(shown, strategy, combo)
            if trace_combo is not None and combo == trace_combo:
                traces += rp.trace(shown, strategy)
                if coverage is not None:
                    coverage += rp.coverage(shown, strategy)
    # chỉ số không theo chiến lược: đánh dấu dòng, chi phí, dung lượng
    rows += run_metrics(log)
    return rows, pd.DataFrame(traces)


def replay_config(cfg_dir: Path, jobs: int = 1, force: bool = False) -> Path:
    """`python -m bench replay`: replay mọi seed của một cấu hình → runs/<config_id>/metrics.csv.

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
    cov: list[dict] = []
    rows, trace = replay_seed(RunLog(d), coverage=cov)
    pd.DataFrame(rows).to_parquet(d / "metrics.parquet", index=False)
    if len(trace):
        trace.to_parquet(d / "trace.parquet", index=False)
    # M14 (§21.4): đáp án có trong khoảng không, theo từng báo cáo; file mới, không đổi các file cũ.
    cols = ["strategy", "report_id", "batch", "mode", "guaranteed", "covered", "width_rel"]
    pd.DataFrame(cov, columns=cols).to_parquet(d / "coverage.parquet", index=False)
    return seed_dir


# ---- 4. Thí nghiệm: mọi cấu hình × seed --------------------------------------------------------------------------
def run_all(
    configs: Path,
    runs: Path,
    jobs: int = 4,
    sf: float | None = None,
    n_batches: int | None = None,
    n_seeds: int | None = None,
    only: list[str] | None = None,
    seed_list: list[int] | None = None,
) -> None:
    """`python -m bench run-all` (SPEC §12): chạy mọi cấu hình × seed (bỏ qua lần chạy đã đủ file), rồi replay và gộp chỉ số.

    `only`: chỉ các cấu hình có id trong danh sách; `seed_list`: thay danh sách seed của cấu hình (tập seed giữ lại
    của M14, §21.2: `python -m bench run-holdout`)."""
    tasks, ids = [], []
    # bench/configs/*.yaml: sinh bằng `python -m bench gen-configs` (bench/configs.py)
    for p in sorted(Path(configs).glob("*.yaml")):
        cfg = load_config(p)
        if only is not None and cfg.id not in only:
            continue
        ids.append(cfg.id)
        seeds = list(seed_list) if seed_list is not None else cfg.seeds
        seeds = seeds[:n_seeds] if n_seeds else seeds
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
