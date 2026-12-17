"""`incident_actions` trên Iceberg (SPEC §19.5): nơi lưu thao tác của dịch vụ trên Trino, lệnh CLI và trang web.

Cùng cột và cùng hàm đọc/ghi với `readguard/ops/actions.py::DuckActions`. Nhiều tiến trình cùng ghi thêm được: commit của
Iceberg kiểm snapshot hiện tại, tiến trình ghi sau bị từ chối (`CommitFailedException`) thì đọc lại và thử lại.
"""

from __future__ import annotations

import json
from collections.abc import Callable

from readguard.ops import settings as ST
from readguard.ops.actions import (
    ACTION_COLS,
    ACTION_SCHEMA,
    Action,
    Conflict,
    from_records,
    to_arrow,
)
from readguard.ops.actions import with_retry as _retry

TABLE = "incident_actions"
# PyIceberg tự thử lại một lần append bị xung đột mà không đọc lại bảng: hai người bấm cùng lúc sẽ ra hai bản ghi. Tắt
# nó đi để xung đột về tới `append_planned`, nơi đọc lại và quyết định lại (DECISIONS.md, M12).
NO_RETRY = {"commit.retry.num-retries": "0"}


class IcebergActions:
    """`<namespace>.incident_actions` (namespace: biến môi trường CG_NAMESPACE, như mọi bảng của `TrinoGate`).

    Lớp con đổi `TABLE`, `COLS`, `SCHEMA`, `decode`, `encode` để lưu một nhật ký chỉ-ghi-thêm khác (`IcebergSettings`)."""

    TABLE = TABLE
    COLS = ACTION_COLS
    SCHEMA = ACTION_SCHEMA
    decode = staticmethod(from_records)
    encode = staticmethod(to_arrow)

    def __init__(self, cat=None) -> None:
        from readguard.engines.trino import iceberg_catalog, ns

        self.cat = cat or iceberg_catalog()
        self.ident = f"{ns()}.{self.TABLE}"

    def read(self) -> list[Action]:
        """Mọi dòng; bảng chưa có thì rỗng (không tạo bảng khi chỉ đọc)."""
        if not self.cat.table_exists(self.ident):
            return []
        a = self.cat.load_table(self.ident).scan().to_arrow()
        return self.decode(a.select([c for c, _ in self.COLS if c in a.column_names]).to_pylist())

    def _table(self):
        from pyiceberg.exceptions import ServerError, TableAlreadyExistsError

        if not self.cat.table_exists(self.ident):
            try:
                return self.cat.create_table(self.ident, schema=self.SCHEMA, properties=NO_RETRY)
            except TableAlreadyExistsError:  # tiến trình khác vừa tạo
                pass
            except ServerError as e:  # catalog lỗi khi nhiều tiến trình cùng tạo: thử lại
                raise Conflict(str(e)) from e
        tbl = self.cat.load_table(self.ident)
        if any(c not in tbl.schema().column_names for c, _ in self.COLS):
            with tbl.update_schema() as up:  # bảng tạo bằng phiên bản cũ: thêm cột mới
                up.union_by_name(self.SCHEMA)
            tbl = self.cat.load_table(self.ident)
        if any(tbl.properties.get(k) != v for k, v in NO_RETRY.items()):
            with tbl.transaction() as tx:
                tx.set_properties(NO_RETRY)
            tbl = self.cat.load_table(self.ident)
        return tbl

    def append_planned(self, plan: Callable[[list[Action]], list[Action]]) -> None:
        """Đọc, để `plan` chọn dòng ghi thêm, rồi ghi. Xung đột commit thì làm lại từ đầu (đọc lại, plan lại).

        Lỗi phía catalog khi commit (`ServerError`) cũng làm lại: nếu lần trước thật ra đã ghi được, bước đọc lại thấy
        dòng đó và `plan` không ghi thêm (idempotent), nên không bao giờ ra hai bản ghi."""
        from pyiceberg.exceptions import CommitFailedException, ServerError

        def go():
            tbl = self._table()
            snap = tbl.current_snapshot()
            rows = self.decode(tbl.scan().to_arrow().to_pylist()) if snap is not None else []
            new = plan(rows)
            if not new:
                return
            try:
                tbl.append(self.encode(new))
            except (CommitFailedException, ServerError) as e:
                raise Conflict(str(e)) from e

        _retry(go)


class IcebergSettings(IcebergActions):
    """`<namespace>.report_settings`: cài đặt của chủ báo cáo (`readguard/ops/settings.py`)."""

    TABLE = ST.SETTINGS_TABLE
    COLS = ST.SETTING_COLS
    SCHEMA = ST.SETTING_SCHEMA
    decode = staticmethod(ST.from_records)
    encode = staticmethod(ST.to_arrow)


def drop(cat=None) -> None:
    """Xóa bảng thao tác của namespace hiện tại (demo, test bắt đầu lại từ đầu)."""
    from readguard.engines.trino import iceberg_catalog, ns

    cat = cat or iceberg_catalog()
    if cat.table_exists(f"{ns()}.{TABLE}"):
        cat.drop_table(f"{ns()}.{TABLE}")


def shown_values(incident_id: str, cat=None) -> list[str] | None:
    """Giá trị lạ của sự cố ở lô mới nhất mà cổng đã ghi (`gate_incidents`), tức đúng những gì trang theo dõi đang
    hiện. Lệnh CLI dùng để ghi kèm khi xác nhận. None nếu không thấy sự cố hoặc chưa có bảng."""
    from pyiceberg.expressions import EqualTo

    from readguard.engines.trino import iceberg_catalog, ns

    cat = cat or iceberg_catalog()
    ident = f"{ns()}.gate_incidents"
    if not cat.table_exists(ident):
        return None
    rows = cat.load_table(ident).scan(row_filter=EqualTo("incident_id", incident_id)).to_arrow()
    if not rows.num_rows:
        return None
    last = max(rows.column("batch").to_pylist())
    vals = [
        v
        for b, v in zip(
            rows.column("batch").to_pylist(), rows.column("values_json").to_pylist(), strict=True
        )
        if b == last
    ]
    return json.loads(vals[0]) if vals and vals[0] else []
