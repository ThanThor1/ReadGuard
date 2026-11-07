# Báo cáo benchmark ContractGate: cách ly theo từng báo cáo ở tầng đọc

> Sinh tự động bằng `python -m cg report` từ `runs/`. **Mẫu cố định:** mọi mục, bảng, hàng, cột luôn có mặt theo cùng thứ tự qua mọi lần đo; ô chưa có dữ liệu ghi `—`. Số dạng `trung bình ± nửa KTC 95%`. Số liệu, trừ thời gian chạy, tất định theo seed. Đặc tả: `SPEC.md`; quyết định: `DECISIONS.md`.

## 0. Thông tin lần đo

| Mục | Giá trị |
|---|---|
| Thời điểm sinh báo cáo | 2026-11-07 05:14 |
| Commit git | 59f2bd4 (có thay đổi chưa commit trong cg/, reports/, configs/) |
| Phần mềm | Python 3.11.15 · DuckDB 2.0.0 · sqlglot 30.30.0 · pandas 3.1.1 · numpy 2.4.6 |
| Máy | AMD Ryzen 5 6600H with Radeon Graphics × 12 luồng, RAM 14.3 GB |
| Cấu hình đã chạy đủ seed / dự kiến | 32 / 32 |
| Lần chạy (cấu hình × seed) đã xong / dự kiến | 640 / 640 |
| Tổng thời gian chạy, cộng mọi lần chạy (giây) | 72,022 |
| Một lần chạy SF 0.1 × 100 lô: trung bình / lớn nhất (giây) | 112.5 / 133.1 |
| Chạy song song | 4 tiến trình × 3 luồng DuckDB |
| Lệnh tái lập | `python -m cg gen-configs && python -m cg run-all --configs configs --jobs 4 && python -m cg plot && python -m cg report` |

## 1. Thiết lập thí nghiệm

| Mục | Giá trị |
|---|---|
| Dữ liệu | TPC-H SF 0.1 (DuckDB `dbgen`), 100 lô thay đổi sau lô 0; mỗi lô xóa và chèn 0.001·N0 đơn, cập nhật theo `update_frac` = 0.3 |
| Seed | 20 seed (0–19), hai luồng sạch/bẩn cùng seed |
| Drift gốc new_value | `l_returnflag`: 'R' → 'X', lô 20–24, rate 0.1 |
| Drift gốc unit | `l_extendedprice` × 1000, lô 20–24, rate 1 |
| Drift phụ null_spike | `l_discount` = NULL, lô 20–24, rate 0.1 |
| Bộ phát hiện mặc định | Oracle, event_precision = event_recall = 1.0 |
| Báo cáo | 16 báo cáo (`reports/*.yaml`), 3 dashboard: sales, finance, ops |
| Tham số replay mặc định | tau = 0, refresh_every = 1, batch_fp = 0, batch_fn = 0, hyp_set = default |
| Cửa sổ đánh giá | từ start_batch của drift tới lô cuối có sự cố mở, cộng 5 lô (cắt ở lô cuối). Hậu tố `_all`: lô 1–100 |
| Hạn giữ | N_MAX_HOLD = 48 lô: cổng giữ quá 48 lô thì chuyển sang `warn` (§8.4) |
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
| `gate_revert` | Cổng + hoàn tác (đề tài) | cổng §8.4 đầy đủ (khung nhìn sạch hoàn tác) |

**Chỉ số (§11.4)**

| Chỉ số | Định nghĩa |
|---|---|
| `err_mean / err_max` | trung bình / lớn nhất của deviation(hiển thị, đáp án) trên các báo cáo bị ảnh hưởng thật ít nhất một lần trong cửa sổ |
| `staleness_mean` | trung bình B − lô dữ liệu đang hiển thị |
| `unnecessary_holds` | số cặp (báo cáo, lô) bị giữ (clean, pin, giữ của CB) mà không bị ảnh hưởng thật |
| `wrong_releases` | số cặp không giữ, bị ảnh hưởng thật, và không ở chế độ warn |
| `wrong_unlabeled` | số cặp hiển thị lệch đáp án quá tau mà không có nhãn |
| `hold_precision / recall / f1` | của quyết định giữ so với nhãn bị ảnh hưởng thật |
| `range_coverage` | tỉ lệ cặp pass/clean mà đáp án nằm trong [min, max] (scalar, grouped) |
| `pin_fallback_rate` | tỉ lệ cặp bị giữ mà chế độ là pin |
| `mark_precision / recall` | đánh dấu sự kiện nghi lỗi so với nhãn thật |
| `cost_ms_per_batch` | ms mỗi lô theo phase |
| `storage_ratio` | byte parquet của `dirty_lineitem_log` / `dirty_cur_lineitem` |

## 2. Bảng chính: tham số mặc định, cửa sổ đánh giá

### 2.1 new_value (`l_returnflag` = 'X') · cấu hình `base_new_value` · 20 seed

| Chiến lược | err_mean | err_max | staleness_mean | unnecessary_holds | wrong_releases | wrong_unlabeled | hold_precision | hold_recall | hold_f1 | range_coverage | pin_fallback_rate |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Không làm gì | 0.4003 ± 0.0000 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 405.0 ± 0.0 | 405.0 ± 0.0 | — | 0.000 ± 0.000 | 0.000 ± 0.000 | — | — |
| Chỉ cảnh báo | 0.4003 ± 0.0000 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | — | 0.000 ± 0.000 | 0.000 ± 0.000 | — | — |
| Circuit breaker một điểm | 0.1329 ± 0.0004 | 0.8053 ± 0.0011 | 41.00 ± 0.00 | 891.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.312 ± 0.000 | 1.000 ± 0.000 | 0.476 ± 0.000 | — | 0.000 ± 0.000 |
| Circuit breaker từng nhánh | 0.1329 ± 0.0004 | 0.8053 ± 0.0011 | 15.38 ± 0.00 | 81.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.833 ± 0.000 | 1.000 ± 0.000 | 0.909 ± 0.000 | — | 0.000 ± 0.000 |
| Chỉ ghim snapshot | 0.1329 ± 0.0004 | 0.8053 ± 0.0011 | 15.38 ± 0.00 | 81.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.833 ± 0.000 | 1.000 ± 0.000 | 0.909 ± 0.000 | — | 1.000 ± 0.000 |
| Cổng + loại dòng (drop) | 0.1647 ± 0.0001 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 48.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.833 ± 0.000 | 0.593 ± 0.000 | 0.693 ± 0.000 | 1.000 ± 0.000 | 0.000 ± 0.000 |
| Cổng + hoàn tác (đề tài) | 0.1650 ± 0.0001 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 48.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.833 ± 0.000 | 0.593 ± 0.000 | 0.693 ± 0.000 | 1.000 ± 0.000 | 0.000 ± 0.000 |

### 2.2 unit (`l_extendedprice` × 1000) · cấu hình `base_unit` · 20 seed

| Chiến lược | err_mean | err_max | staleness_mean | unnecessary_holds | wrong_releases | wrong_unlabeled | hold_precision | hold_recall | hold_f1 | range_coverage | pin_fallback_rate |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Không làm gì | 0.9553 ± 0.0176 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 485.8 ± 0.2 | 485.8 ± 0.2 | — | 0.000 ± 0.000 | 0.000 ± 0.000 | — | — |
| Chỉ cảnh báo | 0.9553 ± 0.0176 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | — | 0.000 ± 0.000 | 0.000 ± 0.000 | — | — |
| Circuit breaker một điểm | 0.1676 ± 0.0042 | 0.8053 ± 0.0011 | 41.00 ± 0.00 | 810.2 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.375 ± 0.000 | 1.000 ± 0.000 | 0.545 ± 0.000 | — | 0.000 ± 0.000 |
| Circuit breaker từng nhánh | 0.1676 ± 0.0042 | 0.8053 ± 0.0011 | 15.38 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.001 | 1.000 ± 0.000 | 1.000 ± 0.000 | — | 0.000 ± 0.000 |
| Chỉ ghim snapshot | 0.1676 ± 0.0042 | 0.8053 ± 0.0011 | 15.38 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.001 | 1.000 ± 0.000 | 1.000 ± 0.000 | — | 1.000 ± 0.000 |
| Cổng + loại dòng (drop) | 0.4114 ± 0.0076 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 | 0.593 ± 0.000 | 0.744 ± 0.000 | 1.000 ± 0.000 | 0.000 ± 0.000 |
| Cổng + hoàn tác (đề tài) | 0.4094 ± 0.0074 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 | 0.593 ± 0.000 | 0.744 ± 0.000 | 1.000 ± 0.000 | 0.000 ± 0.000 |

