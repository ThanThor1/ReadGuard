# PILOT.md: nhật ký chạy benchmark v2 theo bậc (SPEC §12.1)

Mỗi bậc có cổng kiểm tra tự động; một kiểm tra không đạt thì dừng ở bậc đó. Kết quả ghi ngay khi xong bậc, kể cả khi
đạt. Cổng được kiểm bằng script đọc đầu ra trong `runs_smoke/` hoặc `runs/` (`incidents.parquet`,
`metrics_summary.csv`, `trace.parquet`, `marking.parquet`); các bất biến §11.5 dùng `invariant_checks` trong
`cg/bench/report.py`.

## Bậc 1: smoke (2026-11-07)

Lệnh: `python -m cg run-all --configs <3 cấu hình> --runs runs_smoke --jobs 3 --sf 0.01 --seeds 1`, rồi
`python -m cg report --runs runs_smoke --out runs_smoke/BAO_CAO_SMOKE.md`. Thời gian: 15 giây (cả replay).

| Kiểm tra | Kết quả |
|---|---|
| Không có lỗi | ĐẠT (3/3 lần chạy "xong", exit 0) |
| Mỗi lần chạy đủ 6 file đầu ra | ĐẠT |
| `report` sinh được file | ĐẠT (`runs_smoke/BAO_CAO_SMOKE.md`, 641 dòng) |
| Mọi sự cố đều đóng | ĐẠT: `l_returnflag@11`, `l_extendedprice@10`, `l_discount@10` đều đóng ở lô 20 = F |

Ghi nhận (không phải điều kiện dừng): ở SF 0.01 drift new_value chỉ có vài sự kiện mỗi lô (sự cố mở ở lô 11 vì lô 10
không có lần trả hàng nào trúng drift). Bất biến §11.5 đạt ở refresh 1 và 3 trên 3 cấu hình.

**Cổng bậc 1: ĐẠT.**

## Bậc 2: pilot (2026-11-07) — KHÔNG ĐẠT, đã dừng

Lệnh: `python -m cg run-all --configs <12 cấu hình pilot> --runs runs --jobs 4 --seeds 1` (SF 0.1, seed 0; cấu hình
tạm `unit__factor_2__rules` = `unit__factor_2` với `detector.kind = rules`, không đưa vào `configs/`). Không lần chạy
nào lỗi; tổng 79 giây chạy cộng replay.

| Mã | Kiểm tra | Kết quả | Số đo |
|---|---|---|---|
| P1 | Sự cố đóng đúng lô F (oracle hoàn hảo) | ĐẠT | 8/8 cấu hình: mọi sự cố đóng đúng ở F (20; duration 1 → 16; duration 20 → 35; fix_after 2 → 17; fix_after 20 → 35) |
| P2 | `duration` có tác dụng | ĐẠT | staleness_mean cb_branch: 3.9315 > 1.2891 > 0.6562 |
| P3 | `fix_after` có tác dụng | ĐẠT | staleness_mean cb_branch: 3.9315 > 1.2891 > 0.8077 |
| P4 | Không còn nhóm nhân tạo | **KHÔNG ĐẠT** | q1 `truth` không còn (R, O)/(A, O) (đạt); nhưng `err_max` của cb_branch: new_value = 0.0162, unit = 0.3000, null_spike = **0.0162** (new_value và null_spike giống nhau tới 4 chữ số) |
| P5 | Không hết hạn ở mặc định | ĐẠT | hold_recall gate_revert = 1.0000 |
| P6 | Bất biến §11.5 ở refresh 1 và 3 | ĐẠT | 16/16, 16/16, 8/8, 16/16, 5/5 lần kiểm đạt |
| P7 | Bộ phát hiện luật không tầm thường | ĐẠT | factor 2 + rules: không đánh dấu dòng nào (mark_recall = 0, mark_precision không xác định); factor 1000 + rules: mark_precision = mark_recall = 1.0 |
| P8 | Kiểm tra phần dư hoạt động | ĐẠT | unit__recall_0.7: pin_fallback_rate = 1.0, wrong_unlabeled = 0 |
| P9 | Thời gian | ghi lại | 23.8 s/lần chạy trung bình (4 song song); không cache luồng 30.5 s cho 30 lô, 49 s cho 45 lô; có cache 8–13 s |
| P10 | Sự cố đóng khi bộ phát hiện kém | ĐẠT | new_value__precision_0.7 và unit__recall_0.7 đóng ở lô 20 = F |
| P11 | Đủ dữ liệu lỗi (truth_events ≥ 20) | **KHÔNG ĐẠT** | `new_value__duration_1` = **5**; còn lại: base_new_value 41, fix_after_2/20 41, precision_0.7 41, duration_20 155, null_spike 309, mọi cấu hình unit 3572 |

