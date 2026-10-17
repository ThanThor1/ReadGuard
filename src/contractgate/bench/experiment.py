"""Thi nghiem benchmark (muc 13): tiem drift kieu CDC, hai dap an, sau baseline + ContractGate.

Benchmark CHI DO LOI (bo luat): du lieu va dap an tinh bang DuckDB trong bo nho, loi duoc goi truc
tiep (`core.drift`, `core.rules`). Khong can Docker.

Moi ca = (seed, kich ban drift, bao cao). Mot ca "that su sai" o nguong tau khi ket qua tren du lieu
co drift lech ket qua tren ban sach qua tau (hoac tap dong khac).
"""

from __future__ import annotations

import functools
import math
import operator
import random
import time
from dataclasses import dataclass, field

from contractgate.bench.data import DriftSpec, StructLab, TpchLab
from contractgate.bench.workload import BenchReport
from contractgate.core import drift as drift_mod
from contractgate.core import lineage, rules
from contractgate.core.model import ColumnSpec, Contract, DriftLabel, DriftType, Verdict
from contractgate.core.profile import learn_profiles

TAUS = (0.0, 0.001, 0.01, 0.05)
B5_CHANGE = 0.5  # B5: giu khi mot o so doi qua 50% so voi snapshot truoc
B2_FACTOR = 5.0  # B2: dong co gia tri tien ngoai [min/5, max*5] cua lo hoc la vi pham
EPS = 1e-9

SHIPMODES = ("AIR", "FOB", "MAIL", "RAIL", "REG AIR", "SHIP", "TRUCK")
PRIORITIES = ("1-URGENT", "2-HIGH", "3-MEDIUM", "4-NOT SPECIFIED", "5-LOW")

CONTRACTS = {
    "lineitem": Contract(
        "lineitem",
        {
            "l_extendedprice": ColumnSpec("l_extendedprice", "DOUBLE", "money"),
            "l_quantity": ColumnSpec("l_quantity", "DOUBLE", "number"),
            "l_discount": ColumnSpec("l_discount", "DOUBLE", "number"),
            "l_shipmode": ColumnSpec("l_shipmode", "VARCHAR", "category", allowed=SHIPMODES),
            "l_returnflag": ColumnSpec(
                "l_returnflag", "VARCHAR", "category", allowed=("A", "N", "R")
            ),
            "l_linestatus": ColumnSpec("l_linestatus", "VARCHAR", "category", allowed=("F", "O")),
        },
    ),
    "orders": Contract(
        "orders",
        {
            "o_totalprice": ColumnSpec("o_totalprice", "DOUBLE", "money"),
            "o_orderpriority": ColumnSpec(
                "o_orderpriority", "VARCHAR", "category", allowed=PRIORITIES
            ),
            "o_orderstatus": ColumnSpec(
                "o_orderstatus", "VARCHAR", "category", allowed=("F", "O", "P")
            ),
        },
    ),
}

METHODS = ("B0", "B1", "B2", "B3", "B4", "B5", "ContractGate")
METHOD_VI = {
    "B0": "B0 Không có cổng",
    "B1": "B1 Giữ cả lô (WAP)",
    "B2": "B2 Loại bản ghi vi phạm",
    "B3": "B3 Bỏ qua theo DAG",
    "B4": "B4 Lineage cột",
    "B5": "B5 Chạy lại, so snapshot trước",
    "ContractGate": "ContractGate",
}


def drift_specs(quick: bool = False) -> list[DriftSpec]:
    li = ("lineitem", "l_extendedprice")
    money_group = (li, ("orders", "o_totalprice"))
    fracs = (1.0, 0.5, 0.1) if not quick else (1.0, 0.1)
    ks = (10.0, 100.0, 1000.0) if not quick else (1000.0,)
    out = []
    for k in ks:
        for cols in ((li,), money_group):
            for f in fracs:
                out.append(DriftSpec("unit_change", cols, k, f))
    for col in (("lineitem", "l_shipmode"), ("orders", "o_orderpriority")):
        for f in fracs:
            out.append(DriftSpec("new_value", (col,), None, f))
            out.append(DriftSpec("null_spike", (col,), None, f))
    for f in fracs:
        out.append(DriftSpec("valid_change", (li,), None, f))
    return out


