# Kịch bản trình bày ContractGate (khoảng 8 phút)

Theo mục 16 của `SPEC.md`. Mỗi bước ghi: **bấm gì**, **chỉ vào đâu**, **nói gì**.

Ba thứ trên màn hình, ghi rõ ở mỗi bước đang bấm ở đâu:
- **Điều khiển demo** (cổng 8010): đóng vai bên ngoài ContractGate — ứng dụng nguồn gửi lô, đội nguồn sửa dữ liệu,
  Reset, và bảng đối chiếu với đáp án thật. Thanh tiêu đề màu xám.
- **ContractGate** (cổng 8000): khu xem (Chạy bước kiểm, Từng bước/Tự động, báo cáo, nhật ký) và khu duyệt (Ghi chú, Thả).
- **Superset**: dashboard người dùng báo cáo nhìn thấy.

## Chuẩn bị (trước giờ trình bày)

```bash
cd demo && ./khoi_dong.sh       # docker compose up -d + đợi mọi container healthy, in địa chỉ
```

- Mở bốn tab: **Điều khiển demo** (http://localhost:8010), **khu xem** (http://localhost:8000), **khu duyệt**
  (http://localhost:8000/duyet) và **Superset** (http://localhost:8088/superset/dashboard/bao-cao-ban-hang/,
  đăng nhập `admin`/`admin`).
- Phóng to trình duyệt 125% để hội đồng đọc được chữ.
- Chạy thí nghiệm từ trước (`python -m cgbench timeline`) và mở sẵn `bench/results/timeline_summary.md`.

## 1. Reset, chế độ Từng bước (30 giây)

- **Bấm:** ở khu xem chọn **Từng bước**; sang Điều khiển demo bấm **Reset demo** (chờ khoảng 30 giây).
- **Chỉ:** khu xem có các chấm xanh (5 lô khởi tạo) và vạch ┃ mốc đã kiểm; năm thẻ báo cáo đều ✅.
- **Nói:** "Pipeline thật: ứng dụng nguồn ghi đơn vào Postgres, Debezium đọc WAL, mỗi lô thành đúng một snapshot
  Iceberg. Trang Điều khiển demo đóng vai ứng dụng và đội nguồn, nằm ngoài ContractGate. ContractGate vừa học profile
  từ dữ liệu đang có (5 lô) và đặt mốc đã kiểm; nó không xóa hay ghi dữ liệu nào."

## 2. Lô bình thường (45 giây)

- **Bấm:** Điều khiển demo → **Lô bình thường**. Ở khu xem chờ chấm viền đứt "chưa kiểm" xuất hiện (3–5 giây), rồi
  **Chạy bước kiểm ▶**.
- **Chỉ:** nhật ký B1 → B3 (không có drift) → B7 → B9; Superset (tự làm mới 10 giây) có thêm một ngày ở "Số đơn theo ngày".
- **Nói:** "Lô sạch thì đi thẳng, không có gì bị giữ."

## 3. Đổi đơn vị, chưa kiểm (45 giây)

- **Bấm:** Điều khiển demo → **Đổi đơn vị** (backend lỗi: price và discount nhân 1000). Chờ snapshot mới hiện xám
  "chưa kiểm" ở khu xem. **Chưa bấm kiểm.**
- **Chỉ:** Superset vẫn hiện số cũ; ở Điều khiển demo, thẻ "Doanh thu theo ngày" có dòng **"Nếu không có ContractGate"**
  đã đỏ, sai cỡ 1000 lần.
- **Nói:** "Superset không bao giờ đọc snapshot chưa kiểm: báo cáo chỉ được xuất tại mốc đã kiểm."

## 4. Chạy bước kiểm (1 phút)

- **Bấm:** khu xem → **Chạy bước kiểm ▶**.
- **Chỉ:** Doanh thu ⏸ **Tạm giữ**, Đơn giá trị cao ⚠️ **Cảnh báo**, **Tỉ lệ khuyến mãi vẫn ✅ dù có dùng `price`**.
  Superset: Doanh thu giữ số cũ, cột `_trang_thai` ghi "Tạm giữ".
- **Nói:** "ContractGate không chạy lại báo cáo để quyết định. Nó đọc câu SQL: `AVG(discount / price)` có hai vế
  cùng nhân 1000 trên cùng dòng nên triệt tiêu; còn `SUM(price)` trộn đơn cũ và đơn mới nên sai."

## 5. Xem giải thích (1 phút)

- **Bấm:** sang **khu duyệt**, hồ sơ "Đổi đơn vị" → **Xem giải thích**.
- **Chỉ:** bằng chứng (trung vị mới / trung vị profile ≈ 1000); trace từng báo cáo với mã luật (U1 → U2 → U8;
  U1 → U7; U1 → U4 → U2b). Sang Điều khiển demo, bảng so sánh của hồ sơ: **B1 giữ 5 (oan 3), B4 giữ 3 (oan 1),
  ContractGate giữ 2 (oan 0, lọt 0)** (tính bằng đáp án thật, nên nằm ở demo chứ không ở ContractGate).
- **Nói:** "Lineage cột thông thường giữ cả Tỉ lệ khuyến mãi vì nó *dùng* price. Khác biệt của khóa luận là
  luật theo **phép toán** trên lineage."

## 6. Thêm 2 lô bình thường (45 giây)

- **Bấm:** Điều khiển demo → **Lô bình thường** hai lần (đợi chấm mới ở khu xem sau mỗi lần), rồi **Chạy bước kiểm ▶**.
- **Chỉ:** Số đơn cập nhật; Doanh thu **vẫn ghim**, thẻ ghi **"thiếu 3 lô"**.
- **Nói:** "Hồ sơ chưa xử lý thì báo cáo hold không bao giờ nhảy sang snapshot sai."

## 7. Tab Bên trong (30 giây)

- **Bấm:** tab **Bên trong**.
- **Chỉ:** dòng trong `pins` (doanh_thu_ngay, hold, snapshot cũ, `[1]`), `incidents` (unit_change, khan, cho_duyet),
  danh sách snapshot Iceberg cha → con.
- **Nói:** "Sổ sách nằm trong SQLite riêng, không ghi vào Iceberg hay Postgres nguồn. Thứ bị giữ là con trỏ
  snapshot của từng báo cáo, không phải dữ liệu: `raw.orders` vẫn nhận mọi lô."

## 8. Lỗi thật: đội nguồn sửa, hệ thống tự kiểm lại (1 phút 30 giây)

- **Bấm:** mở **khu duyệt**. Hồ sơ "Đổi đơn vị" có **dòng nghi lỗi** (mã đơn, `price` đang bị nhân 1000).
  Gõ ghi chú "Đã liên hệ đội nguồn, bên đó xác nhận lỗi" → **Lưu ghi chú**.
- **Nói:** "Người vận hành là data engineer, không có quyền ghi vào database của ứng dụng. ContractGate **không sửa dữ
  liệu**, không có nút sửa. Ghi chú chỉ lưu lại việc đã liên hệ; báo cáo vẫn bị giữ."
- **Bấm:** sang **Điều khiển demo**, khung "Mô phỏng đội nguồn", chọn hồ sơ → **Sửa một phần**. Ở khu xem chờ chấm
  mới (CDC), rồi **Chạy bước kiểm ▶**.
- **Chỉ:** Doanh thu **vẫn ⏸**; nhật ký B8: "73/146 dòng đã sạch … 73 dòng vẫn lỗi → vẫn giữ", dù snapshot mới xanh (sạch).
- **Nói:** "Máy kiểm dữ liệu thật, không tin lời báo 'đã sửa xong': phần thay đổi sạch chưa có nghĩa là dòng lỗi cũ đã sửa."
- **Bấm:** Điều khiển demo → **Mô phỏng đội nguồn: Sửa** → chờ chấm mới → khu xem **Chạy bước kiểm ▶**.
- **Chỉ:** nhật ký B8 "mọi dòng nghi lỗi đã sạch … → tự đóng"; Doanh thu ✅; ở Điều khiển demo dòng "ContractGate cho
  xem" **bằng đáp án thật**; khu duyệt: hồ sơ ở "Đã đóng gần đây — đã tự đóng ở lô X: dữ liệu nguồn đã sạch". Không ai
  bấm thả.

## 8b. Không phải lỗi: Thả (45 giây)

- **Bấm:** Điều khiển demo → **Trạng thái mới** → chờ chấm → khu xem **Chạy bước kiểm ▶** (Đơn theo trạng thái ⚠️).
- **Bấm:** khu duyệt, hồ sơ "Giá trị mới" → **Thả: dữ liệu đúng** → hộp xác nhận ("Chỉ bấm khi đã xác nhận với đội nguồn
  rằng đây không phải lỗi…"), ghi lý do "Đội nguồn xác nhận chủ động thêm trạng thái hoàn một phần" → **Xác nhận thả**.
- **Chỉ:** báo cáo cập nhật ngay, hết cờ; tab **Bên trong** → `profiles`: `status` có `HOAN_MOT_PHAN`.
- **Nói:** "Thả bắt buộc có lý do. Nếu ý nghĩa cột đã đổi, chủ báo cáo cần tự sửa SQL."

## 9. Null tăng vọt (45 giây)

- **Bấm:** Điều khiển demo → **Null tăng**, chờ snapshot, khu xem **Chạy bước kiểm ▶**.
- **Chỉ:** mọi báo cáo ✅, nhưng có hồ sơ mức **Thấp** ở khu duyệt.
- **Nói:** "Không báo cáo nào dùng `customer_email`, nên không giữ gì (Z3/G1). Nhưng **mọi drift đều có hồ sơ**:
  đội dữ liệu vẫn biết nguồn đang hỏng."

## 10. Thí nghiệm dòng thời gian (45 giây)

- **Mở:** `bench/results/timeline_summary.md` (bảng W0, W1, S, D của P0–P3b) và một đường cong độ nhạy, ví dụ
  `bench/results/timeline_ti_le_bao_cao_dung_cot_drift.png`.
- **Nói:** kết quả mặc định là **cận trên** (giả định bộ phát hiện tốt); phần lợi riêng của bộ luật so với lineage cột ở
  mức vừa phải (P3b − P3). Số độ chính xác bộ luật (mục 13.1) ở `bench/results/rules_summary.md`:
- **Nói:** "Trên 22 truy vấn TPC-H và 40 báo cáo mẫu, 6 138 ca, với nhãn chuẩn: ContractGate **lọt 0%, 0 vi phạm an
  toàn**, chặn oan 19% theo dữ liệu (1,9% theo cấu trúc), so với B4 lineage cột 23% (7,4%), B3 57%, B1 88%.
  Tập kiểm thử giữ riêng, chạy sau khi đóng băng bộ luật bằng tag `rules-frozen`: chặn oan 2,3% so với 14% của B4.
  Khi dùng bộ phát hiện drift thật, cả hệ thống lọt khoảng 59%, vì bộ phát hiện theo trung vị không thấy drift
  chỉ chạm 10% đơn của lô. Đây là hướng phát triển."

## Nếu có sự cố khi trình bày

- **Báo lỗi ghi Iceberg (500):** lỗi khóa catalog (L12) đã sửa bằng catalog JDBC trên Postgres (`NOTES.md`). Nếu vẫn
  gặp: `docker compose logs iceberg-rest catalog-db`, rồi `docker compose restart iceberg-rest`; CDC tự ghi lại các sự
  kiện còn tồn.

- Snapshot không xuất hiện sau khi gửi lô: `docker compose logs cdc`; dòng trạng thái của Điều khiển demo báo CDC.
- Cần làm lại nhanh: **Reset demo** ở Điều khiển demo (khoảng 30 giây).
- Mô phỏng đội nguồn mà chưa thấy chấm mới: CDC gom sự kiện 3 giây rồi mới ghi; đợi thêm rồi bấm kiểm.
- Dự phòng không có Docker: `cd contractgate && pytest -k "matrix or gate_memory" -v` chứng minh ma trận kết luận và
  vòng kiểm trên bộ nhớ.
