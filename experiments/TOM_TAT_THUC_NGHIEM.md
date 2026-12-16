# Thực nghiệm ReadGuard: CH1, CH2, CH3, CH5

Mô tả thiết kế và kết quả đo của bốn câu hỏi CH1, CH2, CH3, CH5 trong thực nghiệm chính (mục 4.4 của khóa luận).
Mọi số lấy từ `muc_4_4_viet_lai.md` (Bảng 4.5–4.8, 4.10, 4.11, Hình 4.7) và `results/metrics_seed.parquet`.

---

## 0. Nhắc lại: ReadGuard làm gì

Khi có sự cố dữ liệu, ReadGuard quyết định riêng cho **từng báo cáo**:

| Chế độ | Khi nào | Hiển thị gì |
|---|---|---|
| **FULL** | Báo cáo không đọc cột lỗi (biết nhờ lineage) | Số mới, bình thường |
| **PASS** | Có đọc cột lỗi, nhưng thử thay các dòng nghi lỗi bằng vài giá trị giả định (*phép thử độ nhạy*) thì kết quả lệch không quá τ | Số mới, kèm khoảng [min; max] |
| **CLEAN** | Lỗi làm lệch thật và lỗi đủ chắc chắn để sửa | Số tính lại trên dữ liệu đã bỏ hoặc hoàn tác dòng lỗi |
| **PIN** | Không sửa được | Số của lô cuối cùng trước sự cố |

---

## 1. Thiết lập chung

### 1.1. Ý tưởng chung

Mô phỏng một nguồn dữ liệu đổ vào theo lô. Giữa chừng nguồn **bị lỗi một thời gian rồi được sửa**. Ở mỗi lô, ghi lại con số mà mỗi cách xử lý hiển thị trên từng báo cáo, rồi so với **đáp án**: chạy lại đúng chuỗi dữ liệu đó nhưng không chèn lỗi. ReadGuard dùng đúng hàm quyết định của sản phẩm.

Kế hoạch (giả thuyết, độ đo, quy tắc kết luận) được **viết và khóa trước khi chạy**. Một thí nghiệm trong kế hoạch, lưới thời gian lỗi × thời gian chờ sửa, đã bị bỏ trước khi chạy để tiết kiệm thời gian. Vì vậy không có kết luận nào về thời gian chờ sửa.

**Môi trường:** Python + DuckDB, máy 12 luồng, 15 GB RAM.

### 1.2. Dữ liệu, lỗi, báo cáo

- **Dữ liệu:** TPC-H quy mô 0,1, gồm bảng dòng hàng (~600 nghìn dòng) và bảng đơn hàng, sinh dưới dạng nhật ký thay đổi (CDC) theo lô.
- **Ba dạng lỗi:**
  - **Giá trị mới:** cờ trả hàng ghi 'X' thay cho 'R'.
  - **Đổi đơn vị:** giá bị nhân k, mặc định k = 1.000.
  - **Gia tăng NULL:** cột chiết khấu bị bỏ trống, cả ở dòng mới lẫn sự kiện sửa.
- **Cách chèn:**
  - Mỗi thao tác đủ điều kiện bị lỗi với xác suất 30%.
  - Một nửa số sự kiện sửa bị lỗi còn kèm một thay đổi hợp lệ.
  - Lỗi bắt đầu ở lô S ∈ {5..15} và kéo dài W ∈ {3, 5, 8} lô; sau đó nguồn sửa hết.
  - Mỗi dạng lỗi có **30 kịch bản**. Cửa sổ đánh giá kéo dài từ lô S đến lô S + W + 5.
- **Báo cáo:** 44 báo cáo, trong đó có **3 cụm** đặt cạnh nhau trên dashboard và phải khớp nhau (tổng bằng tổng các nhóm, tỷ lệ bằng tử chia mẫu).
- **Bộ phát hiện mặc định:** biết đáp án. Nó gán mức chắc chắn `exact` cho giá trị mới, `high` cho đổi đơn vị khi k ≥ 10, `low` khi k < 10, và `approx` cho NULL. CLEAN chỉ được phép khi mức là `exact` hoặc `high`.

