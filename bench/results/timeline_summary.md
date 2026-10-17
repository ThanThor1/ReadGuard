# Thí nghiệm dòng thời gian (SPEC v2 mục 13.2)

20 seed; cấu hình mặc định: TPC-H SF 0,01, N = 200 lô (10 lô đầu học profile), 62 báo cáo (chính sách hold), 6 sự kiện drift, M = 4, 10% lô có thay đổi hợp lệ, báo nhầm 10%, τ = 0,1%. Tổng 11780 báo cáo-lô mỗi seed. Trung bình [KTC 95%].

| Cách làm | W (sai, không cờ) | S (giữ oan) | Có cờ | Cờ oan | Lệch nhóm | Vi phạm an toàn | Khôi phục (lô) |
|---|---|---|---|---|---|---|---|
| P0 Không chặn | 401.9 [356.3, 447.6] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] |
| P1 Giữ cả bảng (kiểu WAP) | 0.0 [0.0, 0.0] | 1003.3 [897.8, 1108.8] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] |
| P2 Gắn cờ theo lineage (kiểu cảnh báo) | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] | 880.3 [751.2, 1009.4] | 478.4 [387.5, 569.2] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] |
| P3 ContractGate | 0.0 [0.0, 0.0] | 479.9 [382.6, 577.2] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] |
| P3a ContractGate, không nhóm | 0.0 [0.0, 0.0] | 412.4 [328.6, 496.3] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] | 184.6 [146.5, 222.6] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] |
| P3b Giữ từng báo cáo theo lineage | 0.0 [0.0, 0.0] | 545.8 [441.5, 650.1] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] |

## So sánh theo cặp (cùng seed), cấu hình mặc định

| So với | Chỉ số | Hiệu TB [KTC 95%] | Có ý nghĩa | Seed lớn hơn / bằng / nhỏ hơn | p (kiểm định dấu) |
|---|---|---|---|---|---|
| P0 - P3 | W | 401.95 [356.33, 447.57] | có | 20 / 0 / 0 | 2e-06 |
| P0 - P3 | S | -479.9 [-577.21, -382.59] | có | 0 / 0 / 20 | 2e-06 |
| P0 - P3 | lech_nhom | 0.0 [0.0, 0.0] | không | 0 / 20 / 0 | 1.0 |
| P1 - P3 | W | 0.0 [0.0, 0.0] | không | 0 / 20 / 0 | 1.0 |
| P1 - P3 | S | 523.4 [493.06, 553.74] | có | 20 / 0 / 0 | 2e-06 |
| P1 - P3 | lech_nhom | 0.0 [0.0, 0.0] | không | 0 / 20 / 0 | 1.0 |
| P2 - P3 | W | 0.0 [0.0, 0.0] | không | 0 / 20 / 0 | 1.0 |
| P2 - P3 | S | -479.9 [-577.21, -382.59] | có | 0 / 0 / 20 | 2e-06 |
| P2 - P3 | lech_nhom | 0.0 [0.0, 0.0] | không | 0 / 20 / 0 | 1.0 |
| P3a - P3 | W | 0.0 [0.0, 0.0] | không | 0 / 20 / 0 | 1.0 |
| P3a - P3 | S | -67.45 [-81.6, -53.3] | có | 0 / 0 / 20 | 2e-06 |
| P3a - P3 | lech_nhom | 184.55 [146.53, 222.57] | có | 20 / 0 / 0 | 2e-06 |
| P3b - P3 | W | 0.0 [0.0, 0.0] | không | 0 / 20 / 0 | 1.0 |
| P3b - P3 | S | 65.9 [58.78, 73.02] | có | 20 / 0 / 0 | 2e-06 |
| P3b - P3 | lech_nhom | 0.0 [0.0, 0.0] | không | 0 / 20 / 0 | 1.0 |

## Điểm giao: lợi thế (W+S)(P1) − (W+S)(P3) theo cặp