### 2.3 null_spike (`l_discount` = NULL) · cấu hình `new_value__type_null_spike` · 20 seed

| Chiến lược | err_mean | err_max | staleness_mean | unnecessary_holds | wrong_releases | wrong_unlabeled | hold_precision | hold_recall | hold_f1 | range_coverage | pin_fallback_rate |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Không làm gì | 0.0037 ± 0.0002 | 0.0230 ± 0.0010 | 0.00 ± 0.00 | 0.0 ± 0.0 | 242.9 ± 0.2 | 242.9 ± 0.2 | — | 0.000 ± 0.000 | 0.000 ± 0.000 | — | — |
| Chỉ cảnh báo | 0.0037 ± 0.0002 | 0.0230 ± 0.0010 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | — | 0.000 ± 0.000 | 0.000 ± 0.000 | — | — |
| Circuit breaker một điểm | 0.2072 ± 0.0005 | 0.8053 ± 0.0011 | 41.00 ± 0.00 | 1053.1 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.187 ± 0.000 | 1.000 ± 0.000 | 0.316 ± 0.000 | — | 0.000 ± 0.000 |
| Circuit breaker từng nhánh | 0.2072 ± 0.0005 | 0.8053 ± 0.0011 | 10.25 ± 0.00 | 81.1 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.750 ± 0.001 | 1.000 ± 0.000 | 0.857 ± 0.000 | — | 0.000 ± 0.000 |
| Chỉ ghim snapshot | 0.2072 ± 0.0005 | 0.8053 ± 0.0011 | 10.25 ± 0.00 | 81.1 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.750 ± 0.001 | 1.000 ± 0.000 | 0.857 ± 0.000 | — | 1.000 ± 0.000 |
| Cổng + loại dòng (drop) | 0.1024 ± 0.0003 | 0.7138 ± 0.0016 | 2.72 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 | 0.593 ± 0.001 | 0.744 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 |
| Cổng + hoàn tác (đề tài) | 0.1024 ± 0.0003 | 0.7138 ± 0.0016 | 2.72 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 | 0.593 ± 0.001 | 0.744 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 |

### 2.4 new_value (`l_returnflag` = 'X') · toàn bộ lô 1–100

| Chiến lược | err_mean_all | staleness_mean_all | unnecessary_holds_all | wrong_releases_all | wrong_unlabeled_all |
|---|---|---|---|---|---|
| Không làm gì | 0.3243 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 405.0 ± 0.0 | 405.0 ± 0.0 |
| Chỉ cảnh báo | 0.3243 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Circuit breaker một điểm | 0.1076 ± 0.0003 | 33.21 ± 0.00 | 891.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Circuit breaker từng nhánh | 0.1076 ± 0.0003 | 12.45 ± 0.00 | 81.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Chỉ ghim snapshot | 0.1076 ± 0.0003 | 12.45 ± 0.00 | 81.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + loại dòng (drop) | 0.1334 ± 0.0001 | 0.00 ± 0.00 | 48.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + hoàn tác (đề tài) | 0.1336 ± 0.0001 | 0.00 ± 0.00 | 48.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |

### 2.5 unit (`l_extendedprice` × 1000) · toàn bộ lô 1–100

| Chiến lược | err_mean_all | staleness_mean_all | unnecessary_holds_all | wrong_releases_all | wrong_unlabeled_all |
|---|---|---|---|---|---|
| Không làm gì | 0.7738 ± 0.0143 | 0.00 ± 0.00 | 0.0 ± 0.0 | 485.8 ± 0.2 | 485.8 ± 0.2 |
| Chỉ cảnh báo | 0.7738 ± 0.0143 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Circuit breaker một điểm | 0.1358 ± 0.0034 | 33.21 ± 0.00 | 810.2 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Circuit breaker từng nhánh | 0.1358 ± 0.0034 | 12.45 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Chỉ ghim snapshot | 0.1358 ± 0.0034 | 12.45 ± 0.00 | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + loại dòng (drop) | 0.3332 ± 0.0062 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + hoàn tác (đề tài) | 0.3316 ± 0.0060 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |

### 2.6 null_spike (`l_discount` = NULL) · toàn bộ lô 1–100

| Chiến lược | err_mean_all | staleness_mean_all | unnecessary_holds_all | wrong_releases_all | wrong_unlabeled_all |
|---|---|---|---|---|---|
| Không làm gì | 0.0030 ± 0.0001 | 0.00 ± 0.00 | 0.0 ± 0.0 | 242.9 ± 0.2 | 242.9 ± 0.2 |
| Chỉ cảnh báo | 0.0030 ± 0.0001 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Circuit breaker một điểm | 0.1679 ± 0.0004 | 33.21 ± 0.00 | 1053.1 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Circuit breaker từng nhánh | 0.1679 ± 0.0004 | 8.30 ± 0.00 | 81.1 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Chỉ ghim snapshot | 0.1679 ± 0.0004 | 8.30 ± 0.00 | 81.1 ± 0.2 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + loại dòng (drop) | 0.0830 ± 0.0003 | 2.21 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + hoàn tác (đề tài) | 0.0830 ± 0.0003 | 2.21 ± 0.00 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |

## 2b. Sai số theo chế độ hiển thị và theo mốc hạn giữ (vết từng lô, tham số mặc định)

Chỉ tính các cặp (báo cáo, lô) trong cửa sổ đánh giá của các báo cáo bị ảnh hưởng thật ít nhất một lần (cùng tập với err_mean). Ô dạng `số cặp trung bình mỗi seed · err trung bình`.

### 2b.1 Theo chế độ · new_value (`l_returnflag` = 'X')

| Chiến lược | full | pass | clean | pin | hold | warn |
|---|---|---|---|---|---|---|
| Circuit breaker từng nhánh | — | — | — | — | 405.0 · 0.1329 | — |
| Chỉ ghim snapshot | — | — | — | 405.0 · 0.1329 | — | — |
| Cổng + loại dòng (drop) | — | — | 240.0 · 0.0028 | — | — | 165.0 · 0.4003 |
| Cổng + hoàn tác (đề tài) | — | — | 240.0 · 0.0032 | — | — | 165.0 · 0.4003 |

### 2b.2 Theo chế độ · unit (`l_extendedprice` × 1000)

| Chiến lược | full | pass | clean | pin | hold | warn |
|---|---|---|---|---|---|---|
| Circuit breaker từng nhánh | — | — | — | — | 486.0 · 0.1676 | — |
| Chỉ ghim snapshot | — | — | — | 486.0 · 0.1676 | — | — |
| Cổng + loại dòng (drop) | — | 0.2 · 0.0000 | 288.0 · 0.0366 | — | — | 197.8 · 0.9575 |
| Cổng + hoàn tác (đề tài) | — | 0.2 · 0.0000 | 288.0 · 0.0333 | — | — | 197.8 · 0.9575 |

### 2b.3 Theo chế độ · null_spike (`l_discount` = NULL)

