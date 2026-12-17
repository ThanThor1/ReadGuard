# Nghiên cứu trường hợp: ReadGuard trên dữ liệu Yellow Taxi của NYC TLC

> Sinh tự động bằng `python -m demo tlc` (SPEC §22). Dữ liệu thật, **không chèn lỗi, không có đáp án**: báo cáo này không có chỉ số sai số so với đáp án. Bộ phát hiện là `SqlDetector` của sản phẩm (luật SQL ở `demo/tlc/readguard.yaml`), không dùng oracle.

## 0. Dữ liệu

| Mục | Giá trị |
|---|---|
| Nguồn | NYC Taxi & Limousine Commission, Yellow Taxi Trip Records, 2024-07 đến 2025-03 (9 file tháng) |
| Mẫu | lấy mẫu hệ thống 1/20 (dòng thứ 0, 20, 40, … của mỗi file): 1.601.772 chuyến |
| Lô | lô 0 = tháng 2024-07 (mốc bình thường); lô 1–35 mỗi lô 7 ngày từ 2024-08-01 (lô cuối 5 ngày); mỗi chuyến là một sự kiện chèn |
| Cấu hình | `demo/tlc/readguard.yaml`: giám sát `VendorID`, `payment_type` (giá trị lạ), `RatecodeID` (ô trống tăng) |
| Báo cáo | 8 hợp đồng báo cáo trong `demo/tlc/reports/` |

## 1. Thay đổi có thật trong dữ liệu (đếm trên toàn bộ dữ liệu gốc, không lấy mẫu)

| Tháng | Số chuyến | Hãng 1 | Hãng 2 | Hãng 6 | Hãng 7 | `RatecodeID` trống | Ngày đầu có hãng 6 | Ngày đầu có hãng 7 |
|---|---|---|---|---|---|---|---|---|
| 2024-07 | 3.076.856 | 717.704 | 2.359.152 | 0 | 0 | 9,1% | — | — |
| 2024-08 | 2.979.132 | 680.242 | 2.298.890 | 0 | 0 | 8,7% | — | — |
| 2024-09 | 3.632.981 | 827.157 | 2.805.715 | 109 | 0 | 13,3% | 2024-09-23 | — |
| 2024-10 | 3.833.731 | 892.962 | 2.940.694 | 75 | 0 | 10,3% | 2024-10-01 | — |
| 2024-11 | 3.646.319 | 846.540 | 2.799.556 | 223 | 0 | 10,2% | 2024-11-04 | — |
| 2024-12 | 3.668.337 | 829.242 | 2.838.451 | 414 | 230 | 8,9% | 2024-12-01 | 2024-12-16 |
| 2025-01 | 3.475.204 | 753.671 | 2.719.838 | 489 | 1.206 | 15,5% | 2025-01-01 | 2025-01-01 |
| 2025-02 | 3.577.512 | 754.990 | 2.817.772 | 330 | 4.420 | 22,6% | 2025-02-01 | 2025-02-01 |
| 2025-03 | 4.145.224 | 834.394 | 3.289.015 | 334 | 21.481 | 22,1% | 2025-03-01 | 2025-03-01 |

Từ điển dữ liệu của TLC (bản 18/03/2025) ghi `VendorID` 6 = Myle Technologies Inc, 7 = Helix: hai mã mới là **thay đổi hợp lệ của nghiệp vụ**, không phải lỗi. Mọi chuyến có `RatecodeID` trống đều có `payment_type = 0` ("Flex Fare trip"); tỉ lệ này tăng từ khoảng 9% lên hơn 22%. Từ 2025-01 file có thêm cột `cbd_congestion_fee` (phí vào khu trung tâm, áp từ 05/01/2025): đây là thay đổi lược đồ, nằm ngoài phạm vi (§22.1).

## 2. Tám báo cáo

| Báo cáo | Câu hỏi | Chủ báo cáo | Cột giám sát mà báo cáo đọc |
|---|---|---|---|
| `chuyen_gia_chuan` | Số chuyến theo biểu giá chuẩn. | Phòng vận hành | `RatecodeID` |
| `chuyen_theo_hang` | Số chuyến theo hãng cung cấp thiết bị. | Phòng vận hành | `VendorID` |
| `doanh_thu` | Tổng tiền khách trả (USD) từ 07/2024. | Phòng tài chính | — |
| `gia_moi_dam` | Cước trung bình mỗi dặm (USD). | Phòng tài chính | — |
| `so_chuyen` | Tổng số chuyến từ 07/2024. | Phòng vận hành | — |
| `thi_phan_hang_2` | Tỉ lệ chuyến do hãng mã 2 ghi. | Phòng vận hành | `VendorID` |
| `ti_le_san_bay` | Tỉ lệ chuyến theo biểu giá sân bay (JFK, Newark). | Phòng vận hành | `RatecodeID` |
| `ti_le_the` | Tỉ lệ chuyến thanh toán bằng thẻ. | Phòng tài chính | `payment_type` |

