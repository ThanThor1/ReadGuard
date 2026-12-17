"""ReadGuard trên Trino + Iceberg (SPEC §14): cùng hai bước của `overview.ReadGuard`, dữ liệu nằm trong Iceberg.

Đầu vào, trong một namespace Iceberg, mỗi lô một snapshot gắn tag `b<B>` (do hệ thống nạp dữ liệu ghi):
`dirty_<bảng>_log` (nhật ký CDC của từng bảng nguồn), `suspect_events` (thêm cột `_batch_id`), `incidents` (sự cố
đang mở ở mỗi lô kèm lan rộng, phần dư: đầu ra của bộ phát hiện) và các bảng tĩnh.

Mỗi lô B, `TrinoGate.serve_batch`:
1. cập nhật tăng dần khung nhìn hoàn tác theo sự kiện (`state/incremental.py`) trong một file DuckDB cục bộ, rồi ghi
   đè bảng Iceberg `revert_event_<T>`, gắn tag `b<B>`. Không dùng SQL đệ quy;
2. tạo view `v_full`, `v_revert_event`, `v_hyp_*` từ SQL tham chiếu (`state/reference.py`, dialect Trino) ở lô B;
3. chạy báo cáo: `full` cho mọi báo cáo; khung nhìn sạch và giả thuyết cho báo cáo đọc cột của sự cố đang mở;
4. quyết định bằng `gate/decide.py::decide_core` (tau = `threshold` của báo cáo, chế độ clean dùng `revert_event`);
5. ghi `report_results(report_id, batch, mode, read_batch, result_json, value, range_min, range_max, max_dev, label,
   tau, incident_ids, n_suspect, residual, accepted_incidents, reason)`: sáu cột sau thêm từ M12 để trang theo dõi
   hiện lý do mà không tính lại.

Có nơi lưu thao tác (`actions`, SPEC §19): đầu lô áp dụng thao tác đang chờ, và lớp ghi đè `readguard/ops/override.py` đặt
giữa sự cố đọc từ Iceberg và `decide_core`. Không có thao tác thì quyết định giống hệt.

Kết nối qua biến môi trường: CG_TRINO_HOST, CG_TRINO_PORT, CG_TRINO_USER, CG_TRINO_PASSWORD, CG_TRINO_SCHEME,
CG_ICEBERG_REST, CG_S3_ENDPOINT, CG_S3_KEY, CG_S3_SECRET, CG_S3_REGION;
CG_NAMESPACE là namespace (mặc định `cg`; tên cũ CG_M7_NS vẫn nhận).
"""

from __future__ import annotations

import json
import os
import time
import warnings
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import duckdb
import pyarrow as pa
import sqlglot

from readguard import schema as S
from readguard.detect.base import Incident, IncidentStats
from readguard.engines.local_detect import LocalDetection
from readguard.gate import deviation as dv
from readguard.gate.decide import Decision, decide_core
from readguard.gate.hypotheses import default_hypotheses
from readguard.gate.lineage import columns_read
from readguard.gate.policy import clean_view
from readguard.ops.override import LABEL_BATCHES, GateView, Overrides, accepted_ids, ids_json
from readguard.reports.registry import Report
from readguard.state import reference as R
from readguard.state.incremental import apply_batch, init_state
from readguard.state.views import CLEAN_VARIANTS, VARIANT_SCHEMA, hyp_variant, schema_of

