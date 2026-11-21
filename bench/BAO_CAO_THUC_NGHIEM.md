# Báo cáo thực nghiệm ReadGuard

Sinh bằng `python -m bench thuc_nghiem` lúc 2026-11-21 17:02, commit 28f1975. Kế hoạch: `KE_HOACH_THUC_NGHIEM.md` (đã khóa). Mọi số truy được về `bench/runs/thuc_nghiem/`: `cap.parquet` (mọi cặp báo cáo × lô trong cửa sổ), `chi_so_seed.parquet` (chỉ số theo seed), `ti_le.parquet`, `hinh1.csv`, `tlc/cap_tlc.parquet`, `tlc/bang5.csv`.

## 1. Thiết lập

TPC-H SF 0,1, `lineitem`, 20 seed; S ∈ {5..15}, W ∈ {3, 5, 8} rút theo seed; rate = 0,3; ε = 1%. Nhãn báo cáo: `bench/nhan_bao_cao.yaml`. Số (nhánh × seed) đã đo: 240.

## 2. Độ đo

Như mục 2 của kế hoạch: độ cũ, can thiệp nhầm (CTN, tách ba loại + tổng), số sai hiển thị, số sai không nhãn, sai số; ε = 1%, không dùng τ.

## 3. Thí nghiệm 1: ReadGuard hoạt động thế nào?

Lỗi đổi đơn vị × 1000, seed 0 (S = 14, W = 5, nguồn sửa ở lô 19), oracle, τ = 0. Cửa sổ đánh giá: lô 14–24. Số của hình: `bench/runs/thuc_nghiem/hinh1.csv`.

**Hình 1.** `rev_total` theo lô (thang log). ![Hình 1](hinh_thuc_nghiem/hinh1_rev_total.png)

**Kết luận.** Trong 5 lô có lỗi, "chỉ cảnh báo" hiện rev_total cao gấp 1,5 đến 3,3 lần đáp án, circuit breaker đứng yên ở số của lô 13, còn ReadGuard hiện số mới lệch đáp án dưới 0,3% và có khoảng [min, max] chứa đáp án; từ lô sửa (19) cả ba đường trùng đáp án.

**Bảng 1.** Chế độ ReadGuard chọn ở các lô có lỗi (lô 14–18). Nhãn: (a) không đọc cột lỗi, (b) đọc nhưng không nhạy, (c) đọc và nhạy.

| Báo cáo | Nhãn | Chế độ | Lý do |
|---|---|---|---|
| `avg_discount` | a | full (5/5 lô) | không đọc cột lỗi |
| `avg_qty_by_flag` | a | full (5/5 lô) | không đọc cột lỗi |
| `late_ship_rate` | a | full (5/5 lô) | không đọc cột lỗi |
| `line_count` | a | full (5/5 lô) | không đọc cột lỗi |
| `nonreturned_lines` | a | full (5/5 lô) | không đọc cột lỗi |
| `open_lines` | a | full (5/5 lô) | không đọc cột lỗi |
| `order_status_mix` | a | full (5/5 lô) | không đọc cột lỗi |
| `orders_total` | a | full (5/5 lô) | không đọc cột lỗi |
| `q1` | c | clean (5/5 lô) | biết chắc dòng lỗi: hoàn tác theo sự kiện |
| `q6` | c | clean (5/5 lô) | biết chắc dòng lỗi: hoàn tác theo sự kiện |
| `return_rate` | a | full (5/5 lô) | không đọc cột lỗi |
| `returned_qty` | a | full (5/5 lô) | không đọc cột lỗi |
| `rev_by_priority` | c | clean (5/5 lô) | biết chắc dòng lỗi: hoàn tác theo sự kiện |
| `rev_by_shipmode` | c | clean (5/5 lô) | biết chắc dòng lỗi: hoàn tác theo sự kiện |
| `rev_total` | c | clean (5/5 lô) | biết chắc dòng lỗi: hoàn tác theo sự kiện |
| `top10_parts` | c | clean (5/5 lô) | biết chắc dòng lỗi: hoàn tác theo sự kiện |

**Kết luận.** Ở seed 0, 10 báo cáo không đọc l_extendedprice giữ chế độ full ở cả 5 lô có lỗi; 6 báo cáo đọc cột lỗi đều được hiện trên khung nhìn sạch; không báo cáo nào bị pin hay giữ số cũ.

## 4. Thí nghiệm 2: ReadGuard có tốt hơn không?

4 cách × 3 loại lỗi, oracle (điều kiện phát hiện tốt nhất), τ = 0, 20 seed (S, W rút theo seed). Ô: trung bình ± nửa KTC 95% qua seed. Độ cũ, số sai, sai số tính trên báo cáo nhãn (b), (c); can thiệp nhầm tính trên mọi báo cáo.

**Bảng 2.1.** Giá trị lạ (`l_returnflag` = 'X')

