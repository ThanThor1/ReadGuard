# Báo cáo benchmark ContractGate (v2): cách ly theo từng báo cáo ở tầng đọc

> Sinh tự động bằng `python -m bench report` từ `runs/`. **Mẫu cố định:** mọi mục, bảng, hàng, cột luôn có mặt theo cùng thứ tự qua mọi lần đo; ô chưa có dữ liệu ghi `—`. Số dạng `trung bình ± nửa KTC 95%`. Số liệu, trừ thời gian chạy, tất định theo seed. Đặc tả: `SPEC.md` (v2); quyết định: `DECISIONS.md`; nhật ký các bậc chạy: `PILOT.md`; kết quả v1: `BAO_CAO_BENCHMARK_v1.md`.

## Kết quả chính

Mỗi ý một kết quả; số dạng `gate_revert_event so với đối chứng; hiệu, KTC 95%`, KTC tính theo cặp seed (20 seed, cùng seed thì cùng luồng dữ liệu). "Ngang" nghĩa là KTC của hiệu chứa 0. Chữ nhận xét cố định theo mẫu; chiều so sánh và độ lớn tính từ số.

1. **Sai số, tham số mặc định.** err_mean của gate_revert_event thấp hơn ở new_value (0.0009 so với 0.0019; hiệu -0.0010, KTC 95% [-0.0011, -0.0009]); thấp hơn ở unit (0.0062 so với 0.0122; hiệu -0.0060, KTC 95% [-0.0083, -0.0037]); ngang ở null_spike (0.0021 so với 0.0021; hiệu +0.0000, KTC 95% [+0.0000, +0.0000]) so với cb_branch; chênh lệch tuyệt đối nhỏ (|hiệu| ≤ 0.0060, dưới 0.01) vì khi nguồn sửa sau 5 lô, cb_branch cũng chỉ giữ số cũ trong thời gian ngắn.
2. **Độ cũ.** staleness_mean (số lô cũ trung bình của số hiển thị) của gate_revert_event so với cb_branch, new_value: 0.00 so với 1.29; hiệu -1.29, KTC 95% [-1.29, -1.29]; unit: 0.00 so với 1.29; hiệu -1.29, KTC 95% [-1.29, -1.29]; null_spike: 0.64 so với 0.86; hiệu -0.21, KTC 95% [-0.21, -0.21]; unit, drift 20 lô: 0.00 so với 3.93; hiệu -3.93, KTC 95% [-3.93, -3.93]; đây là chỗ cổng hơn rõ nhất, và khoảng cách tăng theo thời gian sự cố mở.
3. **Giữ không cần thiết (CH1).** unnecessary_holds (số lần mỗi lần chạy) của gate_revert_event so với cb_branch ở tau = 0: new_value ngang (10.00 so với 10.00; hiệu +0.00, KTC 95% [+0.00, +0.00]), unit thấp hơn (0.00 so với 0.25; hiệu -0.25, KTC 95% [-0.46, -0.04]), null_spike thấp hơn (0.05 so với 10.05; hiệu -10.00, KTC 95% [-10.00, -10.00]); ở tau = 0.01: new_value thấp hơn (0.00 so với 40.00; hiệu -40.00, KTC 95% [-40.00, -40.00]), unit thấp hơn (0.00 so với 0.25; hiệu -0.25, KTC 95% [-0.46, -0.04]), null_spike thấp hơn (0.00 so với 40.00; hiệu -40.00, KTC 95% [-40.00, -40.00]); ở tau = 0, new_value không bớt được lần giữ nào, nên phần lợi thế này đến từ ngưỡng tau.
4. **Ba cách làm sạch.** So với loại dòng, err_mean của gate_revert_event new_value cao hơn gate_drop (0.0009 so với 0.0008; hiệu +0.0002, KTC 95% [+0.0002, +0.0002]); unit thấp hơn gate_drop (0.0062 so với 0.0071; hiệu -0.0009, KTC 95% [-0.0017, -0.0001]). Đối đầu từng cặp (mục 2d) — new_value: tốt hơn 1656, kém hơn 10939, bằng 8891 trên 21486 cặp cả hai clean, hiệu trung bình +0.0004, loại dòng hơn ở nhiều cặp hơn, ở `nonreturned_lines`, `return_rate`, `rev_total` (hiệu trung bình mỗi báo cáo ≤ 0.0009); unit: tốt hơn 19168, kém hơn 17, bằng 4443 trên 23628 cặp cả hai clean, hiệu trung bình -0.0022, hoàn tác theo sự kiện hơn ở nhiều cặp hơn. So với hoàn tác theo cột, hoàn tác theo sự kiện tránh được tổ hợp (N, F) ở q1 của new_value (err_max 0.0028 so với 0.1103; hiệu -0.1075, KTC 95% [-0.1097, -0.1054]) và trùng hoàn toàn ở unit.
5. **Bộ phát hiện không hoàn hảo.** Với oracle hoàn hảo, wrong_releases và wrong_unlabeled của gate_revert_event bằng 0 ở 23/23 cấu hình; ở unit, khi event_precision = 0.5 err_mean thấp hơn cb_branch (0.0059 so với 0.0136; hiệu -0.0077, KTC 95% [-0.0101, -0.0054]), nhưng khi event_recall = 0.5 err_mean ngang cb_branch (0.0126 so với 0.0122; hiệu +0.0004, KTC 95% [-0.0000, +0.0008]) và cổng thả nhầm một số lần (wrong_releases 0.40 so với 0.00; hiệu +0.40, KTC 95% [+0.02, +0.78]), vì sự kiện lỗi không được đánh dấu thì không giả thuyết nào thấy.
6. **Khi nguồn không bao giờ sửa (`fix_after = null`).** err_mean của gate_revert_event so với cb_branch new_value thấp hơn (0.0017 so với 0.0100; hiệu -0.0083, KTC 95% [-0.0085, -0.0081]); unit thấp hơn (0.0132 so với 0.0454; hiệu -0.0322, KTC 95% [-0.0389, -0.0254]); chênh lệch đáng kể (|hiệu| tới 0.0322), lớn hơn so với ở tham số mặc định vì cb_branch giữ số cũ tới hết lần chạy.
7. **Chi phí (unit, SF 0.1, chạy song song).** Chạy lại các báo cáo bị ảnh hưởng trên ba khung nhìn sạch tốn 156.6 ± 1.8 ms/lô và trên các view giả thuyết 37.2 ± 0.3 ms/lô, so với 187.0 ± 1.5 ms/lô chạy mọi báo cáo trên dữ liệu đầy đủ (phần đọc thêm gấp 1.04 lần phần chạy thường); log CDC chiếm 1.217 ± 0.000 lần dung lượng bảng hiện tại (byte).
8. **Độ cũ và sai số trên cùng một thang (M14).** err_mean đã so số đang hiện với đáp án ở lô hiện tại, nên err_now_mean trùng err_mean (chênh lớn nhất qua mọi cấu hình, chiến lược, tổ hợp tham số: 0): lợi thế err_mean của cổng không phải thắng theo định nghĩa của độ cũ. bad_unlabeled_or_stale (số cặp hiện số lệch đáp án hiện tại mà không nhãn hoặc đang cũ) của gate_revert_event so với cb_branch: new_value thấp hơn (0.00 so với 60.00; hiệu -60.00, KTC 95% [-60.00, -60.00]); unit thấp hơn (0.00 so với 57.00; hiệu -57.00, KTC 95% [-58.26, -55.74]); null_spike thấp hơn (30.00 so với 40.00; hiệu -10.00, KTC 95% [-10.00, -10.00]).
9. **Write-Audit-Publish theo cả bảng (wap_table, M14).** new_value: unnecessary_holds cao hơn cb_branch (90.00 so với 10.00; hiệu +80.00, KTC 95% [+80.00, +80.00]), staleness_mean cao hơn cổng (3.01 so với 0.00; hiệu +3.01, KTC 95% [+3.01, +3.01]); unit: unnecessary_holds cao hơn cb_branch (80.25 so với 0.25; hiệu +80.00, KTC 95% [+80.00, +80.00]), staleness_mean cao hơn cổng (3.01 so với 0.00; hiệu +3.01, KTC 95% [+3.01, +3.01]); null_spike: unnecessary_holds cao hơn cb_branch (110.05 so với 10.05; hiệu +100.00, KTC 95% [+100.00, +100.00]), staleness_mean cao hơn cổng (3.01 so với 0.64; hiệu +2.36, KTC 95% [+2.36, +2.36]). wap_table khác cb_single vì hai báo cáo chỉ đọc `orders` không bị giữ (mục 14).
10. **Khung nhìn sạch theo kiểu lỗi (gate_policy, M14), tập seed giữ lại 20–39.** Quy tắc (giá trị lạ → loại dòng; đổi đơn vị, ô trống → hoàn tác theo sự kiện) rút ra từ seed 0–19, đánh giá trên seed chưa dùng. err_mean của gate_policy new_value: thấp hơn gate_revert_event (0.0008 so với 0.0009; hiệu -0.0002, KTC 95% [-0.0002, -0.0002]), ngang gate_drop (0.0008 so với 0.0008; hiệu +0.0000, KTC 95% [+0.0000, +0.0000]); unit: ngang gate_revert_event (0.0072 so với 0.0072; hiệu +0.0000, KTC 95% [+0.0000, +0.0000]), ngang gate_drop (0.0072 so với 0.0082; hiệu -0.0010, KTC 95% [-0.0023, +0.0004]); null_spike: ngang gate_revert_event (0.0020 so với 0.0020; hiệu +0.0000, KTC 95% [+0.0000, +0.0000]), ngang gate_drop (0.0020 so với 0.0020; hiệu +0.0000, KTC 95% [+0.0000, +0.0000]).
11. **Khoảng độ nhạy khi nghĩa hỗn hợp (M14).** range_coverage của gate_revert_event (tau = 0), tách theo phân loại của §21.4: `new_value__mixed_70_30`: bảo đảm 1.000, không bảo đảm 0.602 (dưới 1 ở `avg_qty_by_flag`, `q1`); `new_value__mixed_50_50`: bảo đảm 1.000, không bảo đảm 0.535 (dưới 1 ở `avg_qty_by_flag`, `q1`). Khoảng là khoảng độ nhạy, không phải cận chắc chắn; nhãn pass của báo cáo không bảo đảm có hậu tố "(giả định mọi dòng lỗi cùng một nghĩa)".

## 0. Thông tin lần đo

| Mục | Giá trị |
|---|---|
| Thời điểm sinh báo cáo | 2026-11-18 15:55 |
| Commit git | 2899d2e |
| Phần mềm | Python 3.11.15 · DuckDB 2.0.0 · sqlglot 30.30.0 · pandas 3.1.1 · numpy 2.4.6 |
| Máy | AMD Ryzen 5 6600H with Radeon Graphics × 12 luồng, RAM 14.3 GB |
| Số seed mỗi cấu hình và lý do | n* = 20 (n* thô lớn nhất = 1515794545, kẹp trong [5, 20]): số seed để nửa độ rộng KTC 95% của err_mean, err_mean_scalar, staleness_mean, unnecessary_holds (gate_revert_event, cb_branch) nhỏ hơn 10% chênh lệch giữa hai chiến lược, ước lượng từ 5 seed (`python -m bench seeds-needed`, `runs/seeds_needed.json`) |
| Cấu hình trong `bench/configs/` | 40 (38 của `variants()` dùng ở mục 1–11, 2 thêm ở M14: nghĩa hỗn hợp) |
| Cấu hình đã chạy đủ seed / dự kiến | 38 / 38 |
| Lần chạy (cấu hình × seed) đã xong / dự kiến | 760 / 760 |
| Tổng thời gian chạy, cộng mọi lần chạy (giây) | 19,827 |
| Một lần chạy SF 0.1: trung bình / lớn nhất (giây) | 26.1 / 62.4 |
| Chạy song song | 3 tiến trình × 4 luồng DuckDB |
| Lệnh tái lập | `python -m bench gen-configs && python -m bench run-all --jobs 4 --seeds 20 && python -m bench plot && python -m bench report` |

## 1. Thiết lập thí nghiệm

| Mục | Giá trị |
|---|---|
| Dữ liệu | TPC-H SF 0.1 (DuckDB `dbgen`), 30 lô thay đổi sau lô 0 ở cấu hình gốc (`n_batches = start_batch + duration + (fix_after hoặc 20) + 10`); mỗi lô xóa và chèn 0.001·N0 đơn, cập nhật theo `update_frac` = 0.3; dòng chèn luôn N/O, giá chèn có nhiễu ε ~ N(0, 0.08), đổi bảng giá với xác suất 0.02 mỗi lô |
| Seed | 20 seed đầu của 0–19, hai luồng sạch/bẩn cùng seed |
| Drift gốc new_value | `l_returnflag`: 'R' → 'X' khi trả hàng, lô 10–14, rate 1; đội nguồn sửa ở lô F = 20 |
| Drift gốc unit | `l_extendedprice` × 1000, lô 10–14, rate 1; F = 20 |
| Drift phụ null_spike | `l_discount` = NULL, lô 10–14, rate 0.1; F = 20 |
| Bộ phát hiện mặc định | Oracle, event_precision = event_recall = 1.0; `clean` chỉ khi phần dư = 0 |
| Báo cáo | 16 báo cáo (`reports/*.yaml`), 3 dashboard: sales, finance, ops |
| Tham số replay mặc định | tau = 0, refresh_every = 1, batch_fp = 0, batch_fn = 0, hyp_set = default, max_hold = None (vô hạn) |
| Cửa sổ đánh giá | từ start_batch tới max(lô đóng của sự cố cuối, F) + 5, cắt ở lô cuối; còn sự cố mở ở lô cuối thì tới lô cuối. Hậu tố `_all`: mọi lô 1–n_batches |
| Hạn giữ | max_hold ∈ {None, 3, 8} lần làm mới, áp như nhau cho mọi chiến lược có giữ (mục 5.6) |
| Khoảng tin cậy | trung bình ± nửa độ rộng KTC 95% t-Student qua các seed |

**Chiến lược so sánh (§11.2)**

| Mã | Tên | Ở mỗi lô làm mới |
|---|---|---|
| `nothing` | Không làm gì | luôn `full`, không nhãn |
| `alert_only` | Chỉ cảnh báo | `full`; có nhãn nếu báo cáo đọc cột của sự cố đang mở |
| `cb_single` | Circuit breaker một điểm | có sự cố mở → mọi báo cáo giữ kết quả lần trước |
| `cb_branch` | Circuit breaker từng nhánh | báo cáo đọc cột của sự cố → giữ kết quả lần trước |
| `pin_only` | Chỉ ghim snapshot | báo cáo đọc cột của sự cố → `full` ở lô start_batch − 1 |
| `gate_drop` | Cổng + loại dòng (drop) | cổng §8.4, chế độ `clean` dùng biến thể `drop` |
| `gate_revert` | Cổng + hoàn tác theo cột | cổng §8.4, chế độ `clean` dùng hoàn tác theo cột (V_revert, §6); đối chứng |
| `gate_revert_event` | Cổng + hoàn tác theo sự kiện (đề tài) | cổng §8.4, chế độ `clean` dùng hoàn tác theo sự kiện (V_revert_event, §6.4); chiến lược chính |
| `lin_clean` | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | ablation: báo cáo đọc cột của sự cố → `clean` (V_revert_event) nếu điều kiện clean của §8.4 đạt (certainty, widespread, phần dư), ngược lại `pin`; không chạy phép thử độ nhạy |
| `hyp_pin` | Ablation: phép thử độ nhạy + pin, không làm sạch | ablation: như gate_revert_event (phép thử độ nhạy, `pass`) nhưng chế độ `clean` thay bằng `pin` |

**Chỉ số (§11.4)**

| Chỉ số | Định nghĩa |
|---|---|
| `err_mean / err_max` | trung bình / lớn nhất của deviation(hiển thị, đáp án) trên các báo cáo bị ảnh hưởng thật ít nhất một lần trong cửa sổ |
| `err_mean_scalar / err_max_scalar` | như trên, chỉ báo cáo `kind = scalar` (grouped/topk bị phạt 1.0 khi lệch nhóm) |
| `err_mean_fixed / err_mean_scalar_fixed` | như err_mean / err_mean_scalar nhưng trên tập báo cáo cố định: bị ảnh hưởng thật ít nhất một lần ở tau = 0 (không đổi theo tau; dùng cho đường cong theo tau, mục 4b) |
| `staleness_mean` | trung bình B − lô dữ liệu đang hiển thị |
| `unnecessary_holds` | số cặp (báo cáo, lô) bị giữ (clean, pin, giữ của CB) mà không bị ảnh hưởng thật |
| `wrong_releases` | số cặp (r, B) mà ¬held ∧ mode ≠ warn ∧ affected_true(r, read_batch): số đang hiện không giữ, không cảnh báo, và sai ở chính lô dữ liệu của nó. **Khác v1:** v1 xét affected_true(r, B) ở lô hiện tại, nên khi làm mới thưa số cũ nhưng đúng ở lô của nó cũng bị tính. Ở refresh_every = 1 hai định nghĩa trùng nhau |
| `wrong_unlabeled` | số cặp mà deviation(hiển thị, truth[read_batch]) > tau ∧ ¬labeled (lỗi do drift). **Khác v1:** v1 so với truth[B] của lô hiện tại, lẫn cả lỗi do độ cũ |
| `stale_unlabeled` | số cặp mà deviation(hiển thị, truth[B]) > tau ∧ ¬labeled và không bị tính trong wrong_unlabeled (lỗi do độ cũ khi làm mới thưa). **Mới ở v2**, v1 không có |
| `hold_precision / recall / f1` | của quyết định giữ so với nhãn bị ảnh hưởng thật |
| `range_coverage` | tỉ lệ cặp pass/clean mà đáp án nằm trong [min, max] (scalar, grouped) |
| `pin_fallback_rate` | tỉ lệ cặp bị giữ mà chế độ là pin |
| `mark_precision / recall` | đánh dấu sự kiện nghi lỗi so với nhãn thật |
| `cost_ms_per_batch` | ms mỗi lô theo phase |
| `storage_ratio` | byte parquet của `dirty_lineitem_log` / `dirty_cur_lineitem` |

## 2. Bảng chính: tham số mặc định, cửa sổ đánh giá

### 2.1 new_value (`l_returnflag` = 'X') · cấu hình `base_new_value` · 20 seed

| Chiến lược | err_mean | err_max | err_mean_scalar | err_max_scalar | staleness_mean | unnecessary_holds | wrong_releases | wrong_unlabeled | stale_unlabeled | hold_precision | hold_recall | hold_f1 | range_coverage | pin_fallback_rate | err_now_mean | err_now_max | bad_unlabeled_or_stale | range_width_rel |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Không làm gì | 0.2506 ± 0.0000 | 1.0000 ± 0.0000 | 0.0010 ± 0.0000 | 0.0027 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 50.0 ± 0.0 | 50.0 ± 0.0 | 0.0 ± 0.0 | — | 0.000 ± 0.000 | 0.000 ± 0.000 | — | — | 0.2506 ± 0.0000 | 1.0000 ± 0.0000 | 50.0 ± 0.0 | — |
| Chỉ cảnh báo | 0.2506 ± 0.0000 | 1.0000 ± 0.0000 | 0.0010 ± 0.0000 | 0.0027 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | — | 0.000 ± 0.000 | 0.000 ± 0.000 | — | — | 0.2506 ± 0.0000 | 1.0000 ± 0.0000 | 0.0 ± 0.0 | — |
| Circuit breaker một điểm | 0.0019 ± 0.0001 | 0.0162 ± 0.0011 | 0.0012 ± 0.0001 | 0.0047 ± 0.0002 | 3.44 ± 0.00 | 110.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.312 ± 0.000 | 1.000 ± 0.000 | 0.476 ± 0.000 | — | 0.000 ± 0.000 | 0.0019 ± 0.0001 | 0.0162 ± 0.0011 | 157.0 ± 1.3 | — |
| Circuit breaker từng nhánh | 0.0019 ± 0.0001 | 0.0162 ± 0.0011 | 0.0012 ± 0.0001 | 0.0047 ± 0.0002 | 1.29 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.833 ± 0.000 | 1.000 ± 0.000 | 0.909 ± 0.000 | — | 0.000 ± 0.000 | 0.0019 ± 0.0001 | 0.0162 ± 0.0011 | 60.0 ± 0.0 | — |
| Chỉ ghim snapshot | 0.0019 ± 0.0001 | 0.0162 ± 0.0011 | 0.0012 ± 0.0001 | 0.0047 ± 0.0002 | 1.29 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.833 ± 0.000 | 1.000 ± 0.000 | 0.909 ± 0.000 | — | 1.000 ± 0.000 | 0.0019 ± 0.0001 | 0.0162 ± 0.0011 | 60.0 ± 0.0 | — |
| Cổng + loại dòng (drop) | 0.0008 ± 0.0000 | 0.0027 ± 0.0000 | 0.0008 ± 0.0000 | 0.0027 ± 0.0001 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.833 ± 0.000 | 1.000 ± 0.000 | 0.909 ± 0.000 | 1.000 ± 0.000 | 0.000 ± 0.000 | 0.0008 ± 0.0000 | 0.0027 ± 0.0000 | 0.0 ± 0.0 | 0.0156 ± 0.0003 |
| Cổng + hoàn tác theo cột | 0.0116 ± 0.0002 | 0.1103 ± 0.0022 | 0.0010 ± 0.0000 | 0.0027 ± 0.0000 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.833 ± 0.000 | 1.000 ± 0.000 | 0.909 ± 0.000 | 1.000 ± 0.000 | 0.000 ± 0.000 | 0.0116 ± 0.0002 | 0.1103 ± 0.0022 | 0.0 ± 0.0 | 0.0156 ± 0.0003 |
| Cổng + hoàn tác theo sự kiện (đề tài) | 0.0009 ± 0.0000 | 0.0028 ± 0.0001 | 0.0010 ± 0.0000 | 0.0027 ± 0.0000 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.833 ± 0.000 | 1.000 ± 0.000 | 0.909 ± 0.000 | 1.000 ± 0.000 | 0.000 ± 0.000 | 0.0009 ± 0.0000 | 0.0028 ± 0.0001 | 0.0 ± 0.0 | 0.0156 ± 0.0003 |
| Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.0009 ± 0.0000 | 0.0028 ± 0.0001 | 0.0010 ± 0.0000 | 0.0027 ± 0.0000 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.833 ± 0.000 | 1.000 ± 0.000 | 0.909 ± 0.000 | — | 0.000 ± 0.000 | 0.0009 ± 0.0000 | 0.0028 ± 0.0001 | 0.0 ± 0.0 | — |
| Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0019 ± 0.0001 | 0.0162 ± 0.0011 | 0.0012 ± 0.0001 | 0.0047 ± 0.0002 | 1.29 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.833 ± 0.000 | 1.000 ± 0.000 | 0.909 ± 0.000 | — | 1.000 ± 0.000 | 0.0019 ± 0.0001 | 0.0162 ± 0.0011 | 60.0 ± 0.0 | — |
| Write-Audit-Publish theo cả bảng (đối chứng, M14) | 0.0019 ± 0.0001 | 0.0162 ± 0.0011 | 0.0012 ± 0.0001 | 0.0047 ± 0.0002 | 3.01 ± 0.00 | 90.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.357 ± 0.000 | 1.000 ± 0.000 | 0.526 ± 0.000 | — | 0.000 ± 0.000 | 0.0019 ± 0.0001 | 0.0162 ± 0.0011 | 137.0 ± 1.3 | — |
| Cổng + khung nhìn sạch theo kiểu lỗi (M14) | 0.0008 ± 0.0000 | 0.0027 ± 0.0000 | 0.0008 ± 0.0000 | 0.0027 ± 0.0001 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.833 ± 0.000 | 1.000 ± 0.000 | 0.909 ± 0.000 | 1.000 ± 0.000 | 0.000 ± 0.000 | 0.0008 ± 0.0000 | 0.0027 ± 0.0000 | 0.0 ± 0.0 | 0.0156 ± 0.0003 |

### 2.2 unit (`l_extendedprice` × 1000) · cấu hình `base_unit` · 20 seed

| Chiến lược | err_mean | err_max | err_mean_scalar | err_max_scalar | staleness_mean | unnecessary_holds | wrong_releases | wrong_unlabeled | stale_unlabeled | hold_precision | hold_recall | hold_f1 | range_coverage | pin_fallback_rate | err_now_mean | err_now_max | bad_unlabeled_or_stale | range_width_rel |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Không làm gì | 0.5770 ± 0.0104 | 1.0000 ± 0.0000 | 0.4826 ± 0.0319 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 59.8 ± 0.2 | 59.8 ± 0.2 | 0.0 ± 0.0 | — | 0.000 ± 0.000 | 0.000 ± 0.000 | — | — | 0.5770 ± 0.0104 | 1.0000 ± 0.0000 | 59.8 ± 0.2 | — |
| Chỉ cảnh báo | 0.5770 ± 0.0104 | 1.0000 ± 0.0000 | 0.4826 ± 0.0319 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | — | 0.000 ± 0.000 | 0.000 ± 0.000 | — | — | 0.5770 ± 0.0104 | 1.0000 ± 0.0000 | 0.0 ± 0.0 | — |
| Circuit breaker một điểm | 0.0122 ± 0.0028 | 0.1800 ± 0.0359 | 0.0019 ± 0.0001 | 0.0100 ± 0.0006 | 3.44 ± 0.00 | 100.2 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.373 ± 0.001 | 1.000 ± 0.000 | 0.544 ± 0.001 | — | 0.000 ± 0.000 | 0.0122 ± 0.0028 | 0.1800 ± 0.0359 | 157.0 ± 1.3 | — |
| Circuit breaker từng nhánh | 0.0122 ± 0.0028 | 0.1800 ± 0.0359 | 0.0019 ± 0.0001 | 0.0100 ± 0.0006 | 1.29 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.996 ± 0.003 | 1.000 ± 0.000 | 0.998 ± 0.002 | — | 0.000 ± 0.000 | 0.0122 ± 0.0028 | 0.1800 ± 0.0359 | 57.0 ± 1.3 | — |
| Chỉ ghim snapshot | 0.0122 ± 0.0028 | 0.1800 ± 0.0359 | 0.0019 ± 0.0001 | 0.0100 ± 0.0006 | 1.29 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.996 ± 0.003 | 1.000 ± 0.000 | 0.998 ± 0.002 | — | 1.000 ± 0.000 | 0.0122 ± 0.0028 | 0.1800 ± 0.0359 | 57.0 ± 1.3 | — |
| Cổng + loại dòng (drop) | 0.0071 ± 0.0027 | 0.0848 ± 0.0368 | 0.0020 ± 0.0001 | 0.0074 ± 0.0001 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.000 ± 0.000 | 0.0071 ± 0.0027 | 0.0848 ± 0.0368 | 0.0 ± 0.0 | 0.7322 ± 0.0107 |
| Cổng + hoàn tác theo cột | 0.0062 ± 0.0025 | 0.0750 ± 0.0354 | 0.0016 ± 0.0000 | 0.0066 ± 0.0001 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.000 ± 0.000 | 0.0062 ± 0.0025 | 0.0750 ± 0.0354 | 0.0 ± 0.0 | 0.7322 ± 0.0107 |
| Cổng + hoàn tác theo sự kiện (đề tài) | 0.0062 ± 0.0025 | 0.0750 ± 0.0354 | 0.0016 ± 0.0000 | 0.0066 ± 0.0001 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.000 ± 0.000 | 0.0062 ± 0.0025 | 0.0750 ± 0.0354 | 0.0 ± 0.0 | 0.7322 ± 0.0107 |
| Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.0062 ± 0.0025 | 0.0750 ± 0.0354 | 0.0016 ± 0.0000 | 0.0066 ± 0.0001 | 0.00 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.996 ± 0.003 | 1.000 ± 0.000 | 0.998 ± 0.002 | — | 0.000 ± 0.000 | 0.0062 ± 0.0025 | 0.0750 ± 0.0354 | 0.0 ± 0.0 | — |
| Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0122 ± 0.0028 | 0.1800 ± 0.0359 | 0.0019 ± 0.0001 | 0.0100 ± 0.0006 | 1.29 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.0122 ± 0.0028 | 0.1800 ± 0.0359 | 56.8 ± 1.2 | 0.0000 ± 0.0000 |
| Write-Audit-Publish theo cả bảng (đối chứng, M14) | 0.0122 ± 0.0028 | 0.1800 ± 0.0359 | 0.0019 ± 0.0001 | 0.0100 ± 0.0006 | 3.01 ± 0.00 | 80.2 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.427 ± 0.001 | 1.000 ± 0.000 | 0.598 ± 0.001 | — | 0.000 ± 0.000 | 0.0122 ± 0.0028 | 0.1800 ± 0.0359 | 137.0 ± 1.3 | — |
| Cổng + khung nhìn sạch theo kiểu lỗi (M14) | 0.0062 ± 0.0025 | 0.0750 ± 0.0354 | 0.0016 ± 0.0000 | 0.0066 ± 0.0001 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.000 ± 0.000 | 0.0062 ± 0.0025 | 0.0750 ± 0.0354 | 0.0 ± 0.0 | 0.7322 ± 0.0107 |

