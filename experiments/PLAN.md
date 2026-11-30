# Kế hoạch thực nghiệm ReadGuard (bản 2)

Lập ngày 2026-11-30, commit **trước** khi chạy thí nghiệm chính. Không sửa file này sau commit; mọi thay đổi ghi ở
mục "Thay đổi so với kế hoạch" của `REPORT.md`.

Những gì đã chạy trước khi khóa kế hoạch: (1) tái tạo bảng kết quả cũ (`step0.py`); (2) chạy thử ở SF 0,01 và một
lượt SF 0,1 với **seed 1000** (ngoài dải seed 0–29 của thí nghiệm chính) để đo thời gian và kiểm tra tiên quyết của lỗi
NULL. Ở lượt (2) đã thấy nhãn tự động và độ lệch dưới baseline Cảnh báo của một seed; chưa chạy hay xem kết quả của
ReadGuard so với baseline.

## 1. Câu hỏi nghiên cứu

- **CH1.** Ở τ = ε = 1%, ReadGuard so với ba baseline (Cảnh báo, Loại bỏ bản ghi lỗi, Ngắt lan truyền theo lineage)
  khác nhau thế nào về kịp thời, đúng, can thiệp nhầm, nhất quán? Cách ReadGuard chọn chế độ còn cách cận trên
  "Oracle chọn chế độ" bao xa? (E1, E10)
- **CH2.** Mỗi thành phần (CLEAN, phép thử độ nhạy, lọc lineage) đóng góp gì? (E2)
- **CH3.** τ đổi độ cũ lấy sai số thế nào? PASS và khoảng [min; max] đáng tin tới đâu? (E3)
- **CH4.** Chi phí thời gian, bộ nhớ, lưu trữ theo kích thước dữ liệu và số báo cáo? (E4)
- **CH5.** Kết quả đổi thế nào theo chất lượng bộ phát hiện (E5), cách dựng khung nhìn sạch (E6), thời gian lỗi và
  thời gian chờ sửa (E7), tỷ lệ lỗi (E8)?
- **CH6.** (nếu còn thời gian) Trên dữ liệu thật NYC TLC thì sao? (E9)

## 2. Thiết lập chung

- DuckDB trong tiến trình, TPC-H SF 0,1 (trừ E4), bảng `lineitem` (giám sát) và `orders`, nhật ký CDC theo lô của
  `bench/gen`; thay đổi duy nhất ở cách chèn lỗi (`rgx/gen.py`). Đáp án = cùng luồng thao tác, không chèn lỗi.
- **Seed 0–29** cho mọi cấu hình (trừ E4). Seed rút S ∈ {5..15}; khi D = W không cố định, rút cân bằng từ {3, 5, 8}
  (đúng 10 seed mỗi giá trị). Mọi lựa chọn ngẫu nhiên qua `numpy.random.Generator(PCG64)` có seed. Mọi phương pháp
  dựng trên cùng một lần mô phỏng, nên so sánh theo cặp.
- D = số lô có lỗi; W = số lô từ lúc lỗi bắt đầu tới lúc nguồn sửa (W ≥ D). `fix_mode`: `backfill` (ở lô S + W nguồn
  phát sự kiện sửa mọi dòng đang sai) hoặc `new_only` (chỉ dữ liệu mới đúng, dòng cũ giữ giá trị sai).
- **Cửa sổ đánh giá:** lô S tới S + W + 5.
- **Lỗi:** giá trị mới ('X' thay 'R'; biến thể 'X' thay một mã trong {A, N, R}); đổi đơn vị `l_extendedprice` × k;
  gia tăng NULL (nguồn ghi NULL thay cho `l_discount`, ở dòng mới và sự kiện sửa). p = xác suất một thao tác đủ điều
  kiện bị ghi lỗi; q = tỉ lệ sự kiện cập nhật gây lỗi có kèm thay đổi hợp lệ (`l_linestatus` = 'F'; với NULL là giữ
  thay đổi nghiệp vụ của thao tác). Mặc định k = 1000, p = 0,3, q = 0,5, D = W.
