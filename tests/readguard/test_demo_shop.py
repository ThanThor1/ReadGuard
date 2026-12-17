"""Kiểm thử M4: ví dụ cửa hàng (SPEC §8.5)."""

import duckdb
import pandas as pd
import pytest

from readguard.detect.base import Incident
from readguard.engines.duck import run_report
from readguard.gate.decide import decide, envelope_json
from readguard.gate.hypotheses import report_hypotheses
from readguard.reports.registry import Report

KNOWN = ["COMPLETED", "CANCELLED", "REFUNDED"]
INC = Incident(
    "status@1", "shop_orders", "status", "new_value", 1, None, "exact", {"known_values": KNOWN}
)
SCHEMA = {"shop_orders": {"id": "INTEGER", "status": "VARCHAR", "price": "BIGINT"}}
REPORTS = {
    "net_revenue": "SELECT SUM(price) AS v FROM shop_orders WHERE status <> 'REFUNDED'",
    "refund_rate": "SELECT AVG(CASE WHEN status='REFUNDED' THEN 1.0 ELSE 0 END) AS v FROM shop_orders",
    "cancelled": "SELECT COUNT(*) AS v FROM shop_orders WHERE status='CANCELLED'",
    "order_count": "SELECT COUNT(*) AS v FROM shop_orders",
}


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect()
    c.execute("CREATE TABLE main.base (id INTEGER, status VARCHAR, price BIGINT)")
    rows = [("COMPLETED", 2700), ("CANCELLED", 120), ("REFUNDED", 120), ("PENDING_REFUND", 60)]
    i = 0
    for st, n in rows:
        c.execute(f"INSERT INTO main.base SELECT {i} + range, '{st}', 300000 FROM range({n})")
        i += n
    c.execute("CREATE SCHEMA v_full")
    c.execute("CREATE VIEW v_full.shop_orders AS SELECT * FROM main.base")
    for v in KNOWN:
        c.execute(f'CREATE SCHEMA "v_as_{v}"')
        c.execute(
            f'CREATE VIEW "v_as_{v}".shop_orders AS SELECT id, CASE WHEN status = '
            f"'PENDING_REFUND' THEN '{v}' ELSE status END AS status, price FROM main.base"
        )
    c.execute("CREATE SCHEMA v_drop")
    c.execute(
        "CREATE VIEW v_drop.shop_orders AS SELECT * FROM main.base WHERE status <> 'PENDING_REFUND'"
    )
    return c


def _results(con, sql):
    out = {"full": pd.DataFrame(run_report(con, "v_full", sql))}
    for v in KNOWN:
        out[f"hyp:as:{v}"] = pd.DataFrame(run_report(con, f"v_as_{v}", sql))
    out["hyp:drop"] = pd.DataFrame(run_report(con, "v_drop", sql))
    return out


def _decide(con, rid, tau, overrides=None):
    rep = Report(rid, "shop", "scalar", REPORTS[rid], hypothesis_overrides=overrides or {})
    res = _results(con, rep.sql)
    return decide(
        rep, 5, [INC], res, None, tau, schema=SCHEMA, stats={INC.incident_id: (False, 60)}
    ), res


@pytest.mark.parametrize(
    "rid,full,lo,hi,max_dev,m0,m5",
    [
        ("order_count", 3000, None, None, None, "full", "full"),
        ("net_revenue", 864_000_000, 846_000_000, 864_000_000, 18 / 864, "clean", "pass"),
        ("refund_rate", 0.04, 0.04, 0.06, 0.5, "clean", "clean"),
        ("cancelled", 120, 120, 180, 0.5, "clean", "clean"),
    ],
)
def test_bang_ky_vong(con, rid, full, lo, hi, max_dev, m0, m5):
    d0, res = _decide(con, rid, 0.0)
    d5, _ = _decide(con, rid, 0.05)
    assert res["full"]["v"][0] == pytest.approx(full)
    assert (d0.mode, d5.mode) == (m0, m5)
    if max_dev is None:
        assert d0.max_dev is None
        return
    assert d0.max_dev == pytest.approx(max_dev, abs=1e-12)
    env = envelope_json(d0)
    assert env[0][0]["v"] == pytest.approx(lo) and env[1][0]["v"] == pytest.approx(hi)


def test_net_revenue_drop_va_as_refunded_bang_846tr(con):
    _, res = _decide(con, "net_revenue", 0.0)
    assert res["hyp:drop"]["v"][0] == 846_000_000
    assert res["hyp:as:REFUNDED"]["v"][0] == 846_000_000


def test_thu_hep_gia_thuyet_tha_cancelled(con):
    ov = {"shop_orders.status": ["as:COMPLETED", "as:REFUNDED"]}
    d, _ = _decide(con, "cancelled", 0.0, ov)
    assert d.max_dev == 0 and d.mode == "pass"
    rep = Report("cancelled", "shop", "scalar", REPORTS["cancelled"], hypothesis_overrides=ov)
    assert [h.name for h in report_hypotheses(INC, rep)] == ["as:COMPLETED", "as:REFUNDED"]


def test_nhan_tieng_viet(con):
    """Kỳ vọng đổi có chủ đích ở M14 (§21.3, DECISIONS.md): khoảng gọi là "khoảng độ nhạy", nhãn clean nói rõ cách
    làm sạch, số viết kiểu Việt Nam. Đổi lần nữa ở M17 (§21.9, DECISIONS.md): báo cáo scalar một cột số liệt kê kết
    quả theo từng cách hiểu thay cho khoảng."""
    d, _ = _decide(con, "net_revenue", 0.05)
    assert d.label == (
        "Số trên dữ liệu hiện tại, gồm cả 60 dòng nghi lỗi ở status: mọi cách hiểu các dòng đó cho kết quả lệch không quá mức cho phép. Kết quả theo từng cách hiểu: "
        "nếu giá trị lạ thật ra là COMPLETED: 864.000.000 · nếu giá trị lạ thật ra là CANCELLED: 864.000.000 · "
        "nếu giá trị lạ thật ra là REFUNDED: 846.000.000 · nếu không tính các dòng nghi lỗi: 846.000.000 · "
        "nếu giữ nguyên dữ liệu hiện có: 864.000.000"
    )
    d, _ = _decide(con, "cancelled", 0.0)
    assert d.label == (
        "Số trên dữ liệu hiện tại, bỏ qua các sự kiện nghi lỗi ở status (60 dòng): dòng bị cập nhật giữ giá trị trước sự kiện, dòng mới chưa được tính. "
        "Nếu không bỏ qua mà hiểu các dòng đó theo từng cách: "
        "nếu giá trị lạ thật ra là COMPLETED: 120 · nếu giá trị lạ thật ra là CANCELLED: 180 · "
        "nếu giá trị lạ thật ra là REFUNDED: 120 · nếu không tính các dòng nghi lỗi: 120 · "
        "nếu giữ nguyên dữ liệu hiện có: 120."
    )