### 2.3 null_spike (`l_discount` = NULL) · cấu hình `new_value__type_null_spike` · 20 seed

| Chiến lược | err_mean | err_max | err_mean_scalar | err_max_scalar | staleness_mean | unnecessary_holds | wrong_releases | wrong_unlabeled | stale_unlabeled | hold_precision | hold_recall | hold_f1 | range_coverage | pin_fallback_rate | err_now_mean | err_now_max | bad_unlabeled_or_stale | range_width_rel |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Không làm gì | 0.0003 ± 0.0000 | 0.0010 ± 0.0000 | 0.0002 ± 0.0000 | 0.0007 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 29.9 ± 0.1 | 29.9 ± 0.1 | 0.0 ± 0.0 | — | 0.000 ± 0.000 | 0.000 ± 0.000 | — | — | 0.0003 ± 0.0000 | 0.0010 ± 0.0000 | 29.9 ± 0.1 | — |
| Chỉ cảnh báo | 0.0003 ± 0.0000 | 0.0010 ± 0.0000 | 0.0002 ± 0.0000 | 0.0007 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | — | 0.000 ± 0.000 | 0.000 ± 0.000 | — | — | 0.0003 ± 0.0000 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | — |
| Circuit breaker một điểm | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 0.0003 ± 0.0000 | 0.0015 ± 0.0001 | 3.44 ± 0.00 | 130.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.187 ± 0.001 | 1.000 ± 0.000 | 0.315 ± 0.001 | — | 0.000 ± 0.000 | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 157.0 ± 1.3 | — |
| Circuit breaker từng nhánh | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 0.0003 ± 0.0000 | 0.0015 ± 0.0001 | 0.86 ± 0.00 | 10.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.749 ± 0.003 | 1.000 ± 0.000 | 0.856 ± 0.002 | — | 0.000 ± 0.000 | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 40.0 ± 0.0 | — |
| Chỉ ghim snapshot | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 0.0003 ± 0.0000 | 0.0015 ± 0.0001 | 0.86 ± 0.00 | 10.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.749 ± 0.003 | 1.000 ± 0.000 | 0.856 ± 0.002 | — | 1.000 ± 0.000 | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 40.0 ± 0.0 | — |
| Cổng + loại dòng (drop) | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 0.0003 ± 0.0000 | 0.0015 ± 0.0001 | 0.64 ± 0.00 | 0.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.998 ± 0.003 | 1.000 ± 0.000 | 0.999 ± 0.002 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 30.0 ± 0.0 | 0.0000 ± 0.0000 |
| Cổng + hoàn tác theo cột | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 0.0003 ± 0.0000 | 0.0015 ± 0.0001 | 0.64 ± 0.00 | 0.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.998 ± 0.003 | 1.000 ± 0.000 | 0.999 ± 0.002 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 30.0 ± 0.0 | 0.0000 ± 0.0000 |
| Cổng + hoàn tác theo sự kiện (đề tài) | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 0.0003 ± 0.0000 | 0.0015 ± 0.0001 | 0.64 ± 0.00 | 0.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.998 ± 0.003 | 1.000 ± 0.000 | 0.999 ± 0.002 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 30.0 ± 0.0 | 0.0000 ± 0.0000 |
| Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 0.0003 ± 0.0000 | 0.0015 ± 0.0001 | 0.86 ± 0.00 | 10.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.749 ± 0.003 | 1.000 ± 0.000 | 0.856 ± 0.002 | — | 1.000 ± 0.000 | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 40.0 ± 0.0 | — |
| Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 0.0003 ± 0.0000 | 0.0015 ± 0.0001 | 0.64 ± 0.00 | 0.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.998 ± 0.003 | 1.000 ± 0.000 | 0.999 ± 0.002 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 30.0 ± 0.0 | 0.0000 ± 0.0000 |
| Write-Audit-Publish theo cả bảng (đối chứng, M14) | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 0.0003 ± 0.0000 | 0.0015 ± 0.0001 | 3.01 ± 0.00 | 110.0 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.214 ± 0.001 | 1.000 ± 0.000 | 0.352 ± 0.001 | — | 0.000 ± 0.000 | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 137.0 ± 1.3 | — |
| Cổng + khung nhìn sạch theo kiểu lỗi (M14) | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 0.0003 ± 0.0000 | 0.0015 ± 0.0001 | 0.64 ± 0.00 | 0.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.998 ± 0.003 | 1.000 ± 0.000 | 0.999 ± 0.002 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 30.0 ± 0.0 | 0.0000 ± 0.0000 |

### 2.4 new_value (`l_returnflag` = 'X') · toàn bộ lô 1–30

| Chiến lược | err_mean_all | err_mean_scalar_all | staleness_mean_all | unnecessary_holds_all | wrong_releases_all | wrong_unlabeled_all | stale_unlabeled_all | err_now_mean_all | bad_unlabeled_or_stale_all |
|---|---|---|---|---|---|---|---|---|---|
| Không làm gì | 0.1337 ± 0.0000 | 0.0006 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 50.0 ± 0.0 | 50.0 ± 0.0 | 0.0 ± 0.0 | 0.1337 ± 0.0000 | 50.0 ± 0.0 |
| Chỉ cảnh báo | 0.1337 ± 0.0000 | 0.0006 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.1337 ± 0.0000 | 0.0 ± 0.0 |
| Circuit breaker một điểm | 0.0010 ± 0.0000 | 0.0007 ± 0.0000 | 1.83 ± 0.00 | 110.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0010 ± 0.0000 | 157.0 ± 1.3 |
| Circuit breaker từng nhánh | 0.0010 ± 0.0000 | 0.0007 ± 0.0000 | 0.69 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0010 ± 0.0000 | 60.0 ± 0.0 |
| Chỉ ghim snapshot | 0.0010 ± 0.0000 | 0.0007 ± 0.0000 | 0.69 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0010 ± 0.0000 | 60.0 ± 0.0 |
| Cổng + loại dòng (drop) | 0.0004 ± 0.0000 | 0.0004 ± 0.0000 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0004 ± 0.0000 | 0.0 ± 0.0 |
| Cổng + hoàn tác theo cột | 0.0062 ± 0.0001 | 0.0006 ± 0.0000 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0062 ± 0.0001 | 0.0 ± 0.0 |
| Cổng + hoàn tác theo sự kiện (đề tài) | 0.0005 ± 0.0000 | 0.0006 ± 0.0000 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0005 ± 0.0000 | 0.0 ± 0.0 |
| Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.0005 ± 0.0000 | 0.0006 ± 0.0000 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0005 ± 0.0000 | 0.0 ± 0.0 |
| Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0010 ± 0.0000 | 0.0007 ± 0.0000 | 0.69 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0010 ± 0.0000 | 60.0 ± 0.0 |
| Write-Audit-Publish theo cả bảng (đối chứng, M14) | 0.0010 ± 0.0000 | 0.0007 ± 0.0000 | 1.60 ± 0.00 | 90.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0010 ± 0.0000 | 137.0 ± 1.3 |
| Cổng + khung nhìn sạch theo kiểu lỗi (M14) | 0.0004 ± 0.0000 | 0.0004 ± 0.0000 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0004 ± 0.0000 | 0.0 ± 0.0 |

### 2.5 unit (`l_extendedprice` × 1000) · toàn bộ lô 1–30

| Chiến lược | err_mean_all | err_mean_scalar_all | staleness_mean_all | unnecessary_holds_all | wrong_releases_all | wrong_unlabeled_all | stale_unlabeled_all | err_now_mean_all | bad_unlabeled_or_stale_all |
|---|---|---|---|---|---|---|---|---|---|
| Không làm gì | 0.3077 ± 0.0055 | 0.2574 ± 0.0170 | 0.00 ± 0.00 | 0.0 ± 0.0 | 59.8 ± 0.2 | 59.8 ± 0.2 | 0.0 ± 0.0 | 0.3077 ± 0.0055 | 59.8 ± 0.2 |
| Chỉ cảnh báo | 0.3077 ± 0.0055 | 0.2574 ± 0.0170 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.3077 ± 0.0055 | 0.0 ± 0.0 |
| Circuit breaker một điểm | 0.0065 ± 0.0015 | 0.0010 ± 0.0001 | 1.83 ± 0.00 | 100.2 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0065 ± 0.0015 | 157.0 ± 1.3 |
| Circuit breaker từng nhánh | 0.0065 ± 0.0015 | 0.0010 ± 0.0001 | 0.69 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0065 ± 0.0015 | 57.0 ± 1.3 |
| Chỉ ghim snapshot | 0.0065 ± 0.0015 | 0.0010 ± 0.0001 | 0.69 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0065 ± 0.0015 | 57.0 ± 1.3 |
| Cổng + loại dòng (drop) | 0.0038 ± 0.0014 | 0.0011 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0038 ± 0.0014 | 0.0 ± 0.0 |
| Cổng + hoàn tác theo cột | 0.0033 ± 0.0013 | 0.0009 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0033 ± 0.0013 | 0.0 ± 0.0 |
| Cổng + hoàn tác theo sự kiện (đề tài) | 0.0033 ± 0.0013 | 0.0009 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0033 ± 0.0013 | 0.0 ± 0.0 |
| Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.0033 ± 0.0013 | 0.0009 ± 0.0000 | 0.00 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0033 ± 0.0013 | 0.0 ± 0.0 |
| Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0065 ± 0.0015 | 0.0010 ± 0.0001 | 0.69 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0065 ± 0.0015 | 56.8 ± 1.2 |
| Write-Audit-Publish theo cả bảng (đối chứng, M14) | 0.0065 ± 0.0015 | 0.0010 ± 0.0001 | 1.60 ± 0.00 | 80.2 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0065 ± 0.0015 | 137.0 ± 1.3 |
| Cổng + khung nhìn sạch theo kiểu lỗi (M14) | 0.0033 ± 0.0013 | 0.0009 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0033 ± 0.0013 | 0.0 ± 0.0 |

### 2.6 null_spike (`l_discount` = NULL) · toàn bộ lô 1–30

| Chiến lược | err_mean_all | err_mean_scalar_all | staleness_mean_all | unnecessary_holds_all | wrong_releases_all | wrong_unlabeled_all | stale_unlabeled_all | err_now_mean_all | bad_unlabeled_or_stale_all |
|---|---|---|---|---|---|---|---|---|---|
| Không làm gì | 0.0001 ± 0.0000 | 0.0001 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 29.9 ± 0.1 | 29.9 ± 0.1 | 0.0 ± 0.0 | 0.0001 ± 0.0000 | 29.9 ± 0.1 |
| Chỉ cảnh báo | 0.0001 ± 0.0000 | 0.0001 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0001 ± 0.0000 | 0.0 ± 0.0 |
| Circuit breaker một điểm | 0.0011 ± 0.0001 | 0.0001 ± 0.0000 | 1.83 ± 0.00 | 130.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0011 ± 0.0001 | 157.0 ± 1.3 |
| Circuit breaker từng nhánh | 0.0011 ± 0.0001 | 0.0001 ± 0.0000 | 0.46 ± 0.00 | 10.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0011 ± 0.0001 | 40.0 ± 0.0 |
| Chỉ ghim snapshot | 0.0011 ± 0.0001 | 0.0001 ± 0.0000 | 0.46 ± 0.00 | 10.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0011 ± 0.0001 | 40.0 ± 0.0 |
| Cổng + loại dòng (drop) | 0.0011 ± 0.0001 | 0.0001 ± 0.0000 | 0.34 ± 0.00 | 0.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0011 ± 0.0001 | 30.0 ± 0.0 |
| Cổng + hoàn tác theo cột | 0.0011 ± 0.0001 | 0.0001 ± 0.0000 | 0.34 ± 0.00 | 0.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0011 ± 0.0001 | 30.0 ± 0.0 |
| Cổng + hoàn tác theo sự kiện (đề tài) | 0.0011 ± 0.0001 | 0.0001 ± 0.0000 | 0.34 ± 0.00 | 0.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0011 ± 0.0001 | 30.0 ± 0.0 |
| Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.0011 ± 0.0001 | 0.0001 ± 0.0000 | 0.46 ± 0.00 | 10.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0011 ± 0.0001 | 40.0 ± 0.0 |
| Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0011 ± 0.0001 | 0.0001 ± 0.0000 | 0.34 ± 0.00 | 0.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0011 ± 0.0001 | 30.0 ± 0.0 |
| Write-Audit-Publish theo cả bảng (đối chứng, M14) | 0.0011 ± 0.0001 | 0.0001 ± 0.0000 | 1.60 ± 0.00 | 110.0 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0011 ± 0.0001 | 137.0 ± 1.3 |
| Cổng + khung nhìn sạch theo kiểu lỗi (M14) | 0.0011 ± 0.0001 | 0.0001 ± 0.0000 | 0.34 ± 0.00 | 0.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0011 ± 0.0001 | 30.0 ± 0.0 |

## 2b. Sai số theo chế độ hiển thị (vết từng lô, tham số mặc định)

Chỉ tính các cặp (báo cáo, lô) trong cửa sổ đánh giá của các báo cáo bị ảnh hưởng thật ít nhất một lần (cùng tập với err_mean). Ô dạng `số cặp trung bình mỗi seed · err trung bình`.

### 2b.1 Theo chế độ · new_value (`l_returnflag` = 'X')

| Chiến lược | full | pass | clean | pin | hold | warn |
|---|---|---|---|---|---|---|
| Circuit breaker từng nhánh | 30.0 · 0.0000 | — | — | — | 50.0 · 0.0030 | — |
| Chỉ ghim snapshot | 30.0 · 0.0000 | — | — | 50.0 · 0.0030 | — | — |
| Cổng + loại dòng (drop) | 30.0 · 0.0000 | — | 50.0 · 0.0012 | — | — | — |
| Cổng + hoàn tác theo cột | 30.0 · 0.0000 | — | 50.0 · 0.0186 | — | — | — |
| Cổng + hoàn tác theo sự kiện (đề tài) | 30.0 · 0.0000 | — | 50.0 · 0.0015 | — | — | — |
| Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 30.0 · 0.0000 | — | 50.0 · 0.0015 | — | — | — |
| Ablation: phép thử độ nhạy + pin, không làm sạch | 30.0 · 0.0000 | — | — | 50.0 · 0.0030 | — | — |

### 2b.2 Theo chế độ · unit (`l_extendedprice` × 1000)

| Chiến lược | full | pass | clean | pin | hold | warn |
|---|---|---|---|---|---|---|
| Circuit breaker từng nhánh | 36.0 · 0.0000 | — | — | — | 60.0 · 0.0196 | — |
| Chỉ ghim snapshot | 36.0 · 0.0000 | — | — | 60.0 · 0.0196 | — | — |
| Cổng + loại dòng (drop) | 36.0 · 0.0000 | 0.2 · 0.0000 | 59.8 · 0.0115 | — | — | — |
| Cổng + hoàn tác theo cột | 36.0 · 0.0000 | 0.2 · 0.0000 | 59.8 · 0.0100 | — | — | — |
| Cổng + hoàn tác theo sự kiện (đề tài) | 36.0 · 0.0000 | 0.2 · 0.0000 | 59.8 · 0.0100 | — | — | — |
| Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 36.0 · 0.0000 | — | 60.0 · 0.0100 | — | — | — |
| Ablation: phép thử độ nhạy + pin, không làm sạch | 36.0 · 0.0000 | 0.2 · 0.0000 | — | 59.8 · 0.0197 | — | — |

### 2b.3 Theo chế độ · null_spike (`l_discount` = NULL)

| Chiến lược | full | pass | clean | pin | hold | warn |
|---|---|---|---|---|---|---|
| Circuit breaker từng nhánh | 18.0 · 0.0000 | — | — | — | 30.0 · 0.0033 | — |
| Chỉ ghim snapshot | 18.0 · 0.0000 | — | — | 30.0 · 0.0033 | — | — |
| Cổng + loại dòng (drop) | 18.0 · 0.0000 | — | — | 30.0 · 0.0033 | — | — |
| Cổng + hoàn tác theo cột | 18.0 · 0.0000 | — | — | 30.0 · 0.0033 | — | — |
| Cổng + hoàn tác theo sự kiện (đề tài) | 18.0 · 0.0000 | — | — | 30.0 · 0.0033 | — | — |
| Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 18.0 · 0.0000 | — | — | 30.0 · 0.0033 | — | — |
| Ablation: phép thử độ nhạy + pin, không làm sạch | 18.0 · 0.0000 | — | — | 30.0 · 0.0033 | — | — |

## 2c. Cặp ở chế độ clean đáng ghi lại: sai hơn "không làm gì", hoặc sai số > 0.1

Vết tham số mặc định, mọi lô, mọi seed. Loại "sai hơn nothing": sai số của chiến lược ở chế độ clean lớn hơn sai số của `nothing` trên cùng cặp (báo cáo, lô). Loại "> 0.1": sai số tuyệt đối > 0.1. Ba cột sai số là giá trị lớn nhất trên các cặp được đếm. Đây là đánh đổi của việc làm sạch, không phải lỗi; xem mục 11.

| Phạm vi | Loại | Chiến lược | Số cặp clean | Số cặp được đếm | Sai số lớn nhất | Sai số nothing cùng cặp | Sai số gate_drop cùng cặp | Báo cáo |
|---|---|---|---|---|---|---|---|---|
| new_value | sai hơn nothing | Cổng + loại dòng (drop) | 1200 | 0 | — | — | — | — |
| new_value | sai hơn nothing | Cổng + hoàn tác theo cột | 1200 | 200 | 0.0009 | 0.0000 | 0.0000 | `nonreturned_lines` |
| new_value | sai hơn nothing | Cổng + hoàn tác theo sự kiện (đề tài) | 1200 | 200 | 0.0009 | 0.0000 | 0.0000 | `nonreturned_lines` |
| new_value | > 0.1 | Cổng + loại dòng (drop) | 1200 | 0 | — | — | — | — |
| new_value | > 0.1 | Cổng + hoàn tác theo cột | 1200 | 120 | 0.1194 | 1.0000 | 0.0029 | `q1` |
| new_value | > 0.1 | Cổng + hoàn tác theo sự kiện (đề tài) | 1200 | 0 | — | — | — | — |
| unit | sai hơn nothing | Cổng + loại dòng (drop) | 1195 | 0 | — | — | — | — |
| unit | sai hơn nothing | Cổng + hoàn tác theo cột | 1195 | 0 | — | — | — | — |
| unit | sai hơn nothing | Cổng + hoàn tác theo sự kiện (đề tài) | 1195 | 0 | — | — | — | — |
| unit | > 0.1 | Cổng + loại dòng (drop) | 1195 | 20 | 0.2000 | 1.0000 | 0.2000 | `top10_parts` |
| unit | > 0.1 | Cổng + hoàn tác theo cột | 1195 | 15 | 0.2000 | 1.0000 | 0.2000 | `top10_parts` |
| unit | > 0.1 | Cổng + hoàn tác theo sự kiện (đề tài) | 1195 | 15 | 0.2000 | 1.0000 | 0.2000 | `top10_parts` |
| null_spike | sai hơn nothing | Cổng + loại dòng (drop) | 0 | 0 | — | — | — | — |
| null_spike | sai hơn nothing | Cổng + hoàn tác theo cột | 0 | 0 | — | — | — | — |
| null_spike | sai hơn nothing | Cổng + hoàn tác theo sự kiện (đề tài) | 0 | 0 | — | — | — | — |
| null_spike | > 0.1 | Cổng + loại dòng (drop) | 0 | 0 | — | — | — | — |
| null_spike | > 0.1 | Cổng + hoàn tác theo cột | 0 | 0 | — | — | — | — |
| null_spike | > 0.1 | Cổng + hoàn tác theo sự kiện (đề tài) | 0 | 0 | — | — | — | — |
| mọi cấu hình | sai hơn nothing | Cổng + loại dòng (drop) | 45114 | 1279 | 0.1000 | 0.0029 | 0.1000 | `avg_qty_by_flag`, `nonreturned_lines`, `q1`, `q6`, `return_rate`, `returned_qty`, `rev_by_priority`, `rev_by_shipmode`, `rev_total`, `top10_parts` |
| mọi cấu hình | sai hơn nothing | Cổng + hoàn tác theo cột | 45114 | 3716 | 0.0136 | 0.0029 | 0.0030 | `avg_qty_by_flag`, `nonreturned_lines`, `q1`, `q6`, `return_rate`, `returned_qty`, `rev_by_priority`, `rev_by_shipmode`, `rev_total` |
| mọi cấu hình | sai hơn nothing | Cổng + hoàn tác theo sự kiện (đề tài) | 45114 | 3716 | 0.0050 | 0.0029 | 0.0030 | `avg_qty_by_flag`, `nonreturned_lines`, `q1`, `q6`, `return_rate`, `returned_qty`, `rev_by_priority`, `rev_by_shipmode`, `rev_total` |
| mọi cấu hình | > 0.1 | Cổng + loại dòng (drop) | 45114 | 531 | 0.5000 | 1.0000 | 0.5000 | `top10_parts` |
| mọi cấu hình | > 0.1 | Cổng + hoàn tác theo cột | 45114 | 2775 | 0.6530 | 1.0000 | 0.5000 | `q1`, `top10_parts` |
| mọi cấu hình | > 0.1 | Cổng + hoàn tác theo sự kiện (đề tài) | 45114 | 430 | 0.5000 | 1.0000 | 0.5000 | `top10_parts` |

## 2d. Đối đầu từng cặp: hoàn tác theo sự kiện so với loại dòng và hoàn tác theo cột

Bằng chứng chính cho khung nhìn sạch. Mỗi cặp là (seed, báo cáo, lô) mà **cả** gate_revert_event và chiến lược đối chứng đều ở chế độ clean; gộp mọi cấu hình cùng kiểu drift, tham số replay mặc định, mọi lô. "Tốt hơn" là sai số của gate_revert_event nhỏ hơn đối chứng; bằng nhau theo dung sai §0.7 (`abs(a−b) ≤ 1e-9·max(1, abs(b))`). Hiệu trung bình = sai số gate_revert_event − sai số đối chứng (âm là hoàn tác theo sự kiện tốt hơn). Số cấu hình mỗi kiểu drift: new_value 16, unit 21, null_spike 1.

### 2d.1 gate_revert_event so với loại dòng (gate_drop)

| Kiểu drift | Báo cáo | Số cặp cả hai clean | Sự kiện tốt hơn | Sự kiện kém hơn | Bằng nhau | Hiệu sai số trung bình |
|---|---|---|---|---|---|---|
| new_value | `avg_discount` | 0 | 0 | 0 | 0 | — |
| new_value | `avg_qty_by_flag` | 3581 | 292 | 235 | 3054 | -0.0000 |
| new_value | `late_ship_rate` | 0 | 0 | 0 | 0 | — |
| new_value | `line_count` | 0 | 0 | 0 | 0 | — |
| new_value | `nonreturned_lines` | 3581 | 201 | 3380 | 0 | +0.0009 |
| new_value | `open_lines` | 0 | 0 | 0 | 0 | — |
| new_value | `order_status_mix` | 0 | 0 | 0 | 0 | — |
| new_value | `orders_total` | 0 | 0 | 0 | 0 | — |
| new_value | `q1` | 3581 | 458 | 364 | 2759 | +0.0000 |
| new_value | `q6` | 0 | 0 | 0 | 0 | — |
| new_value | `return_rate` | 3581 | 1 | 3580 | 0 | +0.0008 |
| new_value | `returned_qty` | 3581 | 503 | 0 | 3078 | -0.0000 |
| new_value | `rev_by_priority` | 0 | 0 | 0 | 0 | — |
| new_value | `rev_by_shipmode` | 0 | 0 | 0 | 0 | — |
| new_value | `rev_total` | 3581 | 201 | 3380 | 0 | +0.0009 |
| new_value | `top10_parts` | 0 | 0 | 0 | 0 | — |
| **new_value** | **tổng** | **21486** | **1656** | **10939** | **8891** | **+0.0004** |
| unit | `avg_discount` | 0 | 0 | 0 | 0 | — |
| unit | `avg_qty_by_flag` | 0 | 0 | 0 | 0 | — |
| unit | `late_ship_rate` | 0 | 0 | 0 | 0 | — |
| unit | `line_count` | 0 | 0 | 0 | 0 | — |
| unit | `nonreturned_lines` | 0 | 0 | 0 | 0 | — |
| unit | `open_lines` | 0 | 0 | 0 | 0 | — |
| unit | `order_status_mix` | 0 | 0 | 0 | 0 | — |
| unit | `orders_total` | 0 | 0 | 0 | 0 | — |
| unit | `q1` | 4012 | 3812 | 0 | 200 | -0.0009 |
| unit | `q6` | 3591 | 3591 | 0 | 0 | -0.0010 |
| unit | `return_rate` | 0 | 0 | 0 | 0 | — |
| unit | `returned_qty` | 0 | 0 | 0 | 0 | — |
| unit | `rev_by_priority` | 4012 | 3807 | 0 | 205 | -0.0011 |
| unit | `rev_by_shipmode` | 4012 | 3806 | 0 | 206 | -0.0011 |
| unit | `rev_total` | 4012 | 3812 | 0 | 200 | -0.0010 |
| unit | `top10_parts` | 3989 | 340 | 17 | 3632 | -0.0082 |
| **unit** | **tổng** | **23628** | **19168** | **17** | **4443** | **-0.0022** |
| null_spike | `avg_discount` | 0 | 0 | 0 | 0 | — |
| null_spike | `avg_qty_by_flag` | 0 | 0 | 0 | 0 | — |
| null_spike | `late_ship_rate` | 0 | 0 | 0 | 0 | — |
| null_spike | `line_count` | 0 | 0 | 0 | 0 | — |
| null_spike | `nonreturned_lines` | 0 | 0 | 0 | 0 | — |
| null_spike | `open_lines` | 0 | 0 | 0 | 0 | — |
| null_spike | `order_status_mix` | 0 | 0 | 0 | 0 | — |
| null_spike | `orders_total` | 0 | 0 | 0 | 0 | — |
| null_spike | `q1` | 0 | 0 | 0 | 0 | — |
| null_spike | `q6` | 0 | 0 | 0 | 0 | — |
| null_spike | `return_rate` | 0 | 0 | 0 | 0 | — |
| null_spike | `returned_qty` | 0 | 0 | 0 | 0 | — |
| null_spike | `rev_by_priority` | 0 | 0 | 0 | 0 | — |
| null_spike | `rev_by_shipmode` | 0 | 0 | 0 | 0 | — |
| null_spike | `rev_total` | 0 | 0 | 0 | 0 | — |
| null_spike | `top10_parts` | 0 | 0 | 0 | 0 | — |
| **null_spike** | **tổng** | **0** | **0** | **0** | **0** | **—** |

