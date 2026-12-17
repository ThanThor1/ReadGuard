"""M13 (SPEC §20): ReadGuard trên một bộ dữ liệu không phải TPC-H, chỉ bằng file cấu hình.

Cửa hàng bán lẻ (`tests/readguard/shop/readguard.yaml`): bảng `sales` (khóa hai cột `store_id`, `sale_no`), `customers`,
bảng tĩnh `products`; giám sát `channel` (giá trị lạ), `amount` (đổi đơn vị, theo `qty` và nhóm `product`, giá tham
chiếu `products.list_price`), `coupon` (ô trống tăng). Bộ phát hiện bằng luật của sản phẩm, không có benchmark.

Kịch bản: lô 1–3 bình thường; từ lô 4 một phần đơn mới ghi kênh 'kiosk'; ở lô 6 một nửa đơn mới ghi giá nhân 100.
"""

import dataclasses
from decimal import Decimal
from pathlib import Path

import duckdb
import numpy as np
import pyarrow as pa
import pytest

from readguard import config, schema
from readguard.detect.checks import SqlDetector
from readguard.engines.duck import run_report
from readguard.ops import actions as A
from readguard.overview import ReadGuard
from readguard.reports.registry import Report
from readguard.state.incremental import init_state

CFG = Path(__file__).parent / "shop" / "readguard.yaml"
PRICES = {f"P{i}": 10.0 + 10 * i for i in range(10)}
CHANNELS = ["web", "store", "phone"]
LAST = 8
REPORTS = [
    Report("total_amount", "shop", "scalar", "SELECT SUM(amount) AS v FROM sales"),
    Report(
        "web_share",
        "shop",
        "scalar",
        "SELECT AVG(CASE WHEN channel = 'web' THEN 1.0 ELSE 0 END) AS v FROM sales",
    ),
    Report("n_customers", "shop", "scalar", "SELECT COUNT(*) AS v FROM customers"),
    Report(
        "qty_by_region",
        "shop",
        "grouped",
        "SELECT c.region, SUM(s.qty) AS q FROM sales s JOIN customers c USING (customer_id) "
        "GROUP BY c.region",
        keys=("region",),
    ),
]


