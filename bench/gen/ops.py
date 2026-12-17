"""Sinh "thao tác" nghiệp vụ mỗi lô (SPEC §5.2), độc lập luồng.

Thao tác được sinh một lần từ trạng thái của luồng sạch rồi áp lên cả hai luồng (`streams.py`). Mọi lựa chọn
ngẫu nhiên đi qua một `numpy.random.Generator` truyền tường minh; thao tác không phụ thuộc vào drift.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

import numpy as np

from readguard import schema as S

BASE_DAY = date(1998, 8, 2)
CENT = Decimal("0.01")
PRIORITIES = ["1-URGENT", "2-HIGH", "3-MEDIUM", "4-NOT SPECIFIED", "5-LOW"]
SHIPINSTRUCT = ["COLLECT COD", "DELIVER IN PERSON", "NONE", "TAKE BACK RETURN"]
SHIPMODES = ["AIR", "FOB", "MAIL", "RAIL", "REG AIR", "SHIP", "TRUCK"]
# Mã gộp một dòng hàng thành một số nguyên: l_linenumber của TPC-H và của bộ sinh luôn ≤ 7.
LINE_MULT = 8
# v2 (C4): nhiễu giá khi chèn và đổi bảng giá, để luật đơn vị không phân biệt hoàn hảo giá bẩn với giá thật.
PRICE_NOISE_SD = 0.08
PRICE_NOISE_CLIP = 0.3
PRICE_CHANGE_PROB = 0.02
PRICE_CHANGE_FRAC = 0.01


def money(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def line_code(orderkey: int, linenumber: int) -> int:
    return int(orderkey) * LINE_MULT + int(linenumber)


@dataclass
class GenContext:
    """Miền giá trị lấy một lần từ bảng tĩnh và lô 0, cộng bộ đếm khóa lớn nhất từng có."""

    n0: int
    max_orderkey: int
    partkeys: np.ndarray
    retail: dict[int, Decimal]  # giá hiện tại (đổi theo bảng giá, §5.2 bước 0); lô 0 theo dbgen
    part_supps: dict[int, list[int]]
    custkeys: np.ndarray
    n_clerks: int
    o_comments: list[str]
    l_comments: list[str]

    @classmethod
    def load(cls, con, n0: int, max_orderkey: int, sf: float) -> GenContext:
        parts = con.execute("SELECT p_partkey, p_retailprice FROM main.part ORDER BY 1").fetchall()
        supps: dict[int, list[int]] = {}
        for pk, sk in con.execute(
            "SELECT ps_partkey, ps_suppkey FROM main.partsupp ORDER BY 1, 2"
        ).fetchall():
            supps.setdefault(int(pk), []).append(int(sk))
        cust = con.execute("SELECT c_custkey FROM main.customer ORDER BY 1").fetchnumpy()
        # Cột chú thích là chữ tự do: lấy miền giá trị là 256 chú thích đầu (theo khóa) của lô 0.
        oc = [
            r[0]
            for r in con.execute(
                f"SELECT o_comment FROM {S.log_table('clean', 'orders')} "
                "WHERE _batch_id = 0 ORDER BY o_orderkey LIMIT 256"
            ).fetchall()
        ]
        lc = [
            r[0]
            for r in con.execute(
                f"SELECT l_comment FROM {S.log_table('clean', 'lineitem')} "
                "WHERE _batch_id = 0 ORDER BY l_orderkey, l_linenumber LIMIT 256"
            ).fetchall()
        ]
        return cls(
            n0=n0,
            max_orderkey=max_orderkey,
            partkeys=np.array([int(p[0]) for p in parts], dtype=np.int64),
            retail={int(p[0]): p[1] for p in parts},
            part_supps=supps,
            custkeys=cust["c_custkey"].astype(np.int64),
            n_clerks=max(1, int(round(1000 * sf))),
            o_comments=oc,
            l_comments=lc,
        )


@dataclass
class Op:
    kind: str  # del_order | ins_order | ins_line | return | price | close
    key: tuple
    values: dict = field(default_factory=dict)


def _pick(rng: np.random.Generator, seq):
    return seq[int(rng.integers(len(seq)))]


def _new_order(rng, ctx: GenContext, day: date) -> list[Op]:
    ctx.max_orderkey += 1
    ok = ctx.max_orderkey
    n_lines = int(rng.integers(1, 8))
    lines = []
    total = Decimal(0)
    for ln in range(1, n_lines + 1):
        pk = int(_pick(rng, ctx.partkeys))
        sk = int(_pick(rng, ctx.part_supps[pk]))
        qty = int(rng.integers(1, 51))
        eps = float(np.clip(rng.normal(0.0, PRICE_NOISE_SD), -PRICE_NOISE_CLIP, PRICE_NOISE_CLIP))
        price = money(Decimal(qty) * ctx.retail[pk] * Decimal(repr(1 + eps)))
        disc = Decimal(int(rng.integers(0, 11))) / 100
        tax = Decimal(int(rng.integers(0, 9))) / 100
        # v2 (C3): dòng mới chưa thể đã trả hàng, nên luôn N/O. Nhóm (R, O), (A, O) của v1 là nhân tạo.
        flag = "N"
        ship = day + timedelta(days=int(rng.integers(1, 122)))
        commit = day + timedelta(days=int(rng.integers(30, 91)))
        receipt = ship + timedelta(days=int(rng.integers(1, 31)))
        row = {
            "l_orderkey": ok,
            "l_partkey": pk,
            "l_suppkey": sk,
            "l_linenumber": ln,
            "l_quantity": money(Decimal(qty)),
            "l_extendedprice": price,
            "l_discount": money(disc),
            "l_tax": money(tax),
            "l_returnflag": flag,
            "l_linestatus": "O",
            "l_shipdate": ship,
            "l_commitdate": commit,
            "l_receiptdate": receipt,
            "l_shipinstruct": _pick(rng, SHIPINSTRUCT),
            "l_shipmode": _pick(rng, SHIPMODES),
            "l_comment": _pick(rng, ctx.l_comments),
        }
        total += price * (1 + tax) * (1 - disc)
        lines.append(Op("ins_line", (ok, ln), row))
    order = {
        "o_orderkey": ok,
        "o_custkey": int(_pick(rng, ctx.custkeys)),
        "o_orderstatus": "O",
        "o_totalprice": money(total),
        "o_orderdate": day,
        "o_orderpriority": _pick(rng, PRIORITIES),
        "o_clerk": f"Clerk#{int(rng.integers(1, ctx.n_clerks + 1)):09d}",
        "o_shippriority": 0,
        "o_comment": _pick(rng, ctx.o_comments),
    }
    # Chèn đơn trước, sau đó chèn các dòng hàng của đơn (§5.2).
    return [Op("ins_order", (ok,), order), *lines]


def _change_prices(rng, ctx: GenContext) -> None:
    """Đổi bảng giá (§5.2 bước 0): với xác suất 0.02, 1% số part tăng giá vĩnh viễn (1 + U[0.1, 0.5])."""
    if rng.random() >= PRICE_CHANGE_PROB:
        return
    n = max(1, int(round(PRICE_CHANGE_FRAC * len(ctx.partkeys))))
    for pk in ctx.partkeys[rng.choice(len(ctx.partkeys), size=n, replace=False)]:
        up = Decimal(repr(1 + float(rng.uniform(0.1, 0.5))))
        ctx.retail[int(pk)] = money(ctx.retail[int(pk)] * up)


def _choose(rng, candidates: np.ndarray, n: int) -> np.ndarray:
    """n phần tử khác nhau, chọn đều trong `candidates` (đã sắp); thiếu thì lấy hết."""
    n = min(n, len(candidates))
    if n == 0:
        return np.array([], dtype=np.int64)
    return candidates[rng.choice(len(candidates), size=n, replace=False)]


def generate_ops(
    con, batch: int, rng: np.random.Generator, ctx: GenContext, rf_frac: float, update_frac: float
) -> list[Op]:
    """Thao tác của lô `batch`, sinh từ trạng thái sạch `clean_cur_*` ở cuối lô trước."""
    day = BASE_DAY + timedelta(days=batch)
    n_rf = int(round(rf_frac * ctx.n0))
    _change_prices(rng, ctx)

    # 1. Xóa: đơn đang tồn tại (đơn chèn trong lô này chưa có, vì bước chèn đi sau).
    okeys = (
        con.execute(f"SELECT o_orderkey FROM {S.cur_table('clean', 'orders')} ORDER BY 1")
        .fetchnumpy()["o_orderkey"]
        .astype(np.int64)
    )
    dels = np.sort(_choose(rng, okeys, n_rf))
    ops = [Op("del_order", (int(k),)) for k in dels]

    # 2. Chèn.
    inserted: list[Op] = []
    for _ in range(n_rf):
        inserted.extend(_new_order(rng, ctx, day))
    ops.extend(inserted)

    # 3. Cập nhật. Ứng viên = trạng thái sạch sau bước 1 và 2.
    n_ins = len(inserted)
    n_u = int(round(n_ins * update_frac / (1 - update_frac))) if update_frac < 1 else 0
    if n_u == 0:
        return ops
    kinds = rng.choice(3, size=n_u, p=[0.5, 0.3, 0.2])
    li = con.execute(
        f"SELECT l_orderkey, l_linenumber, l_returnflag = 'N' AS is_n "
        f"FROM {S.cur_table('clean', 'lineitem')} ORDER BY 1, 2"
    ).fetchnumpy()
    codes = li["l_orderkey"].astype(np.int64) * LINE_MULT + li["l_linenumber"].astype(np.int64)
    alive = ~np.isin(li["l_orderkey"].astype(np.int64), dels)
    is_n = np.asarray(li["is_n"], dtype=bool)
    new_codes = np.array(
        [line_code(*o.key) for o in inserted if o.kind == "ins_line"], dtype=np.int64
    )
    new_n = np.array(
        [o.values["l_returnflag"] == "N" for o in inserted if o.kind == "ins_line"], dtype=bool
    )
    all_lines = np.concatenate([codes[alive], new_codes])
    n_lines = np.concatenate([codes[alive & is_n], new_codes[new_n]])
    open_orders = (
        con.execute(
            f"SELECT o_orderkey FROM {S.cur_table('clean', 'orders')} "
            "WHERE o_orderstatus = 'O' ORDER BY 1"
        )
        .fetchnumpy()["o_orderkey"]
        .astype(np.int64)
    )
    open_orders = np.concatenate(
        [
            open_orders[~np.isin(open_orders, dels)],
            np.array([o.key[0] for o in inserted if o.kind == "ins_order"], dtype=np.int64),
        ]
    )

    # Mỗi loại chọn mục tiêu khác nhau (không lặp trong lô), theo thứ tự trả hàng, đổi giá, chốt đơn.
    ret = list(_choose(rng, np.sort(n_lines), int((kinds == 0).sum())))
    px = list(_choose(rng, np.sort(all_lines), int((kinds == 1).sum())))
    close = list(_choose(rng, np.sort(open_orders), int((kinds == 2).sum())))
    for k in kinds:
        if k == 0 and ret:
            c = int(ret.pop(0))
            flag = "R" if rng.random() < 0.5 else "A"
            ops.append(
                Op(
                    "return",
                    (c // LINE_MULT, c % LINE_MULT),
                    {"l_returnflag": flag, "l_linestatus": "F"},
                )
            )
        elif k == 1 and px:
            c = int(px.pop(0))
            ops.append(
                Op("price", (c // LINE_MULT, c % LINE_MULT), {"u": float(rng.uniform(-0.1, 0.1))})
            )
        elif k == 2 and close:
            ops.append(Op("close", (int(close.pop(0)),), {"o_orderstatus": "F"}))
    return ops