| Cách | Độ cũ (lô) | CTN: giữ số cũ | CTN: khung nhìn sạch | CTN: bỏ dòng | CTN: tổng | Số sai hiển thị | Số sai không nhãn | Sai số | Tỉ lệ dòng bị bỏ/hoàn tác |
|---|---|---|---|---|---|---|---|---|---|
| Chỉ cảnh báo | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 11.4 ± 1.9 | 0.0 ± 0.0 | 0.1885 ± 0.0181 | — |
| Circuit breaker | 1.67 ± 0.37 | 22.8 ± 3.9 | 0.0 ± 0.0 | 0.0 ± 0.0 | 22.8 ± 3.9 | 1.2 ± 0.7 | 0.0 ± 0.0 | 0.0010 ± 0.0002 | — |
| Loại khi ghi | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 68.4 ± 11.7 | 68.4 ± 11.7 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0002 ± 0.0000 | 1.6% ± 0.1% |
| ReadGuard | 0.00 ± 0.00 | 0.0 ± 0.0 | 22.8 ± 3.9 | 0.0 ± 0.0 | 22.8 ± 3.9 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0002 ± 0.0000 | 1.6% ± 0.1% |
| *ReadGuard − Chỉ cảnh báo* | +0.00 ± 0.00 | +0.0 ± 0.0 | +22.8 ± 3.9 | +0.0 ± 0.0 | +22.8 ± 3.9 | -11.4 ± 1.9 | +0.0 ± 0.0 | -0.1883 ± 0.0181 | — |
| *ReadGuard − Circuit breaker* | -1.67 ± 0.37 | -22.8 ± 3.9 | +22.8 ± 3.9 | +0.0 ± 0.0 | +0.0 ± 0.0 | -1.2 ± 0.7 | +0.0 ± 0.0 | -0.0008 ± 0.0002 | — |
| *ReadGuard − Loại khi ghi* | +0.00 ± 0.00 | +0.0 ± 0.0 | +22.8 ± 3.9 | -68.4 ± 11.7 | -45.6 ± 7.8 | +0.0 ± 0.0 | +0.0 ± 0.0 | +3.5e-05 ± 0.0000 | — |

**Bảng 2.2.** Đổi đơn vị (`l_extendedprice` × 1000)

| Cách | Độ cũ (lô) | CTN: giữ số cũ | CTN: khung nhìn sạch | CTN: bỏ dòng | CTN: tổng | Số sai hiển thị | Số sai không nhãn | Sai số | Tỉ lệ dòng bị bỏ/hoàn tác |
|---|---|---|---|---|---|---|---|---|---|
| Chỉ cảnh báo | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 32.7 ± 5.9 | 0.0 ± 0.0 | 0.3705 ± 0.0455 | — |
| Circuit breaker | 1.67 ± 0.37 | 1.5 ± 0.7 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.5 ± 0.7 | 4.3 ± 1.4 | 0.0 ± 0.0 | 0.0063 ± 0.0020 | — |
| Loại khi ghi | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 47.1 ± 7.8 | 47.1 ± 7.8 | 0.3 ± 0.4 | 0.3 ± 0.4 | 0.0012 ± 0.0009 | 14.4% ± 0.3% |
| ReadGuard | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.4 | 0.0 ± 0.0 | 0.0010 ± 0.0008 | 14.4% ± 0.3% |
| *ReadGuard − Chỉ cảnh báo* | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 | +0.0 ± 0.0 | +0.0 ± 0.0 | -32.5 ± 5.9 | +0.0 ± 0.0 | -0.3696 ± 0.0453 | — |
| *ReadGuard − Circuit breaker* | -1.67 ± 0.37 | -1.5 ± 0.7 | +0.0 ± 0.0 | +0.0 ± 0.0 | -1.5 ± 0.7 | -4.0 ± 1.4 | +0.0 ± 0.0 | -0.0053 ± 0.0018 | — |
| *ReadGuard − Loại khi ghi* | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 | -47.1 ± 7.8 | -47.1 ± 7.8 | -0.1 ± 0.2 | -0.3 ± 0.4 | -0.0003 ± 0.0004 | — |

**Bảng 2.3.** NULL tăng (`l_discount`)

| Cách | Độ cũ (lô) | CTN: giữ số cũ | CTN: khung nhìn sạch | CTN: bỏ dòng | CTN: tổng | Số sai hiển thị | Số sai không nhãn | Sai số | Tỉ lệ dòng bị bỏ/hoàn tác |
|---|---|---|---|---|---|---|---|---|---|
| Chỉ cảnh báo | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0004 ± 0.0001 | — |
| Circuit breaker | 1.67 ± 0.37 | 22.8 ± 3.9 | 0.0 ± 0.0 | 0.0 ± 0.0 | 22.8 ± 3.9 | 1.2 ± 0.7 | 0.0 ± 0.0 | 0.0012 ± 0.0003 | — |
| Loại khi ghi | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 79.8 ± 13.6 | 79.8 ± 13.6 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0004 ± 0.0001 | 12.4% ± 0.3% |
| ReadGuard | 1.25 ± 0.28 | 17.1 ± 2.9 | 0.0 ± 0.0 | 0.0 ± 0.0 | 17.1 ± 2.9 | 1.2 ± 0.7 | 0.0 ± 0.0 | 0.0008 ± 0.0002 | 12.4% ± 0.3% |
| *ReadGuard − Chỉ cảnh báo* | +1.25 ± 0.28 | +17.1 ± 2.9 | +0.0 ± 0.0 | +0.0 ± 0.0 | +17.1 ± 2.9 | +1.2 ± 0.7 | +0.0 ± 0.0 | +0.0004 ± 0.0001 | — |
| *ReadGuard − Circuit breaker* | -0.42 ± 0.09 | -5.7 ± 1.0 | +0.0 ± 0.0 | +0.0 ± 0.0 | -5.7 ± 1.0 | +0.0 ± 0.0 | +0.0 ± 0.0 | -0.0004 ± 0.0001 | — |
| *ReadGuard − Loại khi ghi* | +1.25 ± 0.28 | +17.1 ± 2.9 | +0.0 ± 0.0 | -79.8 ± 13.6 | -62.7 ± 10.7 | +1.2 ± 0.7 | +0.0 ± 0.0 | +0.0004 ± 0.0001 | — |