### 2d.2 gate_revert_event so với hoàn tác theo cột (gate_revert)

| Kiểu drift | Báo cáo | Số cặp cả hai clean | Sự kiện tốt hơn | Sự kiện kém hơn | Bằng nhau | Hiệu sai số trung bình |
|---|---|---|---|---|---|---|
| new_value | `avg_discount` | 0 | 0 | 0 | 0 | — |
| new_value | `avg_qty_by_flag` | 3581 | 0 | 0 | 3581 | +0.0000 |
| new_value | `late_ship_rate` | 0 | 0 | 0 | 0 | — |
| new_value | `line_count` | 0 | 0 | 0 | 0 | — |
| new_value | `nonreturned_lines` | 3581 | 0 | 0 | 3581 | +0.0000 |
| new_value | `open_lines` | 0 | 0 | 0 | 0 | — |
| new_value | `order_status_mix` | 0 | 0 | 0 | 0 | — |
| new_value | `orders_total` | 0 | 0 | 0 | 0 | — |
| new_value | `q1` | 3581 | 3581 | 0 | 0 | -0.1303 |
| new_value | `q6` | 0 | 0 | 0 | 0 | — |
| new_value | `return_rate` | 3581 | 0 | 0 | 3581 | +0.0000 |
| new_value | `returned_qty` | 3581 | 0 | 0 | 3581 | +0.0000 |
| new_value | `rev_by_priority` | 0 | 0 | 0 | 0 | — |
| new_value | `rev_by_shipmode` | 0 | 0 | 0 | 0 | — |
| new_value | `rev_total` | 3581 | 0 | 0 | 3581 | +0.0000 |
| new_value | `top10_parts` | 0 | 0 | 0 | 0 | — |
| **new_value** | **tổng** | **21486** | **3581** | **0** | **17905** | **-0.0217** |
| unit | `avg_discount` | 0 | 0 | 0 | 0 | — |
| unit | `avg_qty_by_flag` | 0 | 0 | 0 | 0 | — |
| unit | `late_ship_rate` | 0 | 0 | 0 | 0 | — |
| unit | `line_count` | 0 | 0 | 0 | 0 | — |
| unit | `nonreturned_lines` | 0 | 0 | 0 | 0 | — |
| unit | `open_lines` | 0 | 0 | 0 | 0 | — |
| unit | `order_status_mix` | 0 | 0 | 0 | 0 | — |
| unit | `orders_total` | 0 | 0 | 0 | 0 | — |
| unit | `q1` | 4012 | 0 | 0 | 4012 | +0.0000 |
| unit | `q6` | 3591 | 0 | 0 | 3591 | +0.0000 |
| unit | `return_rate` | 0 | 0 | 0 | 0 | — |
| unit | `returned_qty` | 0 | 0 | 0 | 0 | — |
| unit | `rev_by_priority` | 4012 | 0 | 0 | 4012 | +0.0000 |
| unit | `rev_by_shipmode` | 4012 | 0 | 0 | 4012 | +0.0000 |
| unit | `rev_total` | 4012 | 0 | 0 | 4012 | +0.0000 |
| unit | `top10_parts` | 3989 | 0 | 0 | 3989 | +0.0000 |
| **unit** | **tổng** | **23628** | **0** | **0** | **23628** | **+0.0000** |
| null_spike | `avg_discount` | 0 | 0 | 0 | 0 | — |
| null_spike | `avg_qty_by_flag` | 0 | 0 | 0 | 0 | — |
| null_spike | `late_ship_rate` | 0 | 0 | 0 | 0 | — |
| null_spike | `line_count` | 0 | 0 | 0 | 0 | — |
| null_spike | `nonreturned_lines` | 0 | 0 | 0 | 0 | — |
| null_spike | `open_lines` | 0 | 0 | 0 | 0 | — |
| null_spike | `order_status_mix` | 0 | 0 | 0 | 0 | — |
| null_spike | `orders_total` | 0 | 0 | 0 | 0 | — |
| null_spike | `q1` | 0 | 0 | 0 | 0 | — |
| null_spike | `q6` | 0 | 0 | 0 | 0 | — |
| null_spike | `return_rate` | 0 | 0 | 0 | 0 | — |
| null_spike | `returned_qty` | 0 | 0 | 0 | 0 | — |
| null_spike | `rev_by_priority` | 0 | 0 | 0 | 0 | — |
| null_spike | `rev_by_shipmode` | 0 | 0 | 0 | 0 | — |
| null_spike | `rev_total` | 0 | 0 | 0 | 0 | — |
| null_spike | `top10_parts` | 0 | 0 | 0 | 0 | — |
| **null_spike** | **tổng** | **0** | **0** | **0** | **0** | **—** |

## 2e. Ablation 2×2: phép thử độ nhạy × khung nhìn sạch

Hai thành phần của gate_revert_event được bật/tắt riêng. **Phép thử giả thuyết** (§8.4): báo cáo mà mọi giả thuyết cho kết quả lệch `full` không quá tau thì `pass` (hiện số mới, có nhãn). **Khung nhìn sạch**: khi phải giữ và điều kiện clean đạt (certainty exact/high, không widespread, phần dư của V_revert_event bằng 0) thì hiện V_revert_event; không thì `pin` về lô start_batch − 1.

|  | Không làm sạch (pin) | Khung nhìn sạch |
|---|---|---|
| Không phép thử | `pin_only` | `lin_clean` |
| Có phép thử | `hyp_pin` | `gate_revert_event` |

Tham số replay khác ở mặc định. Ô dạng `trung bình ± nửa KTC 95%` qua seed; bảng hiệu là hiệu theo cặp seed `A − B` kèm nửa KTC 95% của hiệu (t-Student, n − 1 bậc tự do). `—`: tập tính rỗng (ví dụ err_mean khi không báo cáo nào lệch quá tau).

### 2e.1 new_value · `base_new_value` · tau = 0 · 20 seed

| Chiến lược | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases |
|---|---|---|---|---|---|
| `pin_only` | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 1.29 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 |
| `lin_clean` | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 |
| `hyp_pin` | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 1.29 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 |
| `gate_revert_event` | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 |

**Hiệu theo cặp seed**

| Hiệu | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases |
|---|---|---|---|---|---|
| `lin_clean` − `pin_only` | -0.0010 ± 0.0001 | -0.0002 ± 0.0001 | -1.29 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| `hyp_pin` − `pin_only` | +0.0000 ± 0.0000 | +0.0000 ± 0.0000 | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| `gate_revert_event` − `lin_clean` | +0.0000 ± 0.0000 | +0.0000 ± 0.0000 | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| `gate_revert_event` − `hyp_pin` | -0.0010 ± 0.0001 | -0.0002 ± 0.0001 | -1.29 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |

### 2e.2 new_value · `base_new_value` · tau = 0.01 · 20 seed

| Chiến lược | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases |
|---|---|---|---|---|---|
| `pin_only` | 0.0029 ± 0.0002 | — | 1.29 ± 0.00 | 40.0 ± 0.0 | 0.0 ± 0.0 |
| `lin_clean` | 0.0007 ± 0.0000 | — | 0.00 ± 0.00 | 40.0 ± 0.0 | 0.0 ± 0.0 |
| `hyp_pin` | 0.0029 ± 0.0002 | — | 0.43 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `gate_revert_event` | 0.0007 ± 0.0000 | — | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |

**Hiệu theo cặp seed**

| Hiệu | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases |
|---|---|---|---|---|---|
| `lin_clean` − `pin_only` | -0.0022 ± 0.0002 | — | -1.29 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| `hyp_pin` − `pin_only` | +0.0000 ± 0.0000 | — | -0.86 ± 0.00 | -40.0 ± 0.0 | +0.0 ± 0.0 |
| `gate_revert_event` − `lin_clean` | +0.0000 ± 0.0000 | — | +0.00 ± 0.00 | -40.0 ± 0.0 | +0.0 ± 0.0 |
| `gate_revert_event` − `hyp_pin` | -0.0022 ± 0.0002 | — | -0.43 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |

### 2e.3 unit · `base_unit` · tau = 0 · 20 seed

| Chiến lược | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases |
|---|---|---|---|---|---|
| `pin_only` | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 |
| `lin_clean` | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.00 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 |
| `hyp_pin` | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `gate_revert_event` | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |

**Hiệu theo cặp seed**

| Hiệu | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases |
|---|---|---|---|---|---|
| `lin_clean` − `pin_only` | -0.0060 ± 0.0023 | -0.0003 ± 0.0001 | -1.29 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| `hyp_pin` − `pin_only` | -0.0000 ± 0.0000 | -0.0000 ± 0.0000 | -0.00 ± 0.00 | -0.2 ± 0.2 | +0.0 ± 0.0 |
| `gate_revert_event` − `lin_clean` | +0.0000 ± 0.0000 | +0.0000 ± 0.0000 | +0.00 ± 0.00 | -0.2 ± 0.2 | +0.0 ± 0.0 |
| `gate_revert_event` − `hyp_pin` | -0.0060 ± 0.0023 | -0.0003 ± 0.0001 | -1.29 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |

### 2e.4 unit · `base_unit` · tau = 0.01 · 20 seed

| Chiến lược | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases |
|---|---|---|---|---|---|
| `pin_only` | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 |
| `lin_clean` | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.00 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 |
| `hyp_pin` | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `gate_revert_event` | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |

**Hiệu theo cặp seed**

| Hiệu | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases |
|---|---|---|---|---|---|
| `lin_clean` − `pin_only` | -0.0060 ± 0.0023 | -0.0003 ± 0.0001 | -1.29 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| `hyp_pin` − `pin_only` | -0.0000 ± 0.0000 | -0.0000 ± 0.0000 | -0.00 ± 0.00 | -0.2 ± 0.2 | +0.0 ± 0.0 |
| `gate_revert_event` − `lin_clean` | +0.0000 ± 0.0000 | +0.0000 ± 0.0000 | +0.00 ± 0.00 | -0.2 ± 0.2 | +0.0 ± 0.0 |
| `gate_revert_event` − `hyp_pin` | -0.0060 ± 0.0023 | -0.0003 ± 0.0001 | -1.29 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |

### 2e.5 null_spike · `new_value__type_null_spike` · tau = 0 · 20 seed

| Chiến lược | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases |
|---|---|---|---|---|---|
| `pin_only` | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 | 0.86 ± 0.00 | 10.1 ± 0.1 | 0.0 ± 0.0 |
| `lin_clean` | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 | 0.86 ± 0.00 | 10.1 ± 0.1 | 0.0 ± 0.0 |
| `hyp_pin` | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 | 0.64 ± 0.00 | 0.1 ± 0.1 | 0.0 ± 0.0 |
| `gate_revert_event` | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 | 0.64 ± 0.00 | 0.1 ± 0.1 | 0.0 ± 0.0 |

**Hiệu theo cặp seed**

| Hiệu | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases |
|---|---|---|---|---|---|
| `lin_clean` − `pin_only` | +0.0000 ± 0.0000 | +0.0000 ± 0.0000 | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| `hyp_pin` − `pin_only` | +0.0000 ± 0.0000 | +0.0000 ± 0.0000 | -0.21 ± 0.00 | -10.0 ± 0.0 | +0.0 ± 0.0 |
| `gate_revert_event` − `lin_clean` | +0.0000 ± 0.0000 | +0.0000 ± 0.0000 | -0.21 ± 0.00 | -10.0 ± 0.0 | +0.0 ± 0.0 |
| `gate_revert_event` − `hyp_pin` | +0.0000 ± 0.0000 | +0.0000 ± 0.0000 | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |

### 2e.6 null_spike · `new_value__type_null_spike` · tau = 0.01 · 20 seed

| Chiến lược | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases |
|---|---|---|---|---|---|
| `pin_only` | — | — | 0.86 ± 0.00 | 40.0 ± 0.0 | 0.0 ± 0.0 |
| `lin_clean` | — | — | 0.86 ± 0.00 | 40.0 ± 0.0 | 0.0 ± 0.0 |
| `hyp_pin` | — | — | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `gate_revert_event` | — | — | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |

**Hiệu theo cặp seed**

| Hiệu | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases |
|---|---|---|---|---|---|
| `lin_clean` − `pin_only` | — | — | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| `hyp_pin` − `pin_only` | — | — | -0.86 ± 0.00 | -40.0 ± 0.0 | +0.0 ± 0.0 |
| `gate_revert_event` − `lin_clean` | — | — | -0.86 ± 0.00 | -40.0 ± 0.0 | +0.0 ± 0.0 |
| `gate_revert_event` − `hyp_pin` | — | — | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |

### 2e.7 unit, không sửa · `unit__fix_after_null` · tau = 0 · 20 seed

| Chiến lược | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases |
|---|---|---|---|---|---|
| `pin_only` | 0.0454 ± 0.0065 | 0.0106 ± 0.0004 | 6.94 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 |
| `lin_clean` | 0.0132 ± 0.0035 | 0.0030 ± 0.0000 | 0.00 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 |
| `hyp_pin` | 0.0454 ± 0.0065 | 0.0106 ± 0.0004 | 6.94 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `gate_revert_event` | 0.0132 ± 0.0035 | 0.0030 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |

**Hiệu theo cặp seed**

| Hiệu | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases |
|---|---|---|---|---|---|
| `lin_clean` − `pin_only` | -0.0322 ± 0.0068 | -0.0076 ± 0.0004 | -6.94 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| `hyp_pin` − `pin_only` | -0.0000 ± 0.0000 | -0.0000 ± 0.0000 | -0.00 ± 0.00 | -0.2 ± 0.2 | +0.0 ± 0.0 |
| `gate_revert_event` − `lin_clean` | +0.0000 ± 0.0000 | +0.0000 ± 0.0000 | +0.00 ± 0.00 | -0.2 ± 0.2 | +0.0 ± 0.0 |
| `gate_revert_event` − `hyp_pin` | -0.0322 ± 0.0068 | -0.0076 ± 0.0004 | -6.94 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |

### 2e.8 unit, không sửa · `unit__fix_after_null` · tau = 0.01 · 20 seed

| Chiến lược | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases |
|---|---|---|---|---|---|
| `pin_only` | 0.0454 ± 0.0065 | 0.0106 ± 0.0004 | 6.94 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 |
| `lin_clean` | 0.0132 ± 0.0035 | 0.0030 ± 0.0000 | 0.00 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 |
| `hyp_pin` | 0.0454 ± 0.0065 | 0.0106 ± 0.0004 | 6.94 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `gate_revert_event` | 0.0132 ± 0.0035 | 0.0030 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |

**Hiệu theo cặp seed**

| Hiệu | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases |
|---|---|---|---|---|---|
| `lin_clean` − `pin_only` | -0.0322 ± 0.0068 | -0.0076 ± 0.0004 | -6.94 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| `hyp_pin` − `pin_only` | -0.0000 ± 0.0000 | -0.0000 ± 0.0000 | -0.00 ± 0.00 | -0.2 ± 0.2 | +0.0 ± 0.0 |
| `gate_revert_event` − `lin_clean` | +0.0000 ± 0.0000 | +0.0000 ± 0.0000 | +0.00 ± 0.00 | -0.2 ± 0.2 | +0.0 ± 0.0 |
| `gate_revert_event` − `hyp_pin` | -0.0322 ± 0.0068 | -0.0076 ± 0.0004 | -6.94 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |

## 3. Đọc nhanh (câu theo mẫu, số lấy từ mục 2)
- **new_value (`l_returnflag` = 'X'):** gate_revert_event có err_mean 0.0009 (hoàn tác theo cột: 0.0116), thấp hơn cb_branch (0.0019) và thấp hơn pin_only (0.0019); err_mean_scalar 0.0010 so với 0.0012 của cb_branch (thấp hơn); staleness_mean 0.00 so với 1.29 của cb_branch; unnecessary_holds 10.0 so với 10.0 của cb_branch; wrong_releases 0.0; wrong_unlabeled 0.0; hold_recall 1.000; pin_fallback_rate 0.000.
- **unit (`l_extendedprice` × 1000):** gate_revert_event có err_mean 0.0062 (hoàn tác theo cột: 0.0062), thấp hơn cb_branch (0.0122) và thấp hơn pin_only (0.0122); err_mean_scalar 0.0016 so với 0.0019 của cb_branch (thấp hơn); staleness_mean 0.00 so với 1.29 của cb_branch; unnecessary_holds 0.0 so với 0.2 của cb_branch; wrong_releases 0.0; wrong_unlabeled 0.0; hold_recall 1.000; pin_fallback_rate 0.000.
- **null_spike (`l_discount` = NULL):** gate_revert_event có err_mean 0.0021 (hoàn tác theo cột: 0.0021), bằng cb_branch (0.0021) và bằng pin_only (0.0021); err_mean_scalar 0.0003 so với 0.0003 của cb_branch (bằng); staleness_mean 0.64 so với 0.86 của cb_branch; unnecessary_holds 0.1 so với 10.1 của cb_branch; wrong_releases 0.0; wrong_unlabeled 0.0; hold_recall 1.000; pin_fallback_rate 1.000.

## 4. CH1: giữ không cần thiết theo ngưỡng tau

### 4.1 new_value (`l_returnflag` = 'X')

| Chiến lược | unnecessary_holds, tau=0 | unnecessary_holds, tau=0.01 | unnecessary_holds, tau=0.05 | wrong_releases, tau=0 | wrong_releases, tau=0.01 | wrong_releases, tau=0.05 |
|---|---|---|---|---|---|---|
| Circuit breaker một điểm | 110.0 ± 0.0 | 140.0 ± 0.0 | 140.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Circuit breaker từng nhánh | 10.0 ± 0.0 | 40.0 ± 0.0 | 40.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Chỉ ghim snapshot | 10.0 ± 0.0 | 40.0 ± 0.0 | 40.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + loại dòng (drop) | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + hoàn tác theo cột | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + hoàn tác theo sự kiện (đề tài) | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 10.0 ± 0.0 | 40.0 ± 0.0 | 40.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Ablation: phép thử độ nhạy + pin, không làm sạch | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |

### 4.2 unit (`l_extendedprice` × 1000)

| Chiến lược | unnecessary_holds, tau=0 | unnecessary_holds, tau=0.01 | unnecessary_holds, tau=0.05 | wrong_releases, tau=0 | wrong_releases, tau=0.01 | wrong_releases, tau=0.05 |
|---|---|---|---|---|---|---|
| Circuit breaker một điểm | 100.2 ± 0.2 | 100.2 ± 0.2 | 100.3 ± 0.3 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Circuit breaker từng nhánh | 0.2 ± 0.2 | 0.2 ± 0.2 | 0.3 ± 0.3 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Chỉ ghim snapshot | 0.2 ± 0.2 | 0.2 ± 0.2 | 0.3 ± 0.3 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + loại dòng (drop) | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + hoàn tác theo cột | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + hoàn tác theo sự kiện (đề tài) | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.2 ± 0.2 | 0.2 ± 0.2 | 0.3 ± 0.3 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |

### 4.3 null_spike (`l_discount` = NULL)

| Chiến lược | unnecessary_holds, tau=0 | unnecessary_holds, tau=0.01 | unnecessary_holds, tau=0.05 | wrong_releases, tau=0 | wrong_releases, tau=0.01 | wrong_releases, tau=0.05 |
|---|---|---|---|---|---|---|
| Circuit breaker một điểm | 130.1 ± 0.1 | 160.0 ± 0.0 | 160.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Circuit breaker từng nhánh | 10.1 ± 0.1 | 40.0 ± 0.0 | 40.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Chỉ ghim snapshot | 10.1 ± 0.1 | 40.0 ± 0.0 | 40.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + loại dòng (drop) | 0.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + hoàn tác theo cột | 0.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + hoàn tác theo sự kiện (đề tài) | 0.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 10.1 ± 0.1 | 40.0 ± 0.0 | 40.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Ablation: phép thử độ nhạy + pin, không làm sạch | 0.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |

## 4b. Đường Pareto theo tau (gate_revert_event; cb_branch làm mốc)

Các mức tau 0, 0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1 chỉ được replay ở tổ hợp có mọi tham số khác ở mặc định. Trục sai số dùng `err_mean_fixed` / `err_mean_scalar_fixed`: cùng định nghĩa với err_mean / err_mean_scalar nhưng trên **tập báo cáo cố định** (bị ảnh hưởng thật ít nhất một lần ở tau = 0, cùng seed, cùng cấu hình), nên so được giữa các mức tau; ở tau = 0 hai chỉ số trùng nhau. Trục unnecessary_holds đếm lần giữ báo cáo không lệch đáp án quá tau, tức là "không cần giữ" theo đúng dung sai tau mà chủ báo cáo chọn. cb_branch không dùng tau nên trên hình là một điểm (tau = 0); bảng ghi sai số của nó (không đổi theo tau) và số lần giữ của nó tính theo dung sai tau. Hình: `runs/figures/pareto_tau.png`.

### 4b.1 new_value (`l_returnflag` = 'X')

| tau | unnecessary_holds (gate_revert_event) | err_mean_fixed (gate_revert_event) | err_mean_scalar_fixed (gate_revert_event) | wrong_releases (gate_revert_event) | unnecessary_holds (cb_branch) | err_mean_fixed (cb_branch) | err_mean_scalar_fixed (cb_branch) |
|---|---|---|---|---|---|---|---|
| 0 | 10.0 ± 0.0 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | 10.0 ± 0.0 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 |
| 0.001 | 0.1 ± 0.1 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | 22.4 ± 0.4 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 |
| 0.002 | 0.0 ± 0.0 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | 26.1 ± 0.2 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 |
| 0.005 | 0.0 ± 0.0 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | 40.0 ± 0.0 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 |
| 0.01 | 0.0 ± 0.0 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | 40.0 ± 0.0 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 |
| 0.02 | 0.0 ± 0.0 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | 40.0 ± 0.0 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 |
| 0.05 | 0.0 ± 0.0 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | 40.0 ± 0.0 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 |
| 0.1 | 0.0 ± 0.0 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | 40.0 ± 0.0 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 |

### 4b.2 unit (`l_extendedprice` × 1000)

| tau | unnecessary_holds (gate_revert_event) | err_mean_fixed (gate_revert_event) | err_mean_scalar_fixed (gate_revert_event) | wrong_releases (gate_revert_event) | unnecessary_holds (cb_branch) | err_mean_fixed (cb_branch) | err_mean_scalar_fixed (cb_branch) |
|---|---|---|---|---|---|---|---|
| 0 | 0.0 ± 0.0 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 |
| 0.001 | 0.0 ± 0.0 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 |
| 0.002 | 0.0 ± 0.0 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 |
| 0.005 | 0.0 ± 0.0 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 |
| 0.01 | 0.0 ± 0.0 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 |
| 0.02 | 0.0 ± 0.0 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 |
| 0.05 | 0.0 ± 0.0 | 0.0063 ± 0.0025 | 0.0018 ± 0.0002 | 0.0 ± 0.0 | 0.3 ± 0.3 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 |
| 0.1 | 0.0 ± 0.0 | 0.0066 ± 0.0025 | 0.0027 ± 0.0006 | 0.0 ± 0.0 | 0.8 ± 0.4 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 |

### 4b.3 null_spike (`l_discount` = NULL)

| tau | unnecessary_holds (gate_revert_event) | err_mean_fixed (gate_revert_event) | err_mean_scalar_fixed (gate_revert_event) | wrong_releases (gate_revert_event) | unnecessary_holds (cb_branch) | err_mean_fixed (cb_branch) | err_mean_scalar_fixed (cb_branch) |
|---|---|---|---|---|---|---|---|
| 0 | 0.1 ± 0.1 | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 | 0.0 ± 0.0 | 10.1 ± 0.1 | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 |
| 0.001 | 1.3 ± 1.1 | 0.0012 ± 0.0003 | 0.0002 ± 0.0000 | 0.0 ± 0.0 | 37.5 ± 1.4 | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 |
| 0.002 | 0.0 ± 0.0 | 0.0003 ± 0.0000 | 0.0002 ± 0.0000 | 0.0 ± 0.0 | 40.0 ± 0.0 | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 |
| 0.005 | 0.0 ± 0.0 | 0.0003 ± 0.0000 | 0.0002 ± 0.0000 | 0.0 ± 0.0 | 40.0 ± 0.0 | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 |
| 0.01 | 0.0 ± 0.0 | 0.0003 ± 0.0000 | 0.0002 ± 0.0000 | 0.0 ± 0.0 | 40.0 ± 0.0 | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 |
| 0.02 | 0.0 ± 0.0 | 0.0003 ± 0.0000 | 0.0002 ± 0.0000 | 0.0 ± 0.0 | 40.0 ± 0.0 | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 |
| 0.05 | 0.0 ± 0.0 | 0.0003 ± 0.0000 | 0.0002 ± 0.0000 | 0.0 ± 0.0 | 40.0 ± 0.0 | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 |
| 0.1 | 0.0 ± 0.0 | 0.0003 ± 0.0000 | 0.0002 ± 0.0000 | 0.0 ± 0.0 | 40.0 ± 0.0 | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 |

## 5. CH2: sai số và độ cũ theo thời gian lỗi tồn tại

### 5.1 Theo drift.duration · new_value

