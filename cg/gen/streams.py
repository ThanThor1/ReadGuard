"""Áp thao tác lên hai luồng sạch / bẩn → sự kiện CDC (SPEC §5.3).

Hai luồng dùng cùng một chuỗi `_lsn`. Ảnh sau của sự kiện bẩn tính từ TRẠNG THÁI BẨN: cột mà thao tác không
chạm tới giữ giá trị bẩn cũ (một dòng có 'X' rồi bị đổi giá thì sự kiện đổi giá vẫn mang 'X').
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import numpy as np
import pyarrow as pa

from cg import schema as S
from cg.config import Config
from cg.gen import inject
from cg.gen.initial import InitialInfo
from cg.gen.ops import GenContext, Op, generate_ops, line_code, money

_ARROW = {
    "BIGINT": pa.int64(),
    "INTEGER": pa.int32(),
    "DECIMAL(15,2)": pa.decimal128(15, 2),
    "VARCHAR": pa.string(),
    "DATE": pa.date32(),
    "BOOLEAN": pa.bool_(),
}


def arrow_schema(cols: list[tuple[str, str]]) -> pa.Schema:
    return pa.schema([(c, _ARROW[t]) for c, t in cols])


def to_arrow(rows: list[dict], cols: list[tuple[str, str]]) -> pa.Table:
    return pa.Table.from_pylist(rows, schema=arrow_schema(cols))


@dataclass
class BatchEvents:
    batch: int
    events: dict[
        str, dict[str, pa.Table]
    ]  # stream -> table -> sự kiện (cột bảng + _batch_id, _lsn, _op)
    truth: pa.Table  # table_name, _lsn, column_name


def _same(a, b) -> bool:
    return (a is None and b is None) or (a is not None and b is not None and a == b)


class StreamGenerator:
    def __init__(self, con, cfg: Config, seed: int, info: InitialInfo) -> None:
        self.con = con
        self.cfg = cfg
        self.rng_ops = np.random.Generator(np.random.PCG64(seed))
        # Generator riêng cho chèn drift: thao tác không phụ thuộc vào drift (§5.2).
        self.rng_inj = np.random.Generator(np.random.PCG64(seed + 1))
        self.ctx = GenContext.load(con, info.n0, info.max_orderkey, cfg.sf)
        self.lsn = info.max_lsn

    # ---- đọc trạng thái hiện tại theo khóa ----------------------------------------------------
    def _rows(self, stream: str, table: str, where: str, arrow_keys: pa.Table) -> dict:
        self.con.register("_keys", arrow_keys)
        try:
            cols = S.names(table)
            sel = ", ".join(f"t.{c}" for c in cols)
            res = self.con.execute(
                f"SELECT {sel} FROM {S.cur_table(stream, table)} t JOIN _keys k ON {where}"
            ).fetchall()
        finally:
            self.con.unregister("_keys")
        out = {}
        for r in res:
            row = dict(zip(cols, r, strict=True))
            key = tuple(row[k] for k in S.KEYS[table])
            out[key] = row
        return out

    def _load_state(self, ops: list[Op]) -> dict:
        dels = sorted({o.key[0] for o in ops if o.kind == "del_order"})
        lines = sorted({o.key for o in ops if o.kind in ("return", "price")})
        orders = sorted({o.key[0] for o in ops if o.kind == "close"} | set(dels))
        state = {}
        for stream in S.STREAMS:
            li = {}
            if dels:
                li.update(
                    self._rows(
                        stream,
                        "lineitem",
                        "t.l_orderkey = k.k",
                        pa.table({"k": pa.array(dels, pa.int64())}),
                    )
                )
            if lines:
                li.update(
                    self._rows(
                        stream,
                        "lineitem",
                        "t.l_orderkey = k.o AND t.l_linenumber = k.l",
                        pa.table(
                            {
                                "o": pa.array([k[0] for k in lines], pa.int64()),
                                "l": pa.array([k[1] for k in lines], pa.int64()),
                            }
                        ),
                    )
                )
            od = (
                self._rows(
                    stream,
                    "orders",
                    "t.o_orderkey = k.k",
                    pa.table({"k": pa.array(orders, pa.int64())}),
                )
                if orders
                else {}
            )
            state[stream] = {"lineitem": li, "orders": od}
        return state

    def _fix(self, col: str, state: dict, emit) -> None:
        """Đội nguồn sửa dữ liệu ở lô F (§5.6): mỗi dòng lineitem đang lệch luồng sạch ở cột drift nhận một
        sự kiện 'u' đưa cột đó về giá trị sạch. Chạy sau mọi thao tác thường của lô và không dùng Generator
        nào, nên thao tác thường giống hệt nhau dù có sửa hay không."""
        touched = state["clean"]["lineitem"].keys() | self._deleted
        rows = self.con.execute(
            f"SELECT d.l_orderkey, d.l_linenumber FROM {S.cur_table('dirty', 'lineitem')} d "
            f"JOIN {S.cur_table('clean', 'lineitem')} c USING (l_orderkey, l_linenumber) "
            f"WHERE d.{col} IS DISTINCT FROM c.{col}"
        ).fetchall()
        stale = sorted({(int(o), int(n)) for o, n in rows} - touched)
        if stale:
            keys = pa.table(
                {
                    "o": pa.array([k[0] for k in stale], pa.int64()),
                    "l": pa.array([k[1] for k in stale], pa.int64()),
                }
            )
            on = "t.l_orderkey = k.o AND t.l_linenumber = k.l"
            for s_ in S.STREAMS:
                state[s_]["lineitem"].update(self._rows(s_, "lineitem", on, keys))
        for key in sorted(state["clean"]["lineitem"]):
            clean = state["clean"]["lineitem"][key]
            dirty = state["dirty"]["lineitem"].get(key)
            if dirty is not None and not _same(clean[col], dirty[col]):
                emit("lineitem", "u", clean, {**dirty, col: clean[col]})

    # ---- một lô ------------------------------------------------------------------------------
    def batch(self, b: int) -> BatchEvents:
        cfg, spec = self.cfg, self.cfg.drift
        ops = generate_ops(
            self.con, b, self.rng_ops, self.ctx, cfg.stream.rf_frac, cfg.stream.update_frac
        )
        state = self._load_state(ops)
        self._deleted: set[tuple] = set()  # khóa lineitem bị xóa trong lô (cho bước sửa §5.6)
        out = {s: {"lineitem": [], "orders": []} for s in S.STREAMS}
        truth: list[dict] = []

        def emit(table: str, op: str, clean: dict, dirty: dict) -> None:
            self.lsn += 1
            meta = {"_batch_id": b, "_lsn": self.lsn, "_op": op}
            out["clean"][table].append({**clean, **meta})
            out["dirty"][table].append({**dirty, **meta})
            if table == S.MONITORED_TABLE and op != "d":
                for c in S.MONITORED:
                    if not _same(clean[c], dirty[c]):
                        truth.append({"table_name": table, "_lsn": self.lsn, "column_name": c})
            key = tuple(clean[k] for k in S.KEYS[table])
            if op == "d" and table == "lineitem":
                self._deleted.add(key)
            for s, row in (("clean", clean), ("dirty", dirty)):
                if op == "d":
                    state[s][table].pop(key, None)
                else:
                    state[s][table][key] = row

        for op in ops:
            if op.kind == "del_order":
                ok = op.key[0]
                lkeys = sorted(k for k in state["clean"]["lineitem"] if k[0] == ok)
                for lk in lkeys:
                    emit(
                        "lineitem",
                        "d",
                        state["clean"]["lineitem"][lk],
                        state["dirty"]["lineitem"][lk],
                    )
                emit(
                    "orders",
                    "d",
                    state["clean"]["orders"][op.key],
                    state["dirty"]["orders"][op.key],
                )
            elif op.kind == "ins_order":
                emit("orders", "c", op.values, op.values)
            elif op.kind == "ins_line":
                dirty = inject.inject_line_insert(spec, b, self.rng_inj, op.values)
                emit("lineitem", "c", op.values, dirty)
            elif op.kind == "return":
                clean = {**state["clean"]["lineitem"][op.key], **op.values}
                ch = inject.inject_update(spec, b, self.rng_inj, "return", op.values)
                emit("lineitem", "u", clean, {**state["dirty"]["lineitem"][op.key], **ch})
            elif op.kind == "price":
                cur = state["clean"]["lineitem"][op.key]
                new = money(cur["l_extendedprice"] * Decimal(repr(1 + op.values["u"])))
                values = {"l_extendedprice": new}
                ch = inject.inject_update(spec, b, self.rng_inj, "price", values)
                emit(
                    "lineitem", "u", {**cur, **values}, {**state["dirty"]["lineitem"][op.key], **ch}
                )
            elif op.kind == "close":
                emit(
                    "orders",
                    "u",
                    {**state["clean"]["orders"][op.key], **op.values},
                    {**state["dirty"]["orders"][op.key], **op.values},
                )

        if b == cfg.fix_batch:
            self._fix(spec.column, state, emit)

        events = {
            s: {t: to_arrow(out[s][t], S.log_cols(t)) for t in S.LOGGED_TABLES} for s in S.STREAMS
        }
        tr = pa.Table.from_pylist(
            truth,
            schema=pa.schema(
                [("table_name", pa.string()), ("_lsn", pa.int64()), ("column_name", pa.string())]
            ),
        )
        return BatchEvents(b, events, tr)


def write_log(con, ev: BatchEvents) -> None:
    """Ghi sự kiện của lô vào *_log và nhãn thật vào truth_events."""
    for s in S.STREAMS:
        for t in S.LOGGED_TABLES:
            tbl = ev.events[s][t]
            if tbl.num_rows:
                con.register("_reg_ev", tbl)
                con.execute(f"INSERT INTO {S.log_table(s, t)} SELECT * FROM _reg_ev")
                con.unregister("_reg_ev")
    if ev.truth.num_rows:
        con.register("_reg_tr", ev.truth)
        con.execute("INSERT INTO truth_events SELECT * FROM _reg_tr")
        con.unregister("_reg_tr")


def generate_logs(cfg: Config, seed: int, out_dir=None, n_batches: int | None = None):
    """`cg gen`: sinh lô 0 và các lô thay đổi cho hai luồng, không chạy bộ phát hiện. Trả về kết nối DuckDB;
    có `out_dir` thì xuất *_log và truth_events ra parquet (để so hash, §5.5)."""
    import duckdb

    from cg.gen.initial import load_initial
    from cg.state.incremental import apply_batch

    con = duckdb.connect()
    info = load_initial(con, cfg.sf)
    gen = StreamGenerator(con, cfg, seed, info)
    for b in range(1, (cfg.n_batches if n_batches is None else n_batches) + 1):
        ev = gen.batch(b)
        write_log(con, ev)
        for s in S.STREAMS:
            apply_batch(con, s, b, ev.events[s])
    if out_dir is not None:
        export_logs(con, out_dir)
    return con


def export_logs(con, out_dir) -> list:
    from pathlib import Path

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files = []
    for s in S.STREAMS:
        for t in S.LOGGED_TABLES:
            p = out / f"{S.log_table(s, t)}.parquet"
            con.execute(
                f"COPY (SELECT * FROM {S.log_table(s, t)} ORDER BY _lsn) TO '{p}' (FORMAT parquet)"
            )
            files.append(p)
    p = out / "truth_events.parquet"
    con.execute(
        f"COPY (SELECT * FROM truth_events ORDER BY _lsn, column_name) TO '{p}' (FORMAT parquet)"
    )
    files.append(p)
    return files


__all__ = [
    "BatchEvents",
    "StreamGenerator",
    "write_log",
    "to_arrow",
    "arrow_schema",
    "line_code",
    "generate_logs",
    "export_logs",
]