*Chú thích Bảng 2:* "không áp dụng": tập tính rỗng ở mọi seed (ví dụ sai số khi không có báo cáo nhãn (c) nào trong cửa sổ), không ghi 0. CTN = can thiệp nhầm. Hàng in nghiêng: hiệu theo cặp seed, ± nửa KTC 95%. So với 'loại khi ghi', ReadGuard khác cùng lúc ở hai chỗ: phạm vi (từng báo cáo so với mọi báo cáo) và cách bỏ (hoàn tác theo sự kiện so với bỏ dòng). Bảng này không tách được phần nào tạo ra khác biệt.

**Kết luận.** Ở cả ba loại lỗi, ReadGuard có độ cũ thấp hơn circuit breaker (−1,67 lô ở giá trị lạ và đổi đơn vị, −0,42 lô ở NULL) và không có số sai không nhãn; ReadGuard ít can thiệp nhầm hơn circuit breaker ở đổi đơn vị (−1,5) và NULL (−5,7), nhưng ngang ở giá trị lạ (22,8 so với 22,8: khung nhìn sạch thay chỗ cho giữ số cũ ở đúng các báo cáo mà số gốc lệch không quá 1%). "Loại khi ghi" không cũ nhưng can thiệp nhầm nhiều nhất (47 đến 80 cặp, gồm cả báo cáo không đọc cột lỗi) và ở đổi đơn vị có 0,3 số sai không nhãn; ở NULL, ReadGuard cũ hơn và can thiệp nhầm nhiều hơn "chỉ cảnh báo", vốn không sai cặp nào.

**Bảng 2b.1.** Giá trị lạ (`l_returnflag` = 'X'): bỏ bớt thành phần

| Cách | Độ cũ (lô) | CTN: giữ số cũ | CTN: khung nhìn sạch | CTN: bỏ dòng | CTN: tổng | Số sai hiển thị | Số sai không nhãn | Sai số |
|---|---|---|---|---|---|---|---|---|
| ReadGuard đầy đủ | 0.00 ± 0.00 | 0.0 ± 0.0 | 22.8 ± 3.9 | 0.0 ± 0.0 | 22.8 ± 3.9 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0002 ± 0.0000 |
| Bỏ phép thử độ nhạy | 0.00 ± 0.00 | 0.0 ± 0.0 | 22.8 ± 3.9 | 0.0 ± 0.0 | 22.8 ± 3.9 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0002 ± 0.0000 |
| Bỏ khung nhìn sạch | 1.67 ± 0.37 | 22.8 ± 3.9 | 0.0 ± 0.0 | 0.0 ± 0.0 | 22.8 ± 3.9 | 1.2 ± 0.7 | 0.0 ± 0.0 | 0.0010 ± 0.0002 |
| *ReadGuard đầy đủ − Bỏ phép thử độ nhạy* | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 | +0.0 ± 0.0 | +0.0 ± 0.0 | +0.0 ± 0.0 | +0.0 ± 0.0 | +0.0000 ± 0.0000 |
| *ReadGuard đầy đủ − Bỏ khung nhìn sạch* | -1.67 ± 0.37 | -22.8 ± 3.9 | +22.8 ± 3.9 | +0.0 ± 0.0 | +0.0 ± 0.0 | -1.2 ± 0.7 | +0.0 ± 0.0 | -0.0008 ± 0.0002 |

**Bảng 2b.2.** Đổi đơn vị (`l_extendedprice` × 1000): bỏ bớt thành phần

| Cách | Độ cũ (lô) | CTN: giữ số cũ | CTN: khung nhìn sạch | CTN: bỏ dòng | CTN: tổng | Số sai hiển thị | Số sai không nhãn | Sai số |
|---|---|---|---|---|---|---|---|---|
| ReadGuard đầy đủ | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.4 | 0.0 ± 0.0 | 0.0010 ± 0.0008 |
| Bỏ phép thử độ nhạy | 0.00 ± 0.00 | 0.0 ± 0.0 | 1.5 ± 0.7 | 0.0 ± 0.0 | 1.5 ± 0.7 | 0.2 ± 0.4 | 0.0 ± 0.0 | 0.0010 ± 0.0008 |
| Bỏ khung nhìn sạch | 1.63 ± 0.38 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 4.3 ± 1.4 | 0.0 ± 0.0 | 0.0062 ± 0.0020 |
| *ReadGuard đầy đủ − Bỏ phép thử độ nhạy* | +0.00 ± 0.00 | +0.0 ± 0.0 | -1.5 ± 0.7 | +0.0 ± 0.0 | -1.5 ± 0.7 | +0.0 ± 0.0 | +0.0 ± 0.0 | +0.0000 ± 0.0000 |
| *ReadGuard đầy đủ − Bỏ khung nhìn sạch* | -1.63 ± 0.38 | +0.0 ± 0.0 | +0.0 ± 0.0 | +0.0 ± 0.0 | +0.0 ± 0.0 | -4.0 ± 1.4 | +0.0 ± 0.0 | -0.0053 ± 0.0018 |