# --------------------------------------------------------------------------------------------
# So sanh ket qua
# --------------------------------------------------------------------------------------------


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _keyed(rows: list[dict]) -> dict:
    out: dict = {}
    for r in rows:
        key = tuple((k, str(v)) for k, v in sorted(r.items()) if not _is_num(v) and v is not None)
        nums = tuple((k, v) for k, v in sorted(r.items()) if _is_num(v) or v is None)
        out.setdefault(key, []).append(nums)
    for k in out:
        out[k].sort(key=lambda t: [(-math.inf if x is None else x) for _, x in t])
    return out


def _rel(a, b) -> float:
    if a is None or b is None:
        return 0.0 if a is b else math.inf
    if a == b:
        return 0.0
    return abs(a - b) / max(abs(b), EPS)


def deviation(rows: list[dict], truth: list[dict], ignore_new_keys: bool = False) -> float:
    """Do lech lon nhat (tuong doi) giua hai ket qua; inf neu tap dong khac."""
    a, b = _keyed(rows), _keyed(truth)
    keys = a.keys() & b.keys() if ignore_new_keys else a.keys() | b.keys()
    if not ignore_new_keys and a.keys() != b.keys():
        return math.inf
    if ignore_new_keys and not (b.keys() <= a.keys()):
        return math.inf  # mat nhom cu
    worst = 0.0
    for k in keys:
        ra, rb = a[k], b[k]
        if len(ra) != len(rb):
            if ignore_new_keys:
                continue
            return math.inf
        for x, y in zip(ra, rb, strict=True):
            for (_, u), (_, v) in zip(x, y, strict=True):
                worst = max(worst, _rel(u, v))
    return worst


# --------------------------------------------------------------------------------------------
# Nhan drift
# --------------------------------------------------------------------------------------------


def oracle_labels(spec: DriftSpec) -> list[DriftLabel]:
    if spec.kind == "valid_change":
        return []
    t = {
        "unit_change": DriftType.UNIT_CHANGE,
        "new_value": DriftType.NEW_VALUE,
        "null_spike": DriftType.NULL_SPIKE,
    }[spec.kind]
    params = (
        {"k": spec.k}
        if spec.k
        else ({"new_values": ["GIA_TRI_MOI"]} if spec.kind == "new_value" else {})
    )
    return [DriftLabel(c, t, dict(params), table=tb) for tb, c in spec.columns]


def detected_labels(
    lab: TpchLab, b: int, spec: DriftSpec, seed: int, profiles: dict
) -> list[DriftLabel]:
    out = []
    for t, contract in CONTRACTS.items():
        rows = lab.batch_rows(t, b, spec, seed)
        res = drift_mod.detect(rows, profiles[t], contract)
        for lb in res.labels:
            out.append(DriftLabel(lb.column, lb.drift_type, lb.params, lb.evidence, table=t))
    return out


# --------------------------------------------------------------------------------------------
# Dap an cau truc (50 CSDL ngau nhien nho)
# --------------------------------------------------------------------------------------------


class StructuralTruth:
    def __init__(self, n_db: int = 50) -> None:
        self.lab = StructLab(n_db)
        self._clean: dict[tuple[str, int], list[dict] | None] = {}
        self._cache: dict[tuple, bool] = {}
        self._views: dict[int, tuple | None] = {}

    def _clean_rows(self, rep: BenchReport, i: int):
        key = (rep.report_id, i)
        if key not in self._clean:
            self.lab.make_views(i, f"c{i}", None)
            try:
                self._clean[key] = self.lab.run(f"c{i}", rep.sql_run)
            except Exception:  # noqa: BLE001 - truy van khong chay duoc tren CSDL nho
                self._clean[key] = None
        return self._clean[key]

    def informative(self, rep: BenchReport) -> bool:
        """Bao cao cho ket qua khac nhau tren cac CSDL nho? Neu luon rong/hang (vd bo loc qua hep
        khong dong nao khop) thi phep thu khong noi duoc gi: dap an cau truc la 'khong xac dinh'."""
        seen = set()
        for i in range(self.lab.n_db):
            rows = self._clean_rows(rep, i)
            if rows is None:
                continue
            seen.add(repr(sorted(repr(sorted(r.items())) for r in rows)))
            if len(seen) > 1:
                return True
        return False

    def can_change(self, rep: BenchReport, spec: DriftSpec) -> bool | None:
        key = (rep.report_id, spec.signature())
        if key in self._cache:
            return self._cache[key]
        if not self.informative(rep):
            self._cache[key] = None
            return None
        changed = False
        for i in range(self.lab.n_db):
            clean = self._clean_rows(rep, i)
            if clean is None:
                continue
            if self._views.get(i) != spec.signature():
                self.lab.make_views(i, f"d{i}", spec)
                self._views[i] = spec.signature()
            try:
                dirty = self.lab.run(f"d{i}", rep.sql_run)
            except Exception:  # noqa: BLE001 - vd so sanh chuoi moi voi kieu khac
                changed = True
                break
            if deviation(dirty, clean) > EPS:
                changed = True
                break
        self._cache[key] = changed
        return changed


