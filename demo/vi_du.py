"""Số liệu cho ví dụ trên slide, sinh từ code (M14, SPEC §21.7): `python -m demo vi-du`.

Mục đích: mọi con số của ví dụ cửa hàng trên slide phải lấy từ sản phẩm thật, không gõ tay. Lệnh dựng một cửa hàng
3.000 đơn, cho dữ liệu đi qua đúng đường của sản phẩm (`readguard.overview.ReadGuard` với `SqlDetector`: luật SQL
của khối `checks` bên dưới, không có đáp án), và in bảng Markdown cho hai ví dụ, năm báo cáo:

    (a) trạng thái mới: 60 đơn trả hàng bị ghi thành `PENDING_REFUND` thay vì `REFUNDED`
    (b) đổi đơn vị giá: giá lưu theo nghìn đồng; 60 đơn (2%) được sửa giá (giảm 10%) nhưng giá mới bị ghi theo đồng

Lô 0: 2.900 đơn (2.660 hoàn tất, 120 hủy, 120 đã hoàn tiền), giá 300 (nghìn đồng), 300 đơn của khách mới. Lô 1: thêm
100 đơn hoàn tất (40 của khách mới) và sự cố của ví dụ. Cột của bảng: đáp án (dữ liệu đúng của lô 1, chỉ demo biết),
"chỉ cảnh báo" (số trên dữ liệu đầy đủ), `cb_branch` (báo cáo đọc cột lỗi giữ số của lần làm mới trước, lô 0),
`gate_revert_event` (cổng, chế độ clean hoàn tác theo sự kiện), `gate_policy` (cổng với `clean_policy`: giá trị lạ →
loại dòng, đổi đơn vị → hoàn tác theo sự kiện), rồi chế độ và nhãn của `gate_policy`.

Hướng của ví dụ (b) ngược với "ghi giá theo nghìn đồng" (giá nhỏ đi 1000 lần): luật giá của ví dụ chỉ thấy giá **lớn**
bất thường (r ≥ 5), nên ví dụ dùng chiều giá lớn lên 1000 lần (DECISIONS.md, M14).
"""

from __future__ import annotations

import dataclasses
from decimal import Decimal

import duckdb
import pyarrow as pa

from readguard import config, schema
from readguard.detect.checks import SqlDetector
from readguard.engines.duck import run_report
from readguard.gate.decide import _fmt
from readguard.overview import ReadGuard
from readguard.reports.registry import Report
from readguard.state.incremental import init_state

T = "shop_orders"
CONFIG = {
    "tables": {
        T: {
            "key": ["id"],
            "columns": {
                "id": "BIGINT",
                "customer_kind": "VARCHAR",
                "product": "VARCHAR",
                "qty": "INTEGER",
                "status": "VARCHAR",
                "price": "DECIMAL(14,2)",
            },
        }
    },
    "monitor": {
        "table": T,
        "columns": {
            "status": {"rule": "new_value"},
            "price": {"rule": "unit"},
        },
    },
    "detector": "sql",
    # Luật phát hiện (Q1, SPEC §7.5): trạng thái chưa có ở lô 0; đơn giá gấp ≥ 5 lần giá chuẩn của sản phẩm (trung
    # vị đơn giá ở lô 0).
    "checks": {
        "setup": [
            "CREATE OR REPLACE TABLE moc_gia AS SELECT product, median(price / qty) AS gia "
            "FROM {log} WHERE _batch_id = 0 GROUP BY 1"
        ],
        "rules": {
            "status": {
                "rows": "SELECT * FROM {batch} WHERE status IS NOT NULL AND status NOT IN "
                "(SELECT status FROM {log} WHERE _batch_id = 0 AND status IS NOT NULL)"
            },
            "price": {
                "rows": "SELECT * FROM (SELECT b.*, (CAST(b.price AS DOUBLE) / CAST(b.qty AS DOUBLE)) "
                "/ g.gia AS factor FROM {batch} b LEFT JOIN moc_gia g ON g.product = b.product "
                "WHERE b.price IS NOT NULL AND b.qty IS NOT NULL) WHERE factor >= 5"
            },
        },
    },
}
POLICY = {"new_value": "drop", "unit": "revert_event"}
REPORTS = [
    Report("so_don", "shop", "scalar", f"SELECT COUNT(*) AS v FROM {T}"),
    Report(
        "khach_moi", "shop", "scalar", f"SELECT COUNT(*) AS v FROM {T} WHERE customer_kind = 'new'"
    ),
    Report(
        "doanh_thu_thuan",
        "shop",
        "scalar",
        f"SELECT SUM(price) AS v FROM {T} WHERE status <> 'REFUNDED'",
    ),
    Report(
        "ti_le_hoan_tien",
        "shop",
        "scalar",
        f"SELECT AVG(CASE WHEN status = 'REFUNDED' THEN 1.0 ELSE 0 END) AS v FROM {T}",
    ),
    Report(
        "so_don_huy", "shop", "scalar", f"SELECT COUNT(*) AS v FROM {T} WHERE status = 'CANCELLED'"
    ),
]
NAMES = {
    "so_don": "Số đơn",
    "khach_moi": "Khách mới (số đơn)",
    "doanh_thu_thuan": "Doanh thu thuần (nghìn đồng)",
    "ti_le_hoan_tien": "Tỉ lệ hoàn tiền",
    "so_don_huy": "Số đơn hủy",
}
PRICE = 300  # nghìn đồng
N_ERR = 60