**Bảng 2b.3.** NULL tăng (`l_discount`): bỏ bớt thành phần

| Cách | Độ cũ (lô) | CTN: giữ số cũ | CTN: khung nhìn sạch | CTN: bỏ dòng | CTN: tổng | Số sai hiển thị | Số sai không nhãn | Sai số |
|---|---|---|---|---|---|---|---|---|
| ReadGuard đầy đủ | 1.25 ± 0.28 | 17.1 ± 2.9 | 0.0 ± 0.0 | 0.0 ± 0.0 | 17.1 ± 2.9 | 1.2 ± 0.7 | 0.0 ± 0.0 | 0.0008 ± 0.0002 |
| Bỏ phép thử độ nhạy | 1.67 ± 0.37 | 22.8 ± 3.9 | 0.0 ± 0.0 | 0.0 ± 0.0 | 22.8 ± 3.9 | 1.2 ± 0.7 | 0.0 ± 0.0 | 0.0012 ± 0.0003 |
| Bỏ khung nhìn sạch | 1.25 ± 0.28 | 17.1 ± 2.9 | 0.0 ± 0.0 | 0.0 ± 0.0 | 17.1 ± 2.9 | 1.2 ± 0.7 | 0.0 ± 0.0 | 0.0008 ± 0.0002 |
| *ReadGuard đầy đủ − Bỏ phép thử độ nhạy* | -0.42 ± 0.09 | -5.7 ± 1.0 | +0.0 ± 0.0 | +0.0 ± 0.0 | -5.7 ± 1.0 | +0.0 ± 0.0 | +0.0 ± 0.0 | -0.0004 ± 0.0001 |
| *ReadGuard đầy đủ − Bỏ khung nhìn sạch* | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 | +0.0 ± 0.0 | +0.0 ± 0.0 | +0.0 ± 0.0 | +0.0 ± 0.0 | +0.0000 ± 0.0000 |

*Chú thích Bảng 2b:* Bộ 16 báo cáo chỉ có một báo cáo đọc cột lỗi mà không nhạy với lỗi (nonreturned_lines với l_returnflag), nên ở τ = 0 phép thử độ nhạy gần như không có dịp hoạt động. Giá trị của nó được kiểm ở thí nghiệm 3c.

**Kết luận.** Khung nhìn sạch tạo ra toàn bộ phần giảm độ cũ ở giá trị lạ và đổi đơn vị (bỏ nó thì độ cũ tăng 1,63 đến 1,67 lô) nhưng không giúp gì ở NULL; phép thử độ nhạy không đổi số nào ở giá trị lạ, bớt 1,5 can thiệp nhầm ở đổi đơn vị, và ở NULL giảm độ cũ 0,42 lô và can thiệp nhầm 5,7 cặp.

## 5. Thí nghiệm 3: Khi nào ReadGuard hết tốt?

### 3a. Thời gian chờ sửa W

Lỗi × 1000, W cố định, S rút theo seed, 40 lô. **Hình 2.** ![Hình 2](hinh_thuc_nghiem/hinh2_theo_W.png)

Số của Hình 2:

| W | Độ cũ: CB | Độ cũ: ReadGuard | Sai số: CB | Sai số: ReadGuard | Hiệu độ cũ (RG − CB) | Hiệu sai số (RG − CB) |
|---|---|---|---|---|---|---|
| 2 | 0.38 ± 0.00 | 0.00 ± 0.00 | 0.0012 ± 0.0009 | 0.0001 ± 0.0000 | -0.38 ± 0.00 | -0.0010 ± 0.0009 |
| 5 | 1.36 ± 0.00 | 0.00 ± 0.00 | 0.0056 ± 0.0019 | 0.0008 ± 0.0008 | -1.36 ± 0.00 | -0.0048 ± 0.0016 |
| 10 | 3.44 ± 0.00 | 0.00 ± 0.00 | 0.0130 ± 0.0031 | 0.0026 ± 0.0015 | -3.44 ± 0.00 | -0.0105 ± 0.0028 |
| 20 | 8.08 ± 0.00 | 0.00 ± 0.00 | 0.0242 ± 0.0047 | 0.0082 ± 0.0027 | -8.08 ± 0.00 | -0.0160 ± 0.0041 |

W vừa là độ dài lỗi vừa là thời gian chờ sửa, nên hình không tách được ảnh hưởng của hai yếu tố.

**Kết luận.** Hiệu độ cũ (ReadGuard − circuit breaker) tăng về độ lớn từ −0,38 lô (W = 2) tới −8,08 lô (W = 20) và hiệu sai số từ −0,0010 tới −0,0160; ReadGuard giữ độ cũ 0 ở mọi W, nhưng sai số của nó cũng tăng theo W (0,0001 lên 0,0082).