### 1.3. So với ai

| Cách | Làm gì khi báo cáo đọc cột đang lỗi |
|---|---|
| Cảnh báo | Vẫn hiện số hiện tại, kèm cảnh báo |
| Ngắt lan truyền | Giữ số trước sự cố cho đúng các báo cáo đọc cột lỗi. Cài ở dạng tốt nhất, có dùng lineage |
| Loại bỏ bản ghi lỗi | Bỏ dòng nghi lỗi cho mọi báo cáo đọc bảng, không gắn nhãn |
| **ReadGuard** | Chọn FULL / PASS / CLEAN / PIN cho từng báo cáo |
| *Oracle chọn chế độ* | Cận trên lý thuyết: biết đáp án nên chọn số gần đúng nhất trong ba số (hiện tại, CLEAN, PIN). Không chạy được ngoài đời |

Ngưỡng τ = ε = 1%.

### 1.4. Đo cái gì

Mỗi độ đo tính trên các cặp (báo cáo, lô) trong cửa sổ đánh giá.

| Độ đo | Ý nghĩa |
|---|---|
| Độ cũ | Số hiển thị chậm bao nhiêu lô |
| Sai số TB | Độ lệch trung bình so với đáp án |
| Sai > ε | Tỷ lệ cặp lệch quá 1% |
| Sai không nhãn | Số sai mà người đọc không được báo |
| Can thiệp nhầm | Số vốn đúng nhưng vẫn bị giữ cũ hoặc lọc bớt |
| Vi phạm nhất quán | Các báo cáo trong cùng cụm không khớp nhau |
| Vi phạm PASS | Đã cho qua nhưng thực ra lệch quá τ |
| Độ phủ khoảng | Đáp án có nằm trong [min; max] hay không |

**Thống kê:**
- Khoảng tin cậy 95% bằng bootstrap 10.000 lần trên các kịch bản.
- So hai cách theo cặp kịch bản bằng Wilcoxon, hiệu chỉnh Holm.
- Giả thuyết được **xác nhận** khi khoảng tin cậy nằm hẳn về phía giả thuyết và p < 0,05; **bác bỏ** khi khoảng tin cậy nằm hẳn về phía ngược lại và p < 0,05; còn lại là **không kết luận được**.

### 1.5. Bốn câu hỏi

| | Câu hỏi | Bảng |
|---|---|---|
| CH1 | ReadGuard so với các cách hiện có thế nào? | 4.5, 4.6 |
| CH2 | Mỗi bộ phận đóng góp gì? | 4.7 |
| CH3 | Ngưỡng τ ảnh hưởng ra sao, PASS có đáng tin không? | 4.8 |
| CH5 | Khi điều kiện không lý tưởng thì sao? | 4.10, 4.11, Hình 4.7 |

---

## 2. CH1: ReadGuard so với các cách đang dùng

**Hỏi gì:** Nếu thay cách xử lý hiện có bằng ReadGuard thì người xem dashboard được gì và mất gì?

**Vì sao hỏi:** Đây là câu hỏi chính của đề tài. Các cách hiện có xử lý "một kiểu cho tất cả"; ReadGuard quyết định theo từng báo cáo. Cần chứng minh việc đó đáng làm.

**Làm thế nào:**
- Năm cách chạy trên cùng 30 kịch bản mỗi dạng lỗi, cùng một dòng dữ liệu, nên khác biệt chỉ do cách xử lý.
- Đo năm độ đo chính.
- Đo thêm sự nhất quán trong 3 cụm báo cáo.

### Kết quả (Bảng 4.5, trung bình qua 30 kịch bản, KTC 95% trong ngoặc)

