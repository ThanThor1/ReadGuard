# Phân tích bổ sung ngoài kế hoạch

> **Phân tích bổ sung ngoài kế hoạch.** Không thuộc kế hoạch đã khóa (`PLAN.md`), không thay số nào của báo cáo chính; kết quả cũ, kế hoạch và hành vi mặc định của `decide_core` giữ nguyên. Sinh tự động bằng `python experiments/bo_sung.py bao_cao`.

## 0. Cách chạy

| Mục | Giá trị |
|---|---|
| Thí nghiệm chính (Việc 1, 4, 5 đọc lại) | `experiments/results/runs/`, commit `308ea61`, chạy từ 2026-11-30 19:57, SF 0,1, seed 0–29 |
| Mã của phân tích bổ sung | commit `23b34a2 2026-12-18 16:12:48 +0700` |
| Mô phỏng mới (Việc 2, 3) | `new_value_p0.3_q0.5_DWseed_resself`, `new_value_p0.3_q0.5_DWseed_r1pr0.75_resself`, `new_value_p0.3_q0.5_DWseed_r0.9pr1_resself`, `new_value_p0.3_q0.5_DWseed_r0.75pr1_resself`, `new_value_p0.3_q0.5_DWseed_r0.5pr1_resself`, `unit_k1000_p0.3_q0.5_DWseed_resself`, `unit_k1000_p0.3_q0.5_DWseed_r1pr0.75_resself`, `unit_k1000_p0.3_q0.5_DWseed_r0.9pr1_resself`, `unit_k1000_p0.3_q0.5_DWseed_r0.75pr1_resself`, `unit_k1000_p0.3_q0.5_DWseed_r0.5pr1_resself`, `null_p0.3_q0.5_DWseed_nullzero`; seed 0–29; `experiments/results_bosung/runs/` |
| Máy | x86_64, Python 3.11.15, 3 tiến trình song song, DuckDB 2 luồng mỗi tiến trình |
| Tính độ đo và bảng | 0,3 phút cho 690 file Parquet |

Diễn biến: lần chạy đầu (14:36) dừng ở 112/330 lần để giải phóng CPU, chạy tiếp lúc 15:35 (bỏ qua lần đã có). Sau khi xem kết quả đầu, định nghĩa phần dư "theo chính bộ phát hiện" được sửa (Việc 2) và 60 lần chạy của hai cấu hình precision 0,75 được chạy lại lúc 16:02. Tổng thời gian mô phỏng khoảng 46 phút.

Nhật ký mô phỏng (`results_bosung/chay.log`):

```
2026-12-18 14:36 bắt đầu, 11 cấu hình × 30 seed
14:36:36 mô phỏng: 11 cấu hình × 30 seed, còn 330 lần chạy
14:43:05   50/330, đã 6.5 phút, còn khoảng 36 phút
14:49:42   100/330, đã 13.1 phút, còn khoảng 30 phút
2026-12-18 15:35 bắt đầu, 11 cấu hình × 30 seed
15:35:42 mô phỏng: 11 cấu hình × 30 seed, còn 218 lần chạy
15:41:39   50/218, đã 6.0 phút, còn khoảng 20 phút
15:47:30   100/218, đã 11.8 phút, còn khoảng 14 phút
15:53:24   150/218, đã 17.7 phút, còn khoảng 8 phút
15:59:02   200/218, đã 23.3 phút, còn khoảng 2 phút
16:01:00   218/218, đã 25.3 phút, còn khoảng 0 phút
2026-12-18 16:01 xong mô phỏng sau 25.3 phút
2026-12-18 16:02 bắt đầu, 11 cấu hình × 30 seed
16:02:11 mô phỏng: 11 cấu hình × 30 seed, còn 60 lần chạy
16:08:03   50/60, đã 5.9 phút, còn khoảng 1 phút
16:09:15   60/60, đã 7.1 phút, còn khoảng 0 phút
2026-12-18 16:09 xong mô phỏng sau 7.1 phút
```

Lệnh:

```bash
.venv-cg/bin/python experiments/bo_sung.py chay --jobs 3   # Việc 2, 3: 330 lần mô phỏng
.venv-cg/bin/python experiments/bo_sung.py bao_cao         # tính lại từ Parquet, dựng file này
```

**Định nghĩa dùng chung.** ε = 1%. Một cặp là (báo cáo, lô) trong cửa sổ đánh giá. "Lệch quá 1%": độ lệch giữa số hiển thị và đáp án lớn hơn ε (cùng hàm độ lệch của báo cáo chính). "Hiển thị số hiện tại": chế độ full, pass hoặc warn. Can thiệp: chế độ clean, pin, hold (Ngắt lan truyền) hoặc drop (Loại bỏ bản ghi lỗi). Thống kê như Bảng 4.13: trung bình qua 30 seed, KTC 95% bootstrap theo seed (10 000 lần lặp); hiệu theo cặp seed, p của kiểm định dấu hạng Wilcoxon chính xác, hiệu chỉnh Holm trong từng bảng kiểm định. "Gộp": tổng tử số trên tổng mẫu số qua 30 seed.

## Kiểm tra: tính lại Bảng 4.13 từ Parquet

Độ lệch lớn nhất giữa số tính lại và số đã lưu, trên mọi seed, cách xử lý và độ đo: 0.0e+00 (sai không nhãn của Loại bỏ bản ghi lỗi so với sai quá ε của nó, theo quy ước của Bảng 4.4: cách này không gắn nhãn). Bảng dưới là trung bình qua 30 seed, dùng để đối chiếu với Bảng 4.13 và 4.14.