**Bảng chính rút gọn (seed 0, tham số mặc định)**

base_new_value:

| Chiến lược | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases | wrong_unlabeled |
|---|---|---|---|---|---|---|
| Không làm gì | 0.2501 | 0.0001 | 0.00 | 0.0 | 50.0 | 50.0 |
| Chỉ cảnh báo | 0.2501 | 0.0001 | 0.00 | 0.0 | 0.0 | 0.0 |
| Circuit breaker một điểm | 0.0021 | 0.0014 | 3.44 | 110.0 | 0.0 | 0.0 |
| Circuit breaker từng nhánh | 0.0021 | 0.0014 | 1.29 | 10.0 | 0.0 | 0.0 |
| Chỉ ghim snapshot | 0.0021 | 0.0014 | 1.29 | 10.0 | 0.0 | 0.0 |
| Cổng + loại dòng (drop) | 0.0001 | 0.0001 | 0.00 | 10.0 | 0.0 | 0.0 |
| Cổng + hoàn tác (đề tài) | 0.0012 | 0.0001 | 0.00 | 10.0 | 0.0 | 0.0 |

base_unit:

| Chiến lược | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases | wrong_unlabeled |
|---|---|---|---|---|---|---|
| Không làm gì | 0.5744 | 0.4732 | 0.00 | 0.0 | 60.0 | 60.0 |
| Chỉ cảnh báo | 0.5744 | 0.4732 | 0.00 | 0.0 | 0.0 | 0.0 |
| Circuit breaker một điểm | 0.0112 | 0.0019 | 3.44 | 100.0 | 0.0 | 0.0 |
| Circuit breaker từng nhánh | 0.0112 | 0.0019 | 1.29 | 0.0 | 0.0 | 0.0 |
| Chỉ ghim snapshot | 0.0112 | 0.0019 | 1.29 | 0.0 | 0.0 | 0.0 |
| Cổng + loại dòng (drop) | 0.0027 | 0.0021 | 0.00 | 0.0 | 0.0 | 0.0 |
| Cổng + hoàn tác (đề tài) | 0.0023 | 0.0017 | 0.00 | 0.0 | 0.0 | 0.0 |

### Nguyên nhân các kiểm tra không đạt

**P4: `err_max` của cb_branch bằng nhau ở new_value và null_spike (0.0162).** Không phải nhóm nhân tạo kiểu v1.
Cả hai lấy từ cùng một cặp: báo cáo `q1` ở lô 19, cb_branch đang giữ số của lô 9 (`read_batch = 9`). Sai số này
chỉ phụ thuộc luồng sạch: `deviation(truth[9], truth[19])`. Hai cấu hình có cùng seed nên luồng sạch giống hệt
(đã kiểm: kết quả `truth` của hai cấu hình bằng nhau từng dòng; thao tác sinh từ luồng sạch và không phụ thuộc
drift, §5.2). Cả hai cũng có cùng cửa sổ giữ (lô 10 đến F = 20), và `q1` đọc cả `l_returnflag` lẫn `l_discount`
nên bị giữ trong cả hai cấu hình. Vì vậy `err_max` của circuit breaker là "độ cũ lớn nhất của q1 trong 10 lô", giống
nhau theo thiết kế, không liên quan tới kiểu drift. Ở unit, giá trị lớn nhất đến từ `top10_parts` (0.3), báo cáo
không đọc hai cột kia.