| Chiến lược | full | pass | clean | pin | hold | warn |
|---|---|---|---|---|---|---|
| Circuit breaker từng nhánh | — | — | — | — | 243.0 · 0.2072 | — |
| Chỉ ghim snapshot | — | — | — | 243.0 · 0.2072 | — | — |
| Cổng + loại dòng (drop) | — | — | — | 144.0 · 0.1712 | — | 99.0 · 0.0024 |
| Cổng + hoàn tác (đề tài) | — | — | — | 144.0 · 0.1712 | — | 99.0 · 0.0024 |

### 2b.4 Trước và sau mốc hạn giữ N_MAX_HOLD = 48 lô (tính từ start_batch)

Cổng chuyển báo cáo đang giữ sang `warn` (số mới, có cờ) khi giữ quá 48 lô; circuit breaker và pin_only không có hạn giữ.

| Drift | Chiến lược | err_mean trước mốc | err_mean từ mốc |
|---|---|---|---|
| new_value | Circuit breaker từng nhánh | 0.1080 ± 0.0004 | 0.1692 ± 0.0004 |
| new_value | Chỉ ghim snapshot | 0.1080 ± 0.0004 | 0.1692 ± 0.0004 |
| new_value | Cổng + loại dòng (drop) | 0.0028 ± 0.0002 | 0.4003 ± 0.0000 |
| new_value | Cổng + hoàn tác (đề tài) | 0.0032 ± 0.0002 | 0.4003 ± 0.0000 |
| unit | Circuit breaker từng nhánh | 0.1319 ± 0.0046 | 0.2197 ± 0.0051 |
| unit | Chỉ ghim snapshot | 0.1319 ± 0.0046 | 0.2197 ± 0.0051 |
| unit | Cổng + loại dòng (drop) | 0.0366 ± 0.0034 | 0.9565 ± 0.0183 |
| unit | Cổng + hoàn tác (đề tài) | 0.0333 ± 0.0026 | 0.9565 ± 0.0183 |
| null_spike | Circuit breaker từng nhánh | 0.1712 ± 0.0006 | 0.2596 ± 0.0004 |
| null_spike | Chỉ ghim snapshot | 0.1712 ± 0.0006 | 0.2596 ± 0.0004 |
| null_spike | Cổng + loại dòng (drop) | 0.1712 ± 0.0006 | 0.0024 ± 0.0001 |
| null_spike | Cổng + hoàn tác (đề tài) | 0.1712 ± 0.0006 | 0.0024 ± 0.0001 |

## 3. Đọc nhanh (câu theo mẫu, số lấy từ mục 2)
- **new_value (`l_returnflag` = 'X'):** gate_revert có err_mean 0.1650, cao hơn cb_branch (0.1329) và cao hơn pin_only (0.1329); staleness_mean 0.00 so với 15.38 của cb_branch; unnecessary_holds 48.0 so với 81.0 của cb_branch; wrong_releases 0.0; wrong_unlabeled 0.0; pin_fallback_rate 0.000.
  - Trước mốc hạn giữ 48 lô: err_mean gate_revert 0.0032 so với cb_branch 0.1080 (thấp hơn); từ mốc trở đi: 0.4003 so với 0.1692 (cao hơn).
- **unit (`l_extendedprice` × 1000):** gate_revert có err_mean 0.4094, cao hơn cb_branch (0.1676) và cao hơn pin_only (0.1676); staleness_mean 0.00 so với 15.38 của cb_branch; unnecessary_holds 0.0 so với 0.2 của cb_branch; wrong_releases 0.0; wrong_unlabeled 0.0; pin_fallback_rate 0.000.
  - Trước mốc hạn giữ 48 lô: err_mean gate_revert 0.0333 so với cb_branch 0.1319 (thấp hơn); từ mốc trở đi: 0.9565 so với 0.2197 (cao hơn).
- **null_spike (`l_discount` = NULL):** gate_revert có err_mean 0.1024, thấp hơn cb_branch (0.2072) và thấp hơn pin_only (0.2072); staleness_mean 2.72 so với 10.25 của cb_branch; unnecessary_holds 0.0 so với 81.1 của cb_branch; wrong_releases 0.0; wrong_unlabeled 0.0; pin_fallback_rate 1.000.
  - Trước mốc hạn giữ 48 lô: err_mean gate_revert 0.1712 so với cb_branch 0.1712 (bằng); từ mốc trở đi: 0.0024 so với 0.2596 (thấp hơn).

## 4. CH1: giữ không cần thiết theo ngưỡng tau

### 4.1 new_value (`l_returnflag` = 'X')

| Chiến lược | unnecessary_holds, tau=0 | unnecessary_holds, tau=0.01 | unnecessary_holds, tau=0.05 | wrong_releases, tau=0 | wrong_releases, tau=0.01 | wrong_releases, tau=0.05 |
|---|---|---|---|---|---|---|
| Circuit breaker một điểm | 891.0 ± 0.0 | 1134.0 ± 0.0 | 1134.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Circuit breaker từng nhánh | 81.0 ± 0.0 | 324.0 ± 0.0 | 324.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Chỉ ghim snapshot | 81.0 ± 0.0 | 324.0 ± 0.0 | 324.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + loại dòng (drop) | 48.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + hoàn tác (đề tài) | 48.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |

### 4.2 unit (`l_extendedprice` × 1000)

| Chiến lược | unnecessary_holds, tau=0 | unnecessary_holds, tau=0.01 | unnecessary_holds, tau=0.05 | wrong_releases, tau=0 | wrong_releases, tau=0.01 | wrong_releases, tau=0.05 |
|---|---|---|---|---|---|---|
| Circuit breaker một điểm | 810.2 ± 0.2 | 810.2 ± 0.2 | 810.4 ± 0.3 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Circuit breaker từng nhánh | 0.2 ± 0.2 | 0.2 ± 0.2 | 0.4 ± 0.3 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Chỉ ghim snapshot | 0.2 ± 0.2 | 0.2 ± 0.2 | 0.4 ± 0.3 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + loại dòng (drop) | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + hoàn tác (đề tài) | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |

### 4.3 null_spike (`l_discount` = NULL)

| Chiến lược | unnecessary_holds, tau=0 | unnecessary_holds, tau=0.01 | unnecessary_holds, tau=0.05 | wrong_releases, tau=0 | wrong_releases, tau=0.01 | wrong_releases, tau=0.05 |
|---|---|---|---|---|---|---|
| Circuit breaker một điểm | 1053.1 ± 0.2 | 1261.6 ± 2.6 | 1296.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Circuit breaker từng nhánh | 81.1 ± 0.2 | 289.6 ± 2.6 | 324.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Chỉ ghim snapshot | 81.1 ± 0.2 | 289.6 ± 2.6 | 324.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + loại dòng (drop) | 0.0 ± 0.0 | 3.4 ± 0.3 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| Cổng + hoàn tác (đề tài) | 0.0 ± 0.0 | 3.4 ± 0.3 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |

## 5. CH2: sai số và độ cũ khi lỗi kéo dài

### 5.1 Theo drift.duration · new_value