| Dạng lỗi | Cách xử lý | Độ cũ | Sai số TB | Sai quá ε | Can thiệp nhầm | Sai không nhãn | Vi phạm nhất quán |
|---|---|---|---|---|---|---|---|
| Giá trị mới | Cảnh báo | 0,00 | 2,3% | 5,4% | 0,0% | 0,0% | 0,0% |
| Giá trị mới | Ngắt lan truyền | 0,35 | 1,1% | 4,4% | 5,2% | 0,0% | 15,1% |
| Giá trị mới | Loại bỏ bản ghi lỗi | 0,00 | 0,4% | 5,1% | 40,1% | 5,1% | 0,0% |
| Giá trị mới | ReadGuard | 0,00 | 0,3% | 4,2% | 0,0% | 0,0% | 12,3% |
| Giá trị mới | Oracle | 0,02 | 0,3% | 3,9% | 0,0% | 2,3% | 13,2% |
| Thay đổi đơn vị | Cảnh báo | 0,00 | 11,1% | 13,9% | 0,0% | 0,0% | 0,0% |
| Thay đổi đơn vị | Ngắt lan truyền | 0,56 | 1,9% | 7,3% | 3,0% | 0,0% | 15,1% |
| Thay đổi đơn vị | Loại bỏ bản ghi lỗi | 0,00 | 1,0% | 12,1% | 34,4% | 12,1% | 0,0% |
| Thay đổi đơn vị | ReadGuard | 0,00 | 0,6% | 6,4% | 0,0% | 0,0% | 15,1% |
| Thay đổi đơn vị | Oracle | 0,13 | 0,6% | 6,4% | 1,2% | 0,6% | 15,1% |
| Gia tăng NULL | Cảnh báo | 0,00 | 0,5% | 6,2% | 0,0% | 0,0% | 15,1% |
| Gia tăng NULL | Ngắt lan truyền | 0,42 | 1,4% | 5,3% | 6,6% | 0,0% | 15,1% |
| Gia tăng NULL | Loại bỏ bản ghi lỗi | 0,00 | 1,3% | 15,2% | 39,6% | 15,2% | 0,0% |
| Gia tăng NULL | ReadGuard | 0,24 | 1,4% | 5,3% | 1,1% | 0,0% | 15,1% |
| Gia tăng NULL | Oracle | 0,09 | 0,4% | 5,1% | 5,5% | 0,8% | 15,1% |

## Việc 1a. Sai số và can thiệp nhầm theo nhóm báo cáo

Nhóm (mục 4.5.1, tính tự động cho từng cấu hình và seed): (a) không đọc cột lỗi; (b) có đọc, nhưng số trên dữ liệu lỗi lệch đáp án không quá 1% ở mọi lô; (c) còn lại. "Số cặp": tỷ lệ cặp của nhóm. Can thiệp nhầm của một nhóm = số cặp bị can thiệp mà số hiện tại đúng / số cặp có số hiện tại đúng, trong nhóm đó.

| Dạng lỗi | Cách xử lý | (a): số cặp | (a): sai số TB | (a): can thiệp nhầm | (b): số cặp | (b): sai số TB | (b): can thiệp nhầm | (c): số cặp | (c): sai số TB | (c): can thiệp nhầm |
|---|---|---|---|---|---|---|---|---|---|---|
| Giá trị mới | Cảnh báo | 77,3% | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 9,8% | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 12,9% | 18,1% [16,7%; 19,5%] | 0,0% [0,0%; 0,0%] |
| Giá trị mới | Ngắt lan truyền | 77,3% | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 9,8% | 0,4% [0,1%; 0,7%] | 45,3% [41,7%; 48,9%] | 12,9% | 7,8% [6,7%; 9,0%] | 6,3% [4,6%; 8,0%] |
| Giá trị mới | Loại bỏ bản ghi lỗi | 77,3% | 0,0% [0,0%; 0,1%] | 42,6% [39,3%; 46,0%] | 9,8% | 0,0% [0,0%; 0,0%] | 45,3% [41,7%; 48,9%] | 12,9% | 2,6% [2,1%; 3,1%] | 6,3% [4,6%; 8,0%] |
| Giá trị mới | ReadGuard | 77,3% | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 9,8% | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 12,9% | 2,6% [2,1%; 3,1%] | 0,0% [0,0%; 0,0%] |
| Thay đổi đơn vị | Cảnh báo | 63,6% | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 4,7% | 0,1% [0,1%; 0,1%] | 0,0% [0,0%; 0,0%] | 31,7% | 35,1% [32,0%; 38,1%] | 0,0% [0,0%; 0,0%] |
| Thay đổi đơn vị | Ngắt lan truyền | 63,6% | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 4,7% | 0,0% [0,0%; 0,0%] | 45,3% [41,7%; 48,9%] | 31,7% | 6,1% [5,2%; 7,1%] | 2,7% [2,0%; 3,6%] |
| Thay đổi đơn vị | Loại bỏ bản ghi lỗi | 63,6% | 0,7% [0,6%; 0,8%] | 42,1% [38,8%; 45,4%] | 4,7% | 0,0% [0,0%; 0,0%] | 45,3% [41,7%; 48,9%] | 31,7% | 1,9% [1,6%; 2,2%] | 2,7% [2,0%; 3,6%] |
| Thay đổi đơn vị | ReadGuard | 63,6% | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 4,7% | 0,1% [0,1%; 0,1%] | 0,0% [0,0%; 0,0%] | 31,7% | 1,8% [1,6%; 2,1%] | 0,0% [0,0%; 0,0%] |
| Gia tăng NULL | Cảnh báo | 72,7% | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 13,6% | 0,0% [0,0%; 0,1%] | 0,0% [0,0%; 0,0%] | 13,6% | 3,9% [3,3%; 4,5%] | 0,0% [0,0%; 0,0%] |
| Gia tăng NULL | Ngắt lan truyền | 72,7% | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 13,6% | 0,1% [0,0%; 0,1%] | 45,3% [41,7%; 48,9%] | 13,6% | 10,5% [8,9%; 12,3%] | 0,0% [0,0%; 0,0%] |
| Gia tăng NULL | Loại bỏ bản ghi lỗi | 72,7% | 1,2% [1,0%; 1,3%] | 42,5% [39,1%; 45,8%] | 13,6% | 0,0% [0,0%; 0,0%] | 45,3% [41,7%; 48,9%] | 13,6% | 3,3% [2,7%; 3,8%] | 0,0% [0,0%; 0,0%] |
| Gia tăng NULL | ReadGuard | 72,7% | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 13,6% | 0,1% [0,1%; 0,1%] | 7,6% [7,0%; 8,1%] | 13,6% | 10,5% [8,9%; 12,3%] | 0,0% [0,0%; 0,0%] |

*Hiệu theo cặp seed (ReadGuard − cách khác), điểm phần trăm, KTC 95% bootstrap, p Wilcoxon hiệu chỉnh Holm trên 27 kiểm định của bảng này:*

