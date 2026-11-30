# Báo cáo thực nghiệm ReadGuard, bản 2

Kế hoạch khóa trước khi chạy: [PLAN.md](PLAN.md), commit `03c004f`. Mã thực nghiệm: commit `308ea61`, cộng phần chưa
commit của "pin theo chuỗi sự cố" trong `cg/` và `bench/replay.py` (`code_state.patch`). Các thay đổi mã sau `308ea61`
được liệt kê ở mục 5 và 6.

Mọi số trong báo cáo lấy từ `results/` (do `run_all.py`, `phan_tich_bo_sung.py`, `step0.py` sinh ra). Các bảng ở mục
3 và 4 được chèn nguyên văn từ `results/tables/*.md`. `±` được viết thành khoảng tin cậy 95% `[dưới; trên]`.

Chạy lại: `.venv-cg/bin/python experiments/run_all.py --profile full`, rồi
`.venv-cg/bin/python experiments/phan_tich_bo_sung.py`.

## 1. Tóm tắt: ReadGuard thắng ở đâu, thua ở đâu

Cấu hình chính: τ = ε = 1%, k = 1000, p = 30%, q = 0,5, D = W ∈ {3, 5, 8}, bộ phát hiện oracle, 30 seed.

**Thắng** (hiệu theo cặp seed, bảng 3.1):

- Độ cũ thấp hơn Ngắt lan truyền ở cả ba dạng lỗi (H1).
- Can thiệp nhầm thấp hơn Loại bỏ bản ghi lỗi (H5) và Ngắt lan truyền (H6) ở cả ba dạng lỗi.
- Sai số trung bình thấp hơn Cảnh báo ở giá trị mới (0,3% so với 2,3%) và đổi đơn vị (0,6% so với 11,1%).
- Tỷ lệ cặp sai > ε thấp hơn Ngắt lan truyền ở đổi đơn vị (6,4% so với 7,3%).

**Thua hoặc không hơn:**

- **Gia tăng NULL:** sai số trung bình của ReadGuard là 1,4%, của Cảnh báo là 0,5% (H4 bị bác bỏ). Ở cả bốn mức p đã thử,
  sai số của ReadGuard đều cao hơn Cảnh báo (bảng E8). Mức chắc chắn `approx` cấm CLEAN, nên ReadGuard chỉ còn PIN; số
  của lô trước lệch xa đáp án hơn số hiện tại. Cận trên "Oracle chọn chế độ" đạt 0,4%.
- **Đổi đơn vị k = 2:** CLEAN không được phép (mức chắc chắn `low`), ReadGuard có sai số 1,8%, Cảnh báo 0,7%. Tỷ lệ
  cặp sai > ε của ReadGuard vẫn thấp hơn (6,5% so với 7,6%).
- **Nhất quán dashboard:** ReadGuard vi phạm ở 12,3–15,1% cặp (cụm, lô). Loại bỏ bản ghi lỗi vi phạm 0%. Cảnh báo vi
  phạm 0% ở giá trị mới và đổi đơn vị. ReadGuard chỉ hơn Ngắt lan truyền ở giá trị mới (H7).
- **Tỷ lệ cặp sai > ε ở NULL** bằng Ngắt lan truyền ở mọi seed; ở giá trị mới, hiệu −0,19 điểm không còn ý nghĩa
  sau hiệu chỉnh Holm.
- **Bộ phát hiện bỏ sót (recall < 1):** CLEAN gần như không còn được chọn, vi phạm PASS tăng, và ở đổi đơn vị sai số
  trung bình của ReadGuard cao hơn Ngắt lan truyền ở phần lớn các mức nhiễu.
- **Khoảng [min; max] ở NULL** chỉ phủ đáp án ở 64% cặp PASS. Với báo cáo lọc theo khoảng giá trị
  (`BETWEEN`), phép thử độ nhạy có thể **mù**: cả hai giá trị thay thế p05, p95 rơi ngoài khoảng lọc, khoảng co thành
  một điểm và ReadGuard chọn PASS (mục E3).
- **Chi phí:** ở SF 1 với 100 báo cáo, bước 2 mất trung vị 3,15 s, gấp 2,7 lần chạy báo cáo gốc; bảng trạng thái
  thêm chiếm 251,9 MB, lớn hơn bảng hiện tại (205,5 MB).

**Hai giới hạn của chính thiết kế thí nghiệm** (mục 5.2): không đạt yêu cầu "mỗi nhóm báo cáo có ít nhất 10 báo
cáo", và H16 không kiểm được ở đổi đơn vị.

## 2. Bước 0: tái tạo bảng cũ

Mã cũ nằm ở `bench/thuc_nghiem/`. Kết quả chạy `step0.py` (log: `results/step0/log.txt`):

- Tính lại từ log cũ: 240 dòng (nhánh, seed, cách), **0 ô lệch** ở cả năm độ đo.
- Mô phỏng lại từ đầu seed 0, 1, 2: 5 952 cặp, **0 cặp khác** bản cũ.

Các ô trùng nhau trong bảng cũ **do cấu trúc, không do lỗi tính**:

| Ô trùng | Nguyên nhân |
|---|---|
| Độ cũ 1,67 lặp ở nhiều dạng lỗi | Trung bình trên seed của W(W+1)/2/(W+6) = 1,6725: giữ số suốt W lô thì độ cũ chỉ phụ thuộc W |
| Can thiệp nhầm 22,8 lặp lại | 4 báo cáo × W trung bình 5,7. Bốn báo cáo này không bao giờ lệch quá 1% trên dữ liệu lỗi, dù được gắn tay là nhóm (c) |
| Số sai 1,2 lặp lại | Cùng giữ số `q1` của một lô, so với cùng luồng đáp án: độ lệch trùng nhau ở 100% cặp giữa ba dạng lỗi |

Điểm yếu thật sự của bản cũ là **nhãn nhóm báo cáo viết tay trong SQL**. Bản mới tính nhãn tự động. Ở bản cũ,
Loại bỏ bản ghi lỗi **không** có nhãn.

Bảng mới cũng có ô trùng, cùng nguyên nhân cấu trúc:

| Công thức (trung bình trên 30 seed) | Giá trị |
|---|---|
| W / (W + 6): tỷ lệ lô của cửa sổ còn sự cố | 45,3% |
| (W / (W + 6)) / 3: một trong ba cụm bị vi phạm đúng ở các lô đó | 15,1% |
| [W (W + 1) / 2] / (W + 6): độ cũ khi giữ số suốt W lô | 1,53 |

45,3% xuất hiện ở can thiệp nhầm nhóm (b) của Loại bỏ bản ghi lỗi và Ngắt lan truyền: hai cách này can thiệp ở mọi
lô còn sự cố. 15,1% là một trong ba cụm bị vi phạm ở đúng các lô đó. 1,53 là độ cũ của Ngắt lan truyền trên báo cáo
nhóm (b) và (c).

## 3. Kết luận từng giả thuyết

Quy tắc kết luận theo PLAN.md mục 5, không đổi.

### 3.1. H1–H10 (xác nhận)

| Mã | Giả thuyết | Dạng lỗi | A | B | Hiệu A − B [KTC 95%] | p (Holm) | Kết luận |
|---|---|---|---|---|---|---|---|
| H1 | Độ cũ: RG thấp hơn Ngắt lan truyền | Giá trị mới | 0,00 | 0,35 | -0,35 [-0,41; -0,29] | < 0,001 | xác nhận |
| H1 | Độ cũ: RG thấp hơn Ngắt lan truyền | Thay đổi đơn vị | 0,00 | 0,56 | -0,56 [-0,66; -0,46] | < 0,001 | xác nhận |
| H1 | Độ cũ: RG thấp hơn Ngắt lan truyền | Gia tăng NULL | 0,24 | 0,42 | -0,17 [-0,21; -0,14] | < 0,001 | xác nhận |
| H2 | Tỷ lệ sai > ε: RG thấp hơn Ngắt lan truyền | Giá trị mới | 4,2% | 4,4% | -0,19% [-0,36%; -0,01%] | 0,317 | không kết luận được |
| H2 | Tỷ lệ sai > ε: RG thấp hơn Ngắt lan truyền | Thay đổi đơn vị | 6,4% | 7,3% | -0,89% [-1,17%; -0,63%] | < 0,001 | xác nhận |
| H2 | Tỷ lệ sai > ε: RG thấp hơn Ngắt lan truyền | Gia tăng NULL | 5,3% | 5,3% | 0,00% [0,00%; 0,00%] | 1,000 | không kết luận được (bằng nhau ở mọi seed) |
| H3 | Sai không nhãn: RG không cao hơn Ngắt lan truyền quá 0,5 điểm | Giá trị mới | 0,0% | 0,0% | 0,00% [0,00%; 0,00%] | — | xác nhận |
| H3 | Sai không nhãn: RG không cao hơn Ngắt lan truyền quá 0,5 điểm | Thay đổi đơn vị | 0,0% | 0,0% | 0,00% [0,00%; 0,00%] | — | xác nhận |
| H3 | Sai không nhãn: RG không cao hơn Ngắt lan truyền quá 0,5 điểm | Gia tăng NULL | 0,0% | 0,0% | 0,00% [0,00%; 0,00%] | — | xác nhận |
| H4 | Sai số TB: RG thấp hơn Cảnh báo | Giá trị mới | 0,3% | 2,3% | -1,99% [-2,14%; -1,84%] | < 0,001 | xác nhận |
| H4 | Sai số TB: RG thấp hơn Cảnh báo | Thay đổi đơn vị | 0,6% | 11,1% | -10,53% [-11,43%; -9,61%] | < 0,001 | xác nhận |
| H4 | Sai số TB: RG thấp hơn Cảnh báo | Gia tăng NULL | 1,4% | 0,5% | 0,91% [0,77%; 1,06%] | < 0,001 | bác bỏ |
| H5 | Can thiệp nhầm: RG thấp hơn Loại bỏ bản ghi lỗi | Giá trị mới | 0,0% | 40,1% | -40,13% [-43,42%; -36,83%] | < 0,001 | xác nhận |
| H5 | Can thiệp nhầm: RG thấp hơn Loại bỏ bản ghi lỗi | Thay đổi đơn vị | 0,0% | 34,4% | -34,40% [-37,43%; -31,32%] | < 0,001 | xác nhận |
| H5 | Can thiệp nhầm: RG thấp hơn Loại bỏ bản ghi lỗi | Gia tăng NULL | 1,1% | 39,6% | -38,54% [-41,77%; -35,31%] | < 0,001 | xác nhận |
| H6 | Can thiệp nhầm: RG thấp hơn Ngắt lan truyền | Giá trị mới | 0,0% | 5,2% | -5,20% [-5,60%; -4,78%] | < 0,001 | xác nhận |
| H6 | Can thiệp nhầm: RG thấp hơn Ngắt lan truyền | Thay đổi đơn vị | 0,0% | 3,0% | -3,03% [-3,33%; -2,75%] | < 0,001 | xác nhận |
| H6 | Can thiệp nhầm: RG thấp hơn Ngắt lan truyền | Gia tăng NULL | 1,1% | 6,6% | -5,51% [-5,97%; -5,04%] | < 0,001 | xác nhận |
| H7 | Vi phạm nhất quán: RG thấp hơn Ngắt lan truyền | Giá trị mới | 12,3% | 15,1% | -2,83% [-3,69%; -1,99%] | < 0,001 | xác nhận |
| H7 | Vi phạm nhất quán: RG thấp hơn Ngắt lan truyền | Thay đổi đơn vị | 15,1% | 15,1% | 0,00% [0,00%; 0,00%] | 1,000 | không kết luận được (bằng nhau ở mọi seed) |
| H7 | Vi phạm nhất quán: RG thấp hơn Ngắt lan truyền | Gia tăng NULL | 15,1% | 15,1% | 0,00% [0,00%; 0,00%] | 1,000 | không kết luận được (bằng nhau ở mọi seed) |
| H8 | Độ cũ: noCLEAN cao hơn RG | Giá trị mới | 0,19 | 0,00 | 0,19 [0,15; 0,22] | < 0,001 | xác nhận |
| H8 | Độ cũ: noCLEAN cao hơn RG | Thay đổi đơn vị | 0,47 | 0,00 | 0,47 [0,39; 0,56] | < 0,001 | xác nhận |
| H8 | Độ cũ: noCLEAN cao hơn RG | Gia tăng NULL | 0,24 | 0,24 | 0,00 [0,00; 0,00] | 1,000 | không kết luận được (bằng nhau ở mọi seed) |
| H9 | Can thiệp nhầm: noPASS cao hơn RG | Giá trị mới | 5,2% | 0,0% | 5,20% [4,78%; 5,60%] | < 0,001 | xác nhận |
| H9 | Can thiệp nhầm: noPASS cao hơn RG | Thay đổi đơn vị | 3,0% | 0,0% | 3,03% [2,75%; 3,33%] | < 0,001 | xác nhận |
| H9 | Can thiệp nhầm: noPASS cao hơn RG | Gia tăng NULL | 6,6% | 1,1% | 5,51% [5,04%; 5,97%] | < 0,001 | xác nhận |
| H10 | Can thiệp nhầm: noFULL cao hơn RG | Giá trị mới | 0,9% | 0,0% | 0,93% [0,81%; 1,07%] | < 0,001 | xác nhận |
| H10 | Can thiệp nhầm: noFULL cao hơn RG | Thay đổi đơn vị | 0,0% | 0,0% | 0,00% [0,00%; 0,00%] | 1,000 | không kết luận được (bằng nhau ở mọi seed) |
| H10 | Can thiệp nhầm: noFULL cao hơn RG | Gia tăng NULL | 1,1% | 1,1% | 0,00% [0,00%; 0,00%] | 1,000 | không kết luận được (bằng nhau ở mọi seed) |

Đếm theo dạng lỗi:

| Giả thuyết | Xác nhận | Bác bỏ | Không kết luận được |
|---|---|---|---|
| H1, H3, H5, H6, H9 | cả ba dạng lỗi | — | — |
| H2 | đổi đơn vị | — | giá trị mới, NULL |
| H4 | giá trị mới, đổi đơn vị | **NULL** | — |
| H7 | giá trị mới | — | đổi đơn vị, NULL |
| H8 | giá trị mới, đổi đơn vị | — | NULL |
| H10 | giá trị mới | — | đổi đơn vị, NULL |

**H3 đạt một cách hiển nhiên:** tỷ lệ sai không nhãn bằng 0 ở cả ReadGuard, Ngắt lan truyền, Cảnh báo. Với oracle đầy
đủ, báo cáo nào sai cũng đọc cột lỗi, nên cách nào gắn nhãn theo lineage cũng không để lọt. Kết quả này **không**
phân biệt được các cách.

