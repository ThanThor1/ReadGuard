"""M14: hợp đồng báo cáo, nhãn trung thực, phân loại khoảng độ nhạy, `max_range_rel`."""

import json
from pathlib import Path

import pytest
import yaml

from readguard import config, schema
from readguard.cli import main
from readguard.detect.base import Incident
from readguard.gate import deviation as dv
from readguard.gate.decide import NOT_GUARANTEED, RANGE_TOO_WIDE, _fmt, decide_core
from readguard.gate.guarantee import range_guaranteed
from readguard.reports import contract
from readguard.reports.registry import Report, from_dict, load_reports

ROOT = Path(__file__).resolve().parents[2]
TPCH = ROOT / "bench" / "readguard.yaml"
SHOP = ROOT / "tests" / "readguard" / "shop" / "readguard.yaml"


# ---- 14.1 hợp đồng báo cáo -------------------------------------------------------------------------------------
def _write(tmp: Path, name: str, d: dict) -> None:
    (tmp / f"{name}.yaml").write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")


GOOD = {"id": "r", "dashboard": "x", "kind": "scalar", "sql": "SELECT COUNT(*) AS v FROM sales"}


def _errors(tmp, d) -> list[str]:
    for p in tmp.glob("*.yaml"):
        p.unlink()
    _write(tmp, "r", d)
    _, err = contract.check(config.load(SHOP), str(tmp / "*.yaml"))
    return [e for es in err.values() for e in es]


def test_hop_dong_cua_benchmark_va_cua_hang_hop_le(capsys):
    assert (
        main(
            [
                "contract",
                "check",
                "--config",
                str(TPCH),
                "--reports",
                str(ROOT / "bench/reports/*.yaml"),
            ]
        )
        == 0
    )
    assert "hợp lệ: 16 báo cáo" in capsys.readouterr().out
    pat = str(ROOT / "tests/readguard/shop/reports/*.yaml")
    assert main(["contract", "check", "--config", str(SHOP), "--reports", pat]) == 0


@pytest.mark.parametrize(
    "change,needle",
    [
        ({"threshold": -0.1}, "`threshold` phải lớn hơn hoặc bằng 0"),
        ({"threshold": "nhỏ"}, "`threshold` phải là số"),
        ({"kind": "bang"}, "`kind` phải là một trong"),
        ({"owner_mode": "maybe"}, "`owner_mode` phải là một trong"),
        ({"clean_variant": "hoan_tac"}, "`clean_variant` phải là một trong"),
        ({"max_range_rel": "rộng"}, "`max_range_rel` phải là số hoặc null"),
        ({"max_range_rel": -1}, "`max_range_rel` phải lớn hơn hoặc bằng 0"),
        ({"owner": 5}, "`owner` phải là chữ"),
        ({"description": ["a"]}, "`description` phải là chữ"),
        ({"keys": "region"}, "`keys` phải là danh sách tên cột"),
        ({"kind": "grouped"}, "`keys` không được rỗng khi kind = grouped"),
        ({"foo": 1}, "trường không biết: `foo`"),
        ({"id": "có dấu"}, "`id` phải là tên định danh"),
        ({"hypothesis_overrides": ["as:web"]}, "`hypothesis_overrides` phải có dạng"),
        ({"sql": "SELEC FROM"}, "SQL không phân tích được"),
        (
            {"sql": "SELECT COUNT(*) FROM ghost"},
            "SQL đọc bảng `ghost` không có trong readguard.yaml",
        ),
        (
            {"sql": "SELECT SUM(nope) FROM sales"},
            "SQL đọc cột `nope` không có trong readguard.yaml",
        ),
        (
            {"hypothesis_overrides": {"sales.channel": ["keep"]}},
            "`keep` không phải tên giả thuyết có thể sinh ra cho luật new_value",
        ),
        (
            {"hypothesis_overrides": {"sales.amount": ["as:x"]}},
            "`as:x` không phải tên giả thuyết có thể sinh ra cho luật unit",
        ),
        (
            {"hypothesis_overrides": {"sales.coupon": ["drop"]}},
            "`drop` không phải tên giả thuyết có thể sinh ra cho luật null_spike",
        ),
        ({"hypothesis_overrides": {"sales.qty": ["keep"]}}, "`sales.qty` không phải cột giám sát"),
    ],
)
def test_contract_check_bat_tung_loi(tmp_path, change, needle):
    errs = _errors(tmp_path, {**GOOD, **change})
    assert any(needle in e for e in errs), errs


