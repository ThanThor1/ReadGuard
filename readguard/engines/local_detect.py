"""Bộ phát hiện chạy bên trong dịch vụ trên Trino (SPEC §20.3): `TrinoGate(..., detector=SqlDetector())`.

Khi đó hệ thống bên ngoài chỉ cần nạp nhật ký CDC (`dirty_<bảng>_log`, gắn tag `b<B>` mỗi lô) và các bảng tĩnh;
ReadGuard tự phát hiện drift và tự ghi hai bảng `suspect_events`, `incidents` vào Iceberg (đúng định dạng mà chế độ
bộ phát hiện bên ngoài đọc vào), nên các bước sau của `TrinoGate` không đổi.

Mỗi lô, trên file DuckDB cục bộ của cổng (`ServeState`), làm đúng bước 1 của `overview.ReadGuard.ingest`:

    chép sự kiện của lô vào nhật ký cục bộ → detector.observe → record_suspects → apply_batch
    → detector.after_apply → incident_stats → ghi suspect_events, incidents lên Iceberg → lưu bộ phát hiện

Bộ phát hiện (sự cố đang mở, mốc lô 0, bộ đếm) được lưu lại sau mỗi lô (pickle trong file cục bộ), nên dừng rồi chạy
lại dịch vụ thì làm tiếp đúng như chưa dừng.
"""

from __future__ import annotations

import json
import pickle

import pyarrow as pa

from readguard import schema as S
from readguard.detect.base import incident_stats, record_suspects
from readguard.state.incremental import apply_batch, init_state
from readguard.state.views import create_static_views


class LocalDetection:
    """Phần "nhận lô" của cổng khi bộ phát hiện chạy trong dịch vụ. `con`: kết nối của `ServeState`."""

    def __init__(self, con, detector) -> None:
        self.con = con
        con.execute("CREATE TABLE IF NOT EXISTS detector_state (batch INTEGER, blob BLOB)")
        row = con.execute("SELECT blob FROM detector_state ORDER BY batch DESC LIMIT 1").fetchall()
        # Chạy tiếp sau khi khởi động lại: bộ phát hiện như ở cuối lô đã xử lý cuối cùng.
        self.detector = pickle.loads(row[0][0]) if row else detector

    def ingest(self, cat, b: int, ev: dict[str, pa.Table]) -> pa.Table:
        """Nhận lô b: phát hiện, áp lô lên trạng thái cục bộ, ghi đầu ra của bộ phát hiện lên Iceberg. Trả bảng
        sự kiện nghi lỗi của lô (cột `S.SUSPECT_COLS`)."""
        from readguard.engines.trino import INC_COLS, SUS_COLS, ns, table, tag

        con = self.con
        if b == 0:
            for t in S.STATIC_TABLES:
                a = cat.load_table(f"{ns()}.{t}").scan().to_arrow()
                con.register("_st", a)
                con.execute(f"CREATE OR REPLACE TABLE main.{t} AS SELECT * FROM _st")
                con.unregister("_st")
            for t in S.LOGGED_TABLES:
                con.execute(f"DROP TABLE IF EXISTS {S.log_table('dirty', t)}")
                con.execute(S.ddl(S.log_table("dirty", t), S.log_cols(t)))
        for t, a in ev.items():
            con.register("_cg_new_events", a)  # tên riêng: `_ev` là bảng tạm của bước áp lô
            con.execute(f"INSERT INTO {S.log_table('dirty', t)} SELECT * FROM _cg_new_events")
            con.unregister("_cg_new_events")
        T = S.MONITORED_TABLE
        if b == 0:
            init_state(
                con, {t: f"(SELECT * FROM {S.log_table('dirty', t)})" for t in S.LOGGED_TABLES}
            )
            create_static_views(con)
            _, suspects = self.detector.observe(0, ev[T].slice(0, 0).to_pandas(), con)
            sus = record_suspects(con, suspects)
            incidents, stats = [], {}
        else:
            _, suspects = self.detector.observe(b, ev[T].to_pandas(), con)
            sus = record_suspects(con, suspects)
            apply_batch(con, "dirty", b, ev, sus)
            incidents = self.detector.after_apply(b, con)
            stats = incident_stats(con, incidents, self.detector)

        rows = [
            {
                "batch": b,
                "incident_id": i.incident_id,
                "column_name": i.column,
                "drift_type": i.drift_type,
                "start_batch": i.start_batch,
                "certainty": i.certainty,
                "params_json": json.dumps(i.params, ensure_ascii=False, sort_keys=True),
                "widespread": stats[i.incident_id].widespread,
                "n_suspect_cur": stats[i.incident_id].n_suspect_cur,
                "residual": stats[i.incident_id].residual,
                "residual_drop": stats[i.incident_id].residual_drop,
                "residual_event": stats[i.incident_id].residual_event,
            }
            for i in incidents
        ]
        out = {
            "incidents": pa.Table.from_pylist(rows, schema=S.arrow_schema(INC_COLS)),
            "suspect_events": sus.append_column(
                "_batch_id", pa.array([b] * sus.num_rows, pa.int32())
            ),
        }
        for name, cols in (("suspect_events", SUS_COLS), ("incidents", INC_COLS)):
            tbl = table(cat, name, S.arrow_schema(cols))
            if out[name].num_rows:
                tbl.append(out[name].select([c for c, _ in cols]).cast(S.arrow_schema(cols)))
            tag(
                cat.load_table(tbl.name()), b
            )  # bảng chưa có dòng nào thì chưa có snapshot để gắn tag
        con.execute("INSERT INTO detector_state VALUES (?, ?)", [b, pickle.dumps(self.detector)])
        con.execute("DELETE FROM detector_state WHERE batch < ?", [b])
        return sus
