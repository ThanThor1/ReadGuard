# ReadGuard (`readguard`)

Sau mỗi lô dữ liệu, ReadGuard quyết định mỗi báo cáo SQL hiển thị gì khi một cột của bảng nguồn bị drift ngữ
nghĩa (kiểu không đổi, nghĩa của giá trị đổi). Nó không sửa dữ liệu nguồn; nó chỉ chọn mỗi báo cáo đọc phiên bản
dữ liệu nào.

| Chế độ | Khi nào | Báo cáo hiển thị |
|---|---|---|
| `full` | báo cáo không đọc cột lỗi | số hiện tại |
| `pass` | mọi cách hiểu giá trị lỗi cho kết quả gần như nhau | số hiện tại; nhãn liệt kê kết quả theo từng cách hiểu (báo cáo một số) hoặc khoảng [min, max] |
| `clean` | biết chắc dòng nào lỗi | số trên khung nhìn sạch; nhãn như `pass` |
| `pin` | không chắc dòng nào lỗi | số ở lô sạch cuối cùng |
| `warn` | chủ báo cáo chọn chỉ cảnh báo | số hiện tại, kèm cờ |

## Cài đặt

```bash
pip install ./readguard            # lõi: DuckDB, không cần hạ tầng
pip install './readguard[trino]'   # thêm dịch vụ trên Trino + Iceberg
pip install './readguard[web]'     # thêm trang theo dõi
pip install './readguard[gx]'      # thêm bộ phát hiện dùng Great Expectations (detector: gx)
```

Cần Python 3.11 trở lên.

## Dùng thử trong 5 phút (DuckDB, không cần hạ tầng)

Đoạn dưới chạy được nguyên văn; `tests/readguard/test_readme.py` chạy đúng đoạn này ở mỗi lần kiểm thử.

```python
import duckdb
import pyarrow as pa

from readguard import config, schema
from readguard.detect.checks import SqlDetector
from readguard.overview import ReadGuard
from readguard.reports.registry import Report
from readguard.state.incremental import init_state

# 1. Cấu hình: bảng nguồn, khóa, cột giám sát và kiểu lỗi của nó, cùng luật phát hiện viết bằng SQL (khối
#    checks: câu SQL trả về dòng nào thì dòng đó vi phạm). Thường đặt trong file readguard.yaml và nạp bằng
#    config.load("readguard.yaml").
schema.use(
    config.from_dict(
        {
            "tables": {
                "orders": {
                    "key": ["id"],
                    "columns": {"id": "BIGINT", "status": "VARCHAR", "amount": "DOUBLE"},
                }
            },
            "monitor": {"table": "orders", "columns": {"status": {"rule": "new_value"}}},
            "checks": {
                "rules": {
                    "status": {
                        "rows": "SELECT * FROM {batch} WHERE status NOT IN "
                        "(SELECT status FROM {log} WHERE _batch_id = 0)"
                    }
                }
            },
        }
    )
)

# 2. Nhật ký CDC: bảng dirty_<bảng>_log = cột của bảng + _batch_id, _lsn, _op. Nguồn CDC của bạn ghi bảng này.
con = duckdb.connect()
con.execute(schema.ddl(schema.log_table("dirty", "orders"), schema.log_cols("orders")))
lsn = 0


def write(batch, rows):
    """Ghi một lô vào nhật ký và trả sự kiện của lô (việc của nguồn CDC)."""
    global lsn
    out = []
    for id_, status, amount in rows:
        lsn += 1
        out.append(
            {
                "id": id_,
                "status": status,
                "amount": amount,
                "_batch_id": batch,
                "_lsn": lsn,
                "_op": "c",
            }
        )
    t = pa.Table.from_pylist(out, schema=schema.arrow_schema(schema.log_cols("orders")))
    con.register("_new", t)
    con.execute("INSERT INTO dirty_orders_log SELECT * FROM _new")
    con.unregister("_new")
    return {"orders": t}


# 3. Lô 0 là mốc "bình thường": 90 đơn đã giao, 10 đơn trả hàng.
write(0, [(i, "RETURNED" if i % 10 == 0 else "DELIVERED", 100.0) for i in range(100)])
init_state(con, {"orders": "(SELECT * FROM dirty_orders_log WHERE _batch_id = 0)"})

# 4. Báo cáo: SQL đọc bảng không ghi schema.
reports = [
    Report("so_don", "ban_hang", "scalar", "SELECT COUNT(*) AS v FROM orders"),
    Report(
        "ti_le_tra_hang",
        "ban_hang",
        "scalar",
        "SELECT AVG(CASE WHEN status = 'RETURNED' THEN 1.0 ELSE 0 END) AS v FROM orders",
    ),
]

# 5. Mỗi lô: ingest rồi decide.
gate = ReadGuard(con, SqlDetector())
state = gate.ingest(0, None)
decisions = gate.decide(0, state, reports)
assert {d.mode for d in decisions.values()} == {"full"}

# Lô 1: ứng dụng nguồn đổi mã, đơn trả hàng bị ghi 'PENDING_REFUND'.
events = write(
    1, [(100 + i, "PENDING_REFUND" if i % 2 == 0 else "DELIVERED", 100.0) for i in range(20)]
)
state = gate.ingest(1, events)
decisions = gate.decide(1, state, reports)

for rid, d in decisions.items():
    print(rid, d.mode, d.label)
assert decisions["so_don"].mode == "full"  # không đọc cột lỗi: không bị ảnh hưởng
assert (
    decisions["ti_le_tra_hang"].mode == "clean"
)  # đọc cột lỗi: hiện số trên khung nhìn sạch, có nhãn
```