| Mức | Chiến lược | Seed | err_mean | err_max | staleness_mean | unnecessary_holds | pin_fallback_rate |
|---|---|---|---|---|---|---|---|
| duration = 1 | Circuit breaker từng nhánh | 20 | 0.1329 ± 0.0004 | 0.8053 ± 0.0011 | 15.38 ± 0.00 | 81.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 1 | Chỉ ghim snapshot | 20 | 0.1329 ± 0.0004 | 0.8053 ± 0.0011 | 15.38 ± 0.00 | 81.0 ± 0.0 | 1.000 ± 0.000 |
| duration = 1 | Cổng + loại dòng (drop) | 20 | 0.1634 ± 0.0001 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 48.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 1 | Cổng + hoàn tác (đề tài) | 20 | 0.1634 ± 0.0001 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 48.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 5 (gốc) | Circuit breaker từng nhánh | 20 | 0.1329 ± 0.0004 | 0.8053 ± 0.0011 | 15.38 ± 0.00 | 81.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 5 (gốc) | Chỉ ghim snapshot | 20 | 0.1329 ± 0.0004 | 0.8053 ± 0.0011 | 15.38 ± 0.00 | 81.0 ± 0.0 | 1.000 ± 0.000 |
| duration = 5 (gốc) | Cổng + loại dòng (drop) | 20 | 0.1647 ± 0.0001 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 48.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 5 (gốc) | Cổng + hoàn tác (đề tài) | 20 | 0.1650 ± 0.0001 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 48.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 20 | Circuit breaker từng nhánh | 20 | 0.1329 ± 0.0004 | 0.8053 ± 0.0011 | 15.38 ± 0.00 | 81.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 20 | Chỉ ghim snapshot | 20 | 0.1329 ± 0.0004 | 0.8053 ± 0.0011 | 15.38 ± 0.00 | 81.0 ± 0.0 | 1.000 ± 0.000 |
| duration = 20 | Cổng + loại dòng (drop) | 20 | 0.1684 ± 0.0002 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 48.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 20 | Cổng + hoàn tác (đề tài) | 20 | 0.1691 ± 0.0002 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 48.0 ± 0.0 | 0.000 ± 0.000 |

### 5.2 Theo drift.duration · unit

| Mức | Chiến lược | Seed | err_mean | err_max | staleness_mean | unnecessary_holds | pin_fallback_rate |
|---|---|---|---|---|---|---|---|
| duration = 1 | Circuit breaker từng nhánh | 20 | 0.1713 ± 0.0057 | 0.8053 ± 0.0011 | 15.38 ± 0.00 | 14.7 ± 14.4 | 0.000 ± 0.000 |
| duration = 1 | Chỉ ghim snapshot | 20 | 0.1713 ± 0.0057 | 0.8053 ± 0.0011 | 15.38 ± 0.00 | 14.7 ± 14.4 | 1.000 ± 0.000 |
| duration = 1 | Cổng + loại dòng (drop) | 20 | 0.3650 ± 0.0105 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 1 | Cổng + hoàn tác (đề tài) | 20 | 0.3646 ± 0.0105 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 5 (gốc) | Circuit breaker từng nhánh | 20 | 0.1676 ± 0.0042 | 0.8053 ± 0.0011 | 15.38 ± 0.00 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| duration = 5 (gốc) | Chỉ ghim snapshot | 20 | 0.1676 ± 0.0042 | 0.8053 ± 0.0011 | 15.38 ± 0.00 | 0.2 ± 0.2 | 1.000 ± 0.000 |
| duration = 5 (gốc) | Cổng + loại dòng (drop) | 20 | 0.4114 ± 0.0076 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 5 (gốc) | Cổng + hoàn tác (đề tài) | 20 | 0.4094 ± 0.0074 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 20 | Circuit breaker từng nhánh | 20 | 0.1676 ± 0.0042 | 0.8053 ± 0.0011 | 15.38 ± 0.00 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| duration = 20 | Chỉ ghim snapshot | 20 | 0.1676 ± 0.0042 | 0.8053 ± 0.0011 | 15.38 ± 0.00 | 0.2 ± 0.2 | 1.000 ± 0.000 |
| duration = 20 | Cổng + loại dòng (drop) | 20 | 0.4664 ± 0.0029 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| duration = 20 | Cổng + hoàn tác (đề tài) | 20 | 0.4630 ± 0.0021 | 1.0000 ± 0.0000 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |

### 5.3 Loại dòng (drop) so với hoàn tác (revert) theo update_frac (CH2c)

| Drift | update_frac | Seed | err_mean gate_drop | err_mean gate_revert | Hiệu drop − revert |
|---|---|---|---|---|---|
| new_value | 0.0 | 20 | 0.1646 ± 0.0001 | 0.1646 ± 0.0001 | 0.0000 |
| new_value | 0.3 (gốc) | 20 | 0.1647 ± 0.0001 | 0.1650 ± 0.0001 | -0.0002 |
| new_value | 0.7 | 20 | 0.1651 ± 0.0001 | 0.1716 ± 0.0003 | -0.0065 |
| unit | 0.0 | 20 | 0.4337 ± 0.0034 | 0.4337 ± 0.0034 | 0.0000 |
| unit | 0.3 (gốc) | 20 | 0.4114 ± 0.0076 | 0.4094 ± 0.0074 | 0.0020 |
| unit | 0.7 | 20 | 0.4332 ± 0.0036 | 0.4258 ± 0.0024 | 0.0074 |

### 5.4 Theo drift.rate · new_value

| Mức | Chiến lược | Seed | err_mean | unnecessary_holds | wrong_releases | pin_fallback_rate |
|---|---|---|---|---|---|---|
| rate = 0.05 | Circuit breaker từng nhánh | 20 | 0.1329 ± 0.0004 | 81.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.05 | Cổng + hoàn tác (đề tài) | 20 | 0.1640 ± 0.0001 | 48.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.1 (gốc) | Circuit breaker từng nhánh | 20 | 0.1329 ± 0.0004 | 81.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.1 (gốc) | Cổng + hoàn tác (đề tài) | 20 | 0.1650 ± 0.0001 | 48.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.5 | Circuit breaker từng nhánh | 20 | 0.1329 ± 0.0004 | 81.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.5 | Cổng + hoàn tác (đề tài) | 20 | 0.1726 ± 0.0002 | 48.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 1.0 | Circuit breaker từng nhánh | 20 | 0.1329 ± 0.0004 | 81.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 1.0 | Cổng + hoàn tác (đề tài) | 20 | 0.1821 ± 0.0002 | 48.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |

### 5.5 Theo drift.rate · unit

| Mức | Chiến lược | Seed | err_mean | unnecessary_holds | wrong_releases | pin_fallback_rate |
|---|---|---|---|---|---|---|
| rate = 0.1 | Circuit breaker từng nhánh | 20 | 0.1763 ± 0.0062 | 29.5 ± 18.2 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.1 | Cổng + hoàn tác (đề tài) | 20 | 0.2907 ± 0.0112 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.5 | Circuit breaker từng nhánh | 20 | 0.1676 ± 0.0042 | 0.6 ± 0.5 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 0.5 | Cổng + hoàn tác (đề tài) | 20 | 0.3750 ± 0.0053 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 1.0 (gốc) | Circuit breaker từng nhánh | 20 | 0.1676 ± 0.0042 | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| rate = 1.0 (gốc) | Cổng + hoàn tác (đề tài) | 20 | 0.4094 ± 0.0074 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |

### 5.6 Theo hệ số đổi đơn vị · unit

| Mức | Chiến lược | Seed | err_mean | staleness_mean | unnecessary_holds | pin_fallback_rate |
|---|---|---|---|---|---|---|
| factor = 1.1 | Circuit breaker từng nhánh | 20 | 0.1609 ± 0.0079 | 15.38 ± 0.00 | 68.1 ± 3.9 | 0.000 ± 0.000 |
| factor = 1.1 | Chỉ ghim snapshot | 20 | 0.1609 ± 0.0079 | 15.38 ± 0.00 | 68.1 ± 3.9 | 1.000 ± 0.000 |
| factor = 1.1 | Cổng + hoàn tác (đề tài) | 20 | 0.0641 ± 0.0013 | 4.90 ± 0.11 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| factor = 10 | Circuit breaker từng nhánh | 20 | 0.1676 ± 0.0042 | 15.38 ± 0.00 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| factor = 10 | Chỉ ghim snapshot | 20 | 0.1676 ± 0.0042 | 15.38 ± 0.00 | 0.2 ± 0.2 | 1.000 ± 0.000 |
| factor = 10 | Cổng + hoàn tác (đề tài) | 20 | 0.1274 ± 0.0031 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| factor = 1000 (gốc) | Circuit breaker từng nhánh | 20 | 0.1676 ± 0.0042 | 15.38 ± 0.00 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| factor = 1000 (gốc) | Chỉ ghim snapshot | 20 | 0.1676 ± 0.0042 | 15.38 ± 0.00 | 0.2 ± 0.2 | 1.000 ± 0.000 |
| factor = 1000 (gốc) | Cổng + hoàn tác (đề tài) | 20 | 0.4094 ± 0.0074 | 0.00 ± 0.00 | 0.0 ± 0.0 | 0.000 ± 0.000 |