def test_contract_check_hop_le_va_doc_bang_tinh(tmp_path):
    d = {
        **GOOD,
        "sql": "SELECT SUM(p.list_price * s.qty) AS v FROM sales s JOIN products p ON p.code = s.product",
        "hypothesis_overrides": {
            "sales.channel": ["as:web", "drop"],
            "sales.amount": ["div:100", "keep"],
        },
        "owner": "Lan",
        "description": "doanh thu theo giá niêm yết",
        "clean_variant": "drop",
        "max_range_rel": 0.1,
        "threshold": 0.01,
    }
    assert _errors(tmp_path, d) == []


def test_contract_check_id_trung_va_ma_thoat(tmp_path, capsys):
    _write(tmp_path, "a", GOOD)
    _write(tmp_path, "b", GOOD)
    assert (
        main(["contract", "check", "--config", str(SHOP), "--reports", str(tmp_path / "*.yaml")])
        == 1
    )
    out = capsys.readouterr().out
    assert "trùng với" in out and "KHÔNG hợp lệ" in out
    assert (
        main(["contract", "check", "--config", str(SHOP), "--reports", str(tmp_path / "x*.yaml")])
        == 1
    )


def test_truong_moi_mac_dinh_giu_hanh_vi_cu():
    r = from_dict(GOOD)
    assert (r.owner, r.description, r.clean_variant, r.max_range_rel) == ("", "", "default", None)
    reps = load_reports(str(ROOT / "bench/reports/*.yaml"))
    assert all(r.clean_variant == "default" and r.max_range_rel is None for r in reps)
    with pytest.raises(ValueError):
        from_dict({**GOOD, "clean_variant": "x"})


# ---- 14.3 nhãn ---------------------------------------------------------------------------------------------------
KNOWN = ["COMPLETED", "CANCELLED", "REFUNDED"]
INC = Incident(
    "status@1", "shop_orders", "status", "new_value", 1, None, "exact", {"known_values": KNOWN}
)
SCHEMA = {"shop_orders": {"id": "INTEGER", "status": "VARCHAR", "price": "BIGINT"}}
# Kết quả (3000 đơn, 60 'PENDING_REFUND'): full, các giả thuyết, khung nhìn sạch.
RES = {
    "net_revenue": {
        "full": 864e6,
        "as:COMPLETED": 864e6,
        "as:CANCELLED": 864e6,
        "as:REFUNDED": 846e6,
        "drop": 846e6,
    },
    "refund_rate": {
        "full": 0.04,
        "as:COMPLETED": 0.04,
        "as:CANCELLED": 0.04,
        "as:REFUNDED": 0.06,
        "drop": 120 / 2940,
    },
}
SQL = {
    "net_revenue": "SELECT SUM(price) AS v FROM shop_orders WHERE status <> 'REFUNDED'",
    "refund_rate": "SELECT AVG(CASE WHEN status='REFUNDED' THEN 1.0 ELSE 0 END) AS v FROM shop_orders",
}


def _dec(rid, tau, view="revert_event", **kw):
    rep = Report(rid, "shop", "scalar", SQL[rid], **kw)

    def get(v):
        name = v.split(":", 2)[-1] if v.startswith("hyp:status:") else v
        x = RES[rid].get(name)
        return None if x is None else [{"v": x}]

    return decide_core(
        rep,
        5,
        [INC],
        get,
        None,
        tau,
        SCHEMA,
        stats={INC.incident_id: (False, 60, 0)},
        clean_view=view,
    )