**P11: `new_value__duration_1` chỉ có 5 sự kiện lỗi.** Với C3, drift new_value chỉ đi qua cập nhật "trả hàng" có
giá trị sạch 'R'. Ở SF 0.1 mỗi lô có khoảng 257 cập nhật, trong đó 50% là trả hàng, 50% số đó ra 'R', rồi rate 0.1:
khoảng 6 sự kiện mỗi lô. Duration 1 thì chỉ có một lô drift (đo được 5 sự kiện ở lô 10). Cấu hình gốc 5 lô đo được
41 sự kiện.

### Điều bất thường khác thấy được

- Script báo `staleness_mean` của gate_revert = 0 ở mọi mức duration và fix_after. Đây **không** phải điều bất
  thường cần dừng: cổng ở chế độ `clean` đọc dữ liệu lô hiện tại nên độ cũ bằng 0 theo định nghĩa; duration và
  fix_after không lẽ ra phải ảnh hưởng tới nó. Ghi lại để người đọc biết.
- Không có `wrong_releases > 0` của gate_revert ở oracle hoàn hảo, không có `err_mean` NaN, không có cặp `clean` nào
  có sai số > 0.5.
- `err_mean_scalar` của "Không làm gì" với new_value chỉ 0.0001: 41 dòng 'X' trên khoảng 600 nghìn dòng hầu như không
  làm lệch báo cáo scalar. `err_mean` (0.25) đến gần hết từ báo cáo grouped (`avg_qty_by_flag`, `q1` có thêm nhóm
  'X', bị phạt 1.0). Với kịch bản v2, drift new_value ở rate 0.1 rất nhẹ đối với báo cáo scalar.
- Ở unit, lợi thế của cổng so với cb_branch nhỏ hơn hẳn v1: err_mean 0.0023 so với 0.0112, staleness 0 so với 1.29,
  unnecessary_holds 0 so với 0.
- Factor 2 + rules: bộ phát hiện không đánh dấu dòng nào (luật r ≥ 5 không bắt được hệ số 2), chỉ mở sự cố `low`
  theo trung vị lô.

### Hướng xử lý (chưa làm)

- P4: hoặc đổi tiêu chí (so `err_max` của chiến lược không giữ như `nothing`, hoặc chỉ trên báo cáo không đọc chung
  hai cột), hoặc cho null_spike một cửa sổ khác. Không tự đổi vì quy tắc cấm chỉnh tiêu chí để qua.
- P11: tăng rate mặc định của new_value, hoặc bỏ mức `duration = 1` của new_value, hoặc hạ ngưỡng P11 cho riêng mức
  này. Cả ba đều đổi đặc tả nên không tự làm.

**Cổng bậc 2: KHÔNG ĐẠT (P4, P11). Dừng ở bậc 2; chưa chạy bậc 3, 4 và Phần E.**


## Bậc 2 lần 2: pilot sau khi chốt quyết định (2026-11-07) — ĐẠT

Quyết định (DECISIONS.md, "v2: quyết định sau bậc 2"): P4 bỏ vế err_max; new_value rate mặc định 1.0 (quét 0.1, 0.5,
1.0); thêm điều bất thường "cấu hình new_value có sự cố widespread". `runs/` của pilot lần 1 đã xóa; `configs/` sinh lại
(37 cấu hình). Lệnh như lần 1. Không lần chạy nào lỗi; 98 giây cả replay. Cấu hình unit và null_spike dùng lại cache
luồng của lần 1 (drift không đổi, khóa cache trùng), nên thời gian của chúng thấp hơn.

