# PREREG: đăng ký trước các thí nghiệm củng cố đánh giá

Mỗi thí nghiệm mới ghi giả thuyết, thiết kế, độ đo và tiêu chí ở đây, **commit trước khi chạy** (SPEC §24). Sau khi
commit, không đổi tham số, ngưỡng, bộ báo cáo hay tiêu chí của thí nghiệm đó. Nếu phải sửa vì lỗi cài đặt (không phải
vì kết quả), ghi thêm một mục "Sửa sau đăng ký" kèm lý do, và giữ nguyên văn bản gốc.

---

## B3. Lợi thế của cổng theo bối cảnh

Ngày đăng ký: 2026-11-18. Mã ở commit `dfd6834` (sau B4). Chưa có lần chạy nào của B3.

### Câu hỏi

Lợi thế của cổng (`gate_revert_event`) so với circuit breaker theo nhánh (`cb_branch`) phụ thuộc vào bối cảnh nào, và
ở bối cảnh nào cổng không hơn. Hai yếu tố được quét: (a) sự cố mở bao lâu; (b) trong các báo cáo đọc cột lỗi, bao
nhiêu báo cáo không nhạy với lỗi.

### Đối tượng so sánh và độ đo

- So sánh chính: `gate_revert_event` với `cb_branch`, hiệu theo cặp seed, KTC 95% t-Student (n − 1 bậc tự do), như mục
  2e của báo cáo benchmark. In thêm (không dùng cho tiêu chí): `gate_policy`, `gate_drop`, `wap_table`, `cb_single`,
  `nothing`.
- Ký hiệu lợi thế: Δ_m = m(`cb_branch`) − m(`gate_revert_event`), dương nghĩa là cổng tốt hơn (mọi độ đo thấp hơn là
  tốt hơn).
- Độ đo chính: `staleness_mean`, `unnecessary_holds`. Độ đo phụ: `err_mean`, `wrong_releases`. Định nghĩa không đổi
  (SPEC §11).
- Tham số replay: mặc định (tau = 0, `refresh_every` = 1, không báo nhầm cả lô, `hyp_set` = default, không hạn giữ).
  Bộ phát hiện: oracle hoàn hảo (`event_precision` = `event_recall` = 1). SF 0.1, seed 0–19.
- Mỗi kiểm định báo cáo riêng, không hiệu chỉnh đa so sánh; ghi rõ điều này khi báo cáo.

### (a) Quét độ dài sự cố

Độ dài L = số lô từ lúc lỗi bắt đầu tới lô sửa F. Cấu hình mới (không sửa cấu hình cũ): `start_batch` = 10,
`n_batches` = 40, mọi tham số khác như cấu hình gốc của kiểu lỗi đó.

| L | `duration` | `fix_after` | F |
|---|---|---|---|
| 2 | 2 | 0 | 12 |
| 5 | 5 | 0 | 15 |
| 10 | 10 | 0 | 20 |
| 20 | 20 | 0 | 30 |
| không sửa | 30 | null | không có |

Ba kiểu lỗi, tham số như `base_new_value`, `base_unit`, `new_value__type_null_spike`: 5 × 3 = 15 cấu hình, tên
`b3_len_<L>__<kiểu>` (L = `2`, `5`, `10`, `20`, `nofix`). Bộ báo cáo: 16 báo cáo benchmark (`reports/*.yaml`).

**Giả thuyết và tiêu chí.**

- **Ha1 (độ cũ tăng theo L, new_value và unit).** Với mỗi L, Δ_staleness > 0 (KTC 95% không chứa 0). Ước lượng điểm
  tăng ngặt theo L: Δ(2) < Δ(5) < Δ(10) < Δ(20) < Δ(không sửa). Hiệu Δ(20) − Δ(2) có KTC 95% theo cặp seed lớn hơn 0.
  *Đạt* khi cả ba điều đúng ở cả new_value và unit.
- **Ha2 (giữ không cần thiết tăng theo L, cả ba kiểu lỗi).** Δ_unnecessary_holds ≥ 0 ở mọi L, ước lượng điểm không
  giảm theo L, và Δ(20) − Δ(2) có KTC 95% lớn hơn 0. *Đạt* khi đúng ở ít nhất new_value và unit; null_spike báo riêng.
- **Ha3 (null_spike lợi ít hơn).** Ở mỗi L, Δ_staleness của null_spike nhỏ hơn của unit (so ước lượng điểm). Lý do
  dự kiến: sự cố null_spike có mức chắc chắn `approx`, nên cổng không dùng được khung nhìn sạch và báo cáo nhạy bị
  pin như circuit breaker; lợi thế chỉ còn từ phép thử độ nhạy.