| Mức | Chiến lược | Seed | err_mean | err_mean_scalar | err_max | staleness_mean | unnecessary_holds | pin_fallback_rate |
|---|---|---|---|---|---|---|---|---|
| duration = 1 | Circuit breaker từng nhánh | 20 | 0.0010 ± 0.0001 | 0.0006 ± 0.0000 | 0.0098 ± 0.0009 | 0.66 ± 0.00 | 6.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 1 | Chỉ ghim snapshot | 20 | 0.0010 ± 0.0001 | 0.0006 ± 0.0000 | 0.0098 ± 0.0009 | 0.66 ± 0.00 | 6.0 ± 0.0 | 1.000 ± 0.000 |
| duration = 1 | Cổng + loại dòng (drop) | 20 | 0.0002 ± 0.0000 | 0.0002 ± 0.0000 | 0.0005 ± 0.0000 | 0.00 ± 0.00 | 6.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 1 | Cổng + hoàn tác theo cột | 20 | 0.0023 ± 0.0001 | 0.0002 ± 0.0000 | 0.0220 ± 0.0012 | 0.00 ± 0.00 | 6.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 1 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0002 ± 0.0000 | 0.0002 ± 0.0000 | 0.0007 ± 0.0002 | 0.00 ± 0.00 | 6.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 1 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0002 ± 0.0000 | 0.0002 ± 0.0000 | 0.0007 ± 0.0002 | 0.00 ± 0.00 | 6.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 1 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0010 ± 0.0001 | 0.0006 ± 0.0000 | 0.0098 ± 0.0009 | 0.66 ± 0.00 | 6.0 ± 0.0 | 1.000 ± 0.000 |
| duration = 5 (gốc) | Circuit breaker từng nhánh | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0162 ± 0.0011 | 1.29 ± 0.00 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 5 (gốc) | Chỉ ghim snapshot | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0162 ± 0.0011 | 1.29 ± 0.00 | 10.0 ± 0.0 | 1.000 ± 0.000 |
| duration = 5 (gốc) | Cổng + loại dòng (drop) | 20 | 0.0008 ± 0.0000 | 0.0008 ± 0.0000 | 0.0027 ± 0.0000 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 5 (gốc) | Cổng + hoàn tác theo cột | 20 | 0.0116 ± 0.0002 | 0.0010 ± 0.0000 | 0.1103 ± 0.0022 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 5 (gốc) | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0028 ± 0.0001 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 5 (gốc) | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0028 ± 0.0001 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 5 (gốc) | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0162 ± 0.0011 | 1.29 ± 0.00 | 10.0 ± 0.0 | 1.000 ± 0.000 |
| duration = 20 | Circuit breaker từng nhánh | 20 | 0.0057 ± 0.0002 | 0.0037 ± 0.0002 | 0.0402 ± 0.0017 | 3.93 ± 0.00 | 25.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 20 | Chỉ ghim snapshot | 20 | 0.0057 ± 0.0002 | 0.0037 ± 0.0002 | 0.0402 ± 0.0017 | 3.93 ± 0.00 | 25.0 ± 0.0 | 1.000 ± 0.000 |
| duration = 20 | Cổng + loại dòng (drop) | 20 | 0.0030 ± 0.0000 | 0.0032 ± 0.0000 | 0.0109 ± 0.0001 | 0.00 ± 0.00 | 25.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 20 | Cổng + hoàn tác theo cột | 20 | 0.0470 ± 0.0005 | 0.0042 ± 0.0000 | 0.4477 ± 0.0055 | 0.00 ± 0.00 | 25.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 20 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0036 ± 0.0000 | 0.0042 ± 0.0000 | 0.0109 ± 0.0001 | 0.00 ± 0.00 | 25.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 20 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0036 ± 0.0000 | 0.0042 ± 0.0000 | 0.0109 ± 0.0001 | 0.00 ± 0.00 | 25.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 20 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0057 ± 0.0002 | 0.0037 ± 0.0002 | 0.0402 ± 0.0017 | 3.93 ± 0.00 | 25.0 ± 0.0 | 1.000 ± 0.000 |

### 5.2 Theo drift.duration · unit

| Mức | Chiến lược | Seed | err_mean | err_mean_scalar | err_max | staleness_mean | unnecessary_holds | pin_fallback_rate |
|---|---|---|---|---|---|---|---|---|
| duration = 1 | Circuit breaker từng nhánh | 20 | 0.0066 ± 0.0022 | 0.0008 ± 0.0002 | 0.1165 ± 0.0370 | 0.66 ± 0.00 | 1.5 ± 1.2 | 0.000 ± 0.000 |
| duration = 1 | Chỉ ghim snapshot | 20 | 0.0066 ± 0.0022 | 0.0008 ± 0.0002 | 0.1165 ± 0.0370 | 0.66 ± 0.00 | 1.5 ± 1.2 | 1.000 ± 0.000 |
| duration = 1 | Cổng + loại dòng (drop) | 20 | 0.0014 ± 0.0011 | 0.0005 ± 0.0001 | 0.0168 ± 0.0168 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 1 | Cổng + hoàn tác theo cột | 20 | 0.0013 ± 0.0011 | 0.0004 ± 0.0001 | 0.0167 ± 0.0168 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 1 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0013 ± 0.0011 | 0.0004 ± 0.0001 | 0.0167 ± 0.0168 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 1 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0013 ± 0.0011 | 0.0004 ± 0.0001 | 0.0167 ± 0.0168 | 0.00 ± 0.00 | 1.5 ± 1.2 | 0.000 ± 0.000 |
| duration = 1 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0066 ± 0.0022 | 0.0008 ± 0.0002 | 0.1165 ± 0.0370 | 0.63 ± 0.02 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| duration = 5 (gốc) | Circuit breaker từng nhánh | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.1800 ± 0.0359 | 1.29 ± 0.00 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| duration = 5 (gốc) | Chỉ ghim snapshot | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.1800 ± 0.0359 | 1.29 ± 0.00 | 0.2 ± 0.2 | 1.000 ± 0.000 |
| duration = 5 (gốc) | Cổng + loại dòng (drop) | 20 | 0.0071 ± 0.0027 | 0.0020 ± 0.0001 | 0.0848 ± 0.0368 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 5 (gốc) | Cổng + hoàn tác theo cột | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0750 ± 0.0354 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 5 (gốc) | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0750 ± 0.0354 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 5 (gốc) | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0750 ± 0.0354 | 0.00 ± 0.00 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| duration = 5 (gốc) | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.1800 ± 0.0359 | 1.29 ± 0.00 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| duration = 20 | Circuit breaker từng nhánh | 20 | 0.0286 ± 0.0047 | 0.0060 ± 0.0003 | 0.3000 ± 0.0662 | 3.93 ± 0.00 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| duration = 20 | Chỉ ghim snapshot | 20 | 0.0286 ± 0.0047 | 0.0060 ± 0.0003 | 0.3000 ± 0.0662 | 3.93 ± 0.00 | 0.2 ± 0.2 | 1.000 ± 0.000 |
| duration = 20 | Cổng + loại dòng (drop) | 20 | 0.0273 ± 0.0035 | 0.0081 ± 0.0001 | 0.2600 ± 0.0513 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 20 | Cổng + hoàn tác theo cột | 20 | 0.0251 ± 0.0041 | 0.0065 ± 0.0000 | 0.2550 ± 0.0536 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 20 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0251 ± 0.0041 | 0.0065 ± 0.0000 | 0.2550 ± 0.0536 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 20 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0251 ± 0.0041 | 0.0065 ± 0.0000 | 0.2550 ± 0.0536 | 0.00 ± 0.00 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| duration = 20 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0286 ± 0.0047 | 0.0060 ± 0.0003 | 0.3000 ± 0.0662 | 3.93 ± 0.00 | 0.0 ± 0.0 | 1.000 ± 0.000 |

### 5.3 Theo drift.fix_after (đội nguồn sửa sau bao nhiêu lô) · new_value

| Mức | Chiến lược | Seed | err_mean | err_mean_scalar | err_max | staleness_mean | unnecessary_holds | pin_fallback_rate |
|---|---|---|---|---|---|---|---|---|
| fix_after = 2 | Circuit breaker từng nhánh | 20 | 0.0012 ± 0.0001 | 0.0008 ± 0.0000 | 0.0117 ± 0.0009 | 0.81 ± 0.00 | 7.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 2 | Chỉ ghim snapshot | 20 | 0.0012 ± 0.0001 | 0.0008 ± 0.0000 | 0.0117 ± 0.0009 | 0.81 ± 0.00 | 7.0 ± 0.0 | 1.000 ± 0.000 |
| fix_after = 2 | Cổng + loại dòng (drop) | 20 | 0.0006 ± 0.0000 | 0.0006 ± 0.0000 | 0.0027 ± 0.0000 | 0.00 ± 0.00 | 7.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 2 | Cổng + hoàn tác theo cột | 20 | 0.0089 ± 0.0002 | 0.0008 ± 0.0000 | 0.1101 ± 0.0022 | 0.00 ± 0.00 | 7.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 2 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0007 ± 0.0000 | 0.0008 ± 0.0000 | 0.0028 ± 0.0001 | 0.00 ± 0.00 | 7.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 2 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0007 ± 0.0000 | 0.0008 ± 0.0000 | 0.0028 ± 0.0001 | 0.00 ± 0.00 | 7.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 2 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0012 ± 0.0001 | 0.0008 ± 0.0000 | 0.0117 ± 0.0009 | 0.81 ± 0.00 | 7.0 ± 0.0 | 1.000 ± 0.000 |
| fix_after = 5 (gốc) | Circuit breaker từng nhánh | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0162 ± 0.0011 | 1.29 ± 0.00 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 5 (gốc) | Chỉ ghim snapshot | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0162 ± 0.0011 | 1.29 ± 0.00 | 10.0 ± 0.0 | 1.000 ± 0.000 |
| fix_after = 5 (gốc) | Cổng + loại dòng (drop) | 20 | 0.0008 ± 0.0000 | 0.0008 ± 0.0000 | 0.0027 ± 0.0000 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 5 (gốc) | Cổng + hoàn tác theo cột | 20 | 0.0116 ± 0.0002 | 0.0010 ± 0.0000 | 0.1103 ± 0.0022 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 5 (gốc) | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0028 ± 0.0001 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 5 (gốc) | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0028 ± 0.0001 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 5 (gốc) | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0162 ± 0.0011 | 1.29 ± 0.00 | 10.0 ± 0.0 | 1.000 ± 0.000 |
| fix_after = 20 | Circuit breaker từng nhánh | 20 | 0.0057 ± 0.0002 | 0.0037 ± 0.0002 | 0.0402 ± 0.0017 | 3.93 ± 0.00 | 25.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 20 | Chỉ ghim snapshot | 20 | 0.0057 ± 0.0002 | 0.0037 ± 0.0002 | 0.0402 ± 0.0017 | 3.93 ± 0.00 | 25.0 ± 0.0 | 1.000 ± 0.000 |
| fix_after = 20 | Cổng + loại dòng (drop) | 20 | 0.0011 ± 0.0000 | 0.0012 ± 0.0000 | 0.0027 ± 0.0000 | 0.00 ± 0.00 | 25.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 20 | Cổng + hoàn tác theo cột | 20 | 0.0173 ± 0.0003 | 0.0015 ± 0.0000 | 0.1112 ± 0.0023 | 0.00 ± 0.00 | 25.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 20 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0013 ± 0.0000 | 0.0015 ± 0.0000 | 0.0028 ± 0.0001 | 0.00 ± 0.00 | 25.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 20 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0013 ± 0.0000 | 0.0015 ± 0.0000 | 0.0028 ± 0.0001 | 0.00 ± 0.00 | 25.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 20 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0057 ± 0.0002 | 0.0037 ± 0.0002 | 0.0402 ± 0.0017 | 3.93 ± 0.00 | 25.0 ± 0.0 | 1.000 ± 0.000 |
| fix_after = null (không sửa) | Circuit breaker từng nhánh | 20 | 0.0100 ± 0.0002 | 0.0065 ± 0.0002 | 0.0588 ± 0.0024 | 6.94 ± 0.00 | 36.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = null (không sửa) | Chỉ ghim snapshot | 20 | 0.0100 ± 0.0002 | 0.0065 ± 0.0002 | 0.0588 ± 0.0024 | 6.94 ± 0.00 | 36.0 ± 0.0 | 1.000 ± 0.000 |
| fix_after = null (không sửa) | Cổng + loại dòng (drop) | 20 | 0.0014 ± 0.0000 | 0.0015 ± 0.0000 | 0.0027 ± 0.0000 | 0.00 ± 0.00 | 36.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = null (không sửa) | Cổng + hoàn tác theo cột | 20 | 0.0221 ± 0.0004 | 0.0020 ± 0.0000 | 0.1119 ± 0.0023 | 0.00 ± 0.00 | 36.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = null (không sửa) | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0017 ± 0.0000 | 0.0020 ± 0.0000 | 0.0028 ± 0.0001 | 0.00 ± 0.00 | 36.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = null (không sửa) | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0017 ± 0.0000 | 0.0020 ± 0.0000 | 0.0028 ± 0.0001 | 0.00 ± 0.00 | 36.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = null (không sửa) | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0100 ± 0.0002 | 0.0065 ± 0.0002 | 0.0588 ± 0.0024 | 6.94 ± 0.00 | 36.0 ± 0.0 | 1.000 ± 0.000 |

### 5.4 Theo drift.fix_after (đội nguồn sửa sau bao nhiêu lô) · unit

| Mức | Chiến lược | Seed | err_mean | err_mean_scalar | err_max | staleness_mean | unnecessary_holds | pin_fallback_rate |
|---|---|---|---|---|---|---|---|---|
| fix_after = 2 | Circuit breaker từng nhánh | 20 | 0.0078 ± 0.0024 | 0.0012 ± 0.0001 | 0.1361 ± 0.0371 | 0.81 ± 0.00 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| fix_after = 2 | Chỉ ghim snapshot | 20 | 0.0078 ± 0.0024 | 0.0012 ± 0.0001 | 0.1361 ± 0.0371 | 0.81 ± 0.00 | 0.2 ± 0.2 | 1.000 ± 0.000 |
| fix_after = 2 | Cổng + loại dòng (drop) | 20 | 0.0057 ± 0.0021 | 0.0016 ± 0.0000 | 0.0754 ± 0.0352 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 2 | Cổng + hoàn tác theo cột | 20 | 0.0050 ± 0.0020 | 0.0013 ± 0.0000 | 0.0655 ± 0.0332 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 2 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0050 ± 0.0020 | 0.0013 ± 0.0000 | 0.0655 ± 0.0332 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 2 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0050 ± 0.0020 | 0.0013 ± 0.0000 | 0.0655 ± 0.0332 | 0.00 ± 0.00 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| fix_after = 2 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0078 ± 0.0024 | 0.0012 ± 0.0001 | 0.1361 ± 0.0371 | 0.81 ± 0.00 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| fix_after = 5 (gốc) | Circuit breaker từng nhánh | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.1800 ± 0.0359 | 1.29 ± 0.00 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| fix_after = 5 (gốc) | Chỉ ghim snapshot | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.1800 ± 0.0359 | 1.29 ± 0.00 | 0.2 ± 0.2 | 1.000 ± 0.000 |
| fix_after = 5 (gốc) | Cổng + loại dòng (drop) | 20 | 0.0071 ± 0.0027 | 0.0020 ± 0.0001 | 0.0848 ± 0.0368 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 5 (gốc) | Cổng + hoàn tác theo cột | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0750 ± 0.0354 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 5 (gốc) | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0750 ± 0.0354 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 5 (gốc) | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0750 ± 0.0354 | 0.00 ± 0.00 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| fix_after = 5 (gốc) | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.1800 ± 0.0359 | 1.29 ± 0.00 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| fix_after = 20 | Circuit breaker từng nhánh | 20 | 0.0286 ± 0.0047 | 0.0060 ± 0.0003 | 0.3000 ± 0.0662 | 3.93 ± 0.00 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| fix_after = 20 | Chỉ ghim snapshot | 20 | 0.0286 ± 0.0047 | 0.0060 ± 0.0003 | 0.3000 ± 0.0662 | 3.93 ± 0.00 | 0.2 ± 0.2 | 1.000 ± 0.000 |
| fix_after = 20 | Cổng + loại dòng (drop) | 20 | 0.0118 ± 0.0030 | 0.0030 ± 0.0001 | 0.1266 ± 0.0321 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 20 | Cổng + hoàn tác theo cột | 20 | 0.0104 ± 0.0031 | 0.0024 ± 0.0000 | 0.1170 ± 0.0334 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 20 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0104 ± 0.0031 | 0.0024 ± 0.0000 | 0.1170 ± 0.0334 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = 20 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0104 ± 0.0031 | 0.0024 ± 0.0000 | 0.1170 ± 0.0334 | 0.00 ± 0.00 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| fix_after = 20 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0286 ± 0.0047 | 0.0060 ± 0.0003 | 0.3000 ± 0.0662 | 3.93 ± 0.00 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| fix_after = null (không sửa) | Circuit breaker từng nhánh | 20 | 0.0454 ± 0.0065 | 0.0106 ± 0.0004 | 0.3700 ± 0.0550 | 6.94 ± 0.00 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| fix_after = null (không sửa) | Chỉ ghim snapshot | 20 | 0.0454 ± 0.0065 | 0.0106 ± 0.0004 | 0.3700 ± 0.0550 | 6.94 ± 0.00 | 0.2 ± 0.2 | 1.000 ± 0.000 |
| fix_after = null (không sửa) | Cổng + loại dòng (drop) | 20 | 0.0149 ± 0.0034 | 0.0037 ± 0.0001 | 0.1555 ± 0.0315 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = null (không sửa) | Cổng + hoàn tác theo cột | 20 | 0.0132 ± 0.0035 | 0.0030 ± 0.0000 | 0.1410 ± 0.0344 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = null (không sửa) | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0132 ± 0.0035 | 0.0030 ± 0.0000 | 0.1410 ± 0.0344 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| fix_after = null (không sửa) | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0132 ± 0.0035 | 0.0030 ± 0.0000 | 0.1410 ± 0.0344 | 0.00 ± 0.00 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| fix_after = null (không sửa) | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0454 ± 0.0065 | 0.0106 ± 0.0004 | 0.3700 ± 0.0550 | 6.94 ± 0.00 | 0.0 ± 0.0 | 1.000 ± 0.000 |

### 5.5 Ba cách làm sạch theo update_frac (CH2c): loại dòng, hoàn tác theo cột, theo sự kiện

| Drift | update_frac | Seed | err_mean gate_drop | err_mean gate_revert | err_mean gate_revert_event | drop − theo cột | drop − theo sự kiện |
|---|---|---|---|---|---|---|---|
| new_value | 0.3 (gốc) | 20 | 0.0008 ± 0.0000 | 0.0116 ± 0.0002 | 0.0009 ± 0.0000 | -0.0109 | -0.0002 |
| new_value | 0.7 | 20 | 0.0039 ± 0.0000 | 0.0655 ± 0.0006 | 0.0048 ± 0.0000 | -0.0615 | -0.0008 |
| unit | 0.0 | 20 | 0.0108 ± 0.0036 | 0.0108 ± 0.0036 | 0.0108 ± 0.0036 | 0.0000 | 0.0000 |
| unit | 0.3 (gốc) | 20 | 0.0071 ± 0.0027 | 0.0062 ± 0.0025 | 0.0062 ± 0.0025 | 0.0009 | 0.0009 |
| unit | 0.7 | 20 | 0.0125 ± 0.0025 | 0.0080 ± 0.0019 | 0.0080 ± 0.0019 | 0.0045 | 0.0045 |

### 5.6 Theo drift.rate · new_value

| Mức | Chiến lược | Seed | err_mean | err_mean_scalar | unnecessary_holds | wrong_releases | pin_fallback_rate |
|---|---|---|---|---|---|---|---|
| rate = 0.1 | Circuit breaker từng nhánh | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.1 | Cổng + hoàn tác theo cột | 20 | 0.0011 ± 0.0001 | 0.0001 ± 0.0000 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.1 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0001 ± 0.0000 | 0.0001 ± 0.0000 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.1 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0001 ± 0.0000 | 0.0001 ± 0.0000 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.1 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 10.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| rate = 0.5 | Circuit breaker từng nhánh | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.5 | Cổng + hoàn tác theo cột | 20 | 0.0059 ± 0.0002 | 0.0005 ± 0.0000 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.5 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0005 ± 0.0000 | 0.0005 ± 0.0000 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.5 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0005 ± 0.0000 | 0.0005 ± 0.0000 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.5 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 10.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| rate = 1.0 (gốc) | Circuit breaker từng nhánh | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 1.0 (gốc) | Cổng + hoàn tác theo cột | 20 | 0.0116 ± 0.0002 | 0.0010 ± 0.0000 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 1.0 (gốc) | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 1.0 (gốc) | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 1.0 (gốc) | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 10.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |

### 5.7 Theo drift.rate · unit

| Mức | Chiến lược | Seed | err_mean | err_mean_scalar | unnecessary_holds | wrong_releases | pin_fallback_rate |
|---|---|---|---|---|---|---|---|
| rate = 0.1 | Circuit breaker từng nhánh | 20 | 0.0129 ± 0.0029 | 0.0014 ± 0.0004 | 4.8 ± 2.1 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.1 | Cổng + hoàn tác theo cột | 20 | 0.0014 ± 0.0011 | 0.0002 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.1 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0014 ± 0.0011 | 0.0002 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.1 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0014 ± 0.0011 | 0.0002 ± 0.0000 | 4.8 ± 2.1 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.1 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0129 ± 0.0029 | 0.0013 ± 0.0004 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| rate = 0.5 | Circuit breaker từng nhánh | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.7 ± 0.3 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.5 | Cổng + hoàn tác theo cột | 20 | 0.0041 ± 0.0022 | 0.0008 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.5 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0041 ± 0.0022 | 0.0008 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.5 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0041 ± 0.0022 | 0.0008 ± 0.0000 | 0.7 ± 0.3 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.5 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| rate = 1.0 (gốc) | Circuit breaker từng nhánh | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 1.0 (gốc) | Cổng + hoàn tác theo cột | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 1.0 (gốc) | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 1.0 (gốc) | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 1.0 (gốc) | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |

### 5.8 Theo hệ số đổi đơn vị · unit

| Mức | Chiến lược | Seed | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases | pin_fallback_rate |
|---|---|---|---|---|---|---|---|---|
| factor = 1.1 | Circuit breaker từng nhánh | 20 | 0.0058 ± 0.0029 | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 8.9 ± 1.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| factor = 1.1 | Chỉ ghim snapshot | 20 | 0.0058 ± 0.0029 | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 8.9 ± 1.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| factor = 1.1 | Cổng + hoàn tác theo cột | 20 | 0.0040 ± 0.0017 | 0.0019 ± 0.0001 | 1.11 ± 0.03 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| factor = 1.1 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0040 ± 0.0017 | 0.0019 ± 0.0001 | 1.11 ± 0.03 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| factor = 1.1 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0058 ± 0.0029 | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 8.9 ± 1.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| factor = 1.1 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0040 ± 0.0017 | 0.0019 ± 0.0001 | 1.11 ± 0.03 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| factor = 2 | Circuit breaker từng nhánh | 20 | 0.0117 ± 0.0031 | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 3.4 ± 1.7 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| factor = 2 | Chỉ ghim snapshot | 20 | 0.0117 ± 0.0031 | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 3.4 ± 1.7 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| factor = 2 | Cổng + hoàn tác theo cột | 20 | 0.0101 ± 0.0029 | 0.0019 ± 0.0001 | 1.23 ± 0.04 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| factor = 2 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0101 ± 0.0029 | 0.0019 ± 0.0001 | 1.23 ± 0.04 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| factor = 2 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0117 ± 0.0031 | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 3.4 ± 1.7 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| factor = 2 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0101 ± 0.0029 | 0.0019 ± 0.0001 | 1.23 ± 0.04 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| factor = 10 | Circuit breaker từng nhánh | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| factor = 10 | Chỉ ghim snapshot | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| factor = 10 | Cổng + hoàn tác theo cột | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| factor = 10 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| factor = 10 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.00 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| factor = 10 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| factor = 1000 (gốc) | Circuit breaker từng nhánh | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| factor = 1000 (gốc) | Chỉ ghim snapshot | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| factor = 1000 (gốc) | Cổng + hoàn tác theo cột | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| factor = 1000 (gốc) | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| factor = 1000 (gốc) | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.00 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| factor = 1000 (gốc) | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |

### 5.9 Theo refresh_every (replay)

| Drift | refresh_every | Chiến lược | err_mean | staleness_mean | wrong_unlabeled | stale_unlabeled |
|---|---|---|---|---|---|---|
| new_value | 1 | Không làm gì | 0.2506 ± 0.0000 | 0.00 ± 0.00 | 50.0 ± 0.0 | 0.0 ± 0.0 |
| new_value | 1 | Circuit breaker từng nhánh | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| new_value | 1 | Cổng + hoàn tác theo sự kiện (đề tài) | 0.0009 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| new_value | 1 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.0009 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| new_value | 1 | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| new_value | 3 | Không làm gì | 0.2257 ± 0.0000 | 1.00 ± 0.00 | 45.0 ± 0.0 | 139.8 ± 1.1 |
| new_value | 3 | Circuit breaker từng nhánh | 0.0024 ± 0.0001 | 2.27 ± 0.00 | 0.0 ± 0.0 | 133.8 ± 1.1 |
| new_value | 3 | Cổng + hoàn tác theo sự kiện (đề tài) | 0.0011 ± 0.0000 | 1.00 ± 0.00 | 0.0 ± 0.0 | 133.8 ± 1.1 |
| new_value | 3 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.0011 ± 0.0000 | 1.00 ± 0.00 | 0.0 ± 0.0 | 133.8 ± 1.1 |
| new_value | 3 | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0024 ± 0.0001 | 2.27 ± 0.00 | 0.0 ± 0.0 | 133.8 ± 1.1 |
| new_value | 6 | Không làm gì | 0.3008 ± 0.0000 | 2.50 ± 0.00 | 60.0 ± 0.0 | 152.8 ± 1.3 |
| new_value | 6 | Circuit breaker từng nhánh | 0.0049 ± 0.0002 | 5.03 ± 0.00 | 0.0 ± 0.0 | 142.8 ± 1.3 |
| new_value | 6 | Cổng + hoàn tác theo sự kiện (đề tài) | 0.0016 ± 0.0001 | 2.50 ± 0.00 | 0.0 ± 0.0 | 142.8 ± 1.3 |
| new_value | 6 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.0016 ± 0.0001 | 2.50 ± 0.00 | 0.0 ± 0.0 | 142.8 ± 1.3 |
| new_value | 6 | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0038 ± 0.0001 | 4.19 ± 0.00 | 0.0 ± 0.0 | 142.8 ± 1.3 |
| unit | 1 | Không làm gì | 0.5770 ± 0.0104 | 0.00 ± 0.00 | 59.8 ± 0.2 | 0.0 ± 0.0 |
| unit | 1 | Circuit breaker từng nhánh | 0.0122 ± 0.0028 | 1.29 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| unit | 1 | Cổng + hoàn tác theo sự kiện (đề tài) | 0.0062 ± 0.0025 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| unit | 1 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.0062 ± 0.0025 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| unit | 1 | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0122 ± 0.0028 | 1.29 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| unit | 3 | Không làm gì | 0.5270 ± 0.0105 | 1.00 ± 0.00 | 54.0 ± 0.0 | 137.1 ± 0.7 |
| unit | 3 | Circuit breaker từng nhánh | 0.0165 ± 0.0031 | 2.27 ± 0.00 | 0.0 ± 0.0 | 137.1 ± 0.7 |
| unit | 3 | Cổng + hoàn tác theo sự kiện (đề tài) | 0.0112 ± 0.0026 | 1.00 ± 0.00 | 0.0 ± 0.0 | 137.1 ± 0.7 |
| unit | 3 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.0112 ± 0.0026 | 1.00 ± 0.00 | 0.0 ± 0.0 | 137.1 ± 0.7 |
| unit | 3 | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0165 ± 0.0031 | 2.27 ± 0.00 | 0.0 ± 0.0 | 137.1 ± 0.7 |
| unit | 6 | Không làm gì | 0.6981 ± 0.0140 | 2.50 ± 0.00 | 72.0 ± 0.0 | 146.9 ± 0.4 |
| unit | 6 | Circuit breaker từng nhánh | 0.0284 ± 0.0044 | 5.03 ± 0.00 | 0.0 ± 0.0 | 146.9 ± 0.4 |
| unit | 6 | Cổng + hoàn tác theo sự kiện (đề tài) | 0.0166 ± 0.0035 | 2.50 ± 0.00 | 0.0 ± 0.0 | 146.9 ± 0.4 |
| unit | 6 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.0166 ± 0.0035 | 2.50 ± 0.00 | 0.0 ± 0.0 | 146.9 ± 0.4 |
| unit | 6 | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0238 ± 0.0039 | 4.19 ± 0.00 | 0.0 ± 0.0 | 146.9 ± 0.4 |