### 3b. Chất lượng phát hiện

Lỗi đổi đơn vị. Bốn mức đầu: mỗi cặp liền nhau chỉ khác một yếu tố. Hai mức gx (thêm sau khi chạy, mục 10 của kế hoạch) chỉ khác mức luật cùng hệ số ở cách cài bộ phát hiện (Great Expectations). **Bảng 3.** Số sai hiển thị và số sai không nhãn.

| Mức phát hiện | Chỉ cảnh báo: hiển thị | Chỉ cảnh báo: không nhãn | Circuit breaker: hiển thị | Circuit breaker: không nhãn | Loại khi ghi: hiển thị | Loại khi ghi: không nhãn | ReadGuard: hiển thị | ReadGuard: không nhãn |
|---|---|---|---|---|---|---|---|---|
| oracle × 1000 | 32.7 ± 5.9 | 0.0 ± 0.0 | 4.3 ± 1.4 | 0.0 ± 0.0 | 0.3 ± 0.4 | 0.3 ± 0.4 | 0.2 ± 0.4 | 0.0 ± 0.0 |
| oracle recall 0,5 × 1000 | 32.7 ± 5.9 | 0.0 ± 0.0 | 4.3 ± 1.4 | 0.0 ± 0.0 | 32.0 ± 5.9 | 32.0 ± 5.9 | 5.9 ± 2.1 | 0.0 ± 0.0 |
| luật × 1000 | 32.7 ± 5.9 | 0.0 ± 0.0 | 4.3 ± 1.4 | 0.0 ± 0.0 | 0.3 ± 0.4 | 0.3 ± 0.4 | 0.2 ± 0.4 | 0.0 ± 0.0 |
| luật × 2 | 1.5 ± 0.9 | 1.5 ± 0.9 | 1.5 ± 0.9 | 1.5 ± 0.9 | 1.5 ± 0.9 | 1.5 ± 0.9 | 1.5 ± 0.9 | 1.5 ± 0.9 |
| gx × 1000 | 32.7 ± 5.9 | 0.0 ± 0.0 | 4.3 ± 1.4 | 0.0 ± 0.0 | 0.3 ± 0.4 | 0.3 ± 0.4 | 0.2 ± 0.4 | 0.0 ± 0.0 |
| gx × 2 | 1.5 ± 0.9 | 1.5 ± 0.9 | 1.5 ± 0.9 | 1.5 ± 0.9 | 1.5 ± 0.9 | 1.5 ± 0.9 | 1.5 ± 0.9 | 1.5 ± 0.9 |

Hiệu ReadGuard − circuit breaker (theo cặp seed):

| Mức phát hiện | Số sai hiển thị | Số sai không nhãn |
|---|---|---|
| oracle × 1000 | -4.0 ± 1.4 | +0.0 ± 0.0 |
| oracle recall 0,5 × 1000 | +1.6 ± 1.1 | +0.0 ± 0.0 |
| luật × 1000 | -4.0 ± 1.4 | +0.0 ± 0.0 |
| luật × 2 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| gx × 1000 | -4.0 ± 1.4 | +0.0 ± 0.0 |
| gx × 2 | +0.0 ± 0.0 | +0.0 ± 0.0 |

**Kết luận.** Với oracle và bộ phát hiện theo luật ở × 1000, ReadGuard ít số sai hiển thị hơn circuit breaker (−4,0); khi recall còn 0,5 thì ReadGuard sai hiển thị nhiều hơn circuit breaker (+1,6 ± 1,1) dù vẫn không có số sai không nhãn, còn "loại khi ghi" có 32 số sai không nhãn; ở luật × 2 bộ phát hiện không thấy lỗi nên bốn cách như nhau (1,5 số sai không nhãn). Hai mức gx (cùng luật cài bằng Great Expectations, thêm 2026-11-21) cho đúng từng số của mức luật cùng hệ số.

### 3c. Mức lệch cho phép τ (lỗi NULL)

τ là dung sai do chủ báo cáo chọn; chỉ ReadGuard đổi theo τ. Độ đo dùng ε = 1% cố định nên so được giữa các mức τ. **Bảng 4.**

| Cách | Độ cũ (lô) | Số sai hiển thị | Số sai không nhãn |
|---|---|---|---|
| ReadGuard, τ = 0 | 1.25 ± 0.28 | 1.2 ± 0.7 | 0.0 ± 0.0 |
| ReadGuard, τ = 0.01 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| ReadGuard, τ = 0.05 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Chỉ cảnh báo (không dùng τ) | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Circuit breaker (không dùng τ) | 1.67 ± 0.37 | 1.2 ± 0.7 | 0.0 ± 0.0 |
| Loại khi ghi (không dùng τ) | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| *ReadGuard τ = 0 − CB* | -0.42 ± 0.09 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| *ReadGuard τ = 0.01 − CB* | -1.67 ± 0.37 | -1.2 ± 0.7 | +0.0 ± 0.0 |
| *ReadGuard τ = 0.05 − CB* | -1.67 ± 0.37 | -1.2 ± 0.7 | +0.0 ± 0.0 |