CATALOG = "iceberg"
SUS_COLS = [*S.SUSPECT_COLS, ("_batch_id", "INTEGER")]
INC_COLS = [
    ("batch", "INTEGER"),
    ("incident_id", "VARCHAR"),
    ("column_name", "VARCHAR"),
    ("drift_type", "VARCHAR"),
    ("start_batch", "INTEGER"),
    ("certainty", "VARCHAR"),
    ("params_json", "VARCHAR"),
    ("widespread", "BOOLEAN"),
    ("n_suspect_cur", "BIGINT"),
    ("residual", "BIGINT"),
    ("residual_drop", "BIGINT"),
    ("residual_event", "BIGINT"),
]
RESULT_SCHEMA = pa.schema(
    [
        ("report_id", pa.string()),
        ("batch", pa.int32()),
        ("mode", pa.string()),
        ("read_batch", pa.int32()),
        ("result_json", pa.string()),
        ("value", pa.float64()),
        ("range_min", pa.float64()),
        ("range_max", pa.float64()),
        ("max_dev", pa.float64()),
        ("label", pa.string()),
        # Từ M12 (SPEC §19.5): lý do của quyết định, để trang theo dõi không phải tính lại.
        ("tau", pa.float64()),  # ngưỡng của báo cáo
        ("incident_ids", pa.string()),  # JSON: sự cố làm báo cáo bị ảnh hưởng (rỗng: chế độ full)
        ("n_suspect", pa.int64()),  # tổng số dòng nghi lỗi của các sự cố đó (NULL nếu không có)
        ("residual", pa.int64()),  # tổng phần dư của khung nhìn revert_event (NULL nếu không có)
        # JSON: thao tác xác nhận làm cổng bỏ qua sự cố báo cáo đọc
        ("accepted_incidents", pa.string()),
        # Lý do đọc được bằng máy, ví dụ no_alternative_hypothesis; "" khi đi lối mặc định (chốt khóa luận)
        ("reason", pa.string()),
    ]
)
# Sự cố mà cổng dùng ở mỗi lô sau lớp ghi đè (chỉ ghi khi có nơi lưu thao tác: dịch vụ M12), cho trang theo dõi.
GATE_INC_SCHEMA = pa.schema(
    [
        ("batch", pa.int32()),
        ("incident_id", pa.string()),  # mã của bộ phát hiện, hoặc mã dẫn xuất `<mã>#<lô>`
        ("base_id", pa.string()),  # mã của bộ phát hiện
        ("table_name", pa.string()),  # bảng giám sát
        ("column_name", pa.string()),
        ("drift_type", pa.string()),
        ("certainty", pa.string()),
        ("start_batch", pa.int32()),
        ("status", pa.string()),  # open | accepted
        ("values_json", pa.string()),  # JSON: giá trị lạ đang mang cờ nghi lỗi (kiểu new_value)
        ("n_suspect_cur", pa.int64()),
        ("residual_event", pa.int64()),
        ("n_suspect_batch", pa.int64()),  # số sự kiện nghi lỗi của riêng lô này ở cột đó
        # Trong số đó, bao nhiêu mang giá trị khớp chữ ký đã xác nhận (chỉ kiểu new_value đã xác nhận; NULL nếu không
        # áp dụng). Phần còn lại là nghi lỗi khác, vào luật cảnh báo của trang theo dõi.
        ("n_match_batch", pa.int64()),
        (
            "accepted_by",
            pa.string(),
        ),  # JSON: mã sự cố của các lần xác nhận làm cổng bỏ qua sự cố này
    ]
)


def revert_event_table() -> str:
    """Bảng Iceberg chứa dòng phát lại (khung nhìn hoàn tác theo sự kiện) của bảng giám sát, ví dụ
    `revert_event_orders`."""
    return f"revert_event_{S.MONITORED_TABLE}"


def output_tables(local_detector: bool = False) -> list[str]:
    """Bảng Iceberg mà cổng ghi (xóa khi chạy lại từ lô 0). Bộ phát hiện chạy trong cổng thì cổng ghi cả
    `suspect_events`, `incidents`."""
    own = ["suspect_events", "incidents"] if local_detector else []
    return [revert_event_table(), "report_results", "gate_incidents", *own]


WORKERS = int(os.environ.get("CG_TRINO_WORKERS", "4"))


# ---- kết nối ----------------------------------------------------------------------------------------------------
def ns() -> str:
    """Namespace Iceberg đang dùng: biến môi trường CG_NAMESPACE (tên cũ CG_M7_NS vẫn nhận), mặc định `cg`."""
    return os.environ.get("CG_NAMESPACE") or os.environ.get("CG_M7_NS", "cg")


def prefix() -> str:
    """Tiền tố tên bảng trên Trino: `iceberg.<namespace>.`."""
    return f"{CATALOG}.{ns()}."


def vschema(variant: str) -> str:
    """Schema Trino của một biến thể: `v_full`, `v_hyp_…`; biến thể thêm do người gọi truyền vào (`extra_all`) là
    `v_<tên>`. Namespace khác `cg` thì thêm tiền tố."""
    known = variant in VARIANT_SCHEMA or variant.startswith("hyp:")
    s = schema_of(variant) if known else f"v_{variant}"
    return s if ns() == "cg" else f"{ns()}_{s}"


def env(k: str, d: str) -> str:
    """Biến môi trường `k`, mặc định `d`."""
    return os.environ.get(k, d)


def trino_conn(schema: str | None = None):
    """Kết nối Trino (catalog `iceberg`, schema tùy chọn) theo biến môi trường.

    CG_TRINO_USER (mặc định `cg`); có CG_TRINO_PASSWORD thì đăng nhập bằng mật khẩu qua HTTPS (Trino chỉ nhận mật
    khẩu trên HTTPS); CG_TRINO_SCHEME ghi đè giao thức (`http` | `https`). Không đặt biến nào thì như trước M16.
    """
    import trino

    password = os.environ.get("CG_TRINO_PASSWORD")
    more = {}
    if password:
        more = {
            "auth": trino.auth.BasicAuthentication(env("CG_TRINO_USER", "cg"), password),
            "http_scheme": "https",
        }
    if os.environ.get("CG_TRINO_SCHEME"):
        more["http_scheme"] = os.environ["CG_TRINO_SCHEME"]
    return trino.dbapi.connect(
        host=env("CG_TRINO_HOST", "localhost"),
        port=int(env("CG_TRINO_PORT", "18080")),
        user=env("CG_TRINO_USER", "cg"),
        catalog=CATALOG,
        schema=schema,
        **more,
    )


