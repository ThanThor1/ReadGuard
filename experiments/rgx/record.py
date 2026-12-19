"""Mô phỏng một (cấu hình, seed) và chạy báo cáo trên mọi biến thể mà các phương pháp cần (Bước 2, 5).

Đầu ra nằm trong bộ nhớ (`Run`): kết quả và thời gian của từng truy vấn, sự cố và thống kê từng lô. `methods.py`
dựng mọi phương pháp từ đó, nên mọi phương pháp thấy đúng cùng một dữ liệu và cùng bộ phát hiện.

Biến thể không cần chạy vì bằng nhau theo định nghĩa (chỉ khi mọi sự kiện nghi lỗi nằm ở một cột):
giả thuyết `keep` = `full`; giả thuyết `drop` = khung nhìn loại dòng; với báo cáo KHÔNG đọc cột lỗi, giả thuyết thay
giá trị cho cùng kết quả với `full`.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from bench.config import config_reports
from bench.oracle import OracleDetector
from bench.run import simulate_batch
from bench.sim import Simulation, variant_schema
from readguard import schema as S
from readguard.engines.duck import run_report
from readguard.gate.hypotheses import default_hypotheses
from readguard.gate.lineage import columns_read, tables_read
from readguard.state.views import clean_schema_for, create_variant, hyp_variant, schema_of
from rgx.gen import ExpGenerator
from rgx.scenario import Scen, config, draw

T = "lineitem"


def cell_select() -> str:
    """Khung nhìn sạch "hoàn tác theo ô": chỉ ô nghi lỗi lấy giá trị sạch gần nhất, mọi cột khác giữ giá trị hiện
    tại; dòng mới không có giá trị sạch trước đó thì Ô để trống (NULL), DÒNG vẫn được giữ. Khác `v_revert` (hoàn tác
    theo cột, có sẵn) đúng ở chỗ đó: `v_revert` bỏ cả dòng."""
    keys = S.KEYS[T]
    sel = []
    for c in S.names(T):
        if c in S.MONITORED:
            sel.append(
                f"CASE WHEN la.{S.sus_col(c)} THEN CASE WHEN coalesce(lc.{S.has_col(c)}, false) "
                f"THEN lc.{c} END ELSE la.{c} END AS {c}"
            )
        else:
            sel.append(f"la.{c}")
    on = " AND ".join(f"la.{k} = lc.{k}" for k in keys)
    return (
        f"SELECT {', '.join(sel)} FROM main.{S.cur_table('dirty', T)} la "
        f"LEFT JOIN main.{S.LASTCLEAN} lc ON {on}"
    )


class SelfResidualOracle(OracleDetector):
    """Bộ phát hiện biết đáp án có nhiễu, nhưng phần dư của khung nhìn sạch tính bằng chính nó thay cho luật SQL
    (phân tích bổ sung ngoài kế hoạch). Bộ phát hiện chỉ biết các sự kiện nó đã đánh dấu, nên phần dư = số dòng của
    khung nhìn vẫn mang giá trị mà một sự kiện được đánh dấu đã ghi: khóa có cờ nghi lỗi ở bảng hiện tại, giá trị cột
    trong khung nhìn bằng giá trị hiện tại, và giá trị đó khác giá trị sạch gần nhất (sự kiện bị đánh dấu mà không đổi
    cột thì không để lại gì). Đóng sự cố vẫn dùng luật SQL như cũ."""

    CLEAN_SCHEMAS = ("v_revert.", "v_drop.", "v_revert_event.", "v_cell.")

    def violations(self, con, relation: str, inc) -> int:
        if not relation.startswith(self.CLEAN_SCHEMAS):
            return super().violations(con, relation, inc)
        c, keys = inc.column, S.KEYS[T]
        on = " AND ".join(f"r.{k} = d.{k}" for k in keys)
        on_lc = " AND ".join(f"lc.{k} = d.{k}" for k in keys)
        return con.execute(
            f"SELECT COUNT(*) FROM {relation} r JOIN main.{S.cur_table('dirty', T)} d ON {on} "
            f"LEFT JOIN main.{S.LASTCLEAN} lc ON {on_lc} "
            f"WHERE d.{S.sus_col(c)} AND r.{c} IS NOT DISTINCT FROM d.{c} "
            f"AND NOT (coalesce(lc.{S.has_col(c)}, false) AND lc.{c} IS NOT DISTINCT FROM d.{c})"
        ).fetchone()[0]


@dataclass
class Run:
    scen: Scen
    seed: int
    S: int
    D: int
    W: int
    n: int
    column: str
    reports: list
    reads: dict
    tables: dict
    schema: dict
    first: int  # lô đầu tiên có chạy báo cáo
    res: dict = field(default_factory=dict)  # (report, lô, biến thể) -> dòng chuẩn hóa
    sec: dict = field(default_factory=dict)  # (report, lô, biến thể) -> giây
    incidents: dict = field(default_factory=dict)  # lô -> [Incident]
    stats: dict = field(default_factory=dict)  # lô -> {id: IncidentStats}
    cell_residual: dict = field(default_factory=dict)  # lô -> {id: phần dư của v_cell}
    closed: dict = field(default_factory=dict)  # lô -> [Incident đã đóng tới lô đó]
    batch_log: list = field(default_factory=list)  # thời gian bước 1, trạng thái sự cố từng lô
    gen_counts: dict = field(default_factory=dict)


def simulate(sc: Scen, seed: int, reports: list | None = None) -> Run:
    cfg = config(sc, seed)
    s, d, w = draw(sc, seed)
    reports = reports if reports is not None else config_reports(cfg)
    with Simulation(cfg, seed) as sim:
        # Cờ của phân tích bổ sung; cấu hình v3 (`rgx3`) không có hai thuộc tính này và thay `ExpGenerator` bằng hàm
        # năm tham số, nên chỉ truyền `null_mode` khi khác mặc định.
        null_mode = getattr(sc, "null_mode", "random")
        kw = {} if null_mode == "random" else {"null_mode": null_mode}
        sim.gen = ExpGenerator(sim.con, cfg, seed, sim.info, sc.q, **kw)
        if getattr(sc, "residual", "rule") == "self":
            sim.detector.__class__ = SelfResidualOracle  # cổng giữ cùng đối tượng bộ phát hiện
        con = sim.con
        create_variant(con, "v_cell", {T: cell_select()})
        schema = S.sqlglot_schema(con)
        reads = {r.id: columns_read(r.sql, schema) for r in reports}
        tables = {r.id: tables_read(r.sql, schema) for r in reports}
        # Oracle chỉ mở sự cố từ lô S, nên chỉ cần kết quả từ S − 1 (lô mà chế độ PIN hiện). Bộ phát hiện theo luật
        # có thể mở sự cố sớm hơn: chạy mọi lô.
        first = max(0, s - 1) if sc.detector == "oracle" else 0
        run = Run(
            sc,
            seed,
            s,
            d,
            w,
            cfg.n_batches,
            cfg.drift.column,
            reports,
            reads,
            tables,
            schema,
            first,
        )
        for B in range(cfg.n_batches + 1):
            t = time.perf_counter()
            st = simulate_batch(sim, B)
            run.incidents[B] = list(st.incidents)
            run.stats[B] = dict(st.stats)
            run.closed[B] = list(sim.detector.closed)
            run.cell_residual[B] = {
                i.incident_id: 0
                if i.drift_type == "null_spike"
                else sim.detector.violations(con, f"v_cell.{T}", i)
                for i in st.incidents
            }
            run.batch_log.append(
                {
                    "batch": B,
                    "step1_s": st.timing["detect"] + st.timing["apply"],
                    "sim_s": time.perf_counter() - t,
                    "n_incidents": len(st.incidents),
                    "widespread": any(x.widespread for x in st.stats.values()),
                    "n_suspect_cur": sum(x.n_suspect_cur for x in st.stats.values()),
                    "n_rows": con.execute(f"SELECT COUNT(*) FROM dirty_cur_{T}").fetchone()[0],
                }
            )
            if B >= first:
                _run_reports(sim, run, B)
        run.gen_counts = {
            "fault_updates": sim.gen.n_fault_updates,
            "fault_updates_companion": sim.gen.n_fault_updates_companion,
        }
    return run


def _query(con, run: Run, rep, B: int, variant: str, schema: str) -> None:
    t = time.perf_counter()
    run.res[(rep.id, B, variant)] = run_report(con, schema, rep.sql, rep.keys)
    run.sec[(rep.id, B, variant)] = time.perf_counter() - t


def _alias(run: Run, rid: str, B: int, variant: str, src: str) -> None:
    run.res[(rid, B, variant)] = run.res[(rid, B, src)]
    run.sec[(rid, B, variant)] = run.sec[(rid, B, src)]


def _run_reports(sim, run: Run, B: int) -> None:
    con = sim.con
    for rep in run.reports:
        _query(con, run, rep, B, "truth", variant_schema("truth"))
        _query(con, run, rep, B, "full", variant_schema("full"))
    incs = run.incidents[B]
    if not incs:
        return
    sus_cols = {
        r[0] for r in con.execute("SELECT DISTINCT column_name FROM suspect_events").fetchall()
    }
    single = len(sus_cols) <= 1
    hyps = {i.incident_id: default_hypotheses(i) for i in incs}
    for i in incs:
        sim.gate.ensure_hyp_views(i)
    for rep in run.reports:
        hit = [i for i in incs if (i.table, i.column) in run.reads[rep.id]]
        cols = sorted({i.column for i in (hit or incs)})
        for view in ("drop", "revert_event"):
            _query(con, run, rep, B, view, clean_schema_for(con, view, cols))
        if hit:
            _query(con, run, rep, B, "cell", "v_cell")
        else:
            _alias(run, rep.id, B, "cell", "full")
        for i in incs:
            reading = i in hit
            for h in hyps[i.incident_id]:
                v = hyp_variant(i.column, h.name)
                if h.kind == "keep":
                    _alias(run, rep.id, B, v, "full")
                elif h.kind == "drop" and single:
                    _alias(run, rep.id, B, v, "drop")
                elif not reading and h.kind != "drop" and single:
                    _alias(run, rep.id, B, v, "full")
                else:
                    _query(con, run, rep, B, v, schema_of(v))