class Shop:
    """Nguồn CDC giả lập của cửa hàng: ghi nhật ký `dirty_*_log` như một hệ thống thật, trả sự kiện từng lô."""

    def __init__(self, con) -> None:
        self.con = con
        self.rng = np.random.Generator(np.random.PCG64(7))
        self.lsn = 0
        self.rows: dict[tuple, dict] = {}
        self.inflated: set[tuple] = set()  # khóa của đơn mới bị ghi giá nhân 100
        self.kiosk: set[tuple] = set()  # khóa của đơn mới ghi kênh 'kiosk'
        for t in schema.LOGGED_TABLES:
            con.execute(schema.ddl(schema.log_table("dirty", t), schema.log_cols(t)))

    def sale(self, store: str, no: int, B: int) -> dict:
        p = f"P{int(self.rng.integers(10))}"
        q = int(self.rng.integers(1, 6))
        amount = round(q * PRICES[p] * float(self.rng.uniform(0.98, 1.02)), 2)
        coupon = None if self.rng.random() < 0.05 else round(float(self.rng.uniform(0, 5)), 2)
        ch = CHANNELS[int(self.rng.integers(3))]
        if B >= 4 and self.rng.random() < 0.3:
            ch = "kiosk"
            self.kiosk.add((store, no))
        if B == 6 and self.rng.random() < 0.5:
            amount = round(amount * 100, 2)
            self.inflated.add((store, no))
        cid = int(self.rng.integers(50))
        return {
            "store_id": store,
            "sale_no": no,
            "customer_id": cid,
            "product": p,
            "qty": q,
            "amount": amount,
            "channel": ch,
            "coupon": coupon,
        }

    def write(self, B: int, events: dict[str, list[dict]]) -> dict[str, pa.Table]:
        out = {}
        for t in schema.LOGGED_TABLES:
            rows = []
            for op, r in events[t]:
                self.lsn += 1
                if "amount" in r:  # DECIMAL(12,2)
                    r = {**r, "amount": Decimal(f"{r['amount']:.2f}")}
                rows.append({**r, "_batch_id": B, "_lsn": self.lsn, "_op": op})
            a = pa.Table.from_pylist(rows, schema=schema.arrow_schema(schema.log_cols(t)))
            self.con.register("_new", a)
            self.con.execute(f"INSERT INTO {schema.log_table('dirty', t)} SELECT * FROM _new")
            self.con.unregister("_new")
            out[t] = a
        return out

    def lot0(self) -> None:
        cust = [("c", {"customer_id": i, "region": ["north", "south"][i % 2]}) for i in range(50)]
        sales = []
        for store in ("S1", "S2"):
            for no in range(200):
                r = self.sale(store, no, 0)
                self.rows[(store, no)] = r
                sales.append(("c", r))
        self.write(0, {"customers": cust, "sales": sales})

    def batch(self, B: int) -> dict[str, pa.Table]:
        sales = []
        for _ in range(30):
            store = ("S1", "S2")[int(self.rng.integers(2))]
            no = max(n for s, n in self.rows if s == store) + 1
            r = self.sale(store, no, B)
            self.rows[(store, no)] = r
            sales.append(("c", r))
        for k in sorted(self.rows)[
            : 20 * B : B
        ]:  # sửa số lượng của vài đơn cũ, giá theo đúng đơn giá
            r = dict(self.rows[k])
            if k in self.inflated:
                continue
            r["qty"] = r["qty"] + 1
            r["amount"] = round(r["amount"] / (r["qty"] - 1) * r["qty"], 2)
            self.rows[k] = r
            sales.append(("u", r))
        return self.write(B, {"customers": [], "sales": sales})


def _story(cfg, store_dir, reports, accept=True, at6=None):
    """Chạy kịch bản cửa hàng lô 0–LAST với cấu hình `cfg`; trả (quyết định từng lô, nguồn, (sạch, đáp án) lô 6,
    bảng trạng thái). Dùng chung cho test M13 và test chính sách khung nhìn sạch của M14."""
    old = schema._cfg
    schema.use(cfg)
    con = duckdb.connect()
    con.execute("CREATE TABLE main.products (code VARCHAR, list_price DOUBLE)")
    con.executemany("INSERT INTO main.products VALUES (?, ?)", list(PRICES.items()))
    shop = Shop(con)
    shop.lot0()
    init_state(
        con,
        {t: f"(SELECT * FROM dirty_{t}_log WHERE _batch_id = 0)" for t in schema.LOGGED_TABLES},
    )
    store = A.DuckActions(store_dir / "actions.duckdb")
    gate = ReadGuard(con, SqlDetector(), actions=store)
    out = {}
    clean6 = expect6 = None
    for B in range(LAST + 1):
        ev = None if B == 0 else shop.batch(B)
        st = gate.ingest(B, ev)
        out[B] = (st, gate.decide(B, st, reports))
        if B == 6:
            # Khung nhìn sạch ở lô 6 và đáp án: tổng không có đơn bị nhân giá, không có đơn 'kiosk' (đang nghi lỗi).
            clean6 = run_report(con, "v_revert_event", REPORTS[0].sql)[0]["v"]
            skip = shop.inflated | shop.kiosk
            expect6 = sum(float(r["amount"]) for k, r in shop.rows.items() if k not in skip)
            if accept:
                A.request(store, "channel@4", "accept", "Mai", "kiosk là kênh bán mới")
            if at6 is not None:  # thao tác khác sau lô 6 (M19: chủ báo cáo đổi cài đặt)
                at6(store)
    tables = {r[0] for r in con.execute("SELECT table_name FROM duckdb_tables()").fetchall()}
    con.close()
    schema._cfg = old
    return out, shop, (clean6, expect6), tables