### 5.7 Theo refresh_every (replay)

| Drift | refresh_every | Chiến lược | err_mean | staleness_mean | wrong_unlabeled |
|---|---|---|---|---|---|
| new_value | 1 | Không làm gì | 0.4003 ± 0.0000 | 0.00 ± 0.00 | 405.0 ± 0.0 |
| new_value | 1 | Circuit breaker từng nhánh | 0.1329 ± 0.0004 | 15.38 ± 0.00 | 0.0 ± 0.0 |
| new_value | 1 | Cổng + hoàn tác (đề tài) | 0.1650 ± 0.0001 | 0.00 ± 0.00 | 0.0 ± 0.0 |
| new_value | 12 | Không làm gì | 0.3863 ± 0.0000 | 5.48 ± 0.00 | 1204.2 ± 3.4 |
| new_value | 12 | Circuit breaker từng nhánh | 0.1633 ± 0.0004 | 21.43 ± 0.00 | 749.1 ± 3.4 |
| new_value | 12 | Cổng + hoàn tác (đề tài) | 0.1648 ± 0.0001 | 5.48 ± 0.00 | 749.1 ± 3.4 |
| new_value | 48 | Không làm gì | 0.3374 ± 0.0001 | 25.63 ± 0.00 | 1270.5 ± 1.5 |
| new_value | 48 | Circuit breaker từng nhánh | 0.2149 ± 0.0002 | 38.52 ± 0.00 | 954.5 ± 1.5 |
| new_value | 48 | Cổng + hoàn tác (đề tài) | 0.1364 ± 0.0002 | 25.63 ± 0.00 | 954.5 ± 1.5 |
| unit | 1 | Không làm gì | 0.9553 ± 0.0176 | 0.00 ± 0.00 | 485.8 ± 0.2 |
| unit | 1 | Circuit breaker từng nhánh | 0.1676 ± 0.0042 | 15.38 ± 0.00 | 0.0 ± 0.0 |
| unit | 1 | Cổng + hoàn tác (đề tài) | 0.4094 ± 0.0074 | 0.00 ± 0.00 | 0.0 ± 0.0 |
| unit | 12 | Không làm gì | 0.9173 ± 0.0170 | 5.48 ± 0.00 | 1225.5 ± 0.3 |
| unit | 12 | Circuit breaker từng nhánh | 0.2011 ± 0.0051 | 21.43 ± 0.00 | 763.5 ± 0.3 |
| unit | 12 | Cổng + hoàn tác (đề tài) | 0.3876 ± 0.0064 | 5.48 ± 0.00 | 763.5 ± 0.3 |
| unit | 48 | Không làm gì | 0.7106 ± 0.0125 | 25.63 ± 0.00 | 1275.8 ± 0.2 |
| unit | 48 | Circuit breaker từng nhánh | 0.2544 ± 0.0070 | 38.52 ± 0.00 | 957.8 ± 0.2 |
| unit | 48 | Cổng + hoàn tác (đề tài) | 0.2080 ± 0.0049 | 25.63 ± 0.00 | 957.8 ± 0.2 |

## 6. CH3: bộ phát hiện không hoàn hảo

### 6.1 Theo event_precision · new_value

| Mức | Chiến lược | Seed | err_mean | wrong_releases | wrong_unlabeled | unnecessary_holds | pin_fallback_rate |
|---|---|---|---|---|---|---|---|
| precision = 1.0 (gốc) | Circuit breaker từng nhánh | 20 | 0.1329 ± 0.0004 | 0.0 ± 0.0 | 0.0 ± 0.0 | 81.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 1.0 (gốc) | Cổng + hoàn tác (đề tài) | 20 | 0.1650 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 48.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 0.9 | Circuit breaker từng nhánh | 20 | 0.1329 ± 0.0004 | 0.0 ± 0.0 | 0.0 ± 0.0 | 81.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 0.9 | Cổng + hoàn tác (đề tài) | 20 | 0.1650 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 48.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 0.7 | Circuit breaker từng nhánh | 20 | 0.1329 ± 0.0004 | 0.0 ± 0.0 | 0.0 ± 0.0 | 81.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 0.7 | Cổng + hoàn tác (đề tài) | 20 | 0.2271 ± 0.0002 | 0.0 ± 0.0 | 0.0 ± 0.0 | 48.0 ± 0.0 | 1.000 ± 0.000 |
| precision = 0.5 | Circuit breaker từng nhánh | 20 | 0.1329 ± 0.0004 | 0.0 ± 0.0 | 0.0 ± 0.0 | 81.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 0.5 | Cổng + hoàn tác (đề tài) | 20 | 0.2271 ± 0.0002 | 0.0 ± 0.0 | 0.0 ± 0.0 | 48.0 ± 0.0 | 1.000 ± 0.000 |

### 6.2 Theo event_recall · new_value

| Mức | Chiến lược | Seed | err_mean | wrong_releases | wrong_unlabeled | unnecessary_holds | pin_fallback_rate |
|---|---|---|---|---|---|---|---|
| recall = 1.0 (gốc) | Circuit breaker từng nhánh | 20 | 0.1329 ± 0.0004 | 0.0 ± 0.0 | 0.0 ± 0.0 | 81.0 ± 0.0 | 0.000 ± 0.000 |
| recall = 1.0 (gốc) | Cổng + hoàn tác (đề tài) | 20 | 0.1650 ± 0.0001 | 0.0 ± 0.0 | 0.0 ± 0.0 | 48.0 ± 0.0 | 0.000 ± 0.000 |
| recall = 0.9 | Circuit breaker từng nhánh | 20 | 0.1329 ± 0.0004 | 0.0 ± 0.0 | 0.0 ± 0.0 | 81.0 ± 0.0 | 0.000 ± 0.000 |
| recall = 0.9 | Cổng + hoàn tác (đề tài) | 20 | 0.3998 ± 0.0007 | 0.0 ± 0.0 | 0.0 ± 0.0 | 48.0 ± 0.0 | 0.000 ± 0.000 |
| recall = 0.7 | Circuit breaker từng nhánh | 20 | 0.1329 ± 0.0004 | 0.0 ± 0.0 | 0.0 ± 0.0 | 81.0 ± 0.0 | 0.000 ± 0.000 |
| recall = 0.7 | Cổng + hoàn tác (đề tài) | 20 | 0.2271 ± 0.0002 | 0.0 ± 0.0 | 0.0 ± 0.0 | 48.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.5 | Circuit breaker từng nhánh | 20 | 0.1329 ± 0.0004 | 0.0 ± 0.0 | 0.0 ± 0.0 | 81.0 ± 0.0 | 0.000 ± 0.000 |
| recall = 0.5 | Cổng + hoàn tác (đề tài) | 20 | 0.2271 ± 0.0002 | 0.0 ± 0.0 | 0.0 ± 0.0 | 48.0 ± 0.0 | 1.000 ± 0.000 |

### 6.3 Theo event_precision · unit

