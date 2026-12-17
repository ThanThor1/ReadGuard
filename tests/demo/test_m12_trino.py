"""M12 (SPEC §19.6) trên Trino + Iceberg: dịch vụ `readguard.ops.service.serve`, thao tác lưu ở Iceberg.

Kịch bản 'X' của `base_new_value`, seed 0 (lần chạy chuẩn SF 0.1): hai người bấm "Xác nhận không phải lỗi" cùng lúc
trong khi dịch vụ đang xử lý lô 12; dịch vụ dừng sau lô 14 rồi chạy lại; "Mở lại" sau lô 16. Quyết định so với vết
của lần chạy DuckDB (như T3), và với báo cáo đọc l_returnflag ở lô 13–16 thì phải là full kèm nhãn.

Cần `demo/deploy/` đang chạy và `archive/2026-11-18_pilot/runs/base_new_value/seed=0` (trace.parquet). Namespace riêng `cg_test12`.
"""

import json
import threading
import urllib.request

import pandas as pd
import pytest

from bench import BENCH_DIR
from bench.config import config_reports, load_config

RUN = BENCH_DIR.parent / "archive" / "2026-11-18_pilot" / "runs" / "base_new_value" / "seed=0"
NS = "cg_test12"
LAST = 18
INC = "l_returnflag@10"
NOTE = "Giá trị 'X' được xác nhận hợp lệ từ lô 13. Kiểm tra SQL báo cáo có cần xử lý giá trị này không."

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
    if not (RUN / "trace.parquet").exists():
        pytest.skip(f"chưa có lần chạy DuckDB {RUN}")
    mp = pytest.MonkeyPatch()
    mp.setenv("CG_M7_NS", NS)
    from demo.load import INPUT_TABLES, load_trino
    from readguard.engines import trino as T
    from readguard.ops import actions as A
    from readguard.ops import iceberg as I
    from readguard.ops.service import serve

    cat = T.iceberg_catalog()
    for t in [*INPUT_TABLES, *T.output_tables(), I.TABLE]:
        if cat.table_exists(f"{NS}.{t}"):
            cat.drop_table(f"{NS}.{t}")
    load_trino(RUN, until=LAST)
    reports = config_reports(load_config(RUN / "config.yaml"))
    state = tmp_path_factory.mktemp("m12_trino") / "serve_state.duckdb"
    created = []

    # Hai tiến trình (ở đây: hai luồng, mỗi luồng một catalog riêng) bấm xác nhận đúng lúc lô 12 đang chạy.
    orig = T.TrinoGate._update_revert_event

    def during(self, b):
        orig(self, b)
        if b == 12:

            def click(who):
                _, new = A.request(I.IcebergActions(), INC, "accept", who, "mã trả hàng mới")
                created.append(new)

            ts = [threading.Thread(target=click, args=(w,)) for w in ("Lan", "Minh")]
            for t in ts:
                t.start()
            for t in ts:
                t.join()

    mp.setattr(T.TrinoGate, "_update_revert_event", during)
    serve(reports, state, until=14, reset=True, log=print)
    mp.setattr(T.TrinoGate, "_update_revert_event", orig)
    # Dừng rồi chạy lại: tiến trình mới đọc sổ sách cục bộ và incident_actions từ Iceberg.
    serve(reports, state, until=16, log=print)
    A.request(I.IcebergActions(), INC, "reopen", "Minh", "xác nhận nhầm")
    serve(reports, state, until=LAST, log=print)

    res = cat.load_table(f"{NS}.report_results").scan().to_pandas()
    log = I.IcebergActions().read()
    yield res, log, created
    mp.undo()


def _trace():
    tr = pd.read_parquet(RUN / "trace.parquet")
    tr = tr[tr.strategy == "gate_revert_event"]
    return {(r.report_id, int(r.batch)): (r.mode, int(r.read_batch)) for r in tr.itertuples()}


def test_hai_nguoi_bam_cung_luc_chi_mot_ban_ghi(served):
    _, log, created = served
    assert sorted(created) == [False, True]
    assert sorted((r.action, r.effective_batch or -1) for r in log) == [
        ("accept", -1),
        ("accept", 13),
        ("reopen", -1),
        ("reopen", 17),
    ]


def test_quyet_dinh_theo_lo(served):
    res, _, _ = served
    trace = _trace()
    assert sorted(res.batch.unique()) == list(range(LAST + 1))
    assert len(res) == 16 * (LAST + 1)  # mỗi lô một dòng mỗi báo cáo: không lô nào bị ghi hai lần
    for r in res.itertuples():
        b = int(r.batch)
        ids = json.loads(r.incident_ids)
        if 13 <= b <= 16 and json.loads(r.accepted_incidents):
            assert (r.mode, r.read_batch, r.label, ids) == ("full", b, NOTE, []), (r.report_id, b)
        else:
            assert (r.mode, int(r.read_batch)) == trace[(r.report_id, b)], (r.report_id, b)
            assert json.loads(r.accepted_incidents) == []
    affected = res[(res.batch.between(13, 16)) & (res.accepted_incidents != "[]")]
    assert len(affected) > 0
    assert any(trace[(r.report_id, int(r.batch))][0] != "full" for r in affected.itertuples())
