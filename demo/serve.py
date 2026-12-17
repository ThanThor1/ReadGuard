"""`python -m demo serve-trino`: chạy cổng của sản phẩm (`readguard.engines.trino.TrinoGate`) trên dữ liệu đã nạp, cộng
những gì chỉ demo và phần kiểm chứng cần (SPEC §14):

- chạy thêm `truth` (đáp án) và khung nhìn sạch đối chứng (`revert`, `drop`) để vẽ và so sánh;
- `report_compare(report_id, batch, value_gate, value_nothing, value_cb_branch, value_truth, drift_start, drift_end,
  fix_batch)` cho báo cáo scalar (biểu đồ demo; `value_cb_branch` dựng theo luật replay);
- `report_variants(report_id, batch, variant, result_json)`: kết quả mọi biến thể đã chạy (bảng q1 của demo);
- so với `results.parquet`, `trace.parquet` của lần chạy DuckDB ở mọi lô (nghiệm thu T2, T3);
- `--production`: chỉ chạy những gì sản phẩm cần, đo chi phí T4 (ghi `<runs>/m7/t4_production_<cấu hình>.json`).
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import duckdb
import pandas as pd
import pyarrow as pa
import yaml

from bench.config import Config, config_reports, load_config
from bench.report import t4_path
from demo.load import m7_dir, run_seed
from readguard import schema as S
from readguard.engines.trino import WORKERS, TrinoGate, ns, prefix, scalar, table
from readguard.gate import deviation as dv
from readguard.reports.registry import Report

COMPARE_SCHEMA = pa.schema(
    [
        ("report_id", pa.string()),
        ("batch", pa.int32()),
        ("value_gate", pa.float64()),
        ("value_nothing", pa.float64()),
        ("value_cb_branch", pa.float64()),
        ("value_truth", pa.float64()),
        ("drift_start", pa.int32()),
        ("drift_end", pa.int32()),
        ("fix_batch", pa.int32()),
    ]
)
VARIANTS_SCHEMA = pa.schema(
    [
        ("report_id", pa.string()),
        ("batch", pa.int32()),
        ("variant", pa.string()),
        ("result_json", pa.string()),
    ]
)
DEMO_TABLES = ["report_compare", "report_variants"]


def serve_trino(
    run: Path,
    until: int | None = None,
    next_: bool = False,
    reset: bool = False,
    compare: bool = True,
    production: bool = False,
    demo_config: Path | None = None,
    clean_variants: list[str] | None = None,
    actions: bool = False,
) -> dict:
    """Xử lý các lô đã nạp mà chưa xử lý. Trả tóm tắt (so khớp, thời gian).

    `production`: chỉ chạy những gì sản phẩm cần để quyết định và hiển thị: `full`, `revert_event` và giả thuyết; bỏ
    `revert` theo cột, `drop`, `truth`, `report_compare`, `report_variants`.
    `demo_config`: file YAML `threshold: {report_id: tau}` đổi ngưỡng của vài báo cáo cho demo (không phải của
    benchmark); quyết định của các báo cáo đó không so với `trace.parquet` (vết tính ở tau của benchmark).
    `clean_variants`: khung nhìn sạch đối chứng chạy ở chế độ không production (mặc định `revert`, `drop`).
    """
    run = Path(run)
    cfg = load_config(run / "config.yaml")
    reports, overridden = _reports(cfg, demo_config)
    # Sổ sách và nhật ký theo namespace (test integration dùng namespace riêng).
    out_dir = m7_dir(run) / ns()
    # `actions`: bật nơi lưu thao tác của người vận hành (bảng Iceberg incident_actions) để trang theo dõi đọc được sự
    # cố (gate_incidents) và nút "Xác nhận không phải lỗi" tác động lên chính màn này. Không có thao tác nào thì
    # quyết định không đổi (SPEC §19, M12).
    store = None
    if actions:
        from readguard.ops.iceberg import IcebergActions

        store = IcebergActions()
    gate = TrinoGate(reports, out_dir / "serve_state.duckdb", reset, actions=store)
    cb = _CircuitBreaker(out_dir / "demo_state.duckdb", reset)
    if reset:
        for t in DEMO_TABLES:
            if gate.cat.table_exists(f"{ns()}.{t}"):
                gate.cat.drop_table(f"{ns()}.{t}")
        (out_dir / "serve_log.jsonl").unlink(missing_ok=True)
    duck, trace = _duckdb_run(run, overridden) if compare else (None, None)
    extra_clean = () if production else tuple(clean_variants or ("revert", "drop"))
    first = gate.state.last() + 1
    for b in gate.pending(until, next_):
        extra_all = {} if production else {"truth": _truth_views(b)}
        served = gate.serve_batch(b, extra_clean, extra_all)
        if not production:
            _write_demo_tables(gate, cfg, served, cb)
        rec = _check(served, duck, trace, production)
        with open(out_dir / "serve_log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(
            f"serve-trino: lô {b}: "
            + ", ".join(f"{k} {v:.0f} ms" for k, v in rec["ms"].items())
            + f"; so khớp {rec['n_checked']} kết quả, lệch {len(rec['mismatch'])}; quyết định lệch "
            f"{len(rec['decision_mismatch'])}",
            flush=True,
        )
    gate.close()
    cb.con.close()
    out = summarize(run)
    if production and not next_ and until is None and first == 0:
        # Lần đo T4 trọn vẹn (từ lô 0 tới lô cuối): lưu riêng, các lần chạy demo không ghi đè (báo cáo mục 7b đọc).
        write_t4(run, out, cfg)
    return out


def _reports(cfg: Config, demo_config: Path | None) -> tuple[list[Report], set[str]]:
    """16 báo cáo của benchmark; `demo_config` đổi ngưỡng của vài báo cáo."""
    reports = config_reports(cfg)
    if demo_config is None:
        return reports, set()
    thr = (yaml.safe_load(Path(demo_config).read_text(encoding="utf-8")) or {}).get("threshold")
    thr = thr or {}
    unknown = set(thr) - {r.id for r in reports}
    if unknown:
        raise ValueError(f"{demo_config}: báo cáo không có: {sorted(unknown)}")
    reports = [
        dataclasses.replace(r, threshold=float(thr[r.id])) if r.id in thr else r for r in reports
    ]
    return reports, set(thr)


def _truth_views(b: int) -> dict[str, str]:
    """Biến thể `truth`: trạng thái sạch ở lô b (bảng `truth_*` do `load-trino` ghi, tag `b<B>`)."""
    p = prefix()
    return {
        t: f"SELECT {S.col_list(t)} FROM {p}truth_{t} FOR VERSION AS OF 'b{b}'"
        for t in ("lineitem", "orders")
    }


class _CircuitBreaker:
    """Số mà circuit breaker theo nhánh (`cb_branch`) sẽ hiện, cho biểu đồ so sánh: báo cáo đọc cột của sự cố đang
    mở thì giữ số lần trước. Lưu trong file DuckDB riêng của demo để `--next` chạy tiếp."""

    def __init__(self, path: Path, reset: bool) -> None:
        if reset and path.exists():
            path.unlink()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.con = duckdb.connect(str(path))
        self.con.execute(
            "CREATE TABLE IF NOT EXISTS cb_shown (report_id VARCHAR, batch INTEGER, cb_json VARCHAR)"
        )

    def shown(self, rid: str, b: int, hit: bool, full_js: str) -> str:
        r = self.con.execute(
            "SELECT cb_json FROM cb_shown WHERE report_id = ? AND batch = ?", [rid, b - 1]
        ).fetchone()
        js = r[0] if hit and r is not None else full_js
        self.con.execute("INSERT INTO cb_shown VALUES (?, ?, ?)", [rid, b, js])
        return js


def _write_demo_tables(gate: TrinoGate, cfg: Config, served, cb: _CircuitBreaker) -> None:
    b, res = served.batch, served.results
    comp = []
    for rep in gate.reports:
        full_js = dv.to_json(res[(rep.id, "full")])
        hit = any((i.table, i.column) in gate.reads[rep.id] for i in served.incidents)
        cb_js = cb.shown(rep.id, b, hit, full_js)
        if rep.kind == "scalar":
            comp.append(
                {
                    "report_id": rep.id,
                    "batch": b,
                    "value_gate": scalar(served.shown[rep.id]),
                    "value_nothing": scalar(res[(rep.id, "full")]),
                    "value_cb_branch": scalar(json.loads(cb_js)),
                    "value_truth": scalar(res[(rep.id, "truth")]),
                    "drift_start": cfg.drift.start_batch,
                    "drift_end": cfg.drift.start_batch + cfg.drift.duration - 1,
                    "fix_batch": cfg.fix_batch,
                }
            )
    table(gate.cat, "report_compare", COMPARE_SCHEMA).append(
        pa.Table.from_pylist(comp, schema=COMPARE_SCHEMA)
    )
    # Kết quả của mọi biến thể đã chạy (demo: so hoàn tác theo cột với theo sự kiện trên q1).
    var_rows = [
        {"report_id": rid, "batch": b, "variant": v, "result_json": dv.to_json(r)}
        for (rid, v), r in res.items()
    ]
    table(gate.cat, "report_variants", VARIANTS_SCHEMA).append(
        pa.Table.from_pylist(var_rows, schema=VARIANTS_SCHEMA)
    )


def _duckdb_run(run: Path, overridden: set[str]):
    """Kết quả và vết quyết định của lần chạy DuckDB cùng cấu hình (để so, T2, T3); không có thì (None, None)."""
    if not (run / "results.parquet").exists():
        return None, None
    d = pd.read_parquet(run / "results.parquet")
    duck = {
        (r.report_id, int(r.batch), r.variant): json.loads(r.result_json) for r in d.itertuples()
    }
    tr = pd.read_parquet(run / "trace.parquet")
    tr = tr[tr.strategy == "gate_revert_event"]
    trace = {
        (r.report_id, int(r.batch)): (r.mode, int(r.read_batch))
        for r in tr.itertuples()
        if r.report_id not in overridden
    }
    return duck, trace


def _check(served, duck, trace, production: bool) -> dict:
    """So một lô với DuckDB: mọi biến thể đã chạy trên Trino mà DuckDB cũng có (T2), quyết định của cổng (T3)."""
    b = served.batch
    mism, n_checked, dec_bad = [], 0, []
    if duck is not None:
        for (rid, var), rows in served.results.items():
            ref = duck.get((rid, b, var))
            if ref is None:
                continue
            n_checked += 1
            if not same_rows(rows, ref):
                mism.append([rid, var])
    if trace is not None:
        for rid, d in served.decisions.items():
            if trace.get((rid, b)) != (d.mode, d.read_batch):
                dec_bad.append([rid, b, d.mode, d.read_batch, list(trace.get((rid, b), ()))])
    return {
        "batch": b,
        "ms": served.ms,
        "n_checked": n_checked,
        "variants": sorted({v for _, v in served.results}),
        "mismatch": mism,
        "decision_mismatch": dec_bad,
        "n_reports_variants": len(served.candidates),
        "production": production,
        "incident": bool(b > 0 and served.incidents),
    }


def same_rows(a: list[dict], b: list[dict]) -> bool:
    """So từng ô theo §0.7: cùng số dòng, cùng cột, số bằng nhau trong dung sai, giá trị khác bằng nhau hẳn."""
    if len(a) != len(b):
        return False
    for ra, rb in zip(a, b, strict=True):
        if set(ra) != set(rb):
            return False
        for k, va in ra.items():
            vb = rb[k]
            if (
                isinstance(va, (int, float))
                and isinstance(vb, (int, float))
                and not isinstance(va, bool)
            ):
                if not dv.num_equal(float(va), float(vb)):
                    return False
            elif va != vb:
                return False
    return True


def summarize(run: Path) -> dict:
    """Tóm tắt nhật ký serve-trino: so khớp, thời gian theo pha, tách lô có và không có sự cố."""
    p = m7_dir(run) / ns() / "serve_log.jsonl"
    recs = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []
    phases = sorted({k for r in recs for k in r["ms"]})
    ms = {}
    for ph in phases:
        v = [
            r["ms"][ph]
            for r in recs
            if ph in r["ms"] and (ph not in ("clean_views", "hyp") or r["n_reports_variants"])
        ]
        ms[ph] = {"mean": sum(v) / len(v) if v else None, "n": len(v)}
    # Tách lô có sự cố mở (chạy thêm khung nhìn sạch, giả thuyết) và lô không có; "total" là tổng mọi phần của lô.
    by_kind = {}
    for kind, sel in (("co_su_co", True), ("khong_su_co", False)):
        rs = [r for r in recs if r.get("incident", r["n_reports_variants"] > 0) == sel]
        if not rs:
            continue
        keys = sorted({k for r in rs for k in r["ms"]})
        by_kind[kind] = {
            "n": len(rs),
            **{k: sum(r["ms"].get(k, 0.0) for r in rs) / len(rs) for k in keys},
            "total": sum(sum(r["ms"].values()) for r in rs) / len(rs),
        }
    out = {
        "batches": [r["batch"] for r in recs],
        "n_checked": sum(r["n_checked"] for r in recs),
        "mismatch": [[r["batch"], *m] for r in recs for m in r["mismatch"]],
        "decision_mismatch": [m for r in recs for m in r["decision_mismatch"]],
        "ms_per_batch": ms,
        "ms_by_kind": by_kind,
        "production": any(r.get("production") for r in recs),
    }
    (m7_dir(run) / ns() / "serve_summary.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return out


def write_t4(run: Path, summary: dict, cfg: Config) -> Path:
    p = t4_path(Path(run).parents[1], cfg.id)
    p.parent.mkdir(parents=True, exist_ok=True)
    rec = {
        "config": cfg.id,
        "seed": run_seed(run),
        "sf": cfg.sf,
        "namespace": ns(),
        "workers": WORKERS,
        "batches": len(summary["batches"]),
        "n_checked": summary["n_checked"],
        "mismatch": len(summary["mismatch"]),
        "decision_mismatch": len(summary["decision_mismatch"]),
        "ms_by_kind": summary["ms_by_kind"],
    }
    p.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    return p
