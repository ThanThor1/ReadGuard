    git clone <địa-chỉ-repo> contractgate && cd contractgate
    cp .env.example .env
    docker compose up -d

Ba lệnh trên dựng toàn bộ hệ thống (Postgres, CDC, Iceberg REST + MinIO, Trino, Superset, dịch vụ ContractGate) trên máy
chỉ có Docker. Lần dựng đầu cần tải và build image, rồi tự khởi tạo dữ liệu seed: đợi tới khi mọi container `healthy`
(`docker compose ps`, hoặc dùng `./scripts/khoi_dong.sh` để đợi và in địa chỉ). Sau đó mở:

- **Khu xem:** http://localhost:8000/ (dòng thời gian snapshot, 5 báo cáo mẫu, nhật ký; nút gửi lô và chạy bước kiểm)
- **Khu duyệt:** http://localhost:8000/duyet (Sửa / Chấp nhận / Bỏ, luôn hỏi xác nhận trước khi ghi Postgres nguồn)
- **Superset**, dashboard "Báo cáo bán hàng": http://localhost:8088/superset/dashboard/bao-cao-ban-hang/ (`admin` / `admin`)

Tắt: `docker compose down` (giữ dữ liệu; thêm `-v` để xóa sạch). Cổng, hạn giữ N, bật/tắt khu duyệt: sửa `.env`.

# ContractGate

**Dự đoán báo cáo SQL nào bị sai khi dữ liệu nguồn drift ngữ nghĩa, bằng luật theo phép toán trên lineage cấp cột.**

ContractGate đứng giữa kho Iceberg và báo cáo. Mỗi khi bảng nguồn có snapshot mới, nó:

1. lấy phần dữ liệu thay đổi và **gắn nhãn drift** (đổi đơn vị tiền, giá trị phân loại mới, null tăng vọt, đổi cấu trúc);
2. **phân tích câu SQL** của từng báo cáo (lineage cấp cột + bộ luật U1–U10, N1–N3, Z1–Z3, G1–G3) để dự đoán báo cáo nào **thật sự bị sai**, mà không cần chạy lại báo cáo;
3. chỉ giữ lại đúng các báo cáo đó: ⏸ **Tạm giữ** (giữ kết quả ở snapshot đã kiểm) hoặc ⚠️ **Cảnh báo** (kết quả mới kèm cờ), còn lại ✅ **Bình thường**;
4. mở **hồ sơ** cho mọi drift để người duyệt **Sửa / Chấp nhận / Bỏ**. Bản sửa đi qua đúng pipeline thật rồi được kiểm lại.

Đặc tả đầy đủ: [`SPEC.md`](SPEC.md). Cú pháp đã xác minh, quyết định kỹ thuật, phiên bản, RAM đo được: [`NOTES.md`](NOTES.md).
Kịch bản trình bày 8 phút: [`docs/KICH_BAN_TRINH_BAY.md`](docs/KICH_BAN_TRINH_BAY.md).

## Kiến trúc

```
Bộ sinh đơn ──▶ Postgres 16 (nguồn) ──WAL──▶ Bộ nạp CDC (Debezium nhúng, Python)
 (pipeline/generator.py)                      (pipeline/cdc_ingest.py, container `cdc`)
                                                  │ mỗi lô = 1 câu MERGE = 1 snapshot
                                                  ▼
                          Iceberg: REST catalog + MinIO
                          ├── raw.orders          (do pipeline ghi)
                          └── bao_cao.<report_id> (do ContractGate ghi)
                                 ▲        │
                      ghi qua Trino│        │đọc qua Trino
                                 │        ▼
                          ContractGate (container `contractgate`: python -m contractgate.run)
                          sổ sách: volume cgstate · khu xem :8000/ · khu duyệt :8000/duyet
                                          │
                          Superset ◀──────┘ đọc bao_cao.* qua Trino (http://localhost:8088)
```

