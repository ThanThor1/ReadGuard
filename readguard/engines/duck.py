"""Thực thi báo cáo trên DuckDB (SPEC §10.1): SQL không sửa đổi, chỉ đổi search_path sang schema biến thể.

Mục đích: cách duy nhất để chạy một báo cáo trên một biến thể. Báo cáo đọc bảng không ghi schema (`FROM sales`),
nên trỏ search_path vào `v_revert_event` là báo cáo đọc khung nhìn sạch, mà SQL của chủ báo cáo không đổi một chữ.
Trong luồng: `ReadGuard._runner` gọi khi `decide_core` hỏi kết quả của một biến thể.
"""

from __future__ import annotations

from readguard.gate.deviation import normalize, to_json


def run_report(con, schema: str, sql: str, keys=()) -> list[dict]:
    """Chạy `sql` với `search_path = '<schema>,main'`; trả dòng chuẩn hóa (sắp theo keys, số → float)."""
    con.execute(f"SET search_path = '{schema},main'")
    try:
        cur = con.execute(sql)
        names = [d[0] for d in cur.description]
        rows = [dict(zip(names, r, strict=True)) for r in cur.fetchall()]
    finally:
        con.execute("SET search_path = 'main'")
    return normalize(rows, keys)


def run_report_json(con, schema: str, sql: str, keys=()) -> str:
    """Như `run_report`, trả JSON ổn định (benchmark ghi kết quả dạng này vào results.parquet)."""
    return to_json(run_report(con, schema, sql, keys))