| Dạng lỗi | Cách | Độ cũ (lô) | Sai số TB | Sai > ε | Sai không nhãn | Can thiệp nhầm |
|---|---|---|---|---|---|---|
| Giá trị mới | Cảnh báo | 0,00 | 2,3% [2,1; 2,5] | 5,4% | 0,0% | 0,0% |
| Giá trị mới | Ngắt lan truyền | 0,35 [0,29; 0,41] | 1,1% [0,9; 1,2] | 4,4% | 0,0% | 5,2% |
| Giá trị mới | Loại bỏ bản ghi lỗi | 0,00 | 0,4% [0,3; 0,5] | 5,1% | 5,1% | 40,1% |
| Giá trị mới | **ReadGuard** | **0,00** | **0,3%** [0,3; 0,4] | **4,2%** | 0,0% | **0,0%** |
| Giá trị mới | Oracle | 0,02 | 0,3% | 3,9% | 2,3% | 0,0% |
| Đổi đơn vị | Cảnh báo | 0,00 | 11,1% [10,1; 12,1] | 13,9% | 0,0% | 0,0% |
| Đổi đơn vị | Ngắt lan truyền | 0,56 [0,46; 0,66] | 1,9% [1,6; 2,3] | 7,3% | 0,0% | 3,0% |
| Đổi đơn vị | Loại bỏ bản ghi lỗi | 0,00 | 1,0% [0,9; 1,2] | 12,1% | 12,1% | 34,4% |
| Đổi đơn vị | **ReadGuard** | **0,00** | **0,6%** [0,5; 0,7] | **6,4%** | 0,0% | **0,0%** |
| Đổi đơn vị | Oracle | 0,13 | 0,6% | 6,4% | 0,6% | 1,2% |
| NULL | Cảnh báo | 0,00 | **0,5%** [0,4; 0,6] | 6,2% | 0,0% | 0,0% |
| NULL | Ngắt lan truyền | 0,42 [0,34; 0,49] | 1,4% [1,2; 1,7] | 5,3% | 0,0% | 6,6% |
| NULL | Loại bỏ bản ghi lỗi | 0,00 | 1,3% [1,1; 1,5] | 15,2% | 15,2% | 39,6% |
| NULL | **ReadGuard** | 0,24 [0,20; 0,29] | 1,4% [1,2; 1,7] | 5,3% | 0,0% | 1,1% |
| NULL | Oracle | 0,09 | 0,4% | 5,1% | 0,8% | 5,5% |

### Sự nhất quán (Bảng 4.6): tỷ lệ cặp (cụm, lô) vi phạm ràng buộc đối chiếu

| Cách | Giá trị mới | Đổi đơn vị | NULL |
|---|---|---|---|
| Cảnh báo | 0,0% | 0,0% | 15,1% |
| Ngắt lan truyền | 15,1% | 15,1% | 15,1% |
| Loại bỏ bản ghi lỗi | 0,0% | 0,0% | 0,0% |
| **ReadGuard** | 12,3% | 15,1% | 15,1% |
| Oracle | 13,2% | 15,1% | 15,1% |

### Đọc kết quả

- **Thắng Ngắt lan truyền về độ mới và can thiệp nhầm** ở cả ba dạng lỗi:
  - độ cũ thấp hơn 0,35 / 0,56 / 0,17 lô;
  - can thiệp nhầm thấp hơn 5,20 / 3,03 / 5,51 điểm phần trăm;
  - cả sáu hiệu đều xác nhận, p < 0,001.
- **Về độ đúng, lợi thế hẹp hơn:**
  - Ở đổi đơn vị, sai > ε thấp hơn có ý nghĩa (6,4% so với 7,3%).
  - Ở giá trị mới, hiệu −0,19 điểm không còn ý nghĩa sau hiệu chỉnh Holm.
  - Ở NULL, hai cách bằng nhau ở mọi kịch bản.