- **Lõi** (`src/contractgate/core/`, phần chính của khóa luận) chỉ dùng thư viện chuẩn, `sqlglot`, `pyyaml`;
  nói chuyện với kho **chỉ qua** giao diện `LakehouseAdapter` (`core/ports.py`). Luật này có test (`tests/test_architecture.py`).
- **Pipeline** (`src/contractgate/pipeline/`) đóng vai hệ thống có sẵn của công ty, không biết ContractGate tồn tại.
- **Adapter** (`src/contractgate/adapters/`): Iceberg qua Trino, bộ nhớ (cho test và benchmark), SQLite (sổ sách), Postgres nguồn (chỉ cho Sửa/Bỏ).

## Yêu cầu

| | Tối thiểu |
|---|---|
| Hệ điều hành | Linux hoặc macOS có Docker Engine ≥ 24 và Docker Compose v2 |
| Python | chỉ cần khi phát triển hoặc chạy test/benchmark: ≥ 3.11 (đã thử 3.12) |
| RAM trống | ~3,5 GB cho các container (xem `NOTES.md`) |
| Đĩa trống | ~8 GB cho image Docker (Trino 2,4 GB, Superset 1,1 GB…) |
| Cổng trống | 8000, 8080, 8088, 8181, 9000, 9001, 55432 |
| Mạng | Lần đầu cần Internet để kéo image và gói Python (benchmark tải extension `tpch` của DuckDB) |

## Chạy để phát triển (dịch vụ ContractGate ngoài container)

Dùng khi sửa mã ContractGate hoặc chạy test. Hạ tầng vẫn chạy trong Docker; dịch vụ `contractgate` trong container
phải dừng để nhường cổng 8000 và không đụng chung bảng `bao_cao.*` với bản chạy ngoài.

```bash
python3 -m venv .venv            # hoặc: uv venv --python 3.12 .venv
. .venv/bin/activate
pip install -e ".[dev]"

docker compose up -d
docker compose stop contractgate
python -m contractgate.run       # sổ sách data/cg_state.sqlite; lần đầu tự reset (~30 giây)
```

Gửi lô bằng dòng lệnh (giống nút "Lô ..." trên khu xem):

```bash
python -m contractgate.pipeline.generator normal          # normal | unit_change | new_value | null_spike
```

Tắt: `Ctrl+C` dịch vụ, rồi `docker compose down` (thêm `-v` để xóa sạch dữ liệu).

## Trang quản trị

| Khung | Nội dung |
|---|---|
| Thanh trên | Chế độ **Từng bước / Tự động** (tự gọi vòng kiểm mỗi 5 giây); nút gửi lô; **Chạy bước kiểm ▶**; **Reset** |
| Dòng thời gian | Snapshot của `raw.orders`: xanh = sạch, cam = drift, viền đứt = chưa kiểm; vạch ┃ = mốc đã kiểm |
| Báo cáo | Trạng thái, chính sách, snapshot đang dùng, số lô bị thiếu, kết quả, ba dòng đối chiếu (ContractGate cho xem / Nếu không có ContractGate / Đáp án thật), dự đoán so với thực tế, SQL |
| Khu cách ly | Hồ sơ drift: loại, mức (Khẩn/Thấp), báo cáo ảnh hưởng, **Sửa / Chấp nhận / Bỏ**, **Xem giải thích** (bằng chứng, trace từng báo cáo, bảng so sánh B1 / B4 / ContractGate) |
| Nhật ký | Từng bước B1 → B9 của vòng kiểm |
| Tab "Bên trong" | Dữ liệu thô `state`, `pins`, `incidents`, danh sách snapshot Iceberg |

API (FastAPI): `GET /api/state`, `POST /api/batch`, `POST /api/check-step`, `POST /api/auto`,
`POST /api/incidents/{id}/fix|accept|drop`, `GET /api/incidents/{id}/explain`, `GET /api/internals`, `POST /api/reset`.

## Ví dụ: một báo cáo được dự đoán ra sao

Lô mới có `price` và `discount` bị nhân 1000 (backend đổi sang đơn vị đồng):