### 5.10 Theo hạn giữ max_hold (replay, áp như nhau cho mọi chiến lược có giữ)

| Drift | max_hold | Chiến lược | err_mean | err_mean_scalar | staleness_mean | wrong_releases | wrong_unlabeled | hold_recall |
|---|---|---|---|---|---|---|---|---|
| new_value | None | Circuit breaker một điểm | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 3.44 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| new_value | None | Circuit breaker từng nhánh | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 1.29 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| new_value | None | Chỉ ghim snapshot | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 1.29 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| new_value | None | Cổng + loại dòng (drop) | 0.0008 ± 0.0000 | 0.0008 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| new_value | None | Cổng + hoàn tác theo cột | 0.0116 ± 0.0002 | 0.0010 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| new_value | None | Cổng + hoàn tác theo sự kiện (đề tài) | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| new_value | None | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| new_value | None | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 1.29 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| new_value | 3 | Circuit breaker một điểm | 0.1758 ± 0.0000 | 0.0010 ± 0.0000 | 0.38 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.300 ± 0.000 |
| new_value | 3 | Circuit breaker từng nhánh | 0.1758 ± 0.0000 | 0.0010 ± 0.0000 | 0.14 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.300 ± 0.000 |
| new_value | 3 | Chỉ ghim snapshot | 0.1758 ± 0.0000 | 0.0010 ± 0.0000 | 0.14 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.300 ± 0.000 |
| new_value | 3 | Cổng + loại dòng (drop) | 0.1756 ± 0.0000 | 0.0010 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.300 ± 0.000 |
| new_value | 3 | Cổng + hoàn tác theo cột | 0.1773 ± 0.0001 | 0.0010 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.300 ± 0.000 |
| new_value | 3 | Cổng + hoàn tác theo sự kiện (đề tài) | 0.1757 ± 0.0000 | 0.0010 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.300 ± 0.000 |
| new_value | 3 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.1757 ± 0.0000 | 0.0010 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.300 ± 0.000 |
| new_value | 3 | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.1758 ± 0.0000 | 0.0010 ± 0.0000 | 0.14 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.300 ± 0.000 |
| new_value | 8 | Circuit breaker một điểm | 0.0514 ± 0.0001 | 0.0011 ± 0.0000 | 2.25 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.800 ± 0.000 |
| new_value | 8 | Circuit breaker từng nhánh | 0.0514 ± 0.0001 | 0.0011 ± 0.0000 | 0.84 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.800 ± 0.000 |
| new_value | 8 | Chỉ ghim snapshot | 0.0514 ± 0.0001 | 0.0011 ± 0.0000 | 0.84 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.800 ± 0.000 |
| new_value | 8 | Cổng + loại dòng (drop) | 0.0507 ± 0.0000 | 0.0008 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.800 ± 0.000 |
| new_value | 8 | Cổng + hoàn tác theo cột | 0.0589 ± 0.0002 | 0.0010 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.800 ± 0.000 |
| new_value | 8 | Cổng + hoàn tác theo sự kiện (đề tài) | 0.0508 ± 0.0000 | 0.0010 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.800 ± 0.000 |
| new_value | 8 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.0508 ± 0.0000 | 0.0010 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.800 ± 0.000 |
| new_value | 8 | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0514 ± 0.0001 | 0.0011 ± 0.0000 | 0.84 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.800 ± 0.000 |
| unit | None | Circuit breaker một điểm | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 3.44 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| unit | None | Circuit breaker từng nhánh | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| unit | None | Chỉ ghim snapshot | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| unit | None | Cổng + loại dòng (drop) | 0.0071 ± 0.0027 | 0.0020 ± 0.0001 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| unit | None | Cổng + hoàn tác theo cột | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| unit | None | Cổng + hoàn tác theo sự kiện (đề tài) | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| unit | None | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| unit | None | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 1.29 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| unit | 3 | Circuit breaker một điểm | 0.4128 ± 0.0085 | 0.3602 ± 0.0255 | 0.38 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.297 ± 0.002 |
| unit | 3 | Circuit breaker từng nhánh | 0.4128 ± 0.0085 | 0.3602 ± 0.0255 | 0.14 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.297 ± 0.002 |
| unit | 3 | Chỉ ghim snapshot | 0.4128 ± 0.0085 | 0.3602 ± 0.0255 | 0.14 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.297 ± 0.002 |
| unit | 3 | Cổng + loại dòng (drop) | 0.4108 ± 0.0082 | 0.3560 ± 0.0250 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.301 ± 0.001 |
| unit | 3 | Cổng + hoàn tác theo cột | 0.4107 ± 0.0082 | 0.3559 ± 0.0250 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.301 ± 0.001 |
| unit | 3 | Cổng + hoàn tác theo sự kiện (đề tài) | 0.4107 ± 0.0082 | 0.3559 ± 0.0250 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.301 ± 0.001 |
| unit | 3 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.4122 ± 0.0084 | 0.3603 ± 0.0255 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.297 ± 0.002 |
| unit | 3 | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.4113 ± 0.0083 | 0.3559 ± 0.0250 | 0.14 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.301 ± 0.001 |
| unit | 8 | Circuit breaker một điểm | 0.1260 ± 0.0037 | 0.1050 ± 0.0072 | 2.25 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.799 ± 0.001 |
| unit | 8 | Circuit breaker từng nhánh | 0.1260 ± 0.0037 | 0.1050 ± 0.0072 | 0.84 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.799 ± 0.001 |
| unit | 8 | Chỉ ghim snapshot | 0.1260 ± 0.0037 | 0.1050 ± 0.0072 | 0.84 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.799 ± 0.001 |
| unit | 8 | Cổng + loại dòng (drop) | 0.1215 ± 0.0037 | 0.1001 ± 0.0080 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.803 ± 0.003 |
| unit | 8 | Cổng + hoàn tác theo cột | 0.1209 ± 0.0037 | 0.0998 ± 0.0079 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.803 ± 0.003 |
| unit | 8 | Cổng + hoàn tác theo sự kiện (đề tài) | 0.1209 ± 0.0037 | 0.0998 ± 0.0079 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.803 ± 0.003 |
| unit | 8 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.1226 ± 0.0035 | 0.1050 ± 0.0072 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.799 ± 0.001 |
| unit | 8 | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.1243 ± 0.0038 | 0.0999 ± 0.0079 | 0.85 ± 0.01 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.803 ± 0.003 |
| null_spike | None | Circuit breaker một điểm | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 | 3.44 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| null_spike | None | Circuit breaker từng nhánh | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 | 0.86 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| null_spike | None | Chỉ ghim snapshot | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 | 0.86 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| null_spike | None | Cổng + loại dòng (drop) | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 | 0.64 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| null_spike | None | Cổng + hoàn tác theo cột | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 | 0.64 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| null_spike | None | Cổng + hoàn tác theo sự kiện (đề tài) | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 | 0.64 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| null_spike | None | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 | 0.86 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| null_spike | None | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0021 ± 0.0001 | 0.0003 ± 0.0000 | 0.64 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| null_spike | 3 | Circuit breaker một điểm | 0.0005 ± 0.0000 | 0.0002 ± 0.0000 | 0.38 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.299 ± 0.003 |
| null_spike | 3 | Circuit breaker từng nhánh | 0.0005 ± 0.0000 | 0.0002 ± 0.0000 | 0.09 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.299 ± 0.003 |
| null_spike | 3 | Chỉ ghim snapshot | 0.0005 ± 0.0000 | 0.0002 ± 0.0000 | 0.09 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.299 ± 0.003 |
| null_spike | 3 | Cổng + loại dòng (drop) | 0.0005 ± 0.0000 | 0.0002 ± 0.0000 | 0.07 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.299 ± 0.003 |
| null_spike | 3 | Cổng + hoàn tác theo cột | 0.0005 ± 0.0000 | 0.0002 ± 0.0000 | 0.07 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.299 ± 0.003 |
| null_spike | 3 | Cổng + hoàn tác theo sự kiện (đề tài) | 0.0005 ± 0.0000 | 0.0002 ± 0.0000 | 0.07 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.299 ± 0.003 |
| null_spike | 3 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.0005 ± 0.0000 | 0.0002 ± 0.0000 | 0.09 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.299 ± 0.003 |
| null_spike | 3 | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0005 ± 0.0000 | 0.0002 ± 0.0000 | 0.07 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.299 ± 0.003 |
| null_spike | 8 | Circuit breaker một điểm | 0.0015 ± 0.0001 | 0.0002 ± 0.0000 | 2.25 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.800 ± 0.001 |
| null_spike | 8 | Circuit breaker từng nhánh | 0.0015 ± 0.0001 | 0.0002 ± 0.0000 | 0.56 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.800 ± 0.001 |
| null_spike | 8 | Chỉ ghim snapshot | 0.0015 ± 0.0001 | 0.0002 ± 0.0000 | 0.56 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.800 ± 0.001 |
| null_spike | 8 | Cổng + loại dòng (drop) | 0.0015 ± 0.0001 | 0.0002 ± 0.0000 | 0.42 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.800 ± 0.001 |
| null_spike | 8 | Cổng + hoàn tác theo cột | 0.0015 ± 0.0001 | 0.0002 ± 0.0000 | 0.42 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.800 ± 0.001 |
| null_spike | 8 | Cổng + hoàn tác theo sự kiện (đề tài) | 0.0015 ± 0.0001 | 0.0002 ± 0.0000 | 0.42 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.800 ± 0.001 |
| null_spike | 8 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.0015 ± 0.0001 | 0.0002 ± 0.0000 | 0.56 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.800 ± 0.001 |
| null_spike | 8 | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0015 ± 0.0001 | 0.0002 ± 0.0000 | 0.42 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.800 ± 0.001 |
| new_value, không sửa | None | Circuit breaker một điểm | 0.0100 ± 0.0002 | 0.0065 ± 0.0002 | 18.50 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| new_value, không sửa | None | Circuit breaker từng nhánh | 0.0100 ± 0.0002 | 0.0065 ± 0.0002 | 6.94 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| new_value, không sửa | None | Chỉ ghim snapshot | 0.0100 ± 0.0002 | 0.0065 ± 0.0002 | 6.94 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| new_value, không sửa | None | Cổng + loại dòng (drop) | 0.0014 ± 0.0000 | 0.0015 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| new_value, không sửa | None | Cổng + hoàn tác theo cột | 0.0221 ± 0.0004 | 0.0020 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| new_value, không sửa | None | Cổng + hoàn tác theo sự kiện (đề tài) | 0.0017 ± 0.0000 | 0.0020 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| new_value, không sửa | None | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.0017 ± 0.0000 | 0.0020 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| new_value, không sửa | None | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0100 ± 0.0002 | 0.0065 ± 0.0002 | 6.94 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| new_value, không sửa | 3 | Circuit breaker một điểm | 0.3679 ± 0.0000 | 0.0019 ± 0.0000 | 0.17 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.083 ± 0.000 |
| new_value, không sửa | 3 | Circuit breaker từng nhánh | 0.3679 ± 0.0000 | 0.0019 ± 0.0000 | 0.06 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.083 ± 0.000 |
| new_value, không sửa | 3 | Chỉ ghim snapshot | 0.3679 ± 0.0000 | 0.0019 ± 0.0000 | 0.06 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.083 ± 0.000 |
| new_value, không sửa | 3 | Cổng + loại dòng (drop) | 0.3678 ± 0.0000 | 0.0019 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.083 ± 0.000 |
| new_value, không sửa | 3 | Cổng + hoàn tác theo cột | 0.3686 ± 0.0000 | 0.0020 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.083 ± 0.000 |
| new_value, không sửa | 3 | Cổng + hoàn tác theo sự kiện (đề tài) | 0.3679 ± 0.0000 | 0.0020 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.083 ± 0.000 |
| new_value, không sửa | 3 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.3679 ± 0.0000 | 0.0020 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.083 ± 0.000 |
| new_value, không sửa | 3 | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.3679 ± 0.0000 | 0.0019 ± 0.0000 | 0.06 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.083 ± 0.000 |
| new_value, không sửa | 8 | Circuit breaker một điểm | 0.3126 ± 0.0000 | 0.0020 ± 0.0000 | 1.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.222 ± 0.000 |
| new_value, không sửa | 8 | Circuit breaker từng nhánh | 0.3126 ± 0.0000 | 0.0020 ± 0.0000 | 0.38 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.222 ± 0.000 |
| new_value, không sửa | 8 | Chỉ ghim snapshot | 0.3126 ± 0.0000 | 0.0020 ± 0.0000 | 0.38 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.222 ± 0.000 |
| new_value, không sửa | 8 | Cổng + loại dòng (drop) | 0.3123 ± 0.0000 | 0.0019 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.222 ± 0.000 |
| new_value, không sửa | 8 | Cổng + hoàn tác theo cột | 0.3159 ± 0.0001 | 0.0020 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.222 ± 0.000 |
| new_value, không sửa | 8 | Cổng + hoàn tác theo sự kiện (đề tài) | 0.3124 ± 0.0000 | 0.0020 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.222 ± 0.000 |
| new_value, không sửa | 8 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.3124 ± 0.0000 | 0.0020 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.222 ± 0.000 |
| new_value, không sửa | 8 | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.3126 ± 0.0000 | 0.0020 ± 0.0000 | 0.38 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.222 ± 0.000 |
| unit, không sửa | None | Circuit breaker một điểm | 0.0454 ± 0.0065 | 0.0106 ± 0.0004 | 18.50 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| unit, không sửa | None | Circuit breaker từng nhánh | 0.0454 ± 0.0065 | 0.0106 ± 0.0004 | 6.94 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| unit, không sửa | None | Chỉ ghim snapshot | 0.0454 ± 0.0065 | 0.0106 ± 0.0004 | 6.94 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| unit, không sửa | None | Cổng + loại dòng (drop) | 0.0149 ± 0.0034 | 0.0037 ± 0.0001 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| unit, không sửa | None | Cổng + hoàn tác theo cột | 0.0132 ± 0.0035 | 0.0030 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| unit, không sửa | None | Cổng + hoàn tác theo sự kiện (đề tài) | 0.0132 ± 0.0035 | 0.0030 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| unit, không sửa | None | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.0132 ± 0.0035 | 0.0030 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| unit, không sửa | None | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0454 ± 0.0065 | 0.0106 ± 0.0004 | 6.94 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| unit, không sửa | 3 | Circuit breaker một điểm | 0.8645 ± 0.0173 | 0.7612 ± 0.0525 | 0.17 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.082 ± 0.001 |
| unit, không sửa | 3 | Circuit breaker từng nhánh | 0.8645 ± 0.0173 | 0.7612 ± 0.0525 | 0.06 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.082 ± 0.001 |
| unit, không sửa | 3 | Chỉ ghim snapshot | 0.8645 ± 0.0173 | 0.7612 ± 0.0525 | 0.06 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.082 ± 0.001 |
| unit, không sửa | 3 | Cổng + loại dòng (drop) | 0.8636 ± 0.0171 | 0.7593 ± 0.0522 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.083 ± 0.000 |
| unit, không sửa | 3 | Cổng + hoàn tác theo cột | 0.8636 ± 0.0171 | 0.7593 ± 0.0522 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.083 ± 0.000 |
| unit, không sửa | 3 | Cổng + hoàn tác theo sự kiện (đề tài) | 0.8636 ± 0.0171 | 0.7593 ± 0.0522 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.083 ± 0.000 |
| unit, không sửa | 3 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.8642 ± 0.0172 | 0.7612 ± 0.0525 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.082 ± 0.001 |
| unit, không sửa | 3 | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.8638 ± 0.0171 | 0.7593 ± 0.0522 | 0.06 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.083 ± 0.000 |
| unit, không sửa | 8 | Circuit breaker một điểm | 0.7370 ± 0.0149 | 0.6477 ± 0.0444 | 1.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.221 ± 0.001 |
| unit, không sửa | 8 | Circuit breaker từng nhánh | 0.7370 ± 0.0149 | 0.6477 ± 0.0444 | 0.38 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.221 ± 0.001 |
| unit, không sửa | 8 | Chỉ ghim snapshot | 0.7370 ± 0.0149 | 0.6477 ± 0.0444 | 0.38 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.221 ± 0.001 |
| unit, không sửa | 8 | Cổng + loại dòng (drop) | 0.7350 ± 0.0147 | 0.6456 ± 0.0441 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.222 ± 0.000 |
| unit, không sửa | 8 | Cổng + hoàn tác theo cột | 0.7347 ± 0.0147 | 0.6454 ± 0.0441 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.222 ± 0.000 |
| unit, không sửa | 8 | Cổng + hoàn tác theo sự kiện (đề tài) | 0.7347 ± 0.0147 | 0.6454 ± 0.0441 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.222 ± 0.000 |
| unit, không sửa | 8 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.7355 ± 0.0148 | 0.6477 ± 0.0444 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.221 ± 0.001 |
| unit, không sửa | 8 | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.7362 ± 0.0148 | 0.6455 ± 0.0441 | 0.38 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.222 ± 0.000 |

## 6. CH3: bộ phát hiện không hoàn hảo

### 6.1 Theo event_precision · new_value

| Mức | Chiến lược | Seed | err_mean | err_mean_scalar | wrong_releases | wrong_unlabeled | unnecessary_holds | pin_fallback_rate |
|---|---|---|---|---|---|---|---|---|
| precision = 1.0 (gốc) | Circuit breaker từng nhánh | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 1.0 (gốc) | Cổng + hoàn tác theo cột | 20 | 0.0116 ± 0.0002 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 1.0 (gốc) | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 1.0 (gốc) | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 1.0 (gốc) | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 1.000 ± 0.000 |
| precision = 0.9 | Circuit breaker từng nhánh | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 0.9 | Cổng + hoàn tác theo cột | 20 | 0.0117 ± 0.0002 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 0.9 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 0.9 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 0.9 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 1.000 ± 0.000 |
| precision = 0.7 | Circuit breaker từng nhánh | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 0.7 | Cổng + hoàn tác theo cột | 20 | 0.0120 ± 0.0003 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 0.7 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 0.7 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 0.7 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 1.000 ± 0.000 |
| precision = 0.5 | Circuit breaker từng nhánh | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.3 ± 0.6 | 0.000 ± 0.000 |
| precision = 0.5 | Cổng + hoàn tác theo cột | 20 | 0.0126 ± 0.0003 | 0.0008 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.3 ± 0.6 | 0.000 ± 0.000 |
| precision = 0.5 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0008 ± 0.0000 | 0.0008 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.3 ± 0.6 | 0.000 ± 0.000 |
| precision = 0.5 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0008 ± 0.0000 | 0.0008 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.3 ± 0.6 | 0.000 ± 0.000 |
| precision = 0.5 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.3 ± 0.6 | 1.000 ± 0.000 |

### 6.2 Theo event_recall · new_value

| Mức | Chiến lược | Seed | err_mean | err_mean_scalar | wrong_releases | wrong_unlabeled | unnecessary_holds | pin_fallback_rate |
|---|---|---|---|---|---|---|---|---|
| recall = 1.0 (gốc) | Circuit breaker từng nhánh | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| recall = 1.0 (gốc) | Cổng + hoàn tác theo cột | 20 | 0.0116 ± 0.0002 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| recall = 1.0 (gốc) | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| recall = 1.0 (gốc) | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| recall = 1.0 (gốc) | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.9 | Circuit breaker từng nhánh | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| recall = 0.9 | Cổng + hoàn tác theo cột | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.9 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.9 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.9 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.7 | Circuit breaker từng nhánh | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| recall = 0.7 | Cổng + hoàn tác theo cột | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.7 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.7 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.7 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.5 | Circuit breaker từng nhánh | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 0.000 ± 0.000 |
| recall = 0.5 | Cổng + hoàn tác theo cột | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.5 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.5 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.5 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0019 ± 0.0001 | 0.0012 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 10.0 ± 0.0 | 1.000 ± 0.000 |

### 6.3 Theo event_precision · unit

| Mức | Chiến lược | Seed | err_mean | err_mean_scalar | wrong_releases | wrong_unlabeled | unnecessary_holds | pin_fallback_rate |
|---|---|---|---|---|---|---|---|---|
| precision = 1.0 (gốc) | Circuit breaker từng nhánh | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| precision = 1.0 (gốc) | Cổng + hoàn tác theo cột | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 1.0 (gốc) | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 1.0 (gốc) | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| precision = 1.0 (gốc) | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| precision = 0.9 | Circuit breaker từng nhánh | 20 | 0.0123 ± 0.0028 | 0.0019 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.6 ± 0.6 | 0.000 ± 0.000 |
| precision = 0.9 | Cổng + hoàn tác theo cột | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.4 | 0.000 ± 0.000 |
| precision = 0.9 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.4 | 0.000 ± 0.000 |
| precision = 0.9 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.6 ± 0.6 | 0.000 ± 0.000 |
| precision = 0.9 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.4 | 1.000 ± 0.000 |
| precision = 0.7 | Circuit breaker từng nhánh | 20 | 0.0132 ± 0.0030 | 0.0021 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 3.9 ± 1.4 | 0.000 ± 0.000 |
| precision = 0.7 | Cổng + hoàn tác theo cột | 20 | 0.0060 ± 0.0024 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 2.5 ± 1.0 | 0.000 ± 0.000 |
| precision = 0.7 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0060 ± 0.0024 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 2.5 ± 1.0 | 0.000 ± 0.000 |
| precision = 0.7 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0060 ± 0.0024 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 3.9 ± 1.4 | 0.000 ± 0.000 |
| precision = 0.7 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0123 ± 0.0028 | 0.0019 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 2.5 ± 1.0 | 1.000 ± 0.000 |
| precision = 0.5 | Circuit breaker từng nhánh | 20 | 0.0136 ± 0.0029 | 0.0022 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 6.0 ± 0.7 | 0.000 ± 0.000 |
| precision = 0.5 | Cổng + hoàn tác theo cột | 20 | 0.0059 ± 0.0024 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 4.2 ± 0.5 | 0.000 ± 0.000 |
| precision = 0.5 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0059 ± 0.0024 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 4.2 ± 0.5 | 0.000 ± 0.000 |
| precision = 0.5 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0059 ± 0.0024 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 6.0 ± 0.7 | 0.000 ± 0.000 |
| precision = 0.5 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0124 ± 0.0028 | 0.0019 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 4.2 ± 0.5 | 1.000 ± 0.000 |

### 6.4 Theo event_recall · unit

| Mức | Chiến lược | Seed | err_mean | err_mean_scalar | wrong_releases | wrong_unlabeled | unnecessary_holds | pin_fallback_rate |
|---|---|---|---|---|---|---|---|---|
| recall = 1.0 (gốc) | Circuit breaker từng nhánh | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| recall = 1.0 (gốc) | Cổng + hoàn tác theo cột | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| recall = 1.0 (gốc) | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| recall = 1.0 (gốc) | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0062 ± 0.0025 | 0.0016 ± 0.0000 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| recall = 1.0 (gốc) | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.9 | Circuit breaker từng nhánh | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| recall = 0.9 | Cổng + hoàn tác theo cột | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.9 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.9 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.2 | 1.000 ± 0.000 |
| recall = 0.9 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.7 | Circuit breaker từng nhánh | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| recall = 0.7 | Cổng + hoàn tác theo cột | 20 | 0.0123 ± 0.0028 | 0.0022 ± 0.0003 | 0.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.7 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0123 ± 0.0028 | 0.0022 ± 0.0003 | 0.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.7 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.2 | 1.000 ± 0.000 |
| recall = 0.7 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0123 ± 0.0028 | 0.0022 ± 0.0003 | 0.1 ± 0.1 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.5 | Circuit breaker từng nhánh | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| recall = 0.5 | Cổng + hoàn tác theo cột | 20 | 0.0126 ± 0.0028 | 0.0031 ± 0.0013 | 0.4 ± 0.4 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.5 | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0126 ± 0.0028 | 0.0031 ± 0.0013 | 0.4 ± 0.4 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.5 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 20 | 0.0122 ± 0.0028 | 0.0019 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.2 | 1.000 ± 0.000 |
| recall = 0.5 | Ablation: phép thử độ nhạy + pin, không làm sạch | 20 | 0.0126 ± 0.0028 | 0.0031 ± 0.0013 | 0.4 ± 0.4 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |

### 6.5 Báo nhầm / bỏ sót cả lô (batch_fp, batch_fn; replay)