- **Thắng Cảnh báo về sai số** ở giá trị mới (0,3% so với 2,3%) và đổi đơn vị (0,6% so với 11,1%).
- **Thua Cảnh báo ở NULL** (1,4% so với 0,5%), nên giả thuyết H4 bị bác bỏ ở dạng lỗi này. Ở NULL không có giá trị đúng để khôi phục, nên ReadGuard không được dùng CLEAN và phải PIN; số cũ lệch đáp án hơn số hiện tại. Tuy vậy, tỷ lệ sai > ε của ReadGuard vẫn thấp hơn (5,3% so với 6,2%).
- **Loại bỏ bản ghi lỗi** không cũ, nhưng can thiệp nhầm 34–40% và mọi số sai của nó đều không có nhãn (5,1–15,2%).
- **Sai không nhãn** bằng 0 ở Cảnh báo, Ngắt lan truyền và ReadGuard, nên độ đo này không phân biệt được ba cách.
- **So với Oracle:** gần bằng ở đổi đơn vị (δ trên cặp bị ảnh hưởng 3,65% so với 3,59%) và ở giá trị mới (3,48% so với 3,19%). Khoảng cách lớn ở NULL (11,98% so với 3,67%): ở dạng lỗi này, sai số chủ yếu do **chọn chế độ** chưa tốt.
- **Biến thể mã ngẫu nhiên** của giá trị mới: thứ tự giữ nguyên (ReadGuard 0,3% < Ngắt lan truyền 1,1% < Cảnh báo 2,3%). Riêng Loại bỏ bản ghi lỗi tăng lên 1,4%.
- **Điểm yếu về nhất quán:** ReadGuard vi phạm 12–15%, chỉ tốt hơn Ngắt lan truyền ở giá trị mới. Lý do: báo cáo A ở FULL vẫn tính dòng nghi lỗi, còn báo cáo B đặt cạnh ở CLEAN hoặc PIN thì không tính, nên hai số không khớp.

---

## 3. CH2: Mỗi bộ phận đóng góp gì (ablation)

**Hỏi gì:** ReadGuard có ba bộ phận: khung nhìn sạch (CLEAN), phép thử độ nhạy (PASS) và lọc theo lineage (FULL). Bỏ từng cái thì mất gì?

**Vì sao hỏi:** Để chứng minh không bộ phận nào thừa, và biết lợi thế ở CH1 đến từ đâu.

**Làm thế nào:** Ba bản ReadGuard, mỗi bản tắt một bộ phận, chạy trên đúng các kịch bản của CH1:
- **noCLEAN:** chỗ nào lẽ ra dùng CLEAN thì dùng PIN.
- **noPASS:** bỏ phép thử độ nhạy.
- **noFULL:** bỏ lọc lineage, nên mọi báo cáo đều qua phép thử độ nhạy.

### Kết quả (Bảng 4.7)

| Dạng lỗi | Biến thể | Độ cũ (lô) | Sai số TB | Sai > ε | Can thiệp nhầm | Vi phạm nhất quán |
|---|---|---|---|---|---|---|
| Giá trị mới | ReadGuard | 0,00 | 0,3% | 4,2% | 0,0% | 12,3% |
| Giá trị mới | noCLEAN | **0,19** | **0,9%** | 4,0% | 0,0% | 14,5% |
| Giá trị mới | noPASS | 0,00 | 0,3% | 4,2% | **5,2%** | 12,3% |
| Giá trị mới | noFULL | 0,00 | 0,4% | 5,1% | 0,9% | **0,0%** |
| Đổi đơn vị | ReadGuard | 0,00 | 0,6% | 6,4% | 0,0% | 15,1% |
| Đổi đơn vị | noCLEAN | **0,47** | **1,9%** | 7,1% | 0,0% | 15,1% |
| Đổi đơn vị | noPASS | 0,00 | 0,6% | 6,4% | **3,0%** | 15,1% |
| Đổi đơn vị | noFULL | 0,00 | 0,6% | 6,4% | 0,0% | 15,1% |
| NULL | ReadGuard | 0,24 | 1,4% | 5,3% | 1,1% | 15,1% |
| NULL | noCLEAN | 0,24 | 1,4% | 5,3% | 1,1% | 15,1% |
| NULL | noPASS | **0,42** | 1,4% | 5,3% | **6,6%** | 15,1% |
| NULL | noFULL | 0,24 | 1,4% | 5,3% | 1,1% | 15,1% |

### Đọc kết quả