| Mã | Kiểm tra | Kết quả | Số đo |
|---|---|---|---|
| P1 | Sự cố đóng đúng lô F (oracle hoàn hảo) | ĐẠT | 8/8 cấu hình đóng đúng F (20; duration 1 → 16; duration 20 → 35; fix_after 2 → 17; fix_after 20 → 35) |
| P2 | `duration` có tác dụng | ĐẠT | staleness_mean cb_branch: 3.9315 > 1.2891 > 0.6562 |
| P3 | `fix_after` có tác dụng | ĐẠT | staleness_mean cb_branch: 3.9315 > 1.2891 > 0.8077 |
| P4 | Không còn nhóm nhân tạo | ĐẠT | q1 `truth` không có (R, O)/(A, O) ở cả 12 cấu hình (err_max cb_branch ghi thêm: new_value 0.0162, unit 0.3000, null_spike 0.0162) |
| P5 | Không hết hạn ở mặc định | ĐẠT | hold_recall gate_revert = 1.0000 |
| P6 | Bất biến §11.5 ở refresh 1 và 3 | ĐẠT | 16/16, 16/16, 8/8, 16/16, 5/5 lần kiểm đạt |
| P7 | Bộ phát hiện luật không tầm thường | ĐẠT | factor 2 + rules: mark_recall = 0 (không đánh dấu dòng nào); factor 1000 + rules: mark_precision = mark_recall = 1.0 |
| P8 | Kiểm tra phần dư hoạt động | ĐẠT | unit__recall_0.7: pin_fallback_rate = 1.0, wrong_unlabeled = 0 |
| P9 | Thời gian | ghi lại | 19.7 s/lần chạy trung bình (4 song song); không cache: 26 s cho 30 lô, 46–47 s cho 45 lô; có cache 8–12 s |
| P10 | Sự cố đóng khi bộ phát hiện kém | ĐẠT | new_value__precision_0.7 và unit__recall_0.7 đóng ở lô 20 = F |
| P11 | Đủ dữ liệu lỗi (≥ 20) | ĐẠT | new_value: gốc 396, duration 1 → 72, duration 20 → 1619, fix_after 2 → 396, fix_after 20 → 397, precision 0.7 → 396; null_spike 309; mọi cấu hình unit 3572 |

Điều bất thường phải dừng: **không có**. Không cấu hình new_value nào có sự cố widespread; gate_revert không có
`wrong_releases > 0` ở oracle hoàn hảo; không có `err_mean` NaN; không có cặp `clean` nào có sai số > 0.5. Script vẫn
báo `staleness_mean` của gate_revert = 0 ở mọi mức duration và fix_after; như đã ghi ở lần 1, cổng ở chế độ `clean`
đọc dữ liệu lô hiện tại nên độ cũ bằng 0 theo định nghĩa, tham số không lẽ ra phải ảnh hưởng tới nó, nên không tính là
điều bất thường phải dừng.

**Bảng chính rút gọn (seed 0, tham số mặc định)**

base_new_value:

| Chiến lược | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases | wrong_unlabeled |
|---|---|---|---|---|---|---|
| Không làm gì | 0.2506 | 0.0010 | 0.00 | 0.0 | 50.0 | 50.0 |
| Chỉ cảnh báo | 0.2506 | 0.0010 | 0.00 | 0.0 | 0.0 | 0.0 |
| Circuit breaker một điểm | 0.0021 | 0.0014 | 3.44 | 110.0 | 0.0 | 0.0 |
| Circuit breaker từng nhánh | 0.0021 | 0.0014 | 1.29 | 10.0 | 0.0 | 0.0 |
| Chỉ ghim snapshot | 0.0021 | 0.0014 | 1.29 | 10.0 | 0.0 | 0.0 |
| Cổng + loại dòng (drop) | 0.0007 | 0.0008 | 0.00 | 10.0 | 0.0 | 0.0 |
| Cổng + hoàn tác (đề tài) | 0.0114 | 0.0010 | 0.00 | 10.0 | 0.0 | 0.0 |