def _lot0() -> list[dict]:
    rows = []
    for i in range(2900):
        st = "REFUNDED" if i < 120 else "CANCELLED" if i < 240 else "COMPLETED"
        rows.append(
            {
                "id": i,
                "customer_kind": "new" if i >= 2600 else "returning",
                "product": f"P{i % 5}",
                "qty": 1,
                "status": st,
                "price": PRICE,
            }
        )
    return rows


def _lot1(rows: dict[int, dict], case: str) -> tuple[list[tuple[str, dict]], dict[int, dict]]:
    """Sự kiện của lô 1 ở luồng bẩn, và trạng thái đúng sau lô 1 (đáp án)."""
    dirty, truth = [], {k: dict(v) for k, v in rows.items()}
    for j in range(100):
        r = {
            "id": 2900 + j,
            "customer_kind": "new" if j < 40 else "returning",
            "product": f"P{j % 5}",
            "qty": 1,
            "status": "COMPLETED",
            "price": PRICE,
        }
        dirty.append(("c", r))
        truth[r["id"]] = dict(r)
    targets = [i for i in sorted(rows) if rows[i]["status"] == "COMPLETED"][::40][:N_ERR]
    for i in targets:
        if case == "a":
            truth[i]["status"] = "REFUNDED"
            dirty.append(("u", {**rows[i], "status": "PENDING_REFUND"}))
        else:
            truth[i]["price"] = PRICE * 0.9
            dirty.append(("u", {**rows[i], "price": PRICE * 0.9 * 1000}))
    return dirty, truth


def _write(con, B: int, events: list[tuple[str, dict]], lsn: int) -> tuple[pa.Table, int]:
    out = []
    for op, r in events:
        lsn += 1
        out.append(
            {**r, "price": Decimal(f"{r['price']:.2f}"), "_batch_id": B, "_lsn": lsn, "_op": op}
        )
    a = pa.Table.from_pylist(out, schema=schema.arrow_schema(schema.log_cols(T)))
    con.register("_new", a)
    con.execute(f"INSERT INTO {schema.log_table('dirty', T)} SELECT * FROM _new")
    con.unregister("_new")
    return a, lsn