| Bỏ đi | Mất gì |
|---|---|
| CLEAN | **Mất độ mới.** Độ cũ từ 0 lên 0,19 / 0,47 lô; sai số tăng ba lần (0,3% → 0,9%; 0,6% → 1,9%). Ở giá trị mới, sai > ε lại thấp hơn một chút (4,0% so với 4,2%). Ở NULL không khác gì, vì CLEAN vốn không được phép |
| PASS | **Can thiệp nhầm tăng** lên 5,2% / 3,0% / 6,6% mà sai số không giảm. Ở NULL, độ cũ còn tăng từ 0,24 lên 0,42 lô |
| Lọc lineage | **Hai chiều.** Ở giá trị mới, can thiệp nhầm tăng lên 0,9% và sai > ε lên 5,1%, nhưng vi phạm nhất quán giảm từ 12,3% về 0. Ở hai dạng còn lại không đổi |

**Kết luận:**
- CLEAN là nguồn của độ mới.
- PASS giảm can thiệp nhầm.
- Lọc lineage đổi một phần sự nhất quán lấy việc ít can thiệp hơn. Điều này giải thích điểm yếu nhất quán ở CH1.

---

## 4. CH3: Ngưỡng τ và việc cho qua (PASS) có đáng tin không

**Hỏi gì:**
1. τ lớn thì cho qua nhiều hơn. Đánh đổi giữa độ mới và độ đúng thực tế ra sao?
2. Khi ReadGuard nói "lệch không quá τ, cho qua", điều đó có đúng không?
3. Khoảng [min; max] có thật sự chứa đáp án không?

**Vì sao hỏi:** PASS là lời hứa với người đọc. Nếu lời hứa sai thì ReadGuard nguy hiểm hơn chỉ cảnh báo.

**Làm thế nào:** Chạy ReadGuard với τ = 0; 0,5%; 1%; 2%; 5% trên cả ba dạng lỗi. Đo thêm vi phạm PASS và độ phủ khoảng, gộp trên mọi cặp PASS.

### Kết quả (Bảng 4.8)

| Dạng lỗi | τ | Tỷ lệ PASS | Độ cũ | Sai số TB | Can thiệp nhầm | Vi phạm PASS | Độ phủ khoảng |
|---|---|---|---|---|---|---|---|
| Giá trị mới | 0% | 0,7% | 0,00 | 0,3% | 4,5% | 0/108 | — |
| Giá trị mới | 0,5% | 4,8% | 0,00 | 0,3% | 0,1% | 0/750 | 100% |
| Giá trị mới | 1% | 4,9% | 0,00 | 0,3% | 0,0% | 0/760 | 100% |
| Giá trị mới | 2% | 5,2% | 0,00 | 0,3% | 0,0% | 0/808 | 100% |
| Giá trị mới | 5% | 6,3% | 0,00 | 0,4% | 0,0% | 0/975 | 100% |
| Đổi đơn vị | 0% | 1,0% | 0,00 | 0,6% | 1,9% | 0/143 | 100% |
| Đổi đơn vị | 0,5% | 2,4% | 0,00 | 0,6% | 0,2% | 0/370 | 100% |
| Đổi đơn vị | 1% | 2,6% | 0,00 | 0,6% | 0,0% | 0/400 | 100% |
| Đổi đơn vị | 2% | 2,6% | 0,00 | 0,6% | 0,0% | 0/407 | 100% |
| Đổi đơn vị | 5% | 2,9% | 0,00 | 0,6% | 0,0% | **6/452 (1,33%)** | 100% |
| NULL | 0% | 2,1% | 0,35 | 1,4% | 4,4% | **288/320 (90%)** | **10%** |
| NULL | 0,5% | 5,0% | 0,26 | 1,4% | 1,3% | 0/770 | **62,6%** |
| NULL | 1% | 5,1% | 0,24 | 1,4% | 1,1% | 0/800 | **64,0%** |
| NULL | 2% | 5,2% | 0,24 | 1,4% | 1,1% | 0/804 | **64,2%** |
| NULL | 5% | 6,2% | 0,23 | 1,4% | 0,8% | 0/951 | **69,7%** |

### Đọc kết quả