# Nhãn của báo cáo scalar một cột số đổi có chủ đích ở M17: liệt kê kết quả theo từng
# cách hiểu thay cho khoảng. Chế độ, khoảng và phân loại kiểm ở đây không đổi.
RR = (
    "nếu giá trị lạ thật ra là COMPLETED: 0,04 · nếu giá trị lạ thật ra là CANCELLED: 0,04 · "
    "nếu giá trị lạ thật ra là REFUNDED: 0,06 · nếu không tính các dòng nghi lỗi: 0,0408163 · "
    "nếu giữ nguyên dữ liệu hiện có: 0,04"
)


def test_nhan_pass_thuong():
    """net_revenue (SUM có lọc): khoảng bảo đảm bao trọn, không hậu tố."""
    d = _dec("net_revenue", 0.05)
    assert d.mode == "pass" and d.range_guaranteed is True
    assert d.label == (
        "Số trên dữ liệu hiện tại, gồm cả 60 dòng nghi lỗi ở status: mọi cách hiểu các dòng đó cho kết quả lệch không quá mức cho phép. Khoảng độ nhạy: [846.000.000; 864.000.000]. Kết quả theo từng cách hiểu: "
        "nếu giá trị lạ thật ra là COMPLETED: 864.000.000 · nếu giá trị lạ thật ra là CANCELLED: 864.000.000 · "
        "nếu giá trị lạ thật ra là REFUNDED: 846.000.000 · nếu không tính các dòng nghi lỗi: 846.000.000 · "
        "nếu giữ nguyên dữ liệu hiện có: 864.000.000"
    )
    assert (json.loads(d.range_min), json.loads(d.range_max)) == ([{"v": 846e6}], [{"v": 864e6}])


def test_nhan_pass_khong_bao_dam_co_hau_to():
    """refund_rate (AVG): khoảng không bảo đảm, nhãn pass có hậu tố."""
    d = _dec("refund_rate", 0.6)
    assert d.mode == "pass" and d.range_guaranteed is False
    assert d.label == (
        "Số trên dữ liệu hiện tại, gồm cả 60 dòng nghi lỗi ở status: mọi cách hiểu các dòng đó cho kết quả lệch không quá mức cho phép. Khoảng độ nhạy: [0,04; 0,06]. Kết quả theo từng cách hiểu: "
        + RR
        + NOT_GUARANTEED
    )
    assert NOT_GUARANTEED == " (giả định mọi dòng lỗi cùng một nghĩa)"


def test_nhan_clean_hoan_tac():
    d = _dec("refund_rate", 0.0)
    assert d.mode == "clean" and d.clean_variant == "revert_event"
    assert d.label == (
        "Số trên dữ liệu hiện tại, bỏ qua các sự kiện nghi lỗi ở status (60 dòng): dòng bị cập nhật giữ giá trị trước sự kiện, dòng mới chưa được tính. "
        "Nếu không bỏ qua mà hiểu các dòng đó theo từng cách: " + RR + "."
    )


def test_nhan_clean_loai_dong():
    d = _dec("refund_rate", 0.0, view="drop")
    assert d.mode == "clean" and d.clean_variant == "drop"
    assert d.label == (
        "Số trên dữ liệu hiện tại, loại hẳn 60 dòng nghi lỗi ở status khỏi phép tính. "
        "Nếu giữ lại và hiểu các dòng đó theo từng cách: " + RR + "."
    )


def test_so_kieu_viet_nam():
    assert [_fmt(x) for x in (864e6, 0.04, 120 / 2940, 1234567.891, 3000, 0.0)] == [
        "864.000.000",
        "0,04",
        "0,0408163",
        "1.234.567,89",
        "3.000",
        "0",
    ]


def test_max_range_rel_chan_pass():
    """Khoảng [846tr, 864tr] rộng 18/864 ≈ 0.0208 so với full: max_range_rel 0.01 thì không pass, đi tiếp clean;
    0.05 thì vẫn pass; null (mặc định) như cũ."""
    assert _dec("net_revenue", 0.05).mode == "pass"
    assert _dec("net_revenue", 0.05, max_range_rel=0.05).mode == "pass"
    d = _dec("net_revenue", 0.05, max_range_rel=0.01)
    assert d.mode == "clean" and d.reason == RANGE_TOO_WIDE
    d = _dec("net_revenue", 0.05, max_range_rel=0.01, owner_mode="warn")
    assert d.mode == "warn" and d.reason == RANGE_TOO_WIDE
    env = ([{"v": 846e6}], [{"v": 864e6}])
    assert dv.width_rel(env, [{"v": 864e6}], ()) == pytest.approx(18 / 864)
    assert dv.width_rel(None, [{"v": 1.0}], ()) is None