| Báo cáo | SQL | Kết luận | Trace |
|---|---|---|---|
| Doanh thu theo ngày | `SUM(price) ... GROUP BY 1` | **Sai** → ⏸ | price của các đơn mới bị nhân 1000 (U1) → SUM(price) trộn đơn cũ và đơn mới (U2, PARTIAL) → cột đầu ra doanh_thu sai (U8) |
| Đơn giá trị cao | `COUNT(*) ... WHERE price > 1000` | **Sai** → ⚠️ | … → điều kiện price > 1000 so sánh giá trị bị nhân 1000 với ngưỡng cố định (U7) |
| Tỉ lệ khuyến mãi | `AVG(discount / price)` | **Không sai** → ✅ | … → discount / price: hai vế cùng bị nhân 1000 trên cùng dòng nên triệt tiêu (U4) → AVG gộp trên giá trị không bị ảnh hưởng (U2b) |
| Số đơn theo ngày | `COUNT(*)` | **Không sai** | báo cáo không tham chiếu cột bị drift (G1) |

Lineage cột thông thường (B4) sẽ giữ cả "Tỉ lệ khuyến mãi" vì nó dùng `price`; ContractGate thì không.

## Kiểm thử

```bash
pytest -m "not integration"      # 177 test lõi + API (TestClient) + adapter bộ nhớ, < 10 giây, không cần Docker
pytest -m integration            # 16 test trên hệ thống thật, ~10 phút (cần docker compose up -d)
# Triển khai một lệnh trên "máy sạch" (clone repo, đúng ba lệnh đầu README); phải dừng stack đang chạy:
docker compose down && CG_TEST_MAY_SACH=1 pytest -m may_sach; docker compose up -d
ruff format && ruff check
```

Ma trận kết luận bắt buộc (mục 8.3 của SPEC) nằm ở `tests/test_rules_matrix.py`; từng mã luật ở `tests/test_rules_cases.py`.

## Thí nghiệm và benchmark

Cả hai **chỉ đo lõi** nên chạy trên môi trường nhẹ: dữ liệu TPC-H và đáp án tính bằng **DuckDB trong bộ nhớ**, lõi
được gọi trực tiếp (không qua Iceberg/Trino, không cần Docker). Chỉ chạy khi bộ luật khớp tag `rules-frozen-v2`.

### Thí nghiệm dòng thời gian: W0, W1, S, D (mục 13.2, thí nghiệm chính)

```bash
python -m contractgate.bench timeline              # 20 seed + SF 0,1, ~9 phút trên 12 lõi → bench/results/timeline_*
python -m contractgate.bench timeline --seeds 1 2  # thử nhanh
```

Mô phỏng 200 lô TPC-H (SF 0,01) nạp theo `o_orderdate`, 6 sự kiện drift kéo dài tới khi được sửa sau M lô, hạn giữ N.
Cấu hình mặc định (M = 4, N = 10, **nhãn drift biết trước, báo nhầm 0%, bỏ sót 0%**, 62 báo cáo × 190 lô, 20 seed,
τ = 0,1%, trung bình [KTC 95%]). Vì giả định bộ phát hiện tốt, đây là **cận trên**:

| Cách làm | W0 sai, không cờ | W1 sai, có cờ | S giữ oan | D độ trễ | Wp (p = 0,5) | Lệch nhóm |
|---|---|---|---|---|---|---|
| P0 Không chặn | 401,9 [356,3; 447,6] | 0 | 0 | 0 | 401,9 | 0 |
| P1 Giữ cả bảng (kiểu Write-Audit-Publish) | 0 | 0 | 740,0 [715,8; 764,3] | 1 142,0 | 0 | 0 |
| P2 Gắn cờ theo lineage (vẫn hiện số mới) | 0 | 401,9 [356,3; 447,6] | 0 | 0 | 201,0 | 0 |
| P3 ContractGate | 0 | 0 | 276,6 [241,7; 311,6] | 678,6 | 0 | 0 |
| P3a ContractGate không nhóm | 0 | 0 | 227,1 [201,3; 252,8] | 629,0 | 0 | 136,4 |
| P3b Giữ từng báo cáo theo lineage cột | 0 | 0 | 330,9 [292,6; 369,1] | 732,8 | 0 | 0 |

