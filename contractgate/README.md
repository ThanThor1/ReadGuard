# ContractGate (sản phẩm)

Cổng kiểm báo cáo **sau khi nạp** cho kho Iceberg. Mỗi khi bảng nguồn có snapshot mới, ContractGate gắn nhãn drift ngữ
nghĩa, phân tích SQL của từng báo cáo để kết luận báo cáo nào **thật sự bị sai**, rồi **tạm giữ riêng đúng các báo cáo
đó** ở snapshot của lô cuối cùng trước lỗi; các báo cáo khác vẫn cập nhật. Đặc tả: [`../SPEC.md`](../SPEC.md).

Folder này tự đứng được: cài, chạy và test không cần gì khác trong repo. Demo đầy đủ (Postgres, CDC, Superset, nút gửi
lô…) nằm ở [`../demo/`](../demo/README.md) và chỉ dùng ContractGate như một dịch vụ bên ngoài.

## ContractGate làm gì với dữ liệu của bạn

| | |
|---|---|
| **Đọc** | Bảng nguồn (`CG_TABLE`) qua Trino: danh sách snapshot, các dòng thay đổi giữa hai snapshot, chạy SQL báo cáo `FOR VERSION AS OF` |
| **Ghi** | Sổ sách SQLite riêng (`CG_STATE`); bảng đầu ra `<catalog>.<CG_REPORT_SCHEMA>.<report_id>` (mặc định `iceberg.bao_cao.*`, `CREATE OR REPLACE` mỗi lần công bố); tag Iceberg `cg_pin_<snapshot>` giữ snapshot đang ghim khỏi expire |
| **Không bao giờ** | Ghi, sửa, xóa hay rollback bảng nguồn; xóa bảng nào; kết nối database của ứng dụng nguồn |

**Lần đầu chạy** (chưa có sổ sách): học profile từ dữ liệu đang có trong bảng ở snapshot mới nhất, đặt mốc đã kiểm bằng
snapshot đó, công bố báo cáo một lần. Không xóa, không ghi dữ liệu nào. Bảng chưa có snapshot thì dịch vụ vẫn chạy và
thử lại mỗi 5 giây. Nếu mốc đã kiểm không còn trong chuỗi snapshot (bảng bị tạo lại), ContractGate **không tự làm gì**:
nhật ký B1 báo, người vận hành gọi khởi tạo lại.

**Khởi tạo lại** (`POST /api/khoi-tao` hoặc `python -m contractgate.run --khoi-tao-lai`): xóa sổ sách và tag của chính
ContractGate rồi học lại như trên. Dữ liệu trong kho giữ nguyên.

## Yêu cầu với kho

- Bảng nguồn là bảng **Iceberg** (format v2) đọc được qua **Trino** (Iceberg connector), có `"<bảng>$snapshots"` và `"$refs"`.
- Mỗi lô nạp là **một snapshot** (ví dụ một câu `MERGE` mỗi lô, như `../cdc/`). ContractGate kiểm theo từng snapshot.
- Bảng có **cột khóa** (khai báo `kind: key` trong contract) để kiểm lại đúng các dòng nghi lỗi khi nguồn đã sửa.
- Tag giữ snapshot dùng REST catalog qua PyIceberg (`CG_ICEBERG_REST`, `CG_S3_*`). Không có thì vòng kiểm vẫn chạy, chỉ ghi nhật ký.

## Cài và chạy

```bash
pip install ./contractgate                      # hoặc: pip install -e "contractgate[dev]" khi phát triển
export CG_CONTRACT=config/contract.yaml CG_REPORTS=config/reports.yaml CG_TABLE=raw.orders
export CG_TRINO_HOST=localhost CG_TRINO_PORT=8080
python -m contractgate.run --host 0.0.0.0 --port 8000
python -m contractgate.run --khong-web          # chỉ vòng kiểm, không trang quản trị (xem dưới)
```

**Chạy không web** (`--khong-web`): vòng kiểm mỗi 5 giây luôn chạy (không cần bật Tự động), vẫn tự giữ, tự thả khi
nguồn đã sửa và hết hạn giữ sau N lô; lý do giữ vẫn nằm trong cột `_ly_do` của bảng báo cáo. **Giới hạn:** không có
Ghi chú và nút Thả, nên báo cáo bị giữ oan (thay đổi có chủ đích) nằm ở Tạm giữ cho tới khi hết hạn N lô. Có web thì
vòng kiểm chạy theo chế độ Từng bước/Tự động chọn trên trang `/` (mặc định Từng bước).

Hoặc bằng Docker (image không chứa cấu hình nào; gắn folder cấu hình vào `/config`):

```bash
docker build -t contractgate ./contractgate
docker run -p 8000:8000 -v "$PWD/config:/config:ro" -v cgstate:/app/data \
  -e CG_TABLE=raw.orders -e CG_TRINO_HOST=trino -e CG_ICEBERG_REST=http://iceberg-rest:8181 \
  -e CG_S3_ENDPOINT=http://minio:9000 contractgate
```