### 3.2. H11–H19 (mô tả, không kiểm định)

| Mã | Giả thuyết | Kết luận | Số liệu |
|---|---|---|---|
| H11 | τ tăng: độ cũ không tăng, sai số không giảm | sai | Giá trị mới: độ cũ 0,000 → 0,000 → 0,000 → 0,000 → 0,000; sai số 0,347% → 0,346% → 0,347% → 0,348% → 0,355%; Thay đổi đơn vị: độ cũ 0,000 → 0,000 → 0,000 → 0,000 → 0,000; sai số 0,585% → 0,587% → 0,588% → 0,588% → 0,592%; Gia tăng NULL: độ cũ 0,349 → 0,255 → 0,244 → 0,244 → 0,232; sai số 1,439% → 1,441% → 1,442% → 1,441% → 1,394% |
| H12 | Vi phạm PASS ≤ 5% (τ = 1%) | đúng | Giá trị mới: 0,00% (mẫu 760); Thay đổi đơn vị: 0,00% (mẫu 400); Gia tăng NULL: 0,00% (mẫu 800) |
| H13 | Độ phủ khoảng ở PASS ≥ 95% (τ = 1%) | sai | Giá trị mới: 100,00% (mẫu 652); Thay đổi đơn vị: 100,00% (mẫu 359); Gia tăng NULL: 64,00% (mẫu 800) |
| H14 | Bước 2 ở 100 báo cáo ≤ 12 lần ở 10 báo cáo | sai | SF 0,1: 16,6 lần; SF 0,5: 19,8 lần; SF 1,0: 19,9 lần |
| H15 | RG − NLT (sai số) âm ở recall 1, dương ở recall 0,5 | đúng | Thay đổi đơn vị: recall 1 → -1,35%, recall 0,5 → 0,11%; Giá trị mới: recall 1 → -0,72%, recall 0,5 → 0,02% |
| H16 | q > 0: theo ô sai ít hơn theo sự kiện; q = 0: như nhau (đổi đơn vị, k = 1000) | sai | q = 0,0: theo ô − theo sự kiện = 0,006%; q = 0,5: theo ô − theo sự kiện = 0,006%; q = 1,0: theo ô − theo sự kiện = 0,006% |
| H17 | k = 2: có cặp mà CLEAN sai hơn số hiện tại | đúng | q = 0,0: 13,6% cặp (từ đúng thành sai: 1,2%); q = 0,5: 13,6% cặp (từ đúng thành sai: 1,2%); q = 1,0: 13,6% cặp (từ đúng thành sai: 1,2%) |
| H18 | Chênh độ cũ NLT − RG tăng theo W (E7) | không kiểm | E7 không chạy (CHANGES.md) |
| H19 | Cờ lan rộng không kích hoạt ở p nào | đúng | số lô bị cờ: 0; tỷ lệ dòng nghi lỗi lớn nhất: 0,69% |

Ghi chú cần đọc cùng bảng:

- **H11 sai** chỉ do NULL ở τ = 5%: sai số giảm từ 1,442% xuống 1,394%. Ở giá trị mới, sai số cũng giảm
  nhẹ giữa τ = 0 và τ = 0,5% (0,347% xuống 0,346%). Về thực chất, τ **gần như không đổi** độ cũ và sai số ở giá trị mới và đổi đơn vị.
- **H12 đúng** ở τ = 1% với oracle đầy đủ. Nó không còn đúng khi recall < 1 (mục 4, E5), và ở τ = 0 của NULL vi phạm
  là 90% (288/320).
- **H15 đúng** theo dấu của trung bình. Ở giá trị mới, recall 0,5, hiệu +0,02 điểm có KTC chứa 0. Dấu đã đổi ngay ở
  recall 0,9 với đổi đơn vị.
- **H16: kết luận "sai" theo quy tắc, nhưng phép kiểm không có giá trị.** Xem mục 5.2.
- **H18 không kiểm** (E7 bị bỏ).
- **H19 đúng:** tỷ lệ dòng nghi lỗi lớn nhất là 0,69% bảng, xa ngưỡng 50%. Điều kiện "lan rộng" **chưa được thử**
  trong thực nghiệm này.

## 4. Kết quả từng thí nghiệm

### E1. So sánh chính (P0)

| Dạng lỗi | Phương pháp | Độ cũ (lô) | Giữ số cũ | Sai số TB | Sai số p95 | Sai > ε | Sai > ε không nhãn |
|---|---|---|---|---|---|---|---|
| Giá trị mới | Cảnh báo | 0,00 [0,00; 0,00] | 0,0% [0,0%; 0,0%] | 2,3% [2,1%; 2,5%] | 2,7% [1,7%; 3,8%] | 5,4% [4,9%; 5,8%] | 0,0% [0,0%; 0,0%] |
| Giá trị mới | Loại bỏ bản ghi lỗi | 0,00 [0,00; 0,00] | 0,0% [0,0%; 0,0%] | 0,4% [0,3%; 0,5%] | 1,4% [0,9%; 2,0%] | 5,1% [4,6%; 5,6%] | 0,0% [0,0%; 0,0%] |
| Giá trị mới | Ngắt lan truyền | 0,35 [0,29; 0,41] | 10,3% [9,5%; 11,1%] | 1,1% [0,9%; 1,2%] | 1,7% [0,7%; 3,0%] | 4,4% [4,0%; 4,8%] | 0,0% [0,0%; 0,0%] |
| Giá trị mới | ReadGuard | 0,00 [0,00; 0,00] | 0,0% [0,0%; 0,0%] | 0,3% [0,3%; 0,4%] | 0,8% [0,4%; 1,3%] | 4,2% [3,8%; 4,6%] | 0,0% [0,0%; 0,0%] |
| Giá trị mới | Oracle chọn chế độ | 0,02 [0,01; 0,03] | 0,6% [0,5%; 0,8%] | 0,3% [0,3%; 0,4%] | 0,6% [0,2%; 1,0%] | 3,9% [3,6%; 4,3%] | 2,3% [2,1%; 2,5%] |
| Thay đổi đơn vị | Cảnh báo | 0,00 [0,00; 0,00] | 0,0% [0,0%; 0,0%] | 11,1% [10,1%; 12,1%] | 100,0% [100,0%; 100,0%] | 13,9% [12,8%; 15,0%] | 0,0% [0,0%; 0,0%] |
| Thay đổi đơn vị | Loại bỏ bản ghi lỗi | 0,00 [0,00; 0,00] | 0,0% [0,0%; 0,0%] | 1,0% [0,9%; 1,2%] | 9,2% [7,9%; 10,5%] | 12,1% [11,0%; 13,1%] | 0,0% [0,0%; 0,0%] |
| Thay đổi đơn vị | Ngắt lan truyền | 0,56 [0,46; 0,66] | 16,5% [15,2%; 17,8%] | 1,9% [1,6%; 2,3%] | 18,2% [14,2%; 22,5%] | 7,3% [6,6%; 7,9%] | 0,0% [0,0%; 0,0%] |
| Thay đổi đơn vị | ReadGuard | 0,00 [0,00; 0,00] | 0,0% [0,0%; 0,0%] | 0,6% [0,5%; 0,7%] | 4,9% [3,4%; 6,4%] | 6,4% [5,9%; 6,9%] | 0,0% [0,0%; 0,0%] |
| Thay đổi đơn vị | Oracle chọn chế độ | 0,13 [0,10; 0,16] | 3,6% [3,2%; 4,0%] | 0,6% [0,5%; 0,7%] | 4,8% [3,3%; 6,4%] | 6,4% [5,8%; 6,9%] | 0,6% [0,5%; 0,8%] |
| Gia tăng NULL | Cảnh báo | 0,00 [0,00; 0,00] | 0,0% [0,0%; 0,0%] | 0,5% [0,4%; 0,6%] | 4,2% [2,9%; 5,6%] | 6,2% [5,7%; 6,7%] | 0,0% [0,0%; 0,0%] |
| Gia tăng NULL | Loại bỏ bản ghi lỗi | 0,00 [0,00; 0,00] | 0,0% [0,0%; 0,0%] | 1,3% [1,1%; 1,5%] | 9,4% [8,2%; 10,7%] | 15,2% [14,0%; 16,4%] | 0,0% [0,0%; 0,0%] |
| Gia tăng NULL | Ngắt lan truyền | 0,42 [0,34; 0,49] | 12,4% [11,4%; 13,3%] | 1,4% [1,2%; 1,7%] | 9,7% [6,5%; 13,0%] | 5,3% [4,9%; 5,7%] | 0,0% [0,0%; 0,0%] |
| Gia tăng NULL | ReadGuard | 0,24 [0,20; 0,29] | 7,2% [6,6%; 7,8%] | 1,4% [1,2%; 1,7%] | 9,7% [6,5%; 13,0%] | 5,3% [4,9%; 5,7%] | 0,0% [0,0%; 0,0%] |
| Gia tăng NULL | Oracle chọn chế độ | 0,09 [0,07; 0,11] | 2,8% [2,5%; 3,2%] | 0,4% [0,4%; 0,5%] | 2,9% [1,9%; 4,0%] | 5,1% [4,7%; 5,6%] | 0,8% [0,6%; 1,2%] |

| Dạng lỗi | Phương pháp | Can thiệp nhầm | CTN nhóm (a) | CTN nhóm (b) | CTN nhóm (c) | Vi phạm nhất quán |
|---|---|---|---|---|---|---|
| Giá trị mới | Cảnh báo | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] |
| Giá trị mới | Loại bỏ bản ghi lỗi | 40,1% [36,8%; 43,4%] | 42,6% [39,3%; 46,0%] | 45,3% [41,7%; 48,9%] | 6,3% [4,6%; 8,0%] | 0,0% [0,0%; 0,0%] |
| Giá trị mới | Ngắt lan truyền | 5,2% [4,8%; 5,6%] | 0,0% [0,0%; 0,0%] | 45,3% [41,7%; 48,9%] | 6,3% [4,6%; 8,0%] | 15,1% [13,9%; 16,3%] |
| Giá trị mới | ReadGuard | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 12,3% [10,9%; 13,7%] |
| Giá trị mới | Oracle chọn chế độ | 0,0% [0,0%; 0,1%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,6% [0,2%; 1,0%] | 13,2% [11,8%; 14,6%] |
| Thay đổi đơn vị | Cảnh báo | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] |
| Thay đổi đơn vị | Loại bỏ bản ghi lỗi | 34,4% [31,3%; 37,4%] | 42,1% [38,8%; 45,4%] | 45,3% [41,7%; 48,9%] | 2,7% [2,0%; 3,6%] | 0,0% [0,0%; 0,0%] |
| Thay đổi đơn vị | Ngắt lan truyền | 3,0% [2,7%; 3,3%] | 0,0% [0,0%; 0,0%] | 45,3% [41,7%; 48,9%] | 2,7% [2,0%; 3,6%] | 15,1% [13,9%; 16,3%] |
| Thay đổi đơn vị | ReadGuard | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 15,1% [13,9%; 16,3%] |
| Thay đổi đơn vị | Oracle chọn chế độ | 1,2% [1,1%; 1,3%] | 0,0% [0,0%; 0,0%] | 22,2% [20,3%; 24,0%] | 0,0% [0,0%; 0,0%] | 15,1% [13,9%; 16,3%] |
| Gia tăng NULL | Cảnh báo | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 15,1% [13,9%; 16,3%] |
| Gia tăng NULL | Loại bỏ bản ghi lỗi | 39,6% [36,3%; 43,0%] | 42,5% [39,1%; 45,8%] | 45,3% [41,7%; 48,9%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] |
| Gia tăng NULL | Ngắt lan truyền | 6,6% [6,1%; 7,2%] | 0,0% [0,0%; 0,0%] | 45,3% [41,7%; 48,9%] | 0,0% [0,0%; 0,0%] | 15,1% [13,9%; 16,3%] |
| Gia tăng NULL | ReadGuard | 1,1% [1,0%; 1,2%] | 0,0% [0,0%; 0,0%] | 7,6% [7,0%; 8,1%] | 0,0% [0,0%; 0,0%] | 15,1% [13,9%; 16,3%] |
| Gia tăng NULL | Oracle chọn chế độ | 5,5% [5,0%; 6,0%] | 0,0% [0,0%; 0,0%] | 38,0% [34,6%; 41,3%] | 0,0% [0,0%; 0,0%] | 15,1% [13,9%; 16,3%] |

**Về nhãn của Loại bỏ bản ghi lỗi.** Dữ liệu trên theo đề bài thực nghiệm: cả ba baseline có nhãn. Bảng 4.4 của khóa
luận lại ghi cách này **không** có nhãn. Theo Bảng 4.4, tỷ lệ sai không nhãn của cách này **bằng đúng cột "Sai > ε"**:
5,1% [4,6%; 5,6%] (giá trị mới), 12,1% [11,0%; 13,1%] (đổi đơn vị), 15,2% [14,0%; 16,4%] (NULL). Cách hiểu này không
đổi độ đo nào khác. Bản viết lại mục 4.4 theo Bảng 4.4.

Cận trên "Oracle chọn chế độ" có sai không nhãn > 0 (0,6–2,3%) vì nó được hiện số hiện tại **không nhãn** khi số đó
gần đáp án nhất. Đây là đặc điểm của cận trên, không phải của một cách chạy được.

Biến thể mã ngẫu nhiên:

| Dạng lỗi | Phương pháp | Độ cũ (lô) | Giữ số cũ | Sai số TB | Sai số p95 | Sai > ε | Sai > ε không nhãn | Can thiệp nhầm | Vi phạm nhất quán |
|---|---|---|---|---|---|---|---|---|---|
| Giá trị mới (mã ngẫu nhiên) | Cảnh báo | 0,00 [0,00; 0,00] | 0,0% [0,0%; 0,0%] | 2,3% [2,2%; 2,5%] | 2,5% [1,6%; 3,6%] | 5,4% [5,0%; 5,7%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] |
| Giá trị mới (mã ngẫu nhiên) | Loại bỏ bản ghi lỗi | 0,00 [0,00; 0,00] | 0,0% [0,0%; 0,0%] | 1,4% [1,2%; 1,6%] | 9,8% [8,6%; 11,1%] | 15,1% [14,0%; 16,3%] | 0,0% [0,0%; 0,0%] | 40,1% [36,8%; 43,5%] | 0,0% [0,0%; 0,0%] |
| Giá trị mới (mã ngẫu nhiên) | Ngắt lan truyền | 0,35 [0,29; 0,41] | 10,3% [9,5%; 11,1%] | 1,1% [0,9%; 1,2%] | 1,3% [0,4%; 2,6%] | 4,2% [3,8%; 4,5%] | 0,0% [0,0%; 0,0%] | 5,2% [4,8%; 5,7%] | 15,1% [13,9%; 16,3%] |
| Giá trị mới (mã ngẫu nhiên) | ReadGuard | 0,00 [0,00; 0,00] | 0,0% [0,0%; 0,0%] | 0,3% [0,3%; 0,4%] | 0,2% [0,1%; 0,2%] | 3,4% [3,1%; 3,6%] | 0,0% [0,0%; 0,0%] | 0,8% [0,6%; 1,1%] | 14,9% [13,7%; 16,1%] |
| Giá trị mới (mã ngẫu nhiên) | Oracle chọn chế độ | 0,05 [0,04; 0,06] | 1,4% [1,2%; 1,5%] | 0,3% [0,3%; 0,4%] | 0,1% [0,1%; 0,1%] | 3,3% [3,1%; 3,5%] | 2,3% [2,1%; 2,4%] | 2,0% [1,8%; 2,2%] | 14,8% [13,6%; 16,0%] |

