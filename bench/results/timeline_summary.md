# Thí nghiệm dòng thời gian (SPEC v2 mục 13.2)

20 seed; cấu hình mặc định: TPC-H SF 0,01, N = 200 lô (10 lô đầu học profile), 62 báo cáo (chính sách hold), 6 sự kiện drift chạm toàn bộ lô, M = 4, 10% lô có thay đổi hợp lệ, báo nhầm 10%, τ = 0,1%. Mỗi seed 11780 báo cáo-lô. Số liệu: trung bình [KTC 95%] theo seed.

## Bảng chính (cấu hình mặc định, M = 4)

W = báo cáo-lô hiện số sai **không** cờ; S = báo cáo-lô bị giữ ở số cũ khi số mới đúng; *sai kèm cờ* = hiện số sai nhưng có cờ cảnh báo; *cờ oan* = gắn cờ trong khi số mới đúng.

| Cách làm | W: sai, không cờ | S: giữ oan | Sai kèm cờ | Cờ oan | Lệch nhóm | Vi phạm an toàn |
|---|---|---|---|---|---|---|
| P0 Không chặn | 401,9 [356,3; 447,6] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |
| P1 Giữ cả bảng (kiểu WAP) | 0,0 [0,0; 0,0] | 1003,3 [897,8; 1108,8] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |
| P2 Gắn cờ theo lineage (kiểu cảnh báo) | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 401,9 [356,3; 447,6] | 478,4 [387,5; 569,2] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |
| P3 ContractGate | 0,0 [0,0; 0,0] | 479,9 [382,6; 577,2] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |
| P3a ContractGate, không nhóm | 0,0 [0,0; 0,0] | 412,4 [328,6; 496,3] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 184,6 [146,5; 222,6] | 0,0 [0,0; 0,0] |
| P3b Giữ từng báo cáo theo lineage | 0,0 [0,0; 0,0] | 545,8 [441,5; 650,1] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |

## So sánh theo cặp (cùng seed), cấu hình mặc định

| So với | Chỉ số | Hiệu TB [KTC 95%] | Có ý nghĩa | Seed lớn hơn / bằng / nhỏ hơn | p (kiểm định dấu) |
|---|---|---|---|---|---|
| P0 - P3 | W | 401.95 [356.33, 447.57] | có | 20 / 0 / 0 | 2e-06 |
| P0 - P3 | S | -479.9 [-577.21, -382.59] | có | 0 / 0 / 20 | 2e-06 |
| P1 - P3 | S | 523.4 [493.06, 553.74] | có | 20 / 0 / 0 | 2e-06 |
| P2 - P3 | S | -479.9 [-577.21, -382.59] | có | 0 / 0 / 20 | 2e-06 |
| P2 - P3 | sai_kem_co | 401.95 [356.33, 447.57] | có | 20 / 0 / 0 | 2e-06 |
| P2 - P3 | co_oan | 478.35 [387.54, 569.16] | có | 20 / 0 / 0 | 2e-06 |
| P3a - P3 | S | -67.45 [-81.6, -53.3] | có | 0 / 0 / 20 | 2e-06 |
| P3a - P3 | lech_nhom | 184.55 [146.53, 222.57] | có | 20 / 0 / 0 | 2e-06 |
| P3b - P3 | S | 65.9 [58.78, 73.02] | có | 20 / 0 / 0 | 2e-06 |

(Các cặp có hiệu bằng 0 ở mọi seed không ghi lại; xem `timeline_paired.csv`.)

## Điểm giao: lợi thế (W+S)(P1) − (W+S)(P3) theo cặp

