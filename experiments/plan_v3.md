# Kế hoạch thực nghiệm bổ sung v3 cho ReadGuard

Lập ngày 2026-11-30, commit **trước** khi chạy bất kỳ cấu hình v3 nào. Không sửa file này sau commit; mọi thay đổi
ghi ở mục "Thay đổi so với kế hoạch" của `REPORT_v3.md`.

Ba cải tiến A, B, C được đề xuất **sau khi đã xem kết quả v2** (kế hoạch v2: `03c004f`; mã v2: `308ea61`; kết quả:
`a55ace9`). Vì vậy v3 dùng seed mới.

**Đã làm trước khi khóa kế hoạch:** đọc mã v2; kiểm lại một ô của bảng nhất quán v2 trên dữ liệu đã lưu; xem dữ liệu
TLC **sạch** (giá trị mới xuất hiện sau lô 0 ở bốn cột mã; ở **lô 0**, tỷ lệ dòng sạch mà luật đổi đơn vị trên cước
mỗi dặm báo nhầm với `ratio` ∈ {5, 10, 20, 30, 50} và tỷ lệ bắt được nếu nhân 100). Chưa chạy cấu hình v3 nào.

## 0. Quy tắc

- Không sửa, không ghi đè `REPORT.md`, `figures/`, `results/`, `rgx/`, `reports/`. Đầu ra mới: `results_v3/`,
  `figures_v3/`, `REPORT_v3.md`. Mã mới: `rgx3/` và `run_v3.py`.
- Ba cải tiến là **nguyên mẫu ở tầng thực nghiệm** (`rgx3/`), không sửa sản phẩm `cg/`. Mỗi cải tiến một cờ, mặc
  định tắt.
- Mã đo = HEAD cộng thay đổi chưa commit "pin theo chuỗi sự cố" trong `cg/` (giống v2, `code_state.patch`; đã kiểm:
  phần logic không đổi từ lúc chạy v2).
- Định nghĩa độ đo giữ nguyên v2 (`rgx/metrics.py`): Độ cũ (lô), Sai số trung bình, Can thiệp nhầm, Sai không nhãn;
  ε = 1%, τ = 1%; trung bình theo seed ± KTC 95% bootstrap 10 000 lần; so sánh theo cặp seed bằng Wilcoxon chính xác
  hai phía; Holm trên họ phép so sánh ở mục 3.
- **Seed 31–60** (30 seed) cho mọi cấu hình. v2 dùng seed **0–29** (không phải 1–30 như đề bài viết); hai dải không
  trùng. `draw()` giữ nguyên, nên ở dải 31–60 ba giá trị D ∈ {3, 5, 8} không chia đúng đều 10/10/10.
- Kết quả xấu báo đầy đủ. Không bỏ cấu hình nào sau khi đã thấy kết quả.

**Kiểm tra hồi quy (chạy đầu tiên):** mã v3 tắt hết cờ, seed 1, 2, 3, cấu hình chính (giá trị mới, đổi đơn vị, NULL,
và mã ngẫu nhiên) phải cho đúng `pairs.parquet` và `variants.parquet` đã lưu của v2, mọi cột trừ cột thời gian
(`proc_s`). Không khớp thì **dừng và báo**.

## 1. Cải tiến, và cách hiểu những chỗ đề bài chưa rõ

### A. Đánh dấu bổ sung từ phần dư (`residual_reflag`)

- Áp cho giá trị mới và đổi đơn vị. NULL luôn `approx` (không bao giờ CLEAN) và không có phần dư theo dòng, nên không
  áp.
- Thời điểm: trong Bước 1, **sau** khi áp lô và **trước** khi xét đóng sự cố; chỉ cho sự cố đang mở. Lặp tối đa 3 vòng
  hoặc đến khi `v_revert_event` không còn dòng vi phạm.
- Với mỗi dòng còn vi phạm, xét chuỗi sự kiện cuối cùng của khóa mà cột lỗi mang đúng giá trị đó. Đánh dấu sự kiện
  **đầu chuỗi** (sự kiện ghi giá trị). Nếu sự kiện đó đã được đánh dấu, thì khung nhìn sạch lấy giá trị sai từ các sự
  kiện mang theo chưa bị đánh dấu phía sau, nên đánh dấu **các sự kiện chưa đánh dấu trong chuỗi**.