| Dạng lỗi | ReadGuard trừ | Hiệu sai số TB, nhóm (a), điểm % | Hiệu sai số TB, nhóm (b), điểm % | Hiệu sai số TB, nhóm (c), điểm % |
|---|---|---|---|---|
| Giá trị mới | Cảnh báo | 0 (bằng nhau ở mọi seed) | 0 (bằng nhau ở mọi seed) | -15,53 [-16,66; -14,38] (p = < 0,001) |
| Giá trị mới | Ngắt lan truyền | 0 (bằng nhau ở mọi seed) | -0,38 [-0,67; -0,14] (p = < 0,001) | -5,19 [-5,99; -4,46] (p = < 0,001) |
| Giá trị mới | Loại bỏ bản ghi lỗi | -0,04 [-0,05; -0,03] (p = < 0,001) | -0,00 [-0,00; -0,00] (p = < 0,001) | 0,00 [0,00; 0,00] (p = 0,312, không có ý nghĩa) |
| Thay đổi đơn vị | Cảnh báo | 0 (bằng nhau ở mọi seed) | 0 (bằng nhau ở mọi seed) | -33,24 [-36,06; -30,38] (p = < 0,001) |
| Thay đổi đơn vị | Ngắt lan truyền | 0 (bằng nhau ở mọi seed) | 0,07 [0,05; 0,08] (p = < 0,001) | -4,27 [-4,97; -3,61] (p = < 0,001) |
| Thay đổi đơn vị | Loại bỏ bản ghi lỗi | -0,67 [-0,79; -0,56] (p = < 0,001) | 0,04 [0,03; 0,05] (p = < 0,001) | -0,05 [-0,08; -0,02] (p = < 0,001) |
| Gia tăng NULL | Cảnh báo | 0 (bằng nhau ở mọi seed) | 0,02 [0,01; 0,02] (p = < 0,001) | 6,64 [5,61; 7,77] (p = < 0,001) |
| Gia tăng NULL | Ngắt lan truyền | 0 (bằng nhau ở mọi seed) | 0,01 [0,00; 0,01] (p = 0,002) | 0 (bằng nhau ở mọi seed) |
| Gia tăng NULL | Loại bỏ bản ghi lỗi | -1,16 [-1,34; -0,98] (p = < 0,001) | 0,03 [0,02; 0,03] (p = < 0,001) | 7,26 [6,12; 8,49] (p = < 0,001) |

## Việc 1b. Hiển thị lệch quá 1% và tỷ lệ để lọt

"Để lọt": trong các cặp mà số hiện tại lệch đáp án quá 1%, tỷ lệ cặp cách xử lý vẫn hiển thị số hiện tại (full, pass hoặc warn). "Không nhãn": chỉ tính chế độ full. TB theo seed bỏ seed không có cặp nào số hiện tại lệch quá 1%.

| Dạng lỗi | Cách xử lý | Hiển thị lệch quá 1% | Để lọt (TB theo seed) | Để lọt (gộp) | Để lọt không nhãn (gộp) |
|---|---|---|---|---|---|
| Giá trị mới | Cảnh báo | 5,4% [4,9%; 5,8%] | 100,0% [100,0%; 100,0%] | 100,0% (840/840) | 0,0% (0/840) |
| Giá trị mới | Ngắt lan truyền | 4,4% [4,0%; 4,8%] | 0,0% [0,0%; 0,0%] | 0,0% (0/840) | 0,0% (0/840) |
| Giá trị mới | Loại bỏ bản ghi lỗi | 5,1% [4,6%; 5,6%] | 0,0% [0,0%; 0,0%] | 0,0% (0/840) | 0,0% (0/840) |
| Giá trị mới | ReadGuard | 4,2% [3,8%; 4,6%] | 0,0% [0,0%; 0,0%] | 0,0% (0/840) | 0,0% (0/840) |
| Thay đổi đơn vị | Cảnh báo | 13,9% [12,8%; 15,0%] | 100,0% [100,0%; 100,0%] | 100,0% (2160/2160) | 0,0% (0/2160) |
| Thay đổi đơn vị | Ngắt lan truyền | 7,3% [6,6%; 7,9%] | 0,0% [0,0%; 0,0%] | 0,0% (0/2160) | 0,0% (0/2160) |
| Thay đổi đơn vị | Loại bỏ bản ghi lỗi | 12,1% [11,0%; 13,1%] | 0,0% [0,0%; 0,0%] | 0,0% (0/2160) | 0,0% (0/2160) |
| Thay đổi đơn vị | ReadGuard | 6,4% [5,9%; 6,9%] | 0,0% [0,0%; 0,0%] | 0,0% (0/2160) | 0,0% (0/2160) |
| Gia tăng NULL | Cảnh báo | 6,2% [5,7%; 6,7%] | 100,0% [100,0%; 100,0%] | 100,0% (960/960) | 0,0% (0/960) |
| Gia tăng NULL | Ngắt lan truyền | 5,3% [4,9%; 5,7%] | 0,0% [0,0%; 0,0%] | 0,0% (0/960) | 0,0% (0/960) |
| Gia tăng NULL | Loại bỏ bản ghi lỗi | 15,2% [14,0%; 16,4%] | 0,0% [0,0%; 0,0%] | 0,0% (0/960) | 0,0% (0/960) |
| Gia tăng NULL | ReadGuard | 5,3% [4,9%; 5,7%] | 0,0% [0,0%; 0,0%] | 0,0% (0/960) | 0,0% (0/960) |

*Hiệu theo cặp seed, Holm trên 18 kiểm định:*

| Dạng lỗi | ReadGuard trừ | Độ đo | Hiệu, điểm % [KTC 95%] (p Holm) |
|---|---|---|---|
| Giá trị mới | Cảnh báo | Hiển thị lệch quá 1% | -1,18 [-1,27; -1,08] (p = < 0,001) |
| Giá trị mới | Cảnh báo | Để lọt | -100,00 [-100,00; -100,00] (p = < 0,001) |
| Giá trị mới | Ngắt lan truyền | Hiển thị lệch quá 1% | -0,19 [-0,36; -0,01] (p = 0,363, không có ý nghĩa) |
| Giá trị mới | Ngắt lan truyền | Để lọt | 0 (bằng nhau ở mọi seed) |
| Giá trị mới | Loại bỏ bản ghi lỗi | Hiển thị lệch quá 1% | -0,88 [-1,00; -0,77] (p = < 0,001) |
| Giá trị mới | Loại bỏ bản ghi lỗi | Để lọt | 0 (bằng nhau ở mọi seed) |
| Thay đổi đơn vị | Cảnh báo | Hiển thị lệch quá 1% | -7,51 [-8,12; -6,89] (p = < 0,001) |
| Thay đổi đơn vị | Cảnh báo | Để lọt | -100,00 [-100,00; -100,00] (p = < 0,001) |
| Thay đổi đơn vị | Ngắt lan truyền | Hiển thị lệch quá 1% | -0,89 [-1,17; -0,63] (p = < 0,001) |
| Thay đổi đơn vị | Ngắt lan truyền | Để lọt | 0 (bằng nhau ở mọi seed) |
| Thay đổi đơn vị | Loại bỏ bản ghi lỗi | Hiển thị lệch quá 1% | -5,70 [-6,27; -5,14] (p = < 0,001) |
| Thay đổi đơn vị | Loại bỏ bản ghi lỗi | Để lọt | 0 (bằng nhau ở mọi seed) |
| Gia tăng NULL | Cảnh báo | Hiển thị lệch quá 1% | -0,88 [-1,03; -0,71] (p = < 0,001) |
| Gia tăng NULL | Cảnh báo | Để lọt | -100,00 [-100,00; -100,00] (p = < 0,001) |
| Gia tăng NULL | Ngắt lan truyền | Hiển thị lệch quá 1% | 0 (bằng nhau ở mọi seed) |
| Gia tăng NULL | Ngắt lan truyền | Để lọt | 0 (bằng nhau ở mọi seed) |
| Gia tăng NULL | Loại bỏ bản ghi lỗi | Hiển thị lệch quá 1% | -9,92 [-10,78; -9,06] (p = < 0,001) |
| Gia tăng NULL | Loại bỏ bản ghi lỗi | Để lọt | 0 (bằng nhau ở mọi seed) |