- **Tiên quyết của lỗi NULL** (chạy trước, seed 1000–1002): trong các báo cáo đọc `l_discount` theo lineage, ít nhất
  1/3 có δ > ε ở ít nhất một lô dưới baseline Cảnh báo, ở mọi seed kiểm tra. Không đạt thì tăng p và ghi lý do.
- **Báo cáo:** 44 báo cáo (`make_reports.py`), 3 cụm dashboard có ràng buộc đối chiếu (`clusters.yaml`). Nhãn tính tự
  động theo từng (cấu hình, seed): (a) lineage không chứa cột lỗi; (b) δ(số trên dữ liệu lỗi, đáp án) ≤ ε ở mọi lô
  của cửa sổ; (c) còn lại.
- **Phương pháp:** `warn` (Cảnh báo); `drop` (Loại bỏ bản ghi lỗi: khi có sự cố mở, mọi báo cáo đọc bảng giám sát
  thấy bảng đã loại dòng nghi lỗi, có nhãn); `wap` (Ngắt lan truyền theo lineage: báo cáo đọc cột lỗi giữ số lần
  trước, có nhãn); ReadGuard τ ∈ {0; 0,5%; 1%; 2%; 5%}; ablation noCLEAN (mọi `clean` thành `pin`), noPASS (bỏ phép
  thử: `clean` nếu đủ điều kiện, không thì `pin`), noFULL (mọi báo cáo đi qua phép thử); biến thể CLEAN: hoàn tác theo
  sự kiện (mặc định), loại dòng, hoàn tác theo ô (mới: ô nghi lỗi lấy giá trị sạch trước đó; dòng mới không có giá
  trị trước đó thì ô trống, dòng vẫn giữ); `oracle_pick` (cận trên: ở mỗi cặp bị ảnh hưởng chọn trong {số hiện tại,
  CLEAN theo sự kiện, PIN} số gần đáp án nhất).
- **Bộ phát hiện:** oracle (mặc định); oracle nhiễu (recall, precision theo sự kiện); bộ theo luật; Great
  Expectations. Mức chắc chắn của oracle giữ như mã hiện có: giá trị mới `exact`; đổi đơn vị `high` khi k ≥ 10,
  `low` khi k < 10 (nên ở k = 2 ReadGuard không bao giờ chọn CLEAN); NULL `approx` (không bao giờ CLEAN).

## 3. Độ đo

Trên mọi cặp (báo cáo, lô) trong cửa sổ; ε = 1%. δ(x, y) ∈ [0, 1] như khóa luận (`cg/gate/deviation.py`).

1. **Kịp thời:** độ cũ trung bình = TB (lô hiện tại − lô của số đang hiện); tỷ lệ cặp bị giữ số cũ (`pin`, `hold`).
2. **Đúng:** TB và phân vị 95 của δ(hiện, đáp án) (kèm bản không cắt ở 1, báo cáo trung vị và p95 vì k = 1000 cho
   sai số hàng trăm lần); tỷ lệ cặp δ > ε; tỷ lệ cặp δ > ε mà không có nhãn; tỷ lệ vi phạm PASS = số cặp PASS có δ > τ
   / số cặp PASS (không có cặp PASS: "không áp dụng"); độ phủ khoảng = tỷ lệ cặp có khoảng mà đáp án nằm trong
   [min; max] (tách PASS, và PASS + CLEAN; top-k không có khoảng).
3. **Can thiệp nhầm:** trong các cặp có δ(số trên dữ liệu hiện tại, đáp án) ≤ ε, tỷ lệ cặp bị can thiệp (`clean`,
   `pin`, `hold`, `drop`), toàn bộ và theo nhóm (a), (b), (c).
