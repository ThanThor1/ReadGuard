"""Sự cố, trạng thái sự cố ở mỗi lô, và phần chung của mọi bộ phát hiện (SPEC §7.1).

Trong `overview.ContractGate.ingest`, bộ phát hiện chạy hai lần mỗi lô: `observe` (trước khi áp lô: đánh dấu sự kiện
nghi lỗi, mở sự cố) và `after_apply` (sau khi áp lô: đóng sự cố khi dữ liệu đã sạch). Giữa hai lần đó, `record_suspects`
ghi sự kiện nghi lỗi vào `suspect_events`; sau đó `incident_stats` tính lỗi lan rộng và phần dư.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import NamedTuple, Protocol

import pandas as pd
import pyarrow as pa

from cg import schema as S
from cg.state.views import CLEAN_VARIANTS, VARIANT_SCHEMA

# Luật của kiểu drift dùng để kiểm lại dữ liệu (§7.1 luật b, phần dư §8.4); cùng ngưỡng với RulesDetector §7.3.
UNIT_RATIO = 5.0
NULL_CLOSE_MARGIN = 0.01
PPU_TABLE = "_cg_ppu_part"


@dataclass
class Incident:
    incident_id: str
    table: str  # 'lineitem'
    column: str  # cột giám sát
    drift_type: str  # 'new_value' | 'unit' | 'null_spike'
    start_batch: int
    end_batch: int | None  # None = đang mở
    certainty: str  # 'exact' | 'high' | 'low' | 'approx'
    params: dict = field(default_factory=dict)  # known_values | factor | p05,p95


class IncidentStats(NamedTuple):
    """Trạng thái của một sự cố đang mở ở cuối một lô (§7.1). Cùng tên với cột của `incidents.parquet`.

    Phần dư tính riêng cho từng khung nhìn sạch, vì mỗi chiến lược cổng kiểm trên khung nhìn của chính nó (C13).
    """

    widespread: bool  # hơn một nửa số dòng hiện tại nghi lỗi ở cột của sự cố
    n_suspect_cur: int  # số dòng của dirty_cur_lineitem có cờ _sus_<cột>
    residual: int  # số dòng của v_revert vẫn vi phạm luật của kiểu drift
    residual_drop: int  # như trên, trên v_drop
    residual_event: int  # như trên, trên v_revert_event

    def for_view(self, variant: str) -> tuple[bool, int, int]:
        """(widespread, n_suspect_cur, phần dư của khung nhìn `variant`): dạng `decide_core` nhận."""
        res = {
            "revert": self.residual,
            "drop": self.residual_drop,
            "revert_event": self.residual_event,
        }
        return (self.widespread, self.n_suspect_cur, res[variant])


# Sự cố không có thống kê (sự cố giả của replay, hoặc thiếu trong log): không lan rộng, không dòng nghi lỗi.
NO_STATS = IncidentStats(False, 0, 0, 0, 0)


class Detector(Protocol):
    def observe(self, B: int, events: pd.DataFrame, con) -> tuple[list[Incident], pd.DataFrame]:
        """Trả về danh sách incident đang mở sau lô B, và DataFrame suspect cho các sự kiện của lô B
        (cột: table_name, _lsn, column_name, incident_id)."""
        ...


def empty_suspects() -> pd.DataFrame:
    return pd.DataFrame(
        {c: pd.Series(dtype="int64" if c == "_lsn" else "object") for c, _ in S.SUSPECT_COLS}
    )


def lot0_params(con) -> dict:
    """Tham số lấy từ lô 0 (§7.2): tập giá trị l_returnflag; p05, p95 của l_discount."""
    log = S.log_table("dirty", "lineitem")
    known = [
        r[0]
        for r in con.execute(
            f"SELECT DISTINCT l_returnflag FROM {log} WHERE _batch_id = 0 ORDER BY 1"
        ).fetchall()
    ]
    p05, p95 = con.execute(
        f"SELECT quantile_disc(l_discount, 0.05), quantile_disc(l_discount, 0.95) FROM {log} "
        "WHERE _batch_id = 0"
    ).fetchall()[0]
    return {"known_values": known, "p05": float(p05), "p95": float(p95)}


def _ensure_ppu(con) -> None:
    """Bảng giá đơn vị theo part ở lô 0 (§7.3): trung vị price/qty; part không có dữ liệu thì p_retailprice."""
    con.execute(
        f"CREATE TABLE IF NOT EXISTS {PPU_TABLE} AS SELECT p.p_partkey AS l_partkey, "
        "CAST(coalesce(m.ppu, p.p_retailprice) AS DOUBLE) AS ppu FROM main.part p LEFT JOIN ("
        "SELECT l_partkey, median(CAST(l_extendedprice AS DOUBLE) / CAST(l_quantity AS DOUBLE)) AS ppu "
        f"FROM {S.log_table('dirty', 'lineitem')} WHERE _batch_id = 0 GROUP BY 1) m "
        "ON m.l_partkey = p.p_partkey"
    )


def violations(con, relation: str, inc: Incident) -> int:
    """Số dòng của `relation` vi phạm luật của kiểu drift (§7.1 luật b; phần dư §8.4).

    new_value: giá trị ngoài `known_values`; unit: (price/qty)/ppu_part ≥ 5; null_spike: 1 nếu tỉ lệ NULL của
    cột vượt tỉ lệ lô 0 + 0.01, ngược lại 0 (luật mức bảng, không theo dòng).
    """
    col = inc.column
    if inc.drift_type == "new_value":
        known = list(inc.params.get("known_values", []))
        if not known:
            return 0
        marks = ", ".join("?" for _ in known)
        return int(
            con.execute(
                f"SELECT COUNT(*) FROM {relation} WHERE {col} IS NOT NULL AND {col} NOT IN ({marks})",
                known,
            ).fetchall()[0][0]
        )
    if inc.drift_type == "unit":
        _ensure_ppu(con)
        return int(
            con.execute(
                f"SELECT COUNT(*) FROM {relation} t JOIN {PPU_TABLE} p USING (l_partkey) "
                "WHERE t.l_quantity <> 0 AND p.ppu > 0 AND (CAST(t.l_extendedprice AS DOUBLE) / "
                f"CAST(t.l_quantity AS DOUBLE)) / p.ppu >= {UNIT_RATIO}"
            ).fetchall()[0][0]
        )
    if inc.drift_type == "null_spike":
        log = S.log_table("dirty", "lineitem")
        rate0, rate = con.execute(
            f"SELECT (SELECT AVG(CASE WHEN {col} IS NULL THEN 1.0 ELSE 0 END) FROM {log} "
            f"WHERE _batch_id = 0), (SELECT AVG(CASE WHEN {col} IS NULL THEN 1.0 ELSE 0 END) "
            f"FROM {relation})"
        ).fetchall()[0]
        return int(float(rate or 0.0) > float(rate0 or 0.0) + NULL_CLOSE_MARGIN)
    return 0


def residual(con, inc: Incident, relation: str = "v_revert.lineitem") -> int:
    """Phần dư (§7.1, C5): số dòng của một khung nhìn sạch (`v_revert`, `v_drop` hoặc `v_revert_event`) vẫn vi
    phạm luật của kiểu drift. Mỗi chiến lược kiểm trên khung nhìn của chính nó (C13). null_spike không tính (luôn
    `approx` nên luôn `pin`)."""
    if inc.drift_type == "null_spike":
        return 0
    return violations(con, relation, inc)


def record_suspects(con, suspects: pd.DataFrame) -> pa.Table:
    """Ghi sự kiện nghi lỗi của lô vào `suspect_events`; trả lại dạng Arrow mà `apply_batch` nhận."""
    sus = pa.Table.from_pandas(
        suspects, schema=S.arrow_schema(S.SUSPECT_COLS), preserve_index=False
    )
    if sus.num_rows:
        con.register("_reg_sus", sus)
        con.execute("INSERT INTO suspect_events SELECT * FROM _reg_sus")
        con.unregister("_reg_sus")
    return sus


def incident_stats(con, incidents: list[Incident]) -> dict[str, IncidentStats]:
    """Lỗi lan rộng và phần dư của từng khung nhìn sạch, cho mỗi sự cố đang mở (§7.1)."""
    out = {}
    if not incidents:
        return out
    total = con.execute("SELECT COUNT(*) FROM dirty_cur_lineitem").fetchall()[0][0]
    for inc in incidents:
        n = con.execute(
            f"SELECT COUNT(*) FROM dirty_cur_lineitem WHERE {S.sus_col(inc.column)}"
        ).fetchall()[0][0]
        out[inc.incident_id] = IncidentStats(
            # Lỗi lan rộng (§7.1): hơn một nửa số dòng hiện tại nghi lỗi ở cột của sự cố.
            total > 0 and n / total > 0.5,
            int(n),
            *(residual(con, inc, f"{VARIANT_SCHEMA[v]}.lineitem") for v in CLEAN_VARIANTS),
        )
    return out


class BaseDetector:
    """Phần chung: mở/đóng sự cố theo cột, gắn incident_id cho sự kiện nghi lỗi.

    Đóng sự cố (§7.1) xét SAU khi áp lô B lên `dirty_cur_lineitem` (`after_apply`), vì điều kiện "không còn dòng
    nào có _sus_<col>" nói về trạng thái sau lô B.
    """

    def __init__(self) -> None:
        self.open: dict[str, Incident] = {}
        self.closed: list[Incident] = []
        self._signal: set[str] = set()  # cột có tín hiệu nghi lỗi ở lô hiện tại
        self._marked: set[str] = set()  # cột có sự kiện bị đánh dấu ở lô hiện tại
        # Lô từ đó được kiểm lại toàn bộ dữ liệu để đóng sự cố (luật đóng (b), §7.1): lúc đội nguồn báo đã sửa.
        # Benchmark gán bằng lô sửa F (§5.6); None = chỉ đóng khi không còn dòng nghi lỗi (luật (a)).
        self.fix_batch: int | None = None

    def _open(self, B: int, column: str, drift_type: str, certainty: str, params: dict) -> Incident:
        inc = self.open.get(column)
        if inc is None:
            inc = Incident(
                f"{column}@{B}", S.MONITORED_TABLE, column, drift_type, B, None, certainty, params
            )
            self.open[column] = inc
        return inc

    def _suspects(self, rows: list[tuple[int, str]]) -> pd.DataFrame:
        self._marked = {r[1] for r in rows}
        if not rows:
            return empty_suspects()
        return pd.DataFrame(
            {
                "table_name": [S.MONITORED_TABLE] * len(rows),
                "_lsn": pd.Series([int(r[0]) for r in rows], dtype="int64"),
                "column_name": [r[1] for r in rows],
                "incident_id": [self.open[r[1]].incident_id for r in rows],
            }
        )

    def _new_signal(self, B: int, con, col: str) -> bool:
        """Lô B có sự kiện nghi lỗi mới ở `col` không (§7.1).

        Tín hiệu mức lô không kèm dòng (luật bổ sung §7.3) luôn tính. Tín hiệu có dòng chỉ tính khi ít nhất một
        sự kiện bị đánh dấu vẫn là sự kiện mới nhất của khóa ở cuối lô: sự kiện bị một sự kiện sau trong cùng lô
        thay thế (ví dụ bản sửa của đội nguồn ở lô F, §5.6) không còn nằm trong dữ liệu (DECISIONS.md, v2).
        """
        if col not in self._signal:
            return False
        if col not in self._marked:
            return True
        n = con.execute(
            "SELECT COUNT(*) FROM (SELECT max(_lsn) AS m FROM dirty_lineitem_log WHERE _batch_id = ? "
            "GROUP BY l_orderkey, l_linenumber) t JOIN suspect_events s "
            "ON s._lsn = t.m AND s.column_name = ?",
            [B, col],
        ).fetchall()[0][0]
        return n > 0

    def after_apply(self, B: int, con) -> list[Incident]:
        for col, inc in list(self.open.items()):
            if self._new_signal(B, con, col):
                continue
            n = con.execute(
                f"SELECT COUNT(*) FROM dirty_cur_lineitem WHERE {S.sus_col(col)}"
            ).fetchall()[0][0]
            # (a) không còn dòng nghi lỗi; (b) đã qua lô sửa và kiểm lại toàn bộ dữ liệu không còn vi phạm.
            ok = n == 0
            if not ok and self.fix_batch is not None and B >= self.fix_batch:
                ok = violations(con, "dirty_cur_lineitem", inc) == 0
            if ok:
                inc.end_batch = B
                self.closed.append(inc)
                del self.open[col]
        return self.open_incidents()

    def open_incidents(self) -> list[Incident]:
        return [self.open[c] for c in sorted(self.open)]