- **τ chủ yếu giảm can thiệp nhầm**, gần như không đổi độ cũ và sai số. Ở giá trị mới, can thiệp nhầm là 4,5% khi τ = 0 và 0% khi τ = 1%. Chỉ ở NULL mới có đánh đổi độ cũ: 0,35 lô khi τ = 0, khoảng 0,24 lô từ τ = 0,5%.
- Giả thuyết "τ tăng thì độ cũ không tăng và sai số không giảm" (H11) **sai**: ở NULL, sai số giảm nhẹ tại τ = 5%.
- **Lời hứa PASS được giữ ở τ = 1%**: 0 cặp vi phạm ở cả ba dạng lỗi (H12 đúng). Ở τ = 5% với đổi đơn vị có 6/452 cặp vi phạm.
- **Khoảng [min; max] không đáng tin ở NULL**: chỉ phủ 64% cặp PASS, nên H13 (≥ 95%) **sai**.
  - Mọi cặp không được phủ thuộc hai báo cáo lọc `discount BETWEEN 0.05 AND 0.07`.
  - Phép thử chỉ thay NULL bằng hai giá trị ở hai đầu (phân vị 5% và 95%). Cả hai đều rơi ra ngoài khoảng lọc, nên cho cùng một kết quả, và ReadGuard tưởng báo cáo không nhạy với lỗi.
  - Với τ = 0, đây là lý do 288/320 cặp PASS lệch quá τ.
- **Bài học:** phép thử độ nhạy ngầm giả định kết quả thay đổi đều theo giá trị thay thế. Báo cáo lọc theo khoảng phá vỡ giả định đó.

---

## 5. CH5: Khi điều kiện không lý tưởng

**Hỏi gì:** CH1–CH3 dùng bộ phát hiện hoàn hảo. Ngoài đời bộ phát hiện bỏ sót hoặc báo nhầm, lỗi có thể ít hoặc nhiều. ReadGuard còn tốt không?

**Vì sao hỏi:** Để biết lợi thế của ReadGuard phụ thuộc điều kiện gì.

CH5 gồm ba thí nghiệm con.

### 5a. Bộ phát hiện kém (Bảng 4.10)

**Làm thế nào:** Thay bộ phát hiện hoàn hảo bằng:
- bộ báo nhầm: precision 0,75, tức một phần tư dòng bị đánh dấu thực ra đúng;
- bộ bỏ sót: recall 0,9 / 0,75 / 0,5, tức bỏ sót 10% / 25% / 50% dòng lỗi;
- bộ luật của sản phẩm;
- Great Expectations.

**Kết quả: tỷ lệ cặp sai > ε**

| Dạng lỗi | Bộ phát hiện | Cảnh báo | Ngắt lan truyền | Loại bỏ (không nhãn) | ReadGuard | Sai số TB: RG − Ngắt lan truyền | Vi phạm PASS của RG |
|---|---|---|---|---|---|---|---|
| Giá trị mới | Biết đáp án | 5,4% | 4,4% | 5,1% | 4,2% | −0,72 [−0,83; −0,62] | 0,00% |
| Giá trị mới | Precision 0,75 | 5,4% | 4,4% | 5,3% | 4,2% | −0,70 | 0,67% |
| Giá trị mới | Recall 0,9 | 5,4% | 4,4% | 6,1% | 4,1% | −0,09 | 2,45% |
| Giá trị mới | Recall 0,75 | 5,4% | 4,4% | 6,0% | 4,2% | −0,01 (không ý nghĩa) | 6,02% |
| Giá trị mới | Recall 0,5 | 5,4% | 4,4% | 5,9% | 4,4% | +0,02 (không ý nghĩa) | **13,27%** |
| Giá trị mới | Bộ luật / GE | 5,4% | 4,4% | 5,1% | 4,2% | −0,72 | 0,00% |
| Đổi đơn vị | Biết đáp án | 13,9% | 7,3% | 12,1% | 6,4% | −1,35 [−1,57; −1,14] | 0,00% |
| Đổi đơn vị | Precision 0,75 | 13,9% | 7,4% | 15,8% | 6,6% | −1,26 | 0,00% |
| Đổi đơn vị | Recall 0,9 | 13,9% | 7,3% | 19,0% | 7,4% | **+0,06** | 7,71% |
| Đổi đơn vị | Recall 0,75 | 13,9% | 7,3% | 18,8% | 7,5% | **+0,08** | 14,32% |
| Đổi đơn vị | Recall 0,5 | 13,9% | 7,3% | 18,2% | 7,6% | **+0,11** | **18,98%** |
| Đổi đơn vị | Bộ luật / GE | 13,9% | 7,3% | 12,1% | 6,4% | −1,35 | 0,00% |

