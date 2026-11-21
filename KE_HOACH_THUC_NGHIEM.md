# Kế hoạch thực nghiệm ReadGuard

Lập 2026-11-18. **Đã duyệt và khóa ngày 2026-11-18**. Không đổi; thay đổi bắt buộc ghi ở mục 10. Thực nghiệm thử nghiệm cũ:
`archive/2026-11-18_pilot/`.

## 1. Thiết lập chung

- **Dữ liệu:** TPC-H SF 0,1, `lineitem`, luồng CDC theo lô của `bench/gen`. Đáp án = cùng luồng không chèn lỗi.
- **Lỗi:** `l_returnflag` = 'X' thay cho 'R' khi trả hàng; `l_extendedprice` × 1000 ở dòng mới và lần đổi giá;
  `l_discount` = NULL ở dòng mới. **Tỉ lệ dòng bị lỗi rate = 0,3 cho cả ba loại, ở mọi thí nghiệm**: mô phỏng một
  luồng xử lý bị lỗi trong khi phần còn lại vẫn đúng, tương tự ví dụ VNPay (~29% đơn mới). Không dùng rate = 1,0.
  Bộ sinh hiện có đã hỗ trợ `rate` cho cả ba loại (`bench/gen/inject.py`), không phải sửa mã.
- **Đánh số lô:** lô 0 là lô nạp ban đầu (sạch), sau đó lô 1 … N (`n_batches` = N).
- **Kịch bản theo seed:** `Generator(seed)` rút lô bắt đầu S ∈ {5..15}, số lô chờ sửa W ∈ {3, 5, 8}; lỗi chèn từ S
  tới F − 1, nguồn sửa ở F = S + W. N = 30: cửa sổ S..F + 5 kết thúc muộn nhất ở lô 15 + 8 + 5 = 28 ≤ 30. 20 seed.
  Bộ phát hiện oracle (trừ 3b).
- **Bốn cách xử lý** (khi báo cáo đọc cột của sự cố đang mở):

| Cách | Hành vi | Trong mã |
|---|---|---|
| Chỉ cảnh báo | hiện số hiện tại, kèm cảnh báo | `alert_only` |
| Circuit breaker | giữ số lần trước, có nhãn (như dbt build) | `cb_branch` |
| Loại khi ghi | bỏ dòng nghi lỗi khỏi bảng cho **mọi** báo cáo đọc bảng, không nhãn (như `expect_or_drop`) | thêm mới |
| ReadGuard | cổng `decide_core`, τ = 0, khung nhìn sạch hoàn tác theo sự kiện | `gate_revert_event` |

- **Nhãn báo cáo** (theo SQL, trước khi chạy; file `bench/nhan_bao_cao.yaml`, không đặt trong `bench/reports/` vì mọi
  `*.yaml` ở đó được nạp như báo cáo): (a) không đọc cột, (b) đọc nhưng không phụ thuộc giá trị dòng lỗi, (c) đọc và
  phụ thuộc. Báo cáo không ghi dưới đây là (a).

| Cột | (b) | (c) |
|---|---|---|
| `l_returnflag` | `nonreturned_lines` | `avg_qty_by_flag`, `q1`, `returned_qty`, `return_rate`, `rev_total` |
| `l_extendedprice` | — | `q1`, `q6`, `rev_by_priority`, `rev_by_shipmode`, `rev_total`, `top10_parts` |
| `l_discount` | — | `avg_discount`, `q1`, `q6`, `rev_total` |

## 2. Độ đo (ε = 1% cố định, không dùng τ)

Cửa sổ: lô S tới F + 5. Với cách s, báo cáo r, lô B: `hiện` = số đang hiển thị, `gốc` = số trên dữ liệu chưa xử lý,
`đáp án` = số trên luồng không lỗi, cùng lô B.

- **lệch(x, y):** một dòng: max qua cột số của |x − y| / max(|y|, 1e-12); nhiều dòng: ghép theo khóa, khóa chỉ ở một
  bên = 1, còn lại max qua mọi ô; top-k: 1 − |khóa chung| / k. Lưu cả giá trị không cắt; bảng dùng giá trị cắt ở 1.
- **Phạm vi:** độ cũ, sai số và hai độ đo số sai chỉ tính trên các báo cáo nhãn (b) và (c) của cột lỗi, không tính
  báo cáo (a). Can thiệp nhầm tính trên mọi báo cáo (để thấy "loại khi ghi" làm đổi cả báo cáo (a)).