- Sự kiện đánh dấu bổ sung được đối xử như mọi sự kiện nghi lỗi (cờ ở bảng hiện tại, `lastclean`, bảng phát lại được
  tính lại cho khóa đó), và được ghi thêm vào bảng `reflag_events` (nguồn = reflag).

**Hai mô hình bỏ sót**, mức phát hiện 100/90/75/50%, precision 1:

- **M1** (như v2): bộ phát hiện bỏ ngẫu nhiên cờ của x% sự kiện lỗi; luật vẫn thấy chúng.
- **M2:** mỗi lỗi mới chèn, với xác suất x%, mang giá trị sai mà luật không thấy: giá trị mới ghi 'A' thay 'R'; đổi
  đơn vị ×2 (ngưỡng của luật là 5). Bộ phát hiện đánh dấu mọi sự kiện lỗi **trừ** sự kiện mang giá trị luật không
  thấy. Việc chọn lỗi dùng Generator riêng, nên thao tác và vị trí lỗi giống hệt M1. Mức 100% của M2 trùng M1.
- **Dự đoán trước khi chạy, từ cách dựng:** (i) dưới M1, A gần như chắc thắng vì luật thấy đúng những gì bộ phát hiện
  bị xóa; kết quả này chỉ nói về bộ phát hiện trễ hoặc lỗi đường ống. (ii) Dưới M2, các dòng bị sót không vi phạm luật,
  nên A gần như chắc không đánh dấu gì và v2+A **trùng** v2. (iii) Sai không nhãn của ReadGuard dưới M2 gần như bằng 0
  theo định nghĩa, vì số CLEAN có nhãn. Vì thế báo thêm hai số **mô tả** (không đổi định nghĩa cũ): tỷ lệ cặp CLEAN có
  δ > ε trên mọi cặp ("sai dưới nhãn CLEAN"), và tỷ lệ cặp δ > ε.

### B. Lùi theo độ lệch (`fallback_by_dr`)

Ở đúng chỗ v2 trả PIN, nếu không sự cố nào trong H_r có T = ∅ (tức lý do của quyết định không phải
`no_alternative_hypothesis`) và d_r ≤ θ_r = λ · max(τ_r, 1%), thì trả WARN_AUTO: số hiện tại, khoảng [min; max],
nhãn "lỗi ước lượng nhỏ, chưa gỡ được". τ_r = 1% như v2. λ = 3 là mặc định; độ nhạy λ ∈ {1, 3, 10}. WARN_AUTO có
nhãn, độ cũ 0, **không** tính là can thiệp (theo đúng tập can thiệp của v2: clean, pin, hold, drop). Đếm số cặp
WARN_AUTO có δ thật > θ_r. B chỉ đổi quyết định, nên tính trên cùng lần mô phỏng với v2.

### C. Nhóm báo cáo (`report_groups`)

- **Đề bài không làm được đúng chữ:** ba cụm đối chiếu của v2 **chồng nhau** (`recent_gross` và `recent_lines` thuộc
  cả cụm doanh thu lẫn cụm chiết khấu), mà mỗi hợp đồng chỉ có một trường `group` và mỗi báo cáo chỉ hiện một phiên
  bản. Cách xử lý: gộp theo thành phần liên thông, còn **hai nhóm**: `doanh_thu_chiet_khau` (doanh thu đơn mới ∪
  chiết khấu đơn mới) và `tra_hang`. Số vi phạm vẫn báo theo **ba cụm** như v2.
- Trường `group` nằm trong bản sao hợp đồng ở `reports_v3/` (SQL giữ nguyên; `reports/` của v2 không đổi).
- Luật: có thành viên PIN thì cả nhóm hiện dữ liệu đầy đủ ở lô `min` các lô an toàn của thành viên PIN; nếu không, có
  thành viên CLEAN thì cả nhóm tính trên khung nhìn sạch (hoàn tác theo sự kiện); nếu không, cả nhóm dùng dữ liệu hiện
  tại. Thành viên bị đổi phiên bản nhận chế độ của nhóm (`pin`/`clean`, tính vào can thiệp), nhãn thêm "đồng bộ theo
  nhóm". C áp lên quyết định **v2** (không kèm B).
- **Rủi ro biết trước (từ bảng E10 của v2):** với lỗi NULL, ràng buộc `doanh thu ròng = tổng giá − tiền chiết khấu`
  vỡ ngay trên **một** phiên bản dữ liệu có NULL (Cảnh báo vi phạm 45,3%). Nếu cả nhóm cùng ở dữ liệu hiện tại có
  NULL thì đồng bộ không sửa được, nên H-C có thể bị bác bỏ.