# ---- 14.4 phân loại khoảng bảo đảm -----------------------------------------------------------------------------
# Kỳ vọng cho 16 báo cáo benchmark × cột lỗi của ba kiểu drift (True = bảo đảm).
EXPECTED = {
    "avg_discount": (True, True, False),
    "avg_qty_by_flag": (False, True, True),
    "late_ship_rate": (True, True, True),
    "line_count": (True, True, True),
    "nonreturned_lines": (True, True, True),
    "open_lines": (True, True, True),
    "order_status_mix": (True, True, True),
    "orders_total": (True, True, True),
    "q1": (False, False, False),
    "q6": (True, True, True),
    "return_rate": (False, True, True),
    "returned_qty": (True, True, True),
    "rev_by_priority": (True, True, True),
    "rev_by_shipmode": (True, True, True),
    "rev_total": (True, True, True),
    "top10_parts": (True, False, True),
}


def test_phan_loai_16_bao_cao():
    schema.use(config.load(TPCH))
    sch = {t: dict(c) for t, c in schema.COLS.items()}
    cols = [
        ("l_returnflag", "new_value"),
        ("l_extendedprice", "unit"),
        ("l_discount", "null_spike"),
    ]
    got = {
        r.id: tuple(range_guaranteed(r.sql, sch, [("lineitem", c, t)]) for c, t in cols)
        for r in load_reports(str(ROOT / "bench/reports/*.yaml"))
    }
    assert got == EXPECTED


@pytest.mark.parametrize(
    "sql,kind,ok",
    [
        ("SELECT COUNT(*) AS v FROM t WHERE f = 'R'", "new_value", True),
        ("SELECT SUM(q) AS v FROM t WHERE f IN ('A', 'N') AND q > 3", "new_value", True),
        ("SELECT SUM(CASE WHEN f = 'R' THEN q ELSE 0 END) AS v FROM t", "new_value", True),
        ("SELECT SUM(q) / COUNT(*) AS v FROM t WHERE f = 'R'", "new_value", False),
        ("SELECT AVG(q) AS v FROM t WHERE f = 'R'", "new_value", False),
        ("SELECT f, SUM(q) AS v FROM t GROUP BY f HAVING SUM(q) > 1", "new_value", False),
        ("SELECT SUM(q) AS v FROM t WHERE f = 'R' OR q > 3", "new_value", False),
        (
            "SELECT SUM(CASE WHEN f = 'R' THEN q WHEN f = 'A' THEN 1 END) AS v FROM t",
            "new_value",
            False,
        ),
        (
            "WITH x AS (SELECT * FROM t) SELECT COUNT(*) AS v FROM x WHERE f = 'R'",
            "new_value",
            False,
        ),
        ("SELECT COUNT(DISTINCT f) AS v FROM t", "new_value", False),
        ("SELECT SUM(p * q) AS v FROM t", "unit", True),
        ("SELECT SUM(p) AS v FROM t WHERE p > 100", "unit", False),
        ("SELECT SUM(p / q) AS v FROM t", "unit", False),
        ("SELECT MAX(p) AS v FROM t", "unit", False),
    ],
)
def test_phan_loai_cac_dang_sql(sql, kind, ok):
    col = {"new_value": "f", "unit": "p"}[kind]
    sch = {"t": {"f": "VARCHAR", "q": "INTEGER", "p": "DOUBLE"}}
    assert range_guaranteed(sql, sch, [("t", col, kind)]) is ok


def test_nhieu_su_co_khong_bao_dam():
    sch = {"t": {"f": "VARCHAR", "q": "INTEGER", "p": "DOUBLE"}}
    sql = "SELECT SUM(p) AS v FROM t WHERE f = 'R'"
    assert range_guaranteed(sql, sch, []) is True
    assert range_guaranteed(sql, sch, [("t", "f", "new_value"), ("t", "p", "unit")]) is False