@pytest.fixture(scope="module")
def story(tmp_path_factory):
    return _story(config.load(CFG), tmp_path_factory.mktemp("shop"), REPORTS)


def modes(dec) -> dict[str, str]:
    return {k: d.mode for k, d in dec.items()}


def test_khong_co_ten_tpch(story):
    """Mọi bảng trạng thái mang tên của bộ dữ liệu này, không có tên nào của TPC-H."""
    *_, tables = story
    assert {
        "dirty_cur_sales",
        "dirty_cur_customers",
        "dirty_lastclean_sales",
        "dirty_replay_sales",
    } <= tables
    assert not [t for t in tables if "lineitem" in t or "orders" in t or "part" in t]


def test_truoc_drift_moi_bao_cao_full(story):
    out, *_ = story
    for B in range(4):
        st, dec = out[B]
        assert st.incidents == [] and set(modes(dec).values()) == {"full"}, B


def test_gia_tri_la_chi_cach_ly_bao_cao_doc_cot_do(story):
    out, *_ = story
    st, dec = out[4]
    assert [(i.incident_id, i.drift_type, i.certainty) for i in st.incidents] == [
        ("channel@4", "new_value", "exact")
    ]
    assert st.incidents[0].params["known_values"] == ["phone", "store", "web"]
    m = modes(dec)
    assert m["web_share"] in ("pass", "clean") and m["web_share"] != "full"
    assert m["total_amount"] == m["n_customers"] == m["qty_by_region"] == "full"


def test_doi_don_vi_hoan_tac_dung_dong(story):
    """Lô 6: giá nhân 100 ở một nửa đơn mới → sự cố unit; tổng doanh thu hiện số đã hoàn tác, đúng bằng tổng không
    có các đơn bị nhân."""
    out, shop, (clean6, expect6), _ = story
    st, dec = out[6]
    unit = [i for i in st.incidents if i.column == "amount"]
    assert len(unit) == 1 and unit[0].drift_type == "unit" and unit[0].params["factor"] == 100
    assert st.stats[unit[0].incident_id].n_suspect_cur == len(shop.inflated) > 0
    d = dec["total_amount"]
    assert d.mode == "clean"
    assert abs(clean6 - expect6) <= 1e-9 * expect6
    assert dec["n_customers"].mode == "full"


def test_xac_nhan_kiosk_tu_lo_ke_tiep(story):
    """Xác nhận 'kiosk' sau lô 6 → từ lô 7 báo cáo đọc `channel` về full kèm nhãn; sự cố `amount` vẫn xử lý."""
    out, *_ = story
    _, dec6 = out[6]
    assert dec6["web_share"].mode != "full"
    for B in (7, 8):
        _, dec = out[B]
        assert dec["web_share"].mode == "full"
        assert "Giá trị 'kiosk' được xác nhận hợp lệ từ lô 7." in dec["web_share"].label


# ---- M14 (SPEC §21.2): chọn khung nhìn sạch theo kiểu lỗi -----------------------------------------------------------
WEB_AMOUNT = Report(
    "web_amount", "shop", "scalar", "SELECT SUM(amount) AS v FROM sales WHERE channel = 'web'"
)


@pytest.fixture(scope="module")
def story_policy(tmp_path_factory):
    """Cùng kịch bản, cấu hình thêm `clean_policy: {new_value: drop}`; không xác nhận 'kiosk'."""
    cfg = dataclasses.replace(config.load(CFG), clean_policy={"new_value": "drop"})
    return _story(cfg, tmp_path_factory.mktemp("shop_policy"), [*REPORTS, WEB_AMOUNT], False)


def test_khong_co_clean_policy_thi_hoan_tac_theo_su_kien(story):
    """Không có khối clean_policy: chế độ clean dùng revert_event như trước M14."""
    out, *_ = story
    _, dec = out[6]
    assert dec["total_amount"].mode == "clean"
    assert dec["total_amount"].clean_variant == "revert_event"
    assert dec["total_amount"].label.startswith(
        "Số trên dữ liệu hiện tại, bỏ qua các sự kiện nghi lỗi "
    )


