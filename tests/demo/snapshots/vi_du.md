# Ví dụ cửa hàng: số liệu sinh từ code (`python -m demo vi-du`)

Cửa hàng 3.000 đơn sau lô 1; giá lưu theo nghìn đồng. Số liệu chạy qua sản phẩm thật (`ContractGate`, `RulesDetector`); cột đáp án chỉ demo biết. `cb_branch` giữ số của lô 0 cho báo cáo đọc cột lỗi. `gate_policy` dùng `clean_policy: {new_value: drop, unit: revert_event}`.

## (a) Trạng thái mới: 60 đơn trả hàng bị ghi thành `PENDING_REFUND` (tổng 3.000 đơn)

Sự cố bộ phát hiện mở ở lô 1: `status@1`.

| Báo cáo | Đáp án | Chỉ cảnh báo | cb_branch | gate_revert_event | gate_policy | Chế độ (revert_event / policy) | Nhãn của cổng (gate_policy) |
|---|---|---|---|---|---|---|---|
| Số đơn | 3.000 | 3.000 | 3.000 | 3.000 | 3.000 | full / full | — |
| Khách mới (số đơn) | 340 | 340 | 340 | 340 | 340 | full / full | — |
| Doanh thu thuần (nghìn đồng) | 846.000 | 864.000 | 834.000 | 864.000 | 846.000 | clean / clean | Đã loại 60 dòng nghi lỗi ở status khỏi phép tính. Khoảng theo các cách hiểu: [846.000; 864.000]. |
| Tỉ lệ hoàn tiền | 6,00% | 4,00% | 4,14% | 4,00% | 4,08% | clean / clean | Đã loại 60 dòng nghi lỗi ở status khỏi phép tính. Khoảng theo các cách hiểu: [0,04; 0,06]. |
| Số đơn hủy | 120 | 120 | 120 | 120 | 120 | clean / clean | Đã loại 60 dòng nghi lỗi ở status khỏi phép tính. Khoảng theo các cách hiểu: [120; 180]. |

Nhãn của gate_revert_event ở `doanh_thu_thuan`: Số theo dữ liệu trước sự cố: đã hoàn tác 60 dòng nghi lỗi ở status. Nếu tính theo các cách hiểu khác: [846.000; 864.000].

Nhãn của gate_revert_event ở `ti_le_hoan_tien`: Số theo dữ liệu trước sự cố: đã hoàn tác 60 dòng nghi lỗi ở status. Nếu tính theo các cách hiểu khác: [0,04; 0,06].

Nhãn của gate_revert_event ở `so_don_huy`: Số theo dữ liệu trước sự cố: đã hoàn tác 60 dòng nghi lỗi ở status. Nếu tính theo các cách hiểu khác: [120; 180].

## (b) Đổi đơn vị giá: 60 đơn (2%) sửa giá giảm 10%, giá mới bị ghi theo đồng thay vì nghìn đồng

Sự cố bộ phát hiện mở ở lô 1: `price@1`.

| Báo cáo | Đáp án | Chỉ cảnh báo | cb_branch | gate_revert_event | gate_policy | Chế độ (revert_event / policy) | Nhãn của cổng (gate_policy) |
|---|---|---|---|---|---|---|---|
| Số đơn | 3.000 | 3.000 | 3.000 | 3.000 | 3.000 | full / full | — |
| Khách mới (số đơn) | 340 | 340 | 340 | 340 | 340 | full / full | — |
| Doanh thu thuần (nghìn đồng) | 862.200 | 17.046.000 | 834.000 | 864.000 | 864.000 | clean / clean | Số theo dữ liệu trước sự cố: đã hoàn tác 60 dòng nghi lỗi ở price. Nếu tính theo các cách hiểu khác: [862.200; 17.046.000]. |
| Tỉ lệ hoàn tiền | 4,00% | 4,00% | 4,00% | 4,00% | 4,00% | full / full | — |
| Số đơn hủy | 120 | 120 | 120 | 120 | 120 | full / full | — |