4. **Nhất quán:** tỷ lệ (cụm, lô) có ít nhất một ràng buộc đối chiếu lệch quá ε trên số đang hiển thị.
5. **Chi phí:** thời gian bước 1 và bước 2 mỗi lô (trung vị, p95); thời gian bước 2 chia cho thời gian chạy báo cáo
   gốc; bộ nhớ đỉnh (RSS) của tiến trình; dung lượng parquet của các bảng trạng thái thêm (`lastclean`, `replay`,
   `suspect_events`) so với bảng hiện tại. Khung nhìn sạch là view, không chiếm chỗ.
   Cột `proc_s` trong bảng cặp là ước lượng (thời gian các truy vấn phương pháp cần + quyết định); số chi phí chính
   lấy từ E4, đo trên đúng đường chạy của sản phẩm.

**Thống kê:** mỗi độ đo tính theo seed rồi lấy trung bình ± KTC 95% (bootstrap phân vị, 10 000 lần trên seed). So sánh
hai phương pháp bằng hiệu theo cặp seed, kiểm định Wilcoxon dấu hạng hai phía (phân phối chính xác, bỏ hiệu bằng 0),
hiệu chỉnh Holm trên **toàn bộ** phép so sánh xác nhận của mục 5.

## 4. Thí nghiệm

| TN | Ưu tiên | Cấu hình (× 30 seed) |
|---|---|---|
| E1 | P0 | giá trị mới, đổi đơn vị, NULL; k = 1000, p = 0,3, q = 0,5, D = W ∈ {3, 5, 8}; thêm biến thể mã ngẫu nhiên (bảng riêng) |
| E2 | P0 | dùng lại E1 |
| E3 | P0 | dùng lại E1, τ ∈ {0; 0,5%; 1%; 2%; 5%} |
| E4 | P0 | SF ∈ {0,1; 0,5; 1} × số báo cáo ∈ {10, 40, 100}; đổi đơn vị; 3 seed; chạy tuần tự, mỗi cấu hình một tiến trình |
| E5 | P1 | đổi đơn vị và giá trị mới; recall ∈ {1; 0,9; 0,75; 0,5} × precision ∈ {1; 0,9; 0,75}; thêm bộ luật và Great Expectations |
| E6 | P1 | đổi đơn vị k ∈ {2, 10, 1000} × q ∈ {0; 0,5; 1}; thêm k = 100 (q = 0,5), giá trị mới và NULL với q ∈ {0; 1} |
| E7 | P1 | đổi đơn vị và giá trị mới; D ∈ {1, 3, 5, 8} × W ∈ {3, 5, 8, 12}, W ≥ D; hai `fix_mode` |
| E8 | P1 | p ∈ {1%, 5%, 30%, 60%} × ba dạng lỗi |
| E10 | P2 | nhất quán, từ E1 |
| E9 | P2 | TLC: nếu còn thời gian |

E4 dùng 3 seed thay vì 30 vì đo chi phí, không đo biến thiên theo kịch bản. 10 báo cáo: lấy cách đều theo tên trong
44 báo cáo; 100 báo cáo: 44 báo cáo gốc cộng bản sao đổi hằng số lọc.

## 5. Giả thuyết (có hướng) và quy tắc kết luận

Phép so sánh xác nhận, tính riêng cho từng dạng lỗi của E1 (giá trị mới, đổi đơn vị, NULL). "RG" = ReadGuard τ = 1%.

| Mã | Giả thuyết |
|---|---|
| H1 | Độ cũ: RG thấp hơn `wap` |
| H2 | Tỷ lệ cặp sai > ε: RG thấp hơn `wap` |
| H3 | Tỷ lệ cặp sai > ε không nhãn: RG không cao hơn `wap` quá 0,5 điểm phần trăm (không kém hơn) |
| H4 | Sai số trung bình: RG thấp hơn `warn` |
| H5 | Tỷ lệ can thiệp nhầm: RG thấp hơn `drop` |
| H6 | Tỷ lệ can thiệp nhầm: RG thấp hơn `wap` |
| H7 | Vi phạm nhất quán: RG thấp hơn `wap` |
| H8 | Độ cũ: noCLEAN cao hơn RG |
| H9 | Tỷ lệ can thiệp nhầm: noPASS cao hơn RG |
| H10 | Tỷ lệ can thiệp nhầm: noFULL cao hơn RG |