- **Số sai hiển thị** = #{(r, B): lệch(hiện, đáp án) > ε}, bất kể có nhãn hay không.
- **Số sai không nhãn** = #{(r, B): lệch(hiện, đáp án) > ε, không có nhãn}.
- **Can thiệp nhầm** = #{(r, B): bị can thiệp, lệch(gốc, đáp án) ≤ ε}, báo cáo tách ba loại: **giữ số cũ** (giữ lần
  trước, pin), **khung nhìn sạch**, **bỏ dòng** (loại khi ghi), cộng một cột **tổng**.
- **Độ cũ** = trung bình B − (lô của dữ liệu đang hiện); clean, pass = 0. Kèm **tỉ lệ dòng bị bỏ/hoàn tác** = số dòng
  nghi lỗi / số dòng thay đổi (chèn hoặc cập nhật) kể từ lô S, cho loại khi ghi và khung nhìn sạch.
- **Sai số** = trung bình lệch(hiện, đáp án) trên các báo cáo nhãn (c) của cột lỗi (báo cáo (b) theo định nghĩa không
  lệch nên không đưa vào trung bình).
- Tập tính rỗng: **"không áp dụng"** kèm chú thích (không ghi 0, không ghi nan).
- Trung bình ± nửa KTC 95% (t, 19 bậc tự do); so sánh bằng hiệu theo cặp seed với ReadGuard.

## 3. Thí nghiệm 1: ReadGuard hoạt động thế nào?

Giả thuyết: báo cáo không liên quan chạy bình thường; báo cáo bị ảnh hưởng có số mới; sửa xong thì mọi báo cáo về bình
thường. Lỗi × 1000, seed 0, oracle. **Hình 1:** `rev_total` theo lô: đáp án, chỉ cảnh báo, circuit breaker, ReadGuard
(dải [min, max]). **Bảng 1:** 16 báo cáo × lô có sự cố → chế độ và lý do ngắn.

## 4. Thí nghiệm 2: ReadGuard có tốt hơn không?

Giả thuyết: so với circuit breaker, độ cũ thấp hơn, ít can thiệp nhầm hơn (tổng), số sai không nhãn không nhiều hơn. 4 cách × 3 loại
lỗi, oracle (điều kiện tốt nhất), τ = 0. **Bảng 2:** 4 cách × (độ cũ, can thiệp nhầm tách ba loại + tổng, số sai hiển thị, số sai không nhãn, sai số), nhóm
theo loại lỗi. Chú thích: *"So với 'loại
khi ghi', ReadGuard khác cùng lúc ở hai chỗ: phạm vi (từng báo cáo so với mọi báo cáo) và cách bỏ (hoàn tác theo sự
kiện so với bỏ dòng). Bảng này không tách được phần nào tạo ra khác biệt."* **Bảng 2b:** ReadGuard đầy đủ / bỏ phép
thử độ nhạy (`lin_clean`) / bỏ khung nhìn sạch (`hyp_pin`). Chú thích: *"Bộ 16 báo cáo chỉ có một báo cáo đọc cột
lỗi mà không nhạy với lỗi (nonreturned_lines với l_returnflag), nên ở τ = 0 phép thử độ nhạy gần như không có dịp
hoạt động. Giá trị của nó được kiểm ở thí nghiệm 3c."*

## 5. Thí nghiệm 3: Khi nào ReadGuard hết tốt?

Giả thuyết: lợi thế tăng theo thời gian chờ sửa, mất đi khi bộ phát hiện bỏ sót. Lỗi × 1000, đổi một yếu tố mỗi lần.

- **3a.** W = 2, 5, 10, 20 (S rút theo seed). N = 40: cửa sổ kết thúc muộn nhất ở lô 15 + 20 + 5 = 40 ≤ 40. **Hình 2:** độ cũ và sai số theo W, circuit breaker và ReadGuard.
- **3b.** Bốn mức, mỗi cặp liền nhau chỉ khác một yếu tố: oracle × 1000 / oracle recall 0,5 × 1000 / bộ phát hiện
  theo luật × 1000 / bộ phát hiện theo luật × 2. **Bảng 3:** số sai hiển thị và số sai không nhãn, 4 cách.
- **3c.** Lỗi NULL, τ = 0 / 0,01 / 0,05 (τ do chủ báo cáo chọn; chỉ ReadGuard đổi). **Bảng 4:** độ cũ, số sai hiển thị, số sai không nhãn.

## 6. Ví dụ dữ liệu thật: NYC TLC