Hiệu sai số âm nghĩa là ReadGuard tốt hơn Ngắt lan truyền.

**Tỷ lệ cặp ở CLEAN**, tính từ `results/metrics_seed.parquet`:
- bộ biết đáp án: 5,39% (giá trị mới) và 13,89% (đổi đơn vị);
- recall 0,9: 0–0,13%;
- recall 0,75 và 0,5: gần như 0%.

**Đọc kết quả:**
- **Báo nhầm thì ít hại:** ở precision 0,75, kết quả gần như không đổi.
- **Bỏ sót thì hại nhiều:**
  - Bỏ sót chỉ 10% là CLEAN gần như biến mất, vì còn dòng lỗi lọt qua nên khung nhìn không sạch (phần dư khác 0). ReadGuard khi đó hành xử gần như noCLEAN.
  - Ở đổi đơn vị, ReadGuard bắt đầu thua Ngắt lan truyền từ recall 0,9, tối đa +0,11 điểm.
  - Vi phạm PASS tăng tới 13,27% (giá trị mới) và 18,98% (đổi đơn vị) ở recall 0,5, vì phép thử chỉ thay giá trị trên dòng đã bị đánh dấu.
  - Sai không nhãn vẫn bằng 0: với 30% dòng lỗi, sự cố vẫn được mở dù bỏ sót một nửa. Chưa thử trường hợp **cả sự cố** bị bỏ sót.
- **Bộ luật và Great Expectations trùng hệt bộ hoàn hảo**, vì lỗi chèn quá dễ nhận. Thí nghiệm này không nói được gì về hai bộ đó trên lỗi khó.

### 5b. Cách dựng khung nhìn sạch (Bảng 4.11)

**Làm thế nào:** So ba cách tạo dữ liệu "sạch" cho CLEAN:
- **hoàn tác theo sự kiện:** trả cả dòng về trạng thái trước lỗi;
- **loại dòng:** bỏ hẳn dòng nghi lỗi;
- **hoàn tác theo ô:** chỉ trả ô lỗi về giá trị cũ, các ô khác giữ giá trị mới.

Sai số đo trên các cặp bị ảnh hưởng, không phụ thuộc chế độ ReadGuard chọn. Thay đổi k và q, trong đó q là tỷ lệ sự kiện lỗi kèm thay đổi hợp lệ.

**Kết quả: sai số δ trung bình trên các cặp bị ảnh hưởng**

| Dạng lỗi | k | q | Không làm gì | Theo sự kiện | Loại dòng | Theo ô | Theo sự kiện: sai hơn / từ đúng thành sai |
|---|---|---|---|---|---|---|---|
| Giá trị mới | — | 0 | 21,82% | 2,63% | 2,63% | 2,63% | 10,0% / 0,0% |
| Giá trị mới | — | 0,5 | 22,65% | 3,26% | 3,26% | 3,45% | 10,0% / 0,0% |
| Giá trị mới | — | 1 | 23,43% | 3,85% | 3,85% | 4,23% | 10,0% / 0,0% |
| Đổi đơn vị | 2 | 0,5 | 3,95% | 3,55% | 3,56% | 3,56% | **13,6% / 1,2%** |
| Đổi đơn vị | 10 | 0,5 | 32,93% | 3,55% | 3,56% | 3,56% | 13,0% / 0,5% |
| Đổi đơn vị | 1000 | 0,5 | 67,00% | 3,55% | 3,56% | 3,56% | 6,5% / 0,2% |
| NULL | — | 0,5 | 4,18% | 3,48% | 3,52% | 4,14% | 7,0% / 0,0% |