Hiệu theo cặp (ReadGuard trừ cách khác):

| Dạng lỗi | RG trừ | Độ cũ (lô) | Sai số TB | Sai > ε | Sai > ε không nhãn | Can thiệp nhầm | Vi phạm nhất quán |
|---|---|---|---|---|---|---|---|
| Giá trị mới | Cảnh báo | 0,00 [0,00; 0,00] | -1,99% [-2,14%; -1,84%] | -1,18% [-1,27%; -1,08%] | 0,00% [0,00%; 0,00%] | 0,00% [0,00%; 0,00%] | 12,28% [10,94%; 13,67%] |
| Giá trị mới | Loại bỏ bản ghi lỗi | 0,00 [0,00; 0,00] | -0,03% [-0,04%; -0,02%] | -0,88% [-1,00%; -0,77%] | 0,00% [0,00%; 0,00%] | -40,13% [-43,42%; -36,83%] | 12,28% [10,94%; 13,67%] |
| Giá trị mới | Ngắt lan truyền | -0,35 [-0,41; -0,29] | -0,72% [-0,83%; -0,62%] | -0,19% [-0,36%; -0,01%] | 0,00% [0,00%; 0,00%] | -5,20% [-5,60%; -4,78%] | -2,83% [-3,69%; -1,99%] |
| Giá trị mới | Oracle chọn chế độ | -0,02 [-0,03; -0,01] | 0,03% [0,01%; 0,05%] | 0,28% [0,18%; 0,39%] | -2,28% [-2,48%; -2,07%] | -0,04% [-0,07%; -0,01%] | -0,92% [-1,51%; -0,42%] |
| Thay đổi đơn vị | Cảnh báo | 0,00 [0,00; 0,00] | -10,53% [-11,43%; -9,61%] | -7,51% [-8,12%; -6,89%] | 0,00% [0,00%; 0,00%] | 0,00% [0,00%; 0,00%] | 15,10% [13,92%; 16,29%] |
| Thay đổi đơn vị | Loại bỏ bản ghi lỗi | 0,00 [0,00; 0,00] | -0,44% [-0,52%; -0,37%] | -5,70% [-6,27%; -5,14%] | 0,00% [0,00%; 0,00%] | -34,40% [-37,43%; -31,32%] | 15,10% [13,92%; 16,29%] |
| Thay đổi đơn vị | Ngắt lan truyền | -0,56 [-0,66; -0,46] | -1,35% [-1,57%; -1,14%] | -0,89% [-1,17%; -0,63%] | 0,00% [0,00%; 0,00%] | -3,03% [-3,33%; -2,75%] | 0,00% [0,00%; 0,00%] |
| Thay đổi đơn vị | Oracle chọn chế độ | -0,13 [-0,16; -0,10] | 0,01% [0,01%; 0,02%] | 0,02% [0,00%; 0,04%] | -0,63% [-0,78%; -0,48%] | -1,21% [-1,32%; -1,10%] | 0,00% [0,00%; 0,00%] |
| Gia tăng NULL | Cảnh báo | 0,24 [0,20; 0,29] | 0,91% [0,77%; 1,06%] | -0,88% [-1,03%; -0,71%] | 0,00% [0,00%; 0,00%] | 1,10% [1,01%; 1,19%] | 0,00% [0,00%; 0,00%] |
| Gia tăng NULL | Loại bỏ bản ghi lỗi | 0,24 [0,20; 0,29] | 0,15% [0,09%; 0,22%] | -9,92% [-10,78%; -9,06%] | 0,00% [0,00%; 0,00%] | -38,54% [-41,77%; -35,31%] | 15,10% [13,92%; 16,29%] |
| Gia tăng NULL | Ngắt lan truyền | -0,17 [-0,21; -0,14] | 0,00% [0,00%; 0,00%] | 0,00% [0,00%; 0,00%] | 0,00% [0,00%; 0,00%] | -5,51% [-5,97%; -5,04%] | 0,00% [0,00%; 0,00%] |
| Gia tăng NULL | Oracle chọn chế độ | 0,15 [0,12; 0,18] | 1,00% [0,84%; 1,17%] | 0,15% [0,03%; 0,30%] | -0,85% [-1,20%; -0,55%] | -4,44% [-4,86%; -4,00%] | 0,00% [0,00%; 0,00%] |

Ở dòng NULL, "ReadGuard − Ngắt lan truyền, sai số TB = 0,00%" là **do làm tròn**, không phải hai cách giống nhau:

| Số cặp | Số cặp khác độ lệch | Cặp RG = PASS, NLT giữ số cũ | Cặp RG = PIN, NLT giữ số cũ | Sai số TB RG − NLT [KTC 95%] |
|---|---|---|---|---|
| 14960 | 800 | 800 | 1120 | 0,00086% [0,00049%; 0,00126%] |

Theo nhóm báo cáo (Hình: `figures/hinh_E1_theo_nhom.png`):

| Dạng lỗi | Phương pháp | Nhóm | Độ cũ (lô) | Sai > ε | Sai số TB | Can thiệp nhầm |
|---|---|---|---|---|---|---|
| Giá trị mới | Cảnh báo | (a) | 0,00 | 0,0% | 0,0% | 0,0% |
| Giá trị mới | Cảnh báo | (b) | 0,00 | 0,0% | 0,0% | 0,0% |
| Giá trị mới | Cảnh báo | (c) | 0,00 | 41,8% | 18,1% | 0,0% |
| Giá trị mới | Loại bỏ bản ghi lỗi | (a) | 0,00 | 1,1% | 0,0% | 42,6% |
| Giá trị mới | Loại bỏ bản ghi lỗi | (b) | 0,00 | 0,0% | 0,0% | 45,3% |
| Giá trị mới | Loại bỏ bản ghi lỗi | (c) | 0,00 | 32,6% | 2,6% | 6,3% |
| Giá trị mới | Ngắt lan truyền | (a) | 0,00 | 0,0% | 0,0% | 0,0% |
| Giá trị mới | Ngắt lan truyền | (b) | 1,53 | 1,0% | 0,4% | 45,3% |
| Giá trị mới | Ngắt lan truyền | (c) | 1,53 | 33,1% | 7,8% | 6,3% |
| Giá trị mới | ReadGuard | (a) | 0,00 | 0,0% | 0,0% | 0,0% |
| Giá trị mới | ReadGuard | (b) | 0,00 | 0,0% | 0,0% | 0,0% |
| Giá trị mới | ReadGuard | (c) | 0,00 | 32,6% | 2,6% | 0,0% |
| Giá trị mới | Oracle chọn chế độ | (a) | 0,00 | 0,0% | 0,0% | 0,0% |
| Giá trị mới | Oracle chọn chế độ | (b) | 0,00 | 0,0% | 0,0% | 0,0% |
| Giá trị mới | Oracle chọn chế độ | (c) | 0,17 | 30,4% | 2,4% | 0,6% |
| Thay đổi đơn vị | Cảnh báo | (a) | 0,00 | 0,0% | 0,0% | 0,0% |
| Thay đổi đơn vị | Cảnh báo | (b) | 0,00 | 0,0% | 0,1% | 0,0% |
| Thay đổi đơn vị | Cảnh báo | (c) | 0,00 | 43,8% | 35,1% | 0,0% |
| Thay đổi đơn vị | Loại bỏ bản ghi lỗi | (a) | 0,00 | 8,9% | 0,7% | 42,1% |
| Thay đổi đơn vị | Loại bỏ bản ghi lỗi | (b) | 0,00 | 0,0% | 0,0% | 45,3% |
| Thay đổi đơn vị | Loại bỏ bản ghi lỗi | (c) | 0,00 | 20,3% | 1,9% | 2,7% |
| Thay đổi đơn vị | Ngắt lan truyền | (a) | 0,00 | 0,0% | 0,0% | 0,0% |
| Thay đổi đơn vị | Ngắt lan truyền | (b) | 1,53 | 0,0% | 0,0% | 45,3% |
| Thay đổi đơn vị | Ngắt lan truyền | (c) | 1,53 | 22,9% | 6,1% | 2,7% |
| Thay đổi đơn vị | ReadGuard | (a) | 0,00 | 0,0% | 0,0% | 0,0% |
| Thay đổi đơn vị | ReadGuard | (b) | 0,00 | 0,0% | 0,1% | 0,0% |
| Thay đổi đơn vị | ReadGuard | (c) | 0,00 | 20,1% | 1,8% | 0,0% |
| Thay đổi đơn vị | Oracle chọn chế độ | (a) | 0,00 | 0,0% | 0,0% | 0,0% |
| Thay đổi đơn vị | Oracle chọn chế độ | (b) | 0,22 | 0,0% | 0,0% | 22,2% |
| Thay đổi đơn vị | Oracle chọn chế độ | (c) | 0,37 | 20,1% | 1,8% | 0,0% |
| Gia tăng NULL | Cảnh báo | (a) | 0,00 | 0,0% | 0,0% | 0,0% |
| Gia tăng NULL | Cảnh báo | (b) | 0,00 | 0,0% | 0,0% | 0,0% |
| Gia tăng NULL | Cảnh báo | (c) | 0,00 | 45,3% | 3,9% | 0,0% |
| Gia tăng NULL | Loại bỏ bản ghi lỗi | (a) | 0,00 | 13,8% | 1,2% | 42,5% |
| Gia tăng NULL | Loại bỏ bản ghi lỗi | (b) | 0,00 | 0,0% | 0,0% | 45,3% |
| Gia tăng NULL | Loại bỏ bản ghi lỗi | (c) | 0,00 | 37,8% | 3,3% | 0,0% |
| Gia tăng NULL | Ngắt lan truyền | (a) | 0,00 | 0,0% | 0,0% | 0,0% |
| Gia tăng NULL | Ngắt lan truyền | (b) | 1,53 | 0,5% | 0,1% | 45,3% |
| Gia tăng NULL | Ngắt lan truyền | (c) | 1,53 | 38,3% | 10,5% | 0,0% |
| Gia tăng NULL | ReadGuard | (a) | 0,00 | 0,0% | 0,0% | 0,0% |
| Gia tăng NULL | ReadGuard | (b) | 0,26 | 0,5% | 0,1% | 7,6% |
| Gia tăng NULL | ReadGuard | (c) | 1,53 | 38,3% | 10,5% | 0,0% |
| Gia tăng NULL | Oracle chọn chế độ | (a) | 0,00 | 0,0% | 0,0% | 0,0% |
| Gia tăng NULL | Oracle chọn chế độ | (b) | 0,64 | 0,0% | 0,0% | 38,0% |
| Gia tăng NULL | Oracle chọn chế độ | (c) | 0,05 | 37,8% | 3,2% | 0,0% |
| Giá trị mới (mã ngẫu nhiên) | Cảnh báo | (a) | 0,00 | 0,0% | 0,0% | 0,0% |
| Giá trị mới (mã ngẫu nhiên) | Cảnh báo | (b) | 0,00 | 0,0% | 0,0% | 0,0% |
| Giá trị mới (mã ngẫu nhiên) | Cảnh báo | (c) | 0,00 | 42,0% | 18,3% | 0,0% |
| Giá trị mới (mã ngẫu nhiên) | Loại bỏ bản ghi lỗi | (a) | 0,00 | 15,2% | 1,3% | 42,6% |
| Giá trị mới (mã ngẫu nhiên) | Loại bỏ bản ghi lỗi | (b) | 0,00 | 0,0% | 0,0% | 45,3% |
| Giá trị mới (mã ngẫu nhiên) | Loại bỏ bản ghi lỗi | (c) | 0,00 | 26,3% | 2,5% | 5,9% |
| Giá trị mới (mã ngẫu nhiên) | Ngắt lan truyền | (a) | 0,00 | 0,0% | 0,0% | 0,0% |
| Giá trị mới (mã ngẫu nhiên) | Ngắt lan truyền | (b) | 1,53 | 1,6% | 0,6% | 45,3% |
| Giá trị mới (mã ngẫu nhiên) | Ngắt lan truyền | (c) | 1,53 | 31,2% | 7,7% | 5,9% |
| Giá trị mới (mã ngẫu nhiên) | ReadGuard | (a) | 0,00 | 0,0% | 0,0% | 0,0% |
| Giá trị mới (mã ngẫu nhiên) | ReadGuard | (b) | 0,00 | 0,0% | 0,0% | 4,6% |
| Giá trị mới (mã ngẫu nhiên) | ReadGuard | (c) | 0,00 | 26,3% | 2,5% | 4,0% |
| Giá trị mới (mã ngẫu nhiên) | Oracle chọn chế độ | (a) | 0,00 | 0,0% | 0,0% | 0,0% |
| Giá trị mới (mã ngẫu nhiên) | Oracle chọn chế độ | (b) | 0,36 | 0,0% | 0,0% | 19,1% |
| Giá trị mới (mã ngẫu nhiên) | Oracle chọn chế độ | (c) | 0,09 | 25,8% | 2,4% | 0,4% |

Phân bố nhãn tự động (nhãn từng báo cáo: `results/tables/E1_nhan_tung_bao_cao.csv`; số từng báo cáo:
`E1_tung_bao_cao.csv`):

| Dạng lỗi | Nhóm (a): TB [nhỏ nhất; lớn nhất] | Nhóm (b): TB [nhỏ nhất; lớn nhất] | Nhóm (c): TB [nhỏ nhất; lớn nhất] |
|---|---|---|---|
| Giá trị mới | 34,0 [34; 34] | 4,3 [4; 5] | 5,7 [5; 6] |
| Thay đổi đơn vị | 28,0 [28; 28] | 2,1 [2; 3] | 13,9 [13; 14] |
| Gia tăng NULL | 32,0 [32; 32] | 6,0 [6; 6] | 6,0 [6; 6] |
| Giá trị mới (mã ngẫu nhiên) | 34,0 [34; 34] | 4,4 [4; 5] | 5,6 [5; 6] |