## Việc 1c. Can thiệp nhầm theo ngưỡng "số đúng"

Số hiện tại được coi là đúng khi lệch đáp án không quá ngưỡng (0,5%, 1% như báo cáo chính, 2%). Can thiệp nhầm = cặp bị can thiệp trong số cặp có số hiện tại đúng.

| Dạng lỗi | Cách xử lý | Ngưỡng số đúng 0,5% | Ngưỡng số đúng 1,0% | Ngưỡng số đúng 2,0% |
|---|---|---|---|---|
| Giá trị mới | Cảnh báo | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] |
| Giá trị mới | Ngắt lan truyền | 5,1% [4,7%; 5,5%] | 5,2% [4,8%; 5,6%] | 5,5% [5,1%; 6,0%] |
| Giá trị mới | Loại bỏ bản ghi lỗi | 40,1% [36,8%; 43,4%] | 40,1% [36,8%; 43,4%] | 40,3% [37,1%; 43,6%] |
| Giá trị mới | ReadGuard | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,4% [0,3%; 0,5%] |
| Thay đổi đơn vị | Cảnh báo | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] |
| Thay đổi đơn vị | Ngắt lan truyền | 2,8% [2,6%; 3,1%] | 3,0% [2,7%; 3,3%] | 3,1% [2,8%; 3,4%] |
| Thay đổi đơn vị | Loại bỏ bản ghi lỗi | 34,3% [31,3%; 37,3%] | 34,4% [31,3%; 37,4%] | 34,4% [31,4%; 37,5%] |
| Thay đổi đơn vị | ReadGuard | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,1% [0,0%; 0,2%] |
| Gia tăng NULL | Cảnh báo | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] |
| Gia tăng NULL | Ngắt lan truyền | 6,6% [6,0%; 7,1%] | 6,6% [6,1%; 7,2%] | 6,7% [6,1%; 7,3%] |
| Gia tăng NULL | Loại bỏ bản ghi lỗi | 39,6% [36,3%; 42,9%] | 39,6% [36,3%; 43,0%] | 39,7% [36,4%; 43,0%] |
| Gia tăng NULL | ReadGuard | 1,0% [1,0%; 1,1%] | 1,1% [1,0%; 1,2%] | 1,2% [1,1%; 1,4%] |

*Hiệu can thiệp nhầm theo cặp seed, điểm %, Holm trên 18 kiểm định:*

| Dạng lỗi | ReadGuard trừ | Ngưỡng 0,5% | Ngưỡng 1,0% | Ngưỡng 2,0% |
|---|---|---|---|---|
| Giá trị mới | Ngắt lan truyền | -5,14 [-5,53; -4,73] (p = < 0,001) | -5,20 [-5,60; -4,78] (p = < 0,001) | -5,18 [-5,58; -4,77] (p = < 0,001) |
| Giá trị mới | Loại bỏ bản ghi lỗi | -40,09 [-43,38; -36,79] (p = < 0,001) | -40,13 [-43,42; -36,83] (p = < 0,001) | -39,98 [-43,26; -36,69] (p = < 0,001) |
| Thay đổi đơn vị | Ngắt lan truyền | -2,84 [-3,08; -2,61] (p = < 0,001) | -3,03 [-3,33; -2,75] (p = < 0,001) | -3,03 [-3,32; -2,74] (p = < 0,001) |
| Thay đổi đơn vị | Loại bỏ bản ghi lỗi | -34,29 [-37,28; -31,26] (p = < 0,001) | -34,40 [-37,43; -31,32] (p = < 0,001) | -34,38 [-37,40; -31,31] (p = < 0,001) |
| Gia tăng NULL | Ngắt lan truyền | -5,51 [-5,97; -5,05] (p = < 0,001) | -5,51 [-5,97; -5,04] (p = < 0,001) | -5,50 [-5,95; -5,04] (p = < 0,001) |
| Gia tăng NULL | Loại bỏ bản ghi lỗi | -38,57 [-41,78; -35,33] (p = < 0,001) | -38,54 [-41,77; -35,31] (p = < 0,001) | -38,49 [-41,67; -35,28] (p = < 0,001) |

## Việc 1d. Hai cách xử lý dựng từ kết quả đã lưu

- **Loại bỏ bản ghi + lineage:** báo cáo nhóm (a) hiển thị số hiện tại, báo cáo khác hiển thị số của Loại bỏ bản ghi lỗi.
- **ReadGuard bỏ dòng:** ở các cặp ReadGuard chọn CLEAN, thay bằng số của Loại bỏ bản ghi lỗi (chế độ drop); cặp khác giữ số của ReadGuard.

