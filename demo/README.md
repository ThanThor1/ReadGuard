# Demo: dựng lại toàn bộ hệ thống từ đầu

Folder này chứa mọi thứ để trình bày ContractGate trong một kiến trúc thật, và **chỉ để demo**: hạ tầng Docker,
Superset, ứng dụng nguồn giả lập, đội nguồn giả lập, nút Reset, đáp án `truth` để đối chiếu, kịch bản trình bày.
ContractGate (`../contractgate/`) không biết folder này tồn tại; demo dùng nó như một dịch vụ bên ngoài.

```bash
cd demo
cp .env.example .env
./khoi_dong.sh          # = docker compose up -d --wait, rồi in địa chỉ
```

| Địa chỉ | Là gì | Thuộc |
|---|---|---|
| http://localhost:8000/ | Khu xem: dòng thời gian, báo cáo, nhật ký, **Chạy bước kiểm**, Từng bước / Tự động | ContractGate |
| http://localhost:8000/duyet | Khu duyệt: dòng nghi lỗi, ghi chú, **Thả** | ContractGate |
| http://localhost:8010/ | **Điều khiển demo**: gửi lô, mô phỏng đội nguồn, Reset, đối chiếu với đáp án thật, bảng B1 / B4 / ContractGate | demo |
| http://localhost:8088/superset/dashboard/bao-cao-ban-hang/ | Dashboard "Báo cáo bán hàng" (`admin` / `admin`) | demo |

Tắt: `docker compose down` (giữ dữ liệu; thêm `-v` để xóa sạch). Tên project Docker là `contractgate-demo`.

## Các service

| Service | Từ đâu | Vai trò |
|---|---|---|
| `postgres` | `ha_tang/postgres/init.sql` | Database nguồn `shop` (CDC theo dõi) và `truth` (bản sạch, chỉ demo đọc) |
| `minio`, `catalog-db`, `iceberg-rest`, `trino` | `ha_tang/` | Kho Iceberg (REST catalog + MinIO), Trino |
| `cdc` | `../cdc/` | Bộ nạp CDC: WAL Postgres → `raw.orders`, mỗi lô một snapshot |
| `superset` | `ha_tang/superset/` | Dashboard đọc `bao_cao.*` |
| `demo-seed` | `Dockerfile` (`python -m cgdemo seed`) | Chạy một lần: nguồn rỗng thì gửi 5 lô bình thường, chờ CDC, rồi kết thúc |
| `contractgate` | `../contractgate/` | ContractGate, gắn `config/` (contract + 5 báo cáo mẫu). Khởi động sau `demo-seed`, tự học từ 5 lô đó |
| `demo` | `Dockerfile` (`python -m cgdemo app`) | Trang Điều khiển demo; gọi ContractGate qua HTTP trong mạng nội bộ |

## Trang Điều khiển demo (cổng 8010)

Đóng vai **những người và hệ thống bên ngoài** ContractGate:

- **Ứng dụng nguồn gửi lô** vào Postgres: Lô bình thường, Đổi đơn vị (`price`, `discount` × 1000), Trạng thái mới (30%
  đơn `HOAN_MOT_PHAN`), Null tăng (40% email NULL). ContractGate chỉ biết khi CDC tạo snapshot mới.
- **Mô phỏng đội nguồn**: chọn hồ sơ đang chờ (lấy `row_keys` qua `/api/state` của ContractGate), rồi
  **Sửa / Xóa / Sửa một phần / Sửa nhầm** ở Postgres nguồn. "Sửa một phần" và "Sửa nhầm" cố ý để báo cáo vẫn bị giữ.
- **Reset demo**: xóa Postgres nguồn và `truth`, xóa `raw.orders` và `bao_cao.*`, gửi 5 lô bình thường, chờ CDC, rồi
  gọi `POST /api/khoi-tao` của ContractGate (chỉ xóa sổ sách của nó và học lại).
- **Đối chiếu**: mỗi báo cáo ba giá trị (ContractGate cho xem / Nếu không có ContractGate / Đáp án thật, dòng lệch tô
  đỏ), dự đoán của bộ luật so với thực tế; mỗi hồ sơ một bảng B1 / B4 / ContractGate (SPEC mục 12).