| Đường cong | Giá trị: lợi thế TB [KTC 95%] | Điểm giao (nội suy TB) | Giá trị nhỏ nhất có KTC chạm 0 |
|---|---|---|---|
| Tỉ lệ báo cáo dùng cột bị drift | 0.1: 415.5 [393.7, 437.3]; 0.3: 319.3 [295.8, 342.8]; 0.5: 232.7 [207.0, 258.4]; 0.7: 145.8 [129.5, 162.2]; 0.9: 68.1 [51.4, 84.8] | không có trong khoảng | không có |
| Thời gian chờ sửa M (lô) | 1: 132.9 [123.5, 142.3]; 2: 263.2 [246.9, 279.6]; 4: 523.4 [493.1, 553.7]; 8: 1032.2 [974.7, 1089.6]; 15: 1883.2 [1778.1, 1988.3] | không có trong khoảng | không có |
| Tỉ lệ báo nhầm của bộ phát hiện | 0.0: 463.4 [425.5, 501.3]; 0.1: 523.4 [493.1, 553.7]; 0.2: 602.2 [571.6, 632.9]; 0.3: 679.0 [644.7, 713.3]; 0.5: 791.1 [746.5, 835.8] | không có trong khoảng | không có |

## Bảng bổ sung

### Drift chạm một phần lô (tỉ lệ đơn trong lô bị lỗi backend chạm tới)

**100% đơn trong lô bị drift.** Sự kiện bỏ sót hoàn toàn (không lô nào có nhãn): 0,0 [0,0; 0,0] / 6; lô drift không có nhãn: 0,0 [0,0; 0,0] / 24.

| Cách làm | W | S | Sai kèm cờ | Cờ oan | Vi phạm an toàn |
|---|---|---|---|---|---|
| P0 Không chặn | 401,9 [356,3; 447,6] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |
| P1 Giữ cả bảng (kiểu WAP) | 0,0 [0,0; 0,0] | 1003,3 [897,8; 1108,8] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |
| P2 Gắn cờ theo lineage (kiểu cảnh báo) | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 401,9 [356,3; 447,6] | 478,4 [387,5; 569,2] | 0,0 [0,0; 0,0] |
| P3 ContractGate | 0,0 [0,0; 0,0] | 479,9 [382,6; 577,2] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |
| P3a ContractGate, không nhóm | 0,0 [0,0; 0,0] | 412,4 [328,6; 496,3] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |
| P3b Giữ từng báo cáo theo lineage | 0,0 [0,0; 0,0] | 545,8 [441,5; 650,1] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |

**50% đơn trong lô bị drift.** Sự kiện bỏ sót hoàn toàn (không lô nào có nhãn): 1,5 [0,9; 2,1] / 6; lô drift không có nhãn: 14,1 [12,3; 15,8] / 24.