| Dạng lỗi | Cách xử lý | Độ cũ | Sai số TB | Sai quá ε | Sai không nhãn | Can thiệp nhầm | Vi phạm nhất quán |
|---|---|---|---|---|---|---|---|
| Giá trị mới | ReadGuard | 0,00 | 0,3% [0,3%; 0,4%] | 4,2% | 0,0% | 0,0% [0,0%; 0,0%] | 12,3% [10,9%; 13,7%] |
| Giá trị mới | Loại bỏ bản ghi lỗi | 0,00 | 0,4% [0,3%; 0,5%] | 5,1% | 5,1% | 40,1% [36,8%; 43,4%] | 0,0% [0,0%; 0,0%] |
| Giá trị mới | Loại bỏ bản ghi + lineage | 0,00 | 0,3% [0,3%; 0,4%] | 4,2% | 4,2% | 5,2% [4,8%; 5,6%] | 12,3% [10,9%; 13,7%] |
| Giá trị mới | ReadGuard bỏ dòng | 0,00 | 0,3% [0,3%; 0,4%] | 4,2% | 0,0% | 0,0% [0,0%; 0,0%] | 12,3% [10,9%; 13,7%] |
| Thay đổi đơn vị | ReadGuard | 0,00 | 0,6% [0,5%; 0,7%] | 6,4% | 0,0% | 0,0% [0,0%; 0,0%] | 15,1% [13,9%; 16,3%] |
| Thay đổi đơn vị | Loại bỏ bản ghi lỗi | 0,00 | 1,0% [0,9%; 1,2%] | 12,1% | 12,1% | 34,4% [31,3%; 37,4%] | 0,0% [0,0%; 0,0%] |
| Thay đổi đơn vị | Loại bỏ bản ghi + lineage | 0,00 | 0,6% [0,5%; 0,7%] | 6,4% | 6,4% | 3,0% [2,7%; 3,3%] | 15,1% [13,9%; 16,3%] |
| Thay đổi đơn vị | ReadGuard bỏ dòng | 0,00 | 0,6% [0,5%; 0,7%] | 6,4% | 0,0% | 0,0% [0,0%; 0,0%] | 15,1% [13,9%; 16,3%] |
| Gia tăng NULL | ReadGuard | 0,24 | 1,4% [1,2%; 1,7%] | 5,3% | 0,0% | 1,1% [1,0%; 1,2%] | 15,1% [13,9%; 16,3%] |
| Gia tăng NULL | Loại bỏ bản ghi lỗi | 0,00 | 1,3% [1,1%; 1,5%] | 15,2% | 15,2% | 39,6% [36,3%; 43,0%] | 0,0% [0,0%; 0,0%] |
| Gia tăng NULL | Loại bỏ bản ghi + lineage | 0,00 | 0,4% [0,4%; 0,5%] | 5,1% | 5,1% | 6,6% [6,1%; 7,2%] | 15,1% [13,9%; 16,3%] |
| Gia tăng NULL | ReadGuard bỏ dòng | 0,24 | 1,4% [1,2%; 1,7%] | 5,3% | 0,0% | 1,1% [1,0%; 1,2%] | 15,1% [13,9%; 16,3%] |

*Hiệu theo cặp seed (cách mới − ReadGuard), điểm %, Holm trên 18 kiểm định:*

| Dạng lỗi | Cách xử lý trừ ReadGuard | Sai số TB | Can thiệp nhầm | Vi phạm nhất quán |
|---|---|---|---|---|
| Giá trị mới | Loại bỏ bản ghi + lineage | -0,00 [-0,00; 0,00] (p = 1,000, không có ý nghĩa) | 5,20 [4,78; 5,60] (p = < 0,001) | 0 (bằng nhau ở mọi seed) |
| Giá trị mới | ReadGuard bỏ dòng | 0 (bằng nhau ở mọi seed) | 0 (bằng nhau ở mọi seed) | 0 (bằng nhau ở mọi seed) |
| Thay đổi đơn vị | Loại bỏ bản ghi + lineage | 0,01 [0,00; 0,02] (p = 1,000, không có ý nghĩa) | 3,03 [2,75; 3,33] (p = < 0,001) | 0 (bằng nhau ở mọi seed) |
| Thay đổi đơn vị | ReadGuard bỏ dòng | 0,00 [0,00; 0,00] (p = < 0,001) | 0 (bằng nhau ở mọi seed) | 0 (bằng nhau ở mọi seed) |
| Gia tăng NULL | Loại bỏ bản ghi + lineage | -0,99 [-1,16; -0,84] (p = < 0,001) | 5,51 [5,04; 5,97] (p = < 0,001) | 0 (bằng nhau ở mọi seed) |
| Gia tăng NULL | ReadGuard bỏ dòng | 0 (bằng nhau ở mọi seed) | 0 (bằng nhau ở mọi seed) | 0 (bằng nhau ở mọi seed) |

## Việc 2. Bộ phát hiện kém, phần dư tính bằng chính bộ phát hiện

Như Bảng 4.17 (giá trị mới và đổi đơn vị; precision 0,75; recall 0,9 / 0,75 / 0,5; thêm dòng biết đáp án). Khác duy nhất: phần dư của khung nhìn sạch không kiểm bằng luật SQL mà bằng chính bộ phát hiện (`residual = self`, `rgx/record.py::SelfResidualOracle`): số dòng của khung nhìn vẫn mang giá trị mà một sự kiện được bộ phát hiện đánh dấu đã ghi. Bộ phát hiện không biết sự kiện nó bỏ sót, và khung nhìn sạch đã gỡ mọi sự kiện nó đánh dấu, nên phần dư này gần như luôn bằng 0. Đóng sự cố vẫn dùng luật SQL. **Sửa sau lần chạy đầu:** bản đầu đếm cả dòng của sự kiện bị báo nhầm mà không đổi cột giám sát (giá trị trùng giá trị sạch), làm CLEAN gần như không được chọn ở precision 0,75 (0,6% và 0%); bản cuối chỉ đếm dòng có giá trị khác giá trị sạch gần nhất. Với precision 1, mọi sự kiện được đánh dấu đều là lỗi thật và đổi giá trị, nên hai bản trùng nhau (đã kiểm lại 3 seed mỗi cấu hình recall 0,9). NLT: Ngắt lan truyền. Cột đối chiếu lấy từ lần chạy gốc của Bảng 4.17 (cùng seed, phần dư bằng luật SQL). Holm trên 20 kiểm định của bảng.

