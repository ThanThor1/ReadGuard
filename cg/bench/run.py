"""Chạy 1 cấu hình × 1 seed, ghi log parquet (SPEC §10).

Đầu ra ở `runs/<config_id>/seed=<s>/`: results.parquet, incidents.parquet, marking.parquet, timing.parquet,
storage.json, config.yaml. Các chiến lược so sánh được dựng lại từ log này ở `replay.py` (§11).
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path

import pandas as pd

from cg import schema as S
from cg.bench.sim import Simulation, cache_ready, stream_cache_dir, write_stream_cache
from cg.config import Config, dump_config, load_config
from cg.gen.initial import _AUTO
from cg.engines.duck import run_report_json
from cg.gate.hypotheses import default_hypotheses
from cg.gate.lineage import columns_read
from cg.reports.registry import load_reports
from cg.state.views import create_hyp_view, hyp_variant, schema_of

OUTPUT_FILES = ["results.parquet", "incidents.parquet", "marking.parquet", "timing.parquet",
                "storage.json", "config.yaml"]


def run_dir(runs: Path, cfg_id: str, seed: int) -> Path:
    return Path(runs) / cfg_id / f"seed={seed}"


def is_done(out: Path) -> bool:
    return all((out / f).exists() for f in OUTPUT_FILES)


def _marking(con, b: int, sus) -> list[dict]:
    lo_hi = con.execute(
        "SELECT MIN(_lsn), MAX(_lsn) FROM dirty_lineitem_log WHERE _batch_id = ?", [b]
    ).fetchone()
    rows = []
    for c in S.MONITORED:
        s = {int(x) for x, col in zip(sus.column("_lsn").to_pylist(),
                                      sus.column("column_name").to_pylist(), strict=True)
             if col == c}
        t = set()
        if lo_hi[0] is not None:
            t = {int(r[0]) for r in con.execute(
                "SELECT _lsn FROM truth_events WHERE column_name = ? AND _lsn BETWEEN ? AND ?",
                [c, lo_hi[0], lo_hi[1]]).fetchall()}
        rows.append({"batch": b, "column": c, "tp": len(s & t), "fp": len(s - t), "fn": len(t - s)})
    return rows


def _storage(con) -> dict:
    out = {}
    with tempfile.TemporaryDirectory() as d:
        for name in ("dirty_lineitem_log", "dirty_cur_lineitem"):
            p = os.path.join(d, f"{name}.parquet")
            con.execute(f"COPY {name} TO '{p}' (FORMAT parquet)")
            out[name] = {"rows": con.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0],
                         "bytes": os.path.getsize(p)}
    out["ratio_rows"] = out["dirty_lineitem_log"]["rows"] / out["dirty_cur_lineitem"]["rows"]
    out["ratio_bytes"] = out["dirty_lineitem_log"]["bytes"] / out["dirty_cur_lineitem"]["bytes"]
    return out


def run_one(
    cfg: Config, seed: int, runs: Path = Path("runs"), quiet: bool = True, cache_dir=_AUTO
) -> Path:
    """Một lần chạy. Có cache luồng (§10.4) thì nạp sự kiện và kết quả truth/full từ cache; không có thì sinh
    và ghi cache cho các cấu hình chỉ khác bộ phát hiện dùng lại."""
    out = run_dir(runs, cfg.id, seed)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    sc = stream_cache_dir(cfg, seed, cache_dir)
    sim = Simulation(cfg, seed, stream_cache=sc, cache_dir=cache_dir)
    con = sim.con
    reports = load_reports(cfg.reports)
    schema = S.sqlglot_schema(con)
    reads = {r.id: columns_read(r.sql, schema) for r in reports}
    results: list[dict] = []
    incidents: list[dict] = []
    marking: list[dict] = []
    timing: list[dict] = [{"batch": -1, "phase": "init", "seconds": sim.init_seconds}]
    hyp_views: set[str] = set()

    def run(rep, b: int, variant: str) -> None:
        if sim.cached is not None and variant in ("truth", "full"):
            js = sim.cached.results[(rep.id, b, variant)]
        else:
            js = run_report_json(con, schema_of(variant), rep.sql, rep.keys)
        results.append({"report_id": rep.id, "batch": b, "variant": variant, "result_json": js})

    for b in range(0, cfg.n_batches + 1):
        st = sim.step(b)
        for ph, sec in st.timing.items():
            timing.append({"batch": b, "phase": ph, "seconds": sec})

        t = time.perf_counter()
        for rep in reports:
            run(rep, b, "truth")
            run(rep, b, "full")
        timing.append({"batch": b, "phase": "run_full", "seconds": time.perf_counter() - t})

        # Báo cáo ứng viên: đọc cột của một sự cố đang mở. Chỉ chúng mới chạy revert, drop và giả thuyết.
        t_views = t_hyp = 0.0
        if b > 0 and st.incidents:
            cand: dict[str, list] = {}
            for inc in st.incidents:
                hs = default_hypotheses(inc)
                # v2 (C8): view giả thuyết theo (cột, tên), để hai sự cố cùng có `keep`/`drop` không dùng
                # chung một view của cột đầu tiên.
                for h in hs:
                    var = hyp_variant(inc.column, h.name)
                    if var not in hyp_views:
                        create_hyp_view(con, h.name, inc.column, h.kind, h.sql_expr)
                        hyp_views.add(var)
                for rep in reports:
                    if (inc.table, inc.column) in reads[rep.id]:
                        cand.setdefault(rep.id, []).extend(
                            hyp_variant(inc.column, h.name) for h in hs
                        )
            for rep in reports:
                if rep.id not in cand:
                    continue
                t = time.perf_counter()
                run(rep, b, "revert")
                run(rep, b, "drop")
                run(rep, b, "revert_event")
                t_views += time.perf_counter() - t
                t = time.perf_counter()
                for var in dict.fromkeys(cand[rep.id]):
                    run(rep, b, var)
                t_hyp += time.perf_counter() - t
        timing.append({"batch": b, "phase": "run_views", "seconds": t_views})
        timing.append({"batch": b, "phase": "run_hyp", "seconds": t_hyp})

        for inc in st.incidents:
            wide, n, res, res_drop, res_event = st.stats.get(inc.incident_id, (False, 0, 0, 0, 0))
            incidents.append({
                "batch": b, "incident_id": inc.incident_id, "column": inc.column,
                "drift_type": inc.drift_type, "start_batch": inc.start_batch, "end_batch": None,
                "certainty": inc.certainty, "params_json": json.dumps(inc.params, sort_keys=True),
                "widespread": bool(wide), "n_suspect_cur": int(n), "residual": int(res),
                "residual_drop": int(res_drop), "residual_event": int(res_event),
            })
        for inc in sim.detector.closed:
            if inc.end_batch == b:
                incidents.append({
                    "batch": b, "incident_id": inc.incident_id, "column": inc.column,
                    "drift_type": inc.drift_type, "start_batch": inc.start_batch,
                    "end_batch": inc.end_batch, "certainty": inc.certainty,
                    "params_json": json.dumps(inc.params, sort_keys=True), "widespread": False,
                    "n_suspect_cur": 0, "residual": 0, "residual_drop": 0, "residual_event": 0,
                })
        if b > 0:
            marking.extend(_marking(con, b, st.suspects))
        if not quiet and b % 10 == 0:
            print(f"[{cfg.id} seed={seed}] lô {b}/{cfg.n_batches} "
                  f"({time.perf_counter() - t0:.1f}s)", flush=True)

    inc_cols = ["batch", "incident_id", "column", "drift_type", "start_batch", "end_batch",
                "certainty", "params_json", "widespread", "n_suspect_cur", "residual",
                "residual_drop", "residual_event"]
    pd.DataFrame(results, columns=["report_id", "batch", "variant", "result_json"]).to_parquet(
        out / "results.parquet", index=False)
    inc_df = pd.DataFrame(incidents, columns=inc_cols)
    inc_df["end_batch"] = inc_df["end_batch"].astype("Int64")
    inc_df.to_parquet(out / "incidents.parquet", index=False)
    pd.DataFrame(marking, columns=["batch", "column", "tp", "fp", "fn"]).to_parquet(
        out / "marking.parquet", index=False)
    timing.append({"batch": -1, "phase": "total", "seconds": time.perf_counter() - t0})
    pd.DataFrame(timing, columns=["batch", "phase", "seconds"]).to_parquet(
        out / "timing.parquet", index=False)
    (out / "storage.json").write_text(json.dumps(_storage(con), indent=2), encoding="utf-8")
    if sim.cached is None and sc is not None and not cache_ready(sc):
        write_stream_cache(con, sc, results)
    dump_config(cfg, out / "config.yaml")
    con.close()
    return out


def _task(args) -> tuple[str, int, float, str]:
    path, seed, runs, sf, n_batches = args
    cfg = load_config(path)
    if sf is not None:
        cfg.sf = sf
    if n_batches is not None:
        cfg.n_batches = n_batches
    out = run_dir(runs, cfg.id, seed)
    if is_done(out):
        return cfg.id, seed, 0.0, "đã có"
    t = time.perf_counter()
    try:
        run_one(cfg, seed, runs)
    except Exception as e:  # noqa: BLE001 - ghi lỗi của một lần chạy, các lần khác vẫn chạy tiếp
        return cfg.id, seed, time.perf_counter() - t, f"LỖI: {type(e).__name__}: {e}"
    return cfg.id, seed, time.perf_counter() - t, "xong"


def run_all(configs: Path, runs: Path, jobs: int = 4, sf: float | None = None,
            n_batches: int | None = None, n_seeds: int | None = None) -> None:
    """Chạy mọi cấu hình × seed (bỏ qua lần chạy đã có đủ file), rồi replay và gộp chỉ số."""
    import multiprocessing as mp

    from cg.bench.metrics import summarize
    from cg.bench.replay import replay_config

    paths = sorted(Path(configs).glob("*.yaml"))
    tasks = []
    ids = []
    for p in paths:
        cfg = load_config(p)
        ids.append(cfg.id)
        seeds = cfg.seeds[:n_seeds] if n_seeds else cfg.seeds
        tasks += [(str(p), s, Path(runs), sf, n_batches) for s in seeds]
    # Cấu hình tạo cache luồng (bộ phát hiện mặc định) chạy trước, để các cấu hình chỉ khác bộ phát hiện dùng
    # lại cache (§10.4); trong mỗi nhóm, lần chạy dài (nhiều lô) xếp trước để các tiến trình xong gần cùng lúc.
    def order(a):
        c = load_config(a[0])
        det = c.detector
        default_det = det.kind == "oracle" and det.event_precision == 1 and det.event_recall == 1
        return (not default_det, -c.n_batches, a[0], a[1])

    tasks.sort(key=order)
    os.environ.setdefault("CG_DUCKDB_THREADS", str(max(1, (os.cpu_count() or jobs) // jobs)))
    print(f"{len(tasks)} lần chạy, {jobs} tiến trình × {os.environ['CG_DUCKDB_THREADS']} luồng DuckDB",
          flush=True)
    t0 = time.perf_counter()
    ctx = mp.get_context("spawn")
    with ctx.Pool(jobs, maxtasksperchild=4) as pool:
        for i, (cid, seed, sec, msg) in enumerate(pool.imap_unordered(_task, tasks), 1):
            print(f"[{i}/{len(tasks)} {time.perf_counter() - t0:7.0f}s] {cid} seed={seed} "
                  f"{sec:6.1f}s {msg}", flush=True)
    for cid in ids:
        replay_config(Path(runs) / cid, jobs)
        summarize(Path(runs) / cid)
        print(f"replay + metrics: {cid}", flush=True)