Cũng làm được bằng dòng lệnh (máy chủ, sau `pip install -e "contractgate[dev]" -e "demo[dev]"`):

```bash
python -m cgdemo lo unit_change --cho       # ứng dụng nguồn gửi một lô, chờ CDC
python -m cgdemo sua-nguon 1 sua --cho      # đội nguồn sửa các dòng của hồ sơ #1
python -m cgdemo reset                      # Reset demo
```

## Cấu trúc

```
docker-compose.yml  .env.example  khoi_dong.sh  Dockerfile (trang Điều khiển + demo-seed)
config/             contract_orders.yaml, reports.yaml, reports/*.sql: cấu hình demo gắn vào ContractGate
ha_tang/            postgres/, iceberg-rest/, trino/catalog/, superset/ (Dockerfile, bootstrap, dashboard)
src/cgdemo/
  nguon.py          bộ sinh đơn = ứng dụng nguồn giả lập; apply_source_fix = đội nguồn giả lập; reset_source
  dieu_khien.py     gửi lô, sửa nguồn, Reset, chờ CDC; gọi ContractGate qua HTTP
  truth.py          đáp án thật, đối chiếu, so sánh B1 / B4 / ContractGate
  seed.py app.py web/  __main__.py (dòng lệnh)
tests/              đơn vị (không Docker) + integration/ (toàn hệ thống, cần docker compose up -d)
docs/               KICH_BAN_TRINH_BAY.md, anh/ (ảnh dashboard, chup_man_hinh.py)
data/               (tạo khi chạy, không commit) offset và status.json của bộ nạp CDC
```

`config/` có một bản chép ở `../contractgate/tests/fixtures/` để test của sản phẩm tự đứng được; `tests/test_architecture.py`
kiểm hai bản khớp nhau, và kiểm các hàm thuần của `nguon.py` khớp bản chép `../contractgate/tests/du_lieu.py`.

## Kiểm thử

```bash
pytest                                  # đơn vị, không cần Docker
docker compose up -d && pytest -m integration    # toàn hệ thống thật, ~10 phút
# Triển khai một lệnh trên "máy sạch" (clone repo, đúng các lệnh đầu README gốc); phải dừng stack đang chạy:
docker compose down && CG_TEST_MAY_SACH=1 pytest -m may_sach; docker compose up -d
```

Test tích hợp chạy ContractGate **trong tiến trình test** (sổ sách riêng) trên kho thật, với lô và đội nguồn do
`cgdemo.dieu_khien` đóng vai. Container `contractgate` để ở chế độ Từng bước (mặc định) để không ghi chung `bao_cao.*`.

## Xử lý sự cố

| Hiện tượng | Cách xử lý |
|---|---|
| `No space left on device` khi `docker compose up` | Docker hết chỗ ở `/var/lib/docker`. Dọn `docker system prune` hoặc chuyển `data-root` sang ổ lớn hơn (xem `NOTES.md`) |
| Trino `Exited (1)` | `docker compose logs trino`; thường do thiếu RAM: tăng `mem_limit` của trino |
| `demo-seed` lỗi, `contractgate` không lên | `docker compose logs demo-seed cdc`; bộ nạp CDC cần Postgres và Trino healthy rồi mới sẵn sàng |
| Điều khiển demo báo "Bộ nạp CDC không phản hồi" | `docker compose logs cdc`; kiểm tra `data/cdc/status.json` |
| Bấm "Mô phỏng đội nguồn" mà B8 chưa tự thả | Chờ CDC tạo snapshot (chấm mới viền đứt ở khu xem) rồi **Chạy bước kiểm**; nhật ký B8 ghi còn bao nhiêu dòng lỗi |
| Dashboard Superset trống | Chờ ContractGate khởi tạo xong (khu xem không còn "Chưa khởi tạo"); dựng lại dashboard: `python ha_tang/superset/build_dashboard.py` |
| Muốn làm lại từ đầu | Nút **Reset demo** ở trang 8010, hoặc `python -m cgdemo reset` |
| Stack trước SPEC 3.3 (project `contractgate`) còn chạy, giữ cổng | `docker compose -p contractgate down` ở bất kỳ đâu (thêm `-v` để xóa volume cũ) |