Sai số p95 không cắt ở 1 (đơn vị: lần, 1 = 100%):

| Dạng lỗi | Phương pháp | Sai số p95 không cắt |
|---|---|---|
| Giá trị mới | Cảnh báo | 0,027 [0,017; 0,038] |
| Giá trị mới | Loại bỏ bản ghi lỗi | 0,014 [0,009; 0,020] |
| Giá trị mới | Ngắt lan truyền | 0,017 [0,007; 0,030] |
| Giá trị mới | ReadGuard | 0,008 [0,004; 0,013] |
| Giá trị mới | Oracle chọn chế độ | 0,006 [0,002; 0,010] |
| Thay đổi đơn vị | Cảnh báo | 44,417 [30,006; 59,802] |
| Thay đổi đơn vị | Loại bỏ bản ghi lỗi | 0,092 [0,079; 0,105] |
| Thay đổi đơn vị | Ngắt lan truyền | 0,182 [0,142; 0,225] |
| Thay đổi đơn vị | ReadGuard | 0,049 [0,034; 0,064] |
| Thay đổi đơn vị | Oracle chọn chế độ | 0,048 [0,033; 0,064] |
| Gia tăng NULL | Cảnh báo | 0,042 [0,029; 0,056] |
| Gia tăng NULL | Loại bỏ bản ghi lỗi | 0,094 [0,082; 0,107] |
| Gia tăng NULL | Ngắt lan truyền | 0,097 [0,065; 0,130] |
| Gia tăng NULL | ReadGuard | 0,097 [0,065; 0,130] |
| Gia tăng NULL | Oracle chọn chế độ | 0,029 [0,019; 0,040] |

PASS, CLEAN, PIN và khoảng:

| Dạng lỗi | Phương pháp | Tỷ lệ PASS | Tỷ lệ CLEAN | Tỷ lệ PIN | Vi phạm PASS (gộp) | Độ phủ PASS (gộp) | Độ phủ PASS+CLEAN (gộp) |
|---|---|---|---|---|---|---|---|
| Giá trị mới | ReadGuard | 4,9% [4,5%; 5,3%] | 5,4% [4,9%; 5,8%] | 0,0% [0,0%; 0,0%] | 0,00% (0/760) | 100,00% (652/652) | 100,00% (1440/1440) |
| Thay đổi đơn vị | ReadGuard | 2,6% [2,4%; 2,8%] | 13,9% [12,8%; 15,0%] | 0,0% [0,0%; 0,0%] | 0,00% (0/400) | 100,00% (359/359) | 100,00% (2240/2240) |
| Gia tăng NULL | ReadGuard | 5,1% [4,7%; 5,6%] | 0,0% [0,0%; 0,0%] | 7,2% [6,6%; 7,8%] | 0,00% (0/800) | 64,00% (512/800) | 64,00% (512/800) |

Khoảng cách tới cận trên:

| Dạng lỗi | Cặp bị ảnh hưởng | δ TB: RG / cận trên | RG xa đáp án hơn | RG sai > ε, cận trên đúng | Cả hai sai > ε | RG sai mà cận trên đúng, theo chế độ |
|---|---|---|---|---|---|---|
| Giá trị mới | 1600 | 3,48% / 3,19% | 6,6% | 2,69% | 38,4% | clean (cận trên chọn pin): 43 |
| Thay đổi đơn vị | 2560 | 3,65% / 3,59% | 26,7% | 0,08% | 38,6% | clean (cận trên chọn pin): 2 |
| Gia tăng NULL | 1920 | 11,98% / 3,67% | 91,7% | 1,15% | 41,7% | pin (cận trên chọn clean): 18; pin (cận trên chọn full): 4 |

### E2. Ablation (P0)

| Dạng lỗi | Phương pháp | Độ cũ (lô) | Giữ số cũ | Sai số TB | Sai > ε | Can thiệp nhầm |
|---|---|---|---|---|---|---|
| Giá trị mới | ReadGuard | 0,00 [0,00; 0,00] | 0,0% [0,0%; 0,0%] | 0,3% [0,3%; 0,4%] | 4,2% [3,8%; 4,6%] | 0,0% [0,0%; 0,0%] |
| Giá trị mới | ReadGuard-noCLEAN | 0,19 [0,15; 0,22] | 5,4% [4,9%; 5,8%] | 0,9% [0,8%; 1,1%] | 4,0% [3,6%; 4,4%] | 0,0% [0,0%; 0,0%] |
| Giá trị mới | ReadGuard-noPASS | 0,00 [0,00; 0,00] | 0,0% [0,0%; 0,0%] | 0,3% [0,3%; 0,4%] | 4,2% [3,8%; 4,6%] | 5,2% [4,8%; 5,6%] |
| Giá trị mới | ReadGuard-noFULL | 0,00 [0,00; 0,00] | 0,0% [0,0%; 0,0%] | 0,4% [0,3%; 0,4%] | 5,1% [4,6%; 5,5%] | 0,9% [0,8%; 1,1%] |
| Thay đổi đơn vị | ReadGuard | 0,00 [0,00; 0,00] | 0,0% [0,0%; 0,0%] | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 0,0% [0,0%; 0,0%] |
| Thay đổi đơn vị | ReadGuard-noCLEAN | 0,47 [0,39; 0,56] | 13,9% [12,8%; 15,0%] | 1,9% [1,6%; 2,2%] | 7,1% [6,5%; 7,8%] | 0,0% [0,0%; 0,0%] |
| Thay đổi đơn vị | ReadGuard-noPASS | 0,00 [0,00; 0,00] | 0,0% [0,0%; 0,0%] | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 3,0% [2,7%; 3,3%] |
| Thay đổi đơn vị | ReadGuard-noFULL | 0,00 [0,00; 0,00] | 0,0% [0,0%; 0,0%] | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 0,0% [0,0%; 0,0%] |
| Gia tăng NULL | ReadGuard | 0,24 [0,20; 0,29] | 7,2% [6,6%; 7,8%] | 1,4% [1,2%; 1,7%] | 5,3% [4,9%; 5,7%] | 1,1% [1,0%; 1,2%] |
| Gia tăng NULL | ReadGuard-noCLEAN | 0,24 [0,20; 0,29] | 7,2% [6,6%; 7,8%] | 1,4% [1,2%; 1,7%] | 5,3% [4,9%; 5,7%] | 1,1% [1,0%; 1,2%] |
| Gia tăng NULL | ReadGuard-noPASS | 0,42 [0,34; 0,49] | 12,4% [11,4%; 13,3%] | 1,4% [1,2%; 1,7%] | 5,3% [4,9%; 5,7%] | 6,6% [6,1%; 7,2%] |
| Gia tăng NULL | ReadGuard-noFULL | 0,24 [0,20; 0,29] | 7,2% [6,6%; 7,8%] | 1,4% [1,2%; 1,7%] | 5,3% [4,9%; 5,7%] | 1,1% [1,0%; 1,2%] |

