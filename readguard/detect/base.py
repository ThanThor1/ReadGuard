"""Sự cố, trạng thái sự cố ở mỗi lô, và phần chung của mọi bộ phát hiện (SPEC §7.1).

Trong `overview.ReadGuard.ingest`, các hàm ở đây chạy theo thứ tự:

    detector.observe     (lớp con, ví dụ detect/checks.py) đánh dấu sự kiện nghi lỗi của lô, mở sự cố
    record_suspects      ghi sự kiện nghi lỗi vào bảng suspect_events
    (áp lô: state/incremental.py)
    detector.after_apply (BaseDetector)                    đóng sự cố khi dữ liệu đã sạch
    incident_stats       mỗi sự cố đang mở: lan rộng chưa, khung nhìn sạch còn dòng sai không

Khái niệm:
- Sự kiện nghi lỗi: một sự kiện CDC mà bộ phát hiện cho là ghi giá trị sai vào một cột giám sát.
- Sự cố: một lần drift trên một cột, mở từ lô đầu tiên có nghi lỗi, đóng khi dữ liệu đã sạch. Mỗi cột tối đa một sự
  cố đang mở.
- Phần dư: số dòng của một khung nhìn sạch vẫn vi phạm luật phát hiện (`detector.violations`), tức là dòng lỗi mà bộ
  phát hiện bỏ sót. Phần dư > 0 thì khung nhìn sạch chưa sạch thật, cổng không được dùng chế độ clean.

Ở đây không có luật phát hiện nào: luật (Q1) do bộ phát hiện mang theo (`detect/checks.py`: luật SQL của khối `checks`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import NamedTuple, Protocol

import pandas as pd
import pyarrow as pa

from readguard import schema as S
from readguard.state.views import CLEAN_VARIANTS, VARIANT_SCHEMA


@dataclass
class Incident:
    """Một sự cố: một lần drift trên một cột giám sát (SPEC §7.1).

    Mục đích: là đơn vị mà cổng lập luận trên đó. Báo cáo bị ảnh hưởng khi nó đọc `(table, column)` của một sự cố
    đang mở; `drift_type` quyết định có những cách hiểu nào (giả thuyết); `certainty` và `params` quyết định khung
    nhìn sạch có dùng được không.
    """

    incident_id: str  # "<cột>@<lô mở>", ví dụ "channel@4"
    table: str  # bảng giám sát (cấu hình `monitor.table`)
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
    n_suspect_cur: int  # số dòng của bảng hiện tại (dirty_cur_<T>) có cờ _sus_<cột>
    residual: int  # số dòng của v_revert vẫn vi phạm luật của kiểu drift
    residual_drop: int  # như trên, trên v_drop
    residual_event: int  # như trên, trên v_revert_event

    def for_view(self, variant: str) -> tuple[bool, int, int]:
        """Rút gọn còn (widespread, n_suspect_cur, phần dư của khung nhìn `variant`): dạng `decide_core` nhận.

        Mục đích: `decide_core` chỉ cần phần dư của khung nhìn mà chế độ clean sẽ dùng (`revert_event` ở sản phẩm;
        benchmark thử cả `revert`, `drop`).
        """
        res = {
            "revert": self.residual,
            "drop": self.residual_drop,
            "revert_event": self.residual_event,
        }
        return (self.widespread, self.n_suspect_cur, res[variant])


# Sự cố không có thống kê (sự cố giả của replay, hoặc thiếu trong log): không lan rộng, không dòng nghi lỗi.
NO_STATS = IncidentStats(False, 0, 0, 0, 0)


class Detector(Protocol):
    """Interface của bộ phát hiện mà `ReadGuard` nhận. Cài đặt: `detect/checks.py::CheckDetector` (sản phẩm: `SqlDetector`,
    `GXDetector`), `bench/oracle.py::OracleDetector` (benchmark). Cả hai kế thừa `BaseDetector` để có `after_apply`."""

    def observe(self, B: int, events: pd.DataFrame, con) -> tuple[list[Incident], pd.DataFrame]:
        """Xem sự kiện của lô B, mở sự cố nếu thấy drift, đánh dấu sự kiện nghi lỗi.

        Trả về danh sách incident đang mở sau lô B, và DataFrame suspect cho các sự kiện của lô B
        (cột: table_name, _lsn, column_name, incident_id)."""
        ...

    def after_apply(self, B: int, con) -> list[Incident]:
        """Sau khi lô B đã áp lên trạng thái: đóng sự cố đã sạch, trả sự cố còn mở."""
        ...


def empty_suspects() -> pd.DataFrame:
    """DataFrame nghi lỗi rỗng, đúng cột và kiểu (lô không có sự kiện nào bị đánh dấu)."""
    return pd.DataFrame(
        {c: pd.Series(dtype="int64" if c == "_lsn" else "object") for c, _ in S.SUSPECT_COLS}
    )


def baseline(con, column: str) -> dict:
    """Tham số "dữ liệu bình thường" của một cột giám sát, học từ lô 0 (§7.2), theo luật của cột:
    new_value → `known_values` (tập giá trị ở lô 0); null_spike → `p05`, `p95`; unit → không có gì.

    Mục đích: lô 0 là mốc coi là sạch. `known_values` cho luật new_value (giá trị ngoài tập này là lạ) và cho giả
    thuyết `as:<v>`; p05, p95 là hai cách hiểu cho giá trị NULL của null_spike.
    """
    rule = S.monitor(column).rule
    log = S.log_table("dirty", S.MONITORED_TABLE)
    if rule == "new_value":
        rows = con.execute(
            f"SELECT DISTINCT {column} FROM {log} WHERE _batch_id = 0 ORDER BY 1"
        ).fetchall()
        return {"known_values": [r[0] for r in rows]}
    if rule == "null_spike":
        p05, p95 = con.execute(
            f"SELECT quantile_disc({column}, 0.05), quantile_disc({column}, 0.95) FROM {log} "
            "WHERE _batch_id = 0"
        ).fetchall()[0]
        return {"p05": float(p05), "p95": float(p95)}
    return {}


def residual(con, inc: Incident, relation: str, detector) -> int:
    """Phần dư (§7.1, C5): số dòng của một khung nhìn sạch (`v_revert`, `v_drop` hoặc `v_revert_event`) vẫn vi
    phạm luật phát hiện, kiểm bằng `detector.violations`. Mỗi chiến lược kiểm trên khung nhìn của chính nó (C13).
    null_spike không tính (luôn `approx` nên luôn `pin`)."""
    if inc.drift_type == "null_spike":
        return 0
    return detector.violations(con, relation, inc)


def record_suspects(con, suspects: pd.DataFrame) -> pa.Table:
    """Ghi sự kiện nghi lỗi của lô vào `suspect_events`; trả lại dạng Arrow mà `apply_batch` nhận.

    Mục đích: `suspect_events` là nguồn sự thật về "sự kiện nào nghi lỗi"; khung nhìn sạch tính lại từ log (SQL tham
    chiếu, Trino) đọc bảng này, còn cài đặt tăng dần nhận trực tiếp bảng Arrow trả về.
    Trong luồng: `ReadGuard.ingest`, ngay sau `detector.observe`, trước khi áp lô.
    """
    sus = pa.Table.from_pandas(
        suspects, schema=S.arrow_schema(S.SUSPECT_COLS), preserve_index=False
    )
    if sus.num_rows:
        con.register("_reg_sus", sus)
        con.execute("INSERT INTO suspect_events SELECT * FROM _reg_sus")
        con.unregister("_reg_sus")
    return sus


def incident_stats(con, incidents: list[Incident], detector) -> dict[str, IncidentStats]:
    """Trạng thái cuối lô của mỗi sự cố đang mở: lan rộng chưa, bao nhiêu dòng nghi lỗi, phần dư của từng khung
    nhìn sạch (§7.1).

    Mục đích: cho bước 2 quyết định clean hay pin. Khung nhìn sạch chỉ đáng tin khi lỗi không lan rộng (hơn nửa
    bảng nghi lỗi thì "hoàn tác" gần như là dữ liệu cũ) và phần dư bằng 0 (không còn dòng sai bộ phát hiện bỏ sót).
    Trong luồng: cuối `ReadGuard.ingest`, sau khi áp lô và đóng sự cố. `detector`: phần dư kiểm bằng luật của bộ
    phát hiện đó (`violations`).
    """
    out = {}
    if not incidents:
        return out
    T = S.MONITORED_TABLE
    cur = S.cur_table("dirty", T)
    total = con.execute(f"SELECT COUNT(*) FROM {cur}").fetchall()[0][0]
    for inc in incidents:
        n = con.execute(f"SELECT COUNT(*) FROM {cur} WHERE {S.sus_col(inc.column)}").fetchall()[0][
            0
        ]
        out[inc.incident_id] = IncidentStats(
            # Lỗi lan rộng (§7.1): hơn một nửa số dòng hiện tại nghi lỗi ở cột của sự cố.
            total > 0 and n / total > 0.5,
            int(n),
            *(residual(con, inc, f"{VARIANT_SCHEMA[v]}.{T}", detector) for v in CLEAN_VARIANTS),
        )
    return out


class BaseDetector:
    """Phần chung của mọi bộ phát hiện: mở/đóng sự cố theo cột, gắn incident_id cho sự kiện nghi lỗi.

    Lớp con chỉ cần viết `observe`: xem sự kiện, gọi `_open` khi thấy drift, thêm cột vào `_signal` khi lô có tín hiệu,
    và trả `_suspects(...)`. Việc đóng sự cố (`after_apply`) dùng chung.

    Đóng sự cố (§7.1) xét SAU khi áp lô B lên bảng hiện tại `dirty_cur_<T>` (`after_apply`), vì điều kiện "không còn dòng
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
        """Mở sự cố trên `column` ở lô B, hoặc trả sự cố đang mở trên cột đó (mỗi cột tối đa một sự cố)."""
        inc = self.open.get(column)
        if inc is None:
            inc = Incident(
                f"{column}@{B}", S.MONITORED_TABLE, column, drift_type, B, None, certainty, params
            )
            self.open[column] = inc
        return inc

    def _suspects(self, rows: list[tuple[int, str]]) -> pd.DataFrame:
        """Danh sách (_lsn, cột) nghi lỗi → DataFrame suspect, gắn incident_id của sự cố đang mở trên cột đó. Ghi
        nhớ cột nào có sự kiện bị đánh dấu ở lô này (`_marked`), để `_new_signal` dùng."""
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
        T = S.MONITORED_TABLE
        n = con.execute(
            f"SELECT COUNT(*) FROM (SELECT max(_lsn) AS m FROM {S.log_table('dirty', T)} "
            f"WHERE _batch_id = ? GROUP BY {', '.join(S.KEYS[T])}) t JOIN suspect_events s "
            "ON s._lsn = t.m AND s.column_name = ?",
            [B, col],
        ).fetchall()[0][0]
        return n > 0

    def after_apply(self, B: int, con) -> list[Incident]:
        """Đóng các sự cố đã sạch ở cuối lô B; trả sự cố còn mở (§7.1, v2 C1b).

        Mục đích: sự cố phải đóng khi lỗi đã hết, nếu không báo cáo bị cách ly mãi. Một sự cố đóng khi lô B không có
        nghi lỗi mới ở cột đó, VÀ một trong hai:
        (a) `dirty_cur_<T>` không còn dòng nào mang cờ nghi lỗi ở cột đó;
        (b) đã tới lô kiểm lại (`fix_batch`) và luật của kiểu drift không còn thấy dòng vi phạm trên toàn bộ dữ liệu.
        Luật (b) cần vì dòng bị đánh dấu nhầm không bao giờ được nguồn "sửa", nên (a) có thể không bao giờ xảy ra.
        Trong luồng: `ReadGuard.ingest`, sau khi áp lô.
        """
        cur = S.cur_table("dirty", S.MONITORED_TABLE)
        for col, inc in list(self.open.items()):
            if self._new_signal(B, con, col):
                continue
            n = con.execute(f"SELECT COUNT(*) FROM {cur} WHERE {S.sus_col(col)}").fetchall()[0][0]
            # (a) không còn dòng nghi lỗi; (b) đã qua lô sửa và kiểm lại toàn bộ dữ liệu không còn vi phạm.
            ok = n == 0
            if not ok and self.fix_batch is not None and B >= self.fix_batch:
                ok = self.violations(con, cur, inc) == 0
            if ok:
                inc.end_batch = B
                self.closed.append(inc)
                del self.open[col]
        return self.open_incidents()

    def violations(self, con, relation: str, inc: Incident) -> int:
        """Số dòng của `relation` vi phạm luật của sự cố (đóng sự cố, phần dư). Luật thuộc về bộ phát hiện (Q1), nên
        lớp con phải tự cài; ReadGuard không có luật dựng sẵn."""
        raise NotImplementedError(
            f"{type(self).__name__} cần cài `violations` (luật kiểm lại dữ liệu)"
        )

    def open_incidents(self) -> list[Incident]:
        """Sự cố đang mở, theo thứ tự tên cột (để kết quả tất định)."""
        return [self.open[c] for c in sorted(self.open)]