| Drift | batch_fp | batch_fn | Chiến lược | unnecessary_holds | wrong_unlabeled | err_mean |
|---|---|---|---|---|---|---|
| new_value | 0 | 0 | Chỉ cảnh báo | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2506 ± 0.0000 |
| new_value | 0 | 0 | Circuit breaker một điểm | 110.0 ± 0.0 | 0.0 ± 0.0 | 0.0019 ± 0.0001 |
| new_value | 0 | 0 | Circuit breaker từng nhánh | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0019 ± 0.0001 |
| new_value | 0 | 0 | Cổng + hoàn tác theo sự kiện (đề tài) | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0009 ± 0.0000 |
| new_value | 0 | 0 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0009 ± 0.0000 |
| new_value | 0 | 0 | Ablation: phép thử độ nhạy + pin, không làm sạch | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0019 ± 0.0001 |
| new_value | 0.05 | 0 | Chỉ cảnh báo | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2506 ± 0.0000 |
| new_value | 0.05 | 0 | Circuit breaker một điểm | 117.2 ± 4.5 | 0.0 ± 0.0 | 0.0019 ± 0.0001 |
| new_value | 0.05 | 0 | Circuit breaker từng nhánh | 12.7 ± 1.7 | 0.0 ± 0.0 | 0.0019 ± 0.0001 |
| new_value | 0.05 | 0 | Cổng + hoàn tác theo sự kiện (đề tài) | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0009 ± 0.0000 |
| new_value | 0.05 | 0 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 12.7 ± 1.7 | 0.0 ± 0.0 | 0.0009 ± 0.0000 |
| new_value | 0.05 | 0 | Ablation: phép thử độ nhạy + pin, không làm sạch | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0019 ± 0.0001 |
| new_value | 0 | 0.05 | Chỉ cảnh báo | 0.0 ± 0.0 | 2.2 ± 1.4 | 0.2506 ± 0.0000 |
| new_value | 0 | 0.05 | Circuit breaker một điểm | 105.0 ± 3.1 | 2.2 ± 1.4 | 0.0391 ± 0.0280 |
| new_value | 0 | 0.05 | Circuit breaker từng nhánh | 9.6 ± 0.3 | 2.2 ± 1.4 | 0.0391 ± 0.0280 |
| new_value | 0 | 0.05 | Cổng + hoàn tác theo sự kiện (đề tài) | 9.6 ± 0.3 | 2.2 ± 1.4 | 0.0121 ± 0.0071 |
| new_value | 0 | 0.05 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 9.6 ± 0.3 | 2.2 ± 1.4 | 0.0121 ± 0.0071 |
| new_value | 0 | 0.05 | Ablation: phép thử độ nhạy + pin, không làm sạch | 9.6 ± 0.3 | 2.2 ± 1.4 | 0.0131 ± 0.0070 |
| new_value | 0.05 | 0.05 | Chỉ cảnh báo | 0.0 ± 0.0 | 2.2 ± 1.4 | 0.2506 ± 0.0000 |
| new_value | 0.05 | 0.05 | Circuit breaker một điểm | 112.2 ± 5.9 | 2.2 ± 1.4 | 0.0404 ± 0.0285 |
| new_value | 0.05 | 0.05 | Circuit breaker từng nhánh | 12.2 ± 1.8 | 2.2 ± 1.4 | 0.0404 ± 0.0285 |
| new_value | 0.05 | 0.05 | Cổng + hoàn tác theo sự kiện (đề tài) | 9.6 ± 0.3 | 2.2 ± 1.4 | 0.0121 ± 0.0071 |
| new_value | 0.05 | 0.05 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 12.2 ± 1.8 | 2.2 ± 1.4 | 0.0121 ± 0.0071 |
| new_value | 0.05 | 0.05 | Ablation: phép thử độ nhạy + pin, không làm sạch | 9.6 ± 0.3 | 2.2 ± 1.4 | 0.0131 ± 0.0070 |
| unit | 0 | 0 | Chỉ cảnh báo | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.5770 ± 0.0104 |
| unit | 0 | 0 | Circuit breaker một điểm | 100.2 ± 0.2 | 0.0 ± 0.0 | 0.0122 ± 0.0028 |
| unit | 0 | 0 | Circuit breaker từng nhánh | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.0122 ± 0.0028 |
| unit | 0 | 0 | Cổng + hoàn tác theo sự kiện (đề tài) | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0062 ± 0.0025 |
| unit | 0 | 0 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.0062 ± 0.0025 |
| unit | 0 | 0 | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0122 ± 0.0028 |
| unit | 0.05 | 0 | Chỉ cảnh báo | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.5770 ± 0.0104 |
| unit | 0.05 | 0 | Circuit breaker một điểm | 107.5 ± 4.5 | 0.0 ± 0.0 | 0.0127 ± 0.0031 |
| unit | 0.05 | 0 | Circuit breaker từng nhánh | 3.0 ± 1.7 | 0.0 ± 0.0 | 0.0123 ± 0.0028 |
| unit | 0.05 | 0 | Cổng + hoàn tác theo sự kiện (đề tài) | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0062 ± 0.0025 |
| unit | 0.05 | 0 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 3.0 ± 1.7 | 0.0 ± 0.0 | 0.0062 ± 0.0025 |
| unit | 0.05 | 0 | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0122 ± 0.0028 |
| unit | 0 | 0.05 | Chỉ cảnh báo | 0.0 ± 0.0 | 2.7 ± 1.7 | 0.5770 ± 0.0104 |
| unit | 0 | 0.05 | Circuit breaker một điểm | 95.8 ± 2.7 | 2.7 ± 1.7 | 0.0972 ± 0.0629 |
| unit | 0 | 0.05 | Circuit breaker từng nhánh | 0.2 ± 0.2 | 2.7 ± 1.7 | 0.0972 ± 0.0629 |
| unit | 0 | 0.05 | Cổng + hoàn tác theo sự kiện (đề tài) | 0.0 ± 0.0 | 2.7 ± 1.7 | 0.0323 ± 0.0166 |
| unit | 0 | 0.05 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 0.2 ± 0.2 | 2.7 ± 1.7 | 0.0323 ± 0.0166 |
| unit | 0 | 0.05 | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0 ± 0.0 | 2.7 ± 1.7 | 0.0379 ± 0.0164 |
| unit | 0.05 | 0.05 | Chỉ cảnh báo | 0.0 ± 0.0 | 2.7 ± 1.7 | 0.5770 ± 0.0104 |
| unit | 0.05 | 0.05 | Circuit breaker một điểm | 103.0 ± 5.6 | 2.7 ± 1.7 | 0.1006 ± 0.0644 |
| unit | 0.05 | 0.05 | Circuit breaker từng nhánh | 3.0 ± 1.7 | 2.7 ± 1.7 | 0.0983 ± 0.0634 |
| unit | 0.05 | 0.05 | Cổng + hoàn tác theo sự kiện (đề tài) | 0.0 ± 0.0 | 2.7 ± 1.7 | 0.0323 ± 0.0166 |
| unit | 0.05 | 0.05 | Ablation: lineage + hoàn tác theo sự kiện, không phép thử | 3.0 ± 1.7 | 2.7 ± 1.7 | 0.0323 ± 0.0166 |
| unit | 0.05 | 0.05 | Ablation: phép thử độ nhạy + pin, không làm sạch | 0.0 ± 0.0 | 2.7 ± 1.7 | 0.0379 ± 0.0164 |

### 6.6 Tập giả thuyết thiếu cách hiểu đúng (hyp_set = no_truth) · gate_revert_event

| Drift | hyp_set | wrong_releases | err_mean | unnecessary_holds | range_coverage |
|---|---|---|---|---|---|
| new_value | default | 0.0 ± 0.0 | 0.0009 ± 0.0000 | 10.0 ± 0.0 | 1.000 ± 0.000 |
| new_value | no_truth | 10.0 ± 0.0 | 0.0009 ± 0.0000 | 10.0 ± 0.0 | 0.333 ± 0.000 |
| unit | default | 0.0 ± 0.0 | 0.0062 ± 0.0025 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| unit | no_truth | 59.8 ± 0.2 | 0.5770 ± 0.0104 | 0.0 ± 0.0 | 0.005 ± 0.004 |
| null_spike | default | 0.0 ± 0.0 | 0.0021 ± 0.0001 | 0.1 ± 0.1 | 1.000 ± 0.000 |
| null_spike | no_truth | 0.0 ± 0.0 | 0.0021 ± 0.0001 | 0.1 ± 0.1 | 1.000 ± 0.000 |

### 6.7 RulesDetector so với oracle (CH4: đánh dấu dòng)

| Drift | Bộ phát hiện | Seed | mark_precision | mark_recall | err_mean gate_revert_event | wrong_unlabeled gate_revert_event | pin_fallback_rate gate_revert_event |
|---|---|---|---|---|---|---|---|
| new_value | oracle | 20 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.0009 ± 0.0000 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| new_value | rules | 20 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.0009 ± 0.0000 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| unit | oracle | 20 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.0062 ± 0.0025 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| unit | rules | 20 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.0062 ± 0.0025 | 0.0 ± 0.0 | 0.000 ± 0.000 |

## 7. Chi phí và lưu trữ (SF 0.1, DuckDB)

| Drift | ms/lô gen | ms/lô apply | ms/lô detect | ms/lô run_full | ms/lô run_views | ms/lô run_hyp | ms/lô tổng | giây/lần chạy | storage_ratio (byte) | storage_ratio (dòng) |
|---|---|---|---|---|---|---|---|---|---|---|
| new_value | 208.8 ± 1.8 | 228.8 ± 6.3 | 28.6 ± 0.4 | 189.3 ± 1.0 | 143.9 ± 1.3 | 62.0 ± 0.4 | 861.5 ± 6.2 | 27.3 ± 0.2 | 1.212 ± 0.000 | 1.073 ± 0.000 |
| unit | 210.5 ± 4.4 | 225.4 ± 5.9 | 43.8 ± 0.7 | 187.0 ± 1.5 | 156.6 ± 1.8 | 37.2 ± 0.3 | 860.5 ± 7.1 | 27.2 ± 0.2 | 1.217 ± 0.000 | 1.078 ± 0.000 |
| null_spike | 207.2 ± 4.4 | 225.0 ± 5.6 | 7.3 ± 0.1 | 188.5 ± 2.6 | 79.0 ± 1.6 | 24.7 ± 0.4 | 731.7 ± 8.3 | 23.4 ± 0.3 | 1.211 ± 0.000 | 1.073 ± 0.000 |

Thời gian đo khi nhiều lần chạy song song trên cùng máy (3 tiến trình × 4 luồng DuckDB); không phải số đo khi chạy một mình. Ba cấu hình trên không dùng cache luồng; các cấu hình chỉ khác bộ phát hiện nạp log và kết quả truth/full từ cache nên có phase gen, apply, run_full thấp hơn (§10.4).

## 7b. Chi phí trên Trino (chế độ production)

Đo bằng `python -m demo serve-trino --production` (M7, SPEC §14): chỉ chạy những gì sản phẩm cần để quyết định và hiển thị (16 báo cáo trên `full`; `revert_event` và các giả thuyết cho báo cáo đọc cột của sự cố đang mở), Trino một nút, 4 truy vấn song song, seed 0, mọi lô 0–30. Lô có sự cố: có ít nhất một sự cố mở. Cột "÷ full" là tỉ lệ so với chạy 16 báo cáo trên `full` ở cùng loại lô. Nguồn: `runs/m7/t4_production_<cấu hình>.json`.

### 7b.1 `base_unit` (SF 0.1, 10 lô có sự cố, 21 lô không có; so với DuckDB: 676 kết quả, lệch 0; quyết định lệch 0)

| Phần | Lô có sự cố: ms/lô | ÷ full | Lô không có sự cố: ms/lô | ÷ full |
|---|---|---|---|---|
| 16 báo cáo trên `full` | 3054 | 1.00 | 3511 | 1.00 |
| `revert_event` × báo cáo đọc cột của sự cố | 604 | 0.20 | 0 | 0.00 |
| Giả thuyết × báo cáo đọc cột của sự cố | 3656 | 1.20 | 0 | 0.00 |
| Cập nhật `revert_event_lineitem` (áp lô, ghi đè bảng Iceberg, tag) | 670 | 0.22 | 707 | 0.20 |
| Tạo view của lô | 345 | 0.11 | 137 | 0.04 |
| Quyết định (`decide_core`) | 10 | 0.00 | 9 | 0.00 |
| Ghi `report_results` | 71 | 0.02 | 65 | 0.02 |
| **Tổng một lô** | 8411 | 2.75 | 4428 | 1.26 |

### 7b.2 `base_new_value` (SF 0.1, 10 lô có sự cố, 21 lô không có; so với DuckDB: 796 kết quả, lệch 0; quyết định lệch 0)

| Phần | Lô có sự cố: ms/lô | ÷ full | Lô không có sự cố: ms/lô | ÷ full |
|---|---|---|---|---|
| 16 báo cáo trên `full` | 3705 | 1.00 | 3616 | 1.00 |
| `revert_event` × báo cáo đọc cột của sự cố | 149 | 0.04 | 0 | 0.00 |
| Giả thuyết × báo cáo đọc cột của sự cố | 6184 | 1.67 | 0 | 0.00 |
| Cập nhật `revert_event_lineitem` (áp lô, ghi đè bảng Iceberg, tag) | 673 | 0.18 | 695 | 0.19 |
| Tạo view của lô | 407 | 0.11 | 82 | 0.02 |
| Quyết định (`decide_core`) | 9 | 0.00 | 10 | 0.00 |
| Ghi `report_results` | 65 | 0.02 | 64 | 0.02 |
| **Tổng một lô** | 11191 | 3.02 | 4467 | 1.24 |

## 8. Toàn bộ cấu hình (tham số mặc định, trung bình qua seed, không ghi KTC)

| Cấu hình | Seed | err_mean (gate_revert_event) | err_mean (gate_revert) | err_mean (gate_drop) | err_mean (cb_branch) | err_mean_scalar (gate_revert_event) | err_mean_scalar (cb_branch) | staleness_mean (gate_revert_event) | staleness_mean (cb_branch) | unnecessary_holds (gate_revert_event) | unnecessary_holds (cb_branch) | wrong_releases (gate_revert_event) | wrong_unlabeled (gate_revert_event) | hold_recall (gate_revert_event) | pin_fallback_rate (gate_revert_event) | mark_precision | mark_recall |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `base_new_value` | 20 | 0.0009 | 0.0116 | 0.0008 | 0.0019 | 0.0010 | 0.0012 | 0.00 | 1.29 | 10.0 | 10.0 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `new_value__rate_0.1` | 20 | 0.0001 | 0.0011 | 0.0001 | 0.0019 | 0.0001 | 0.0012 | 0.00 | 1.29 | 10.0 | 10.0 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `new_value__rate_0.5` | 20 | 0.0005 | 0.0059 | 0.0004 | 0.0019 | 0.0005 | 0.0012 | 0.00 | 1.29 | 10.0 | 10.0 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `new_value__update_frac_0.7` | 20 | 0.0048 | 0.0655 | 0.0039 | 0.0059 | 0.0055 | 0.0050 | 0.00 | 1.29 | 10.0 | 10.0 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `new_value__duration_1` | 20 | 0.0002 | 0.0023 | 0.0002 | 0.0010 | 0.0002 | 0.0006 | 0.00 | 0.66 | 6.0 | 6.0 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `new_value__duration_20` | 20 | 0.0036 | 0.0470 | 0.0030 | 0.0057 | 0.0042 | 0.0037 | 0.00 | 3.93 | 25.0 | 25.0 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `new_value__fix_after_2` | 20 | 0.0007 | 0.0089 | 0.0006 | 0.0012 | 0.0008 | 0.0008 | 0.00 | 0.81 | 7.0 | 7.0 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `new_value__fix_after_20` | 20 | 0.0013 | 0.0173 | 0.0011 | 0.0057 | 0.0015 | 0.0037 | 0.00 | 3.93 | 25.0 | 25.0 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `new_value__fix_after_null` | 20 | 0.0017 | 0.0221 | 0.0014 | 0.0100 | 0.0020 | 0.0065 | 0.00 | 6.94 | 36.0 | 36.0 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `new_value__precision_0.9` | 20 | 0.0009 | 0.0117 | 0.0008 | 0.0019 | 0.0010 | 0.0012 | 0.00 | 1.29 | 10.0 | 10.0 | 0.0 | 0.0 | 1.000 | 0.000 | 0.900 | 1.000 |
| `new_value__precision_0.7` | 20 | 0.0009 | 0.0120 | 0.0008 | 0.0019 | 0.0010 | 0.0012 | 0.00 | 1.29 | 10.0 | 10.0 | 0.0 | 0.0 | 1.000 | 0.000 | 0.700 | 1.000 |
| `new_value__precision_0.5` | 20 | 0.0008 | 0.0126 | 0.0008 | 0.0019 | 0.0008 | 0.0012 | 0.00 | 1.30 | 10.3 | 10.3 | 0.0 | 0.0 | 1.000 | 0.000 | 0.500 | 1.000 |
| `new_value__recall_0.9` | 20 | 0.0019 | 0.0019 | 0.0019 | 0.0019 | 0.0012 | 0.0012 | 1.29 | 1.29 | 10.0 | 10.0 | 0.0 | 0.0 | 1.000 | 1.000 | 1.000 | 0.898 |
| `new_value__recall_0.7` | 20 | 0.0019 | 0.0019 | 0.0019 | 0.0019 | 0.0012 | 0.0012 | 1.29 | 1.29 | 10.0 | 10.0 | 0.0 | 0.0 | 1.000 | 1.000 | 1.000 | 0.703 |
| `new_value__recall_0.5` | 20 | 0.0019 | 0.0019 | 0.0019 | 0.0019 | 0.0012 | 0.0012 | 1.29 | 1.29 | 10.0 | 10.0 | 0.0 | 0.0 | 1.000 | 1.000 | 1.000 | 0.510 |
| `new_value__detector_rules` | 20 | 0.0009 | 0.0116 | 0.0008 | 0.0019 | 0.0010 | 0.0012 | 0.00 | 1.29 | 10.0 | 10.0 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `new_value__type_null_spike` | 20 | 0.0021 | 0.0021 | 0.0021 | 0.0021 | 0.0003 | 0.0003 | 0.64 | 0.86 | 0.1 | 10.1 | 0.0 | 0.0 | 1.000 | 1.000 | 1.000 | 1.000 |
| `base_unit` | 20 | 0.0062 | 0.0062 | 0.0071 | 0.0122 | 0.0016 | 0.0019 | 0.00 | 1.29 | 0.0 | 0.2 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `unit__rate_0.1` | 20 | 0.0014 | 0.0014 | 0.0014 | 0.0129 | 0.0002 | 0.0014 | 0.00 | 1.29 | 0.0 | 4.8 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `unit__rate_0.5` | 20 | 0.0041 | 0.0041 | 0.0043 | 0.0122 | 0.0008 | 0.0019 | 0.00 | 1.29 | 0.0 | 0.7 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `unit__update_frac_0` | 20 | 0.0108 | 0.0108 | 0.0108 | 0.0156 | 0.0033 | 0.0011 | 0.00 | 1.29 | 0.0 | 10.0 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `unit__update_frac_0.7` | 20 | 0.0080 | 0.0080 | 0.0125 | 0.0168 | 0.0017 | 0.0028 | 0.00 | 1.29 | 0.0 | 0.0 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `unit__duration_1` | 20 | 0.0013 | 0.0013 | 0.0014 | 0.0066 | 0.0004 | 0.0008 | 0.00 | 0.66 | 0.0 | 1.5 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `unit__duration_20` | 20 | 0.0251 | 0.0251 | 0.0273 | 0.0286 | 0.0065 | 0.0060 | 0.00 | 3.93 | 0.0 | 0.2 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `unit__fix_after_2` | 20 | 0.0050 | 0.0050 | 0.0057 | 0.0078 | 0.0013 | 0.0012 | 0.00 | 0.81 | 0.0 | 0.2 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `unit__fix_after_20` | 20 | 0.0104 | 0.0104 | 0.0118 | 0.0286 | 0.0024 | 0.0060 | 0.00 | 3.93 | 0.0 | 0.2 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `unit__fix_after_null` | 20 | 0.0132 | 0.0132 | 0.0149 | 0.0454 | 0.0030 | 0.0106 | 0.00 | 6.94 | 0.0 | 0.2 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `unit__factor_1.1` | 20 | 0.0040 | 0.0040 | 0.0040 | 0.0058 | 0.0019 | 0.0019 | 1.11 | 1.29 | 0.0 | 8.9 | 0.0 | 0.0 | 1.000 | 1.000 | 1.000 | 1.000 |
| `unit__factor_2` | 20 | 0.0101 | 0.0101 | 0.0101 | 0.0117 | 0.0019 | 0.0019 | 1.23 | 1.29 | 0.0 | 3.4 | 0.0 | 0.0 | 1.000 | 1.000 | 1.000 | 1.000 |
| `unit__factor_10` | 20 | 0.0062 | 0.0062 | 0.0071 | 0.0122 | 0.0016 | 0.0019 | 0.00 | 1.29 | 0.0 | 0.2 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `unit__precision_0.9` | 20 | 0.0062 | 0.0062 | 0.0080 | 0.0123 | 0.0016 | 0.0019 | 0.00 | 1.30 | 0.2 | 0.6 | 0.0 | 0.0 | 1.000 | 0.000 | 0.900 | 1.000 |
| `unit__precision_0.7` | 20 | 0.0060 | 0.0060 | 0.0090 | 0.0132 | 0.0016 | 0.0021 | 0.00 | 1.39 | 2.5 | 3.9 | 0.0 | 0.0 | 1.000 | 0.000 | 0.814 | 1.000 |
| `unit__precision_0.5` | 20 | 0.0059 | 0.0059 | 0.0090 | 0.0136 | 0.0016 | 0.0022 | 0.00 | 1.45 | 4.2 | 6.0 | 0.0 | 0.0 | 1.000 | 0.000 | 0.813 | 1.000 |
| `unit__recall_0.9` | 20 | 0.0122 | 0.0122 | 0.0122 | 0.0122 | 0.0019 | 0.0019 | 1.29 | 1.29 | 0.0 | 0.2 | 0.0 | 0.0 | 1.000 | 1.000 | 1.000 | 0.900 |
| `unit__recall_0.7` | 20 | 0.0123 | 0.0123 | 0.0123 | 0.0122 | 0.0022 | 0.0019 | 1.29 | 1.29 | 0.0 | 0.2 | 0.1 | 0.0 | 0.998 | 1.000 | 1.000 | 0.698 |
| `unit__recall_0.5` | 20 | 0.0126 | 0.0126 | 0.0126 | 0.0122 | 0.0031 | 0.0019 | 1.29 | 1.29 | 0.0 | 0.2 | 0.4 | 0.0 | 0.993 | 1.000 | 1.000 | 0.500 |
| `unit__detector_rules` | 20 | 0.0062 | 0.0062 | 0.0071 | 0.0122 | 0.0016 | 0.0019 | 0.00 | 1.29 | 0.0 | 0.2 | 0.0 | 0.0 | 1.000 | 0.000 | 1.000 | 1.000 |
| `unit__factor_2__detector_rules` | 20 | 0.0118 | 0.0118 | 0.0118 | 0.0118 | 0.0018 | 0.0018 | 0.23 | 0.23 | 1.4 | 1.4 | 34.0 | 34.0 | 0.400 | 1.000 | — | 0.000 |

## 9. Kiểm tra bất biến §11.5 trên dữ liệu benchmark

Áp cho mọi cấu hình có oracle hoàn hảo, tham số replay mặc định (tau = 0, batch_fp = batch_fn = 0, hyp_set = default, max_hold = None), refresh_every 1 và 3, tính trên mọi lô 1–n_batches. Một dòng kiểm = một (cấu hình, seed, refresh_every).

| Bất biến | Số lần kiểm | Số lần vi phạm | Kết quả | Ví dụ vi phạm (tối đa 5) |
|---|---|---|---|---|
| wrong_unlabeled = 0 với cb_single, cb_branch, pin_only, gate_drop, gate_revert, gate_revert_event (refresh 1 và 3) | 920 | 0 | ĐẠT | — |
| wrong_releases = 0 với gate_revert và gate_revert_event (refresh 1 và 3) | 920 | 0 | ĐẠT | — |
| mọi cặp ở chế độ pass có deviation(hiển thị, đáp án) ≤ 1e-9 (refresh 1) | 460 | 0 | ĐẠT | — |
| unnecessary_holds(gate_revert_event) ≤ unnecessary_holds(cb_branch) (refresh 1 và 3) | 920 | 0 | ĐẠT | — |
| line_count, orders_total không bao giờ bị giữ (cb_branch, gate_revert, gate_revert_event; drift new_value) | 180 | 0 | ĐẠT | — |

## 10. Biểu đồ

| Biểu đồ | File |
|---|---|
| CH1: unnecessary_holds theo tau | [runs/figures/ch1_unnecessary_holds_theo_tau.png](runs/figures/ch1_unnecessary_holds_theo_tau.png) |
| CH2a: err_mean theo duration | [runs/figures/ch2a_err_mean_theo_duration.png](runs/figures/ch2a_err_mean_theo_duration.png) |
| CH2a': err_mean theo fix_after | [runs/figures/ch2a_err_mean_theo_fix_after.png](runs/figures/ch2a_err_mean_theo_fix_after.png) |
| CH2b: sai số từng lô, new_value, seed 0 | [runs/figures/ch2b_sai_so_theo_lo_base_new_value.png](runs/figures/ch2b_sai_so_theo_lo_base_new_value.png) |
| CH2b: sai số từng lô, unit, seed 0 | [runs/figures/ch2b_sai_so_theo_lo_base_unit.png](runs/figures/ch2b_sai_so_theo_lo_base_unit.png) |
| CH2c: drop − revert theo update_frac | [runs/figures/ch2c_drop_tru_revert_theo_update_frac.png](runs/figures/ch2c_drop_tru_revert_theo_update_frac.png) |
| CH3: theo precision / recall | [runs/figures/ch3_theo_precision_recall.png](runs/figures/ch3_theo_precision_recall.png) |
| Pareto theo tau: unnecessary_holds / err_mean_fixed, err_mean_scalar_fixed | [runs/figures/pareto_tau.png](runs/figures/pareto_tau.png) |
| Chi phí và lưu trữ | [runs/figures/chi_phi_va_luu_tru.png](runs/figures/chi_phi_va_luu_tru.png) |

## 11. Giới hạn của kết quả

