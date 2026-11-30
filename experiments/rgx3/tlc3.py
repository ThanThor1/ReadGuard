"""E: ba dạng sự cố mô phỏng theo sự cố thật, chèn vào NYC TLC (plan_v3.md mục 2).

Dữ liệu của v2 (5 mẫu con rời nhau, 35 lô tuần, 8 hợp đồng của `demo/tlc/reports`), bộ phát hiện là bộ luật của sản
phẩm. Đáp án = cùng báo cáo trên nhật ký không chèn lỗi. Kết quả đi vào đúng `Run` và đúng đường đánh giá của TPC-H.
Ở lô S + D nguồn phát sự kiện sửa mọi dòng đã bị chèn lỗi.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
from rgx import record as R
from rgx import tlc as T2
from rgx.runner import ben_vung, paths
from rgx.scenario import EXP, SEED_OFFSET_SCEN

from cg import config, schema
from cg.detect.rules import RulesDetector
from cg.gate.lineage import columns_read, tables_read
from cg.overview import ReadGuard
from cg.state.incremental import init_state
from cg.state.views import create_variant
from demo.tlc import data as D
from demo.tlc import study as ST
from rgx3 import methods3 as M3
from rgx3 import reflag

CONFIG = EXP / "tlc_v3.yaml"
N_SAMPLES = T2.N_SAMPLES
LAST = D.LAST_BATCH
P = 0.3
S_MIN, S_MAX = 10, 25
DW = (3, 5, 8)
FAULTS = ["unit", "default_out", "default_in", "reuse"]
NONE = "none"
COLUMN = {
    "unit": "fare_amount",
    "default_out": "payment_type",
    "default_in": "payment_type",
    "reuse": "payment_type",
    NONE: "fare_amount",
}
AFFECTED = {"unit": "gia_moi_dam"} | dict.fromkeys(FAULTS[1:], "ti_le_the")
NAMES = {
    "unit": "Đổi đơn vị (cước ghi theo cent)",
    "default_out": "Giá trị mặc định ngoài miền (−1)",
    "default_in": "Giá trị mặc định trong miền (0)",
    "reuse": "Dùng lại mã cũ (thẻ ghi thành 4)",
    NONE: "Không chèn lỗi",
}
SEED_OFFSET_TLC = SEED_OFFSET_SCEN + 7
CORRECTION_LSN = 10_000_000  # chừa chỗ giữa các _lsn cho sự kiện sửa của nguồn


class TlcRules(RulesDetector):
    """Bộ luật của sản phẩm, bỏ dòng có mẫu số bằng 0 trước luật đổi đơn vị.

    Sản phẩm chia `<cột>/<per>` mà không loại `per = 0` (chuyến 0 dặm): tỉ số vô hạn làm `unit_marks` lỗi tràn số.
    `violations` (phần dư) của sản phẩm thì có loại `per <> 0`; lớp này làm cho hai chỗ khớp nhau (REPORT_v3.md).
    """

    def _unit(self, B, m, ev):
        return super()._unit(B, m, ev[ev[m.p("per")] != 0])


@dataclass(frozen=True)
class TlcScen:
    fault: str
    reflag: bool = False

    @property
    def id(self) -> str:
        return f"tlc_{self.fault}" + ("_reflag" if self.reflag else "")


def draw(seed: int) -> tuple[int, int]:
    """(S, D) của một seed, chung cho 5 mẫu và mọi dạng lỗi."""
    rng = np.random.Generator(np.random.PCG64(seed + SEED_OFFSET_TLC))
    s = int(rng.integers(S_MIN, S_MAX + 1))
    block = np.random.Generator(np.random.PCG64(SEED_OFFSET_TLC + 1 + seed // 3))
    return s, int(block.permutation(DW)[seed % 3])


def inject(con, log: str, fault: str, seed: int, sample: int, s: int, d: int) -> int:
    """Ghi giá trị sai vào nhật ký bẩn ở các lô S … S+D−1, rồi thêm sự kiện sửa ở lô S+D. Trả số dòng bị lỗi."""
    rows = con.execute(
        f"SELECT _lsn, fare_amount, payment_type FROM {log} WHERE _batch_id BETWEEN {s} AND "
        f"{s + d - 1} ORDER BY _lsn"
    ).df()
    u = np.random.Generator(np.random.PCG64([seed, sample, 5])).random(len(rows))
    pick = u < P
    col = COLUMN[fault]
    if fault == "unit":
        pick &= rows.fare_amount.notna().to_numpy() & (rows.fare_amount.fillna(0) != 0).to_numpy()
        new = "d.fare_amount * 100"
    else:
        value, eligible = {
            "default_out": (-1, np.ones(len(rows), bool)),
            "default_in": (0, (rows.payment_type != 0).to_numpy()),
            "reuse": (4, (rows.payment_type == 1).to_numpy()),
        }[fault]
        pick &= eligible
        new = str(value)
    hit = pa.table({"lsn": pa.array(rows._lsn.to_numpy()[pick], pa.int64())})
    con.register("_hit", hit)
    con.execute(f"UPDATE {log} AS d SET {col} = {new} FROM _hit h WHERE d._lsn = h.lsn")
    base = con.execute(f"SELECT max(_lsn) FROM {log} WHERE _batch_id <= {s + d}").fetchall()[0][0]
    names = ", ".join(schema.names(schema.MONITORED_TABLE))
    con.execute(
        f"INSERT INTO {log} SELECT {names}, {s + d}, {base} + row_number() OVER (ORDER BY c._lsn), "
        "'u' FROM _clean_log c JOIN _hit h ON c._lsn = h.lsn"
    )
    con.unregister("_hit")
    return hit.num_rows


def simulate(sc: TlcScen, seed: int, sample: int, path: Path, tmp: Path) -> R.Run:
    s, d = draw(seed)
    old = schema._cfg
    cfg = schema.use(config.load(CONFIG))
    T = cfg.monitored_table
    con = duckdb.connect()
    con.execute("SET threads = 2")
    try:
        log = schema.log_table("dirty", T)
        con.execute(schema.ddl(log, schema.log_cols(T)))
        D.load_events(con, path, log, schema.names(T))
        con.execute(f"UPDATE {log} SET _lsn = _lsn * {CORRECTION_LSN}")
        con.execute(f"CREATE TABLE _clean_log AS SELECT * FROM {log}")
        n_fault = 0 if sc.fault == NONE else inject(con, log, sc.fault, seed, sample, s, d)
        init_state(con, {T: f"(SELECT * FROM {log} WHERE _batch_id = 0)"})
        detector = TlcRules()
        if sc.fault != NONE:
            detector.fix_batch = s + d
        counts: dict[int, int] = {}
        if sc.reflag:
            reflag.install(con, detector, counts)
        gate = ReadGuard(con, detector)
        con.execute("CREATE TABLE _truth_batch AS SELECT 0 AS b")
        names = ", ".join(schema.names(T))
        create_variant(
            con,
            "v_truth",
            {
                T: f"SELECT {names} FROM main._clean_log WHERE _batch_id <= (SELECT b FROM main._truth_batch)"
            },
        )
        create_variant(con, "v_cell", {})  # biến thể "theo ô" không đánh giá ở E
        reports = ST.load_contracts("contract")
        sch = schema.sqlglot_schema(con)
        run = R.Run(
            sc,
            seed,
            s,
            d,
            d,
            LAST,
            COLUMN[sc.fault],
            reports,
            {r.id: columns_read(r.sql, sch) for r in reports},
            {r.id: tables_read(r.sql, sch) for r in reports},
            sch,
            0,
        )
        sim = SimpleNamespace(con=con, gate=gate)
        for B in range(LAST + 1):
            con.execute(f"UPDATE _truth_batch SET b = {B}")
            ev = None
            if B:
                tbl = con.sql(
                    f"SELECT * FROM {log} WHERE _batch_id = {B} ORDER BY _lsn"
                ).to_arrow_table()
                ev = {T: tbl.cast(schema.arrow_schema(schema.log_cols(T)))}
            t = time.perf_counter()
            st = gate.ingest(B, ev)
            run.incidents[B] = list(st.incidents)
            run.stats[B] = dict(st.stats)
            run.closed[B] = list(detector.closed)
            run.batch_log.append(
                {
                    "batch": B,
                    "step1_s": time.perf_counter() - t,
                    "n_reflag": counts.get(B, 0),
                    "n_incidents": len(st.incidents),
                }
            )
            R._run_reports(sim, run, B)
        run.gen_counts = {"n_fault_rows": n_fault}
        return run
    finally:
        con.close()
        schema._cfg = old


def evaluate(run: R.Run) -> pd.DataFrame:
    """Cặp (phương pháp, báo cáo, lô) trong cửa sổ, cần cấu hình TLC đang bật (lineage)."""
    old = schema._cfg
    schema.use(config.load(CONFIG))
    try:
        flag = run.scen.reflag
        return pd.DataFrame(
            M3.pairs(run, [m for m in M3.METHODS3 if m != M3.GROUP_METHOD], 0, flag)
        )
    finally:
        schema._cfg = old


def _save(
    results: Path, sc: TlcScen, seed: int, pairs: list[pd.DataFrame], info: list[dict]
) -> None:
    p = paths(results, sc, seed)
    p["pairs"].parent.mkdir(parents=True, exist_ok=True)
    frames = {
        "variants": pd.DataFrame({"config": [sc.id], "seed": [seed]}),
        "batches": pd.DataFrame(info),
        "pairs": pd.concat(pairs, ignore_index=True),
    }
    for key in ("variants", "batches", "pairs"):
        tmp = p[key].with_suffix(".tmp")
        frames[key].to_parquet(tmp, index=False, compression="zstd")
        ben_vung(tmp, p[key])


def _collect(sc, seed, sample, run, pairs, info) -> None:
    df = evaluate(run)
    for k, v in (
        ("config", sc.id),
        ("seed", seed),
        ("mau", sample),
        ("S", run.S),
        ("D", run.D),
        ("W", run.W),
    ):
        df[k] = v
    pairs.append(df)
    opened = {}
    for incs in run.incidents.values():
        for i in incs:
            opened[i.incident_id] = (i.column, i.start_batch, i.certainty)
    for row in run.batch_log:
        info.append(
            row
            | {
                "config": sc.id,
                "seed": seed,
                "mau": sample,
                "S": run.S,
                "D": run.D,
                "n_fault_rows": run.gen_counts["n_fault_rows"],
                "incidents": str(sorted(opened.values())),
            }
        )


def samples(results: Path) -> list[Path]:
    return [T2.sample(i, Path(results) / "tlc") for i in range(N_SAMPLES)]


def run_seed(sc: TlcScen, seed: int, results: Path, tmp: Path | None = None) -> None:
    """Một (dạng lỗi, cờ, seed) trên cả 5 mẫu."""
    if all(x.exists() for x in paths(results, sc, seed).values()):
        return
    pairs, info = [], []
    for i, path in enumerate(samples(results)):
        _collect(sc, seed, i, simulate(sc, seed, i, path, tmp), pairs, info)
    _save(results, sc, seed, pairs, info)


def run_none(sc: TlcScen, sample: int, seeds: list[int], results: Path) -> None:
    """Không chèn lỗi: dữ liệu không phụ thuộc seed, nên mô phỏng một lần mỗi mẫu rồi đánh giá theo cửa sổ của
    từng seed."""
    part = Path(results) / "tlc" / f"{sc.id}_mau{sample}.parquet"
    if part.exists():
        return
    run = simulate(sc, seeds[0], sample, samples(results)[sample], None)
    pairs, info = [], []
    for seed in seeds:
        run.seed = seed
        run.S, d = draw(seed)
        run.D = run.W = d
        _collect(sc, seed, sample, run, pairs, info)
    pd.concat(pairs, ignore_index=True).to_parquet(part.with_suffix(".tmp"), index=False)
    pd.DataFrame(info).to_parquet(part.with_name(part.stem + "_info.parquet"), index=False)
    ben_vung(part.with_suffix(".tmp"), part)


def merge_none(sc: TlcScen, seeds: list[int], results: Path) -> None:
    parts = [Path(results) / "tlc" / f"{sc.id}_mau{i}.parquet" for i in range(N_SAMPLES)]
    pairs = pd.concat([pd.read_parquet(p) for p in parts], ignore_index=True)
    info = pd.concat(
        [pd.read_parquet(p.with_name(p.stem + "_info.parquet")) for p in parts], ignore_index=True
    )
    for seed in seeds:
        if not all(x.exists() for x in paths(results, sc, seed).values()):
            _save(
                results,
                sc,
                seed,
                [pairs[pairs.seed == seed]],
                info[info.seed == seed].to_dict("records"),
            )


def task(args) -> tuple[str, int, float, str]:
    import traceback

    kind, sc, x, seeds, results = args
    t = time.perf_counter()
    try:
        if kind == "none":
            run_none(sc, x, seeds, Path(results))
        else:
            run_seed(sc, x, Path(results))
    except Exception:  # noqa: BLE001
        return sc.id, x, time.perf_counter() - t, "LỖI: " + traceback.format_exc(limit=8)
    return sc.id, x, time.perf_counter() - t, "xong"