**Kết luận.** Ở lỗi NULL, nâng τ từ 0 lên 0,01 đưa độ cũ của ReadGuard từ 1,25 lô về 0 và số sai hiển thị từ 1,2 về 0, không thêm số sai không nhãn; τ = 0,05 cho cùng kết quả với 0,01.

## 6. Ví dụ dữ liệu thật: NYC TLC

Mẫu 1/20, 35 lô theo tuần, 8 báo cáo (ngưỡng 0,01 đặt từ M15), bộ phát hiện theo luật. Đáp án = dữ liệu có thay đổi (mã hãng mới hợp lệ). Cặp (báo cáo, lô ≥ 1); số sai tính trên các báo cáo đọc cột của sự cố (lineage). Một lần chạy, không có KTC. Số: `bench/runs/thuc_nghiem/tlc/bang5.csv`.

**Bảng 5 (trước khi người vận hành xác nhận).**

| Cách | Cặp hiện số cũ | Cặp bị can thiệp | Cặp che thay đổi hợp lệ | Số sai hiển thị | Số sai không nhãn |
|---|---|---|---|---|---|
| Chỉ cảnh báo | 0 | 0 | 0 | 0 | 0 |
| Circuit breaker | 78 | 78 | 50 | 50 | 0 |
| Loại khi ghi | 0 | 224 | 78 | 38 | 38 |
| ReadGuard, τ = 0.01 | 21 | 49 | 49 | 49 | 0 |
| ReadGuard, τ = 0 | 22 | 78 | 50 | 50 | 0 |

**Bảng 5 (người vận hành xác nhận sau 2 lô).**

| Cách | Cặp hiện số cũ | Cặp bị can thiệp | Cặp che thay đổi hợp lệ | Số sai hiển thị | Số sai không nhãn |
|---|---|---|---|---|---|
| Chỉ cảnh báo | 0 | 0 | 0 | 0 | 0 |
| Circuit breaker | 12 | 12 | 8 | 8 | 0 |
| Loại khi ghi | 0 | 48 | 11 | 7 | 7 |
| ReadGuard, τ = 0.01 | 3 | 7 | 7 | 7 | 0 |
| ReadGuard, τ = 0 | 4 | 12 | 8 | 8 | 0 |

*Chú thích Bảng 5:* τ = 0,01 ở đây là ngoại lệ duy nhất của quy tắc τ = 0; τ chỉ ảnh hưởng tới ReadGuard.

**Kết luận.** Ở TLC, nơi thay đổi là hợp lệ, "chỉ cảnh báo" là cách duy nhất không che thay đổi nào; ReadGuard (τ = 0,01) che 49 cặp so với 50 của circuit breaker và 78 của loại khi ghi, và sau khi người vận hành xác nhận còn 7 cặp so với 8 và 11. "Loại khi ghi" là cách duy nhất có số sai không nhãn (38 trước, 7 sau khi xác nhận).

## 7. Kết luận theo quy tắc của kế hoạch (mục 8)

Hiệu = ReadGuard − circuit breaker theo cặp seed, ± nửa KTC 95%. Kết luận tính tự động từ số, không chỉnh tay.

| Thí nghiệm | Giả thuyết | Hiệu | Kết luận |
|---|---|---|---|
| TN2, Giá trị lạ (`l_returnflag` = 'X') | độ cũ thấp hơn | -1.67 ± 0.37 | đúng |
| TN2, Giá trị lạ (`l_returnflag` = 'X') | can thiệp nhầm (tổng) ít hơn | +0.0 ± 0.0 | không kết luận được |
| TN2, Giá trị lạ (`l_returnflag` = 'X') | số sai không nhãn không nhiều hơn (cận trên ≤ 0,5) | +0.0 ± 0.0 | đúng |
| TN2, Đổi đơn vị (`l_extendedprice` × 1000) | độ cũ thấp hơn | -1.67 ± 0.37 | đúng |
| TN2, Đổi đơn vị (`l_extendedprice` × 1000) | can thiệp nhầm (tổng) ít hơn | -1.5 ± 0.7 | đúng |
| TN2, Đổi đơn vị (`l_extendedprice` × 1000) | số sai không nhãn không nhiều hơn (cận trên ≤ 0,5) | +0.0 ± 0.0 | đúng |
| TN2, NULL tăng (`l_discount`) | độ cũ thấp hơn | -0.42 ± 0.09 | đúng |
| TN2, NULL tăng (`l_discount`) | can thiệp nhầm (tổng) ít hơn | -5.7 ± 1.0 | đúng |
| TN2, NULL tăng (`l_discount`) | số sai không nhãn không nhiều hơn (cận trên ≤ 0,5) | +0.0 ± 0.0 | đúng |
| 3a | hiệu độ cũ (lô) (RG − CB) giảm dần qua W = 2, 5, 10, 20 | -0.38, -1.36, -3.44, -8.08 | đúng |
| 3a | hiệu sai số (RG − CB) giảm dần qua W = 2, 5, 10, 20 | -0.0010, -0.0048, -0.0105, -0.0160 | đúng |
| 3b | mất lợi thế ở oracle recall 0,5 × 1000: KTC hiệu số sai không nhãn chứa 0 hoặc RG tệ hơn | +0.0 ± 0.0 | đúng |
| 3b | mất lợi thế ở luật × 2: KTC hiệu số sai không nhãn chứa 0 hoặc RG tệ hơn | +0.0 ± 0.0 | đúng |
| 3b | tổng hợp (đúng nếu đúng ở recall 0,5 HOẶC luật × 2) |  | đúng |