- **Hs (sai số không tăng, độ đo phụ).** Ở mọi cấu hình, err_mean(`gate_revert_event`) − err_mean(`cb_branch`) có cận
  trên KTC 95% ≤ 0, hoặc KTC chứa 0 (ngang). `wrong_releases` của `gate_revert_event` = 0 (bất biến §11.5 với oracle).
  Một cấu hình mà cận dưới KTC > 0 là **cổng sai hơn**, được ghi là kết quả bất lợi.

### (b) Tỉ lệ báo cáo đọc cột lỗi nhưng không nhạy

Bộ báo cáo mới, mỗi bộ 8 báo cáo scalar, **mọi báo cáo đều đọc cột lỗi** (lineage kiểm bằng test trước khi chạy). Tỉ
lệ p báo cáo không nhạy ∈ {0%, 25%, 50%, 75%}, tức 0, 2, 4, 6 báo cáo không nhạy, phần còn lại nhạy. Bộ lồng nhau: bộ
p chứa I1…I_k và S1…S_(8−k), k = 8p.

- **Không nhạy (I)**: theo thiết kế, kết quả giống nhau dưới mọi giả thuyết của kiểu lỗi đó: MIN/MAX của một cột khác,
  điều kiện trên cột lỗi đúng dưới mọi cách hiểu. Cực trị đạt ở rất nhiều dòng nên bỏ hay đổi các dòng nghi lỗi không
  làm đổi nó.
- **Nhạy (S)**: SUM, AVG, COUNT có điều kiện mà cách hiểu dòng lỗi làm đổi kết quả.

Kiểm tra thao tác (manipulation check, báo cáo cùng kết quả, không dùng để chọn lọc): tỉ lệ cặp (báo cáo I, lô có sự
cố) mà cổng cho `pass`. Nếu một báo cáo I không pass ở phần lớn lô có sự cố, nó vẫn được giữ trong bộ (không thay sau
khi thấy kết quả), và điều đó được ghi.

**new_value** (`l_returnflag` = 'X'; giả thuyết as:A, as:N, as:R, drop). Điều kiện của I: `l_returnflag IN ('A','N','R','X')`.

| Mã | SQL (FROM lineitem) |
|---|---|
| I1 | `SELECT MIN(l_quantity) AS v … WHERE l_returnflag IN ('A','N','R','X')` |
| I2 | `SELECT MAX(l_quantity) AS v …` (cùng điều kiện) |
| I3 | `SELECT MIN(l_discount) AS v …` |
| I4 | `SELECT MAX(l_discount) AS v …` |
| I5 | `SELECT MIN(l_tax) AS v …` |
| I6 | `SELECT MAX(l_tax) AS v …` |
| S1 | `SELECT COUNT(*) AS v … WHERE l_returnflag = 'R'` |
| S2 | `SELECT COUNT(*) AS v … WHERE l_returnflag = 'A'` |
| S3 | `SELECT COUNT(*) AS v … WHERE l_returnflag = 'N'` |
| S4 | `SELECT SUM(l_quantity) AS v … WHERE l_returnflag = 'R'` |
| S5 | `SELECT SUM(l_extendedprice) AS v … WHERE l_returnflag = 'A'` |
| S6 | `SELECT AVG(CASE WHEN l_returnflag = 'R' THEN 1.0 ELSE 0 END) AS v …` |
| S7 | `SELECT SUM(l_quantity) AS v … WHERE l_returnflag = 'N'` |
| S8 | `SELECT COUNT(*) AS v … WHERE l_returnflag IN ('A','R')` |

**unit** (`l_extendedprice` × 1000; giả thuyết div:1000, keep). Điều kiện của I: `l_extendedprice > 0`.

| Mã | SQL (FROM lineitem) |
|---|---|
| I1–I6 | như new_value, thay điều kiện bằng `WHERE l_extendedprice > 0` |
| S1 | `SELECT SUM(l_extendedprice) AS v …` |
| S2 | `SELECT AVG(l_extendedprice) AS v …` |
| S3 | `SELECT MAX(l_extendedprice) AS v …` |
| S4 | `SELECT SUM(l_extendedprice * (1 - l_discount)) AS v …` |
| S5 | `SELECT SUM(l_extendedprice) AS v … WHERE l_returnflag = 'R'` |
| S6 | `SELECT SUM(l_extendedprice) AS v … WHERE l_quantity > 25` |
| S7 | `SELECT AVG(l_extendedprice) AS v … WHERE l_returnflag = 'N'` |
| S8 | `SELECT COUNT(*) AS v … WHERE l_extendedprice > 50000` |

**null_spike** (`l_discount` = NULL; giả thuyết p05, p95, keep). Điều kiện của I: `(l_discount IS NULL OR l_discount >= 0)`.

