"""M7 (SPEC §14): T2 và T3 trên Trino + Iceberg ở 5 lô đầu của base_new_value, seed 0.

Cần: hạ tầng `demo/deploy/` đang chạy và lần chạy DuckDB `archive/2026-11-18_pilot/runs/base_new_value/seed=0` (results.parquet, trace.parquet).
Chạy: `.venv-cg/bin/python -m pytest tests -m integration`. Dùng namespace riêng `cg_test` nên không đụng
dữ liệu demo trong `cg`.
"""

import json
import urllib.request

import pytest

from bench import BENCH_DIR

RUN = BENCH_DIR.parent / "archive" / "2026-11-18_pilot" / "runs" / "base_new_value" / "seed=0"
N = 5

pytestmark = pytest.mark.integration


def _trino_up() -> bool:
    try:
        with urllib.request.urlopen("http://localhost:18080/v1/info", timeout=5) as r:
            return json.loads(r.read()).get("starting") is False
    except OSError:
        return False


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    if not _trino_up():
        pytest.skip("Trino của demo/deploy chưa chạy")
    if not (RUN / "results.parquet").exists() or not (RUN / "trace.parquet").exists():
        pytest.skip(f"chưa có lần chạy DuckDB {RUN}")
    mp = pytest.MonkeyPatch()
    mp.setenv("CG_M7_NS", "cg_test")
    from demo.load import load_trino
    from demo.serve import serve_trino

    load_trino(RUN, until=N, reset=True)
    s = serve_trino(RUN, until=N, reset=True)
    yield s
    mp.undo()


def test_t2_ket_qua_khop_duckdb(served):
    assert served["batches"] == list(range(N + 1))
    assert served["n_checked"] >= 2 * 16 * (N + 1)  # full và truth của 16 báo cáo ở mỗi lô
    assert served["mismatch"] == []


def test_t3_quyet_dinh_khop_replay(served):
    assert served["decision_mismatch"] == []
