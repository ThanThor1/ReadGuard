"""Bất biến trên đầu ra benchmark (chốt khóa luận, SPEC §8.4): cổng không bao giờ `pass` khi tập giả thuyết của một sự
cố mà báo cáo đọc là rỗng nghĩa. Chạy trên `bench/runs/<cấu hình>/seed=*/` của mọi cấu hình đã chạy (vết ở tham số
mặc định); bỏ qua nếu chưa có lần chạy nào."""

import json

import pandas as pd
import pytest

from bench import BENCH_DIR
from bench.config import config_reports
from bench.configs import variants
from readguard import schema as S
from readguard.detect.base import Incident
from readguard.gate.decide import trivial
from readguard.gate.hypotheses import report_hypotheses
from readguard.gate.lineage import columns_read

# Lần chạy của thực nghiệm thử nghiệm, lưu ở archive/ từ 2026-11-18 (DECISIONS.md).
RUNS = BENCH_DIR.parent / "archive" / "2026-11-18_pilot" / "runs"


def test_khong_pass_khi_gia_thuyet_rong_nghia():
    cfgs = [c for c in variants() if (RUNS / c.id).is_dir()]
    if not cfgs:
        pytest.skip("chưa có bench/runs")
    schema = {t: dict(S.COLS[t]) for t in S.LOGGED_TABLES}
    bad, checked, n_pass = [], 0, 0
    for cfg in cfgs:
        reps = {r.id: r for r in config_reports(cfg)}
        reads = {rid: columns_read(r.sql, schema) for rid, r in reps.items()}
        for seed_dir in sorted((RUNS / cfg.id).glob("seed=*")):
            tr, inc = seed_dir / "trace.parquet", seed_dir / "incidents.parquet"
            if not tr.exists() or not inc.exists():
                continue
            checked += 1
            t = pd.read_parquet(tr, columns=["strategy", "report_id", "batch", "mode"])
            t = t[(t.strategy == "gate_revert_event") & (t["mode"] == "pass")]
            if t.empty:
                continue
            by_batch = {b: g for b, g in pd.read_parquet(inc).groupby("batch")}
            for r in t.itertuples():
                n_pass += 1
                for i in by_batch.get(r.batch, pd.DataFrame()).itertuples():
                    if (S.MONITORED_TABLE, i.column) not in reads[r.report_id]:
                        continue
                    x = Incident(
                        i.incident_id,
                        S.MONITORED_TABLE,
                        i.column,
                        i.drift_type,
                        i.start_batch,
                        None,
                        i.certainty,
                        json.loads(i.params_json),
                    )
                    if all(trivial(h) for h in report_hypotheses(x, reps[r.report_id])):
                        bad.append((cfg.id, seed_dir.name, r.report_id, int(r.batch)))
    assert checked > 0
    assert not bad, bad[:20]
