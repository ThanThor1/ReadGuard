# Ví dụ cửa hàng: số liệu sinh từ code (`python -m demo vi-du`)

Cửa hàng 3.000 đơn sau lô 1; giá lưu theo nghìn đồng. Số liệu chạy qua sản phẩm thật (`ContractGate`, `RulesDetector`); cột đáp án chỉ demo biết. `cb_branch` giữ số của lô 0 cho báo cáo đọc cột lỗi. `gate_policy` dùng `clean_policy: {new_value: drop, unit: revert_event}`.

## (a) Trạng thái mới: 60 đơn trả hàng bị ghi thành `PENDING_REFUND` (tổng 3.000 đơn)

Sự cố bộ phát hiện mở ở lô 1: `status@1`.

| Báo cáo | Đáp án | Chỉ cảnh báo | cb_branch | gate_revert_event | gate_policy | Chế độ (revert_event / policy) | Nhãn của cổng (gate_policy) |
|---|---|---|---|---|---|---|---|
| Số đơn | 3.000 | 3.000 | 3.000 | 3.000 | 3.000 | full / full | — |
| Khách mới (số đơn) | 340 | 340 | 340 | 340 | 340 | full / full | — |
| Doanh thu thuần (nghìn đồng) | 846.000 | 864.000 | 834.000 | 864.000 | 846.000 | clean / clean | Số trên dữ liệu hiện tại, loại hẳn 60 dòng nghi lỗi ở status khỏi phép tính. Nếu giữ lại và hiểu các dòng đó theo từng cách: nếu giá trị lạ thật ra là CANCELLED: 864.000 · nếu giá trị lạ thật ra là COMPLETED: 864.000 · nếu giá trị lạ thật ra là REFUNDED: 846.000 · nếu không tính các dòng nghi lỗi: 846.000 · nếu giữ nguyên dữ liệu hiện có: 864.000. |
| Tỉ lệ hoàn tiền | 6,00% | 4,00% | 4,14% | 4,00% | 4,08% | clean / clean | Số trên dữ liệu hiện tại, loại hẳn 60 dòng nghi lỗi ở status khỏi phép tính. Nếu giữ lại và hiểu các dòng đó theo từng cách: nếu giá trị lạ thật ra là CANCELLED: 0,04 · nếu giá trị lạ thật ra là COMPLETED: 0,04 · nếu giá trị lạ thật ra là REFUNDED: 0,06 · nếu không tính các dòng nghi lỗi: 0,0408163 · nếu giữ nguyên dữ liệu hiện có: 0,04. |
| Số đơn hủy | 120 | 120 | 120 | 120 | 120 | clean / clean | Số trên dữ liệu hiện tại, loại hẳn 60 dòng nghi lỗi ở status khỏi phép tính. Nếu giữ lại và hiểu các dòng đó theo từng cách: nếu giá trị lạ thật ra là CANCELLED: 180 · nếu giá trị lạ thật ra là COMPLETED: 120 · nếu giá trị lạ thật ra là REFUNDED: 120 · nếu không tính các dòng nghi lỗi: 120 · nếu giữ nguyên dữ liệu hiện có: 120. |

Nhãn của gate_revert_event ở `doanh_thu_thuan`: Số trên dữ liệu hiện tại, bỏ qua các sự kiện nghi lỗi ở status (60 dòng): dòng bị cập nhật giữ giá trị trước sự kiện, dòng mới chưa được tính. Nếu không bỏ qua mà hiểu các dòng đó theo từng cách: nếu giá trị lạ thật ra là CANCELLED: 864.000 · nếu giá trị lạ thật ra là COMPLETED: 864.000 · nếu giá trị lạ thật ra là REFUNDED: 846.000 · nếu không tính các dòng nghi lỗi: 846.000 · nếu giữ nguyên dữ liệu hiện có: 864.000.

Nhãn của gate_revert_event ở `ti_le_hoan_tien`: Số trên dữ liệu hiện tại, bỏ qua các sự kiện nghi lỗi ở status (60 dòng): dòng bị cập nhật giữ giá trị trước sự kiện, dòng mới chưa được tính. Nếu không bỏ qua mà hiểu các dòng đó theo từng cách: nếu giá trị lạ thật ra là CANCELLED: 0,04 · nếu giá trị lạ thật ra là COMPLETED: 0,04 · nếu giá trị lạ thật ra là REFUNDED: 0,06 · nếu không tính các dòng nghi lỗi: 0,0408163 · nếu giữ nguyên dữ liệu hiện có: 0,04.

Nhãn của gate_revert_event ở `so_don_huy`: Số trên dữ liệu hiện tại, bỏ qua các sự kiện nghi lỗi ở status (60 dòng): dòng bị cập nhật giữ giá trị trước sự kiện, dòng mới chưa được tính. Nếu không bỏ qua mà hiểu các dòng đó theo từng cách: nếu giá trị lạ thật ra là CANCELLED: 180 · nếu giá trị lạ thật ra là COMPLETED: 120 · nếu giá trị lạ thật ra là REFUNDED: 120 · nếu không tính các dòng nghi lỗi: 120 · nếu giữ nguyên dữ liệu hiện có: 120.

## (b) Đổi đơn vị giá: 60 đơn (2%) sửa giá giảm 10%, giá mới bị ghi theo đồng thay vì nghìn đồng

Sự cố bộ phát hiện mở ở lô 1: `price@1`.

| Báo cáo | Đáp án | Chỉ cảnh báo | cb_branch | gate_revert_event | gate_policy | Chế độ (revert_event / policy) | Nhãn của cổng (gate_policy) |
|---|---|---|---|---|---|---|---|
| Số đơn | 3.000 | 3.000 | 3.000 | 3.000 | 3.000 | full / full | — |
| Khách mới (số đơn) | 340 | 340 | 340 | 340 | 340 | full / full | — |
| Doanh thu thuần (nghìn đồng) | 862.200 | 17.046.000 | 834.000 | 864.000 | 864.000 | clean / clean | Số trên dữ liệu hiện tại, bỏ qua các sự kiện nghi lỗi ở price (60 dòng): dòng bị cập nhật giữ giá trị trước sự kiện, dòng mới chưa được tính. Nếu không bỏ qua mà hiểu các dòng đó theo từng cách: nếu các dòng nghi lỗi bị ghi dư 1.000 lần: 862.200 · nếu các dòng nghi lỗi là đúng: 17.046.000. |
| Tỉ lệ hoàn tiền | 4,00% | 4,00% | 4,00% | 4,00% | 4,00% | full / full | — |
| Số đơn hủy | 120 | 120 | 120 | 120 | 120 | full / full | — |