Cấu hình, mẫu 1/20, 8 báo cáo hiện có (ngưỡng 0,01 đặt từ M15, giữ nguyên), độ đo mục 2. Đáp án = dữ liệu **có** thay
đổi (mã hãng mới hợp lệ). **Bảng 5:** 4 cách × (cặp hiện số cũ, cặp bị can thiệp, cặp che thay đổi hợp lệ = can thiệp
và lệch(hiện, đáp án) > ε, số sai hiển thị, số sai không nhãn; TLC không có nhãn (b)/(c) nên phạm vi là các báo cáo
đọc cột của sự cố theo lineage), trước và sau khi người vận hành xác nhận (sau 2 lô); ReadGuard có hai dòng, τ = 0,01
và τ = 0. Chú thích: *"τ = 0,01 ở đây là ngoại lệ duy nhất của quy tắc τ = 0; τ chỉ ảnh hưởng tới ReadGuard."* Kết luận: ở đây chỉ cảnh báo là đúng
nhất.

## 7. Thay đổi mã (trước khi chạy; không đổi logic quyết định của ReadGuard)

1. `bench/thuc_nghiem/`: kịch bản theo seed, chạy, độ đo, bảng, hình; lệnh `python -m bench thuc_nghiem`.
2. `bench/run.py`: tùy chọn tính khung nhìn loại dòng cho mọi báo cáo đọc bảng giám sát; mặc định tắt (đầu ra cũ không đổi).
3. Đối chứng "loại khi ghi" trong thực nghiệm mới và `demo/tlc`; `demo/tlc` thêm chỉ cảnh báo.
4. `bench/nhan_bao_cao.yaml`; test: nhãn (a) khớp lineage, độ đo trên số dựng tay, "không áp dụng".

**Ước lượng:** 200 lần chạy (TN2: 60, 3a: 80, 3b: 60; TN1, 3c, mức oracle × 1000 của 3b dùng lại), khoảng 55 phút với 2 tiến trình (RAM dưới
khoảng 3 GB), cộng 20 phút độ đo, báo cáo, TLC. Cache luồng khoảng 10 GB, xóa sau khi chạy. Báo trước khi chạy.

## 8. Quy tắc kết luận

Hiệu = ReadGuard − circuit breaker, theo cặp seed, KTC 95%.

- **Độ cũ, can thiệp nhầm (tổng):** giả thuyết "ReadGuard thấp hơn" đúng nếu KTC 95% của hiệu nằm hẳn dưới 0.
- **Số sai không nhãn:** giả thuyết "không nhiều hơn" đúng nếu cận trên KTC 95% của hiệu ≤ 0,5 cặp.
- **3a, "lợi thế tăng theo W":** đúng nếu hiệu trung bình (ReadGuard − circuit breaker) của độ cũ **và** của sai số
  giảm dần qua W = 2, 5, 10, 20. Không dùng kiểm định xu hướng.
- **3b, "mất lợi thế khi bộ phát hiện bỏ sót":** đúng nếu ở mức recall 0,5 hoặc luật × 2, KTC 95% của hiệu số sai
  không nhãn chứa 0 hoặc ReadGuard tệ hơn.
- Mọi trường hợp còn lại: **"không kết luận được"**.

## 9. Mối đe dọa đến tính hợp lệ

| Đe dọa | Cách xử lý |
|---|---|
| Một bảng, dữ liệu sinh ra | ví dụ TLC dữ liệu thật; nêu rõ phạm vi |
| Oracle là cận trên | 3b: recall 0,5 và bộ phát hiện theo luật |
| 16 báo cáo do tác giả viết | nhãn công bố trước |
| Chỉ một báo cáo loại (b); không có báo cáo (b) nào cho `l_extendedprice`, `l_discount` | phép thử độ nhạy ít có việc ở τ = 0; nói rõ ở Bảng 2b, kiểm ở 3c |
| Độ dài lỗi và thời gian chờ sửa trùng nhau (W) | không tách được ảnh hưởng của hai yếu tố; nói rõ khi đọc Hình 2 |
| τ = 0 khắt khe nhất | 3c |
| Ba loại lỗi, tham số cố định | đơn vị chiều giảm, hệ số lạ: hướng phát triển |
| ε = 1% chọn tay | cố định trước khi chạy |
| q6 lọc theo năm giao hàng 1994; nhãn (c) theo SQL có thể khác hành vi thực tế nếu dòng mới không rơi vào năm đó | giữ nhãn theo SQL, không chỉnh theo kết quả |

## 10. Thay đổi so với kế hoạch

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