| Mức | Chiến lược | Seed | err_mean | wrong_releases | wrong_unlabeled | unnecessary_holds | pin_fallback_rate |
|---|---|---|---|---|---|---|---|
| precision = 1.0 (gốc) | Circuit breaker từng nhánh | 20 | 0.1676 ± 0.0042 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| precision = 1.0 (gốc) | Cổng + hoàn tác (đề tài) | 20 | 0.4094 ± 0.0074 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 0.9 | Circuit breaker từng nhánh | 20 | 0.1676 ± 0.0042 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| precision = 0.9 | Cổng + hoàn tác (đề tài) | 20 | 0.4094 ± 0.0074 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| precision = 0.7 | Circuit breaker từng nhánh | 20 | 0.1676 ± 0.0042 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| precision = 0.7 | Cổng + hoàn tác (đề tài) | 20 | 0.4679 ± 0.0081 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| precision = 0.5 | Circuit breaker từng nhánh | 20 | 0.1676 ± 0.0042 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| precision = 0.5 | Cổng + hoàn tác (đề tài) | 20 | 0.4679 ± 0.0081 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |

### 6.4 Theo event_recall · unit

| Mức | Chiến lược | Seed | err_mean | wrong_releases | wrong_unlabeled | unnecessary_holds | pin_fallback_rate |
|---|---|---|---|---|---|---|---|
| recall = 1.0 (gốc) | Circuit breaker từng nhánh | 20 | 0.1676 ± 0.0042 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| recall = 1.0 (gốc) | Cổng + hoàn tác (đề tài) | 20 | 0.4094 ± 0.0074 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| recall = 0.9 | Circuit breaker từng nhánh | 20 | 0.1676 ± 0.0042 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| recall = 0.9 | Cổng + hoàn tác (đề tài) | 20 | 0.7798 ± 0.0101 | 2.5 ± 5.2 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| recall = 0.7 | Circuit breaker từng nhánh | 20 | 0.1676 ± 0.0042 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| recall = 0.7 | Cổng + hoàn tác (đề tài) | 20 | 0.4682 ± 0.0078 | 2.5 ± 5.2 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| recall = 0.5 | Circuit breaker từng nhánh | 20 | 0.1676 ± 0.0042 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.2 ± 0.2 | 0.000 ± 0.000 |
| recall = 0.5 | Cổng + hoàn tác (đề tài) | 20 | 0.4680 ± 0.0078 | 2.8 ± 5.2 | 0.0 ± 0.0 | 0.0 ± 0.0 | 1.000 ± 0.000 |

### 6.5 Báo nhầm / bỏ sót cả lô (batch_fp, batch_fn; replay)

| Drift | batch_fp | batch_fn | Chiến lược | unnecessary_holds | wrong_unlabeled | err_mean |
|---|---|---|---|---|---|---|
| new_value | 0 | 0 | Chỉ cảnh báo | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.4003 ± 0.0000 |
| new_value | 0 | 0 | Circuit breaker một điểm | 891.0 ± 0.0 | 0.0 ± 0.0 | 0.1329 ± 0.0004 |
| new_value | 0 | 0 | Circuit breaker từng nhánh | 81.0 ± 0.0 | 0.0 ± 0.0 | 0.1329 ± 0.0004 |
| new_value | 0 | 0 | Cổng + hoàn tác (đề tài) | 48.0 ± 0.0 | 0.0 ± 0.0 | 0.1650 ± 0.0001 |
| new_value | 0.05 | 0 | Chỉ cảnh báo | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.4003 ± 0.0000 |
| new_value | 0.05 | 0 | Circuit breaker một điểm | 891.0 ± 0.0 | 0.0 ± 0.0 | 0.1335 ± 0.0007 |
| new_value | 0.05 | 0 | Circuit breaker từng nhánh | 81.0 ± 0.0 | 0.0 ± 0.0 | 0.1335 ± 0.0007 |
| new_value | 0.05 | 0 | Cổng + hoàn tác (đề tài) | 48.0 ± 0.0 | 0.0 ± 0.0 | 0.1650 ± 0.0001 |
| new_value | 0 | 0.05 | Chỉ cảnh báo | 0.0 ± 0.0 | 19.0 ± 4.8 | 0.4003 ± 0.0000 |
| new_value | 0 | 0.05 | Circuit breaker một điểm | 849.2 ± 10.5 | 19.0 ± 4.8 | 0.3081 ± 0.0367 |
| new_value | 0 | 0.05 | Circuit breaker từng nhánh | 77.2 ± 1.0 | 19.0 ± 4.8 | 0.3081 ± 0.0367 |
| new_value | 0 | 0.05 | Cổng + hoàn tác (đề tài) | 72.0 ± 4.4 | 19.0 ± 4.8 | 0.0469 ± 0.0216 |
| new_value | 0.05 | 0.05 | Chỉ cảnh báo | 0.0 ± 0.0 | 19.0 ± 4.8 | 0.4003 ± 0.0000 |
| new_value | 0.05 | 0.05 | Circuit breaker một điểm | 849.2 ± 10.5 | 19.0 ± 4.8 | 0.3084 ± 0.0367 |
| new_value | 0.05 | 0.05 | Circuit breaker từng nhánh | 77.2 ± 1.0 | 19.0 ± 4.8 | 0.3084 ± 0.0367 |
| new_value | 0.05 | 0.05 | Cổng + hoàn tác (đề tài) | 72.0 ± 4.4 | 19.0 ± 4.8 | 0.0469 ± 0.0216 |
| unit | 0 | 0 | Chỉ cảnh báo | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.9553 ± 0.0176 |
| unit | 0 | 0 | Circuit breaker một điểm | 810.2 ± 0.2 | 0.0 ± 0.0 | 0.1676 ± 0.0042 |
| unit | 0 | 0 | Circuit breaker từng nhánh | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.1676 ± 0.0042 |
| unit | 0 | 0 | Cổng + hoàn tác (đề tài) | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.4094 ± 0.0074 |
| unit | 0.05 | 0 | Chỉ cảnh báo | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.9553 ± 0.0176 |
| unit | 0.05 | 0 | Circuit breaker một điểm | 810.2 ± 0.2 | 0.0 ± 0.0 | 0.1687 ± 0.0042 |
| unit | 0.05 | 0 | Circuit breaker từng nhánh | 0.2 ± 0.2 | 0.0 ± 0.0 | 0.1681 ± 0.0040 |
| unit | 0.05 | 0 | Cổng + hoàn tác (đề tài) | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.4094 ± 0.0074 |
| unit | 0 | 0.05 | Chỉ cảnh báo | 0.0 ± 0.0 | 22.8 ± 5.7 | 0.9553 ± 0.0176 |
| unit | 0 | 0.05 | Circuit breaker một điểm | 772.2 ± 9.5 | 22.8 ± 5.7 | 0.6977 ± 0.1054 |
| unit | 0 | 0.05 | Circuit breaker từng nhánh | 0.2 ± 0.2 | 22.8 ± 5.7 | 0.6977 ± 0.1054 |
| unit | 0 | 0.05 | Cổng + hoàn tác (đề tài) | 0.0 ± 0.0 | 22.8 ± 5.7 | 0.1334 ± 0.0506 |
| unit | 0.05 | 0.05 | Chỉ cảnh báo | 0.0 ± 0.0 | 22.8 ± 5.7 | 0.9553 ± 0.0176 |
| unit | 0.05 | 0.05 | Circuit breaker một điểm | 772.2 ± 9.5 | 22.8 ± 5.7 | 0.6982 ± 0.1054 |
| unit | 0.05 | 0.05 | Circuit breaker từng nhánh | 0.2 ± 0.2 | 22.8 ± 5.7 | 0.6979 ± 0.1054 |
| unit | 0.05 | 0.05 | Cổng + hoàn tác (đề tài) | 0.0 ± 0.0 | 22.8 ± 5.7 | 0.1334 ± 0.0506 |

### 6.6 Tập giả thuyết thiếu cách hiểu đúng (hyp_set = no_truth) · gate_revert

