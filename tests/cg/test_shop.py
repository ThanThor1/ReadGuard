"""M13 (SPEC §20): ContractGate trên một bộ dữ liệu không phải TPC-H, chỉ bằng file cấu hình.

Cửa hàng bán lẻ (`tests/cg/shop/contractgate.yaml`): bảng `sales` (khóa hai cột `store_id`, `sale_no`), `customers`,
bảng tĩnh `products`; giám sát `channel` (giá trị lạ), `amount` (đổi đơn vị, theo `qty` và nhóm `product`, giá tham
chiếu `products.list_price`), `coupon` (ô trống tăng). Bộ phát hiện bằng luật của sản phẩm, không có benchmark.

Kịch bản: lô 1–3 bình thường; từ lô 4 một phần đơn mới ghi kênh 'kiosk'; ở lô 6 một nửa đơn mới ghi giá nhân 100.
"""

from decimal import Decimal
from pathlib import Path

import duckdb
import numpy as np
import pyarrow as pa
import pytest

from cg import config, schema
from cg.detect.rules import RulesDetector
from cg.engines.duck import run_report
from cg.ops import actions as A
from cg.overview import ContractGate
from cg.reports.registry import Report
from cg.state.incremental import init_state

CFG = Path(__file__).parent / "shop" / "contractgate.yaml"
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


@pytest.fixture(scope="module")
def story(tmp_path_factory):
    old = schema._cfg
    schema.use(config.load(CFG))
    con = duckdb.connect()
    con.execute("CREATE TABLE main.products (code VARCHAR, list_price DOUBLE)")
    con.executemany("INSERT INTO main.products VALUES (?, ?)", list(PRICES.items()))
    shop = Shop(con)
    shop.lot0()
    init_state(
        con,
        {t: f"(SELECT * FROM dirty_{t}_log WHERE _batch_id = 0)" for t in schema.LOGGED_TABLES},
    )
    store = A.DuckActions(tmp_path_factory.mktemp("shop") / "actions.duckdb")
    gate = ContractGate(con, RulesDetector(), actions=store)
    out = {}
    for B in range(LAST + 1):
        ev = None if B == 0 else shop.batch(B)
        st = gate.ingest(B, ev)
        out[B] = (st, gate.decide(B, st, REPORTS))
        if B == 6:
            # Khung nhìn sạch ở lô 6 và đáp án: tổng không có đơn bị nhân giá, không có đơn 'kiosk' (đang nghi lỗi).
            clean6 = run_report(con, "v_revert_event", REPORTS[0].sql)[0]["v"]
            skip = shop.inflated | shop.kiosk
            expect6 = sum(float(r["amount"]) for k, r in shop.rows.items() if k not in skip)
            A.request(store, "channel@4", "accept", "Mai", "kiosk là kênh bán mới")
    tables = {r[0] for r in con.execute("SELECT table_name FROM duckdb_tables()").fetchall()}
    yield out, shop, (clean6, expect6), tables
    con.close()
    schema._cfg = old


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