# --------------------------------------------------------------------------------------------
# Vong thi nghiem
# --------------------------------------------------------------------------------------------


@dataclass
class Case:
    seed: int
    batch: int
    spec: DriftSpec
    report: BenchReport
    dev: float  # do lech cua ket qua co drift so voi dap an
    dev_b2: float  # do lech khi B2 loai ban ghi vi pham
    struct_change: bool | None
    labels: dict[str, list[DriftLabel]]
    held: dict[str, dict[str, bool]] = field(
        default_factory=dict
    )  # nguon nhan -> phuong phap -> giu?
    verdict: dict[str, Verdict] = field(default_factory=dict)
    rule_ids: dict[str, list[str]] = field(default_factory=dict)
    core_ms: float = 0.0


def _reads(rep: BenchReport) -> set[str]:
    try:
        return lineage.parse(rep.sql_trino).tables()
    except lineage.SqlError:
        return set()


def _violations(train: dict[str, list[dict]]) -> dict[str, str]:
    """Vi tu SQL cho cac dong vi pham hop dong (B2), hoc tu cac lo binh thuong."""
    preds = {}
    for t, contract in CONTRACTS.items():
        parts = []
        rows = train[t]
        for name, spec in contract.columns.items():
            vals = [r[name] for r in rows if r.get(name) is not None]
            if spec.kind == "money" and vals:
                lo, hi = min(vals) / B2_FACTOR, max(vals) * B2_FACTOR
                parts.append(f"({name} > {hi} OR {name} < {lo})")
            if spec.kind == "category":
                allowed = ", ".join(f"'{a}'" for a in spec.allowed)
                parts.append(f"({name} NOT IN ({allowed}))")
            if len(vals) == len(rows):  # cot chua tung NULL: NULL la vi pham
                parts.append(f"({name} IS NULL)")
        preds[t] = " OR ".join(parts) or "FALSE"
    return preds