## Ba thứ một nơi triển khai cần

1. **`readguard.yaml`**: bảng nguồn, bảng tĩnh, cột giám sát và luật (`new_value`, `unit`, `null_spike`). Mẫu đầy
   đủ ở docstring của `config.py`.
2. **Hợp đồng báo cáo**: mỗi báo cáo một file YAML (`id`, `kind`, `sql`, `threshold`, `owner`, …). Kiểm trước khi
   triển khai: `python -m readguard contract check --config readguard.yaml --reports 'reports/*.yaml'`.
3. **Nhật ký CDC**: mỗi bảng nguồn một bảng `dirty_<bảng>_log`. Trên Iceberg, mỗi lô gắn tag `b<B>` sau khi ghi xong.

### Bộ phát hiện

`detector:` trong `readguard.yaml` (hoặc `python -m readguard serve --detector …`):

| Giá trị | Ý nghĩa |
|---|---|
| `sql` (mặc định) | luật SQL của đội dữ liệu (khối `checks`) chạy thẳng trên DuckDB (`readguard/detect/checks.py`); không cần thư viện ngoài |
| `gx` | cùng luật SQL đó chạy bằng `UnexpectedRowsExpectation` của Great Expectations (`readguard/detect/gx.py`); cần `readguard[gx]`, kết quả giống hệt `sql` |
| `external` | hệ thống khác ghi sự cố và sự kiện nghi lỗi lên Iceberg |

Trong Python: `ReadGuard(con, SqlDetector())` (`from readguard.detect.checks import SqlDetector`) hoặc `GXDetector()`
(`from readguard.detect.gx import GXDetector`). Mã của ReadGuard không có luật phát hiện nào; quyết định (sự cố, độ chắc
chắn) nằm ở `CheckDetector`, chung cho mọi công cụ; công cụ chỉ chạy luật. Dùng công cụ khác: viết một lớp có
`run(con, relation, query, rows)` như `checks.CheckRunner`.

## Chạy dịch vụ trên Trino + Iceberg

```bash
export CG_NAMESPACE=<namespace Iceberg>
python -m readguard serve --config readguard.yaml --reports 'reports/*.yaml' --web-port 8090
```

| Biến môi trường | Mặc định | Nghĩa |
|---|---|---|
| `CG_TRINO_HOST`, `CG_TRINO_PORT` | `localhost`, `18080` | địa chỉ Trino |
| `CG_TRINO_USER` | `cg` | người dùng Trino |
| `CG_TRINO_PASSWORD` | không đặt | có thì đăng nhập bằng mật khẩu qua HTTPS |
| `CG_TRINO_SCHEME` | theo mật khẩu | ghi đè `http` hoặc `https` |
| `CG_ICEBERG_REST` | `http://localhost:18181` | catalog Iceberg REST |
| `CG_S3_ENDPOINT`, `CG_S3_KEY`, `CG_S3_SECRET`, `CG_S3_REGION` | MinIO của demo | kho đối tượng |
| `CG_WEB_USER`, `CG_WEB_PASSWORD` | không đặt | đặt cả hai thì trang theo dõi đòi đăng nhập HTTP Basic |
| `CG_CONFIG`, `CG_STATE_DIR` | `readguard.yaml`, `cg_state` | file cấu hình, thư mục sổ sách cục bộ |

Giá trị mặc định là của bộ demo. Khi triển khai thật phải đặt khóa S3, mật khẩu Trino và đăng nhập trang theo dõi.

## Giới hạn hiện tại

- Một bảng giám sát (nhiều cột) cho mỗi cấu hình; mỗi tiến trình một cấu hình.
- Lô 0 là mốc "bình thường" cố định; luật `new_value` hợp với cột có ít giá trị (mỗi giá trị đã biết là một giả thuyết).
- Luật `unit` chỉ thấy giá trị lớn bất thường (gấp từ `ratio` lần), không thấy giá trị nhỏ đi.
- Mỗi sự cố được xét riêng, không tổ hợp chéo giả thuyết giữa nhiều sự cố.
- Dịch vụ dừng khi một lô lỗi; chạy lại an toàn bằng `--reset`.
- Đăng nhập trang theo dõi là HTTP Basic một tài khoản; cần HTTPS ở lớp ngoài (reverse proxy).