Biến cấu hình (mẫu: [`.env.example`](.env.example)):

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `CG_CONTRACT` | `config/contract.yaml` | Contract của bảng nguồn |
| `CG_REPORTS` | `config/reports.yaml` | Danh sách báo cáo; `sql_file` tính từ folder chứa file này |
| `CG_TABLE` | `raw.<table của contract>` | Bảng Iceberg được kiểm (`schema.tên`) |
| `CG_STATE` | `data/cg_state.sqlite` | Sổ sách SQLite |
| `CG_TRINO_HOST`, `CG_TRINO_PORT`, `CG_TRINO_CATALOG` | `localhost`, `8080`, `iceberg` | Kết nối Trino |
| `CG_REPORT_SCHEMA` | `bao_cao` | Schema của bảng đầu ra |
| `CG_ICEBERG_REST`, `CG_S3_ENDPOINT`, `CG_S3_KEY`, `CG_S3_SECRET` | `http://localhost:8181`, `http://localhost:9000`, `minioadmin`, `minioadmin` | REST catalog cho tag giữ snapshot |
| `CG_HOLD_MAX_BATCHES` | `defaults.hold_max_batches` của reports.yaml | Hạn giữ N (lô); `inf` = giữ tới khi có người xử lý |
| `ENABLE_KHU_DUYET` | `true` | Ẩn/hiện khu duyệt; **không phải phân quyền** (không có đăng nhập) |
| `CG_HOST`, `CG_PORT` | `127.0.0.1`, `8000` | Địa chỉ trang quản trị |

### Contract và báo cáo

```yaml
# contract.yaml
table: orders
columns:
  order_id:       {type: BIGINT, kind: key}
  created_at:     {type: TIMESTAMP, kind: time}
  price:          {type: DOUBLE, kind: money, unit: "nghìn đồng"}
  status:         {type: VARCHAR, kind: category, allowed: [PAID, SHIPPED, CANCELLED, REFUNDED]}
  customer_email: {type: VARCHAR, kind: text, max_null_rate: 0.05}
```

```yaml
# reports.yaml (SQL dialect Trino, đọc bảng bằng tên ngắn: FROM orders)
defaults: {hold_max_batches: 10}
groups:
  - {group_id: ban_hang_ngay, name: "Bán hàng theo ngày"}
reports:
  - {report_id: doanh_thu_ngay, name: "Doanh thu theo ngày", sql_file: reports/doanh_thu_ngay.sql,
     policy: hold, owner: "Phòng Tài chính", group: ban_hang_ngay}
```

`policy: hold` thì báo cáo sai bị Tạm giữ; `warn` thì vẫn hiện số mới kèm cờ. Báo cáo cùng `group` bị giữ cùng nhau.
Ví dụ đầy đủ năm báo cáo: [`tests/fixtures/`](tests/fixtures/).

## Trang quản trị và API

| Khung | Nội dung |
|---|---|
| Khu xem `/` | Chế độ **Từng bước / Tự động** (vòng kiểm mỗi 5 giây), **Chạy bước kiểm ▶**; dòng thời gian snapshot (xanh = sạch, cam = drift, viền đứt = chưa kiểm, ┃ = mốc đã kiểm); thẻ báo cáo (trạng thái, snapshot đang dùng, số tính đến lô X, số lô thiếu, kết luận của bộ luật, SQL); nhật ký B1 → B9; tab "Bên trong" (dữ liệu thô của sổ sách) |
| Khu duyệt `/duyet` | Hồ sơ đang chờ: báo cáo bị giữ, kiểu lỗi, cột, **dòng nghi lỗi** (tối đa 20 dòng kèm giá trị hiện tại), ghi chú, nút **Thả: dữ liệu đúng** (hộp xác nhận, bắt buộc lý do), **Xem giải thích** (bằng chứng, trace từng báo cáo). Bên dưới: hồ sơ đã đóng |

API: `GET /api/state`, `POST /api/check-step`, `POST /api/auto` (`{"on": true}`), `POST /api/khoi-tao`,
`POST /api/incidents/{id}/notes` (`{"nguoi_ghi", "noi_dung"}`), `POST /api/incidents/{id}/release`
(`{"ghi_chu", "xac_nhan": true}`; thiếu xác nhận hoặc ghi chú → 400, hồ sơ đã đóng → 409),
`GET /api/incidents/{id}/explain`, `GET /api/internals`.

## Cấu trúc

```
src/contractgate/
  core/        LÕI (chỉ thư viện chuẩn, sqlglot, pyyaml): model, ports, profile, drift, lineage, rules,
               decide, resolve. drift/lineage/rules/profile đóng băng theo tag rules-frozen
  adapters/    iceberg_trino (kho thật), memory (kho giả bằng DuckDB, cho test), sqlite_state (sổ sách)
  config.py    biến CG_*
  gate.py      vòng kiểm B1 → B8 (B9 ở publish.py)
  publish.py review.py service.py api.py run.py
  web/         trang quản trị (HTML/CSS/JS thuần, không CDN)
tests/         test lõi, vòng đời, API; fixtures/ (5 báo cáo mẫu), du_lieu.py (sinh lô cho test)
```

## Kiểm thử

```bash
pip install -e "contractgate[dev]"
cd contractgate && pytest        # không cần Docker, < 10 giây
```

`tests/test_architecture.py` kiểm: lõi không import thư viện kho/mạng/giao diện; ContractGate không import thành phần
nào khác của repo (`cgdemo`, `cdc_ingest`, `cgbench`) hay `psycopg`; không có câu SQL ghi/xóa/sửa dữ liệu ngoài sổ sách
SQLite của chính nó; không có công cụ demo (gửi lô, sửa nguồn, reset).