def iceberg_catalog():
    """Catalog Iceberg REST (PyIceberg) theo biến môi trường: dùng để đọc đầu vào và ghi bảng đầu ra."""
    from pyiceberg.catalog import load_catalog

    return load_catalog(
        "rest",
        type="rest",
        uri=env("CG_ICEBERG_REST", "http://localhost:18181"),
        **{
            "s3.endpoint": env("CG_S3_ENDPOINT", "http://localhost:19000"),
            "s3.access-key-id": env("CG_S3_KEY", "minioadmin"),
            "s3.secret-access-key": env("CG_S3_SECRET", "minioadmin"),
            "s3.region": env("CG_S3_REGION", "us-east-1"),
            "s3.path-style-access": "true",
        },
    )


def execute(cur, sql: str):
    """Chạy một câu SQL trên Trino và đọc hết kết quả."""
    cur.execute(sql)
    return cur.fetchall()


# ---- Iceberg ----------------------------------------------------------------------------------------------------
def table(cat, name: str, schema: pa.Schema):
    """Bảng `<namespace>.<name>`, tạo mới nếu chưa có."""
    ident = f"{ns()}.{name}"
    if cat.table_exists(ident):
        return cat.load_table(ident)
    return cat.create_table(ident, schema=schema)


def tag(tbl, b: int) -> None:
    """Gắn tag `b<B>` vào snapshot hiện tại của bảng (gắn lại nếu đã có)."""
    snap = tbl.current_snapshot()
    if snap is None:
        return
    name = f"b{b}"
    ms = tbl.manage_snapshots()
    if name in tbl.metadata.refs:
        ms = ms.remove_tag(name)
    ms.create_tag(snapshot_id=snap.snapshot_id, tag_name=name).commit()


def tags(tbl) -> list[int]:
    """Các lô B đã có tag `b<B>` trên bảng."""
    return sorted(int(k[1:]) for k in tbl.metadata.refs if k[:1] == "b" and k[1:].isdigit())


def loaded_batch(cat=None) -> int:
    """Lô lớn nhất đã nạp (tag `b<B>` lớn nhất của nhật ký bảng giám sát), -1 nếu chưa nạp gì."""
    cat = cat or iceberg_catalog()
    ident = f"{ns()}.{S.log_table('dirty', S.MONITORED_TABLE)}"
    return max(tags(cat.load_table(ident)), default=-1) if cat.table_exists(ident) else -1


def scan(cat, name: str, col: str, b: int, cols: list[tuple[str, str]]) -> pa.Table:
    """Các dòng của bảng có `col = b`, đúng kiểu `cols`, sắp theo `_lsn` nếu có."""
    from pyiceberg.expressions import EqualTo

    tbl = cat.load_table(f"{ns()}.{name}")
    a = tbl.scan(row_filter=EqualTo(col, b)).to_arrow()
    a = a.select([c for c, _ in cols]).cast(S.arrow_schema(cols))
    return a.sort_by([("_lsn", "ascending")]) if "_lsn" in a.column_names else a