| Drift | hyp_set | wrong_releases | err_mean | unnecessary_holds | range_coverage |
|---|---|---|---|---|---|
| new_value | default | 0.0 ± 0.0 | 0.1650 ± 0.0001 | 48.0 ± 0.0 | 1.000 ± 0.000 |
| new_value | no_truth | 81.0 ± 0.0 | 0.1650 ± 0.0001 | 48.0 ± 0.0 | 0.299 ± 0.000 |
| unit | default | 0.0 ± 0.0 | 0.4094 ± 0.0074 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| unit | no_truth | 485.8 ± 0.2 | 0.9553 ± 0.0176 | 0.0 ± 0.0 | 0.000 ± 0.001 |
| null_spike | default | 0.0 ± 0.0 | 0.1024 ± 0.0003 | 0.0 ± 0.0 | 1.000 ± 0.000 |
| null_spike | no_truth | 0.0 ± 0.0 | 0.1024 ± 0.0003 | 0.0 ± 0.0 | 1.000 ± 0.000 |

### 6.7 RulesDetector so với oracle (CH4: đánh dấu dòng)

| Drift | Bộ phát hiện | Seed | mark_precision | mark_recall | err_mean gate_revert | wrong_unlabeled gate_revert | pin_fallback_rate gate_revert |
|---|---|---|---|---|---|---|---|
| new_value | oracle | 20 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.1650 ± 0.0001 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| new_value | rules | 20 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.1650 ± 0.0001 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| unit | oracle | 20 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.4094 ± 0.0074 | 0.0 ± 0.0 | 0.000 ± 0.000 |
| unit | rules | 20 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.4094 ± 0.0074 | 0.0 ± 0.0 | 0.000 ± 0.000 |

## 7. Chi phí và lưu trữ (SF 0.1, DuckDB)

| Drift | ms/lô gen | ms/lô apply | ms/lô detect | ms/lô run_full | ms/lô run_views | ms/lô run_hyp | ms/lô tổng | giây/lần chạy | storage_ratio (byte) | storage_ratio (dòng) |
|---|---|---|---|---|---|---|---|---|---|---|
| new_value | 274.7 ± 4.5 | 207.0 ± 5.0 | 6.9 ± 0.1 | 234.3 ± 1.9 | 392.1 ± 3.7 | 158.4 ± 1.6 | 1273.4 ± 12.2 | 130.3 ± 1.2 | 1.401 ± 0.001 | 1.243 ± 0.000 |
| unit | 243.7 ± 5.3 | 186.5 ± 6.1 | 7.0 ± 0.2 | 209.7 ± 4.7 | 399.1 ± 9.0 | 100.4 ± 2.3 | 1146.3 ± 25.3 | 117.2 ± 2.6 | 1.401 ± 0.001 | 1.243 ± 0.000 |
| null_spike | 229.8 ± 3.9 | 174.6 ± 3.4 | 5.9 ± 0.1 | 199.1 ± 1.0 | 189.3 ± 1.4 | 59.3 ± 0.4 | 858.1 ± 3.8 | 88.3 ± 0.4 | 1.401 ± 0.001 | 1.243 ± 0.000 |

Thời gian đo khi nhiều lần chạy song song trên cùng máy (4 tiến trình × 3 luồng DuckDB); không phải số đo khi chạy một mình.

## 8. Toàn bộ cấu hình (tham số mặc định, trung bình qua seed, không ghi KTC)

| Cấu hình | Seed | err_mean (gate_revert) | err_mean (cb_branch) | staleness_mean (gate_revert) | staleness_mean (cb_branch) | unnecessary_holds (gate_revert) | unnecessary_holds (cb_branch) | wrong_releases (gate_revert) | wrong_unlabeled (gate_revert) | pin_fallback_rate (gate_revert) | mark_precision | mark_recall |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `base_new_value` | 20 | 0.1650 | 0.1329 | 0.00 | 15.38 | 48.0 | 81.0 | 0.0 | 0.0 | 0.000 | 1.000 | 1.000 |
| `new_value__rate_0.05` | 20 | 0.1640 | 0.1329 | 0.00 | 15.38 | 48.0 | 81.0 | 0.0 | 0.0 | 0.000 | 1.000 | 1.000 |
| `new_value__rate_0.5` | 20 | 0.1726 | 0.1329 | 0.00 | 15.38 | 48.0 | 81.0 | 0.0 | 0.0 | 0.000 | 1.000 | 1.000 |
| `new_value__rate_1` | 20 | 0.1821 | 0.1329 | 0.00 | 15.38 | 48.0 | 81.0 | 0.0 | 0.0 | 0.000 | 1.000 | 1.000 |
| `new_value__update_frac_0` | 20 | 0.1646 | 0.1235 | 0.00 | 15.38 | 48.0 | 81.0 | 0.0 | 0.0 | 0.000 | 1.000 | 1.000 |
| `new_value__update_frac_0.7` | 20 | 0.1716 | 0.1697 | 0.00 | 15.38 | 48.0 | 81.0 | 0.0 | 0.0 | 0.000 | 1.000 | 1.000 |
| `new_value__duration_1` | 20 | 0.1634 | 0.1329 | 0.00 | 15.38 | 48.0 | 81.0 | 0.0 | 0.0 | 0.000 | 1.000 | 1.000 |
| `new_value__duration_20` | 20 | 0.1691 | 0.1329 | 0.00 | 15.38 | 48.0 | 81.0 | 0.0 | 0.0 | 0.000 | 1.000 | 1.000 |
| `new_value__precision_0.9` | 20 | 0.1650 | 0.1329 | 0.00 | 15.38 | 48.0 | 81.0 | 0.0 | 0.0 | 0.000 | 0.901 | 1.000 |
| `new_value__precision_0.7` | 20 | 0.2271 | 0.1329 | 5.44 | 15.38 | 48.0 | 81.0 | 0.0 | 0.0 | 1.000 | 0.703 | 1.000 |
| `new_value__precision_0.5` | 20 | 0.2271 | 0.1329 | 5.44 | 15.38 | 48.0 | 81.0 | 0.0 | 0.0 | 1.000 | 0.500 | 1.000 |
| `new_value__recall_0.9` | 20 | 0.3998 | 0.1329 | 0.00 | 15.38 | 48.0 | 81.0 | 0.0 | 0.0 | 0.000 | 1.000 | 0.897 |
| `new_value__recall_0.7` | 20 | 0.2271 | 0.1329 | 5.44 | 15.38 | 48.0 | 81.0 | 0.0 | 0.0 | 1.000 | 1.000 | 0.704 |
| `new_value__recall_0.5` | 20 | 0.2271 | 0.1329 | 5.44 | 15.38 | 48.0 | 81.0 | 0.0 | 0.0 | 1.000 | 1.000 | 0.509 |
| `new_value__detector_rules` | 20 | 0.1650 | 0.1329 | 0.00 | 15.38 | 48.0 | 81.0 | 0.0 | 0.0 | 0.000 | 1.000 | 1.000 |
| `new_value__type_null_spike` | 20 | 0.1024 | 0.2072 | 2.72 | 10.25 | 0.0 | 81.1 | 0.0 | 0.0 | 1.000 | 1.000 | 1.000 |
| `base_unit` | 20 | 0.4094 | 0.1676 | 0.00 | 15.38 | 0.0 | 0.2 | 0.0 | 0.0 | 0.000 | 1.000 | 1.000 |
| `unit__rate_0.1` | 20 | 0.2907 | 0.1763 | 0.00 | 15.38 | 0.0 | 29.5 | 0.0 | 0.0 | 0.000 | 1.000 | 1.000 |
| `unit__rate_0.5` | 20 | 0.3750 | 0.1676 | 0.00 | 15.38 | 0.0 | 0.6 | 0.0 | 0.0 | 0.000 | 1.000 | 1.000 |
| `unit__update_frac_0` | 20 | 0.4337 | 0.1919 | 0.00 | 15.38 | 0.0 | 81.0 | 0.0 | 0.0 | 0.000 | 1.000 | 1.000 |
| `unit__update_frac_0.7` | 20 | 0.4258 | 0.1776 | 0.00 | 15.38 | 0.0 | 0.0 | 0.0 | 0.0 | 0.000 | 1.000 | 1.000 |
| `unit__duration_1` | 20 | 0.3646 | 0.1713 | 0.00 | 15.38 | 0.0 | 14.7 | 0.0 | 0.0 | 0.000 | 1.000 | 1.000 |
| `unit__duration_20` | 20 | 0.4630 | 0.1676 | 0.00 | 15.38 | 0.0 | 0.2 | 0.0 | 0.0 | 0.000 | 1.000 | 1.000 |
| `unit__factor_1.1` | 20 | 0.0641 | 0.1609 | 4.90 | 15.38 | 0.0 | 68.1 | 0.0 | 0.0 | 1.000 | 1.000 | 1.000 |
| `unit__factor_10` | 20 | 0.1274 | 0.1676 | 0.00 | 15.38 | 0.0 | 0.2 | 0.0 | 0.0 | 0.000 | 1.000 | 1.000 |
| `unit__precision_0.9` | 20 | 0.4094 | 0.1676 | 0.00 | 15.38 | 0.0 | 0.2 | 0.0 | 0.0 | 0.000 | 0.902 | 1.000 |
| `unit__precision_0.7` | 20 | 0.4679 | 0.1676 | 5.45 | 15.38 | 0.0 | 0.2 | 0.0 | 0.0 | 1.000 | 0.812 | 1.000 |
| `unit__precision_0.5` | 20 | 0.4679 | 0.1676 | 5.45 | 15.38 | 0.0 | 0.2 | 0.0 | 0.0 | 1.000 | 0.803 | 1.000 |
| `unit__recall_0.9` | 20 | 0.7798 | 0.1676 | 0.00 | 15.38 | 0.0 | 0.2 | 2.5 | 0.0 | 0.000 | 1.000 | 0.900 |
| `unit__recall_0.7` | 20 | 0.4682 | 0.1676 | 5.43 | 15.38 | 0.0 | 0.2 | 2.5 | 0.0 | 1.000 | 1.000 | 0.698 |
| `unit__recall_0.5` | 20 | 0.4680 | 0.1676 | 5.43 | 15.38 | 0.0 | 0.2 | 2.8 | 0.0 | 1.000 | 1.000 | 0.500 |
| `unit__detector_rules` | 20 | 0.4094 | 0.1676 | 0.00 | 15.38 | 0.0 | 0.2 | 0.0 | 0.0 | 0.000 | 1.000 | 1.000 |

