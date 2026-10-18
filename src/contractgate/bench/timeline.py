"""Thi nghiem dong thoi gian (SPEC v2 muc 13.2): phoi nhiem (W) va giu oan (S).

Mo phong mot chuoi N lo nap kieu CDC. Drift la mot su kien keo dai tu lo bat dau toi khi duoc sua
(nguoi duyet sua sau M lo; lo sua khoi phuc du lieu dung). Thay doi hop le (tang gia that) xen giua,
bo phat hien co the bao nham chung. O moi lo, moi cach lam (P0..P3b) quyet dinh bao cao nao hien so
moi, so moi kem co, hay bi giu o snapshot cu; so voi dap an (du lieu sach) ta dem:

    W  (phoi nhiem): bao cao-lo hien so SAI ma khong co co
    S  (giu oan):    bao cao-lo bi giu o so cu trong khi so moi that ra DUNG

Loi (bo phat hien drift, bo luat) duoc goi truc tiep, du lieu va dap an tinh bang DuckDB trong bo nho:
khong can Docker, khong qua Iceberg (ghi ro trong README va NOTES.md).
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field, replace
from datetime import timedelta

import duckdb
import sqlglot

from contractgate.bench.data import to_float
from contractgate.bench.experiment import CONTRACTS, EPS, deviation
from contractgate.core import drift as drift_mod
from contractgate.core import lineage, resolve, rules
from contractgate.core.model import (
    ColumnSpec,
    Contract,
    DriftLabel,
    DriftType,
    Report,
    Verdict,
)
from contractgate.core.model import Incident as GateIncident

POLICIES = ("P0", "P1", "P2", "P3", "P3a", "P3b")
# Cach lam co vong doi tam giu (het han sau N lo, muc 11.1). P1 (kieu WAP) giu toi khi sua.
HOLD_LIFECYCLE = ("P3", "P3a", "P3b")
POLICY_VI = {
    "P0": "P0 Không chặn",
    "P1": "P1 Giữ cả bảng (kiểu WAP)",
    "P2": "P2 Gắn cờ theo lineage (kiểu cảnh báo)",
    "P3": "P3 ContractGate",
    "P3a": "P3a ContractGate, không nhóm",
    "P3b": "P3b Giữ từng báo cáo theo lineage",
}
TAUS = (0.0, 0.001, 0.01, 0.05)
PROFILE_LOTS = 10  # lo 0..9 chi de hoc profile, khong co su kien nao


# --------------------------------------------------------------------------------------------
# Cau hinh va su kien
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Config:
    name: str = "mac_dinh"
    dataset: str = "tpch"  # 'tpch' | 'orders' (5 bao cao mau)
    n_lots: int = 200
    n_events: int = 6
    m: int = 4  # so lo cho nguoi duyet sua
    valid_rate: float = 0.10  # ti le lo co thay doi hop le (tang gia that)
    # SPEC v3 muc 13.2: mac dinh bao nham 0%, bo sot 0% (ket qua la can tren), han giu N = 10.
    p_fp: float = 0.0  # xac suat thay doi hop le bi bo phat hien gan nhan drift
    p_miss: float = 0.0  # xac suat mot lo drift that khong duoc gan nhan nao
    hold_n: float = 10  # han giu N (muc 11.1); math.inf = giu toi khi sua
    labels: str = (
        "biet_truoc"  # 'biet_truoc' (nhan dung) | 'phat_hien' (bo phat hien that, muc 8.1)
    )
    kinds: tuple[str, ...] = ("unit_change", "unit_change", "new_value", "null_spike")
    report_frac: float | None = None  # ti le bao cao dung cot bi drift (duong cong 1)
    report_subset: int = 20
    max_m: int = 15  # vi tri su kien chon sao cho moi M <= max_m deu vua (so sanh cap)
    drift_frac: float = 1.0  # ti le don trong lo bi loi backend cham toi (drift mot phan lo)
    policy_mix: str = "hold"  # 'hold': moi bao cao hold; 'tron': nua hold, nua warn
    sf: float = 0.01  # quy mo TPC-H


@dataclass(frozen=True)
class Event:
    eid: int
    kind: str
    start: int
    fix: int  # lo sua: tu lo nay du lieu dung tro lai
    frac: float = 1.0  # ti le don trong lo bi cham

    def last_drifted(self, t: int) -> int | None:
        """Lo drift cuoi cung con hieu luc o lo t (None neu su kien chua bat dau hoac da sua)."""
        if t < self.start or t >= self.fix:
            return None
        return t


@dataclass
class Dataset:
    name: str
    fact: dict[str, str]  # bang -> bieu thuc khoa (de chon dong bang hash)
    order_key: dict[
        str, str
    ]  # bang -> cot ma don (drift mot phan chon theo DON, nhat quan giua hai bang)
    money: list[tuple[str, str]]
    category: tuple[str, str]
    nulls: tuple[str, str]
    new_token: str
    contracts: dict[str, Contract]
    price: tuple[str, str]  # cot tang gia that (thay doi hop le)


def plan_events(cfg: Config, seed: int) -> tuple[list[Event], list[int], dict[int, float]]:
    """Vi tri su kien, lo thay doi hop le, va ngau nhien u cua tung lo hop le (bao nham neu u < p_fp).

    Chi phu thuoc seed (khong phu thuoc M, p_fp) de so sanh theo cap giua cac cau hinh.
    """
    rng = random.Random(seed * 7919 + 17)
    span = cfg.max_m + 1
    slots = list(range(PROFILE_LOTS + 2, cfg.n_lots - span - 1, span + 1))
    starts = sorted(rng.sample(slots, min(cfg.n_events, len(slots))))
    # Loai su kien rut tu luong rieng: doi tap loai (duong cong 1) khong lam lech vi tri lo hop le.
    rng_k = random.Random(seed * 104729 + 3)
    kinds = [rng_k.choice(cfg.kinds) for _ in starts]
    events = [Event(i, kinds[i], s, s + cfg.m, cfg.drift_frac) for i, s in enumerate(starts)]
    busy = {x for s in starts for x in range(s, s + span + 1)}
    free = [x for x in range(PROFILE_LOTS + 1, cfg.n_lots) if x not in busy]
    n_valid = round(cfg.valid_rate * cfg.n_lots)
    valid = sorted(rng.sample(free, min(n_valid, len(free))))
    u = {v: rng.random() for v in valid}
    return events, valid, u


def miss_draws(cfg: Config, seed: int) -> dict[int, float]:
    """Ngau nhien u cua tung lo (bo sot neu u < p_miss). Luong rieng, chi phu thuoc seed: cung mot
    lo bi bo sot o moi muc p_miss lon hon (so sanh theo cap giua cac muc)."""
    rng = random.Random(seed * 15485863 + 11)
    return {t: rng.random() for t in range(cfg.n_lots)}


# --------------------------------------------------------------------------------------------
# Du lieu: TPC-H SF 0,01 hoac bang orders cua bo sinh, chia N lo
# --------------------------------------------------------------------------------------------


class TimelineLab:
    def __init__(self, dataset: str, n_lots: int, seed: int, sf: float = 0.01) -> None:
        self.con = duckdb.connect()
        self.n_lots = n_lots
        self.sf = sf
        if dataset == "tpch":
            self.ds = Dataset(
                "tpch",
                {"lineitem": "hash(l_orderkey, l_linenumber)", "orders": "hash(o_orderkey)"},
                {"lineitem": "l_orderkey", "orders": "o_orderkey"},
                [("lineitem", "l_extendedprice"), ("orders", "o_totalprice")],
                ("lineitem", "l_shipmode"),
                ("orders", "o_orderpriority"),
                "GIA_TRI_MOI",
                CONTRACTS,
                ("lineitem", "l_extendedprice"),
            )
            self._load_tpch()
        else:
            from pathlib import Path

            from contractgate.core.model import load_contract

            c = load_contract(
                Path(__file__).resolve().parents[3] / "config" / "contract_orders.yaml"
            )
            self.ds = Dataset(
                "orders",
                {"orders": "hash(order_id)"},
                {"orders": "order_id"},
                [("orders", "price"), ("orders", "discount")],
                ("orders", "status"),
                ("orders", "customer_email"),
                "HOAN_MOT_PHAN",
                {"orders": c},
                ("orders", "price"),
            )
            self._load_orders(seed)
        self.cols = {
            t: [r[0] for r in self.con.execute(f"DESCRIBE base_{t}").fetchall() if r[0] != "_lot"]
            for t in self.ds.fact
        }

    def _load_tpch(self) -> None:
        c = self.con
        c.execute(f"INSTALL tpch; LOAD tpch; CALL dbgen(sf={self.sf})")
        d0, d1 = c.execute("SELECT MIN(o_orderdate), MAX(o_orderdate) FROM orders").fetchone()
        span = (d1 - d0).days + 1
        c.execute(
            f"CREATE TABLE base_orders AS SELECT *, CAST(floor(date_diff('day', DATE '{d0}', o_orderdate) "
            f"* {self.n_lots} / {span}) AS INTEGER) AS _lot FROM orders"
        )
        c.execute(
            "CREATE TABLE base_lineitem AS SELECT l.*, o._lot FROM lineitem l "
            "JOIN base_orders o ON l.l_orderkey = o.o_orderkey"
        )
        for t in ("customer", "part", "supplier", "partsupp", "nation", "region"):
            c.execute(f"CREATE TABLE static_{t} AS SELECT * FROM {t}")
        for t in (
            "orders",
            "lineitem",
            "customer",
            "part",
            "supplier",
            "partsupp",
            "nation",
            "region",
        ):
            c.execute(f"DROP TABLE {t}")
        self.static = ["customer", "part", "supplier", "partsupp", "nation", "region"]
        # Tien la DECIMAL trong TPC-H: doi sang DOUBLE de nhan k khong tran so chu so.
        for t, col in self.ds.money:
            c.execute(f"ALTER TABLE base_{t} ALTER {col} TYPE DOUBLE")

    def _load_orders(self, seed: int) -> None:
        from contractgate.pipeline.generator import FIRST_DAY, make_batch

        rows, start = [], 1
        for lot in range(self.n_lots):
            _, clean = make_batch(start, FIRST_DAY + timedelta(days=lot), "normal", seed, lot)
            start += len(clean)
            rows += [{**r, "_lot": lot} for r in clean]
        self.con.execute(
            "CREATE TABLE base_orders (order_id BIGINT, created_at TIMESTAMP, price DOUBLE, "
            "discount DOUBLE, status VARCHAR, customer_email VARCHAR, _lot INTEGER)"
        )

        def lit(v):
            if v is None:
                return "NULL"
            if isinstance(v, (int, float)):
                return repr(v)
            if hasattr(v, "isoformat"):
                return f"TIMESTAMP '{v.isoformat(sep=' ')}'"
            return "'" + str(v).replace("'", "''") + "'"

        cols = ["order_id", "created_at", "price", "discount", "status", "customer_email", "_lot"]
        vals = ",".join("(" + ",".join(lit(r[c]) for c in cols) + ")" for r in rows)
        self.con.execute(f"INSERT INTO base_orders VALUES {vals}")
        self.static = []

    def apply_valid_changes(self, lots: list[int], seed: int) -> None:
        """Tang gia that 5-20% o cac lo hop le: thay doi ca o du lieu mo phong lan dap an."""
        if not lots:
            return
        t, col = self.ds.price
        key = self.ds.fact[t]
        self.con.execute(
            f"UPDATE base_{t} SET {col} = {col} * (1.05 + (({key}) + {seed}) % 151 / 1000.0) "
            f"WHERE _lot IN ({', '.join(map(str, lots))})"
        )

    # ---- view tai mot lo ----------------------------------------------------------------------
    def _drift_cases(self, table: str, active: list[tuple[Event, int]]) -> dict[str, str]:
        """cot -> bieu thuc sau drift, gop moi su kien dang hieu luc o lo dang xet."""
        out: dict[str, str] = {}
        key = self.ds.fact[table]
        for ev, last in active:
            cond = f"_lot BETWEEN {ev.start} AND {last}"
            if ev.frac < 1.0:
                # Loi backend cham mot phan don cua lo; chon theo ma don nen don bi cham o orders thi cac
                # dong lineitem cua no cung bi cham. frac = 1 giu nguyen SQL cu (tai lap ket qua truoc).
                ok = self.ds.order_key[table]
                cond += f" AND hash({ok}, {ev.eid}, 7) % 1000 < {round(ev.frac * 1000)}"
            if ev.kind == "unit_change":
                targets = [(c, f"{c} * 1000.0") for tb, c in self.ds.money if tb == table]
            elif ev.kind == "new_value":
                tb, c = self.ds.category
                targets = [(c, f"'{self.ds.new_token}'")] if tb == table else []
                cond += f" AND (({key}) + {ev.eid}) % 100 < 30"
            else:
                tb, c = self.ds.nulls
                targets = [(c, "NULL")] if tb == table else []
                cond += f" AND (({key}) + {ev.eid}) % 100 < 40"
            for c, new in targets:
                cur = out.get(c, c)
                out[c] = f"CASE WHEN {cond} THEN {new} ELSE {cur} END"
        return out

    def _select(self, table: str, where: str, active: list[tuple[Event, int]]) -> str:
        cases = self._drift_cases(table, active)
        cols = ", ".join(f"{cases[c]} AS {c}" if c in cases else c for c in self.cols[table])
        return f"SELECT {cols} FROM base_{table} WHERE {where}"

    def set_state(self, schema: str, t: int, active: list[tuple[Event, int]]) -> None:
        self.con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
        for tb in self.ds.fact:
            self.con.execute(
                f"CREATE OR REPLACE VIEW {schema}.{tb} AS {self._select(tb, f'_lot <= {t}', active)}"
            )
        for tb in self.static:
            self.con.execute(
                f"CREATE OR REPLACE VIEW {schema}.{tb} AS SELECT * FROM main.static_{tb}"
            )

    def run(self, schema: str, sql: str) -> list[dict]:
        self.con.execute(f"SET search_path = '{schema}'")
        cur = self.con.execute(sql)
        names = [d[0] for d in cur.description]
        out = to_float([dict(zip(names, r, strict=True)) for r in cur.fetchall()])
        self.con.execute("SET search_path = 'main'")
        return out

    def keyed_rows(
        self, table: str, lot: int, active: list[tuple[Event, int]], keys=None
    ) -> list[dict]:
        """Dong cua lo `lot` kem khoa `_key` (bieu thuc khoa cua bang), tai trang thai drift `active`.
        keys: chi lay cac dong co khoa nay (B8 doc lai dung row_keys cua ho so)."""
        key = self.ds.fact[table]
        cases = self._drift_cases(table, active)
        cols = ", ".join(f"{cases[c]} AS {c}" if c in cases else c for c in self.cols[table])
        where = f"_lot = {lot}"
        if keys is not None:
            if not keys:
                return []
            where += f" AND ({key}) IN ({', '.join(map(str, sorted(keys)))})"
        cur = self.con.execute(f"SELECT ({key}) AS _key, {cols} FROM base_{table} WHERE {where}")
        names = [d[0] for d in cur.description]
        return to_float([dict(zip(names, r, strict=True)) for r in cur.fetchall()])

    def batch_rows(self, table: str, t: int, active: list[tuple[Event, int]]) -> list[dict]:
        cur = self.con.execute(self._select(table, f"_lot = {t}", active))
        names = [d[0] for d in cur.description]
        return to_float([dict(zip(names, r, strict=True)) for r in cur.fetchall()])


# --------------------------------------------------------------------------------------------
# Bao cao cho mo phong
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SimReport:
    report_id: str
    sql_trino: str
    sql_run: str
    policy: str  # 'hold' | 'warn'
    group_id: str | None
    tables: frozenset[str]


# Nhom nhat quan cho bo bao cao benchmark: moi nhom ghep bao cao tien voi bao cao dem/khac cot,
# dung loai cap ma nguoi xem hay dat canh nhau (doanh thu va so don cung mot chieu).
BENCH_GROUPS = {
    "tong_quan": ["T01", "T05"],
    "theo_shipmode": ["T06", "T16", "T40"],
    "theo_uu_tien": ["T04", "T26", "T22"],
    "theo_returnflag": ["T02", "T18", "T23"],
    "tpch_dong_hang": ["Q01", "Q06"],
}


def bench_reports() -> list[SimReport]:
    from contractgate.bench.workload import load_workload

    con = duckdb.connect()
    con.execute("INSTALL tpch; LOAD tpch")
    qs = con.execute("SELECT query_nr, query FROM tpch_queries()").fetchall()
    gmap = {rid: g for g, ids in BENCH_GROUPS.items() for rid in ids}
    out = []
    for r in load_workload(qs, include_test=True):
        # Moi bao cao benchmark co chinh sach hold: so sanh dung co che giu (P1 vs P3), khong tron canh bao.
        out.append(
            SimReport(
                r.report_id,
                r.sql_trino,
                r.sql_run,
                "hold",
                gmap.get(r.report_id),
                _tables(r.sql_trino),
            )
        )
    return out


def sample_reports(reports: list[Report]) -> list[SimReport]:
    return [
        SimReport(
            r.report_id,
            r.sql,
            sqlglot.transpile(r.sql, read="trino", write="duckdb")[0],
            r.policy,
            r.group_id,
            _tables(r.sql),
        )
        for r in reports
    ]


def _tables(sql: str) -> frozenset[str]:
    try:
        return frozenset(lineage.parse(sql).tables())
    except lineage.SqlError:
        return frozenset()


def _refs(sql: str, pairs) -> bool:
    try:
        return bool(lineage.references(lineage.parse(sql), lineage.DriftTarget.multi(pairs)))
    except lineage.SqlError:
        return True


def pick_subset(
    reports: list[SimReport], ds: Dataset, frac: float, k: int, rng: random.Random
) -> list[SimReport]:
    """Tap k bao cao trong do ti le `frac` dung cot tien (cot bi drift trong duong cong 1)."""
    money = [r for r in reports if _refs(r.sql_trino, ds.money)]
    other = [r for r in reports if r not in money]
    n_m = max(0, min(len(money), round(frac * k)))
    n_o = min(len(other), k - n_m)
    chosen = rng.sample(money, n_m) + rng.sample(other, n_o)
    ids = {r.report_id for r in chosen}
    # Nhom chi giu khi du hai thanh vien trong tap.
    counts: dict[str, int] = {}
    for r in chosen:
        if r.group_id:
            counts[r.group_id] = counts.get(r.group_id, 0) + 1
    return [
        replace(r, group_id=r.group_id if counts.get(r.group_id, 0) > 1 else None)
        for r in reports
        if r.report_id in ids
    ]


# --------------------------------------------------------------------------------------------
# Mo phong mot seed
# --------------------------------------------------------------------------------------------


@dataclass
class Incident:
    iid: int
    # P1, P2: lo duoc go (lo sua cua su kien, hoac lo nguoi duyet Tha bao nham). P3, P3a, P3b (SPEC
    # 3.2): chi ho so bao nham dung lo nay (Tha); ho so cua loi that tu dong khi B8 thay moi dong
    # nghi loi da sach (Simulator.rows_clean), khong theo lo sua.
    resolve: int
    true_event: int | None
    lot: int = -1  # lo tao ho so
    skey: tuple = ()  # khoa dong nghi loi cua ho so (Simulator.remember_suspects)


@dataclass
class PolicyState:
    pins: dict[str, int] = field(default_factory=dict)  # bao cao -> lo dang giu
    pin_incs: dict[str, set[int]] = field(default_factory=dict)
    pinned_seq: dict[str, int] = field(default_factory=dict)  # lo bat dau giu (muc 11.1)
    flags: dict[str, set[int]] = field(default_factory=dict)
    expired: set[str] = field(default_factory=set)  # da het han giu, dang Canh bao


@dataclass
class RunResult:
    seed: int
    config: str
    param: float | None
    metrics: dict[str, dict]  # policy -> chi so
    latency_ms: list[float]
    n_reports: int
    n_lots: int
    detected_events: int
    events: int
    missed_lots: int = 0  # lo co drift that ma bo phat hien khong gan nhan
    drift_lots: int = 0
    cases: list[dict] = field(default_factory=list)  # tung ca vi pham an toan cua P3
    per_report: dict[str, dict[str, dict]] = field(
        default_factory=dict
    )  # cach lam -> bao cao -> chi so


class Simulator:
    """Mot seed: du lieu, su kien, bo nho dem ket qua dung chung giua cac cau hinh cung seed."""

    def __init__(self, dataset: str, n_lots: int, seed: int, base_cfg: Config) -> None:
        self.seed = seed
        self.lab = TimelineLab(dataset, n_lots, seed, base_cfg.sf)
        _, valid, _ = plan_events(base_cfg, seed)
        self.lab.apply_valid_changes(valid, seed)
        self.valid = valid
        self._clean: dict[tuple[int, str], list[dict]] = {}
        self._sim: dict[tuple, list[dict]] = {}
        self._profiles = None
        self._verdicts: dict[tuple, dict[str, Verdict]] = {}
        self._truth_verdict: dict[tuple[str, str], Verdict] = {}
        self._suspects: dict[tuple, list] = {}  # khoa ho so -> dong nghi loi (B5)
        self._clean_rows: dict[tuple, bool] = {}  # (lo ho so, su kien phu lo do) -> da sach (B8)

    # ---- ket qua bao cao ---------------------------------------------------------------------
    def clean(self, t: int, rep: SimReport) -> list[dict]:
        key = (t, rep.report_id)
        if key not in self._clean:
            self.lab.set_state("s_clean", t, [])
            self._clean[key] = self.lab.run("s_clean", rep.sql_run)
        return self._clean[key]

    def sim(self, t: int, rep: SimReport, active: list[tuple[Event, int]]) -> list[dict]:
        sig = tuple((e.kind, e.eid, e.start, last, e.frac) for e, last in active)
        key = (t, rep.report_id, sig)
        if key not in self._sim:
            self.lab.set_state("s_sim", t, active)
            self._sim[key] = self.lab.run("s_sim", rep.sql_run)
        return self._sim[key]

    def profiles(self):
        if self._profiles is None:
            from contractgate.core.profile import learn_profiles

            self._profiles = {}
            for tb, c in self.lab.ds.contracts.items():
                rows = [r for x in range(PROFILE_LOTS) for r in self.lab.batch_rows(tb, x, [])]
                self._profiles[tb] = learn_profiles(rows, c)
        return self._profiles

    def detect(self, t: int, active: list[tuple[Event, int]]) -> list[DriftLabel]:
        out = []
        for tb, c in self.lab.ds.contracts.items():
            res = drift_mod.detect(self.lab.batch_rows(tb, t, active), self.profiles()[tb], c)
            out += [
                DriftLabel(lb.column, lb.drift_type, lb.params, lb.evidence, table=tb)
                for lb in res.labels
            ]
        return out

    def verdicts(self, labels: list[DriftLabel], reports: list[SimReport]) -> dict[str, Verdict]:
        sig = tuple(sorted((lb.drift_type.value, lb.table, lb.column, lb.k or 0) for lb in labels))
        key = (sig, tuple(r.report_id for r in reports))
        if key not in self._verdicts:
            self._verdicts[key] = {
                r.report_id: rules.evaluate(labels, r.sql_trino, "orders", r.report_id).verdict
                for r in reports
            }
        return self._verdicts[key]

    # ---- B8 theo tung dong (SPEC 3.2 muc 10) ---------------------------------------------------
    def _keyed_contract(self, table: str) -> Contract:
        c = self.lab.ds.contracts[table]
        return Contract(c.table, {"_key": ColumnSpec("_key", "UBIGINT", "key"), **c.columns})

    @staticmethod
    def _cover(lot: int, active) -> tuple:
        """Su kien dang hieu luc phu lo `lot`: chi chung quyet dinh gia tri cac dong cua lo do."""
        return tuple(sorted((e.eid, e.kind, e.frac) for e, _ in active if e.start <= lot))

    def remember_suspects(self, lot: int, labels: list[DriftLabel], active) -> tuple:
        """B5: dong nghi loi cua ho so lo `lot` (resolve.suspect_rows), moi nhom nhan mot phan, kem
        gia tri luc loi. Tra khoa de B8 doc lai; cac cach lam cung lo, cung nhan dung chung."""
        sig = tuple(sorted((lb.drift_type.value, lb.table, lb.column, lb.k or 0) for lb in labels))
        skey = (lot, sig, self._cover(lot, active))
        if skey in self._suspects:
            return skey
        groups: dict[tuple, list[DriftLabel]] = {}
        for lb in labels:
            if lb.column is None or lb.drift_type is DriftType.STRUCTURAL:
                groups.setdefault(("structural", None, None), []).append(lb)
                continue
            groups.setdefault((lb.table, lb.drift_type, lb.k), []).append(lb)
        parts = []
        for (tb, kind, k), labs in groups.items():
            if tb == "structural":
                parts.append(None)  # khong tu dong (chi Tha hoac het han)
                continue
            rows = self.lab.keyed_rows(tb, lot, active)
            keys = resolve.suspect_rows(rows, labs, self.profiles()[tb], self._keyed_contract(tb))
            keep = set(keys)
            then = [r for r in rows if r["_key"] in keep]
            params = {"k": k} if k else {}
            inc = GateIncident(
                tb, lot, None, [lb.column for lb in labs], kind, params, {}, [], "", row_keys=keys
            )
            parts.append((tb, inc, then))
        self._suspects[skey] = parts
        return skey

    def rows_clean(self, skey: tuple, active) -> bool:
        """B8: moi dong nghi loi cua ho so da sach hoac da xoa (resolve.check_rows) o trang thai
        `active`. Dong cua lo ho so chi doi khi tap su kien phu lo do doi, nen nho theo tap do."""
        lot = skey[0]
        sig = (skey, self._cover(lot, active))
        if sig not in self._clean_rows:
            ok = True
            for part in self._suspects[skey]:
                if part is None:
                    ok = False
                    break
                tb, inc, then = part
                now = self.lab.keyed_rows(tb, lot, active, set(inc.row_keys))
                chk = resolve.check_rows(
                    inc, now, self.profiles()[tb], self._keyed_contract(tb), then
                )
                if not chk.ok:
                    ok = False
                    break
            self._clean_rows[sig] = ok
        return self._clean_rows[sig]

    # ---- phan loai vi pham an toan -------------------------------------------------------------
    def truth_labels(self, kind: str) -> list[DriftLabel]:
        """Nhan ma bo phat hien LE RA phai gan cho lo drift loai `kind`: dung cot, dung loai, dung k."""
        ds = self.lab.ds
        if kind == "unit_change":
            return [
                DriftLabel(c, DriftType.UNIT_CHANGE, {"k": 1000.0}, {}, table=tb)
                for tb, c in ds.money
            ]
        if kind == "new_value":
            tb, c = ds.category
            return [
                DriftLabel(c, DriftType.NEW_VALUE, {"new_values": [ds.new_token]}, {}, table=tb)
            ]
        tb, c = ds.nulls
        return [DriftLabel(c, DriftType.NULL_SPIKE, {"null_rate": 0.4}, {}, table=tb)]

    def truth_verdict(self, kind: str, rep: SimReport) -> Verdict:
        """Ket luan cua bo luat cho bao cao khi co nhan dung cua loai drift `kind`."""
        key = (kind, rep.report_id)
        if key not in self._truth_verdict:
            self._truth_verdict[key] = rules.evaluate(
                self.truth_labels(kind), rep.sql_trino, "orders", rep.report_id
            ).verdict
        return self._truth_verdict[key]

    def classify_violation(
        self, t: int, rep: SimReport, ev: Event, uses_rules: bool, tau: float = 0.001
    ) -> str:
        """Vi sao mot bao cao duoc tha ('Khong sai' / khong dung cot co nhan) ma so moi that ra sai.

        'thieu_nhan': voi nhan dung, bo luat (hoac lineage cot) da khong tha -> loi o bo phat hien.
        'khac':       ke ca nhan dung cung tha, va do lech khong den tu dong cua lo t ma tu cac lo drift
                      truoc do (lo bi bo sot hoan toan) -> khong phai ket luan sai ve lo t.
        'bo_luat':    nhan dung van tha, va chinh dong cua lo t lam bao cao lech -> loi suy luan.
        """
        gt = self.truth_labels(ev.kind)
        if uses_rules:
            freed = not self.truth_verdict(ev.kind, rep).affected
        else:
            freed = not _refs(rep.sql_trino, [(lb.table, lb.column) for lb in gt])
        if not freed:
            return "thieu_nhan"
        return "bo_luat" if self.deviation_only_lot(t, rep, ev) > tau else "khac"

    def deviation_only_lot(self, t: int, rep: SimReport, ev: Event) -> float:
        """Do lech cua bao cao khi CHI cac dong cua lo t bi drift (bo phan do cac lo drift truoc)."""
        return deviation(self.sim(t, rep, [(replace(ev, start=t), t)]), self.clean(t, rep))

    # ---- mot cau hinh ------------------------------------------------------------------------
    def run(
        self,
        cfg: Config,
        reports: list[SimReport],
        param: float | None = None,
        measure_latency: bool = False,
    ) -> RunResult:
        events, valid, u = plan_events(cfg, self.seed)
        u_miss = miss_draws(cfg, self.seed)
        ds = self.lab.ds
        if cfg.policy_mix == "tron":
            # Nua bao cao hold, nua warn; chon theo seed (co dinh giua cac cach lam cua cung seed).
            ids = sorted(r.report_id for r in reports)
            random.Random(self.seed * 31 + 1).shuffle(ids)
            warn = set(ids[: len(ids) // 2])
            reports = [
                replace(r, policy="warn" if r.report_id in warn else "hold") for r in reports
            ]
        rep_by = {r.report_id: r for r in reports}
        groups: dict[str, list[str]] = {}
        for r in reports:
            if r.group_id:
                groups.setdefault(r.group_id, []).append(r.report_id)
        states = {p: PolicyState() for p in POLICIES}
        incidents: dict[str, list[Incident]] = {p: [] for p in POLICIES}
        m = {
            p: {
                **{f"W0@{tau}": 0 for tau in TAUS},
                **{f"W1@{tau}": 0 for tau in TAUS},
                **{f"S@{tau}": 0 for tau in TAUS},
                "D": 0,
                "D_max": 0,
                "co": 0,
                "co_oan@0.001": 0,
                "lech_nhom": 0,
                "vi_pham_an_toan": 0,
                "vi_pham_thieu_nhan": 0,
                "vi_pham_bo_luat": 0,
                "het_han": 0,
            }
            for p in POLICIES
        }
        per_report = {
            p: {r.report_id: {"W0": 0, "W1": 0, "het_han": 0, "het_han_lo": []} for r in reports}
            for p in POLICIES
        }
        latency: list[float] = []
        cases: list[dict] = []
        detected = set()
        missed_lots = 0
        next_iid = 0
        fp_lots = {v for v in valid if u[v] < cfg.p_fp}

        for t in range(PROFILE_LOTS, cfg.n_lots):
            active = [(e, e.last_drifted(t)) for e in events if e.last_drifted(t) is not None]
            cur_event = next((e for e, _ in active if e.start <= t), None)

            # ---- nhan drift cua lo t -------------------------------------------------------
            # Mac dinh (muc 13.2): nhan biet truoc (dung cot, dung k); bo sot mo phong bang cach bo het
            # nhan cua lo drift voi xac suat p_miss. 'phat_hien': chay bo phat hien that (muc 8.1).
            tic = time.perf_counter()
            if cfg.labels == "phat_hien":
                labels = self.detect(t, active)
            else:
                labels = self.truth_labels(cur_event.kind) if cur_event is not None else []
                if cur_event is not None and u_miss[t] < cfg.p_miss:
                    labels = []
            if t in fp_lots:
                tb, col = ds.money[0]
                labels.append(
                    DriftLabel(
                        col, DriftType.UNIT_CHANGE, {"k": 10.0}, {"bao_nham": True}, table=tb
                    )
                )
            if labels and measure_latency:
                # Do tre cua cong: bo phat hien that + bo luat that cho moi bao cao (khong bo nho dem).
                self.detect(t, active)
                for r in reports:
                    rules.evaluate(labels, r.sql_trino, "orders", r.report_id)
                latency.append((time.perf_counter() - tic) * 1000)
            verdict = self.verdicts(labels, reports) if labels else {}
            if labels and cur_event is not None:
                detected.add(cur_event.eid)
            if cur_event is not None and not labels:
                missed_lots += 1

            # ---- do lech cua so moi (dap an) -----------------------------------------------
            drifted_tables = set()
            for e, _ in active:
                if e.kind == "unit_change":
                    drifted_tables |= {tb for tb, _ in ds.money}
                elif e.kind == "new_value":
                    drifted_tables.add(ds.category[0])
                else:
                    drifted_tables.add(ds.nulls[0])
            dev: dict[str, float] = {}

            def deviation_at(
                rid: str, t=t, active=active, drifted_tables=drifted_tables, dev=dev
            ) -> float:
                # Gia tri mac dinh gan bien cua lo hien tai (closure trong vong lap).
                if rid not in dev:
                    rep = rep_by[rid]
                    if not active or not (rep.tables & drifted_tables):
                        dev[rid] = 0.0
                    else:
                        dev[rid] = deviation(self.sim(t, rep, active), self.clean(t, rep))
                return dev[rid]

            # ---- moi cach lam: ho so moi (B5, B6) ---------------------------------------------
            lab_pairs = [(lb.table, lb.column) for lb in labels if lb.column]
            if labels:
                skey = self.remember_suspects(t, labels, active)
                lab_tables = {lb.table for lb in labels}
                resolve = cur_event.fix if cur_event is not None else t + cfg.m
                true_ev = cur_event.eid if cur_event is not None else None
                for p in POLICIES:
                    if p == "P0":
                        continue
                    if p == "P1":
                        aff = {r.report_id for r in reports if r.tables & lab_tables}
                    elif p in ("P2", "P3b"):
                        aff = {r.report_id for r in reports if _refs(r.sql_trino, lab_pairs)}
                    else:
                        aff = {rid for rid, v in verdict.items() if v.affected}
                    inc = Incident(next_iid, resolve, true_ev, t, skey)
                    incidents[p].append(inc)
                    st = states[p]
                    for rid in aff:
                        hold = p == "P1" or (
                            p in HOLD_LIFECYCLE
                            and rep_by[rid].policy == "hold"
                            and rid not in st.expired
                        )
                        if hold:
                            st.pins.setdefault(rid, t - 1)
                            st.pin_incs.setdefault(rid, set()).add(inc.iid)
                            st.pinned_seq.setdefault(rid, t)
                        else:
                            # Ghim da het han giu nguyen Canh bao (cung luat voi decide.next_pin).
                            st.flags.setdefault(rid, set()).add(inc.iid)
                    if p in ("P3", "P3b"):
                        # Nhom nhat quan (muc 9.1): mot thanh vien bi giu -> ca nhom giu cung snapshot.
                        for members in groups.values():
                            held = [rid for rid in members if rid in st.pins]
                            if held:
                                h = min(st.pins[rid] for rid in held)
                                ids = set().union(*(st.pin_incs[rid] for rid in held))
                                ps = min(st.pinned_seq[rid] for rid in held)
                                for rid in members:
                                    if rid in st.expired:
                                        continue
                                    st.pins[rid] = h
                                    st.pin_incs[rid] = set(ids)
                                    st.pinned_seq[rid] = ps
                next_iid += 1

            # ---- vi pham an toan (chi o lo co drift that) ------------------------------------
            # Bao cao duoc tha (khong nhan nao, hoac nhan khong lam no bi anh huong) ma so moi that ra
            # sai. (a) thieu nhan: khong co nhan, hoac voi nhan dung bao cao da khong duoc tha, hoac do
            # lech chi den tu lo drift truoc bi bo sot; (b) do bo luat: co nhan dung van tha va chinh
            # dong cua lo t lam bao cao lech (classify_violation).
            if cur_event is not None:
                for r in reports:
                    rid = r.report_id
                    if deviation_at(rid) <= 0.001:
                        continue
                    # Bi tha khi da co nhan: bo luat ket luan Khong sai (P3, P3a), hoac bao cao khong
                    # tham chieu cot co nhan (lineage cot: P2, P3b). Khong co nhan thi ca hai deu tha.
                    freed_by = {
                        True: not labels or verdict[rid] is Verdict.KHONG_SAI,
                        False: not labels or not _refs(r.sql_trino, lab_pairs),
                    }
                    for fam, uses_rules in ((("P3", "P3a"), True), (("P2", "P3b"), False)):
                        if not freed_by[uses_rules]:
                            continue
                        cls = (
                            self.classify_violation(t, r, cur_event, uses_rules)
                            if labels
                            else "thieu_nhan"
                        )
                        cls = "bo_luat" if cls == "bo_luat" else "thieu_nhan"
                        for p in fam:
                            m[p]["vi_pham_an_toan"] += 1
                            m[p][f"vi_pham_{cls}"] += 1
                        if uses_rules:
                            got = (
                                rules.evaluate(labels, r.sql_trino, "orders", rid)
                                if labels
                                else None
                            )
                            cases.append(
                                {
                                    "lo": t,
                                    "loai_drift": cur_event.kind,
                                    "ti_le_don_drift": cur_event.frac,
                                    "bao_cao": rid,
                                    "nhan": "; ".join(
                                        f"{lb.drift_type.value}({lb.table}.{lb.column}"
                                        + (f", k={lb.k:g}" if lb.k else "")
                                        + ")"
                                        for lb in labels
                                    )
                                    or "(không có nhãn)",
                                    "ket_luan": got.verdict.value if got else "",
                                    "ma_luat": " ".join(got.rule_ids) if got else "",
                                    "trace": got.trace if got else "",
                                    "ket_luan_nhan_dung": self.truth_verdict(
                                        cur_event.kind, r
                                    ).value,
                                    "do_lech": round(deviation_at(rid), 6),
                                    "nguyen_nhan": cls,
                                    "sql": " ".join(r.sql_trino.split()),
                                }
                            )

            # ---- B8: go ghim / bo co khi ho so duoc giai quyet ---------------------------------
            # P3, P3a, P3b theo B8 cua SPEC 3.2: doc lai dung cac dong nghi loi cua ho so o lo t.
            for p in POLICIES:
                st = states[p]
                if p in HOLD_LIFECYCLE:
                    done = {
                        i.iid
                        for i in incidents[p]
                        if i.lot < t
                        and (
                            (i.true_event is None and i.resolve <= t)
                            or self.rows_clean(i.skey, active)
                        )
                    }
                else:
                    done = {i.iid for i in incidents[p] if i.resolve <= t}
                for rid in list(st.pins):
                    st.pin_incs[rid] -= done
                    if not st.pin_incs[rid]:
                        del st.pins[rid], st.pin_incs[rid], st.pinned_seq[rid]
                for rid in list(st.flags):
                    st.flags[rid] -= done
                    if not st.flags[rid]:
                        del st.flags[rid]
                        st.expired.discard(rid)

            # ---- B8b: het han giu sau N lo (muc 11.1), ca nhom cung luc ------------------------
            if cfg.hold_n != math.inf:
                for p in HOLD_LIFECYCLE:
                    st = states[p]
                    units = (
                        [[rid] for rid in rep_by]
                        if p == "P3a"
                        else [*groups.values(), *[[r] for r in rep_by if not rep_by[r].group_id]]
                    )
                    for members in units:
                        if not any(
                            rid in st.pins and t - st.pinned_seq[rid] >= cfg.hold_n
                            for rid in members
                        ):
                            continue
                        for rid in members:
                            if rid not in st.pins:
                                continue
                            st.flags.setdefault(rid, set()).update(st.pin_incs[rid])
                            del st.pins[rid], st.pin_incs[rid], st.pinned_seq[rid]
                            st.expired.add(rid)
                            m[p]["het_han"] += 1
                            per_report[p][rid]["het_han"] += 1
                            per_report[p][rid]["het_han_lo"].append(t)

            # ---- hien thi va dem --------------------------------------------------------------
            for p in POLICIES:
                st, mp = states[p], m[p]
                shown: dict[str, int] = {}
                for r in reports:
                    rid = r.report_id
                    d = deviation_at(rid)
                    if rid in st.pins:
                        shown[rid] = st.pins[rid]
                        mp["D"] += 1
                        mp["D_max"] = max(mp["D_max"], t - st.pins[rid])
                        for tau in TAUS:
                            if d <= max(tau, EPS):
                                mp[f"S@{tau}"] += 1
                        continue
                    shown[rid] = t
                    flagged = rid in st.flags
                    if flagged:
                        mp["co"] += 1
                        if d <= 0.001:
                            mp["co_oan@0.001"] += 1
                    for tau in TAUS:
                        if d > max(tau, EPS):
                            mp[f"{'W1' if flagged else 'W0'}@{tau}"] += 1
                    if d > 0.001:
                        per_report[p][rid]["W1" if flagged else "W0"] += 1
                for members in groups.values():
                    if len({shown[rid] for rid in members}) > 1:
                        mp["lech_nhom"] += len(members)

        return RunResult(
            self.seed,
            cfg.name,
            param,
            m,
            latency,
            len(reports),
            cfg.n_lots - PROFILE_LOTS,
            len(detected),
            len(events),
            missed_lots,
            sum(e.fix - e.start for e in events),
            cases,
            per_report,
        )


# --------------------------------------------------------------------------------------------
# Thong ke
# --------------------------------------------------------------------------------------------

# Phan vi 0,975 cua phan phoi t (hai phia 95%), bac tu do 1..30; lon hon dung 1,96.
_T975 = [
    12.706,
    4.303,
    3.182,
    2.776,
    2.571,
    2.447,
    2.365,
    2.306,
    2.262,
    2.228,
    2.201,
    2.179,
    2.160,
    2.145,
    2.131,
    2.120,
    2.110,
    2.101,
    2.093,
    2.086,
    2.080,
    2.074,
    2.069,
    2.064,
    2.060,
    2.056,
    2.052,
    2.048,
    2.045,
    2.042,
]


def mean_ci(xs: list[float]) -> tuple[float, float, float]:
    """(trung binh, can duoi, can tren) khoang tin cay 95% theo phan phoi t."""
    n = len(xs)
    if n == 0:
        return (math.nan, math.nan, math.nan)
    mu = sum(xs) / n
    if n == 1:
        return (mu, mu, mu)
    sd = math.sqrt(sum((x - mu) ** 2 for x in xs) / (n - 1))
    tq = _T975[n - 2] if n - 1 <= len(_T975) else 1.96
    h = tq * sd / math.sqrt(n)
    return (mu, mu - h, mu + h)


def sign_test_p(diffs: list[float]) -> float:
    """p hai phia cua kiem dinh dau (so sanh theo cap cung seed), bo cac cap bang nhau."""
    pos = sum(1 for d in diffs if d > 0)
    neg = sum(1 for d in diffs if d < 0)
    n = pos + neg
    if n == 0:
        return 1.0
    k = min(pos, neg)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2**n
    return min(1.0, 2 * tail)