| Đường cong | Giá trị: lợi thế TB [KTC 95%] | Điểm giao (nội suy TB) | Giá trị nhỏ nhất có KTC chạm 0 |
|---|---|---|---|
| Tỉ lệ báo cáo dùng cột bị drift | 0.1: 415.5 [393.7, 437.3]; 0.3: 319.3 [295.8, 342.8]; 0.5: 232.7 [207.0, 258.4]; 0.7: 145.8 [129.5, 162.2]; 0.9: 68.1 [51.4, 84.8] | không có trong khoảng | không có |
| Thời gian chờ sửa M (lô) | 1: 132.9 [123.5, 142.3]; 2: 263.2 [246.9, 279.6]; 4: 523.4 [493.1, 553.7]; 8: 1032.2 [974.7, 1089.6]; 15: 1883.2 [1778.1, 1988.3] | không có trong khoảng | không có |
| Tỉ lệ báo nhầm của bộ phát hiện | 0.0: 463.4 [425.5, 501.3]; 0.1: 523.4 [493.1, 553.7]; 0.2: 602.2 [571.6, 632.9]; 0.3: 679.0 [644.7, 713.3]; 0.5: 791.1 [746.5, 835.8] | không có trong khoảng | không có |

Độ trễ cổng (phát hiện + bộ luật cho 62 báo cáo, lô có nhãn, 511 mẫu): p50 = 40.6 ms, p95 = 48.8 ms.

Biểu đồ: timeline_ti_le_bao_cao_dung_cot_drift.png, timeline_thoi_gian_cho_sua_M.png, timeline_ti_le_bao_nham.png. Thời gian chạy: 1966 giây.

## Nhận xét

1. **Phần lớn lợi ích đến từ cơ chế giữ riêng từng báo cáo, không phải từ bộ luật.** So với P1 (giữ cả bảng), P3 giảm S
   trung bình 523 báo cáo-lô. Trong đó 457 (87%) đã có ở P3b, tức giữ riêng từng báo cáo theo lineage cột; bộ luật chỉ thêm
   66 (13%). Hiệu P3b − P3 = 65,9 [58,8; 73,0], 20/20 seed cùng chiều (kiểm định dấu p ≈ 2·10⁻⁶): có ý nghĩa thống kê nhưng
   nhỏ (P3 thấp hơn P3b khoảng 12% về S).
2. **Nhóm nhất quán có giá:** P3 giữ oan nhiều hơn P3a 67,5 [53,3; 81,6] báo cáo-lô (+16%), đổi lại lệch nhóm từ 184,6 về 0.
3. **Không có điểm giao trong khoảng đã quét.** Lợi thế (W+S) của P3 so với P1 dương ở mọi giá trị; KTC 95% không chạm 0.
   Lợi thế giảm gần tuyến tính khi tỉ lệ báo cáo dùng cột bị drift tăng (415 ở 10% → 68 ở 90%); ngoại suy tuyến tính thì
   chạm 0 quanh 100%, tức khi mọi báo cáo đều dùng cột bị drift thì giữ riêng gần như không hơn giữ cả bảng. Lợi thế tăng
   theo M (tỉ lệ thuận với thời gian giữ) và theo tỉ lệ báo nhầm.
4. **Báo nhầm làm hại cả P3:** từ 0% lên 50% báo nhầm, S của P3 tăng 277 → 1361 (P1: 740 → 2152). Một nhãn "đổi đơn vị"
   giả trên cột tiền khiến bộ luật kết luận Sai cho mọi báo cáo tổng tiền, nên ContractGate không chống được báo nhầm của
   bộ phát hiện; nó chỉ giữ ít hơn giữ cả bảng.
5. **Giả định có lợi cho các cách có cổng:** drift trong mô phỏng chạm toàn bộ lô nên bộ phát hiện bắt 120/120 sự kiện và
   W = 0 cho P1–P3b. W ở đây chỉ phân biệt có cổng với không cổng. Với drift chạm một phần lô (13.1: bỏ lỡ nhiều), W của mọi
   cách có cổng sẽ tăng như nhau.
6. **P2 trông tốt nhất theo cặp (W, S)** vì định nghĩa không tính số sai có cờ vào W và không giữ gì nên S = 0. Nhưng người
   xem vẫn thấy trung bình 402 báo cáo-lô số sai (bằng W của P0) kèm cờ, và 478 báo cáo-lô bị gắn cờ oan. So sánh P3 với P2
   là đánh đổi giữa "số cũ đúng, kèm nhãn Tạm giữ" và "số mới sai, kèm cờ", không phải một bên thắng hẳn.
7. **Thời gian khôi phục = 0 với mọi cách làm**, vì mô phỏng gỡ ghim ngay ở lô sửa; chỉ số này không phân biệt được trong
   thiết lập hiện tại. Vi phạm an toàn của bộ luật = 0.