So với P1, P3 giảm S 463,4; phần lớn đến từ **giữ theo từng báo cáo** (P1 → P3b: −409,2), **bộ luật thêm −54,2
[50,7; 57,7]** (P3b → P3): có ý nghĩa nhưng ở mức vừa phải. So với P2, P3 không hiện số sai nào (W1 = 0), đổi lại có S và D.
Không có điểm giao trong khoảng đã quét của cả năm tham số; lợi thế so với P1 về S giảm gần tuyến tính theo tỉ lệ báo cáo
dùng cột bị drift (ngoại suy về 0 quanh 100%). Khi bộ phát hiện bỏ sót, W0 của mọi cách có cổng tăng như nhau. Đường cong,
điểm giao, bảng bổ sung (drift một phần lô với bộ phát hiện thật, trộn chính sách, SF 0,1) và **giới hạn của thí nghiệm**:
`bench/results/timeline_summary.md`.

### Độ chính xác bộ luật (mục 13.1)

```bash
python -m contractgate.bench rules               # 3 seed × 33 kịch bản × 62 báo cáo, ~3 phút → bench/results/rules_*
```

Workload: 22 truy vấn TPC-H (SF 0,1) + 40 báo cáo mẫu (12 giữ riêng làm tập kiểm thử). Với nhãn chuẩn, τ = 0,1%:
ContractGate lọt 0%, chặn oan 19,1% (lineage cột 23,2%), 0 vi phạm an toàn. Chi tiết: `bench/results/rules_summary.md`.

## Cấu trúc thư mục

```
config/                contract_orders.yaml, reports.yaml
reports/               SQL của 5 báo cáo mẫu
docker/                cdc/ (Dockerfile bộ nạp), trino/ (catalog), superset/ (Dockerfile, bootstrap, dashboard)
spikes/                script xác minh kỹ thuật giai đoạn 0
src/contractgate/
  core/                LÕI: model, ports, profile, drift, lineage, rules, decide
  adapters/            iceberg_trino, memory, sqlite_state, source_pg, pipeline_ctl
  pipeline/            generator, cdc_ingest (hệ thống có sẵn)
  gate.py              vòng kiểm B1 → B8 (B9 ở publish.py)
  publish.py review.py truth.py api.py run.py service.py
  bench/               13.1 (workload, data, experiment) và 13.2 (timeline, timeline_run)
web/                   trang quản trị (HTML/CSS/JS thuần, không CDN)
tests/                 test lõi + tests/integration/
bench/results/         kết quả: rules_* (13.1), timeline_* và PNG (13.2)
```

## Xử lý sự cố

| Hiện tượng | Cách xử lý |
|---|---|
| `No space left on device` khi `docker compose up` | Docker hết chỗ ở `/var/lib/docker`. Dọn `docker system prune` hoặc chuyển `data-root` sang ổ lớn hơn (xem `NOTES.md`) |
| Trino `Exited (1)` | `docker compose logs trino`; thường do thiếu RAM: tăng `mem_limit` của trino |
| Trang quản trị báo "Bộ nạp CDC không phản hồi" | `docker compose logs cdc`; kiểm tra `data/cdc/status.json` |
| Bấm Sửa báo "CDC chưa tạo snapshot" | CDC chậm hoặc dừng. Lệnh đã chạy ở nguồn; khi CDC tạo snapshot, vòng kiểm tự nhận snapshot sửa |
| Dashboard Superset trống | Chạy `python -m contractgate.run` trước để có bảng `bao_cao.*`; dựng lại dashboard: `python docker/superset/build_dashboard.py` |
| Muốn làm lại từ đầu | Nút **Reset**, hoặc `python -m contractgate.run --reset` |