## 3. Sự cố bộ phát hiện mở (không ai thao tác)

| Sự cố | Kiểu | Lô mở | Tuần bắt đầu | Mức chắc chắn | Dòng nghi lỗi ở lô mở | Dòng nghi lỗi ở lô cuối |
|---|---|---|---|---|---|---|
| `VendorID@8` | giá trị lạ | 8 | 2024-09-19 | exact | 3 | 1.455 |
| `RatecodeID@25` | ô trống tăng | 25 | 2025-01-16 | approx | 8.707 | 104.613 |

Giá trị lạ và lô đầu tiên cổng thấy: `VendorID` = 6 ở lô 8 (tuần 2024-09-19); `VendorID` = 7 ở lô 20 (tuần 2024-12-12). Cột `payment_type` không mở sự cố nào trong 35 lô.

## 4. Quyết định của cổng theo từng báo cáo (không ai thao tác)

| Báo cáo | tau = 0,01 (hợp đồng): chế độ theo lô | tau = 0: chế độ theo lô |
|---|---|---|
| `chuyen_gia_chuan` | full 1–24 · pass 25 · pin 26–35 | full 1–24 · pin 25–35 |
| `chuyen_theo_hang` | full 1–7 · clean 8–35 | full 1–7 · clean 8–35 |
| `doanh_thu` | full 1–35 | full 1–35 |
| `gia_moi_dam` | full 1–35 | full 1–35 |
| `so_chuyen` | full 1–35 | full 1–35 |
| `thi_phan_hang_2` | full 1–7 · pass 8–35 | full 1–7 · clean 8–35 |
| `ti_le_san_bay` | full 1–24 · pin 25–35 | full 1–24 · pin 25–35 |
| `ti_le_the` | full 1–35 | full 1–35 |

## 5. So ba cách làm (chỉ số không cần đáp án)

Trên 8 báo cáo × 35 lô = 280 cặp (báo cáo, lô). "Hiện số cũ": cặp mà số đang hiện là của một lô trước. "Độ cũ": số lô giữa lô hiện tại và lô của số đang hiện. Cả ba cách làm dùng cùng danh sách sự cố.

### Ngưỡng hợp đồng (tau = 0,01), không ai thao tác

| Cách làm | Cặp bị đụng tới | Cặp hiện số cũ | Số báo cáo từng hiện số cũ | Độ cũ trung bình (lô) | Độ cũ lớn nhất (lô) |
|---|---|---|---|---|---|
| Cổng (ReadGuard) | 78 | 21 | 2 | 0,47 | 11 |
| Circuit breaker từng nhánh | 78 | 78 | 4 | 3,37 | 28 |
| Write-Audit-Publish cả bảng | 224 | 224 | 8 | 11,60 | 28 |

Chế độ của cổng: clean 28, full 202, pass 29, pin 21.

### Ngưỡng hợp đồng (tau = 0,01), người vận hành xác nhận sau 2 lô

| Cách làm | Cặp bị đụng tới | Cặp hiện số cũ | Số báo cáo từng hiện số cũ | Độ cũ trung bình (lô) | Độ cũ lớn nhất (lô) |
|---|---|---|---|---|---|
| Cổng (ReadGuard) | 12 | 3 | 2 | 0,02 | 2 |
| Circuit breaker từng nhánh | 12 | 12 | 4 | 0,06 | 2 |
| Write-Audit-Publish cả bảng | 48 | 48 | 8 | 0,26 | 2 |

Chế độ của cổng: clean 4, full 268, pass 5, pin 3.

### tau = 0, không ai thao tác

| Cách làm | Cặp bị đụng tới | Cặp hiện số cũ | Số báo cáo từng hiện số cũ | Độ cũ trung bình (lô) | Độ cũ lớn nhất (lô) |
|---|---|---|---|---|---|
| Cổng (ReadGuard) | 78 | 22 | 2 | 0,47 | 11 |
| Circuit breaker từng nhánh | 78 | 78 | 4 | 3,37 | 28 |
| Write-Audit-Publish cả bảng | 224 | 224 | 8 | 11,60 | 28 |

Chế độ của cổng: clean 56, full 202, pin 22.

## 6. Số đang hiện ở lô cuối (lô 35, tau hợp đồng, không ai thao tác)

| Báo cáo | Trên dữ liệu hiện tại | Cổng hiện | Chế độ | Circuit breaker từng nhánh hiện | Số của lô |
|---|---|---|---|---|---|
| `chuyen_gia_chuan` | 1.290.385 | 934.723 | pin | 934.723 | 24 |
| `chuyen_theo_hang` | 1.601.772 trong 4 nhóm | 1.600.317 trong 2 nhóm | clean | 409.010 trong 2 nhóm | 7 |
| `thi_phan_hang_2` | 77,637% | 77,637% | pass | 76,946% | 7 |
| `ti_le_san_bay` | 3,505% | 3,866% | pin | 3,866% | 24 |

