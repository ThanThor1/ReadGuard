"""Bảng `report_compare` cho dashboard của demo đủ đường ống (M18), đúng cột mà `deploy/superset/build_dashboard.py`
đọc (`demo/serve.py::COMPARE_SCHEMA`):

- `value_gate`: số ReadGuard đang hiện (`report_results.value`, do dịch vụ ghi);
- `value_truth`, `value_nothing`: số đúng (luồng sạch) và số trên dữ liệu có lỗi, do ứng dụng tính (`app_reference`);
- `value_cb_branch`: circuit breaker theo nhánh, dựng lại theo cùng luật với `demo/serve.py::_CircuitBreaker`: báo
  cáo đọc cột của một sự cố đang mở (bảng `incidents` của dịch vụ) thì giữ số của lô trước.

Chỉ có lô mà dịch vụ đã xử lý. Tính lại toàn bộ rồi ghi đè, nên chạy lại bao nhiêu lần cũng được. Thiếu so với
`serve-trino`: `report_variants` (bảng q1 theo nhóm), vì dịch vụ của sản phẩm không chạy biến thể đối chứng.
"""

from __future__ import annotations

import functools
import gc
import time

import pyarrow as pa

from demo import DEMO_DIR
from demo.serve import COMPARE_SCHEMA
from readguard import schema as S
from readguard.engines.trino import iceberg_catalog, loaded_batch, ns, table
from readguard.gate.lineage import columns_read
from readguard.reports.registry import load_reports

# Hợp đồng báo cáo của demo đủ đường ống: SQL, ngưỡng như bench/reports, thêm tên tiếng Việt (description) và phòng
# phụ trách (owner). Container readguard gắn chính thư mục này vào /app/reports.
REPORTS = str(DEMO_DIR / "pipeline" / "reports" / "*.yaml")
POLL = 1.0


@functools.cache
def catalog():
    """Một catalog Iceberg cho cả tiến trình. Tạo catalog mới mỗi lần hỏi làm rò hệ thống tệp S3 (vòng tham chiếu, mỗi
    cái giữ socket): trang điều khiển tự tải lại vài giây một lần nên cạn 1 024 file mở sau vài phút (DECISIONS.md M18,
    cùng hiện tượng với dịch vụ ngày 2026-11-29)."""
    return iceberg_catalog()


def _read(cat, name: str, cols: list[str]):
    ident = f"{ns()}.{name}"
    if not cat.table_exists(ident):
        return None
    return cat.load_table(ident).scan(selected_fields=tuple(cols)).to_arrow().to_pylist()


def served_batches(cat) -> set[int]:
    rows = _read(cat, "report_results", ["batch"]) or []
    return {int(r["batch"]) for r in rows}


def wait_batch(b: int, t0: float, timeout: float = 1800.0) -> tuple[float, float]:
    """Đợi lô b qua hai chặng sau ứng dụng: CDC gắn tag `b<B>` (Iceberg), rồi dịch vụ ReadGuard ghi `report_results`
    của lô b. Trả số giây (tính từ `t0`, lúc ứng dụng bắt đầu ghi lô) tới khi xong từng chặng."""
    cat = catalog()
    t_cdc = t_rg = None
    while time.perf_counter() - t0 < timeout:
        if t_cdc is None and loaded_batch(cat) >= b:
            t_cdc = time.perf_counter() - t0
        if t_cdc is not None and b in served_batches(cat):
            t_rg = time.perf_counter() - t0
            return t_cdc, t_rg
        gc.collect()
        time.sleep(POLL)
    raise TimeoutError(
        f"Lô {b}: quá {timeout:.0f} s (CDC gắn tag: {t_cdc}); xem docker compose logs cdc readguard"
    )


def update(cat=None) -> int:
    """Dựng lại `report_compare` từ `report_results`, `incidents`, `app_reference`. Trả số dòng."""
    cat = cat or catalog()
    res = _read(cat, "report_results", ["report_id", "batch", "value"]) or []
    ref = _read(
        cat,
        "app_reference",
        [
            "report_id",
            "batch",
            "value_truth",
            "value_nothing",
            "drift_start",
            "drift_end",
            "fix_batch",
        ],
    )
    if not res or not ref:
        return 0
    inc = _read(cat, "incidents", ["batch", "column_name"]) or []
    open_cols: dict[int, set] = {}
    for r in inc:
        open_cols.setdefault(int(r["batch"]), set()).add((S.MONITORED_TABLE, r["column_name"]))
    gate = {(r["report_id"], int(r["batch"])): r["value"] for r in res}
    refs = {(r["report_id"], int(r["batch"])): r for r in ref}
    schema = {t: dict(S.COLS[t]) for t in S.LOGGED_TABLES}
    rows = []
    for rep in load_reports(REPORTS):
        if rep.kind != "scalar":
            continue
        reads = columns_read(rep.sql, schema)
        cb = None
        for b in sorted(b for (rid, b) in gate if rid == rep.id):
            x = refs.get((rep.id, b))
            if x is None:
                continue
            hit = bool(reads & open_cols.get(b, set()))
            cb = cb if hit and cb is not None else x["value_nothing"]
            rows.append(
                {
                    "report_id": rep.id,
                    "batch": b,
                    "value_gate": gate[(rep.id, b)],
                    "value_nothing": x["value_nothing"],
                    "value_cb_branch": cb,
                    "value_truth": x["value_truth"],
                    "drift_start": x["drift_start"],
                    "drift_end": x["drift_end"],
                    "fix_batch": x["fix_batch"],
                }
            )
    tbl = table(cat, "report_compare", COMPARE_SCHEMA)
    tbl.overwrite(pa.Table.from_pylist(rows, schema=COMPARE_SCHEMA))
    return len(rows)