| Dạng lỗi | Bộ phát hiện | Sai quá ε: NLT | Sai quá ε: RG | Sai không nhãn: RG | Cặp ở CLEAN | Sai số TB: RG | Sai số: RG − NLT, điểm % | Vi phạm PASS (gộp) | Cặp CLEAN lệch quá 1% (gộp) | Đối chiếu, phần dư bằng luật SQL: RG sai quá ε / cặp CLEAN / sai số TB | Sai số RG: tự kiểm − luật SQL, điểm % |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Giá trị mới | Biết đáp án | 4,4% | 4,2% | 0,0% | 5,39% | 0,35% | -0,72 [-0,83; -0,62] (p = < 0,001) | 0,0% (0/760) | 78,3% (658/840) | 4,2% / 5,39% / 0,35% | 0 (bằng nhau ở mọi seed) |
| Giá trị mới | Precision 0,75 | 4,4% | 4,2% | 0,0% | 5,48% | 0,36% | -0,70 [-0,82; -0,60] (p = < 0,001) | 0,7% (5/748) | 77,2% (658/852) | 4,2% / 5,48% / 0,36% | 0 (bằng nhau ở mọi seed) |
| Giá trị mới | Recall 0,90 | 4,4% | 5,3% | 0,0% | 5,29% | 2,27% | 1,20 [1,09; 1,31] (p = < 0,001) | 2,5% (19/775) | 97,3% (803/825) | 4,1% / 0,13% / 0,98% | 1,28 [1,18; 1,39] (p = < 0,001) |
| Giá trị mới | Recall 0,75 | 4,4% | 5,3% | 0,0% | 5,14% | 2,33% | 1,26 [1,15; 1,37] (p = < 0,001) | 6,0% (48/798) | 97,8% (784/802) | 4,2% / 0,00% / 1,05% | 1,27 [1,15; 1,39] (p = < 0,001) |
| Giá trị mới | Recall 0,50 | 4,4% | 5,4% | 0,0% | 4,73% | 2,33% | 1,27 [1,16; 1,38] (p = < 0,001) | 13,3% (114/859) | 98,0% (726/741) | 4,4% / 0,00% / 1,08% | 1,25 [1,15; 1,35] (p = < 0,001) |
| Thay đổi đơn vị | Biết đáp án | 7,3% | 6,4% | 0,0% | 13,89% | 0,59% | -1,35 [-1,57; -1,14] (p = < 0,001) | 0,0% (0/400) | 45,9% (991/2160) | 6,4% / 13,89% / 0,59% | 0 (bằng nhau ở mọi seed) |
| Thay đổi đơn vị | Precision 0,75 | 7,4% | 6,6% | 0,0% | 14,03% | 0,74% | -1,26 [-1,49; -1,05] (p = < 0,001) | 0,0% (0/424) | 46,9% (1024/2184) | 6,6% / 14,03% / 0,74% | 0 (bằng nhau ở mọi seed) |
| Thay đổi đơn vị | Recall 0,90 | 7,3% | 13,1% | 0,0% | 13,12% | 7,96% | 6,02 [5,49; 6,57] (p = < 0,001) | 7,7% (31/402) | 95,3% (1927/2021) | 7,4% / 0,00% / 2,00% | 5,97 [5,43; 6,52] (p = < 0,001) |
| Thay đổi đơn vị | Recall 0,75 | 7,3% | 12,6% | 0,0% | 11,44% | 7,87% | 5,93 [5,12; 6,70] (p = < 0,001) | 14,3% (63/440) | 95,9% (1681/1752) | 7,5% / 0,00% / 2,02% | 5,85 [5,05; 6,61] (p = < 0,001) |
| Thay đổi đơn vị | Recall 0,50 | 7,3% | 12,5% | 0,0% | 10,63% | 8,34% | 6,41 [5,31; 7,53] (p = < 0,001) | 19,0% (89/469) | 97,9% (1630/1665) | 7,6% / 0,00% / 2,05% | 6,29 [5,20; 7,42] (p = < 0,001) |

## Việc 3. Gia tăng NULL có hệ thống

Trong cửa sổ lỗi, **mọi** thao tác đủ điều kiện (dòng mới, sự kiện trả hàng, đổi giá) có chiết khấu thật đúng bằng 0,00 bị ghi thành NULL; thao tác có chiết khấu khác 0 không bị lỗi. Thí nghiệm chính rút NULL ngẫu nhiên với xác suất p = 30% bất kể giá trị. Các thiết lập khác giữ nguyên (cùng seed, cùng luồng dữ liệu sạch; Generator chèn lỗi vẫn rút đủ số như thí nghiệm chính để phần còn lại của dữ liệu trùng). Chiết khấu sinh đều trong {0,00; 0,01; …; 0,10}, nên khoảng 1/11 số thao tác bị lỗi, ít hơn 30% của thí nghiệm chính, nhưng tất cả đều là giá trị 0.

| Kịch bản | Sự kiện sửa bị ghi NULL mỗi lần chạy (TB) | Dòng nghi lỗi lớn nhất trong bảng (TB theo seed) | Lô có lỗi lan rộng |
|---|---|---|---|
| NULL ngẫu nhiên (thí nghiệm chính) | 416,1 | 1369 | 0 |
| NULL có hệ thống (chiết khấu 0,00) | 124,8 | 414 | 0 |

**NULL có hệ thống** (cấu hình `null_p0.3_q0.5_DWseed_nullzero`):

| Cách xử lý | Độ cũ (lô) | Sai số TB | Sai quá ε | Can thiệp nhầm | Sai không nhãn | Vi phạm nhất quán | CLEAN / PIN / PASS |
|---|---|---|---|---|---|---|---|
| Cảnh báo | 0,00 [0,00; 0,00] | 0,1% [0,1%; 0,1%] | 2,9% | 0,0% | 0,0% | 13,7% | 0,0% / 0,0% / 0,0% |
| Ngắt lan truyền | 0,42 [0,34; 0,49] | 1,4% [1,2%; 1,7%] | 5,3% | 9,8% | 0,0% | 15,1% | 0,0% / 0,0% / 0,0% |
| Loại bỏ bản ghi lỗi | 0,00 [0,00; 0,00] | 0,4% [0,4%; 0,5%] | 11,5% | 41,6% | 11,5% | 0,0% | 0,0% / 0,0% / 0,0% |
| ReadGuard | 0,24 [0,20; 0,29] | 1,4% [1,2%; 1,7%] | 5,1% | 4,2% | 0,0% | 15,1% | 0,0% / 6,9% / 5,5% |
| Oracle | 0,10 [0,09; 0,12] | 0,1% [0,1%; 0,1%] | 2,0% | 2,3% | 1,2% | 13,7% | 0,9% / 3,0% / 0,0% |

*Hiệu theo cặp seed, Holm trên 12 kiểm định:*

| ReadGuard trừ | Độ cũ (lô) | Sai số TB, điểm % | Sai quá ε, điểm % | Can thiệp nhầm, điểm % |
|---|---|---|---|---|
| Cảnh báo | 0,24 [0,20; 0,29] (p = < 0,001) | 1,33 [1,12; 1,56] (p = < 0,001) | 2,22 [2,02; 2,43] (p = < 0,001) | 4,15 [3,82; 4,48] (p = < 0,001) |
| Ngắt lan truyền | -0,18 [-0,21; -0,15] (p = < 0,001) | -0,02 [-0,02; -0,01] (p = < 0,001) | -0,22 [-0,30; -0,14] (p = < 0,001) | -5,63 [-6,07; -5,18] (p = < 0,001) |
| Loại bỏ bản ghi lỗi | 0,24 [0,20; 0,29] (p = < 0,001) | 1,00 [0,83; 1,18] (p = < 0,001) | -6,46 [-7,26; -5,68] (p = < 0,001) | -37,48 [-40,46; -34,47] (p = < 0,001) |

**Đối chiếu: NULL ngẫu nhiên** (thí nghiệm chính, tính lại từ Parquet, trùng Bảng 4.13):