## 9. Kiểm tra bất biến §11.5 trên dữ liệu benchmark

Áp cho mọi cấu hình có oracle hoàn hảo, tham số replay mặc định (tau = 0, refresh_every = 1, batch_fp = batch_fn = 0, hyp_set = default), tính trên lô 1–100.

| Bất biến | Số lần chạy được kiểm | Số lần vi phạm | Kết quả | Ví dụ vi phạm (tối đa 5) |
|---|---|---|---|---|
| wrong_unlabeled = 0 với cb_single, cb_branch, pin_only, gate_drop, gate_revert | 360 | 0 | ĐẠT | — |
| wrong_releases = 0 với gate_revert | 360 | 0 | ĐẠT | — |
| mọi cặp ở chế độ pass có deviation(hiển thị, đáp án) ≤ 1e-9 | 360 | 0 | ĐẠT | — |
| unnecessary_holds(gate_revert) ≤ unnecessary_holds(cb_branch) | 360 | 0 | ĐẠT | — |
| line_count, orders_total không bao giờ bị giữ (cb_branch, gate_revert; drift new_value) | 160 | 0 | ĐẠT | — |

## 10. Biểu đồ

| Biểu đồ | File |
|---|---|
| CH1: unnecessary_holds theo tau | [runs_v1/figures/ch1_unnecessary_holds_theo_tau.png](runs_v1/figures/ch1_unnecessary_holds_theo_tau.png) |
| CH2a: err_mean theo duration | [runs_v1/figures/ch2a_err_mean_theo_duration.png](runs_v1/figures/ch2a_err_mean_theo_duration.png) |
| CH2b: sai số từng lô, new_value, seed 0 | [runs_v1/figures/ch2b_sai_so_theo_lo_base_new_value.png](runs_v1/figures/ch2b_sai_so_theo_lo_base_new_value.png) |
| CH2b: sai số từng lô, unit, seed 0 | [runs_v1/figures/ch2b_sai_so_theo_lo_base_unit.png](runs_v1/figures/ch2b_sai_so_theo_lo_base_unit.png) |
| CH2c: drop − revert theo update_frac | [runs_v1/figures/ch2c_drop_tru_revert_theo_update_frac.png](runs_v1/figures/ch2c_drop_tru_revert_theo_update_frac.png) |
| CH3: theo precision / recall | [runs_v1/figures/ch3_theo_precision_recall.png](runs_v1/figures/ch3_theo_precision_recall.png) |
| Chi phí và lưu trữ | [runs_v1/figures/chi_phi_va_luu_tru.png](runs_v1/figures/chi_phi_va_luu_tru.png) |

## 11. Giới hạn của kết quả

- Kết quả mặc định dùng bộ phát hiện oracle hoàn hảo nên là **cận trên**; mục 6 cho thấy kết quả khi bộ phát hiện báo nhầm, bỏ sót, hoặc dùng luật thống kê.
- Khung nhìn sạch (`clean`) làm số **thiếu** chứ không làm số **đúng**: dòng chưa từng có giá trị sạch bị loại, dòng bị đổi nghĩa quay về giá trị sạch trước đó. err_mean của gate_revert ở chế độ clean vì thế khác 0.
- Dòng bẩn nằm lại trong trạng thái sau cửa sổ drift (§5.4), nên với new_value và unit sự cố thường mở tới hết 100 lô; khi đó cổng chuyển sang `warn` sau N_MAX_HOLD = 48 lô và hiện số chưa kiểm chứng, còn circuit breaker giữ mãi. Điều này ảnh hưởng mạnh tới err_mean trên cửa sổ dài.
- Ngưỡng hạ `certainty` của oracle là p hoặc r < 0.9 (§7.2). Ở đúng mức r = 0.9, sự cố vẫn `exact`/`high` nên cổng chọn `clean`, nhưng khoảng 10% dòng lỗi không được đánh dấu vẫn nằm trong khung nhìn sạch: báo cáo nhóm theo cột lỗi có cả nhóm lạ, sai số có thể lên tới 1 mà vẫn mang nhãn đã làm sạch. Vì vậy ở mục 6, err_mean của cổng tại r = 0.9 có thể cao hơn tại r = 0.7 (khi đó cổng hạ xuống `pin`). Chế độ `clean` chỉ đúng khi bộ phát hiện đánh dấu đủ dòng lỗi.
- Với batch_fn > 0, một lô bị bỏ sót đưa báo cáo về `full` (không nhãn), nên chuỗi lô giữ liên tục bị cắt và mốc N_MAX_HOLD tính lại từ đầu; cổng vì thế ít sang `warn` hơn và err_mean có thể thấp hơn khi không bỏ sót. Circuit breaker thì ngược lại: ở lô bỏ sót nó làm mới ra số sai rồi giữ luôn số đó. So sánh ở mục 6.5 chịu ảnh hưởng của cả hai cơ chế này.
- Circuit breaker được dựng lại từ log theo đúng cơ chế (giữ kết quả lần làm mới trước), không chạy sản phẩm thương mại nào.
- Phép thử thay giả thuyết chỉ đảm bảo với các giả thuyết đã khai báo; mục 6 (hyp_set = no_truth) đo trường hợp thiếu cách hiểu đúng.
- Mỗi sự cố được xét riêng, không tổ hợp chéo giả thuyết giữa nhiều sự cố (§17).
- Dữ liệu là TPC-H có chèn lỗi; tập 16 báo cáo do đặc tả chọn. Thời gian đo trên một máy, chạy song song.