- Kết quả mặc định dùng bộ phát hiện oracle hoàn hảo nên là **cận trên**; mục 6 cho thấy kết quả khi bộ phát hiện báo nhầm, bỏ sót, hoặc dùng luật thống kê.
- Khung nhìn sạch (`clean`) làm số **thiếu** chứ không làm số **đúng**: dòng chưa từng có giá trị sạch bị loại, dòng bị đổi nghĩa quay về giá trị sạch trước đó. err_mean của các cổng ở chế độ clean vì thế khác 0.
- Hoàn tác theo cột (gate_revert) chỉ đúng khi sự kiện gây lỗi chỉ đổi cột drift. Với new_value, sự kiện trả hàng đổi cả `l_returnflag` và `l_linestatus`: hoàn tác theo cột cho tổ hợp (N, F) không có trong dữ liệu sạch. Hoàn tác theo sự kiện (gate_revert_event, §6.4) bỏ qua cả sự kiện gây lỗi; nó đúng dưới các giả định của §6.4 (sự kiện không nghi lỗi được tin cả dòng).
- Hoàn tác có thể làm số **tệ hơn** không làm gì. Ví dụ `nonreturned_lines` (`COUNT(*) WHERE l_returnflag IN ('A', 'N')`): giá trị lỗi 'X' và giá trị đúng 'R' đều bị bộ lọc loại, nên báo cáo đúng tuyệt đối trên dữ liệu bẩn; hoàn tác (theo cột hay theo sự kiện) đưa dòng về giá trị trước lỗi 'N' nên đếm thêm, sai số tới 0.0036 (`new_value__duration_20`, 20 seed). Báo cáo này được `pass` khi tau ≥ 0.01. Mục 2c đếm mọi cặp như vậy.
- Với drift unit, `top10_parts` (top 10 part theo doanh thu) có thể lệch tới 0.5 ở chế độ clean: dòng chèn trong cửa sổ drift không có giá trị sạch nên mọi cách làm sạch đều loại nó, làm đổi thứ hạng ở biên top 10; độ lệch topk rời rạc theo bậc 1/k nên một lần đổi chỗ đã là 0.1. `nothing` lệch 0.9–1.0, cb_branch lệch tới 0.6. Mục 2c liệt kê các cặp này.
- **Giữ giá cũ** (hoàn tác theo sự kiện và theo cột, không có ở loại dòng). Khi sự kiện gây lỗi là một lần cập nhật thật (đổi giá) bị nhân hệ số, hoàn tác bỏ qua cả phần thay đổi thật bên trong sự kiện đó, nên dòng giữ giá trước lần cập nhật; loại dòng thì bỏ hẳn dòng. Đây là tính chất của định nghĩa (§6.4: khung nhìn "thiếu hoặc cũ" nhưng không chứa giá trị sai), không phải lỗi. Ví dụ `unit__duration_20`, seed 11, lô 22: `v_revert_event` có 1 206 dòng mà `l_extendedprice` lệch đáp án với tỉ lệ 0.91–1.11 (đều bằng một giá trị sạch có trước, không dòng nào mang giá × 1000), thiếu thêm 7 683 dòng chèn trong cửa sổ drift; ở `top10_parts`, hoàn tác trượt 3/10 part còn loại dòng trượt 1/10. Trên mọi cấu hình (tham số mặc định), số cặp clean của gate_revert_event vi phạm vế (a) "> nothing + 0.01" là 0, vế (b) "> 0.1 và > gate_drop + 0.01" là 15: `unit__duration_20`/`top10_parts` (15). Đây là đánh đổi, không phải một bên luôn hơn: ở `unit__duration_20`, `top10_parts`, trên 500 cặp mà cả hai cổng đều clean, hoàn tác thua loại dòng hơn 0.01 ở 17 cặp và hơn loại dòng hơn 0.01 ở 51 cặp; gộp mọi cấu hình unit, xem mục 2d.
- Đội nguồn trong mô phỏng sửa **mọi** dòng lỗi ở đúng một lô F (§5.6). Ngoài đời, sửa có thể từng phần hoặc không bao giờ xảy ra; cấu hình `fix_after = null` đo trường hợp không sửa.
- Kiểm tra phần dư (`residual`) dùng chính luật của kiểu drift (giá trị lạ, r ≥ 5). Lỗi mà luật không thấy (ví dụ đổi đơn vị với hệ số nhỏ) không làm phần dư > 0; khi đó cổng dựa vào mức chắc chắn của sự cố (`low` → `pin`).
- Với batch_fn > 0, một lô bị bỏ sót đưa báo cáo về `full` (không nhãn), nên chuỗi giữ liên tục bị cắt và bộ đếm hạn giữ tính lại từ đầu; circuit breaker ở lô bỏ sót làm mới ra số sai rồi giữ luôn số đó.
- `wrong_releases` và `wrong_unlabeled` xét tại lô dữ liệu đang hiện (v2): số cũ nhưng đúng ở lô của nó khi làm mới thưa không bị tính là thả nhầm; lỗi do độ cũ nằm ở `stale_unlabeled`.
- Khi bộ phát hiện bỏ sót sự kiện (event_recall < 1), sự kiện lỗi không được đánh dấu nằm trong khung nhìn sạch và trong mọi view giả thuyết như nhau, nên phép thử độ nhạy có thể `pass` một báo cáo đang sai: wrong_releases của gate_revert_event > 0 ở `unit__recall_0.5` (mục 6), trong khi circuit breaker không thả nhầm vì không dựa vào nhãn từng dòng.
- err_mean, err_max (và bản `_scalar`) là trung bình trên các báo cáo bị ảnh hưởng thật; khi không báo cáo nào lệch quá tau (null_spike với tau ≥ 0.01, hoặc không có báo cáo scalar nào bị ảnh hưởng ở new_value) tập này rỗng và ô ghi `—` (NaN), không phải lỗi.
- Circuit breaker được dựng lại từ log theo đúng cơ chế (giữ kết quả lần làm mới trước), không chạy sản phẩm thương mại nào.
- Phép thử độ nhạy chỉ đảm bảo với các giả thuyết đã khai báo; mục 6 (hyp_set = no_truth) đo trường hợp thiếu cách hiểu đúng.
- Mỗi sự cố được xét riêng, không tổ hợp chéo giả thuyết giữa nhiều sự cố (§17).
- Dữ liệu là TPC-H có chèn lỗi; tập 16 báo cáo do đặc tả chọn. Thời gian đo trên một máy, chạy song song.
- (M14) Khoảng [min, max] là **khoảng độ nhạy** theo giả định §18 "mỗi sự cố có một cách hiểu chung cho mọi dòng". Chỉ báo cáo được phân loại "bảo đảm" (§21.4) mới bao trọn đáp án khi nghĩa hỗn hợp; chứng minh cần giả định A5 (giá trị được cộng không âm). Mục 13 đo coverage khi giả định §18 sai.
- (M14) `gate_policy` dùng một chính sách cố định rút ra từ seed 0–19 của chính benchmark này; tập giữ lại 20–39 cùng bộ sinh dữ liệu, nên chỉ chống tự khớp theo seed, không chống tự khớp theo kịch bản.
- (M14) `wap_table` là mô phỏng từ log (giữ kết quả lần làm mới trước), không chạy nhánh Iceberg thật.

## 12. Khung nhìn sạch theo kiểu lỗi (gate_policy) trên tập seed giữ lại 20–39 (M14)

Quy tắc của `gate_policy` (`new_value` → loại dòng, `unit` và `null_spike` → hoàn tác theo sự kiện, SPEC §21.2) rút ra từ mục 2d, tức từ seed 0–19. Để tránh tự khớp, nó được đánh giá trên seed 20–39, chạy riêng (`python -m bench run-holdout`, `runs_holdout/`), chưa dùng để chọn quy tắc. Tham số replay mặc định; số dạng `trung bình ± nửa KTC 95%` qua seed của tập giữ lại.

### 12.1 Chỉ số trên tập giữ lại

| Cấu hình | Chiến lược | Số seed | err_mean | err_mean_scalar | err_max | staleness_mean | unnecessary_holds | wrong_unlabeled | bad_unlabeled_or_stale |
|---|---|---|---|---|---|---|---|---|---|
| `base_new_value` | Cổng + khung nhìn sạch theo kiểu lỗi (M14) | 20 | 0.0008 ± 0.0000 | 0.0008 ± 0.0000 | 0.0027 ± 0.0001 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `base_new_value` | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0027 ± 0.0001 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `base_new_value` | Cổng + loại dòng (drop) | 20 | 0.0008 ± 0.0000 | 0.0008 ± 0.0000 | 0.0027 ± 0.0001 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `base_new_value` | Circuit breaker từng nhánh | 20 | 0.0018 ± 0.0001 | 0.0012 ± 0.0000 | 0.0158 ± 0.0010 | 1.29 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 60.0 ± 0.0 |
| `base_unit` | Cổng + khung nhìn sạch theo kiểu lỗi (M14) | 20 | 0.0072 ± 0.0024 | 0.0016 ± 0.0000 | 0.0839 ± 0.0339 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `base_unit` | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0072 ± 0.0024 | 0.0016 ± 0.0000 | 0.0839 ± 0.0339 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `base_unit` | Cổng + loại dòng (drop) | 20 | 0.0082 ± 0.0023 | 0.0020 ± 0.0001 | 0.0982 ± 0.0336 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `base_unit` | Circuit breaker từng nhánh | 20 | 0.0119 ± 0.0017 | 0.0020 ± 0.0001 | 0.1750 ± 0.0299 | 1.29 ± 0.00 | 0.1 ± 0.2 | 0.0 ± 0.0 | 57.5 ± 1.0 |
| `new_value__type_null_spike` | Cổng + khung nhìn sạch theo kiểu lỗi (M14) | 20 | 0.0020 ± 0.0002 | 0.0003 ± 0.0000 | 0.0158 ± 0.0010 | 0.64 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 30.0 ± 0.0 |
| `new_value__type_null_spike` | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0020 ± 0.0002 | 0.0003 ± 0.0000 | 0.0158 ± 0.0010 | 0.64 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 30.0 ± 0.0 |
| `new_value__type_null_spike` | Cổng + loại dòng (drop) | 20 | 0.0020 ± 0.0002 | 0.0003 ± 0.0000 | 0.0158 ± 0.0010 | 0.64 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 30.0 ± 0.0 |
| `new_value__type_null_spike` | Circuit breaker từng nhánh | 20 | 0.0020 ± 0.0002 | 0.0003 ± 0.0000 | 0.0158 ± 0.0010 | 0.86 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 40.0 ± 0.0 |
| `new_value__detector_rules` | Cổng + khung nhìn sạch theo kiểu lỗi (M14) | 20 | 0.0008 ± 0.0000 | 0.0008 ± 0.0000 | 0.0027 ± 0.0001 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `new_value__detector_rules` | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0009 ± 0.0000 | 0.0010 ± 0.0000 | 0.0027 ± 0.0001 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `new_value__detector_rules` | Cổng + loại dòng (drop) | 20 | 0.0008 ± 0.0000 | 0.0008 ± 0.0000 | 0.0027 ± 0.0001 | 0.00 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `new_value__detector_rules` | Circuit breaker từng nhánh | 20 | 0.0018 ± 0.0001 | 0.0012 ± 0.0000 | 0.0158 ± 0.0010 | 1.29 ± 0.00 | 10.0 ± 0.0 | 0.0 ± 0.0 | 60.0 ± 0.0 |
| `unit__detector_rules` | Cổng + khung nhìn sạch theo kiểu lỗi (M14) | 20 | 0.0072 ± 0.0024 | 0.0016 ± 0.0000 | 0.0839 ± 0.0339 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `unit__detector_rules` | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0072 ± 0.0024 | 0.0016 ± 0.0000 | 0.0839 ± 0.0339 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `unit__detector_rules` | Cổng + loại dòng (drop) | 20 | 0.0082 ± 0.0023 | 0.0020 ± 0.0001 | 0.0982 ± 0.0336 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `unit__detector_rules` | Circuit breaker từng nhánh | 20 | 0.0119 ± 0.0017 | 0.0020 ± 0.0001 | 0.1750 ± 0.0299 | 1.29 ± 0.00 | 0.1 ± 0.2 | 0.0 ± 0.0 | 57.5 ± 1.0 |
| `unit__factor_2__detector_rules` | Cổng + khung nhìn sạch theo kiểu lỗi (M14) | 20 | 0.0108 ± 0.0028 | 0.0018 ± 0.0001 | 0.1500 ± 0.0284 | 0.23 ± 0.00 | 1.3 ± 0.6 | 34.1 ± 0.8 | 56.4 ± 1.4 |
| `unit__factor_2__detector_rules` | Cổng + hoàn tác theo sự kiện (đề tài) | 20 | 0.0108 ± 0.0028 | 0.0018 ± 0.0001 | 0.1500 ± 0.0284 | 0.23 ± 0.00 | 1.3 ± 0.6 | 34.1 ± 0.8 | 56.4 ± 1.4 |
| `unit__factor_2__detector_rules` | Cổng + loại dòng (drop) | 20 | 0.0108 ± 0.0028 | 0.0018 ± 0.0001 | 0.1500 ± 0.0284 | 0.23 ± 0.00 | 1.3 ± 0.6 | 34.1 ± 0.8 | 56.4 ± 1.4 |
| `unit__factor_2__detector_rules` | Circuit breaker từng nhánh | 20 | 0.0108 ± 0.0028 | 0.0018 ± 0.0001 | 0.1500 ± 0.0284 | 0.23 ± 0.00 | 1.3 ± 0.6 | 34.1 ± 0.8 | 56.4 ± 1.4 |

### 12.2 err_mean của gate_policy so với từng đối chứng, theo cặp seed (tập giữ lại)

| Cấu hình | so với gate_revert_event | so với gate_drop | so với cb_branch |
|---|---|---|---|
| `base_new_value` | thấp hơn: 0.0008 so với 0.0009; hiệu -0.0002, KTC 95% [-0.0002, -0.0002] | ngang: 0.0008 so với 0.0008; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] | thấp hơn: 0.0008 so với 0.0018; hiệu -0.0011, KTC 95% [-0.0012, -0.0010] |
| `base_unit` | ngang: 0.0072 so với 0.0072; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] | ngang: 0.0072 so với 0.0082; hiệu -0.0010, KTC 95% [-0.0023, +0.0004] | thấp hơn: 0.0072 so với 0.0119; hiệu -0.0047, KTC 95% [-0.0064, -0.0031] |
| `new_value__type_null_spike` | ngang: 0.0020 so với 0.0020; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] | ngang: 0.0020 so với 0.0020; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] | ngang: 0.0020 so với 0.0020; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] |
| `new_value__detector_rules` | thấp hơn: 0.0008 so với 0.0009; hiệu -0.0002, KTC 95% [-0.0002, -0.0002] | ngang: 0.0008 so với 0.0008; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] | thấp hơn: 0.0008 so với 0.0018; hiệu -0.0011, KTC 95% [-0.0012, -0.0010] |
| `unit__detector_rules` | ngang: 0.0072 so với 0.0072; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] | ngang: 0.0072 so với 0.0082; hiệu -0.0010, KTC 95% [-0.0023, +0.0004] | thấp hơn: 0.0072 so với 0.0119; hiệu -0.0047, KTC 95% [-0.0064, -0.0031] |
| `unit__factor_2__detector_rules` | ngang: 0.0108 so với 0.0108; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] | ngang: 0.0108 so với 0.0108; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] | ngang: 0.0108 so với 0.0108; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] |

### 12.3 Tập dùng để chọn quy tắc so với tập giữ lại (hiệu err_mean của gate_policy)

| Cấu hình | Tập seed | Số seed | − gate_revert_event | − gate_drop |
|---|---|---|---|---|
| `base_new_value` | seed 0–19 | 20 | 0.0008 so với 0.0009; hiệu -0.0002, KTC 95% [-0.0002, -0.0002] | 0.0008 so với 0.0008; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] |
| `base_new_value` | seed 20–39 | 20 | 0.0008 so với 0.0009; hiệu -0.0002, KTC 95% [-0.0002, -0.0002] | 0.0008 so với 0.0008; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] |
| `base_unit` | seed 0–19 | 20 | 0.0062 so với 0.0062; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] | 0.0062 so với 0.0071; hiệu -0.0009, KTC 95% [-0.0017, -0.0001] |
| `base_unit` | seed 20–39 | 20 | 0.0072 so với 0.0072; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] | 0.0072 so với 0.0082; hiệu -0.0010, KTC 95% [-0.0023, +0.0004] |
| `new_value__type_null_spike` | seed 0–19 | 20 | 0.0021 so với 0.0021; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] | 0.0021 so với 0.0021; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] |
| `new_value__type_null_spike` | seed 20–39 | 20 | 0.0020 so với 0.0020; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] | 0.0020 so với 0.0020; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] |
| `new_value__detector_rules` | seed 0–19 | 20 | 0.0008 so với 0.0009; hiệu -0.0002, KTC 95% [-0.0002, -0.0002] | 0.0008 so với 0.0008; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] |
| `new_value__detector_rules` | seed 20–39 | 20 | 0.0008 so với 0.0009; hiệu -0.0002, KTC 95% [-0.0002, -0.0002] | 0.0008 so với 0.0008; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] |
| `unit__detector_rules` | seed 0–19 | 20 | 0.0062 so với 0.0062; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] | 0.0062 so với 0.0071; hiệu -0.0009, KTC 95% [-0.0017, -0.0001] |
| `unit__detector_rules` | seed 20–39 | 20 | 0.0072 so với 0.0072; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] | 0.0072 so với 0.0082; hiệu -0.0010, KTC 95% [-0.0023, +0.0004] |
| `unit__factor_2__detector_rules` | seed 0–19 | 20 | 0.0118 so với 0.0118; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] | 0.0118 so với 0.0118; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] |
| `unit__factor_2__detector_rules` | seed 20–39 | 20 | 0.0108 so với 0.0108; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] | 0.0108 so với 0.0108; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] |

### 12.4 Đối đầu từng cặp (seed, báo cáo, lô) mà cả hai đều clean (tập giữ lại)

Như mục 2d: tốt hơn = sai số của gate_policy nhỏ hơn; hiệu trung bình = gate_policy − đối chứng.

| Cấu hình | Đối chứng | Cặp | Tốt hơn | Kém hơn | Bằng | Hiệu trung bình |
|---|---|---|---|---|---|---|
| `base_new_value` | gate_revert_event | 1200 | 605 | 0 | 595 | -0.00032 |
| `base_new_value` | gate_drop | 1200 | 0 | 0 | 1200 | +0.00000 |
| `base_unit` | gate_revert_event | 1197 | 0 | 0 | 1197 | +0.00000 |
| `base_unit` | gate_drop | 1197 | 1015 | 7 | 175 | -0.00154 |
| `new_value__type_null_spike` | gate_revert_event | 0 | — | — | — | — |
| `new_value__type_null_spike` | gate_drop | 0 | — | — | — | — |
| `new_value__detector_rules` | gate_revert_event | 1200 | 605 | 0 | 595 | -0.00032 |
| `new_value__detector_rules` | gate_drop | 1200 | 0 | 0 | 1200 | +0.00000 |
| `unit__detector_rules` | gate_revert_event | 1197 | 0 | 0 | 1197 | +0.00000 |
| `unit__detector_rules` | gate_drop | 1197 | 1015 | 7 | 175 | -0.00154 |
| `unit__factor_2__detector_rules` | gate_revert_event | 0 | — | — | — | — |
| `unit__factor_2__detector_rules` | gate_drop | 0 | — | — | — | — |

### 12.5 Bất biến §11.5 cho gate_policy (seed 0–19 và tập giữ lại)

Mọi cấu hình có oracle hoàn hảo, tham số replay mặc định, refresh_every 1 và 3, lô 1–n_batches.

| Bất biến | Số lần kiểm | Số lần vi phạm | Kết quả | Ví dụ vi phạm (tối đa 5) |
|---|---|---|---|---|
| wrong_unlabeled = 0 với gate_policy (refresh 1 và 3) | 1040 | 0 | ĐẠT | — |
| wrong_releases = 0 với gate_policy (refresh 1 và 3) | 1040 | 0 | ĐẠT | — |
| unnecessary_holds(gate_policy) ≤ unnecessary_holds(cb_branch) (refresh 1 và 3) | 1040 | 0 | ĐẠT | — |
| mọi cặp pass của gate_policy có deviation(hiển thị, đáp án) ≤ 1e-9 (refresh 1) | 520 | 0 | ĐẠT | — |

## 13. Khoảng độ nhạy: khi nào bao trọn đáp án, thí nghiệm nghĩa hỗn hợp (M14)

Khoảng [min, max] của cổng lấy min, max qua các giả thuyết, mỗi giả thuyết gán **cùng** một cách hiểu cho mọi dòng lỗi (§18). Nó là **khoảng độ nhạy**, không phải cận chắc chắn. SPEC §21.4 chứng minh khoảng bao trọn đáp án ngay cả khi mỗi dòng lỗi mang một nghĩa khác, với báo cáo chỉ dùng COUNT/SUM theo các dạng cho phép (không chia, không AVG, không HAVING, không top-k); phân loại bằng sqlglot (`cg/gate/guarantee.py`). Thí nghiệm: `new_value__mixed_70_30`, `new_value__mixed_50_50` như `base_new_value` nhưng mỗi lần trả hàng R hoặc A bị ghi thành 'X' với xác suất rate × trọng số, nên các dòng 'X' mang nghĩa thật R hoặc A.

### 13.1 Phân loại 16 báo cáo theo cột lỗi của từng kiểu drift

| Báo cáo | new_value (`l_returnflag`) | unit (`l_extendedprice`) | null_spike (`l_discount`) |
|---|---|---|---|
| `avg_discount` | bảo đảm | bảo đảm | không |
| `avg_qty_by_flag` | không | bảo đảm | bảo đảm |
| `late_ship_rate` | bảo đảm | bảo đảm | bảo đảm |
| `line_count` | bảo đảm | bảo đảm | bảo đảm |
| `nonreturned_lines` | bảo đảm | bảo đảm | bảo đảm |
| `open_lines` | bảo đảm | bảo đảm | bảo đảm |
| `order_status_mix` | bảo đảm | bảo đảm | bảo đảm |
| `orders_total` | bảo đảm | bảo đảm | bảo đảm |
| `q1` | không | không | không |
| `q6` | bảo đảm | bảo đảm | bảo đảm |
| `return_rate` | không | bảo đảm | bảo đảm |
| `returned_qty` | bảo đảm | bảo đảm | bảo đảm |
| `rev_by_priority` | bảo đảm | bảo đảm | bảo đảm |
| `rev_by_shipmode` | bảo đảm | bảo đảm | bảo đảm |
| `rev_total` | bảo đảm | bảo đảm | bảo đảm |
| `top10_parts` | bảo đảm | không | bảo đảm |

### 13.2 Theo từng báo cáo · gate_revert_event, tham số mặc định (tau = 0)

Cặp = (seed, lô) ở chế độ pass hoặc clean có khoảng. coverage = tỉ lệ cặp mà đáp án nằm trong khoảng theo từng ô. range_width_rel = (max − min) / |full|, lớn nhất theo ô.

| Cấu hình | Báo cáo | Phân loại | Cặp mỗi seed | coverage | range_width_rel |
|---|---|---|---|---|---|
| `base_new_value` | `avg_qty_by_flag` | không | 10.0 | 1.000 | 0.0001 |
| `base_new_value` | `nonreturned_lines` | bảo đảm | 10.0 | 1.000 | 0.0007 |
| `base_new_value` | `q1` | không | 10.0 | 1.000 | 0.0879 |
| `base_new_value` | `return_rate` | không | 10.0 | 1.000 | 0.0022 |
| `base_new_value` | `returned_qty` | bảo đảm | 10.0 | 1.000 | 0.0021 |
| `base_new_value` | `rev_total` | bảo đảm | 10.0 | 1.000 | 0.0007 |
| `new_value__mixed_70_30` | `avg_qty_by_flag` | không | 10.0 | 0.540 | 0.0001 |
| `new_value__mixed_70_30` | `nonreturned_lines` | bảo đảm | 10.0 | 1.000 | 0.0007 |
| `new_value__mixed_70_30` | `q1` | không | 10.0 | 0.265 | 0.0885 |
| `new_value__mixed_70_30` | `return_rate` | không | 10.0 | 1.000 | 0.0022 |
| `new_value__mixed_70_30` | `returned_qty` | bảo đảm | 10.0 | 1.000 | 0.0022 |
| `new_value__mixed_70_30` | `rev_total` | bảo đảm | 10.0 | 1.000 | 0.0007 |
| `new_value__mixed_50_50` | `avg_qty_by_flag` | không | 10.0 | 0.470 | 0.0001 |
| `new_value__mixed_50_50` | `nonreturned_lines` | bảo đảm | 10.0 | 1.000 | 0.0007 |
| `new_value__mixed_50_50` | `q1` | không | 10.0 | 0.135 | 0.0891 |
| `new_value__mixed_50_50` | `return_rate` | không | 10.0 | 1.000 | 0.0022 |
| `new_value__mixed_50_50` | `returned_qty` | bảo đảm | 10.0 | 1.000 | 0.0022 |
| `new_value__mixed_50_50` | `rev_total` | bảo đảm | 10.0 | 1.000 | 0.0007 |

### 13.3 Gộp theo phân loại · gate_revert_event, cửa sổ đánh giá

| Cấu hình | tau | range_coverage | range_coverage_guaranteed | range_coverage_not_guaranteed | range_width_rel |
|---|---|---|---|---|---|
| `base_new_value` | 0 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.0156 ± 0.0003 |
| `base_new_value` | 0.01 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.0156 ± 0.0003 |
| `base_new_value` | 0.05 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.0156 ± 0.0003 |
| `new_value__mixed_70_30` | 0 | 0.801 ± 0.056 | 1.000 ± 0.000 | 0.602 ± 0.112 | 0.0157 ± 0.0004 |
| `new_value__mixed_70_30` | 0.01 | 0.801 ± 0.056 | 1.000 ± 0.000 | 0.602 ± 0.112 | 0.0157 ± 0.0004 |
| `new_value__mixed_70_30` | 0.05 | 0.801 ± 0.056 | 1.000 ± 0.000 | 0.602 ± 0.112 | 0.0157 ± 0.0004 |
| `new_value__mixed_50_50` | 0 | 0.767 ± 0.042 | 1.000 ± 0.000 | 0.535 ± 0.085 | 0.0158 ± 0.0004 |
| `new_value__mixed_50_50` | 0.01 | 0.767 ± 0.042 | 1.000 ± 0.000 | 0.535 ± 0.085 | 0.0158 ± 0.0004 |
| `new_value__mixed_50_50` | 0.05 | 0.767 ± 0.042 | 1.000 ± 0.000 | 0.535 ± 0.085 | 0.0158 ± 0.0004 |
| `base_unit` | 0 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.7322 ± 0.0107 |
| `base_unit` | 0.01 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.7322 ± 0.0107 |
| `base_unit` | 0.05 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.7322 ± 0.0107 |
| `new_value__type_null_spike` | 0 | 1.000 ± 0.000 | 1.000 ± 0.000 | — | 0.0000 ± 0.0000 |
| `new_value__type_null_spike` | 0.01 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.0007 ± 0.0000 |
| `new_value__type_null_spike` | 0.05 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.0007 ± 0.0000 |

## 14. Write-Audit-Publish theo cả bảng (wap_table, M14)

`wap_table` mô phỏng Write-Audit-Publish trên nhánh Iceberg: khi có sự cố mở trên một bảng, nhánh audit không được fast-forward, nên **mọi** báo cáo đọc bảng đó (dù không đọc cột lỗi) giữ kết quả lần làm mới trước, có nhãn. Khác `cb_single` (giữ mọi báo cáo khi có sự cố ở bất kỳ đâu) và `cb_branch` (chỉ giữ báo cáo đọc cột của sự cố). Trong 16 báo cáo, 14 báo cáo đọc `lineitem`; 2 báo cáo không đọc (`order_status_mix`, `orders_total`), nên wap_table **không** trùng cb_single trên TPC-H: hai chiến lược khác nhau đúng ở các báo cáo đó.

### 14.1 new_value (`l_returnflag` = 'X') · `base_new_value`

| Chiến lược | unnecessary_holds | staleness_mean | err_mean | n_held | wrong_unlabeled | bad_unlabeled_or_stale |
|---|---|---|---|---|---|---|
| Circuit breaker một điểm | 110.0 ± 0.0 | 3.44 ± 0.00 | 0.0019 ± 0.0001 | 160.0 ± 0.0 | 0.0 ± 0.0 | 157.0 ± 1.3 |
| Write-Audit-Publish theo cả bảng (đối chứng, M14) | 90.0 ± 0.0 | 3.01 ± 0.00 | 0.0019 ± 0.0001 | 140.0 ± 0.0 | 0.0 ± 0.0 | 137.0 ± 1.3 |
| Circuit breaker từng nhánh | 10.0 ± 0.0 | 1.29 ± 0.00 | 0.0019 ± 0.0001 | 60.0 ± 0.0 | 0.0 ± 0.0 | 60.0 ± 0.0 |
| Cổng + hoàn tác theo sự kiện (đề tài) | 10.0 ± 0.0 | 0.00 ± 0.00 | 0.0009 ± 0.0000 | 60.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |

### 14.2 unit (`l_extendedprice` × 1000) · `base_unit`

| Chiến lược | unnecessary_holds | staleness_mean | err_mean | n_held | wrong_unlabeled | bad_unlabeled_or_stale |
|---|---|---|---|---|---|---|
| Circuit breaker một điểm | 100.2 ± 0.2 | 3.44 ± 0.00 | 0.0122 ± 0.0028 | 160.0 ± 0.0 | 0.0 ± 0.0 | 157.0 ± 1.3 |
| Write-Audit-Publish theo cả bảng (đối chứng, M14) | 80.2 ± 0.2 | 3.01 ± 0.00 | 0.0122 ± 0.0028 | 140.0 ± 0.0 | 0.0 ± 0.0 | 137.0 ± 1.3 |
| Circuit breaker từng nhánh | 0.2 ± 0.2 | 1.29 ± 0.00 | 0.0122 ± 0.0028 | 60.0 ± 0.0 | 0.0 ± 0.0 | 57.0 ± 1.3 |
| Cổng + hoàn tác theo sự kiện (đề tài) | 0.0 ± 0.0 | 0.00 ± 0.00 | 0.0062 ± 0.0025 | 59.8 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 |

