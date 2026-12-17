"""Lớp chạy luật bằng Great Expectations (GX Core 1.x): `detector: gx` (SPEC §7.5).

Đây chỉ là phần Q1 dính tới GX: chạy một câu SQL của khối `checks` bằng `UnexpectedRowsExpectation` (câu SQL trả về
dòng nào thì dòng đó vi phạm) và trả (số dòng vi phạm, các dòng vi phạm). Chuyển kết quả thành sự cố, độ chắc chắn,
hệ số k là việc của ReadGuard, nằm trong `readguard/detect/checks.py::CheckDetector`, dùng chung với lớp chạy luật SQL
thuần (`SqlRunner`, `detector: sql`): đổi công cụ kiểm tra không đổi quyết định.

GX trả tối đa 200 dòng mẫu của một luật thất bại (`MAX_RESULT_RECORDS`), nhưng luôn đếm đủ số dòng vi phạm. Khi số
đếm lớn hơn số mẫu, danh sách đầy đủ lấy bằng đúng câu SQL đó trên DuckDB (cùng luật, chỉ khác chỗ lấy kết quả).

Quy ước của GX khi thay `{batch}`: câu không có JOIN thì GX tự đặt bí danh cho `{batch}`, nên không được đặt thêm; có
JOIN thì người viết luật phải đặt.

GX nối vào chính kết nối DuckDB của bộ phát hiện qua SQLAlchemy (`duckdb-engine`). Thư viện là phụ thuộc tùy chọn
(`pip install 'readguard[gx]'`): chỉ nhập khi tạo `GXRunner`.
"""

from __future__ import annotations

from readguard.detect.checks import CheckDetector, batch_sql

GX_MISSING = "Bộ phát hiện gx cần thư viện Great Expectations: cần cài readguard[gx] (pip install 'readguard[gx]')."


def _gx():
    try:
        import great_expectations as gx
        import great_expectations.expectations as gxe
        import sqlalchemy  # noqa: F401
        from duckdb_engine import ConnectionWrapper  # noqa: F401
    except ModuleNotFoundError as e:
        if (e.name or "").split(".")[0] not in (
            "great_expectations",
            "sqlalchemy",
            "duckdb_engine",
        ):
            raise  # thiếu một phụ thuộc khác: để nguyên lỗi gốc
        raise ModuleNotFoundError(GX_MISSING, name=e.name) from e
    return gx, gxe


def _wrapper(con):
    """Kết nối SQLAlchemy dùng chung DuckDB của bộ phát hiện.

    GX đọc kết quả sau khi đã trả kết nối về pool; con trỏ của `duckdb-engine` mất kết quả lúc đó. Con trỏ ở đây đọc
    hết kết quả ngay khi chạy câu lệnh. `close` không đóng DuckDB: kết nối thuộc về người gọi.
    """
    from duckdb_engine import ConnectionWrapper

    class _Cursor:
        def __init__(self, raw, conn) -> None:
            self._raw, self.connection = raw, conn
            self._rows: list = []
            self.description = None
            self.rowcount = -1

        def execute(self, statement, parameters=None, context=None) -> None:
            if parameters is None:
                self._raw.execute(statement)
            else:
                self._raw.execute(statement, parameters)
            self.description = self._raw.description
            self._rows = self._raw.fetchall() if self.description else []

        def fetchone(self):
            return self._rows.pop(0) if self._rows else None

        def fetchmany(self, size=None):
            n = size or 1
            out, self._rows = self._rows[:n], self._rows[n:]
            return out

        def fetchall(self):
            out, self._rows = self._rows, []
            return out

        def close(self) -> None:
            pass

    class _Conn(ConnectionWrapper):
        def __init__(self, raw) -> None:
            super().__init__(raw)
            self._raw = raw

        def cursor(self):
            return _Cursor(self._raw, self)

        def close(self) -> None:
            pass

    return _Conn(con.cursor())


class GXRunner:
    """Chạy luật bằng `UnexpectedRowsExpectation`. Đối tượng GX (context, data source) không pickle được nên không nằm
    trong trạng thái lưu (`LocalDetection` lưu bộ phát hiện bằng pickle sau mỗi lô); tạo lại khi cần."""

    name = "gx"

    def __init__(self) -> None:
        self._gx, self._gxe = _gx()  # báo lỗi rõ ngay khi tạo nếu chưa cài GX
        self._ds = None  # (id kết nối, data source GX, {quan hệ: batch definition})

    def __getstate__(self) -> dict:
        return {}

    def __setstate__(self, st: dict) -> None:
        self.__init__()

    def _batch(self, con, relation: str):
        """Batch definition của GX cho quan hệ `relation` (bảng hoặc khung nhìn trên DuckDB của bộ phát hiện)."""
        if self._ds is None or self._ds[0] != id(con):
            from great_expectations.data_context.types.base import ProgressBarsConfig

            ctx = self._gx.get_context(mode="ephemeral")
            ctx.variables.progress_bars = ProgressBarsConfig(
                globally=False, metric_calculations=False
            )
            ds = ctx.data_sources.add_sql(
                "readguard",
                connection_string="duckdb:///:memory:",
                kwargs={"creator": lambda: _wrapper(con)},
            )
            self._ds = (id(con), ds, {})
        _, ds, bds = self._ds
        if relation not in bds:
            asset = ds.add_query_asset(f"q{len(bds)}", query=f"SELECT * FROM {relation}")
            bds[relation] = asset.add_batch_definition_whole_table("all")
        return bds[relation]

    def run(self, con, relation: str, query: str, rows: bool) -> tuple[int, list[dict]]:
        """Chạy `query` bằng `UnexpectedRowsExpectation` trên `relation` (hợp đồng: `checks.CheckRunner`)."""
        exp = self._gxe.UnexpectedRowsExpectation(
            unexpected_rows_query=query, description="readguard"
        )
        res = self._batch(con, relation).get_batch().validate(exp, result_format="COMPLETE")
        info = res.exception_info or {}
        errs = [info] if info.get("raised_exception") else []
        errs += [v for v in info.values() if isinstance(v, dict) and v.get("raised_exception")]
        if errs:
            msg = str(errs[0].get("exception_message", ""))[:800]
            raise RuntimeError(f"Luật GX lỗi khi chạy trên {relation}:\n{query}\n{msg}")
        n = int(res.result["observed_value"])
        if not rows or n == 0:
            return n, []
        got = res.result["details"]["unexpected_rows"]
        if len(got) < n:
            got = con.execute(batch_sql(query, relation)).fetch_df().to_dict("records")
        return n, got


class GXDetector(CheckDetector):
    """Luật của khối `checks` chạy bằng Great Expectations (`detector: gx`); quyết định ở `CheckDetector`."""

    def __init__(self) -> None:
        super().__init__(GXRunner())
