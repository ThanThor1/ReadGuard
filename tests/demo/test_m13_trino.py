"""M13 (SPEC §20.3) trên Trino + Iceberg: bộ phát hiện chạy trong dịch vụ, đầu vào chỉ có nhật ký CDC.

Nạp `base_new_value`, seed 0 bằng `load-trino --logs-only` (không có suspect_events, incidents của benchmark), chạy
dịch vụ với `SqlDetector` tới lô 7, dừng, chạy tiếp tới lô 12 (bộ phát hiện phải khôi phục đúng trạng thái). So
quyết định từng báo cáo, từng lô với cổng DuckDB (`ReadGuard` + `SqlDetector`) trên cùng dữ liệu.

Cần `demo/deploy/` đang chạy và `archive/2026-11-18_pilot/runs/base_new_value/seed=0`. Namespace riêng `cg_test13`.
"""

import json
import urllib.request

import pytest

from bench import BENCH_DIR
from bench.config import config_reports, load_config

RUN = BENCH_DIR.parent / "archive" / "2026-11-18_pilot" / "runs" / "base_new_value" / "seed=0"
NS = "cg_test13"
LAST = 12

pytestmark = pytest.mark.integration


def _trino_up() -> bool:
    try:
        with urllib.request.urlopen("http://localhost:18080/v1/info", timeout=5) as r:
            return json.loads(r.read()).get("starting") is False
    except OSError:
        return False


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    if not _trino_up():
        pytest.skip("Trino của demo/deploy chưa chạy")
    if not (RUN / "config.yaml").exists():
        pytest.skip(f"chưa có lần chạy {RUN}")
    mp = pytest.MonkeyPatch()
    mp.setenv("CG_NAMESPACE", NS)
    from bench.overview import simulate_batch
    from bench.sim import Simulation, stream_cache_dir
    from demo.load import INPUT_TABLES, load_trino
    from readguard.detect.checks import SqlDetector
    from readguard.engines import trino as T
    from readguard.ops import iceberg as I
    from readguard.ops.service import serve
    from readguard.overview import ReadGuard

    cfg = load_config(RUN / "config.yaml")
    reports = config_reports(cfg)
    cat = T.iceberg_catalog()
    for t in [*INPUT_TABLES, *T.output_tables(True), I.TABLE]:
        if cat.table_exists(f"{NS}.{t}"):
            cat.drop_table(f"{NS}.{t}")
    load_trino(RUN, until=LAST, logs_only=True)
    assert not cat.table_exists(f"{NS}.incidents")  # đầu vào chỉ có nhật ký
    state = tmp_path_factory.mktemp("m13") / "serve_state.duckdb"
    serve(reports, state, until=7, reset=True, detector=SqlDetector())
    serve(reports, state, until=LAST, detector=SqlDetector())  # khởi động lại giữa chừng
    res = cat.load_table(f"{NS}.report_results").scan().to_pandas()
    inc = cat.load_table(f"{NS}.incidents").scan().to_pandas()
    trino = {(r.report_id, int(r.batch)): (r.mode, int(r.read_batch)) for r in res.itertuples()}

    # Cùng dữ liệu trên DuckDB: cổng của sản phẩm với SqlDetector.
    duck = {}
    with Simulation(cfg, 0, stream_cache=stream_cache_dir(cfg, 0)) as sim:
        sim.gate = ReadGuard(sim.con, SqlDetector())
        for b in range(LAST + 1):
            st = simulate_batch(sim, b)
            for rid, d in sim.gate.decide(b, st, reports).items():
                duck[(rid, b)] = (d.mode, d.read_batch)
    yield trino, duck, inc
    mp.undo()


def test_bo_phat_hien_trong_dich_vu_tim_ra_su_co(runs):
    _, _, inc = runs
    first = inc.sort_values("batch").groupby("incident_id").batch.min()
    assert first.get("l_returnflag@10") == 10


def test_quyet_dinh_khop_duongduckdb(runs):
    trino, duck, _ = runs
    assert len(trino) == 16 * (LAST + 1)
    bad = {k: (v, duck[k]) for k, v in trino.items() if duck[k] != v}
    assert not bad
    assert any(m != "full" for m, _ in trino.values())