def scenario(case: str) -> list[dict]:
    """Một ví dụ ('a' hoặc 'b'): mỗi báo cáo một dòng gồm các giá trị và quyết định ở lô 1."""
    base = config.from_dict(CONFIG)
    old = schema._cfg
    schema.use(base)
    con = duckdb.connect()
    try:
        con.execute(schema.ddl(schema.log_table("dirty", T), schema.log_cols(T)))
        lot0 = _lot0()
        _, lsn = _write(con, 0, [("c", r) for r in lot0], 0)
        init_state(con, {T: f"(SELECT * FROM {schema.log_table('dirty', T)} WHERE _batch_id = 0)"})
        gate = ReadGuard(con, SqlDetector())
        st0 = gate.ingest(0, None)
        gate.decide(0, st0, REPORTS)
        before = {r.id: _value(con, "v_full", r) for r in REPORTS}
        events, truth = _lot1({r["id"]: r for r in lot0}, case)
        a, lsn = _write(con, 1, events, lsn)
        st = gate.ingest(1, {T: a})
        dec_event = gate.decide(1, st, REPORTS)
        schema.use(dataclasses.replace(base, clean_policy=dict(POLICY)))
        dec_policy = gate.decide(1, st, REPORTS)
        schema.use(base)
        full = {r.id: _value(con, "v_full", r) for r in REPORTS}
        con.execute("CREATE SCHEMA v_truth")
        con.execute(f"CREATE TABLE v_truth.{T} AS SELECT * FROM v_full.{T} LIMIT 0")
        con.executemany(
            f"INSERT INTO v_truth.{T} VALUES (?, ?, ?, ?, ?, ?)",
            [tuple(r[c] for c, _ in schema.COLS[T]) for r in truth.values()],
        )
        out = []
        for rep in REPORTS:
            de, dp = dec_event[rep.id], dec_policy[rep.id]
            reads = bool(de.incidents)
            out.append(
                {
                    "id": rep.id,
                    "truth": _value(con, "v_truth", rep),
                    "alert_only": full[rep.id],
                    "cb_branch": before[rep.id] if reads else full[rep.id],
                    "gate_revert_event": _shown(con, rep, de, full, before),
                    "gate_policy": _shown(con, rep, dp, full, before),
                    "mode_event": de.mode,
                    "mode": dp.mode,
                    "label": dp.label,
                    "label_event": de.label,
                    "incidents": [i.incident_id for i in st.incidents],
                }
            )
        return out
    finally:
        con.close()
        schema._cfg = old


def _value(con, sch: str, rep: Report) -> float:
    return float(run_report(con, sch, rep.sql, rep.keys)[0]["v"])


def _shown(con, rep, d, full, before) -> float:
    """Số mà báo cáo hiển thị theo quyết định: clean → khung nhìn sạch của nó; pin → lô 0; còn lại → đầy đủ."""
    if d.mode == "clean":
        return _value(con, f"v_{d.clean_variant}", rep)
    if d.mode == "pin":
        return before[rep.id]
    return full[rep.id]


def _num(rid: str, x: float) -> str:
    if rid == "ti_le_hoan_tien":
        return f"{x * 100:.2f}".replace(".", ",") + "%"
    return _fmt(round(x, 2))


TITLES = {
    "a": "(a) Trạng thái mới: 60 đơn trả hàng bị ghi thành `PENDING_REFUND` (tổng 3.000 đơn)",
    "b": "(b) Đổi đơn vị giá: 60 đơn (2%) sửa giá giảm 10%, giá mới bị ghi theo đồng thay vì nghìn đồng",
}


def markdown() -> str:
    """Bảng Markdown của hai ví dụ (đầu ra của `python -m demo vi-du`, cũng là ảnh chụp của test)."""
    parts = [
        "# Ví dụ cửa hàng: số liệu sinh từ code (`python -m demo vi-du`)",
        "Cửa hàng 3.000 đơn sau lô 1; giá lưu theo nghìn đồng. Số liệu chạy qua sản phẩm thật (`ReadGuard`, "
        "`SqlDetector`); cột đáp án chỉ demo biết. `cb_branch` giữ số của lô 0 cho báo cáo đọc cột lỗi. "
        "`gate_policy` dùng `clean_policy: {new_value: drop, unit: revert_event}`.",
    ]
    head = [
        "Báo cáo",
        "Đáp án",
        "Chỉ cảnh báo",
        "cb_branch",
        "gate_revert_event",
        "gate_policy",
        "Chế độ (revert_event / policy)",
        "Nhãn của cổng (gate_policy)",
    ]
    for case in ("a", "b"):
        rows = scenario(case)
        lines = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
        for r in rows:
            cells = [NAMES[r["id"]]] + [
                _num(r["id"], r[k])
                for k in ("truth", "alert_only", "cb_branch", "gate_revert_event", "gate_policy")
            ]
            cells += [f"{r['mode_event']} / {r['mode']}", r["label"] or "—"]
            lines.append("| " + " | ".join(cells) + " |")
        diff = [r for r in rows if r["label_event"] != r["label"]]
        note = "".join(
            f"\n\nNhãn của gate_revert_event ở `{r['id']}`: {r['label_event']}" for r in diff
        )
        incs = ", ".join(f"`{i}`" for i in rows[0]["incidents"]) or "không có"
        parts.append(
            f"## {TITLES[case]}\n\nSự cố bộ phát hiện mở ở lô 1: {incs}.\n\n"
            + "\n".join(lines)
            + note
        )
    return "\n\n".join(parts) + "\n"