def duck_arrow(con, sql: str, cols: list[tuple[str, str]]) -> pa.Table:
    """Kết quả truy vấn DuckDB dạng Arrow, đúng kiểu `cols`."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        return con.execute(sql).to_arrow_table().cast(S.arrow_schema(cols))


def incidents_at(cat, b: int) -> tuple[list[Incident], dict[str, IncidentStats]]:
    """Sự cố đang mở ở lô b và trạng thái của chúng, đọc từ bảng `incidents`."""
    a = scan(cat, "incidents", "batch", b, INC_COLS).to_pylist()
    incs = [
        Incident(
            r["incident_id"],
            S.MONITORED_TABLE,
            r["column_name"],
            r["drift_type"],
            r["start_batch"],
            None,
            r["certainty"],
            json.loads(r["params_json"]),
        )
        for r in a
    ]
    stats = {
        r["incident_id"]: IncidentStats(
            r["widespread"],
            r["n_suspect_cur"],
            r["residual"],
            r["residual_drop"],
            r["residual_event"],
        )
        for r in a
    }
    return incs, stats


def closed_incidents(cat, b: int, open_ids: set[str]) -> list[Incident]:
    """Sự cố đã đóng tính tới lô b, suy từ bảng `incidents` (mỗi lô một dòng cho mỗi sự cố đang mở).

    Mục đích: chế độ pin cần biết sự cố đã đóng để chọn lô an toàn (`gate/decide.py::safe_batch`), cùng nghĩa với
    `detector.closed` của đường DuckDB: sự cố có dòng ở các lô start..last thì `end_batch = last + 1` (lô đóng,
    dữ liệu đã sạch). Sự cố còn mở ở lô b (`open_ids`) không tính; bảng chưa có thì rỗng."""
    from pyiceberg.expressions import LessThan

    ident = f"{ns()}.incidents"
    if b <= 0 or not cat.table_exists(ident):
        return []
    a = cat.load_table(ident).scan(row_filter=LessThan("batch", b)).to_arrow().to_pylist()
    last: dict[str, dict] = {}
    for r in a:
        cur = last.get(r["incident_id"])
        if cur is None or r["batch"] > cur["batch"]:
            last[r["incident_id"]] = r
    return [
        Incident(
            iid,
            S.MONITORED_TABLE,
            r["column_name"],
            r["drift_type"],
            r["start_batch"],
            r["batch"] + 1,
            r["certainty"],
            json.loads(r["params_json"]),
        )
        for iid, r in sorted(last.items())
        if iid not in open_ids
    ]


# ---- Trino ------------------------------------------------------------------------------------------------------
def create_views(cur, b: int, variants: dict[str, dict[str, str]], made: set[str]) -> None:
    """Mỗi biến thể một schema: một view cho mỗi bảng nguồn (SQL cho trước, hoặc trạng thái hiện tại ở lô b, tính
    từ nhật ký) và view của các bảng tĩnh. Bảng giám sát tạo trước."""
    p = prefix()
    T = S.MONITORED_TABLE
    order = [T] + [t for t in S.LOGGED_TABLES if t != T]
    for var, sqls in variants.items():
        sch = vschema(var)
        if sch not in made:
            execute(cur, f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{sch}")
            for t in S.STATIC_TABLES:
                execute(cur, f"CREATE OR REPLACE VIEW {CATALOG}.{sch}.{t} AS SELECT * FROM {p}{t}")
            made.add(sch)
        for t in order:
            sql = sqls.get(t) or R.current_sql("dirty", t, b, p, "trino")
            execute(cur, f"CREATE OR REPLACE VIEW {CATALOG}.{sch}.{t} AS {sql}")


def to_trino(sql: str) -> str:
    """SQL báo cáo (dialect DuckDB) → Trino, giữ nghĩa số của DuckDB. Ngoài transpile của sqlglot còn một luật:
    `AVG(x)` → `AVG(CAST(x AS DOUBLE))`, vì DuckDB luôn trả DOUBLE còn Trino trả DECIMAL cùng scale với x
    (trên TPC-H: AVG(l_discount) ra 0.05 thay vì 0.0500817; AVG(CASE … THEN 1.0 …) ra 0.2). Xem DECISIONS.md, M7."""
    from sqlglot import exp

    tree = sqlglot.parse_one(sql, read="duckdb")
    for node in list(tree.find_all(exp.Avg)):
        node.this.replace(exp.cast(node.this.copy(), "DOUBLE"))
    return tree.sql(dialect="trino")


def run_sql(sch: str, sql: str, keys) -> list[dict]:
    """Chạy SQL báo cáo trên schema `sch` của Trino; trả dòng chuẩn hóa như `engines/duck.py`."""
    conn = trino_conn(sch)
    try:
        cur = conn.cursor()
        cur.execute(to_trino(sql))
        rows = cur.fetchall()
        names = [d[0] for d in cur.description]
    finally:
        conn.close()
    return dv.normalize([dict(zip(names, r, strict=True)) for r in rows], keys)


def scalar(rows: list[dict] | None) -> float | None:
    """Số chính của kết quả báo cáo scalar (cột số đầu tiên của dòng đầu)."""
    if not rows:
        return None
    nums = [v for v in rows[0].values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
    return float(nums[0]) if nums else None


# ---- cổng -------------------------------------------------------------------------------------------------------
class ServeState:
    """Sổ sách cục bộ của cổng trên Trino, trong một file DuckDB để `--next` chạy tiếp ở tiến trình khác: trạng
    thái tăng dần (cur, lastclean, replay), các lô đã xử lý, và kết quả `full` của từng lô (chế độ pin hiện lại)."""

    def __init__(self, path: Path, reset: bool = False) -> None:
        if reset and path.exists():
            path.unlink()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.con = duckdb.connect(str(path))
        self.con.execute("CREATE TABLE IF NOT EXISTS served (batch INTEGER)")
        self.con.execute(
            "CREATE TABLE IF NOT EXISTS shown_full (report_id VARCHAR, batch INTEGER, full_json VARCHAR)"
        )

    def last(self) -> int:
        """Lô cuối đã xử lý, -1 nếu chưa xử lý lô nào."""
        v = self.con.execute("SELECT max(batch) FROM served").fetchall()[0][0]
        return -1 if v is None else int(v)

    def full_at(self, rid: str, b: int) -> str:
        """Kết quả `full` (JSON) của báo cáo ở lô b đã xử lý: chế độ pin hiện lại kết quả này."""
        return self.con.execute(
            "SELECT full_json FROM shown_full WHERE report_id = ? AND batch = ?", [rid, b]
        ).fetchall()[0][0]


@dataclass
class BatchServed:
    """Kết quả của một lô trên Trino: mọi biến thể đã chạy, quyết định và kết quả hiển thị của từng báo cáo."""

    batch: int
    incidents: list[Incident]
    candidates: dict[str, list[str]]  # báo cáo ứng viên → biến thể giả thuyết của nó
    results: dict[tuple[str, str], list[dict]]  # (report_id, variant) → kết quả
    decisions: dict[str, Decision]
    shown: dict[str, list[dict]]  # report_id → kết quả đang hiển thị
    ms: dict[str, float]  # thời gian theo pha (mili giây)
    view: GateView | None = None  # có thao tác của người vận hành: sự cố mà cổng dùng


class TrinoGate:
    """Cổng của một namespace Iceberg: cùng việc với `overview.ReadGuard`, dữ liệu nằm trong Iceberg.

    Khác với bản DuckDB: bộ phát hiện chạy ở nơi khác (sự cố và sự kiện nghi lỗi được đọc từ Iceberg), view là SQL
    tham chiếu tính từ nhật ký ở lô B, và kết quả được ghi vào bảng `report_results` cho dashboard đọc.
    `reports` là danh sách báo cáo (ngưỡng tau = `threshold` của từng báo cáo).

    Dùng: `for b in gate.pending(): gate.serve_batch(b)`, rồi `gate.close()`.
    """

    def __init__(
        self,
        reports: list[Report],
        state_path: Path,
        reset: bool = False,
        workers: int = WORKERS,
        actions=None,
        label_batches: int = LABEL_BATCHES,
        detector=None,
    ) -> None:
        self.reports = reports
        self.schema = {t: dict(S.COLS[t]) for t in S.LOGGED_TABLES}
        self.reads = {r.id: columns_read(r.sql, self.schema) for r in reports}
        self.cat = iceberg_catalog()
        self.state = ServeState(state_path, reset)
        if reset:
            for t in output_tables(detector is not None):
                if self.cat.table_exists(f"{ns()}.{t}"):
                    self.cat.drop_table(f"{ns()}.{t}")
        self.conn = trino_conn()
        self.cur = self.conn.cursor()
        self.made: set[str] = set()
        self.pool = ThreadPoolExecutor(workers)
        # Bộ phát hiện chạy trong cổng (SPEC §20.3); None = đọc sự cố, sự kiện nghi lỗi từ Iceberg (như M7).
        self.local = LocalDetection(self.state.con, detector) if detector is not None else None
        # Thao tác của người vận hành (SPEC §19): None = không có (M7, đo chi phí)
        self.ops = (
            Overrides(actions, self.state.con, label_batches) if actions is not None else None
        )

    def pending(self, until: int | None = None, next_: bool = False) -> range:
        """Các lô đã nạp mà cổng chưa xử lý: tới `until` (mặc định lô nạp cuối), hoặc đúng một lô (`next_`)."""
        loaded, done = loaded_batch(self.cat), self.state.last()
        target = (
            min(loaded, done + 1) if next_ else (loaded if until is None else min(until, loaded))
        )
        return range(done + 1, target + 1)

    def serve_batch(
        self,
        b: int,
        extra_clean: tuple[str, ...] = (),
        extra_all: dict[str, dict[str, str]] | None = None,
    ) -> BatchServed:
        """Năm bước của lô b (xem docstring module).

        Ngoài những gì cổng cần, có thể chạy thêm để so sánh: `extra_clean` là khung nhìn sạch khác (`revert`,
        `drop`) cho báo cáo ứng viên; `extra_all[biến thể] = {bảng: SQL}` chạy cho mọi báo cáo (bảng thiếu thì lấy
        trạng thái hiện tại).
        """
        ms: dict[str, float] = {}
        p = prefix()
        self._sus_batch: list[
            tuple[str, str | None]
        ] = []  # (cột, giá trị) của sự kiện nghi lỗi trong lô
        if self.ops is not None:
            # 0. Áp dụng thao tác đang chờ, hiệu lực từ lô b; chữ ký tính trên trạng thái cuối lô b − 1 (§19.2).
            self.ops.begin(b, incidents_at(self.cat, b - 1)[0] if b > 0 else [])

        # 1. Khung nhìn hoàn tác theo sự kiện, cập nhật tăng dần rồi ghi vào Iceberg (§6.4).
        t = time.perf_counter()
        self._update_revert_event(b)
        ms["revert_event_update"] = (time.perf_counter() - t) * 1000

        # 2. View của lô b.
        t = time.perf_counter()
        incs, stats = incidents_at(self.cat, b)
        detected = incs
        view = self.ops.view(b, incs, stats) if self.ops is not None else None
        if view is not None:
            incs, stats = view.incidents, view.stats
        T = S.MONITORED_TABLE
        cols = S.col_list(T)
        variants: dict[str, dict[str, str]] = {"full": {}, **(extra_all or {})}
        clean_vars = [v for v in CLEAN_VARIANTS if v in extra_clean or v == "revert_event"]
        # Khung nhìn sạch của từng báo cáo theo hợp đồng báo cáo và clean_policy (§21.2); không có chính sách thì
        # mọi báo cáo dùng revert_event như trước M14.
        policy = S.config().clean_policy
        history: list[Incident] = []
        if detected:
            history = closed_incidents(self.cat, b, {i.incident_id for i in detected})
            if self.ops is not None:
                history = self.ops.history(history)
        views = {
            rep.id: clean_view(
                rep, [i for i in incs if (i.table, i.column) in self.reads[rep.id]], policy
            )
            for rep in self.reports
        }
        if b > 0 and incs and "drop" not in clean_vars and "drop" in views.values():
            clean_vars.append("drop")
        cand: dict[str, list[str]] = {}
        if b > 0 and incs:
            if "revert" in clean_vars:
                variants["revert"] = {T: R.revert_sql(b, p, "trino")}
            if "drop" in clean_vars:
                variants["drop"] = {T: R.drop_sql(b, p, "trino")}
            variants["revert_event"] = {
                T: f"SELECT {cols} FROM {p}{revert_event_table()} FOR VERSION AS OF 'b{b}'"
            }
            for inc in incs:
                hs = default_hypotheses(inc)
                for h in hs:
                    sql = R.hyp_sql(b, inc.column, h.kind, h.sql_expr, p, "trino")
                    variants[hyp_variant(inc.column, h.name)] = {T: sql}
                for rep in self.reports:
                    if (inc.table, inc.column) in self.reads[rep.id]:
                        cand.setdefault(rep.id, []).extend(
                            hyp_variant(inc.column, h.name) for h in hs
                        )
        create_views(self.cur, b, variants, self.made)
        ms["views"] = (time.perf_counter() - t) * 1000

        # 3. Báo cáo: full cho mọi báo cáo; khung nhìn sạch và giả thuyết cho báo cáo ứng viên.
        res: dict[tuple[str, str], list[dict]] = {}
        phases = [
            ("full", [(r.id, "full") for r in self.reports]),
            ("clean_views", [(rid, v) for rid in cand for v in clean_vars]),
            ("hyp", [(rid, v) for rid, vs in cand.items() for v in dict.fromkeys(vs)]),
            *((name, [(r.id, name) for r in self.reports]) for name in (extra_all or {})),
        ]
        for phase, jobs in phases:
            t = time.perf_counter()
            res.update(self._run(jobs))
            ms[phase] = (time.perf_counter() - t) * 1000

        # 4. Quyết định và kết quả hiển thị.
        t = time.perf_counter()
        st_event = {k: v.for_view("revert_event") for k, v in stats.items()}
        decisions, shown, rows = {}, {}, []
        for rep in self.reports:
            # τ và cách xử lý: cài đặt của chủ báo cáo trên trang theo dõi đè lên hợp đồng (M19)
            rep = self.ops.report(rep) if self.ops is not None else rep
            d = decide_core(
                rep,
                b,
                incs,
                lambda v, rid=rep.id: res.get((rid, v)),
                None,
                rep.threshold,
                self.schema,
                stats={k: v.for_view(views[rep.id]) for k, v in stats.items()},
                max_hold=None,
                clean_view=views[rep.id],
                history=history,
            )
            if view is not None:
                d = self.ops.annotate(view, d, self.reads[rep.id])
            decisions[rep.id] = d
            shown[rep.id] = self._shown(rep.id, d, res)
            acc = accepted_ids(view, self.reads[rep.id])
            rows.append(_result_row(rep, b, d, shown[rep.id], st_event, acc))
        ms["decide"] = (time.perf_counter() - t) * 1000

        # 5. Ghi report_results; nhớ kết quả full của lô (cho chế độ pin ở các lô sau).
        t = time.perf_counter()
        result_table(self.cat).append(pa.Table.from_pylist(rows, schema=RESULT_SCHEMA))
        if view is not None:
            rows_inc = gate_incident_rows(self.state.con, b, detected, view, self._sus_batch)
            evolved_table(self.cat, "gate_incidents", GATE_INC_SCHEMA).append(
                pa.Table.from_pylist(rows_inc, schema=GATE_INC_SCHEMA)
            )
        ms["write"] = (time.perf_counter() - t) * 1000
        self.state.con.executemany(
            "INSERT INTO shown_full VALUES (?, ?, ?)",
            [(rep.id, b, dv.to_json(res[(rep.id, "full")])) for rep in self.reports],
        )
        self.state.con.execute("INSERT INTO served VALUES (?)", [b])
        return BatchServed(b, incs, cand, res, decisions, shown, ms, view)

    def close(self) -> None:
        """Đóng luồng chạy song song, kết nối Trino và sổ sách cục bộ."""
        self.pool.shutdown()
        self.conn.close()
        self.state.con.close()

    # ---- chi tiết ---------------------------------------------------------------------------------------------
    def _update_revert_event(self, b: int) -> None:
        """Bước 1 của `serve_batch`: áp lô b lên trạng thái tăng dần trong file DuckDB cục bộ (lô 0 thì dựng bằng
        `init_state`), rồi ghi đè bảng Iceberg `revert_event_<T>` bằng dòng phát lại, gắn tag `b<B>`.
        Trino không tính được hoàn tác theo sự kiện bằng một câu SQL không đệ quy, nên bảng này được duy trì ở ngoài."""
        con = self.state.con
        ev = {
            t: scan(self.cat, S.log_table("dirty", t), "_batch_id", b, S.log_cols(t))
            for t in S.LOGGED_TABLES
        }
        if self.local is not None:
            # Bộ phát hiện chạy trong cổng: nó nhận lô, áp lô, và ghi suspect_events, incidents lên Iceberg.
            sus = self.local.ingest(self.cat, b, ev)
            self._sus_batch = _suspect_values(sus, ev[S.MONITORED_TABLE])
        elif b == 0:
            for t, a in ev.items():
                con.register(f"_lot0_{t}", a)
            init_state(con, {t: f"_lot0_{t}" for t in ev})
            for t in ev:
                con.unregister(f"_lot0_{t}")
        else:
            sus = scan(self.cat, "suspect_events", "_batch_id", b, SUS_COLS)
            self._sus_batch = _suspect_values(sus, ev[S.MONITORED_TABLE])
            apply_batch(con, "dirty", b, ev, sus.drop_columns(["_batch_id"]))
        rows = duck_arrow(
            con,
            f"SELECT {S.col_list(S.MONITORED_TABLE)} FROM {S.REPLAY}",
            S.COLS[S.MONITORED_TABLE],
        )
        tbl = table(self.cat, revert_event_table(), rows.schema)
        tbl.overwrite(rows)
        tag(self.cat.load_table(tbl.name()), b)

    def _run(self, jobs: list[tuple[str, str]]) -> dict[tuple[str, str], list[dict]]:
        """Chạy song song nhiều cặp (báo cáo, biến thể) trên Trino."""
        rep_of = {r.id: r for r in self.reports}

        def one(job):
            rep = rep_of[job[0]]
            return run_sql(vschema(job[1]), rep.sql, rep.keys)

        return dict(zip(jobs, self.pool.map(one, jobs), strict=True))

    def _shown(self, rid: str, d: Decision, res) -> list[dict]:
        """Kết quả mà báo cáo hiển thị theo quyết định: clean → khung nhìn sạch; pin → kết quả `full` đã lưu ở lô
        `read_batch`; còn lại → `full` của lô này."""
        if d.mode == "clean":
            return res[(rid, d.clean_variant or "revert_event")]
        if d.mode == "pin":
            return json.loads(self.state.full_at(rid, d.read_batch))
        return res[(rid, "full")]


def _suspect_values(sus: pa.Table, events: pa.Table) -> list[tuple[str, str | None]]:
    """(cột, giá trị dạng chữ) của từng sự kiện nghi lỗi trong lô, lấy giá trị từ chính sự kiện đó (theo `_lsn`)."""
    if not sus.num_rows:
        return []
    cols = sorted(set(sus.column("column_name").to_pylist()))
    by_lsn = {r["_lsn"]: r for r in events.select(["_lsn", *cols]).to_pylist()}
    out = []
    for lsn, col in zip(
        sus.column("_lsn").to_pylist(), sus.column("column_name").to_pylist(), strict=True
    ):
        v = by_lsn.get(lsn, {}).get(col)
        out.append((col, None if v is None else str(v)))
    return out


def _n_match(view, inc: Incident, status: str, sus_cols) -> int | None:
    """Số sự kiện nghi lỗi của lô ở cột của sự cố mà giá trị khớp chữ ký đã xác nhận. Chỉ tính cho sự cố giá trị lạ
    đang bị bỏ qua (accepted); đổi đơn vị, ô trống tăng giữ một con số (`n_suspect_batch`), trả NULL."""
    if status != "accepted" or inc.drift_type != "new_value":
        return None
    ok = {
        v
        for aid in view.ignored.get(inc.incident_id, [])
        if aid in view.accepted
        for v in view.accepted[aid].signature.values
    }
    return sum(1 for c, v in sus_cols if c == inc.column and v in ok)


def gate_incident_rows(con, b: int, detected: list[Incident], view, sus_cols):
    """Dòng `gate_incidents` của lô b: mỗi sự cố của bộ phát hiện (open, hoặc accepted nếu bị bỏ qua) và mỗi sự cố
    dẫn xuất. `sus_cols`: cột của từng sự kiện nghi lỗi trong lô (bộ đếm "từ lô N có thêm M dòng nghi lỗi")."""
    from readguard.ops.signature import flagged_values

    out = []
    used = {i.incident_id: i for i in view.incidents}
    for inc in detected:
        st = view.stats.get(inc.incident_id)
        derived = [d for d in view.incidents if d.incident_id.startswith(inc.incident_id + "#")]
        for i, status in [(inc, "accepted" if inc.incident_id in view.ignored else "open")] + [
            (d, "open") for d in derived
        ]:
            if status == "open" and i.incident_id not in used:
                continue
            vals = flagged_values(con, i) if i.drift_type == "new_value" else []
            out.append(
                {
                    "batch": b,
                    "incident_id": i.incident_id,
                    "base_id": inc.incident_id,
                    "table_name": i.table,
                    "column_name": i.column,
                    "drift_type": i.drift_type,
                    "certainty": i.certainty,
                    "start_batch": i.start_batch,
                    "status": status,
                    "values_json": json.dumps(vals, ensure_ascii=False),
                    "n_suspect_cur": st.n_suspect_cur if st else None,
                    "residual_event": st.residual_event if st else None,
                    "n_suspect_batch": sum(1 for c, _ in sus_cols if c == i.column),
                    "n_match_batch": _n_match(view, i, status, sus_cols),
                    "accepted_by": json.dumps(view.ignored.get(i.incident_id, [])),
                }
            )
    return out


def evolved_table(cat, name: str, schema: pa.Schema):
    """Bảng `name`; bảng tạo bằng phiên bản cũ thiếu cột thì thêm cột (dòng cũ có giá trị NULL ở đó)."""
    tbl = table(cat, name, schema)
    have = set(tbl.schema().column_names)
    if any(f.name not in have for f in schema):
        with tbl.update_schema() as up:
            up.union_by_name(schema)
        tbl = cat.load_table(tbl.name())
    return tbl


def result_table(cat):
    """Bảng `report_results`; bảng tạo trước M12 được thêm các cột mới."""
    return evolved_table(cat, "report_results", RESULT_SCHEMA)


def _result_row(
    rep: Report, b: int, d: Decision, shown: list[dict], stats: dict, accepted: list[str]
) -> dict:
    """Một dòng của `report_results`: quyết định, kết quả hiển thị, số chính (báo cáo scalar) cho dashboard, và lý
    do của quyết định (ngưỡng, sự cố, số dòng nghi lỗi, phần dư, thao tác xác nhận) cho trang theo dõi."""
    hit = [stats.get(i, (False, 0, 0)) for i in d.incidents]
    lo = hi = None
    if rep.kind == "scalar" and d.range_min:
        lo, hi = scalar(json.loads(d.range_min)), scalar(json.loads(d.range_max))
    return {
        "report_id": rep.id,
        "batch": b,
        "mode": d.mode,
        "read_batch": d.read_batch,
        "result_json": dv.to_json(shown),
        "value": scalar(shown) if rep.kind == "scalar" else None,
        "range_min": lo,
        "range_max": hi,
        "max_dev": d.max_dev,
        "label": d.label,
        "tau": float(rep.threshold),
        "incident_ids": ids_json(d.incidents),
        "n_suspect": sum(int(s[1]) for s in hit) if hit else None,
        "residual": sum(int(s[2]) for s in hit) if hit else None,
        "accepted_incidents": ids_json(accepted),
        "reason": d.reason,
    }