| Cách xử lý | Độ cũ (lô) | Sai số TB | Sai quá ε | Can thiệp nhầm | Sai không nhãn | Vi phạm nhất quán | CLEAN / PIN / PASS |
|---|---|---|---|---|---|---|---|
| Cảnh báo | 0,00 [0,00; 0,00] | 0,5% [0,4%; 0,6%] | 6,2% | 0,0% | 0,0% | 15,1% | 0,0% / 0,0% / 0,0% |
| Ngắt lan truyền | 0,42 [0,34; 0,49] | 1,4% [1,2%; 1,7%] | 5,3% | 6,6% | 0,0% | 15,1% | 0,0% / 0,0% / 0,0% |
| Loại bỏ bản ghi lỗi | 0,00 [0,00; 0,00] | 1,3% [1,1%; 1,5%] | 15,2% | 39,6% | 15,2% | 0,0% | 0,0% / 0,0% / 0,0% |
| ReadGuard | 0,24 [0,20; 0,29] | 1,4% [1,2%; 1,7%] | 5,3% | 1,1% | 0,0% | 15,1% | 0,0% / 7,2% / 5,1% |
| Oracle | 0,09 [0,07; 0,11] | 0,4% [0,4%; 0,5%] | 5,1% | 5,5% | 0,8% | 15,1% | 7,7% / 2,8% / 0,0% |

*Hiệu theo cặp seed, Holm trên 12 kiểm định:*

| ReadGuard trừ | Độ cũ (lô) | Sai số TB, điểm % | Sai quá ε, điểm % | Can thiệp nhầm, điểm % |
|---|---|---|---|---|
| Cảnh báo | 0,24 [0,20; 0,29] (p = < 0,001) | 0,91 [0,77; 1,06] (p = < 0,001) | -0,88 [-1,03; -0,71] (p = < 0,001) | 1,10 [1,01; 1,19] (p = < 0,001) |
| Ngắt lan truyền | -0,17 [-0,21; -0,14] (p = < 0,001) | 0,00 [0,00; 0,00] (p = < 0,001) | 0 (bằng nhau ở mọi seed) | -5,51 [-5,97; -5,04] (p = < 0,001) |
| Loại bỏ bản ghi lỗi | 0,24 [0,20; 0,29] (p = < 0,001) | 0,15 [0,09; 0,22] (p = < 0,001) | -9,92 [-10,78; -9,06] (p = < 0,001) | -38,54 [-41,77; -35,31] (p = < 0,001) |

## Việc 4. ReadGuard với CLEAN theo cột

Biến thể đã có trong thí nghiệm chính, bật bằng tùy chọn `clean_view="cell"` của `decide_core` (phương pháp `rg_cell`, khung nhìn `v_cell` trong `rgx/record.py::cell_select`): sự kiện sửa bị nghi vẫn được áp ở các cột không bị nghi, cột bị nghi giữ giá trị sạch gần nhất; dòng mới bị nghi giữ dòng, cột bị nghi để NULL. Phần dư kiểm trên chính `v_cell`. Số dưới đây đọc lại từ Parquet của thí nghiệm chính (seed 0–29), không chạy lại.

| Dạng lỗi | Cách xử lý | Độ cũ | Sai số TB | Sai quá ε | Can thiệp nhầm | Vi phạm nhất quán | Cặp ở CLEAN | Cặp CLEAN lệch quá 1% (gộp) |
|---|---|---|---|---|---|---|---|---|
| Giá trị mới | ReadGuard | 0,00 | 0,3% [0,3%; 0,4%] | 4,2% | 0,0% [0,0%; 0,0%] | 12,3% | 5,39% | 78,3% (658/840) |
| Giá trị mới | ReadGuard, CLEAN theo cột | 0,00 | 0,4% [0,3%; 0,4%] | 4,4% | 0,0% [0,0%; 0,0%] | 0,0% | 5,39% | 81,0% (680/840) |
| Thay đổi đơn vị | ReadGuard | 0,00 | 0,6% [0,5%; 0,7%] | 6,4% | 0,0% [0,0%; 0,0%] | 15,1% | 13,89% | 45,9% (991/2160) |
| Thay đổi đơn vị | ReadGuard, CLEAN theo cột | 0,00 | 0,6% [0,5%; 0,7%] | 6,4% | 0,0% [0,0%; 0,0%] | 15,1% | 13,89% | 45,9% (991/2160) |

*Hiệu theo cặp seed (CLEAN theo cột − ReadGuard), điểm %, Holm trên 8 kiểm định:*

| Dạng lỗi | Sai số TB | Can thiệp nhầm | Sai quá ε | Vi phạm nhất quán |
|---|---|---|---|---|
| Giá trị mới | 0,02 [0,02; 0,02] (p = < 0,001) | 0 (bằng nhau ở mọi seed) | 0,15 [0,10; 0,19] (p = < 0,001) | -12,28 [-13,67; -10,94] (p = < 0,001) |
| Thay đổi đơn vị | 0 (bằng nhau ở mọi seed) | 0 (bằng nhau ở mọi seed) | 0 (bằng nhau ở mọi seed) | 0 (bằng nhau ở mọi seed) |

## Việc 5. Vì sao sai số của Loại bỏ bản ghi lỗi tăng khi dùng mã ngẫu nhiên

Sai số TB của Loại bỏ bản ghi lỗi: 0,38% (X thay R) và 1,36% (mã ngẫu nhiên), tăng 0,98 điểm. Mười báo cáo đóng góp nhiều nhất chiếm 0,94 điểm của mức tăng đó.

| Báo cáo | Sai số TB: X thay R | Sai số TB: mã ngẫu nhiên | Đóng góp vào mức tăng (điểm %) |
|---|---|---|---|
| `recent_net_by_shipmode` | 0,06% | 4,57% | 0,103 |
| `recent_gross_by_shipmode` | 0,06% | 4,57% | 0,103 |
| `recent_qty_by_shipmode` | 0,05% | 4,56% | 0,102 |
| `recent_discount_amount` | 0,01% | 3,99% | 0,090 |
| `recent_midprice_lines` | 0,01% | 3,98% | 0,090 |
| `recent_discounted_lines` | 0,01% | 3,98% | 0,090 |
| `recent_sum_discount_zero` | 0,01% | 3,98% | 0,090 |
| `recent_gross` | 0,01% | 3,98% | 0,090 |
| `recent_net_revenue` | 0,01% | 3,98% | 0,090 |
| `recent_lines` | 0,01% | 3,98% | 0,090 |

Số dòng nghi lỗi lớn nhất trong bảng hiện tại (TB theo seed): 129 (X thay R) và 1214 (mã ngẫu nhiên). Sự kiện sửa bị ghi lỗi mỗi lần chạy: 129,7 và 262,7. Sai số TB của Loại bỏ theo nhóm ở cấu hình mã ngẫu nhiên: (a) 1,42%, (b) 0,05%, (c) 2,61%.

## Đọc kết quả (viết sau khi có số)