## 8. Chỗ ReadGuard thua

Liệt kê tự động, không lọc tay: mọi ô mà ReadGuard tệ hơn một cách khác (gồm cả hai bản bỏ bớt thành phần) với KTC 95% của hiệu theo cặp seed nằm hẳn trên 0. Mọi độ đo ở đây thấp hơn là tốt hơn.

- `tn2_new_value`, τ = 0: CTN: khung nhìn sạch của ReadGuard cao hơn Chỉ cảnh báo (+22.8 ± 3.9)
- `tn2_new_value`, τ = 0: CTN: tổng của ReadGuard cao hơn Chỉ cảnh báo (+22.8 ± 3.9)
- `tn2_new_value`, τ = 0: CTN: khung nhìn sạch của ReadGuard cao hơn Circuit breaker (+22.8 ± 3.9)
- `tn2_new_value`, τ = 0: CTN: khung nhìn sạch của ReadGuard cao hơn Loại khi ghi (+22.8 ± 3.9)
- `tn2_new_value`, τ = 0: Sai số của ReadGuard cao hơn Loại khi ghi (+3.5e-05 ± 0.0000)
- `tn2_new_value`, τ = 0: CTN: khung nhìn sạch của ReadGuard cao hơn Bỏ khung nhìn sạch (+22.8 ± 3.9)
- `tn2_null_spike`, τ = 0: Độ cũ (lô) của ReadGuard cao hơn Chỉ cảnh báo (+1.25 ± 0.28)
- `tn2_null_spike`, τ = 0: CTN: giữ số cũ của ReadGuard cao hơn Chỉ cảnh báo (+17.1 ± 2.9)
- `tn2_null_spike`, τ = 0: CTN: tổng của ReadGuard cao hơn Chỉ cảnh báo (+17.1 ± 2.9)
- `tn2_null_spike`, τ = 0: Số sai hiển thị của ReadGuard cao hơn Chỉ cảnh báo (+1.2 ± 0.7)
- `tn2_null_spike`, τ = 0: Sai số của ReadGuard cao hơn Chỉ cảnh báo (+0.0004 ± 0.0001)
- `tn2_null_spike`, τ = 0: Độ cũ (lô) của ReadGuard cao hơn Loại khi ghi (+1.25 ± 0.28)
- `tn2_null_spike`, τ = 0: CTN: giữ số cũ của ReadGuard cao hơn Loại khi ghi (+17.1 ± 2.9)
- `tn2_null_spike`, τ = 0: Số sai hiển thị của ReadGuard cao hơn Loại khi ghi (+1.2 ± 0.7)
- `tn2_null_spike`, τ = 0: Sai số của ReadGuard cao hơn Loại khi ghi (+0.0004 ± 0.0001)
- `tn3b_recall05`, τ = 0: Độ cũ (lô) của ReadGuard cao hơn Chỉ cảnh báo (+1.55 ± 0.35)
- `tn3b_recall05`, τ = 0: Số sai hiển thị của ReadGuard cao hơn Circuit breaker (+1.6 ± 1.1)
- `tn3b_recall05`, τ = 0: Sai số của ReadGuard cao hơn Circuit breaker (+0.0025 ± 0.0019)
- `tn3b_recall05`, τ = 0: Độ cũ (lô) của ReadGuard cao hơn Loại khi ghi (+1.55 ± 0.35)

**TLC** (một lần chạy, không có KTC: liệt kê mọi ô ReadGuard có số lớn hơn):