base_unit:

| Chiến lược | err_mean | err_mean_scalar | staleness_mean | unnecessary_holds | wrong_releases | wrong_unlabeled |
|---|---|---|---|---|---|---|
| Không làm gì | 0.5744 | 0.4732 | 0.00 | 0.0 | 60.0 | 60.0 |
| Chỉ cảnh báo | 0.5744 | 0.4732 | 0.00 | 0.0 | 0.0 | 0.0 |
| Circuit breaker một điểm | 0.0112 | 0.0019 | 3.44 | 100.0 | 0.0 | 0.0 |
| Circuit breaker từng nhánh | 0.0112 | 0.0019 | 1.29 | 0.0 | 0.0 | 0.0 |
| Chỉ ghim snapshot | 0.0112 | 0.0019 | 1.29 | 0.0 | 0.0 | 0.0 |
| Cổng + loại dòng (drop) | 0.0027 | 0.0021 | 0.00 | 0.0 | 0.0 | 0.0 |
| Cổng + hoàn tác (đề tài) | 0.0023 | 0.0017 | 0.00 | 0.0 | 0.0 | 0.0 |

**Điều bất thường thấy được (không phải điều kiện dừng)**

- Với new_value rate 1.0, **gate_revert có err_mean 0.0114, cao hơn cb_branch (0.0021) và gate_drop (0.0007)**. Gần
  hết đến từ báo cáo `q1` (sai số trung bình 0.087 ở chế độ `clean`): khung nhìn sạch đưa 'X' về giá trị sạch trước
  đó của dòng, tức 'N' trước lần trả hàng, trong khi `l_linestatus` đã là 'F'. Các dòng này rơi vào nhóm (N, F) vốn
  rất nhỏ trong TPC-H, làm nhóm đó lệch khoảng 10%. Loại dòng (drop) chỉ làm nhóm (R, F) thiếu vài trăm dòng trên rất
  nhiều dòng nên lệch ít. Đây là giới hạn "khung nhìn sạch làm số thiếu/cũ chứ không làm số đúng" (mục 11 của báo
  cáo), lộ rõ khi drift đi qua UPDATE. err_mean_scalar của gate_revert (0.0010) bằng "không làm gì" (0.0010).
- unit: gate_revert err_mean 0.0023 so với cb_branch 0.0112; staleness 0 so với 1.29; giữ oan 0 ở cả hai.

**Cổng bậc 2: ĐẠT.** Cấu hình tạm `unit__factor_2__rules` được xóa khỏi `runs/` sau khi ghi kết quả (không thuộc
`configs/`, không vào báo cáo và `seeds-needed`).

## Bậc 3: vừa, 5 seed (2026-11-07) — KHÔNG ĐẠT, đã dừng

Lệnh: `python -m cg run-all --configs configs --runs runs --jobs 4 --seeds 5` (37 cấu hình × 5 seed = 185 lần chạy,
11 lần đã có từ pilot được bỏ qua), rồi `python -m cg seeds-needed`. Thời gian: 1107 giây (18,5 phút) cả replay.

| Kiểm tra | Kết quả |
|---|---|
| Không lần chạy nào lỗi | ĐẠT (185/185, đủ 5 seed ở mọi cấu hình) |
| Bất biến §11.5 trên mọi cấu hình oracle hoàn hảo, refresh 1 và 3 | ĐẠT: wrong_unlabeled 230/230, wrong_releases 230/230, pass khớp đáp án 115/115, giữ oan ≤ cb_branch 230/230, line_count/orders_total không bị giữ 45/45 |
| Không có sự cố widespread ở cấu hình new_value | ĐẠT |
| Không có `wrong_releases > 0` của gate_revert ở oracle hoàn hảo; không có `err_mean` NaN | ĐẠT |
| Không có chỉ số giống hệt nhau ở mọi mức của tham số lẽ ra phải ảnh hưởng tới nó | ĐẠT |
| Không có sai số > 0.5 ở chế độ `clean` | **KHÔNG ĐẠT**: `new_value__update_frac_0.7`, cả 5 seed, 6–7 cặp mỗi seed, đều là gate_revert / `q1` (lớn nhất 0.636) |