- **Kiểm tra.** Độ đo tính lại từ Parquet trùng tuyệt đối với số đã lưu của Bảng 4.13 và 4.14, nên các phân tích dưới đây đọc đúng dữ liệu của thí nghiệm chính.
- **Việc 1a.** Nhóm (a) không có sai số ở mọi cách, trừ Loại bỏ bản ghi lỗi (0,7% ở đổi đơn vị, 1,2% ở gia tăng NULL): bỏ dòng làm lệch cả báo cáo không đọc cột lỗi. Lợi thế về sai số của ReadGuard nằm gần hết ở nhóm (c) của giá trị mới và đổi đơn vị (2,6% và 1,8%, so với 18,1% và 35,1% của Cảnh báo). Ở nhóm (c) của gia tăng NULL, ReadGuard bằng Ngắt lan truyền (10,5%) và kém Cảnh báo (3,9%). Can thiệp nhầm của ReadGuard chỉ khác 0 ở nhóm (b) của gia tăng NULL (7,6%).
- **Việc 1b.** Tỷ lệ để lọt của ReadGuard, Ngắt lan truyền và Loại bỏ bản ghi lỗi bằng 0 ở cả ba dạng lỗi: không cặp nào có số hiện tại lệch quá 1% mà vẫn được hiển thị. Với ReadGuard đây là hệ quả của thiết kế: PASS chỉ cho khi mọi giả thuyết lệch không quá τ = 1%, còn nhóm (a) không bao giờ lệch. Cảnh báo để lọt 100% theo định nghĩa, nhưng có nhãn.
- **Việc 1c.** Kết luận về can thiệp nhầm không phụ thuộc ngưỡng: ở 0,5%, 1% và 2%, ReadGuard vẫn thấp hơn Ngắt lan truyền 2,8–5,5 điểm và Loại bỏ bản ghi lỗi 34–40 điểm (mọi hiệu có ý nghĩa sau Holm). Ở ngưỡng 2%, can thiệp nhầm của ReadGuard tăng nhẹ (0,4% ở giá trị mới) vì vài cặp có số hiện tại lệch 1–2% bị ReadGuard xử lý.
- **Việc 1d.** Loại bỏ bản ghi + lineage cho sai số và vi phạm nhất quán như ReadGuard ở giá trị mới và đổi đơn vị (hiệu sai số không có ý nghĩa), nhưng can thiệp nhầm cao hơn 3,0–5,2 điểm và mọi số sai không có nhãn. Ở gia tăng NULL, nó có sai số thấp hơn ReadGuard 0,99 điểm (0,4% so với 1,4%), đổi lại can thiệp nhầm cao hơn 5,5 điểm và 5,1% cặp sai không nhãn. ReadGuard bỏ dòng trùng ReadGuard ở giá trị mới và gia tăng NULL, khác không đáng kể ở đổi đơn vị: với bộ phát hiện biết đáp án, khung nhìn loại dòng và hoàn tác theo sự kiện cho gần như cùng kết quả (khớp Bảng 4.18). So với hai cách ghép này, phần riêng của ReadGuard là PASS (ít can thiệp nhầm) và nhãn, không phải cách dựng khung nhìn.
- **Việc 2.** Khi phần dư do chính bộ phát hiện bỏ sót kiểm, CLEAN vẫn được chọn ở 4,7–13,1% số cặp (luật SQL: 0–0,13%) và 95–98% số cặp CLEAN đó lệch quá 1%. ReadGuard khi đó kém Ngắt lan truyền rõ rệt: sai số cao hơn 1,2–1,3 điểm ở giá trị mới và 5,9–6,4 điểm ở đổi đơn vị; sai quá ε 5,3–5,4% (giá trị mới) và 12,5–13,1% (đổi đơn vị), so với 4,4% và 7,3%. Các số sai này vẫn mang nhãn CLEAN (sai không nhãn 0%), nhưng nhãn nói đã gỡ lỗi trong khi lỗi còn đó. Với bộ phát hiện biết đáp án hoặc chỉ báo nhầm (precision 0,75), kết quả trùng bản dùng luật SQL ở mọi seed. Vậy điều kiện phần dư bằng 0 chỉ bảo vệ được khi phần dư do một luật độc lập với bộ phát hiện kiểm.
- **Việc 3.** Với NULL có hệ thống, lỗi gần như không làm lệch báo cáo: sai số của Cảnh báo chỉ 0,1%. ReadGuard vẫn giữ số cũ như ở NULL ngẫu nhiên (độ cũ 0,24 lô, sai số 1,4%), nên kém Cảnh báo ở mọi độ đo chính: sai số cao hơn 1,33 điểm, sai quá ε cao hơn 2,22 điểm (5,1% so với 2,9%), can thiệp nhầm 4,2% so với 0. ReadGuard chỉ hơn Ngắt lan truyền rất ít về sai số (0,02 điểm) và hơn rõ về can thiệp nhầm (5,6 điểm). Với lỗi NULL, ReadGuard không phân biệt được lỗi làm lệch nhiều hay ít, vì bộ phát hiện chỉ cho mức `approx` và CLEAN bị khóa.
- **Việc 4.** CLEAN theo cột trùng ReadGuard ở đổi đơn vị. Ở giá trị mới, sai số cao hơn 0,02 điểm và sai quá ε cao hơn 0,15 điểm (có ý nghĩa nhưng nhỏ); tỷ lệ cặp CLEAN lệch quá 1% là 81,0% so với 78,3%, vì giữ cờ trả hàng cũ cùng trạng thái F mới tạo dòng không có ở nguồn (như Bảng 4.18). Điểm đáng chú ý: vi phạm nhất quán giảm từ 12,3% về 0, vì khung nhìn theo cột không bỏ dòng nào nên báo cáo ở CLEAN đếm cùng tập dòng với báo cáo ở FULL.
- **Việc 5.** Cấu hình "mã ngẫu nhiên" không thay X bằng một mã khác, mà cho X thay một mã thật bất kỳ trong {A, N, R} (trọng số bằng nhau). Mọi dòng hàng mới đều mang N, nên trong cửa sổ lỗi khoảng 30% dòng mới bị ghi thành X; ở thí nghiệm chính chỉ sự kiện trả hàng về R bị lỗi. Dòng nghi lỗi vì vậy tăng gần 10 lần (1214 so với 129). Loại bỏ bản ghi lỗi bỏ các dòng này khỏi mọi báo cáo, kể cả báo cáo không đọc cờ trả hàng, nên các báo cáo trên dữ liệu mới (`recent_*`, phần lớn thuộc nhóm (a)) lệch khoảng 4–4,6%; mười báo cáo này đóng góp 0,94 trong 0,98 điểm tăng. ReadGuard không bị ảnh hưởng vì báo cáo nhóm (a) đi qua lọc lineage. Câu ở mục 4.5.2 ("dùng mã ngẫu nhiên thay cho X") nên sửa thành "X thay cho một mã thật bất kỳ, kể cả mã N của dòng mới".