- TLC, trước khi xác nhận, τ = 0.01: cặp hiện số cũ của ReadGuard 21 > Chỉ cảnh báo 0
- TLC, trước khi xác nhận, τ = 0.01: cặp bị can thiệp của ReadGuard 49 > Chỉ cảnh báo 0
- TLC, trước khi xác nhận, τ = 0.01: cặp che thay đổi hợp lệ của ReadGuard 49 > Chỉ cảnh báo 0
- TLC, trước khi xác nhận, τ = 0.01: số sai hiển thị của ReadGuard 49 > Chỉ cảnh báo 0
- TLC, trước khi xác nhận, τ = 0.01: cặp hiện số cũ của ReadGuard 21 > Loại khi ghi 0
- TLC, trước khi xác nhận, τ = 0.01: số sai hiển thị của ReadGuard 49 > Loại khi ghi 38
- TLC, trước khi xác nhận, τ = 0: cặp hiện số cũ của ReadGuard 22 > Chỉ cảnh báo 0
- TLC, trước khi xác nhận, τ = 0: cặp bị can thiệp của ReadGuard 78 > Chỉ cảnh báo 0
- TLC, trước khi xác nhận, τ = 0: cặp che thay đổi hợp lệ của ReadGuard 50 > Chỉ cảnh báo 0
- TLC, trước khi xác nhận, τ = 0: số sai hiển thị của ReadGuard 50 > Chỉ cảnh báo 0
- TLC, trước khi xác nhận, τ = 0: cặp hiện số cũ của ReadGuard 22 > Loại khi ghi 0
- TLC, trước khi xác nhận, τ = 0: số sai hiển thị của ReadGuard 50 > Loại khi ghi 38
- TLC, xác nhận sau 2 lô, τ = 0.01: cặp hiện số cũ của ReadGuard 3 > Chỉ cảnh báo 0
- TLC, xác nhận sau 2 lô, τ = 0.01: cặp bị can thiệp của ReadGuard 7 > Chỉ cảnh báo 0
- TLC, xác nhận sau 2 lô, τ = 0.01: cặp che thay đổi hợp lệ của ReadGuard 7 > Chỉ cảnh báo 0
- TLC, xác nhận sau 2 lô, τ = 0.01: số sai hiển thị của ReadGuard 7 > Chỉ cảnh báo 0
- TLC, xác nhận sau 2 lô, τ = 0.01: cặp hiện số cũ của ReadGuard 3 > Loại khi ghi 0
- TLC, xác nhận sau 2 lô, τ = 0: cặp hiện số cũ của ReadGuard 4 > Chỉ cảnh báo 0
- TLC, xác nhận sau 2 lô, τ = 0: cặp bị can thiệp của ReadGuard 12 > Chỉ cảnh báo 0
- TLC, xác nhận sau 2 lô, τ = 0: cặp che thay đổi hợp lệ của ReadGuard 8 > Chỉ cảnh báo 0
- TLC, xác nhận sau 2 lô, τ = 0: số sai hiển thị của ReadGuard 8 > Chỉ cảnh báo 0
- TLC, xác nhận sau 2 lô, τ = 0: cặp hiện số cũ của ReadGuard 4 > Loại khi ghi 0
- TLC, xác nhận sau 2 lô, τ = 0: số sai hiển thị của ReadGuard 8 > Loại khi ghi 7

## 9. Thay đổi so với kế hoạch

Chép nguyên mục 10 của `KE_HOACH_THUC_NGHIEM.md`:

Ghi trong lúc cài đặt, TRƯỚC khi chạy đầy đủ (chưa thấy kết quả của lần chạy đầy đủ nào):

1. **Phần TLC chạy bằng tiến trình con** `python -m demo tlc-thuc-nghiem` từ `python -m bench thuc_nghiem`, vì bench không
   được import demo (luật phụ thuộc một chiều). Hai bên nối qua `bench/runs/thuc_nghiem/tlc/cap_tlc.parquet`.
2. **TLC, phạm vi của số sai:** các báo cáo đọc cột của ít nhất một sự cố mà bộ phát hiện mở trong nghiên cứu (cùng một
   tập ở trước và sau khi xác nhận).
3. **TLC, loại khi ghi:** khi còn sự cố được dùng (sau thao tác của người vận hành), mọi báo cáo đọc bảng hiện số trên
   `v_drop`; `v_drop` bỏ mọi dòng đang bị đánh dấu nghi lỗi, kể cả dòng của sự cố đã được xác nhận nếu cùng lúc còn sự
   cố khác mở (xấp xỉ: không tách được theo sự cố).
4. **"Giữ số cũ" gồm giữ lần trước (circuit breaker) và pin (ReadGuard, bản bỏ khung nhìn sạch).**
5. **Tỉ lệ dòng bị bỏ/hoàn tác:** trung bình qua các lô của cửa sổ có sự cố mở; tử số = số dòng đang bị đánh dấu nghi
   lỗi ở lô đó; như nhau cho loại khi ghi và ReadGuard (cùng tập dòng nghi lỗi).
6. **Bảng 2, 2b, 3, 4 có thêm hàng hiệu theo cặp seed** (ReadGuard − từng cách), để đọc trực tiếp quy tắc kết luận; Hình 1
   dùng thang log vì số của "chỉ cảnh báo" lớn gấp nhiều lần đáp án.
7. **"Chỗ ReadGuard thua" xét cả hai bản bỏ bớt thành phần và mọi mức τ của 3c;** với TLC (một lần chạy, không có KTC),
   liệt kê riêng mọi ô ReadGuard có số lớn hơn.
8. **Mã:** `simulate_batch` và `_map` chuyển từ `bench/overview.py` sang `bench/run.py` (vẫn import lại ở overview, hành vi
   không đổi) để module thực nghiệm dùng được mà không gọi ngược lên overview (`tests/test_architecture.py`).
9. **Hình và bảng ở `bench/hinh_thuc_nghiem/` và `bench/BAO_CAO_THUC_NGHIEM.md`;** kết quả thô ở
   `bench/runs/thuc_nghiem/`. Câu kết luận đọc từ `bench/thuc_nghiem/ket_luan.yaml`, viết sau khi có số.

Ghi SAU khi đã chạy đầy đủ (2026-11-21; không đổi tham số, ngưỡng hay tiêu chí nào đã có):

10. **Thí nghiệm 3b thêm hai mức "gx × 1000" và "gx × 2":** cùng luật của bộ phát hiện theo luật nhưng cài bằng Great
    Expectations (`GXDetector`); mỗi mức chỉ khác mức "luật" cùng hệ số ở cách cài. Bốn mức cũ và mọi bảng
    khác giữ nguyên số. Quy tắc kết luận của 3b không đổi (vẫn xét ở recall 0,5 và luật × 2).