Nhãn của cổng ở `chuyen_theo_hang`, lô 35: Số trên dữ liệu hiện tại, bỏ qua các sự kiện nghi lỗi ở VendorID (1455 dòng): dòng bị cập nhật giữ giá trị trước sự kiện, dòng mới chưa được tính. Nếu không bỏ qua mà hiểu các dòng đó theo từng cách, kết quả nằm trong [min theo từng ô; max theo từng ô].

Nhãn của cổng ở `thi_phan_hang_2`, lô 35: Số trên dữ liệu hiện tại, gồm cả 1455 dòng nghi lỗi ở VendorID: mọi cách hiểu các dòng đó cho kết quả lệch không quá mức cho phép. Kết quả theo từng cách hiểu: nếu giá trị lạ thật ra là 1: 0,776367 · nếu giá trị lạ thật ra là 2: 0,777275 · nếu không tính các dòng nghi lỗi: 0,777073 · nếu giữ nguyên dữ liệu hiện có: 0,776367 (giả định mọi dòng lỗi cùng một nghĩa)

## 7. Khi người vận hành xác nhận (sau 2 lô)

Nhật ký thao tác (`incident_actions`):

- sau lô 9: accept VendorID@8 bởi Người vận hành: Thay đổi có thật ở nguồn, không phải lỗi; đang chờ áp dụng ở lô kế tiếp
- sau lô 21: accept VendorID@8#20 bởi Người vận hành: Thay đổi có thật ở nguồn, không phải lỗi; đang chờ áp dụng ở lô kế tiếp
- sau lô 26: accept RatecodeID@25 bởi Người vận hành: Thay đổi có thật ở nguồn, không phải lỗi; đang chờ áp dụng ở lô kế tiếp

- `chuyen_theo_hang`, lô 10, chế độ full: Giá trị '6' được xác nhận hợp lệ từ lô 10. Kiểm tra SQL báo cáo có cần xử lý giá trị này không.
- `thi_phan_hang_2`, lô 10, chế độ full: Giá trị '6' được xác nhận hợp lệ từ lô 10. Kiểm tra SQL báo cáo có cần xử lý giá trị này không.
- `chuyen_gia_chuan`, lô 27, chế độ full: Thay đổi ở RatecodeID (ô trống tăng) được xác nhận hợp lệ từ lô 27. Kiểm tra SQL báo cáo có cần xử lý thay đổi này không.
- `ti_le_san_bay`, lô 27, chế độ full: Thay đổi ở RatecodeID (ô trống tăng) được xác nhận hợp lệ từ lô 27. Kiểm tra SQL báo cáo có cần xử lý thay đổi này không.

Xác nhận tác động theo chữ ký lỗi (bảng, cột, kiểu, giá trị): xác nhận mã hãng 6 không tự xác nhận mã hãng 7. Khi mã 7 xuất hiện, cổng mở sự cố dẫn xuất và người vận hành xác nhận riêng.

## 8. Đọc kết quả và giới hạn

- Đây là một nghiên cứu trường hợp, không phải thí nghiệm có đối chứng: một bộ dữ liệu, một cửa sổ thời gian, tám báo cáo do đề tài viết.
- Các thay đổi ở đây là thay đổi **hợp lệ**. Tình huống đo được là "cách ly nhầm một thay đổi hợp lệ tốn bao nhiêu cho tới khi có người xác nhận", không phải "cổng che được bao nhiêu lỗi".
- Mọi sự kiện đều là chèn, nên hoàn tác theo sự kiện trùng với loại dòng; nghiên cứu này không kiểm phần cập nhật của khung nhìn sạch.
- Sự cố ô trống tăng có mức chắc chắn `approx`, nên báo cáo nhạy với nó bị `pin` như circuit breaker; cổng không hơn ở những báo cáo đó.
- Báo cáo cộng dồn từ 07/2024 nên phần dữ liệu mới chỉ là một phần nhỏ của tổng; báo cáo theo cửa sổ thời gian sẽ nhạy hơn và ít `pass` hơn.
- Bộ phát hiện không thấy việc `total_amount` gồm thêm phí khu trung tâm từ 05/01/2025: đó là thay đổi nghĩa không có luật nào trong ba luật bắt được.
- Mốc là lô 0 cố định. Tỉ lệ ô trống của `RatecodeID` dao động 7–15% suốt năm 2024 trước khi vượt ngưỡng; một mốc trượt sẽ cho kết quả khác.
- Mẫu 1/20 làm số dòng của các nhóm hiếm rất nhỏ (mã hãng 6: vài dòng mỗi tuần); thời điểm mở sự cố trên toàn bộ dữ liệu có thể sớm hơn tối đa một lô.