| Mã | SQL (FROM lineitem) |
|---|---|
| I1–I6 | như new_value, thay điều kiện bằng `WHERE (l_discount IS NULL OR l_discount >= 0)`, và I3, I4 dùng `l_extendedprice` thay cho `l_discount` |
| S1 | `SELECT AVG(l_discount) AS v …` |
| S2 | `SELECT SUM(l_extendedprice * l_discount) AS v …` |
| S3 | `SELECT COUNT(l_discount) AS v …` |
| S4 | `SELECT SUM(l_discount) AS v …` |
| S5 | `SELECT AVG(l_discount) AS v … WHERE l_returnflag = 'R'` |
| S6 | `SELECT SUM(l_extendedprice * (1 - l_discount)) AS v …` |
| S7 | `SELECT COUNT(*) AS v … WHERE l_discount > 0.05` |
| S8 | `SELECT AVG(l_discount) AS v … WHERE l_quantity > 25` |

Cấu hình: 4 tỉ lệ × 3 kiểu lỗi = 12 cấu hình, tên `b3_insens_<p>__<kiểu>` (p = `0`, `25`, `50`, `75`); drift, lô, bộ
phát hiện như cấu hình gốc của kiểu lỗi (`start_batch` = 10, `duration` = 5, `fix_after` = 5, `n_batches` = 30); trường
`reports` trỏ tới `reports_b3/<kiểu>_p<p>/*.yaml`. Báo cáo dashboard `b3`, `threshold` = 0.

**Giả thuyết và tiêu chí.**

- **Hb1 (giữ không cần thiết tăng theo p, cả ba kiểu lỗi).** Δ_unnecessary_holds tăng (ước lượng điểm, không giảm)
  theo p, và Δ(75%) − Δ(0%) có KTC 95% lớn hơn 0. *Đạt* khi đúng ở cả ba kiểu lỗi. Lý do: báo cáo không nhạy bị
  `cb_branch` giữ dù không lệch đáp án; cổng cho pass.
- **Hb2 (độ cũ theo p phụ thuộc kiểu lỗi; dự đoán có cả vùng không lợi).**
  - new_value, unit: Δ_staleness > 0 và **gần như không đổi theo p** (|Δ(75%) − Δ(0%)| nhỏ hơn 10% của Δ(0%)). Lý
    do: báo cáo nhạy không bị pin mà được hiện trên khung nhìn sạch (mức chắc chắn exact/high), nên cổng không cũ ở
    mọi p; lợi thế về độ cũ đến từ khung nhìn sạch, không từ tỉ lệ không nhạy.
  - null_spike: Δ_staleness tăng theo p, và **ở p = 0% thì Δ_staleness ≈ 0** (KTC chứa 0 hoặc |Δ| < 0,05 lô): mọi báo
    cáo nhạy, khung nhìn sạch không dùng được, cổng pin như circuit breaker. Đây là vùng dự kiến cổng không hơn.
- **Hs (sai số không tăng)**: như (a), ở mọi cấu hình của (b).

### Vùng dự kiến cổng không hơn (ghi trước để không bỏ sót khi báo cáo)

1. null_spike, p = 0%: cổng ≈ circuit breaker về độ cũ và giữ không cần thiết.
2. L = 2 (sự cố rất ngắn): lợi thế nhỏ; có thể không có ý nghĩa ở null_spike.
3. new_value: err_mean của `gate_revert_event` có thể cao hơn `gate_drop` (đã thấy ở B4, mục 17); không dùng cho tiêu
   chí nhưng được in.
4. Bất kỳ cấu hình nào có cận dưới KTC của err_mean(gate) − err_mean(cb_branch) > 0.

### Cách chạy và điểm dừng

1. Cài đặt: thêm cấu hình (`bench/configs.py`, ngoài `variants()` và `m14_variants()` để các phép gộp cũ không đổi),
   thêm `bench/reports_b3/`, thêm mục báo cáo B3. Test: mọi báo cáo của (b) đọc cột lỗi (lineage); bộ lồng nhau đúng
   tỉ lệ; cấu hình cũ không đổi (`gen-configs` không sửa file cũ).
2. Smoke: 27 cấu hình × seed 0, SF 0.01. Dừng nếu có lần chạy lỗi, sự cố không đóng đúng F (trừ `nofix`), hoặc bất
   biến §11.5 sai.
3. Đầy đủ: 27 cấu hình × seed 0–19, SF 0.1, replay.
4. Báo cáo: mọi giả thuyết ghi **Đạt** / **Không đạt** theo đúng tiêu chí trên, kèm số và KTC; mọi kết quả ngược kỳ
   vọng ghi riêng; vùng cổng không hơn có mục riêng.

Không đổi sau khi thấy kết quả: L, p, bộ báo cáo, SQL, tau, số seed, tiêu chí.