- **Hướng "thấp hơn/cao hơn" được xác nhận** khi KTC 95% của hiệu theo cặp nằm hẳn về phía giả thuyết **và** p
  Wilcoxon sau Holm < 0,05. **Bác bỏ** khi KTC nằm hẳn về phía ngược và p sau Holm < 0,05. Còn lại: **không kết luận
  được** (gồm trường hợp hiệu bằng 0 ở mọi seed: ghi "bằng nhau ở mọi seed").
- **H3 (không kém hơn):** xác nhận khi cận trên KTC 95% của (RG − `wap`) ≤ 0,5 điểm phần trăm; bác bỏ khi cận dưới
  > 0,5 điểm; còn lại không kết luận được. Không đưa vào Holm.

Giả thuyết mô tả (kết luận theo số trung bình, không kiểm định):

| Mã | Giả thuyết | Đúng khi |
|---|---|---|
| H11 | Khi τ tăng, độ cũ của RG không tăng và sai số trung bình không giảm (E3) | đơn điệu qua 5 mức τ ở cả ba dạng lỗi |
| H12 | Ở τ = 1%, tỷ lệ vi phạm PASS ≤ 5% (E3) | gộp mọi cặp PASS của mỗi dạng lỗi |
| H13 | Độ phủ khoảng ở PASS ≥ 95% (E3) | gộp, τ = 1% |
| H14 | Thời gian bước 2 tăng không nhanh hơn tuyến tính theo số báo cáo (E4) | trung vị ở 100 báo cáo ≤ 12 lần ở 10 báo cáo, cùng SF |
| H15 | RG có sai số thấp hơn `wap` khi recall = 1, và cao hơn khi recall = 0,5 (E5, precision = 1) | dấu của hiệu trung bình ở cả hai dạng lỗi |
| H16 | Khi q > 0, hoàn tác theo ô sai ít hơn hoàn tác theo sự kiện; q = 0 thì hai cách như nhau trên sự kiện cập nhật (E6) | hiệu δ trung bình trên cặp bị ảnh hưởng, đổi đơn vị k = 1000. Dòng mới vẫn khác nhau giữa hai cách, nên "như nhau ở q = 0" có thể không đúng |
| H17 | Ở k = 2, tồn tại cặp bị ảnh hưởng mà CLEAN sai hơn số hiện tại (E6) | đếm được ít nhất một cặp, báo cáo tỷ lệ |
| H18 | Chênh lệch độ cũ `wap` − RG tăng theo W (E7, `backfill`, đổi đơn vị) | tăng qua W ở mỗi D cố định |
| H19 | Điều kiện "lan rộng" (> 50% bảng) **không** kích hoạt ở p nào, kể cả 60% (E8) | dự đoán từ đọc mã: cờ lan rộng tính trên số dòng của cả bảng, còn mỗi lô chỉ đổi khoảng 0,2% bảng |

## 6. Mối đe dọa đã biết trước khi chạy

- Dữ liệu sinh từ TPC-H; mỗi lô đổi rất ít so với bảng, nên báo cáo toàn bảng gần như không lệch với lỗi chỉ ở dữ liệu
  mới (trừ đổi đơn vị với k lớn). Bộ báo cáo cố ý có nhiều báo cáo trên đơn mới (`o_orderdate` > 1998-08-02).
- 44 báo cáo do tác giả viết. Tỷ lệ gộp phụ thuộc tỷ lệ pha giữa ba nhóm, nên luôn báo cáo thêm theo nhóm.
- Oracle là điều kiện phát hiện tốt nhất; E5 cho thấy phần còn lại.
- `oracle_pick` là cận trên chỉ trong ba số {hiện tại, CLEAN, PIN}, từng cặp độc lập, không xét nhất quán.
- Mã đo là HEAD cộng thay đổi chưa commit của "pin theo chuỗi sự cố" (`code_state.patch`).