**Đọc kết quả:**
- Cả ba cách đều giảm mạnh sai số khi lỗi lớn: ở k = 1000, từ 67% xuống ~3,6%.
- Hoàn tác theo sự kiện và loại dòng gần như bằng nhau.
- **Hoàn tác theo ô không tốt hơn.** Ở giá trị mới với q = 1, báo cáo tỷ lệ trả hàng gần đây sai 4,50% khi hoàn tác theo sự kiện nhưng 8,55% khi hoàn tác theo ô, bằng đúng mức không làm gì. Lý do: nó ghép trạng thái mới với cờ cũ thành một dòng chưa từng tồn tại ở nguồn.
- **CLEAN có thể tệ hơn không làm gì.** Ở k = 2, khung nhìn sạch sai hơn số hiện tại ở 13,6% cặp và biến 1,2% cặp từ đúng thành sai, vì nó bỏ cả dòng mới bị lỗi trong khi đáp án có tính các dòng đó.
  - Vì vậy ReadGuard không cho CLEAN khi k < 10 (mức `low`) và chuyển sang PIN.
  - Khi đó sai số TB của ReadGuard (1,8%) cao hơn Cảnh báo (0,7%), dù tỷ lệ sai > ε thấp hơn (6,5% so với 7,6%).

### 5c. Tỷ lệ dòng lỗi (Hình 4.7)

**Làm thế nào:** Đổi xác suất lỗi p ∈ {1%, 5%, 30%, 60%}.

**Đọc kết quả:**
- Ở giá trị mới và đổi đơn vị, ReadGuard có tỷ lệ sai > ε thấp nhất, hoặc ngang thấp nhất, ở mọi p.
- Ở p nhỏ, Ngắt lan truyền kém hơn cả Cảnh báo (giá trị mới, NULL), vì số cũ lệch hơn chính lỗi.
- Ở NULL, ReadGuard thua Cảnh báo về sai số TB ở cả bốn mức p.
- Điều kiện "lan rộng" (hơn nửa bảng bị nghi lỗi) không bao giờ xảy ra; tối đa chỉ 0,69% bảng. **Chưa kiểm được** trường hợp này.

**Kết luận CH5:**
- Lợi thế của ReadGuard cần một bộ phát hiện **ít bỏ sót**.
- Khi lỗi làm lệch ít, can thiệp có thể tệ hơn chỉ cảnh báo.
- Hoàn tác theo ô không khắc phục được giới hạn này.

---

## 6. Kết luận của bốn câu hỏi

**ReadGuard làm tốt:**
- Số mới hơn Ngắt lan truyền: độ cũ 0 ở giá trị mới và đổi đơn vị (CH1).
- Can thiệp nhầm gần 0, so với 34–40% của Loại bỏ bản ghi lỗi (CH1).
- Sai số thấp nhất khi lỗi làm lệch lớn: giá trị mới, đổi đơn vị k = 1.000 (CH1).
- Mỗi bộ phận có vai trò rõ: CLEAN cho độ mới, PASS giảm can thiệp nhầm (CH2).
- Lời hứa PASS đúng ở τ = 1% khi bộ phát hiện tốt (CH3).

**ReadGuard làm chưa tốt:**
- Thua Cảnh báo về sai số TB ở NULL, và ở đổi đơn vị k = 2 (CH1, CH5).
- Không bảo đảm nhất quán giữa các báo cáo đặt cạnh nhau, do lọc lineage (CH1, CH2).
- Khoảng [min; max] sai với báo cáo lọc theo khoảng: độ phủ 64% ở NULL (CH3).
- Cần bộ phát hiện ít bỏ sót: bỏ sót 10% là gần như mất CLEAN, và vi phạm PASS lên tới 13–19% khi bỏ sót một nửa (CH5).
- CLEAN có thể tệ hơn không làm gì khi lỗi làm lệch ít (CH5).
