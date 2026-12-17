"""Tích hợp: hai sự cố chồng lấn trên hai cột mà một báo cáo cùng đọc; pin phải giữ lô trước sự cố sớm nhất đã từng
ảnh hưởng, kể cả khi sự cố đó đã đóng (SPEC §8.4, DECISIONS.md "Pin theo chuỗi sự cố").

Cửa hàng bán lẻ của test_shop: `channel@4` ('kiosk', lô 4–5) đóng ở lô 7 khi nguồn sửa các đơn đó; `amount@6` (giá nhân
100) không bao giờ được sửa. Báo cáo `web_amount` đọc cả hai cột.
"""

from pathlib import Path

import duckdb
import pyarrow as pa
import pytest
from test_shop import CFG, PRICES, Shop

from readguard import config, schema
from readguard.detect.checks import SqlDetector
from readguard.ops import actions as A
from readguard.overview import ReadGuard
from readguard.reports.registry import Report
from readguard.state.incremental import init_state

WEB_AMOUNT = Report(
    "web_amount", "shop", "scalar", "SELECT SUM(amount) AS v FROM sales WHERE channel = 'web'"
)
LAST = 9


class FixedShop(Shop):
    """'kiosk' chỉ ở lô 4–5; ở lô 7 nguồn sửa mọi đơn kiosk về 'web'."""

    def sale(self, store, no, B):
        r = super().sale(store, no, B)
        if B > 5 and r["channel"] == "kiosk":
            r["channel"] = "web"
            self.kiosk.discard((store, no))
        return r

    def batch(self, B):
        out = super().batch(B)
        if B != 7:
            return out
        fixed = []
        for k in sorted(self.kiosk):
            r = {**self.rows[k], "channel": "web"}
            self.rows[k] = r
            fixed.append(("u", r))
        self.kiosk.clear()
        more = self.write(B, {"customers": [], "sales": fixed})
        return {
            "customers": out["customers"],
            "sales": pa.concat_tables([out["sales"], more["sales"]]),
        }


def run(tmp: Path, accept_channel: bool):
    old = schema._cfg
    schema.use(config.load(CFG))
    con = duckdb.connect()
    con.execute("CREATE TABLE main.products (code VARCHAR, list_price DOUBLE)")
    con.executemany("INSERT INTO main.products VALUES (?, ?)", list(PRICES.items()))
    shop = FixedShop(con)
    shop.lot0()
    init_state(
        con, {t: f"(SELECT * FROM dirty_{t}_log WHERE _batch_id = 0)" for t in schema.LOGGED_TABLES}
    )
    store = A.DuckActions(tmp / "actions.duckdb")
    gate = ReadGuard(con, SqlDetector(), actions=store)
    out = {}
    for B in range(LAST + 1):
        st = gate.ingest(B, None if B == 0 else shop.batch(B))
        for i in st.incidents:
            if i.column == "amount":
                i.certainty = "low"  # không biết dòng nào lỗi → không clean, rơi vào pin
        out[B] = (st, gate.decide(B, st, [WEB_AMOUNT]))
        if B == 4 and accept_channel:
            A.request(store, "channel@4", "accept", "Mai", "kiosk là kênh bán mới")
    con.close()
    schema._cfg = old
    return out


@pytest.fixture(scope="module")
def story(tmp_path_factory):
    return run(tmp_path_factory.mktemp("pin_a"), False)


def test_pin_giu_lo_truoc_su_co_da_dong(story):
    out = story
    for B in (6, 7, 8, 9):
        st, dec = out[B]
        d = dec["web_amount"]
        assert d.mode == "pin", (B, d.mode)
        assert d.read_batch == 3, (
            B,
            d.read_batch,
        )  # lô trước channel@4, không phải lô 5 (trước amount@6)
    # channel@4 đã đóng ở lô 7: chỉ còn amount@6 mở, nhưng nhãn nêu đúng sự cố quyết định lô.
    st7, dec7 = out[7]
    assert [i.incident_id for i in st7.incidents] == ["amount@6"]
    assert dec7["web_amount"].label.startswith(
        "Số của lô 3, lô cuối trước khi sự cố ở channel bắt đầu; sự cố ở amount vẫn đang mở."
    )


def test_pin_khong_doi_khi_chi_con_mot_su_co_mo_nhung_chua_dong_cai_kia(story):
    """Lô 6: cả hai sự cố đang mở, lô 3. Lô 7 trở đi: channel đã đóng mà lô vẫn là 3 (công thức cũ cho 5)."""
    out = story
    assert out[6][1]["web_amount"].read_batch == out[7][1]["web_amount"].read_batch == 3


def test_xac_nhan_kenh_thi_khong_tinh_su_co_do(tmp_path):
    """Xác nhận 'kiosk' là hợp lệ: channel@4 không còn tính; pin về lô trước amount@6 (lô 5)."""
    out = run(tmp_path, True)
    for B in (7, 8, 9):
        d = out[B][1]["web_amount"]
        assert (d.mode, d.read_batch) == ("pin", 5), (B, d.mode, d.read_batch)