def run_experiment(
    reports: list[BenchReport],
    seeds: list[int],
    quick: bool = False,
    log=print,
) -> list[Case]:
    lab = TpchLab(0.1)
    st = StructuralTruth()
    cases: list[Case] = []
    reads = {r.report_id: _reads(r) for r in reports}
    for seed in seeds:
        rng = random.Random(seed)
        b = rng.randint(40, lab.n_batches - 6)
        log(f"seed {seed}: lô drift = {b} (tháng {1992 + b // 12}-{b % 12 + 1:02d})")
        lab.make_snapshot("prev", b - 1)
        lab.make_snapshot("clean", b)
        prev = {r.report_id: lab.run("prev", r.sql_run) for r in reports}
        clean = {r.report_id: lab.run("clean", r.sql_run) for r in reports}
        train = {
            t: functools.reduce(
                operator.iadd, (lab.batch_rows(t, x, None, seed) for x in range(b - 3, b)), []
            )
            for t in CONTRACTS
        }
        profiles = {t: learn_profiles(train[t], CONTRACTS[t]) for t in CONTRACTS}
        viol = _violations(train)
        for spec in drift_specs(quick):
            t0 = time.time()
            lab.make_snapshot("cur", b, spec, b, seed)
            lab.make_snapshot("b2", b, spec, b, seed, exclude=viol)
            drifted_tables = {tb for tb, _ in spec.columns}
            labels = {
                "phat_hien": detected_labels(lab, b, spec, seed, profiles),
                "chuan": oracle_labels(spec),
            }
            for rep in reports:
                touches = bool(reads[rep.report_id] & drifted_tables)
                cur = lab.run("cur", rep.sql_run) if touches else clean[rep.report_id]
                truth_rows = cur if spec.kind == "valid_change" else clean[rep.report_id]
                dev = deviation(cur, truth_rows)
                b2 = lab.run("b2", rep.sql_run) if touches else cur
                dev_b2 = deviation(b2, truth_rows)
                b5_hold = deviation(cur, prev[rep.report_id], ignore_new_keys=True) > B5_CHANGE
                struct = st.can_change(rep, spec) if spec.kind != "valid_change" else None
                case = Case(seed, b, spec, rep, dev, dev_b2, struct, labels)
                for src, lbs in labels.items():
                    tic = time.perf_counter()
                    v = rules.evaluate(lbs, rep.sql_trino, "lineitem", rep.report_id)
                    elapsed = (time.perf_counter() - tic) * 1000
                    if src == "chuan":
                        case.core_ms = elapsed
                    case.verdict[src] = v.verdict
                    case.rule_ids[src] = v.rule_ids
                    lb_tables = {lb.table for lb in lbs}
                    target = lineage.DriftTarget.multi(
                        (lb.table, lb.column) for lb in lbs if lb.column
                    )
                    try:
                        refs = (
                            bool(lineage.references(lineage.parse(rep.sql_trino), target))
                            if lbs
                            else False
                        )
                    except lineage.SqlError:
                        refs = True
                    case.held[src] = {
                        "B0": False,
                        "B1": bool(lbs),
                        "B2": False,
                        "B3": bool(reads[rep.report_id] & lb_tables),
                        "B4": refs,
                        "B5": b5_hold,
                        "ContractGate": v.verdict.affected,
                    }
                cases.append(case)
            log(f"  {spec.name}: {len(reports)} báo cáo, {time.time() - t0:.1f} giây")
    return cases


# --------------------------------------------------------------------------------------------
# Chi so
# --------------------------------------------------------------------------------------------


def metrics(cases: list[Case], groups: dict[str, set[str]]) -> list[dict]:
    rows = []
    for src in ("phat_hien", "chuan"):
        for gname, gset in groups.items():
            cs = [c for c in cases if c.report.group in gset]
            if not cs:
                continue
            for tau in TAUS:
                for m in METHODS:
                    wrong = [(c.dev_b2 if m == "B2" else c.dev) > max(tau, EPS) for c in cs]
                    held = [c.held[src][m] for c in cs]
                    n_wrong = sum(wrong)
                    n_ok = len(cs) - n_wrong
                    missed = sum(w and not h for w, h in zip(wrong, held, strict=True))
                    false_hold = sum((not w) and h for w, h in zip(wrong, held, strict=True))
                    drift_cases = [c for c in cs if c.spec.kind != "valid_change"]
                    safety = sum(1 for c in drift_cases if c.struct_change and not c.held[src][m])
                    # Chan oan theo dap an CAU TRUC: giu ma drift khong the doi ket qua tren bat ky CSDL nao
                    # da thu (tach khoi oan "do du lieu cu the khong cham toi").
                    no_struct = [c for c in drift_cases if c.struct_change is False]
                    oan_ct = sum(1 for c in no_struct if c.held[src][m])
                    row = {
                        "nhan": src,
                        "nhom": gname,
                        "tau": tau,
                        "phuong_phap": m,
                        "so_ca": len(cs),
                        "that_su_sai": n_wrong,
                        "lot": missed,
                        "ti_le_lot": round(missed / n_wrong, 4) if n_wrong else 0.0,
                        "chan_oan": false_hold,
                        "ti_le_chan_oan": round(false_hold / n_ok, 4) if n_ok else 0.0,
                        "vi_pham_an_toan": safety,
                        "chan_oan_cau_truc": oan_ct,
                        "ti_le_chan_oan_cau_truc": round(oan_ct / len(no_struct), 4)
                        if no_struct
                        else 0.0,
                    }
                    if m == "ContractGate":
                        labeled = [c for c in cs if c.labels[src]]
                        cov = [c.verdict[src] is not Verdict.KHONG_CHAC for c in labeled]
                        row["do_phu"] = round(sum(cov) / len(cov), 4) if cov else 1.0
                        row["ms_moi_bao_cao"] = round(sum(c.core_ms for c in cs) / len(cs), 3)
                    rows.append(row)
    return rows
