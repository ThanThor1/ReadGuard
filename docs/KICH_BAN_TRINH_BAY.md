# Kịch bản trình bày ContractGate (khoảng 8 phút)

Theo mục 16 của `SPEC.md`. Mỗi bước ghi: **bấm gì**, **chỉ vào đâu**, **nói gì**.

## Chuẩn bị (trước giờ trình bày)

```bash
docker compose up -d            # chờ trino healthy, superset /health OK
python -m contractgate.run      # mở http://localhost:8000
```

- Mở hai cửa sổ cạnh nhau: **trang quản trị** (http://localhost:8000) và **Superset**
  (http://localhost:8088/superset/dashboard/bao-cao-ban-hang/, đăng nhập `admin`/`admin`).
- Phóng to trình duyệt 125% để hội đồng đọc được chữ.
- Chạy thử benchmark từ trước (`python -m contractgate.bench`) và mở sẵn `bench/results/summary.md`.

## 1. Reset, chế độ Từng bước (30 giây)

- **Bấm:** chọn **Từng bước**, rồi **Reset** (chờ khoảng 30 giây).
- **Chỉ:** dòng thời gian có các chấm xanh (5 lô khởi tạo) và vạch ┃ mốc đã kiểm; năm thẻ báo cáo đều ✅.
- **Nói:** "Pipeline thật: bộ sinh ghi đơn vào Postgres, Debezium đọc WAL, mỗi lô thành đúng một snapshot
  Iceberg. ContractGate vừa học profile từ 5 lô bình thường và đặt mốc đã kiểm."

## 2. Lô bình thường (45 giây)

- **Bấm:** **Lô bình thường**. Chờ chấm viền đứt "chưa kiểm" xuất hiện (3–5 giây), rồi **Chạy bước kiểm ▶**.
- **Chỉ:** nhật ký B1 → B3 (không có drift) → B7 → B9; Superset (tự làm mới 10 giây) có thêm một ngày ở "Số đơn theo ngày".
- **Nói:** "Lô sạch thì đi thẳng, không có gì bị giữ."

## 3. Đổi đơn vị, chưa kiểm (45 giây)

- **Bấm:** **Đổi đơn vị** (backend lỗi: price và discount nhân 1000). Chờ snapshot mới hiện xám "chưa kiểm". **Chưa bấm kiểm.**
- **Chỉ:** Superset vẫn hiện số cũ; trên thẻ "Doanh thu theo ngày", dòng **"Nếu không có ContractGate"** đã đỏ, sai cỡ 1000 lần.
- **Nói:** "Superset không bao giờ đọc snapshot chưa kiểm: báo cáo chỉ được xuất tại mốc đã kiểm."

## 4. Chạy bước kiểm (1 phút)

- **Bấm:** **Chạy bước kiểm ▶**.
- **Chỉ:** Doanh thu ⏸ **Tạm giữ**, Đơn giá trị cao ⚠️ **Cảnh báo**, **Tỉ lệ khuyến mãi vẫn ✅ dù có dùng `price`**.
  Superset: Doanh thu giữ số cũ, cột `_trang_thai` ghi "Tạm giữ".
- **Nói:** "ContractGate không chạy lại báo cáo để quyết định. Nó đọc câu SQL: `AVG(discount / price)` có hai vế
  cùng nhân 1000 trên cùng dòng nên triệt tiêu; còn `SUM(price)` trộn đơn cũ và đơn mới nên sai."

## 5. Xem giải thích (1 phút)

- **Bấm:** trong khu cách ly, hồ sơ "Đổi đơn vị" → **Xem giải thích**.
- **Chỉ:** bằng chứng (trung vị mới / trung vị profile ≈ 1000); trace từng báo cáo với mã luật (U1 → U2 → U8;
  U1 → U7; U1 → U4 → U2b); bảng so sánh **B1 giữ 5 (oan 3), B4 giữ 3 (oan 1), ContractGate giữ 2 (oan 0, lọt 0)**.
- **Nói:** "Lineage cột thông thường giữ cả Tỉ lệ khuyến mãi vì nó *dùng* price. Khác biệt của khóa luận là
  luật theo **phép toán** trên lineage."

## 6. Thêm 2 lô bình thường (45 giây)

- **Bấm:** **Lô bình thường** hai lần (đợi chấm mới sau mỗi lần), rồi **Chạy bước kiểm ▶**.
- **Chỉ:** Số đơn cập nhật; Doanh thu **vẫn ghim**, thẻ ghi **"thiếu 3 lô"**.
- **Nói:** "Hồ sơ chưa xử lý thì báo cáo hold không bao giờ nhảy sang snapshot sai."

## 7. Tab Bên trong (30 giây)

- **Bấm:** tab **Bên trong**.
- **Chỉ:** dòng trong `pins` (doanh_thu_ngay, hold, snapshot cũ, `[1]`), `incidents` (unit_change, khan, cho_duyet),
  danh sách snapshot Iceberg cha → con.
- **Nói:** "Sổ sách nằm trong SQLite riêng, không ghi vào Iceberg hay Postgres nguồn."

## 8. Sửa hồ sơ (1 phút 15 giây)

- **Bấm:** quay lại **Tổng quan** → hồ sơ "Đổi đơn vị" → **Sửa**.
- **Chỉ:** thông báo hiện lệnh `UPDATE orders SET price = price / 1000, discount = discount / 1000 WHERE order_id IN (...)`
  chạy ở **Postgres nguồn**; nhật ký: CDC tạo snapshot sửa. Ghim **chưa** gỡ.
- **Bấm:** **Chạy bước kiểm ▶**.
- **Chỉ:** snapshot sửa được kiểm sạch → B8 gỡ ghim → Doanh thu ✅ và dòng "ContractGate cho xem" **bằng đáp án thật**.
- **Nói:** "Bản sửa đi qua đúng pipeline thật và được kiểm lại như mọi snapshot. Chỉ gỡ ghim khi snapshot sửa sạch."

## 9. Null tăng vọt (45 giây)

- **Bấm:** **Null tăng**, chờ snapshot, **Chạy bước kiểm ▶**.
- **Chỉ:** mọi báo cáo ✅, nhưng có hồ sơ mức **Thấp** (nút Sửa mờ: "không sửa được, giá trị đã mất ở nguồn").
- **Nói:** "Không báo cáo nào dùng `customer_email`, nên không giữ gì (Z3/G1). Nhưng **mọi drift đều có hồ sơ**:
  đội dữ liệu vẫn biết nguồn đang hỏng."

## 10. Benchmark (45 giây)

- **Mở:** `bench/results/summary.md`.
- **Nói:** "Trên 22 truy vấn TPC-H và 40 báo cáo mẫu, 6 138 ca, với nhãn chuẩn: ContractGate **lọt 0%, 0 vi phạm an
  toàn**, chặn oan 19% theo dữ liệu (1,9% theo cấu trúc), so với B4 lineage cột 23% (7,4%), B3 57%, B1 88%.
  Tập kiểm thử giữ riêng, chạy sau khi đóng băng bộ luật bằng tag `rules-frozen`: chặn oan 2,3% so với 14% của B4.
  Khi dùng bộ phát hiện drift thật, cả hệ thống lọt khoảng 59%, vì bộ phát hiện theo trung vị không thấy drift
  chỉ chạm 10% đơn của lô. Đây là hướng phát triển."

## Nếu có sự cố khi trình bày

- **Snapshot không xuất hiện / báo lỗi ghi Iceberg / gửi lô bị treo:** REST catalog có thể bị khóa (lỗi
  `SQLITE_BUSY` trong `docker compose logs iceberg-rest`). Chạy `docker compose restart iceberg-rest`, chờ khoảng
  10 giây; CDC tự ghi lại các sự kiện còn tồn. Nên chạy lệnh này một lần trước giờ trình bày.

- Snapshot không xuất hiện sau khi gửi lô: `docker compose logs cdc`; trang quản trị góc phải báo trạng thái CDC.
- Cần làm lại nhanh: **Reset** (khoảng 30 giây).
- Dự phòng không có Docker: `pytest -m "not integration" -k "matrix or gate_memory" -v` chứng minh ma trận kết luận và vòng kiểm trên bộ nhớ.
