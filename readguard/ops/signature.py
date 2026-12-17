"""Chữ ký lỗi (SPEC §19.3): thứ mà "Xác nhận không phải lỗi" thật sự xác nhận.

Chữ ký = (bảng, cột, kiểu lỗi) cộng tập giá trị lạ nếu là lỗi giá trị lạ. Cổng bỏ qua theo chữ ký, không theo mã sự
cố: bộ phát hiện đóng rồi mở lại sự cố trên cùng cột (mã mới) thì vẫn khớp; còn một giá trị lạ khác ('Y' sau khi đã
xác nhận 'X') thì không khớp, được xử lý như lỗi mới.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from readguard import schema as S
from readguard.detect.base import Incident

DRIFT_TEXT = {"new_value": "giá trị lạ", "unit": "đổi đơn vị", "null_spike": "ô trống tăng"}


@dataclass(frozen=True)
class Signature:
    table: str
    column: str
    drift_type: str
    values: tuple[str, ...] = ()  # chỉ kiểu new_value: các giá trị lạ được coi là hợp lệ

    def matches(self, inc: Incident) -> bool:
        """Sự cố của bộ phát hiện có cùng (bảng, cột, kiểu lỗi) không. Giá trị xét riêng (`new_values`)."""
        return (inc.table, inc.column, inc.drift_type) == (
            self.table,
            self.column,
            self.drift_type,
        )

    def text(self) -> str:
        """Mô tả ngắn, ví dụ `sales.channel, giá trị lạ 'kiosk'`."""
        vals = ", ".join(f"'{v}'" for v in self.values)
        kind = DRIFT_TEXT.get(self.drift_type, self.drift_type)
        return f"{self.table}.{self.column}, {kind}" + (f" {vals}" if vals else "")

    def to_json(self) -> str:
        return json.dumps(
            {
                "table": self.table,
                "column": self.column,
                "drift_type": self.drift_type,
                "values": list(self.values),
            },
            ensure_ascii=False,
            sort_keys=True,
        )

    @staticmethod
    def from_json(s: str) -> Signature:
        d = json.loads(s)
        return Signature(d["table"], d["column"], d["drift_type"], tuple(d.get("values") or ()))


def flagged_values(con, inc: Incident) -> list[str]:
    """Giá trị lạ đang có trong dữ liệu hiện tại ở cột của sự cố: giá trị của các dòng mang cờ nghi lỗi, ngoài tập
    giá trị đã biết của sự cố. Đọc trạng thái của cổng (`dirty_cur_<T>`), có ở cả hai đường DuckDB và Trino."""
    known = set(inc.params.get("known_values", []))
    rows = con.execute(
        f"SELECT DISTINCT CAST({inc.column} AS VARCHAR) FROM {S.cur_table('dirty', inc.table)} "
        f"WHERE {S.sus_col(inc.column)} AND {inc.column} IS NOT NULL ORDER BY 1"
    ).fetchall()
    return [r[0] for r in rows if r[0] not in known]


def signature_of(con, inc: Incident) -> Signature:
    """Chữ ký lỗi của một sự cố theo trạng thái hiện tại: giá trị lạ là những giá trị đang mang cờ nghi lỗi (đúng
    những gì người vận hành thấy trên trang theo dõi lúc bấm)."""
    vals = tuple(flagged_values(con, inc)) if inc.drift_type == "new_value" else ()
    return Signature(inc.table, inc.column, inc.drift_type, vals)