## 2. Thí nghiệm

Sáu cách ở D và E: Cảnh báo, Loại bỏ bản ghi lỗi, Ngắt lan truyền, ReadGuard v2, ReadGuard v2+B, ReadGuard v3 (A+B).
v3 cần một lần mô phỏng riêng với cờ A bật (dữ liệu giống hệt lần tắt cờ).

| TN | Cấu hình (× seed 31–60) | Số lần mô phỏng |
|---|---|---|
| A | {giá trị mới, đổi đơn vị k=1000} × (M1 ở 100/90/75/50% + M2 ở 90/75/50%) × cờ A {tắt, bật} | 840 |
| B | thêm NULL và đổi đơn vị k=2 (cờ A tắt); giá trị mới và k=1000 dùng lại A mức 100% | 60 |
| C | tính lại trên ba cấu hình chính (giá trị mới, k=1000, NULL) | 0 |
| D chính | oracle như v2, k ∈ {2, 5, 10, 100, 1000} × cờ A {tắt, bật} (phần chưa có ở A, B) | 210 |
| D phụ | **bộ luật** (`rules`) ở cùng năm k × cờ A {tắt, bật} | 300 |
| E | TLC, xem dưới | 1 200 |

D chính: oracle gán mức chắc chắn theo luật cố định (k ≥ 10: `high`; k < 10: `low`), nên "mức chắc chắn đạt được"
ở D chính là do quy ước. D phụ dùng bộ luật của sản phẩm để biết mức chắc chắn **thực sự** đạt được ở từng k. Ghi
mức chắc chắn của mọi sự cố đã mở, và tỷ lệ seed không mở được sự cố nào.

### E. Lỗi mô phỏng theo sự cố thật trên NYC TLC

- Dữ liệu: 5 mẫu con rời nhau, 35 lô tuần, 8 báo cáo của v2; chỉ có sự kiện chèn, cộng sự kiện sửa của nguồn.
  Đáp án = cùng báo cáo trên dữ liệu không chèn lỗi.
- Bộ phát hiện: **bộ luật của sản phẩm**. Cấu hình = cấu hình TLC của v2 (VendorID, payment_type: `new_value`;
  RatecodeID: `null_spike`) **cộng** `fare_amount: unit` (mẫu số `trip_distance`, nhóm `PULocationID`, `ratio` mặc
  định 5, không chỉnh). Một cấu hình duy nhất cho mọi dạng lỗi.
- **Biết trước:** với `ratio` 5, luật này báo nhầm khoảng 0,57% dòng sạch ở lô 0, nên nhiều khả năng sự cố đơn giá mở
  ngay trên dữ liệu sạch. VendorID có mã mới hợp lệ (6 ở lô 8, 7 ở lô 20); payment_type không có mã mới nào sau lô 0.
  Vì vậy chạy thêm **"Không chèn lỗi"** làm mốc để tách cái giá do báo nhầm.
- Dạng lỗi (mỗi dạng một cấu hình), áp cho dòng mới của các lô S … S+D−1:
  1. **Đổi đơn vị:** `fare_amount` × 100, xác suất 0,3 mỗi dòng (`total_amount` giữ nguyên).
  2. **Giá trị mặc định ngoài miền:** `payment_type` = −1, xác suất 0,3 mỗi dòng.
  3. **Giá trị mặc định trong miền:** `payment_type` = 0, cùng các dòng với (2).
  4. **Dùng lại mã cũ:** dòng thật là 1 (thẻ) bị ghi 4 (vốn là "tranh chấp"), xác suất 0,3 mỗi dòng đủ điều kiện.
- Chọn `payment_type` cho (2)–(4) vì đây là cột mã số **không** có thay đổi hợp lệ trong dữ liệu sạch, đã được giám
  sát, và 0 là giá trị có thật trong miền. Không dùng cột đo như `trip_distance` vì sản phẩm không có luật miền giá
  trị. Mỗi dạng lỗi chỉ chạm **một** trong 8 báo cáo (`gia_moi_dam` hoặc `ti_le_the`), nên báo cả trên 8 báo cáo lẫn
  trên riêng báo cáo bị chạm.