### 14.3 null_spike (`l_discount` = NULL) · `new_value__type_null_spike`

| Chiến lược | unnecessary_holds | staleness_mean | err_mean | n_held | wrong_unlabeled | bad_unlabeled_or_stale |
|---|---|---|---|---|---|---|
| Circuit breaker một điểm | 130.1 ± 0.1 | 3.44 ± 0.00 | 0.0021 ± 0.0001 | 160.0 ± 0.0 | 0.0 ± 0.0 | 157.0 ± 1.3 |
| Write-Audit-Publish theo cả bảng (đối chứng, M14) | 110.0 ± 0.1 | 3.01 ± 0.00 | 0.0021 ± 0.0001 | 140.0 ± 0.0 | 0.0 ± 0.0 | 137.0 ± 1.3 |
| Circuit breaker từng nhánh | 10.1 ± 0.1 | 0.86 ± 0.00 | 0.0021 ± 0.0001 | 40.0 ± 0.0 | 0.0 ± 0.0 | 40.0 ± 0.0 |
| Cổng + hoàn tác theo sự kiện (đề tài) | 0.1 ± 0.1 | 0.64 ± 0.00 | 0.0021 ± 0.0001 | 30.0 ± 0.0 | 0.0 ± 0.0 | 30.0 ± 0.0 |

## 15. Chỉ số kết hợp độ cũ và sai số (M14)

Kiểm mã (`bench/replay.py::_metrics`): err_mean lấy `deviation(hiển thị, truth[B])` với B là **lô hiện tại**, không phải lô dữ liệu đang hiện (`read_batch`). Vì vậy err_mean đã phạt số cũ, và err_now_mean (định nghĩa trong đề bài M14: so với đáp án ở lô hiện tại, cùng tập báo cáo) trùng err_mean. Chênh lớn nhất giữa hai chỉ số qua mọi cấu hình, chiến lược, tổ hợp tham số: 0. bad_unlabeled_or_stale đếm cặp (r, B) hiện số lệch đáp án hiện tại quá tau mà **không có nhãn hoặc đang cũ** (B − read_batch > 0): số cũ có nhãn vẫn bị tính, số đã làm sạch có nhãn và mới thì không.

### 15.1 new_value (`l_returnflag` = 'X') · `base_new_value`

| Chiến lược | err_mean | err_now_mean | err_now_max | staleness_mean | wrong_unlabeled | stale_unlabeled | bad_unlabeled_or_stale |
|---|---|---|---|---|---|---|---|
| Không làm gì | 0.2506 ± 0.0000 | 0.2506 ± 0.0000 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 50.0 ± 0.0 | 0.0 ± 0.0 | 50.0 ± 0.0 |
| Chỉ cảnh báo | 0.2506 ± 0.0000 | 0.2506 ± 0.0000 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Circuit breaker một điểm | 0.0019 ± 0.0001 | 0.0019 ± 0.0001 | 0.0162 ± 0.0011 | 3.44 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 157.0 ± 1.3 |
| Write-Audit-Publish theo cả bảng (đối chứng, M14) | 0.0019 ± 0.0001 | 0.0019 ± 0.0001 | 0.0162 ± 0.0011 | 3.01 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 137.0 ± 1.3 |
| Circuit breaker từng nhánh | 0.0019 ± 0.0001 | 0.0019 ± 0.0001 | 0.0162 ± 0.0011 | 1.29 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 60.0 ± 0.0 |
| Chỉ ghim snapshot | 0.0019 ± 0.0001 | 0.0019 ± 0.0001 | 0.0162 ± 0.0011 | 1.29 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 60.0 ± 0.0 |
| Cổng + hoàn tác theo sự kiện (đề tài) | 0.0009 ± 0.0000 | 0.0009 ± 0.0000 | 0.0028 ± 0.0001 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + khung nhìn sạch theo kiểu lỗi (M14) | 0.0008 ± 0.0000 | 0.0008 ± 0.0000 | 0.0027 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |

### 15.2 unit (`l_extendedprice` × 1000) · `base_unit`

| Chiến lược | err_mean | err_now_mean | err_now_max | staleness_mean | wrong_unlabeled | stale_unlabeled | bad_unlabeled_or_stale |
|---|---|---|---|---|---|---|---|
| Không làm gì | 0.5770 ± 0.0104 | 0.5770 ± 0.0104 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 59.8 ± 0.2 | 0.0 ± 0.0 | 59.8 ± 0.2 |
| Chỉ cảnh báo | 0.5770 ± 0.0104 | 0.5770 ± 0.0104 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Circuit breaker một điểm | 0.0122 ± 0.0028 | 0.0122 ± 0.0028 | 0.1800 ± 0.0359 | 3.44 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 157.0 ± 1.3 |
| Write-Audit-Publish theo cả bảng (đối chứng, M14) | 0.0122 ± 0.0028 | 0.0122 ± 0.0028 | 0.1800 ± 0.0359 | 3.01 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 137.0 ± 1.3 |
| Circuit breaker từng nhánh | 0.0122 ± 0.0028 | 0.0122 ± 0.0028 | 0.1800 ± 0.0359 | 1.29 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 57.0 ± 1.3 |
| Chỉ ghim snapshot | 0.0122 ± 0.0028 | 0.0122 ± 0.0028 | 0.1800 ± 0.0359 | 1.29 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 57.0 ± 1.3 |
| Cổng + hoàn tác theo sự kiện (đề tài) | 0.0062 ± 0.0025 | 0.0062 ± 0.0025 | 0.0750 ± 0.0354 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + khung nhìn sạch theo kiểu lỗi (M14) | 0.0062 ± 0.0025 | 0.0062 ± 0.0025 | 0.0750 ± 0.0354 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |

### 15.3 null_spike (`l_discount` = NULL) · `new_value__type_null_spike`

| Chiến lược | err_mean | err_now_mean | err_now_max | staleness_mean | wrong_unlabeled | stale_unlabeled | bad_unlabeled_or_stale |
|---|---|---|---|---|---|---|---|
| Không làm gì | 0.0003 ± 0.0000 | 0.0003 ± 0.0000 | 0.0010 ± 0.0000 | 0.00 ± 0.00 | 29.9 ± 0.1 | 0.0 ± 0.0 | 29.9 ± 0.1 |
| Chỉ cảnh báo | 0.0003 ± 0.0000 | 0.0003 ± 0.0000 | 0.0010 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Circuit breaker một điểm | 0.0021 ± 0.0001 | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 3.44 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 157.0 ± 1.3 |
| Write-Audit-Publish theo cả bảng (đối chứng, M14) | 0.0021 ± 0.0001 | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 3.01 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 137.0 ± 1.3 |
| Circuit breaker từng nhánh | 0.0021 ± 0.0001 | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 0.86 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 40.0 ± 0.0 |
| Chỉ ghim snapshot | 0.0021 ± 0.0001 | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 0.86 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 40.0 ± 0.0 |
| Cổng + hoàn tác theo sự kiện (đề tài) | 0.0021 ± 0.0001 | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 0.64 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 30.0 ± 0.0 |
| Cổng + khung nhìn sạch theo kiểu lỗi (M14) | 0.0021 ± 0.0001 | 0.0021 ± 0.0001 | 0.0162 ± 0.0011 | 0.64 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 30.0 ± 0.0 |

## 16. Chỗ cổng thua (M14)

Mọi (cấu hình, đối chứng, chỉ số) mà cổng **cao hơn** đối chứng (chỉ số càng thấp càng tốt) với KTC 95% của hiệu theo cặp seed không chứa 0, tham số replay mặc định. Cổng chính gate_revert_event so với cb_branch, wap_table, gate_drop trên seed 0–19; gate_policy so với gate_revert_event, gate_drop, cb_branch trên tập giữ lại. Bảng sinh tự động, không lọc tay.

| Cấu hình | Tập seed | Cổng | Đối chứng | Chỉ số | Cổng so với đối chứng |
|---|---|---|---|---|---|
| `base_new_value` | seed 0–19 | gate_revert_event | gate_drop | err_mean | 0.0009 so với 0.0008; hiệu +0.0002, KTC 95% [+0.0002, +0.0002] |
| `new_value__rate_0.1` | seed 0–19 | gate_revert_event | gate_drop | err_mean | 0.0001 so với 0.0001; hiệu +0.0000, KTC 95% [+0.0000, +0.0000] |
| `new_value__rate_0.1` | seed 0–19 | gate_revert_event | gate_drop | err_max | 0.0004 so với 0.0003; hiệu +0.0001, KTC 95% [+0.0000, +0.0002] |
| `new_value__rate_0.5` | seed 0–19 | gate_revert_event | gate_drop | err_mean | 0.0005 so với 0.0004; hiệu +0.0001, KTC 95% [+0.0001, +0.0001] |
| `new_value__update_frac_0.7` | seed 0–19 | gate_revert_event | gate_drop | err_mean | 0.0048 so với 0.0039; hiệu +0.0008, KTC 95% [+0.0008, +0.0008] |
| `new_value__duration_1` | seed 0–19 | gate_revert_event | gate_drop | err_mean | 0.0002 so với 0.0002; hiệu +0.0000, KTC 95% [+0.0000, +0.0001] |
| `new_value__duration_20` | seed 0–19 | gate_revert_event | gate_drop | err_mean | 0.0036 so với 0.0030; hiệu +0.0006, KTC 95% [+0.0006, +0.0006] |
| `new_value__fix_after_2` | seed 0–19 | gate_revert_event | gate_drop | err_mean | 0.0007 so với 0.0006; hiệu +0.0001, KTC 95% [+0.0001, +0.0001] |
| `new_value__fix_after_20` | seed 0–19 | gate_revert_event | gate_drop | err_mean | 0.0013 so với 0.0011; hiệu +0.0002, KTC 95% [+0.0002, +0.0002] |
| `new_value__fix_after_null` | seed 0–19 | gate_revert_event | gate_drop | err_mean | 0.0017 so với 0.0014; hiệu +0.0003, KTC 95% [+0.0003, +0.0003] |
| `new_value__precision_0.9` | seed 0–19 | gate_revert_event | gate_drop | err_mean | 0.0009 so với 0.0008; hiệu +0.0001, KTC 95% [+0.0001, +0.0002] |
| `new_value__precision_0.7` | seed 0–19 | gate_revert_event | gate_drop | err_mean | 0.0009 so với 0.0008; hiệu +0.0001, KTC 95% [+0.0001, +0.0001] |
| `new_value__detector_rules` | seed 0–19 | gate_revert_event | gate_drop | err_mean | 0.0009 so với 0.0008; hiệu +0.0002, KTC 95% [+0.0002, +0.0002] |
| `unit__recall_0.5` | seed 0–19 | gate_revert_event | cb_branch | wrong_releases | 0.4000 so với 0.0000; hiệu +0.4000, KTC 95% [+0.0159, +0.7841] |
| `unit__recall_0.5` | seed 0–19 | gate_revert_event | wap_table | wrong_releases | 0.4000 so với 0.0000; hiệu +0.4000, KTC 95% [+0.0159, +0.7841] |
| `new_value__mixed_70_30` | seed 0–19 | gate_revert_event | gate_drop | err_mean | 0.0006 so với 0.0005; hiệu +0.0001, KTC 95% [+0.0001, +0.0002] |
| `new_value__mixed_50_50` | seed 0–19 | gate_revert_event | gate_drop | err_mean | 0.0005 so với 0.0004; hiệu +0.0001, KTC 95% [+0.0001, +0.0001] |
| `new_value__mixed_50_50` | seed 0–19 | gate_revert_event | gate_drop | err_max | 0.0019 so với 0.0014; hiệu +0.0004, KTC 95% [+0.0001, +0.0008] |

## 17. Quy công từng thành phần (B4)

Thành phần nào của cổng tạo ra lợi ích nào, ở kiểu lỗi nào. Mỗi dòng là một cặp chiến lược `A − B` khác nhau đúng ở thành phần đó (SPEC §24.2); số lấy từ các lần chạy đã có, không chạy lại. Hiệu theo cặp seed, tham số replay mặc định, tau = 0 (hai dòng phép thử độ nhạy thêm tau = 0.01). Mọi độ đo thấp hơn là tốt hơn. Một hiệu **có ý nghĩa** khi KTC 95% của nó không chứa 0; ô tóm tắt chỉ ghi hiệu có ý nghĩa, phần xấu hơn in đậm. Bảng chi tiết (17.2) ghi đủ mọi hiệu kèm nửa KTC 95%.

### 17.1 Tóm tắt

| Thành phần | A − B | new_value | unit | null_spike | unit, không sửa |
|---|---|---|---|---|---|
| Lineage theo bảng (thay vì một công tắc cho mọi báo cáo) | `wap_table` − `cb_single` | tốt hơn: độ cũ -0.43, giữ không cần thiết -20.0 | tốt hơn: độ cũ -0.43, giữ không cần thiết -20.0 | tốt hơn: độ cũ -0.43, giữ không cần thiết -20.0 | tốt hơn: độ cũ -2.31, giữ không cần thiết -72.0 |
| Lineage theo cột (thay vì theo bảng) | `cb_branch` − `wap_table` | tốt hơn: độ cũ -1.72, giữ không cần thiết -80.0 | tốt hơn: độ cũ -1.72, giữ không cần thiết -80.0 | tốt hơn: độ cũ -2.15, giữ không cần thiết -100.0 | tốt hơn: độ cũ -9.25, giữ không cần thiết -288.0 |
| Ghim về lô sạch cuối (thay vì giữ lần hiển thị trước) | `pin_only` − `cb_branch` | không đổi | không đổi | không đổi | không đổi |
| Pin làm lối lùi (thay vì hiện số mới kèm cảnh báo) | `pin_only` − `alert_only` | tốt hơn: sai số -0.2487; **xấu hơn: độ cũ +1.29, giữ không cần thiết +10.0** | tốt hơn: sai số -0.5648; **xấu hơn: độ cũ +1.29, giữ không cần thiết +0.2** | **xấu hơn: sai số +0.0018, độ cũ +0.86, giữ không cần thiết +10.1** | tốt hơn: sai số -0.8921; **xấu hơn: độ cũ +6.94, giữ không cần thiết +0.2** |
| Phép thử độ nhạy, không khung nhìn sạch | `hyp_pin` − `pin_only` | không đổi | tốt hơn: sai số -3.2e-06, độ cũ -0.00098, giữ không cần thiết -0.2 | tốt hơn: độ cũ -0.21, giữ không cần thiết -10.0 | tốt hơn: sai số -1.4e-06, độ cũ -0.00043, giữ không cần thiết -0.2 |
| Phép thử độ nhạy, không khung nhìn sạch (tau = 0.01) | `hyp_pin` − `pin_only` | tốt hơn: độ cũ -0.86, giữ không cần thiết -40.0 | tốt hơn: sai số -3.2e-06, độ cũ -0.00098, giữ không cần thiết -0.2 | tốt hơn: độ cũ -0.86, giữ không cần thiết -40.0 | tốt hơn: sai số -1.4e-06, độ cũ -0.00043, giữ không cần thiết -0.2 |
| Phép thử độ nhạy, có khung nhìn sạch | `gate_revert_event` − `lin_clean` | không đổi | tốt hơn: giữ không cần thiết -0.2 | tốt hơn: độ cũ -0.21, giữ không cần thiết -10.0 | tốt hơn: giữ không cần thiết -0.2 |
| Phép thử độ nhạy, có khung nhìn sạch (tau = 0.01) | `gate_revert_event` − `lin_clean` | tốt hơn: giữ không cần thiết -40.0 | tốt hơn: giữ không cần thiết -0.2 | tốt hơn: độ cũ -0.86, giữ không cần thiết -40.0 | tốt hơn: giữ không cần thiết -0.2 |
| Khung nhìn sạch, không phép thử | `lin_clean` − `pin_only` | tốt hơn: sai số -0.0010, độ cũ -1.29 | tốt hơn: sai số -0.0060, độ cũ -1.29 | không đổi | tốt hơn: sai số -0.0322, độ cũ -6.94 |
| Khung nhìn sạch, có phép thử | `gate_revert_event` − `hyp_pin` | tốt hơn: sai số -0.0010, độ cũ -1.29 | tốt hơn: sai số -0.0060, độ cũ -1.29 | không đổi | tốt hơn: sai số -0.0322, độ cũ -6.94 |
| Hoàn tác theo sự kiện thay vì loại dòng | `gate_revert_event` − `gate_drop` | **xấu hơn: sai số +0.0002** | tốt hơn: sai số -0.0009 | không đổi | tốt hơn: sai số -0.0018 |
| Hoàn tác theo sự kiện thay vì theo cột | `gate_revert_event` − `gate_revert` | tốt hơn: sai số -0.0107 | không đổi | không đổi | không đổi |

### 17.2.1 Chi tiết · new_value · `base_new_value` · 20 seed

| Thành phần | A − B | err_mean | staleness_mean | unnecessary_holds | wrong_releases |
|---|---|---|---|---|---|
| Lineage theo bảng (thay vì một công tắc cho mọi báo cáo) | `wap_table` − `cb_single` | +0.0000 ± 0.0000 | -0.43 ± 0.00 | -20.0 ± 0.0 | +0.0 ± 0.0 |
| Lineage theo cột (thay vì theo bảng) | `cb_branch` − `wap_table` | +0.0000 ± 0.0000 | -1.72 ± 0.00 | -80.0 ± 0.0 | +0.0 ± 0.0 |
| Ghim về lô sạch cuối (thay vì giữ lần hiển thị trước) | `pin_only` − `cb_branch` | +0.0000 ± 0.0000 | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| Pin làm lối lùi (thay vì hiện số mới kèm cảnh báo) | `pin_only` − `alert_only` | -0.2487 ± 0.0001 | +1.29 ± 0.00 | +10.0 ± 0.0 | +0.0 ± 0.0 |
| Phép thử độ nhạy, không khung nhìn sạch | `hyp_pin` − `pin_only` | +0.0000 ± 0.0000 | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| Phép thử độ nhạy, không khung nhìn sạch (tau = 0.01) | `hyp_pin` − `pin_only` | +0.0000 ± 0.0000 | -0.86 ± 0.00 | -40.0 ± 0.0 | +0.0 ± 0.0 |
| Phép thử độ nhạy, có khung nhìn sạch | `gate_revert_event` − `lin_clean` | +0.0000 ± 0.0000 | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| Phép thử độ nhạy, có khung nhìn sạch (tau = 0.01) | `gate_revert_event` − `lin_clean` | +0.0000 ± 0.0000 | +0.00 ± 0.00 | -40.0 ± 0.0 | +0.0 ± 0.0 |
| Khung nhìn sạch, không phép thử | `lin_clean` − `pin_only` | -0.0010 ± 0.0001 | -1.29 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| Khung nhìn sạch, có phép thử | `gate_revert_event` − `hyp_pin` | -0.0010 ± 0.0001 | -1.29 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| Hoàn tác theo sự kiện thay vì loại dòng | `gate_revert_event` − `gate_drop` | +0.0002 ± 0.0000 | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| Hoàn tác theo sự kiện thay vì theo cột | `gate_revert_event` − `gate_revert` | -0.0107 ± 0.0002 | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |

### 17.2.2 Chi tiết · unit · `base_unit` · 20 seed

| Thành phần | A − B | err_mean | staleness_mean | unnecessary_holds | wrong_releases |
|---|---|---|---|---|---|
| Lineage theo bảng (thay vì một công tắc cho mọi báo cáo) | `wap_table` − `cb_single` | +0.0000 ± 0.0000 | -0.43 ± 0.00 | -20.0 ± 0.0 | +0.0 ± 0.0 |
| Lineage theo cột (thay vì theo bảng) | `cb_branch` − `wap_table` | +0.0000 ± 0.0000 | -1.72 ± 0.00 | -80.0 ± 0.0 | +0.0 ± 0.0 |
| Ghim về lô sạch cuối (thay vì giữ lần hiển thị trước) | `pin_only` − `cb_branch` | +0.0000 ± 0.0000 | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| Pin làm lối lùi (thay vì hiện số mới kèm cảnh báo) | `pin_only` − `alert_only` | -0.5648 ± 0.0099 | +1.29 ± 0.00 | +0.2 ± 0.2 | +0.0 ± 0.0 |
| Phép thử độ nhạy, không khung nhìn sạch | `hyp_pin` − `pin_only` | -3.2e-06 ± 0.0000 | -0.00098 ± 0.00 | -0.2 ± 0.2 | +0.0 ± 0.0 |
| Phép thử độ nhạy, không khung nhìn sạch (tau = 0.01) | `hyp_pin` − `pin_only` | -3.2e-06 ± 0.0000 | -0.00098 ± 0.00 | -0.2 ± 0.2 | +0.0 ± 0.0 |
| Phép thử độ nhạy, có khung nhìn sạch | `gate_revert_event` − `lin_clean` | +0.0000 ± 0.0000 | +0.00 ± 0.00 | -0.2 ± 0.2 | +0.0 ± 0.0 |
| Phép thử độ nhạy, có khung nhìn sạch (tau = 0.01) | `gate_revert_event` − `lin_clean` | +0.0000 ± 0.0000 | +0.00 ± 0.00 | -0.2 ± 0.2 | +0.0 ± 0.0 |
| Khung nhìn sạch, không phép thử | `lin_clean` − `pin_only` | -0.0060 ± 0.0023 | -1.29 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| Khung nhìn sạch, có phép thử | `gate_revert_event` − `hyp_pin` | -0.0060 ± 0.0023 | -1.29 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| Hoàn tác theo sự kiện thay vì loại dòng | `gate_revert_event` − `gate_drop` | -0.0009 ± 0.0008 | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| Hoàn tác theo sự kiện thay vì theo cột | `gate_revert_event` − `gate_revert` | +0.0000 ± 0.0000 | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |

### 17.2.3 Chi tiết · null_spike · `new_value__type_null_spike` · 20 seed

| Thành phần | A − B | err_mean | staleness_mean | unnecessary_holds | wrong_releases |
|---|---|---|---|---|---|
| Lineage theo bảng (thay vì một công tắc cho mọi báo cáo) | `wap_table` − `cb_single` | +0.0000 ± 0.0000 | -0.43 ± 0.00 | -20.0 ± 0.0 | +0.0 ± 0.0 |
| Lineage theo cột (thay vì theo bảng) | `cb_branch` − `wap_table` | +0.0000 ± 0.0000 | -2.15 ± 0.00 | -100.0 ± 0.0 | +0.0 ± 0.0 |
| Ghim về lô sạch cuối (thay vì giữ lần hiển thị trước) | `pin_only` − `cb_branch` | +0.0000 ± 0.0000 | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| Pin làm lối lùi (thay vì hiện số mới kèm cảnh báo) | `pin_only` − `alert_only` | +0.0018 ± 0.0001 | +0.86 ± 0.00 | +10.1 ± 0.1 | +0.0 ± 0.0 |
| Phép thử độ nhạy, không khung nhìn sạch | `hyp_pin` − `pin_only` | +0.0000 ± 0.0000 | -0.21 ± 0.00 | -10.0 ± 0.0 | +0.0 ± 0.0 |
| Phép thử độ nhạy, không khung nhìn sạch (tau = 0.01) | `hyp_pin` − `pin_only` | — | -0.86 ± 0.00 | -40.0 ± 0.0 | +0.0 ± 0.0 |
| Phép thử độ nhạy, có khung nhìn sạch | `gate_revert_event` − `lin_clean` | +0.0000 ± 0.0000 | -0.21 ± 0.00 | -10.0 ± 0.0 | +0.0 ± 0.0 |
| Phép thử độ nhạy, có khung nhìn sạch (tau = 0.01) | `gate_revert_event` − `lin_clean` | — | -0.86 ± 0.00 | -40.0 ± 0.0 | +0.0 ± 0.0 |
| Khung nhìn sạch, không phép thử | `lin_clean` − `pin_only` | +0.0000 ± 0.0000 | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| Khung nhìn sạch, có phép thử | `gate_revert_event` − `hyp_pin` | +0.0000 ± 0.0000 | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| Hoàn tác theo sự kiện thay vì loại dòng | `gate_revert_event` − `gate_drop` | +0.0000 ± 0.0000 | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| Hoàn tác theo sự kiện thay vì theo cột | `gate_revert_event` − `gate_revert` | +0.0000 ± 0.0000 | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |

### 17.2.4 Chi tiết · unit, không sửa · `unit__fix_after_null` · 20 seed

| Thành phần | A − B | err_mean | staleness_mean | unnecessary_holds | wrong_releases |
|---|---|---|---|---|---|
| Lineage theo bảng (thay vì một công tắc cho mọi báo cáo) | `wap_table` − `cb_single` | +0.0000 ± 0.0000 | -2.31 ± 0.00 | -72.0 ± 0.0 | +0.0 ± 0.0 |
| Lineage theo cột (thay vì theo bảng) | `cb_branch` − `wap_table` | +0.0000 ± 0.0000 | -9.25 ± 0.00 | -288.0 ± 0.0 | +0.0 ± 0.0 |
| Ghim về lô sạch cuối (thay vì giữ lần hiển thị trước) | `pin_only` − `cb_branch` | +0.0000 ± 0.0000 | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| Pin làm lối lùi (thay vì hiện số mới kèm cảnh báo) | `pin_only` − `alert_only` | -0.8921 ± 0.0186 | +6.94 ± 0.00 | +0.2 ± 0.2 | +0.0 ± 0.0 |
| Phép thử độ nhạy, không khung nhìn sạch | `hyp_pin` − `pin_only` | -1.4e-06 ± 0.0000 | -0.00043 ± 0.00 | -0.2 ± 0.2 | +0.0 ± 0.0 |
| Phép thử độ nhạy, không khung nhìn sạch (tau = 0.01) | `hyp_pin` − `pin_only` | -1.4e-06 ± 0.0000 | -0.00043 ± 0.00 | -0.2 ± 0.2 | +0.0 ± 0.0 |
| Phép thử độ nhạy, có khung nhìn sạch | `gate_revert_event` − `lin_clean` | +0.0000 ± 0.0000 | +0.00 ± 0.00 | -0.2 ± 0.2 | +0.0 ± 0.0 |
| Phép thử độ nhạy, có khung nhìn sạch (tau = 0.01) | `gate_revert_event` − `lin_clean` | +0.0000 ± 0.0000 | +0.00 ± 0.00 | -0.2 ± 0.2 | +0.0 ± 0.0 |
| Khung nhìn sạch, không phép thử | `lin_clean` − `pin_only` | -0.0322 ± 0.0068 | -6.94 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| Khung nhìn sạch, có phép thử | `gate_revert_event` − `hyp_pin` | -0.0322 ± 0.0068 | -6.94 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| Hoàn tác theo sự kiện thay vì loại dòng | `gate_revert_event` − `gate_drop` | -0.0018 ± 0.0014 | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
| Hoàn tác theo sự kiện thay vì theo cột | `gate_revert_event` − `gate_revert` | +0.0000 ± 0.0000 | +0.00 ± 0.00 | +0.0 ± 0.0 | +0.0 ± 0.0 |