| Dạng lỗi | Phương pháp | Vi phạm nhất quán | Tỷ lệ PASS | Tỷ lệ CLEAN | Tỷ lệ PIN | Xử lý ước lượng (ms/cặp) | Vi phạm PASS (gộp) | Độ phủ PASS (gộp) | Độ phủ PASS+CLEAN (gộp) |
|---|---|---|---|---|---|---|---|---|---|
| Giá trị mới | ReadGuard | 12,3% [10,9%; 13,7%] | 4,9% [4,5%; 5,3%] | 5,4% [4,9%; 5,8%] | 0,0% [0,0%; 0,0%] | 8,6 [8,2; 8,9] | 0,00% (0/760) | 100,00% (652/652) | 100,00% (1440/1440) |
| Giá trị mới | ReadGuard-noCLEAN | 14,5% [13,3%; 15,7%] | 4,9% [4,5%; 5,3%] | 0,0% [0,0%; 0,0%] | 5,4% [4,9%; 5,8%] | 8,2 [7,9; 8,5] | 0,00% (0/760) | 100,00% (652/652) | 100,00% (652/652) |
| Giá trị mới | ReadGuard-noPASS | 12,3% [10,9%; 13,7%] | 0,0% [0,0%; 0,0%] | 10,3% [9,5%; 11,1%] | 0,0% [0,0%; 0,0%] | 5,5 [5,4; 5,6] | k.a.d. | k.a.d. | k.a.d. |
| Giá trị mới | ReadGuard-noFULL | 0,0% [0,0%; 0,0%] | 39,0% [36,0%; 42,0%] | 6,3% [5,7%; 6,8%] | 0,0% [0,0%; 0,0%] | 14,2 [13,4; 15,0] | 0,00% (0/6062) | 100,00% (5481/5481) | 100,00% (6400/6400) |
| Thay đổi đơn vị | ReadGuard | 15,1% [13,9%; 16,3%] | 2,6% [2,4%; 2,8%] | 13,9% [12,8%; 15,0%] | 0,0% [0,0%; 0,0%] | 7,0 [6,8; 7,2] | 0,00% (0/400) | 100,00% (359/359) | 100,00% (2240/2240) |
| Thay đổi đơn vị | ReadGuard-noCLEAN | 15,1% [13,9%; 16,3%] | 2,6% [2,4%; 2,8%] | 0,0% [0,0%; 0,0%] | 13,9% [12,8%; 15,0%] | 6,4 [6,3; 6,5] | 0,00% (0/400) | 100,00% (359/359) | 100,00% (359/359) |
| Thay đổi đơn vị | ReadGuard-noPASS | 15,1% [13,9%; 16,3%] | 0,0% [0,0%; 0,0%] | 16,5% [15,2%; 17,8%] | 0,0% [0,0%; 0,0%] | 5,5 [5,4; 5,6] | k.a.d. | k.a.d. | k.a.d. |
| Thay đổi đơn vị | ReadGuard-noFULL | 15,1% [13,9%; 16,3%] | 31,4% [29,0%; 33,8%] | 13,9% [12,8%; 15,0%] | 0,0% [0,0%; 0,0%] | 10,0 [9,5; 10,4] | 0,00% (0/4880) | 100,00% (4519/4519) | 100,00% (6400/6400) |
| Gia tăng NULL | ReadGuard | 15,1% [13,9%; 16,3%] | 5,1% [4,7%; 5,6%] | 0,0% [0,0%; 0,0%] | 7,2% [6,6%; 7,8%] | 6,0 [5,9; 6,1] | 0,00% (0/800) | 64,00% (512/800) | 64,00% (512/800) |
| Gia tăng NULL | ReadGuard-noCLEAN | 15,1% [13,9%; 16,3%] | 5,1% [4,7%; 5,6%] | 0,0% [0,0%; 0,0%] | 7,2% [6,6%; 7,8%] | 6,0 [5,9; 6,1] | 0,00% (0/800) | 64,00% (512/800) | 64,00% (512/800) |
| Gia tăng NULL | ReadGuard-noPASS | 15,1% [13,9%; 16,3%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 12,4% [11,4%; 13,3%] | 4,8 [4,8; 4,9] | k.a.d. | k.a.d. | k.a.d. |
| Gia tăng NULL | ReadGuard-noFULL | 15,1% [13,9%; 16,3%] | 38,1% [35,1%; 41,1%] | 0,0% [0,0%; 0,0%] | 7,2% [6,6%; 7,8%] | 11,5 [10,9; 12,0] | 0,00% (0/5920) | 94,55% (4992/5280) | 94,55% (4992/5280) |

- **Bỏ CLEAN:** độ cũ tăng 0,19 lô (giá trị mới) và 0,47 lô (đổi đơn vị); sai số trung bình tăng khoảng ba lần. Ở giá
  trị mới, tỷ lệ cặp sai > ε của bản bỏ CLEAN lại **thấp hơn** (4,0% so với 4,2%). Ở NULL không khác gì, vì CLEAN
  vốn bị cấm.
- **Bỏ phép thử độ nhạy:** can thiệp nhầm tăng ở cả ba dạng lỗi; sai số không đổi.
- **Bỏ lọc lineage:** ở giá trị mới, can thiệp nhầm tăng 0,9 điểm và tỷ lệ sai > ε tăng, nhưng **vi phạm nhất quán
  về 0%** (ReadGuard: 12,3%). Ở đổi đơn vị và NULL, can thiệp nhầm không đổi.
- "Xử lý ước lượng (ms/cặp)" là ước lượng từ thời gian truy vấn; số chi phí chính là E4.

### E3. Quét τ (P0)

| Dạng lỗi | τ | Phương pháp | Tỷ lệ PASS | Độ cũ (lô) | Sai số TB | Sai > ε | Can thiệp nhầm | Vi phạm PASS (gộp) | Độ phủ PASS (gộp) | Độ phủ PASS+CLEAN (gộp) |
|---|---|---|---|---|---|---|---|---|---|---|
| Giá trị mới | 0,0% | ReadGuard τ = 0 | 0,7% [0,6%; 0,8%] | 0,00 [0,00; 0,00] | 0,3% [0,3%; 0,4%] | 4,2% [3,8%; 4,6%] | 4,5% [4,1%; 4,8%] | 0,00% (0/108) | k.a.d. | 100,00% (1440/1440) |
| Giá trị mới | 0,5% | ReadGuard τ = 0,5% | 4,8% [4,5%; 5,2%] | 0,00 [0,00; 0,00] | 0,3% [0,3%; 0,4%] | 4,2% [3,8%; 4,6%] | 0,1% [0,0%; 0,1%] | 0,00% (0/750) | 100,00% (642/642) | 100,00% (1440/1440) |
| Giá trị mới | 1,0% | ReadGuard | 4,9% [4,5%; 5,3%] | 0,00 [0,00; 0,00] | 0,3% [0,3%; 0,4%] | 4,2% [3,8%; 4,6%] | 0,0% [0,0%; 0,0%] | 0,00% (0/760) | 100,00% (652/652) | 100,00% (1440/1440) |
| Giá trị mới | 2,0% | ReadGuard τ = 2% | 5,2% [4,8%; 5,6%] | 0,00 [0,00; 0,00] | 0,3% [0,3%; 0,4%] | 4,4% [4,0%; 4,7%] | 0,0% [0,0%; 0,0%] | 0,00% (0/808) | 100,00% (700/700) | 100,00% (1440/1440) |
| Giá trị mới | 5,0% | ReadGuard τ = 5% | 6,3% [5,8%; 6,8%] | 0,00 [0,00; 0,00] | 0,4% [0,3%; 0,4%] | 4,4% [4,0%; 4,7%] | 0,0% [0,0%; 0,0%] | 0,00% (0/975) | 100,00% (867/867) | 100,00% (1440/1440) |
| Thay đổi đơn vị | 0,0% | ReadGuard τ = 0 | 1,0% [0,8%; 1,1%] | 0,00 [0,00; 0,00] | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 1,9% [1,6%; 2,2%] | 0,00% (0/143) | 100,00% (102/102) | 100,00% (2240/2240) |
| Thay đổi đơn vị | 0,5% | ReadGuard τ = 0,5% | 2,4% [2,2%; 2,6%] | 0,00 [0,00; 0,00] | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 0,2% [0,1%; 0,3%] | 0,00% (0/370) | 100,00% (329/329) | 100,00% (2240/2240) |
| Thay đổi đơn vị | 1,0% | ReadGuard | 2,6% [2,4%; 2,8%] | 0,00 [0,00; 0,00] | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 0,0% [0,0%; 0,0%] | 0,00% (0/400) | 100,00% (359/359) | 100,00% (2240/2240) |
| Thay đổi đơn vị | 2,0% | ReadGuard τ = 2% | 2,6% [2,4%; 2,9%] | 0,00 [0,00; 0,00] | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 0,0% [0,0%; 0,0%] | 0,00% (0/407) | 100,00% (366/366) | 100,00% (2240/2240) |
| Thay đổi đơn vị | 5,0% | ReadGuard τ = 5% | 2,9% [2,7%; 3,2%] | 0,00 [0,00; 0,00] | 0,6% [0,5%; 0,7%] | 6,5% [6,0%; 7,0%] | 0,0% [0,0%; 0,0%] | 1,33% (6/452) | 100,00% (411/411) | 100,00% (2240/2240) |
| Gia tăng NULL | 0,0% | ReadGuard τ = 0 | 2,1% [1,9%; 2,2%] | 0,35 [0,29; 0,41] | 1,4% [1,2%; 1,7%] | 5,3% [4,9%; 5,7%] | 4,4% [4,0%; 4,8%] | 90,00% (288/320) | 10,00% (32/320) | 10,00% (32/320) |
| Gia tăng NULL | 0,5% | ReadGuard τ = 0,5% | 5,0% [4,7%; 5,3%] | 0,26 [0,21; 0,30] | 1,4% [1,2%; 1,7%] | 5,3% [4,9%; 5,7%] | 1,3% [1,1%; 1,4%] | 0,00% (0/770) | 62,60% (482/770) | 62,60% (482/770) |
| Gia tăng NULL | 1,0% | ReadGuard | 5,1% [4,7%; 5,6%] | 0,24 [0,20; 0,29] | 1,4% [1,2%; 1,7%] | 5,3% [4,9%; 5,7%] | 1,1% [1,0%; 1,2%] | 0,00% (0/800) | 64,00% (512/800) | 64,00% (512/800) |
| Gia tăng NULL | 2,0% | ReadGuard τ = 2% | 5,2% [4,8%; 5,6%] | 0,24 [0,20; 0,29] | 1,4% [1,2%; 1,7%] | 5,3% [4,9%; 5,7%] | 1,1% [1,0%; 1,2%] | 0,00% (0/804) | 64,18% (516/804) | 64,18% (516/804) |
| Gia tăng NULL | 5,0% | ReadGuard τ = 5% | 6,2% [5,7%; 6,6%] | 0,23 [0,19; 0,28] | 1,4% [1,2%; 1,6%] | 5,4% [5,0%; 5,8%] | 0,8% [0,7%; 0,9%] | 0,00% (0/951) | 69,72% (663/951) | 69,72% (663/951) |

Hình: `figures/hinh_E3_danh_doi_tau.png`. Ở giá trị mới và đổi đơn vị, đổi τ chủ yếu đổi **can thiệp nhầm** (4,5% ở
τ = 0 xuống 0,0% từ τ = 1% ở giá trị mới), còn độ cũ bằng 0 và sai số gần như không đổi. Chỉ NULL cho thấy đường đánh
đổi theo độ cũ.

Độ phủ ở NULL theo từng báo cáo:

| Báo cáo | Cặp PASS | Cặp không phủ đáp án | Trong số đó, khoảng co thành một điểm (min = max = số đang hiện) |
|---|---|---|---|
| avg_discount | 160 | 0 | 0 |
| avg_discount_zero | 160 | 0 | 0 |
| midband_discount_lines | 160 | 160 | 160 |
| net_revenue_total | 160 | 0 | 0 |
| q6_1994 | 160 | 128 | 128 |

Các cặp không được phủ thuộc báo cáo lọc `l_discount BETWEEN 0.05 AND 0.07`. Giả thuyết của lỗi NULL chỉ thử hai giá
trị ở hai đầu (p05, p95) và "giữ nguyên". Kết quả của phép lọc theo khoảng không đơn điệu theo giá trị thay thế, nên
ba giả thuyết cho cùng một số trong khi đáp án nằm ngoài. Khi đó khoảng hẹp **không** có nghĩa là báo cáo ít bị ảnh
hưởng. Vi phạm PASS ở τ = 1% vẫn bằng 0 vì ở bộ dữ liệu này tỷ lệ dòng lỗi nhỏ; ở τ = 0, vi phạm là 288/320.

### E4. Chi phí (P0)

3 seed, chạy tuần tự trên đúng đường chạy của sản phẩm (`ingest`, `decide`, `shown`), DuckDB 12 luồng, máy 15 GB RAM.

| SF | Số báo cáo | Bước 1 (s): trung vị / p95 | Bước 2 khi có sự cố (s): trung vị / p95 | Bước 2 khi không có sự cố (s) | Chạy báo cáo gốc (s) | Bước 2 / báo cáo gốc | Bộ nhớ đỉnh (MB) | Bảng trạng thái thêm / bảng hiện tại (MB) |
|---|---|---|---|---|---|---|---|---|
| 0,1 | 10 | 0,192 / 0,677 | 0,066 / 0,105 | 0,047 | 0,029 | 2,2 lần | 1286 | 23,5 / 18,9 |
| 0,1 | 40 | 0,191 / 0,796 | 0,321 / 0,397 | 0,175 | 0,099 | 3,2 lần | 1248 | 23,5 / 18,9 |
| 0,1 | 100 | 0,193 / 0,227 | 1,090 / 1,270 | 0,537 | 0,350 | 3,2 lần | 1388 | 23,5 / 18,9 |
| 0,5 | 10 | 0,638 / 0,876 | 0,098 / 0,141 | 0,069 | 0,051 | 1,9 lần | 5087 | 124,2 / 101,0 |
| 0,5 | 40 | 0,661 / 0,773 | 0,609 / 0,691 | 0,289 | 0,193 | 3,1 lần | 4010 | 124,2 / 101,0 |
| 0,5 | 100 | 0,663 / 0,772 | 1,936 / 2,104 | 0,881 | 0,642 | 3,0 lần | 4144 | 124,2 / 101,0 |
| 1,0 | 10 | 1,255 / 1,766 | 0,159 / 0,199 | 0,117 | 0,098 | 1,7 lần | 8328 | 251,9 / 205,5 |
| 1,0 | 40 | 1,265 / 1,841 | 0,998 / 1,111 | 0,433 | 0,347 | 2,9 lần | 8309 | 251,9 / 205,5 |
| 1,0 | 100 | 1,232 / 1,757 | 3,154 / 3,455 | 1,452 | 1,165 | 2,7 lần | 8166 | 251,9 / 205,5 |

Độ ổn định giữa 3 seed:

| SF | Số báo cáo | Bước 1, trung vị từng seed (s): nhỏ nhất–lớn nhất | Bước 2, trung vị từng seed (s): nhỏ nhất–lớn nhất | Số dòng lineitem |
|---|---|---|---|---|
| 0,1 | 10 | 0,187–0,197 | 0,065–0,067 | 600657 |
| 0,1 | 40 | 0,190–0,198 | 0,318–0,322 | 600657 |
| 0,1 | 100 | 0,191–0,198 | 1,086–1,104 | 600657 |
| 0,5 | 10 | 0,602–0,698 | 0,092–0,100 | 2999792 |
| 0,5 | 40 | 0,615–0,699 | 0,590–0,624 | 2999792 |
| 0,5 | 100 | 0,616–0,689 | 1,884–1,957 | 2999792 |
| 1,0 | 10 | 1,244–1,322 | 0,151–0,186 | 6001373 |
| 1,0 | 40 | 1,233–1,278 | 0,946–1,008 | 6001373 |
| 1,0 | 100 | 1,221–1,251 | 3,152–3,178 | 6001373 |

- Bước 1 không phụ thuộc số báo cáo, tăng gần tuyến tính theo dữ liệu (0,19; 0,66; 1,25 s).
- Bước 2 ở 100 báo cáo gấp 16,6–19,9 lần ở 10 báo cáo (H14 sai). Thời gian chạy báo cáo gốc cũng gấp khoảng 12 lần.
  Tỷ số bước 2 / báo cáo gốc tăng từ 1,7–2,2 (10 báo cáo) lên 2,7–3,2 (40 và 100 báo cáo). Nguyên nhân của phần tăng
  thêm **chưa được tách riêng**.
- **Bộ nhớ đỉnh là cận trên:** tiến trình đo gồm cả bộ sinh dữ liệu và luồng đáp án.
- Máy có dùng 2 GB swap trong lúc chạy. Ba seed của mỗi cấu hình sát nhau, nên không thấy dấu hiệu swap làm lệch,
  nhưng không loại trừ được.
- Hình: `figures/hinh_E4_chi_phi.png`.

**E4 không tách được kích thước bảng khỏi số sự kiện mỗi lô.** Bộ sinh lấy số thao tác mỗi lô tỷ lệ với quy mô
(`su_kien_moi_lo.py`):

| SF | Sự kiện lineitem mỗi lô (TB lô 1–3, seed 0) | Số dòng lineitem sau lô 3 |
|---|---|---|
| 0,1 | 1446 | 600522 |
| 0,5 | 7224 | 2999663 |
| 1,0 | 14608 | 6001293 |

Vì vậy E4 không xác nhận và cũng không bác bỏ nhận định "chi phí mỗi lô không phụ thuộc kích thước bảng" (mục 4.2.3
của khóa luận).

### E5. Bộ phát hiện (P1)

| Dạng lỗi | Bộ phát hiện | Sai số TB: RG − NLT | Cảnh báo: sai > ε / không nhãn | Loại bỏ bản ghi lỗi: sai > ε / không nhãn | Ngắt lan truyền: sai > ε / không nhãn | ReadGuard: sai > ε / không nhãn | RG: độ cũ | RG: vi phạm PASS |
|---|---|---|---|---|---|---|---|---|
| Thay đổi đơn vị | oracle, recall 1,00, precision 1,00 | -1,35% [-1,57%; -1,14%] | 13,9% / 0,0% | 12,1% / 0,0% | 7,3% / 0,0% | 6,4% / 0,0% | 0,00 | 0,00% |
| Thay đổi đơn vị | oracle, recall 1,00, precision 0,90 | -1,31% [-1,52%; -1,10%] | 13,9% / 0,0% | 14,1% / 0,0% | 7,3% / 0,0% | 6,4% / 0,0% | 0,00 | 0,25% |
| Thay đổi đơn vị | oracle, recall 1,00, precision 0,75 | -1,26% [-1,49%; -1,05%] | 13,9% / 0,0% | 15,8% / 0,0% | 7,4% / 0,0% | 6,6% / 0,0% | 0,00 | 0,00% |
| Thay đổi đơn vị | oracle, recall 0,90, precision 1,00 | 0,06% [0,01%; 0,10%] | 13,9% / 0,0% | 19,0% / 0,0% | 7,3% / 0,0% | 7,4% / 0,0% | 0,47 | 7,71% |
| Thay đổi đơn vị | oracle, recall 0,90, precision 0,90 | 0,02% [-0,00%; 0,05%] | 13,9% / 0,0% | 20,7% / 0,0% | 7,3% / 0,0% | 7,3% / 0,0% | 0,47 | 6,31% |
| Thay đổi đơn vị | oracle, recall 0,90, precision 0,75 | -0,03% [-0,11%; 0,03%] | 13,9% / 0,0% | 22,4% / 0,0% | 7,4% / 0,0% | 7,5% / 0,0% | 0,47 | 6,54% |
| Thay đổi đơn vị | oracle, recall 0,75, precision 1,00 | 0,08% [0,04%; 0,13%] | 13,9% / 0,0% | 18,8% / 0,0% | 7,3% / 0,0% | 7,5% / 0,0% | 0,47 | 14,32% |
| Thay đổi đơn vị | oracle, recall 0,75, precision 0,90 | 0,08% [0,05%; 0,12%] | 13,9% / 0,0% | 20,3% / 0,0% | 7,3% / 0,0% | 7,5% / 0,0% | 0,47 | 14,02% |
| Thay đổi đơn vị | oracle, recall 0,75, precision 0,75 | 0,04% [-0,03%; 0,10%] | 13,9% / 0,0% | 22,0% / 0,0% | 7,4% / 0,0% | 7,6% / 0,0% | 0,47 | 13,66% |
| Thay đổi đơn vị | oracle, recall 0,50, precision 1,00 | 0,11% [0,06%; 0,16%] | 13,9% / 0,0% | 18,2% / 0,0% | 7,3% / 0,0% | 7,6% / 0,0% | 0,46 | 18,98% |
| Thay đổi đơn vị | oracle, recall 0,50, precision 0,90 | 0,11% [0,05%; 0,17%] | 13,9% / 0,0% | 19,2% / 0,0% | 7,3% / 0,0% | 7,6% / 0,0% | 0,46 | 20,37% |
| Thay đổi đơn vị | oracle, recall 0,50, precision 0,75 | 0,09% [0,02%; 0,15%] | 13,9% / 0,0% | 21,3% / 0,0% | 7,3% / 0,0% | 7,7% / 0,0% | 0,46 | 19,58% |
| Thay đổi đơn vị | bộ luật | -1,35% [-1,57%; -1,14%] | 13,9% / 0,0% | 12,1% / 0,0% | 7,3% / 0,0% | 6,4% / 0,0% | 0,00 | 0,00% |
| Thay đổi đơn vị | Great Expectations | -1,35% [-1,57%; -1,14%] | 13,9% / 0,0% | 12,1% / 0,0% | 7,3% / 0,0% | 6,4% / 0,0% | 0,00 | 0,00% |
| Giá trị mới | oracle, recall 1,00, precision 1,00 | -0,72% [-0,83%; -0,62%] | 5,4% / 0,0% | 5,1% / 0,0% | 4,4% / 0,0% | 4,2% / 0,0% | 0,00 | 0,00% |
| Giá trị mới | oracle, recall 1,00, precision 0,90 | -0,72% [-0,83%; -0,61%] | 5,4% / 0,0% | 5,1% / 0,0% | 4,4% / 0,0% | 4,2% / 0,0% | 0,00 | 0,66% |
| Giá trị mới | oracle, recall 1,00, precision 0,75 | -0,70% [-0,82%; -0,60%] | 5,4% / 0,0% | 5,3% / 0,0% | 4,4% / 0,0% | 4,2% / 0,0% | 0,00 | 0,67% |
| Giá trị mới | oracle, recall 0,90, precision 1,00 | -0,09% [-0,13%; -0,03%] | 5,4% / 0,0% | 6,1% / 0,0% | 4,4% / 0,0% | 4,1% / 0,0% | 0,18 | 2,45% |
| Giá trị mới | oracle, recall 0,90, precision 0,90 | -0,07% [-0,12%; -0,02%] | 5,4% / 0,0% | 6,1% / 0,0% | 4,4% / 0,0% | 4,1% / 0,0% | 0,18 | 2,58% |
| Giá trị mới | oracle, recall 0,90, precision 0,75 | -0,05% [-0,10%; 0,01%] | 5,4% / 0,0% | 6,4% / 0,0% | 4,4% / 0,0% | 4,1% / 0,0% | 0,18 | 2,24% |
| Giá trị mới | oracle, recall 0,75, precision 1,00 | -0,01% [-0,09%; 0,06%] | 5,4% / 0,0% | 6,0% / 0,0% | 4,4% / 0,0% | 4,2% / 0,0% | 0,18 | 6,02% |
| Giá trị mới | oracle, recall 0,75, precision 0,90 | -0,06% [-0,11%; -0,01%] | 5,4% / 0,0% | 6,1% / 0,0% | 4,4% / 0,0% | 4,1% / 0,0% | 0,18 | 4,36% |
| Giá trị mới | oracle, recall 0,75, precision 0,75 | -0,01% [-0,06%; 0,05%] | 5,4% / 0,0% | 6,2% / 0,0% | 4,4% / 0,0% | 4,2% / 0,0% | 0,18 | 4,76% |
| Giá trị mới | oracle, recall 0,50, precision 1,00 | 0,02% [-0,05%; 0,10%] | 5,4% / 0,0% | 5,9% / 0,0% | 4,4% / 0,0% | 4,4% / 0,0% | 0,17 | 13,27% |
| Giá trị mới | oracle, recall 0,50, precision 0,90 | -0,03% [-0,10%; 0,04%] | 5,4% / 0,0% | 5,9% / 0,0% | 4,4% / 0,0% | 4,3% / 0,0% | 0,17 | 11,74% |
| Giá trị mới | oracle, recall 0,50, precision 0,75 | 0,01% [-0,05%; 0,09%] | 5,4% / 0,0% | 6,0% / 0,0% | 4,4% / 0,0% | 4,3% / 0,0% | 0,18 | 10,27% |
| Giá trị mới | bộ luật | -0,72% [-0,83%; -0,62%] | 5,4% / 0,0% | 5,1% / 0,0% | 4,4% / 0,0% | 4,2% / 0,0% | 0,00 | 0,00% |
| Giá trị mới | Great Expectations | -0,72% [-0,83%; -0,62%] | 5,4% / 0,0% | 5,1% / 0,0% | 4,4% / 0,0% | 4,2% / 0,0% | 0,00 | 0,00% |

| Dạng lỗi | So với oracle | Seed trùng khít mọi cột (trừ thời gian) |
|---|---|---|
| Thay đổi đơn vị | Bộ luật | 30/30 |
| Thay đổi đơn vị | Great Expectations | 30/30 |
| Giá trị mới | Bộ luật | 30/30 |
| Giá trị mới | Great Expectations | 30/30 |

| Dạng lỗi | Recall (precision 1) | Tỷ lệ CLEAN | Tỷ lệ PIN | Độ cũ (lô) | Vi phạm PASS (gộp) |
|---|---|---|---|---|---|
| Thay đổi đơn vị | 1 | 13,89% | 0,00% | 0,000 | 0/400 |
| Thay đổi đơn vị | 0,9 | 0,00% | 13,86% | 0,474 | 31/402 |
| Thay đổi đơn vị | 0,75 | 0,00% | 13,62% | 0,465 | 63/440 |
| Thay đổi đơn vị | 0,5 | 0,00% | 13,43% | 0,459 | 89/469 |
| Giá trị mới | 1 | 5,39% | 0,00% | 0,000 | 0/760 |
| Giá trị mới | 0,9 | 0,13% | 5,16% | 0,181 | 19/775 |
| Giá trị mới | 0,75 | 0,00% | 5,14% | 0,178 | 48/798 |
| Giá trị mới | 0,5 | 0,00% | 4,73% | 0,171 | 114/859 |

- Bộ luật và Great Expectations trùng khít oracle: lỗi được chèn ('X', ×1000) tách bạch hoàn toàn. Phép so này
  **không nói gì** về chất lượng bộ phát hiện trên lỗi khó.
- Với recall < 1, sự kiện bỏ sót làm phần dư khác 0, nên CLEAN bị khóa. Độ cũ khi đó xấp xỉ bản ReadGuard-noCLEAN.
- Vi phạm PASS tăng tới 89/469 (đổi đơn vị) và 114/859 (giá trị mới) ở recall 0,5: phép thử độ nhạy chỉ thấy các sự
  kiện đã bị đánh dấu.
- Sai số không nhãn vẫn 0% ở mọi mức nhiễu: ở p = 30%, mỗi lô lỗi có rất nhiều dòng lỗi, nên dù bỏ sót một nửa sự cố
  vẫn được mở. Nhiễu ở đây là nhiễu **theo sự kiện**, không phải bỏ sót cả sự cố.
- Hình: `figures/hinh_E5_bo_phat_hien.png`.

### E6. Cách dựng khung nhìn sạch (P1)

| Dạng lỗi | k | q | Không làm gì: δ TB | Theo sự kiện: δ TB | Loại dòng: δ TB | Theo ô: δ TB | Theo ô − theo sự kiện [KTC 95%] |
|---|---|---|---|---|---|---|---|
| Thay đổi đơn vị | 2 | 0,0 | 3,945% | 3,551% | 3,561% | 3,556% | 0,006% [0,005%; 0,006%] |
| Thay đổi đơn vị | 2 | 0,5 | 3,945% | 3,551% | 3,561% | 3,556% | 0,006% [0,005%; 0,006%] |
| Thay đổi đơn vị | 2 | 1,0 | 3,945% | 3,551% | 3,561% | 3,556% | 0,006% [0,005%; 0,006%] |
| Thay đổi đơn vị | 10 | 0,0 | 32,926% | 3,551% | 3,561% | 3,556% | 0,006% [0,005%; 0,006%] |
| Thay đổi đơn vị | 10 | 0,5 | 32,926% | 3,551% | 3,561% | 3,556% | 0,006% [0,005%; 0,006%] |
| Thay đổi đơn vị | 10 | 1,0 | 32,926% | 3,551% | 3,561% | 3,556% | 0,006% [0,005%; 0,006%] |
| Thay đổi đơn vị | 1000 | 0,0 | 66,998% | 3,551% | 3,561% | 3,556% | 0,006% [0,005%; 0,006%] |
| Thay đổi đơn vị | 1000 | 0,5 | 66,998% | 3,551% | 3,561% | 3,556% | 0,006% [0,005%; 0,006%] |
| Thay đổi đơn vị | 1000 | 1,0 | 66,998% | 3,551% | 3,561% | 3,556% | 0,006% [0,005%; 0,006%] |
| Thay đổi đơn vị | 100 | 0,5 | 48,929% | 3,551% | 3,561% | 3,556% | 0,006% [0,005%; 0,006%] |
| Giá trị mới | — | 0,0 | 21,824% | 2,628% | 2,627% | 2,628% | 0,000% [0,000%; 0,000%] |
| Giá trị mới | — | 0,5 | 22,650% | 3,257% | 3,256% | 3,453% | 0,197% [0,172%; 0,224%] |
| Giá trị mới | — | 1,0 | 23,428% | 3,849% | 3,849% | 4,232% | 0,382% [0,338%; 0,430%] |
| Gia tăng NULL | — | 0,0 | 4,181% | 3,483% | 3,516% | 4,141% | 0,658% [0,585%; 0,736%] |
| Gia tăng NULL | — | 0,5 | 4,182% | 3,483% | 3,517% | 4,141% | 0,658% [0,585%; 0,735%] |
| Gia tăng NULL | — | 1,0 | 4,183% | 3,483% | 3,517% | 4,141% | 0,658% [0,585%; 0,735%] |

| Dạng lỗi | k | q | Số cặp bị ảnh hưởng | Theo sự kiện: sai hơn / từ đúng thành sai | Loại dòng: sai hơn / từ đúng thành sai | Theo ô: sai hơn / từ đúng thành sai |
|---|---|---|---|---|---|---|
| Thay đổi đơn vị | 2 | 0,0 | 2560 | 13,6% / 1,2% | 13,6% / 1,2% | 13,6% / 1,2% |
| Thay đổi đơn vị | 2 | 0,5 | 2560 | 13,6% / 1,2% | 13,6% / 1,2% | 13,6% / 1,2% |
| Thay đổi đơn vị | 2 | 1,0 | 2560 | 13,6% / 1,2% | 13,6% / 1,2% | 13,6% / 1,2% |
| Thay đổi đơn vị | 10 | 0,0 | 2560 | 13,0% / 0,5% | 13,0% / 0,5% | 13,0% / 0,5% |
| Thay đổi đơn vị | 10 | 0,5 | 2560 | 13,0% / 0,5% | 13,0% / 0,5% | 13,0% / 0,5% |
| Thay đổi đơn vị | 10 | 1,0 | 2560 | 13,0% / 0,5% | 13,0% / 0,5% | 13,0% / 0,5% |
| Thay đổi đơn vị | 1000 | 0,0 | 2560 | 6,5% / 0,2% | 6,5% / 0,2% | 6,5% / 0,2% |
| Thay đổi đơn vị | 1000 | 0,5 | 2560 | 6,5% / 0,2% | 6,5% / 0,2% | 6,5% / 0,2% |
| Thay đổi đơn vị | 1000 | 1,0 | 2560 | 6,5% / 0,2% | 6,5% / 0,2% | 6,5% / 0,2% |
| Thay đổi đơn vị | 100 | 0,5 | 2560 | 6,6% / 0,3% | 6,6% / 0,3% | 6,6% / 0,3% |
| Giá trị mới | — | 0,0 | 1600 | 10,0% / 0,0% | 10,0% / 0,0% | 10,0% / 0,0% |
| Giá trị mới | — | 0,5 | 1600 | 10,0% / 0,0% | 10,0% / 0,0% | 10,0% / 0,0% |
| Giá trị mới | — | 1,0 | 1600 | 10,0% / 0,0% | 10,0% / 0,0% | 10,0% / 0,0% |
| Gia tăng NULL | — | 0,0 | 1920 | 5,9% / 0,0% | 0,0% / 0,0% | 5,9% / 0,0% |
| Gia tăng NULL | — | 0,5 | 1920 | 7,0% / 0,0% | 0,0% / 0,0% | 7,0% / 0,0% |
| Gia tăng NULL | — | 1,0 | 1920 | 5,6% / 0,0% | 0,0% / 0,0% | 5,6% / 0,0% |

| Cấu hình | Báo cáo | Không làm gì | Theo sự kiện | Loại dòng | Theo ô |
|---|---|---|---|---|---|
| Giá trị mới, q = 0 | không báo cáo nào | — | — | — | — |
| Giá trị mới, q = 1 | recent_return_rate | 8,550% | 4,502% | 4,502% | 8,550% |
| Gia tăng NULL, q = 0,5 | avg_discount_zero | 0,153% | 0,002% | 0,002% | 0,106% |
| Gia tăng NULL, q = 0,5 | recent_avg_discount_zero | 8,518% | 0,180% | 0,182% | 8,465% |

| Dạng lỗi | k | q | Phương pháp | Sai số TB | Sai > ε | Tỷ lệ CLEAN | Tỷ lệ PIN | Độ cũ (lô) |
|---|---|---|---|---|---|---|---|---|
| Thay đổi đơn vị | 2 | 0,0 | Cảnh báo | 0,7% [0,6%; 0,8%] | 7,6% [7,0%; 8,2%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 2 | 0,0 | ReadGuard | 1,8% [1,5%; 2,1%] | 6,5% [5,9%; 7,1%] | 0,0% [0,0%; 0,0%] | 7,6% [7,0%; 8,2%] | 0,26 [0,21; 0,31] |
| Thay đổi đơn vị | 2 | 0,0 | CLEAN hoàn tác theo ô | 1,8% [1,5%; 2,1%] | 6,5% [5,9%; 7,1%] | 0,0% [0,0%; 0,0%] | 7,6% [7,0%; 8,2%] | 0,26 [0,21; 0,31] |
| Thay đổi đơn vị | 2 | 0,0 | CLEAN loại dòng | 1,8% [1,5%; 2,1%] | 6,5% [5,9%; 7,1%] | 0,0% [0,0%; 0,0%] | 7,6% [7,0%; 8,2%] | 0,26 [0,21; 0,31] |
| Thay đổi đơn vị | 2 | 0,5 | Cảnh báo | 0,7% [0,6%; 0,8%] | 7,6% [7,0%; 8,2%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 2 | 0,5 | ReadGuard | 1,8% [1,5%; 2,1%] | 6,5% [5,9%; 7,1%] | 0,0% [0,0%; 0,0%] | 7,6% [7,0%; 8,2%] | 0,26 [0,21; 0,31] |
| Thay đổi đơn vị | 2 | 0,5 | CLEAN hoàn tác theo ô | 1,8% [1,5%; 2,1%] | 6,5% [5,9%; 7,1%] | 0,0% [0,0%; 0,0%] | 7,6% [7,0%; 8,2%] | 0,26 [0,21; 0,31] |
| Thay đổi đơn vị | 2 | 0,5 | CLEAN loại dòng | 1,8% [1,5%; 2,1%] | 6,5% [5,9%; 7,1%] | 0,0% [0,0%; 0,0%] | 7,6% [7,0%; 8,2%] | 0,26 [0,21; 0,31] |
| Thay đổi đơn vị | 2 | 1,0 | Cảnh báo | 0,7% [0,6%; 0,8%] | 7,6% [7,0%; 8,2%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 2 | 1,0 | ReadGuard | 1,8% [1,5%; 2,1%] | 6,5% [5,9%; 7,1%] | 0,0% [0,0%; 0,0%] | 7,6% [7,0%; 8,2%] | 0,26 [0,21; 0,31] |
| Thay đổi đơn vị | 2 | 1,0 | CLEAN hoàn tác theo ô | 1,8% [1,5%; 2,1%] | 6,5% [5,9%; 7,1%] | 0,0% [0,0%; 0,0%] | 7,6% [7,0%; 8,2%] | 0,26 [0,21; 0,31] |
| Thay đổi đơn vị | 2 | 1,0 | CLEAN loại dòng | 1,8% [1,5%; 2,1%] | 6,5% [5,9%; 7,1%] | 0,0% [0,0%; 0,0%] | 7,6% [7,0%; 8,2%] | 0,26 [0,21; 0,31] |
| Thay đổi đơn vị | 10 | 0,0 | Cảnh báo | 5,5% [4,9%; 6,2%] | 10,7% [9,6%; 11,8%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 10 | 0,0 | ReadGuard | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 10,7% [9,5%; 11,8%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 10 | 0,0 | CLEAN hoàn tác theo ô | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 10,7% [9,5%; 11,8%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 10 | 0,0 | CLEAN loại dòng | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 10,7% [9,5%; 11,8%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 10 | 0,5 | Cảnh báo | 5,5% [4,9%; 6,2%] | 10,7% [9,6%; 11,8%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 10 | 0,5 | ReadGuard | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 10,7% [9,5%; 11,8%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 10 | 0,5 | CLEAN hoàn tác theo ô | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 10,7% [9,5%; 11,8%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 10 | 0,5 | CLEAN loại dòng | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 10,7% [9,5%; 11,8%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 10 | 1,0 | Cảnh báo | 5,5% [4,9%; 6,2%] | 10,7% [9,6%; 11,8%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 10 | 1,0 | ReadGuard | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 10,7% [9,5%; 11,8%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 10 | 1,0 | CLEAN hoàn tác theo ô | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 10,7% [9,5%; 11,8%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 10 | 1,0 | CLEAN loại dòng | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 10,7% [9,5%; 11,8%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 1000 | 0,0 | Cảnh báo | 11,1% [10,1%; 12,1%] | 13,9% [12,8%; 15,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 1000 | 0,0 | ReadGuard | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 13,9% [12,8%; 15,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 1000 | 0,0 | CLEAN hoàn tác theo ô | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 13,9% [12,8%; 15,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 1000 | 0,0 | CLEAN loại dòng | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 13,9% [12,8%; 15,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 1000 | 0,5 | Cảnh báo | 11,1% [10,1%; 12,1%] | 13,9% [12,8%; 15,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 1000 | 0,5 | ReadGuard | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 13,9% [12,8%; 15,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 1000 | 0,5 | CLEAN hoàn tác theo ô | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 13,9% [12,8%; 15,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 1000 | 0,5 | CLEAN loại dòng | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 13,9% [12,8%; 15,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 1000 | 1,0 | Cảnh báo | 11,1% [10,1%; 12,1%] | 13,9% [12,8%; 15,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 1000 | 1,0 | ReadGuard | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 13,9% [12,8%; 15,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 1000 | 1,0 | CLEAN hoàn tác theo ô | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 13,9% [12,8%; 15,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 1000 | 1,0 | CLEAN loại dòng | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 13,9% [12,8%; 15,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 100 | 0,5 | Cảnh báo | 8,1% [7,4%; 8,8%] | 13,7% [12,6%; 14,8%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 100 | 0,5 | ReadGuard | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 13,7% [12,6%; 14,7%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 100 | 0,5 | CLEAN hoàn tác theo ô | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 13,7% [12,6%; 14,7%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Thay đổi đơn vị | 100 | 0,5 | CLEAN loại dòng | 0,6% [0,5%; 0,7%] | 6,4% [5,9%; 6,9%] | 13,7% [12,6%; 14,7%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Giá trị mới | — | 0,0 | Cảnh báo | 2,3% [2,1%; 2,4%] | 3,4% [3,1%; 3,7%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Giá trị mới | — | 0,0 | ReadGuard | 0,3% [0,2%; 0,3%] | 2,4% [2,2%; 2,6%] | 3,4% [3,1%; 3,7%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Giá trị mới | — | 0,0 | CLEAN hoàn tác theo ô | 0,3% [0,2%; 0,3%] | 2,4% [2,2%; 2,6%] | 3,4% [3,1%; 3,7%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Giá trị mới | — | 0,0 | CLEAN loại dòng | 0,3% [0,2%; 0,3%] | 2,4% [2,2%; 2,6%] | 3,4% [3,1%; 3,7%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Giá trị mới | — | 0,5 | Cảnh báo | 2,3% [2,1%; 2,5%] | 5,4% [4,9%; 5,8%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Giá trị mới | — | 0,5 | ReadGuard | 0,3% [0,3%; 0,4%] | 4,2% [3,8%; 4,6%] | 5,4% [4,9%; 5,8%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Giá trị mới | — | 0,5 | CLEAN hoàn tác theo ô | 0,4% [0,3%; 0,4%] | 4,4% [4,0%; 4,7%] | 5,4% [4,9%; 5,8%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Giá trị mới | — | 0,5 | CLEAN loại dòng | 0,3% [0,3%; 0,4%] | 4,2% [3,8%; 4,6%] | 5,4% [4,9%; 5,8%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Giá trị mới | — | 1,0 | Cảnh báo | 2,4% [2,2%; 2,6%] | 5,5% [5,0%; 5,9%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Giá trị mới | — | 1,0 | ReadGuard | 0,4% [0,3%; 0,5%] | 4,4% [4,0%; 4,8%] | 5,5% [5,0%; 5,9%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Giá trị mới | — | 1,0 | CLEAN hoàn tác theo ô | 0,5% [0,4%; 0,5%] | 4,4% [4,1%; 4,8%] | 5,5% [5,0%; 5,9%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Giá trị mới | — | 1,0 | CLEAN loại dòng | 0,4% [0,3%; 0,5%] | 4,4% [4,0%; 4,8%] | 5,5% [5,0%; 5,9%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Gia tăng NULL | — | 0,0 | Cảnh báo | 0,5% [0,4%; 0,6%] | 6,2% [5,7%; 6,7%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Gia tăng NULL | — | 0,0 | ReadGuard | 1,4% [1,2%; 1,7%] | 5,3% [4,9%; 5,7%] | 0,0% [0,0%; 0,0%] | 7,2% [6,6%; 7,8%] | 0,24 [0,20; 0,29] |
| Gia tăng NULL | — | 0,0 | CLEAN hoàn tác theo ô | 1,4% [1,2%; 1,7%] | 5,3% [4,9%; 5,7%] | 0,0% [0,0%; 0,0%] | 7,2% [6,6%; 7,8%] | 0,24 [0,20; 0,29] |
| Gia tăng NULL | — | 0,0 | CLEAN loại dòng | 1,4% [1,2%; 1,7%] | 5,3% [4,9%; 5,7%] | 0,0% [0,0%; 0,0%] | 7,2% [6,6%; 7,8%] | 0,24 [0,20; 0,29] |
| Gia tăng NULL | — | 0,5 | Cảnh báo | 0,5% [0,4%; 0,6%] | 6,2% [5,7%; 6,7%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Gia tăng NULL | — | 0,5 | ReadGuard | 1,4% [1,2%; 1,7%] | 5,3% [4,9%; 5,7%] | 0,0% [0,0%; 0,0%] | 7,2% [6,6%; 7,8%] | 0,24 [0,20; 0,29] |
| Gia tăng NULL | — | 0,5 | CLEAN hoàn tác theo ô | 1,4% [1,2%; 1,7%] | 5,3% [4,9%; 5,7%] | 0,0% [0,0%; 0,0%] | 7,2% [6,6%; 7,8%] | 0,24 [0,20; 0,29] |
| Gia tăng NULL | — | 0,5 | CLEAN loại dòng | 1,4% [1,2%; 1,7%] | 5,3% [4,9%; 5,7%] | 0,0% [0,0%; 0,0%] | 7,2% [6,6%; 7,8%] | 0,24 [0,20; 0,29] |
| Gia tăng NULL | — | 1,0 | Cảnh báo | 0,5% [0,5%; 0,6%] | 6,2% [5,7%; 6,7%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,00 [0,00; 0,00] |
| Gia tăng NULL | — | 1,0 | ReadGuard | 1,4% [1,2%; 1,7%] | 5,3% [4,9%; 5,7%] | 0,0% [0,0%; 0,0%] | 7,2% [6,6%; 7,8%] | 0,24 [0,20; 0,29] |
| Gia tăng NULL | — | 1,0 | CLEAN hoàn tác theo ô | 1,4% [1,2%; 1,7%] | 5,3% [4,9%; 5,7%] | 0,0% [0,0%; 0,0%] | 7,2% [6,6%; 7,8%] | 0,24 [0,20; 0,29] |
| Gia tăng NULL | — | 1,0 | CLEAN loại dòng | 1,4% [1,2%; 1,7%] | 5,3% [4,9%; 5,7%] | 0,0% [0,0%; 0,0%] | 7,2% [6,6%; 7,8%] | 0,24 [0,20; 0,29] |

- **Ở mọi báo cáo mà hai cách lệch nhau đáng kể, hoàn tác theo ô đều sai hơn hoàn tác theo sự kiện.** Ở giá trị
  mới q = 1, `recent_return_rate`: theo ô giữ
  `l_linestatus = 'F'` mới nhưng trả cờ về giá trị cũ, tạo một dòng "lai" lọt vào mẫu số; sai số bằng đúng lúc không
  làm gì (8,550%), theo sự kiện là 4,502%.
- Ở NULL, dòng mới không có giá trị cũ nên ô vẫn trống; `COALESCE` coi là 0. `recent_avg_discount_zero`: theo ô
  8,465%, không làm gì 8,518%, theo sự kiện 0,180%.
- **CLEAN có thể tệ hơn không làm gì.** Ở k = 2, 13,6% cặp bị ảnh hưởng có CLEAN sai hơn số hiện tại, 1,2% chuyển từ
  đúng thành sai. Ở k = 1000 vẫn còn 6,5% và 0,2%. Lý do: CLEAN theo sự kiện bỏ cả **dòng mới** bị lỗi.
- Ở đổi đơn vị, ba cách CLEAN không đổi theo k (CLEAN không còn giá trị lỗi) và không đổi theo q (mục 5.2).
- Hình: `figures/hinh_E6_bien_the_clean.png`.

### E7

Không chạy (mục 6).

### E8. Tỷ lệ lỗi (P1)

| Dạng lỗi | p | Lô có sự cố bị cờ lan rộng | Tỷ lệ dòng nghi lỗi lớn nhất trên bảng | Số báo cáo nhóm (c), TB | Sai > ε: CB / Loại bỏ / NLT / RG | Sai số TB: CB / Loại bỏ / NLT / RG | RG: độ cũ |
|---|---|---|---|---|---|---|---|
| Giá trị mới | 1% | 0/122 | 0,00% | 1,9 | 1,6% / 0,1% / 3,2% / 0,1% | 1,56% / 0,02% / 0,79% / 0,02% | 0,00 |
| Giá trị mới | 5% | 0/158 | 0,01% | 4,2 | 3,1% / 1,6% / 4,2% / 1,6% | 2,11% / 0,10% / 1,06% / 0,09% | 0,00 |
| Giá trị mới | 30% | 0/160 | 0,04% | 5,7 | 5,4% / 5,1% / 4,4% / 4,2% | 2,34% / 0,38% / 1,07% / 0,35% | 0,00 |
| Giá trị mới | 60% | 0/160 | 0,07% | 5,8 | 5,7% / 5,6% / 4,7% / 4,6% | 2,60% / 0,73% / 1,06% / 0,67% | 0,00 |
| Thay đổi đơn vị | 1% | 0/160 | 0,01% | 12,0 | 11,8% / 0,2% / 7,3% / 0,1% | 7,44% / 0,05% / 1,94% / 0,03% | 0,00 |
| Thay đổi đơn vị | 5% | 0/160 | 0,05% | 13,3 | 13,1% / 7,5% / 7,3% / 4,6% | 8,43% / 0,19% / 1,94% / 0,11% | 0,00 |
| Thay đổi đơn vị | 30% | 0/160 | 0,29% | 13,9 | 13,9% / 12,1% / 7,3% / 6,4% | 11,12% / 1,03% / 1,94% / 0,59% | 0,00 |
| Thay đổi đơn vị | 60% | 0/160 | 0,56% | 14,3 | 14,2% / 13,0% / 7,3% / 6,5% | 11,92% / 1,99% / 1,94% / 1,13% | 0,00 |
| Gia tăng NULL | 1% | 0/160 | 0,01% | 0,0 | 0,0% / 0,1% / 5,3% / 0,1% | 0,02% / 0,06% / 1,44% / 0,08% | 0,01 |
| Gia tăng NULL | 5% | 0/160 | 0,06% | 5,8 | 4,3% / 8,6% / 5,3% / 4,4% | 0,09% / 0,26% / 1,44% / 1,34% | 0,23 |
| Gia tăng NULL | 30% | 0/160 | 0,35% | 6,0 | 6,2% / 15,2% / 5,3% / 5,3% | 0,53% / 1,29% / 1,44% / 1,44% | 0,24 |
| Gia tăng NULL | 60% | 0/160 | 0,69% | 6,1 | 6,2% / 16,2% / 5,3% / 5,3% | 1,06% / 2,51% / 1,44% / 1,45% | 0,26 |

Ở giá trị mới và NULL với p ≤ 5%, tỷ lệ cặp sai > ε của Ngắt lan truyền cao hơn cả Cảnh báo: số cũ lệch hơn chính
lỗi. Ở NULL, sai số trung bình của ReadGuard cao hơn Cảnh báo ở cả bốn mức p. Hình: `figures/hinh_E8_ti_le_loi.png`.

### E9. NYC TLC, dữ liệu thật (P2)

Thay đổi trên dữ liệu TLC là **hợp lệ**: đáp án chính là số trên dữ liệu hiện tại. Vì vậy Cảnh báo đạt 0 cặp sai theo
định nghĩa, và mọi cặp bị can thiệp mà sai > ε là **che một thay đổi hợp lệ**. 5 mẫu con rời nhau.

| Số mẫu con | Số dòng mỗi mẫu: nhỏ nhất–lớn nhất | Báo cáo | Lô | Cặp mỗi lần chạy |
|---|---|---|---|---|
| 5 | 320349–320358 | 8 | 35 | 280 |

| Xác nhận sau (lô) | Phương pháp | Cặp hiện số cũ (TB [nhỏ nhất; lớn nhất]) | Cặp bị can thiệp (TB [nhỏ nhất; lớn nhất]) | Cặp che thay đổi hợp lệ (TB [nhỏ nhất; lớn nhất]) | Cặp sai > ε (TB [nhỏ nhất; lớn nhất]) | Cặp sai > ε không nhãn (TB [nhỏ nhất; lớn nhất]) |
|---|---|---|---|---|---|---|
| 0 | Cảnh báo | 0,0 [0; 0] | 0,0 [0; 0] | 0,0 [0; 0] | 0,0 [0; 0] | 0,0 [0; 0] |
| 0 | Loại bỏ bản ghi lỗi | 0,0 [0; 0] | 22,4 [16; 24] | 3,0 [2; 4] | 3,0 [2; 4] | 0,0 [0; 0] |
| 0 | Ngắt lan truyền | 5,6 [4; 6] | 5,6 [4; 6] | 3,4 [3; 4] | 3,4 [3; 4] | 0,0 [0; 0] |
| 0 | ReadGuard | 1,0 [1; 1] | 2,8 [2; 3] | 2,4 [2; 3] | 2,4 [2; 3] | 0,0 [0; 0] |
| 1 | Cảnh báo | 0,0 [0; 0] | 0,0 [0; 0] | 0,0 [0; 0] | 0,0 [0; 0] | 0,0 [0; 0] |
| 1 | Loại bỏ bản ghi lỗi | 0,0 [0; 0] | 22,4 [16; 24] | 3,0 [2; 4] | 3,0 [2; 4] | 0,0 [0; 0] |
| 1 | Ngắt lan truyền | 5,6 [4; 6] | 5,6 [4; 6] | 3,4 [3; 4] | 3,4 [3; 4] | 0,0 [0; 0] |
| 1 | ReadGuard | 1,0 [1; 1] | 2,8 [2; 3] | 2,4 [2; 3] | 2,4 [2; 3] | 0,0 [0; 0] |
| 2 | Cảnh báo | 0,0 [0; 0] | 0,0 [0; 0] | 0,0 [0; 0] | 0,0 [0; 0] | 0,0 [0; 0] |
| 2 | Loại bỏ bản ghi lỗi | 0,0 [0; 0] | 44,8 [32; 48] | 9,2 [7; 11] | 9,2 [7; 11] | 0,0 [0; 0] |
| 2 | Ngắt lan truyền | 11,2 [8; 12] | 11,2 [8; 12] | 7,2 [6; 8] | 7,2 [6; 8] | 0,0 [0; 0] |
| 2 | ReadGuard | 3,0 [3; 3] | 6,6 [5; 7] | 6,2 [5; 7] | 6,2 [5; 7] | 0,0 [0; 0] |
| 4 | Cảnh báo | 0,0 [0; 0] | 0,0 [0; 0] | 0,0 [0; 0] | 0,0 [0; 0] | 0,0 [0; 0] |
| 4 | Loại bỏ bản ghi lỗi | 0,0 [0; 0] | 89,6 [64; 96] | 24,0 [21; 27] | 24,0 [21; 27] | 0,0 [0; 0] |
| 4 | Ngắt lan truyền | 22,4 [16; 24] | 22,4 [16; 24] | 14,8 [12; 16] | 14,8 [12; 16] | 0,0 [0; 0] |
| 4 | ReadGuard | 7,0 [7; 7] | 14,2 [11; 15] | 13,8 [11; 15] | 13,8 [11; 15] | 0,0 [0; 0] |
| không bao giờ | Cảnh báo | 0,0 [0; 0] | 0,0 [0; 0] | 0,0 [0; 0] | 0,0 [0; 0] | 0,0 [0; 0] |
| không bao giờ | Loại bỏ bản ghi lỗi | 0,0 [0; 0] | 201,6 [128; 224] | 72,8 [64; 78] | 72,8 [64; 78] | 0,0 [0; 0] |
| không bao giờ | Ngắt lan truyền | 72,4 [54; 78] | 72,4 [54; 78] | 47,4 [38; 52] | 47,4 [38; 52] | 0,0 [0; 0] |
| không bao giờ | ReadGuard | 21,0 [21; 21] | 46,2 [37; 49] | 45,8 [37; 48] | 45,8 [37; 48] | 0,0 [0; 0] |

- ReadGuard can thiệp ít hơn Ngắt lan truyền và Loại bỏ bản ghi lỗi ở mọi mức thời gian xác nhận, nhưng **vẫn can
  thiệp nhầm**: nếu không ai xác nhận, trung bình 45,8 cặp (trên 280) hiện số lệch quá ε.
- Về tỷ lệ che thay đổi hợp lệ, ReadGuard chỉ hơn Ngắt lan truyền ít (45,8 so với 47,4 cặp khi không ai xác nhận).
  Khác biệt lớn nằm ở số cặp bị giữ số cũ (21,0 so với 72,4).
- Mức 0 và 1 trùng nhau theo thiết kế: thao tác của người vận hành chỉ có hiệu lực từ lô kế tiếp.
- Nhãn của Loại bỏ bản ghi lỗi ở E9 theo đề bài (có nhãn).

### E10. Nhất quán (P2)

| Dạng lỗi | Phương pháp | Doanh thu đơn mới | Trả hàng gần đây | Chiết khấu đơn mới |
|---|---|---|---|---|
| Giá trị mới | Cảnh báo | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] |
| Giá trị mới | Loại bỏ bản ghi lỗi | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] |
| Giá trị mới | Ngắt lan truyền | 0,0% [0,0%; 0,0%] | 45,3% [41,7%; 48,9%] | 0,0% [0,0%; 0,0%] |
| Giá trị mới | ReadGuard | 0,0% [0,0%; 0,0%] | 36,8% [32,8%; 41,0%] | 0,0% [0,0%; 0,0%] |
| Giá trị mới | Oracle chọn chế độ | 0,0% [0,0%; 0,0%] | 39,6% [35,4%; 43,8%] | 0,0% [0,0%; 0,0%] |
| Thay đổi đơn vị | Cảnh báo | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] |
| Thay đổi đơn vị | Loại bỏ bản ghi lỗi | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] |
| Thay đổi đơn vị | Ngắt lan truyền | 45,3% [41,7%; 48,9%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] |
| Thay đổi đơn vị | ReadGuard | 45,3% [41,7%; 48,9%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] |
| Thay đổi đơn vị | Oracle chọn chế độ | 45,3% [41,7%; 48,9%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] |
| Gia tăng NULL | Cảnh báo | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 45,3% [41,7%; 48,9%] |
| Gia tăng NULL | Loại bỏ bản ghi lỗi | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] |
| Gia tăng NULL | Ngắt lan truyền | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 45,3% [41,7%; 48,9%] |
| Gia tăng NULL | ReadGuard | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 45,3% [41,7%; 48,9%] |
| Gia tăng NULL | Oracle chọn chế độ | 0,0% [0,0%; 0,0%] | 0,0% [0,0%; 0,0%] | 45,3% [41,7%; 48,9%] |

Cơ chế, kiểm trên dữ liệu:

| Dạng lỗi | Phương pháp | Cụm | Ràng buộc | Chế độ của các báo cáo | Số lần |
|---|---|---|---|---|---|
| Giá trị mới | ReadGuard | returns | ratio | recent_return_rate=clean; recent_returned_lines=clean; shipped_since_1995=full | 131 |
| Thay đổi đơn vị | ReadGuard | sales | ratio | recent_avg_price=clean; recent_gross=clean; recent_lines=full | 160 |
| Gia tăng NULL | Cảnh báo | pricing | diff | recent_net_revenue=warn; recent_gross=full; recent_discount_amount=warn | 160 |
| Gia tăng NULL | ReadGuard | pricing | diff | recent_net_revenue=pin; recent_gross=full; recent_discount_amount=pin | 160 |
| Gia tăng NULL | ReadGuard | pricing | ratio | recent_avg_discount_zero=pin; recent_sum_discount_zero=pin; recent_lines=full | 160 |

Mọi vi phạm của ReadGuard cùng một dạng: một báo cáo **không đọc cột lỗi** ở FULL (gồm cả dòng nghi lỗi), đặt cạnh
báo cáo liên quan ở CLEAN hoặc PIN. Quyết định theo từng báo cáo vì thế phá ràng buộc đối chiếu. Loại bỏ bản ghi lỗi
đạt 0% vì mọi báo cáo đọc cùng một bảng. Ở NULL, cả Cảnh báo cũng vi phạm: dòng có chiết khấu NULL bị loại khỏi tổng
doanh thu ròng nhưng vẫn nằm trong tổng gộp.

## 5. Bất thường, giới hạn và lỗi

### 5.1. Bất thường đã kiểm

| Hiện tượng | Kết quả kiểm |
|---|---|
| Hiệu sai số RG − NLT ở NULL hiện 0,00% | Làm tròn (bảng ở E1) |
| Bộ luật, GX trùng oracle tới từng ô | Đúng: 30/30 seed trùng mọi cột; lỗi chèn quá dễ |
| E6 đổi đơn vị không đổi theo q | **Lỗi thiết kế**, mục 5.2 |
| Độ cũ nhảy bậc khi recall < 1 | Đúng theo thiết kế: phần dư khóa CLEAN |
| 45,3%; 15,1%; 1,53 lặp lại | Cấu trúc (mục 2) |
| Độ phủ khoảng 64% ở NULL, nhưng vi phạm PASS 0% | Báo cáo lọc theo khoảng làm phép thử mù (E3); độ lệch thật vẫn dưới 1% |

### 5.2. Giới hạn của thiết kế thí nghiệm

1. **Không đạt yêu cầu "≥ 10 báo cáo mỗi nhóm".** Đề bài đòi nhóm (a), (b), (c) mỗi nhóm có ít nhất 10 báo cáo. Nhãn
   tính tự động cho nhóm (b) trung bình 2,1–6,0 báo cáo, nhóm (c) 5,6–6,0 ở giá trị mới và NULL (chỉ đổi đơn vị đạt
   13,9). Mỗi cột lỗi chỉ được một phần trong 44 báo cáo đọc. Bộ báo cáo **không được sửa sau khi xem kết quả**.
   Số của nhóm (b), nhất là can thiệp nhầm, dựa trên rất ít báo cáo.
2. **H16 không kiểm được ở đổi đơn vị.** Thay đổi hợp lệ đi kèm nằm ở `l_linestatus`, nhưng không báo cáo nào đọc cả
   đơn giá lẫn cột này:

| Dạng lỗi | Cột lỗi | Báo cáo đọc cả cột lỗi và l_linestatus | Tên |
|---|---|---|---|
| Thay đổi đơn vị | l_extendedprice | 0 | — |
| Giá trị mới | l_returnflag | 2 | recent_return_rate, recent_returned_lines |

   Vì vậy q không thể tác động tới E6 ở đổi đơn vị. Bằng chứng thay thế, thấy sau khi chạy: ở giá trị mới, q > 0 làm
   hoàn tác theo ô **sai nhiều hơn** theo sự kiện, ngược hướng H16. Bằng chứng này chỉ dựa trên một báo cáo.
3. Lỗi chèn quá tách bạch, nên E5 không so được các bộ phát hiện.
4. Tỷ lệ dòng lỗi tối đa 0,69% bảng, nên điều kiện lan rộng chưa được thử.
5. Dữ liệu sinh từ TPC-H, 44 báo cáo và 3 cụm ràng buộc do tác giả viết. Tỷ lệ gộp phụ thuộc cách pha ba nhóm.
6. E4: 3 seed, một máy, bộ nhớ đỉnh gồm cả bộ sinh dữ liệu.

### 5.3. Lỗi đã sửa

| Lỗi | Ảnh hưởng |
|---|---|
| Đường dẫn cache tương đối tạo thư mục `experiments/bench/` che gói `bench`, làm tiến trình con treo | Phát hiện khi chạy thử; chưa có số liệu nào bị ảnh hưởng |
| E4: bản sao báo cáo thêm điều kiện lọc cột `lineitem` vào truy vấn chỉ đọc `orders` | Sửa trước khi chạy E4 profile full |
| `pandas.read_csv` đọc chuỗi "null" thành NaN khi dựng bảng | Sửa trong `tables.py` |
| Hình E3 chồng chữ | Chỉ trình bày |
| **`run_all.py` thiếu bước `tlc` trong danh sách mặc định**, nên lần chạy full đầu bỏ qua E9 mà không báo lỗi | Phát hiện khi kiểm đầu ra; đã chạy riêng `--only tlc,tables,figures`. Mô phỏng và E4 không đổi |

Không tìm thấy lỗi tính trong bảng cũ (mục 2).

## 6. Thay đổi so với kế hoạch

1. **Bỏ E7** (P1, lưới D × W, hai `fix_mode`) để giảm thời gian chạy: 1 560 trong 3 120 lần
   mô phỏng. Quyết định khi E7 chưa chạy lần nào và chưa xem bảng kết quả nào của profile full. H18 không được kiểm.
   Không có số liệu cho `fix_mode = new_only` và cho D < W.
2. **E9 chỉ làm phần dữ liệu thật.** Bỏ biến thể bán tổng hợp: cấu hình TLC không có luật đổi đơn vị (không có cặp số
   lượng × đơn giá), thêm luật mới nghĩa là chỉnh trên dữ liệu thật. Mức xác nhận sau 0 và 1 lô trùng nhau.
3. Mã E9 (`rgx/tlc.py`) viết sau commit `308ea61`. Cùng lúc, việc ghi file kết quả được thêm `fsync` trước khi đổi
   tên, để chạy tiếp được sau khi tắt máy. Hai thay đổi này không đổi cách mô phỏng hay cách tính.
4. Lần chạy bị ngắt (đổi phạm vi vì bỏ E7, và một lần khởi động lại máy). Chạy tiếp bằng cách bỏ qua các lần đã ghi
   đủ file; mỗi lần chạy tất định theo seed.
5. **Thêm phân tích sau khi xem kết quả** (`phan_tich_bo_sung.py`, `su_kien_moi_lo.py`, các bảng `bo_sung_*`). Chúng chỉ giải thích, không
   đổi độ đo, ngưỡng hay kết luận nào.
6. Không đổi tham số nào sau khi xem kết quả.

Tiên quyết của lỗi NULL (seed 1000–1002): 6/12 báo cáo đọc `l_discount` lệch quá 1% dưới Cảnh báo ở cả ba seed (đạt
ngưỡng 1/3, giữ p = 30%).