### Nguyên nhân

Cùng cơ chế đã ghi ở bậc 2 lần 2, nhưng lớn hơn khi có nhiều cập nhật. Drift new_value đi qua cập nhật "trả hàng":
dòng đang `('N', 'O')` được ghi thành `('X', 'F')` thay vì `('R', 'F')`. Khung nhìn sạch (V_revert, §6) chỉ hoàn tác cột
nghi lỗi về giá trị sạch gần nhất của chính cột đó, tức 'N' trước lần trả hàng, còn `l_linestatus` giữ 'F' của sự kiện
mới nhất. Dòng vì vậy rơi vào nhóm `('N', 'F')`, vốn rất nhỏ trong TPC-H. Ví dụ seed 0, lô 14, cột `count_order` của q1:

| Nhóm | truth | full (bẩn) | revert | drop |
|---|---|---|---|---|
| (N, F) | 3 562 | 3 562 | **5 764** (+62%) | 3 562 |
| (R, F) | 152 234 | 150 032 | 150 032 | 150 032 |
| (X, F) | — | 2 202 | — | — |

Với `update_frac = 0.7` số lần trả hàng gấp khoảng 5 lần cấu hình gốc, nên nhóm (N, F) lệch hơn 50% (cấu hình gốc:
lớn nhất 0.108). `gate_drop` không bị (loại dòng thì (N, F) giữ đúng). Đây không phải lỗi cài đặt: V_revert làm đúng §6.
Đây là giới hạn của ngữ nghĩa "hoàn tác về giá trị sạch trước đó" khi lỗi đi vào qua UPDATE và cột lỗi có liên hệ
với cột khác cùng bị cập nhật (`l_returnflag` và `l_linestatus`): kết quả là một tổ hợp giá trị không bao giờ có trong
dữ liệu sạch.

### `seeds-needed` (5 seed)

208 dòng (cấu hình × chỉ số × chiến lược) có chênh lệch khác 0. n* (kẹp vào [5, 20]): 107 dòng cần 5, 18 dòng cần
7–19, 83 dòng cần 20. n* thô lớn nhất = 480 994 (`unit__recall_0.7/0.5`, err_mean: chênh lệch gate_revert − cb_branch
chỉ 0.00016 trong khi nửa KTC là 0.0049). **n* = 20.** Lý do: nhiều cặp có chênh lệch giữa hai chiến lược rất nhỏ so
với độ dao động giữa seed, nên tiêu chí "nửa KTC < 10% chênh lệch" không đạt được với số seed hợp lý; kẹp ở 20.
Bảng đầy đủ: `runs/seeds_needed.json`.

### Hướng xử lý (chưa làm)

1. Chấp nhận đây là kết quả thật của đề tài và bỏ (hoặc giới hạn) điều kiện dừng "sai số > 0.5 ở chế độ clean":
   ghi vào báo cáo như một giới hạn của V_revert khi lỗi đi qua UPDATE. Có thể giữ điều kiện cho gate_drop, hoặc chỉ
   dừng khi sai số ở `clean` vượt sai số của "không làm gì" cùng cặp.
2. Đổi ngữ nghĩa V_revert (hoàn tác cả dòng về sự kiện sạch gần nhất thay vì từng cột): đổi lõi và §6, trái với yêu
   cầu "giữ nguyên lõi".
3. Bỏ mức `update_frac = 0.7` của new_value.

**Cổng bậc 3: KHÔNG ĐẠT (sai số > 0.5 ở chế độ clean). Dừng ở bậc 3; chưa chạy bậc 4 và Phần E.**