| Cách làm | W | S | Sai kèm cờ | Cờ oan | Vi phạm an toàn |
|---|---|---|---|---|---|
| P0 Không chặn | 395,4 [349,4; 441,5] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |
| P1 Giữ cả bảng (kiểu WAP) | 247,8 [197,2; 298,5] | 692,9 [596,8; 789,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |
| P2 Gắn cờ theo lineage (kiểu cảnh báo) | 249,3 [198,6; 300,1] | 0,0 [0,0; 0,0] | 146,1 [120,9; 171,3] | 318,6 [242,6; 394,5] | 16,6 [9,1; 24,1] |
| P3 ContractGate | 249,3 [198,6; 300,1] | 312,1 [231,8; 392,4] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 16,6 [9,1; 24,1] |
| P3a ContractGate, không nhóm | 249,3 [198,6; 300,1] | 281,6 [210,1; 353,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 16,6 [9,1; 24,1] |
| P3b Giữ từng báo cáo theo lineage | 249,3 [198,6; 300,1] | 349,1 [264,3; 433,9] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 16,6 [9,1; 24,1] |

**10% đơn trong lô bị drift.** Sự kiện bỏ sót hoàn toàn (không lô nào có nhãn): 5,8 [5,6; 6,0] / 6; lô drift không có nhãn: 23,8 [23,6; 24,0] / 24.

| Cách làm | W | S | Sai kèm cờ | Cờ oan | Vi phạm an toàn |
|---|---|---|---|---|---|
| P0 Không chặn | 364,6 [319,4; 409,8] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |
| P1 Giữ cả bảng (kiểu WAP) | 361,5 [314,5; 408,5] | 287,2 [188,9; 385,5] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |
| P2 Gắn cờ theo lineage (kiểu cảnh báo) | 361,9 [315,6; 408,3] | 0,0 [0,0; 0,0] | 2,6 [-0,2; 5,4] | 201,7 [130,1; 273,3] | 0,0 [0,0; 0,0] |
| P3 ContractGate | 361,8 [315,2; 408,4] | 206,7 [132,9; 280,4] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |
| P3a ContractGate, không nhóm | 361,9 [315,6; 408,3] | 188,8 [121,6; 256,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |
| P3b Giữ từng báo cáo theo lineage | 361,8 [315,2; 408,4] | 219,6 [141,5; 297,6] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |

### Trộn chính sách: nửa báo cáo hold, nửa warn (chọn theo seed)

| Cách làm | W | S | Sai kèm cờ | Cờ oan | Lệch nhóm |
|---|---|---|---|---|---|
| P0 Không chặn | 401,9 [356,3; 447,6] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |
| P1 Giữ cả bảng (kiểu WAP) | 0,0 [0,0; 0,0] | 1003,3 [897,8; 1108,8] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |
| P2 Gắn cờ theo lineage (kiểu cảnh báo) | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 401,9 [356,3; 447,6] | 478,4 [387,5; 569,2] | 0,0 [0,0; 0,0] |
| P3 ContractGate | 0,0 [0,0; 0,0] | 258,8 [205,2; 312,3] | 177,9 [151,6; 204,2] | 195,4 [154,7; 236,2] | 0,0 [0,0; 0,0] |
| P3a ContractGate, không nhóm | 0,0 [0,0; 0,0] | 203,6 [159,6; 247,6] | 205,9 [181,4; 230,4] | 208,8 [166,1; 251,6] | 159,7 [127,7; 191,6] |
| P3b Giữ từng báo cáo theo lineage | 0,0 [0,0; 0,0] | 292,6 [232,2; 352,9] | 177,9 [151,6; 204,2] | 227,6 [185,9; 269,2] | 0,0 [0,0; 0,0] |

P1 và P2 không dùng chính sách chủ báo cáo (P1 luôn giữ, P2 luôn gắn cờ) nên không đổi so với bảng chính.

### Độ bền theo quy mô dữ liệu: SF 0,1 so với SF 0,01 (cấu hình mặc định, cùng seed [1, 2, 3, 4, 5])

| Cách làm | W SF 0,01 | W SF 0,1 | S SF 0,01 | S SF 0,1 |
|---|---|---|---|---|
| P0 Không chặn | 408,0 [310,1; 505,9] | 420,8 [313,9; 527,7] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |
| P1 Giữ cả bảng (kiểu WAP) | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 959,2 [636,0; 1282,4] | 946,4 [630,1; 1262,7] |
| P2 Gắn cờ theo lineage (kiểu cảnh báo) | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] |
| P3 ContractGate | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 468,8 [184,0; 753,6] | 456,0 [178,6; 733,4] |
| P3a ContractGate, không nhóm | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 400,8 [153,7; 647,9] | 388,0 [148,1; 627,9] |
| P3b Giữ từng báo cáo theo lineage | 0,0 [0,0; 0,0] | 0,0 [0,0; 0,0] | 532,8 [226,9; 838,7] | 520,0 [221,5; 818,5] |

| Phần giảm S so với P1 | SF 0,01 | SF 0,1 |
|---|---|---|
| Cơ chế giữ: S(P1) − S(P3b) | 426,4 [364,1; 488,7] | 426,4 [364,1; 488,7] |
| Bộ luật: S(P3b) − S(P3) | 64,0 [42,6; 85,4] | 64,0 [42,6; 85,4] |

## Chỉ số phụ

- Độ trễ cổng (phát hiện + bộ luật cho 62 báo cáo, ở lô có nhãn, 511 mẫu): p50 = 40.8 ms, p95 = 53.5 ms.
- **Thời gian khôi phục không đưa vào bảng chính:** trong thiết lập này nó luôn bằng 0 với mọi cách làm, vì lô sửa khôi phục toàn bộ dữ liệu và mô phỏng gỡ ghim (hoặc bỏ cờ) ngay ở chính lô sửa, trước khi hiển thị; không có độ trễ duyệt lại hay kiểm lại nào được mô hình hóa. Giá trị vẫn ghi trong `timeline_runs.csv` (cột `khoi_phuc_tb`).

Biểu đồ: timeline_ti_le_bao_cao_dung_cot_drift.png, timeline_thoi_gian_cho_sua_M.png, timeline_ti_le_bao_nham.png. Thời gian tổng hợp/chạy: 0 giây.

## Nhận xét

1. **Phần lớn lợi ích đến từ cơ chế giữ riêng từng báo cáo, không phải từ bộ luật.** So với P1, P3 giảm S trung bình
   523 báo cáo-lô. Trong đó 457 (87%) đã có ở P3b (giữ riêng từng báo cáo theo lineage cột); bộ luật thêm 66 (13%).
   Hiệu P3b − P3 = 65,9 [58,8; 73,0], 20/20 seed cùng chiều (kiểm định dấu p ≈ 2·10⁻⁶): có ý nghĩa thống kê nhưng nhỏ.
   Tỉ lệ này giữ nguyên ở SF 0,1 (5 seed: cơ chế 426,4, bộ luật 64,0 ở cả hai quy mô).
2. **Nhóm nhất quán có giá:** P3 giữ oan nhiều hơn P3a 67,5 [53,3; 81,6] báo cáo-lô (+16%), đổi lại lệch nhóm từ 184,6
   về 0. Khi trộn chính sách, nhóm vẫn đưa lệch nhóm về 0 (P3a: 159,7) với giá +55 S.
3. **Không có điểm giao trong khoảng đã quét** (drift chạm toàn bộ lô): lợi thế (W+S) của P3 so với P1 dương ở mọi giá trị,
   KTC 95% không chạm 0. Lợi thế giảm gần tuyến tính theo tỉ lệ báo cáo dùng cột bị drift (415 ở 10% → 68 ở 90%), ngoại
   suy chạm 0 quanh 100%; tăng theo M và theo tỉ lệ báo nhầm.
4. **Drift chạm một phần lô là điểm yếu lớn nhất, và nó thuộc về bộ phát hiện, không phải cơ chế giữ:**
   - 50% đơn bị chạm: bộ phát hiện bỏ sót hoàn toàn 1,5/6 sự kiện và 14,1/24 lô drift. W của mọi cách có cổng là
     248–249 so với 395 của P0, tức chỉ chặn được khoảng 37% số sai.
   - 10% đơn bị chạm: bỏ sót 5,8/6 sự kiện, 23,8/24 lô. W của mọi cách có cổng gần bằng P0 (361–362 so với 365), trong
     khi P1, P3, P3b vẫn giữ oan 207–287 (do báo nhầm): **các cổng gần như không có ích mà vẫn có giá**.
   - Ở 50%, P3 có **16,6 vi phạm an toàn** (lần trước 0, vì drift luôn chạm toàn bộ lô). Đã kiểm seed 2: bộ phát hiện chỉ
     gắn nhãn `l_extendedprice` với k = 100 (thật là 1000), bỏ sót `o_totalprice` cũng bị nhân; các báo cáo chỉ dùng
     `o_totalprice` (T04, T09, T13…) được kết luận Không sai theo G1 trong khi thật ra sai. Bộ luật đúng với nhãn nó nhận;
     lỗi là **nhãn thiếu cột**. P2 và P3b cũng có đúng 16,6 vi phạm vì cùng dựa vào nhãn đó.
5. **Báo nhầm làm hại cả P3:** từ 0% lên 50% báo nhầm, S của P3 tăng 277 → 1361 (P1: 740 → 2152). Một nhãn "đổi đơn vị"
   giả trên cột tiền khiến bộ luật kết luận Sai cho mọi báo cáo tổng tiền; ContractGate chỉ giữ ít hơn giữ cả bảng.
6. **Độ bền theo quy mô:** SF 0,1 (5 seed) cho W, S gần như SF 0,01 cùng seed (P3: S 456 so với 469; P1: 946 so với 959);
   kết luận không đổi. KTC ở 5 seed rộng hơn ở 20 seed.

## Đánh đổi giữa P2 (gắn cờ) và P3 (giữ)

Không có bên thắng hẳn; hai cách đổi loại lỗi này lấy loại lỗi khác (cấu hình mặc định, mỗi seed 11 780 báo cáo-lô):

| | P2 Gắn cờ theo lineage | P3 ContractGate |
|---|---|---|
| Người xem thấy số **sai** (kèm cờ) | 401,9 | 0 |
| Người xem thấy **cờ oan** trên số đúng | 478,4 | 0 |
| Người xem thấy **số cũ** khi số mới đúng (S) | 0 | 479,9 |
| Số **sai không cờ** (W) | 0 | 0 |

- P2 hợp với nơi người xem cần số mới ngay và chịu đọc cờ (vận hành theo giờ); rủi ro là số sai vẫn được dùng nếu cờ bị
  bỏ qua, và cờ oan nhiều (54% số cờ là oan) làm người xem quen bỏ qua cờ.
- P3 hợp với nơi số sai có hậu quả (tài chính, báo cáo cho lãnh đạo); giá là 480 báo cáo-lô hiện số cũ (đều có nhãn
  "Tạm giữ, tính đến lô X").
- Cấu hình trộn chính sách cho thấy hai cách kết hợp được theo từng báo cáo: P3 trộn có S 258,8, sai kèm cờ 177,9, cờ oan
  195,4, lệch nhóm 0. Mỗi chủ báo cáo chọn hold hay warn là chọn điểm trên đánh đổi này.

## Giới hạn của thí nghiệm (giả định có lợi cho ContractGate)

1. **Bảng chính dùng drift chạm toàn bộ lô**, nên bộ phát hiện bắt 100% sự kiện và W = 0 cho mọi cách có cổng. Với drift
   một phần (bảng bổ sung), lợi thế về W gần như mất.
2. **Bộ phát hiện chỉ báo nhầm ở lô có thay đổi hợp lệ**, với xác suất cố định, và nhãn nhầm luôn là "đổi đơn vị k = 10
   trên `l_extendedprice`". Báo nhầm thực tế có thể đa dạng hơn.
3. **Người duyệt luôn sửa đúng sau đúng M lô**, bản sửa khôi phục 100% dữ liệu, và mô phỏng gỡ ghim ngay ở lô sửa
   (nên thời gian khôi phục luôn 0). Không có sửa sai, sửa thiếu, hay quên hồ sơ.
4. **Mọi báo cáo benchmark có chính sách hold** trong bảng chính; P2 và P1 không có khái niệm chính sách. Cấu hình trộn
   cho thấy kết quả đổi đáng kể khi một nửa là warn.
5. **Nhóm nhất quán do tôi tự đặt** (`BENCH_GROUPS`, 5 nhóm, 13 báo cáo), không lấy từ dashboard thật. Giá của nhóm (S)
   và lợi ích (lệch nhóm) phụ thuộc trực tiếp vào cách ghép nhóm.
6. **Báo cáo và dữ liệu là TPC-H**: báo cáo mẫu do tôi viết để phủ các phép toán; nhiều truy vấn TPC-H lọc theo ngày
   không chạm lô drift. Tỉ lệ báo cáo dùng cột bị drift (71% trong bộ 62 báo cáo) quyết định lợi thế của giữ riêng
   (đường cong 1).
7. **Sự kiện drift không chồng nhau** (cách nhau ít nhất 17 lô) và mỗi lần chỉ một loại drift; không có drift cấu trúc.
8. **Chi phí bằng nhau cho mọi báo cáo-lô**: W và S đếm số báo cáo-lô, không có trọng số theo tầm quan trọng của báo cáo
   hay mức sai; một số sai lệch 0,2% và một số sai gấp 1000 lần tính như nhau khi vượt τ.
9. **Đáp án là kết quả trên dữ liệu sạch cùng lô**, coi thay đổi hợp lệ là đúng; chỉ số không đo việc người xem có thực sự
   bị đánh lừa hay không.
10. **SF 0,01 cho thí nghiệm chính** (SF 0,1 chỉ kiểm 5 seed ở cấu hình mặc định); không chạy trên hệ thống Iceberg thật.