def test_clean_policy_gia_tri_la_loai_dong(story_policy):
    """new_value → drop: báo cáo chỉ đọc `channel` ở chế độ clean dùng v_drop; unit vẫn revert_event."""
    out, *_ = story_policy
    _, dec = out[4]
    assert dec["web_share"].mode == "clean"
    assert dec["web_share"].clean_variant == "drop"
    assert dec["web_share"].label.startswith("Số trên dữ liệu hiện tại, loại hẳn ")
    _, dec6 = out[6]
    assert (
        dec6["total_amount"].mode == "clean"
        and dec6["total_amount"].clean_variant == "revert_event"
    )


def test_clean_policy_bao_cao_doc_hai_kieu_loi_dung_mac_dinh(story_policy):
    """Báo cáo đọc cả `channel` (new_value → drop) và `amount` (unit → revert_event): hai khung nhìn khác nhau nên
    dùng mặc định revert_event (DECISIONS.md, M14)."""
    out, *_ = story_policy
    st, dec = out[6]
    assert {i.drift_type for i in st.incidents} == {"new_value", "unit"}
    d = dec["web_amount"]
    assert sorted(d.incidents) == ["amount@6", "channel@4"]
    assert d.mode != "clean" or d.clean_variant == "revert_event"
    from readguard.gate.policy import clean_view

    assert clean_view(WEB_AMOUNT, st.incidents, {"new_value": "drop"}) == "revert_event"
    only_nv = [i for i in st.incidents if i.drift_type == "new_value"]
    assert clean_view(WEB_AMOUNT, only_nv, {"new_value": "drop"}) == "drop"
    rep = dataclasses.replace(WEB_AMOUNT, clean_variant="drop")
    assert clean_view(rep, st.incidents, {}) == "drop"  # hợp đồng báo cáo ưu tiên hơn chính sách


def test_bao_cao_cua_hang_trong_yaml_trung_REPORTS():
    """Hợp đồng báo cáo của cửa hàng (tests/readguard/shop/reports/) trùng các báo cáo dùng trong test."""
    from readguard.reports.registry import load_reports

    got = {
        r.id: (r.kind, r.sql, r.keys) for r in load_reports(str(CFG.parent / "reports" / "*.yaml"))
    }
    assert got == {r.id: (r.kind, r.sql, r.keys) for r in REPORTS}


# ---- M19: chủ báo cáo đổi mức lệch và cách xử lý trên trang theo dõi ------------------------------------------------
def test_chu_bao_cao_doi_muc_lech_va_cach_xu_ly_tu_lo_ke_tiep(tmp_path):
    """Sau lô 6: `total_amount` chọn "chỉ cảnh báo", `web_share` nới mức lệch lên 25%. Lô 6 giữ nguyên (clean); từ
    lô 7, `total_amount` ở warn và `web_share` ở pass (độ lệch giữa các cách hiểu 0,20–0,22 ≤ 0,25)."""
    from readguard.ops import settings as ST

    def owner(store):
        st = ST.companion(store)
        ST.request(st, "total_amount", 0.0, "warn", "Lan", "muốn thấy số thật kèm cảnh báo")
        ST.request(st, "web_share", 0.25, "auto", "Mai", "chỉ theo dõi xu hướng")

    out, *_ = _story(config.load(CFG), tmp_path, REPORTS, False, owner)
    assert modes(out[6][1])["total_amount"] == modes(out[6][1])["web_share"] == "clean"
    for B in (7, 8):
        m = modes(out[B][1])
        assert m["total_amount"] == "warn", B
        assert m["web_share"] == "pass", B
        assert m["n_customers"] == m["qty_by_region"] == "full"
    assert "chủ báo cáo chọn chỉ cảnh báo" in out[7][1]["total_amount"].label