- **Biết trước:** sản phẩm không có luật phân phối, nên (3) và (4) nhiều khả năng **không bị phát hiện** và mọi cách
  giống nhau (số sai không nhãn). Không viết thêm bộ phát hiện mới.
- Nguồn sửa: ở lô S + D nguồn phát sự kiện sửa mọi dòng đã bị chèn lỗi (như `backfill` của TPC-H). S đều trong
  {10..25}, D cân bằng {3, 5, 8} theo seed; (S, D) chung cho 5 mẫu và mọi dạng lỗi. Chọn dòng bằng
  `Generator(PCG64([seed, mẫu, 5]))`. Cửa sổ đánh giá: S … min(35, S+D+5).
- **30 seed (31–60)** × 5 mẫu × 4 dạng lỗi × cờ A {tắt, bật} = 1 200 lần, cộng 5 lần "Không chèn lỗi" mỗi cờ. Đơn vị
  thống kê là seed (trung bình trên 5 mẫu).

## 3. Giả thuyết và quy tắc kết luận

| Mã | Giả thuyết | Cách xét |
|---|---|---|
| H-A1 | M1, mức 90% và 75%: độ cũ v2+A thấp hơn v2 | 4 phép (2 dạng lỗi × 2 mức), **trong họ Holm** |
| H-A2 | M2, mức 90/75/50%: v2+A không làm tăng Sai không nhãn | không kém hơn: cận trên KTC 95% của (v2+A − v2) ≤ **0,5 điểm %** (6 phép; ngoài Holm) |
| H-B1 | NULL và k = 2: sai số trung bình v2+B thấp hơn v2 | 2 phép, **trong họ Holm** |
| H-B2 | k = 1000 và giá trị mới: v2+B không làm tăng sai số trung bình | không kém hơn: cận trên KTC 95% của (v2+B − v2) ≤ **0,1 điểm %** (ngoài Holm) |
| H-C | Với nhóm báo cáo, vi phạm nhất quán bằng 0 | xác nhận khi bằng 0 ở mọi seed của cả ba cấu hình chính; độ cũ tăng thêm: mô tả |

Họ Holm: **6 phép** (4 của H-A1, 2 của H-B1). Xác nhận khi KTC 95% của hiệu theo cặp nằm hẳn về phía giả thuyết và p
sau Holm < 0,05; bác bỏ khi KTC nằm hẳn phía ngược và p sau Holm < 0,05; còn lại không kết luận được. Với phép không
kém hơn: bác bỏ khi cận dưới > biên; còn lại không kết luận được. D, E, độ nhạy λ: mô tả, có KTC 95%.

## 4. Thứ tự và thời gian ước lượng

Máy Ryzen 5 6600H, 15 GB RAM, 5 tiến trình song song. Ước lượng từ v2 (khoảng 12 lần mô phỏng TPC-H mỗi phút; TLC
khoảng 8 s mỗi lần trên một tiến trình). Lần chạy đã xong được bỏ qua khi chạy lại.

| Thứ tự | Phần | Ước lượng máy chạy |
|---|---|---|
| 1 | Kiểm tra hồi quy (12 lần) | 3 phút |
| 2 | A | 70–90 phút |
| 3 | B và độ nhạy λ | 6 phút |
| 4 | D chính và D phụ | 45 phút |
| 5 | C | 3 phút |
| 6 | E | 40–60 phút |
| 7 | Độ đo, bảng, hình | 15 phút |

Tổng khoảng 3–3,5 giờ. Không dự định cắt phần nào. Nếu phải cắt thì cắt E trước, rồi C, và ghi quyết định trước khi
chạy phần đó.

## 5. Đầu ra

`REPORT_v3.md`: hash của kế hoạch và mã; kết quả hồi quy; thay đổi so với kế hoạch; H-A1…H-C kèm p sau Holm; Bảng A
(tách M1, M2: độ cũ, sai số trung bình, Sai không nhãn, tỷ lệ CLEAN, số sự kiện đánh dấu bổ sung); Bảng B (ba dạng
lỗi và k = 2: bốn độ đo, số WARN_AUTO có sai số thật > θ_r; bảng độ nhạy λ); Bảng C (theo cụm và theo thành viên);
Bảng D và hình D (sai số trung bình và độ cũ theo k, trục x log); Bảng E (theo dạng lỗi, bốn độ đo cho sáu cách); 10
kết quả chính; thời gian chạy thực tế từng phần. Không viết đoạn văn cho khóa luận.
