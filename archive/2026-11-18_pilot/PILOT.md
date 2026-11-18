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

## Bậc 2 lần 3: pilot sau C13 (2026-11-07) — KHÔNG ĐẠT, đã dừng

Sau quyết định C13 (hoàn tác theo sự kiện, `gate_revert_event` là chiến lược chính; DECISIONS.md "quyết định sau bậc 3
lần đầu"), `runs/` và `cache/streams/` đã xóa, pilot chạy lại với 12 cấu hình như trước (SF 0.1, seed 0). Không lần
chạy nào lỗi; 129 giây cả replay. Điều kiện dừng "sai số > 0.5 ở clean" thay bằng "ở gate_revert_event, cặp ở chế độ
clean có sai số lớn hơn của `nothing` trên cùng cặp".

| Mã | Kết quả | Số đo |
|---|---|---|
| P1 | ĐẠT | 8/8 cấu hình đóng đúng F |
| P2 | ĐẠT | staleness_mean cb_branch 3.9315 > 1.2891 > 0.6562 |
| P3 | ĐẠT | 3.9315 > 1.2891 > 0.8077 |
| P4 | ĐẠT | q1 `truth` không có (R, O)/(A, O) |
| P5 | ĐẠT | hold_recall gate_revert_event = 1.0 |
| P6 | ĐẠT | bất biến (gồm cả gate_revert_event) 16/16, 16/16, 8/8, 16/16, 5/5 |
| P7 | ĐẠT | factor 2 + rules: mark_recall = 0; factor 1000 + rules: 1.0 / 1.0 |
| P8 | ĐẠT | unit__recall_0.7: pin_fallback_rate gate_revert_event = 1.0, wrong_unlabeled = 0 |
| P9 | ghi lại | 27.0 s/lần chạy trung bình (4 song song); không cache 30 s/30 lô, 52–54 s/45 lô; có cache 11–16 s |
| P10 | ĐẠT | precision 0.7 và recall 0.7 đóng ở lô 20 = F |
| P11 | ĐẠT | new_value gốc 396, duration 1 → 72; unit 3572; null_spike 309 |

**Sai số lớn nhất ở chế độ clean của ba cách làm sạch (seed 0)**

| Cấu hình | gate_drop | gate_revert (theo cột) | gate_revert_event (theo sự kiện) |
|---|---|---|---|
| base_new_value | 0.0027 (q1, lô 17) | 0.1080 (q1, lô 17) | 0.0027 (q1, lô 17) |
| new_value__duration_20 | 0.0110 (q1, lô 29) | 0.4507 (q1, lô 29) | 0.0110 (q1, lô 29) |
| new_value__fix_after_20 | 0.0027 (q1, lô 17) | 0.1094 (q1, lô 31) | 0.0027 (q1, lô 17) |
| base_unit | 0.0111 (q1, lô 14) | 0.0102 (q1, lô 14) | 0.0102 (q1, lô 14) |

Hoàn tác theo sự kiện bỏ được lỗi (N, F) của hoàn tác theo cột ở q1 (0.108 → 0.0027 ở cấu hình gốc).

### Kiểm tra không đạt: gate_revert_event ở clean sai hơn "không làm gì" trên cùng cặp

| Cấu hình | Số cặp clean | Số cặp sai hơn `nothing` | Báo cáo | err lớn nhất | err của `nothing` |
|---|---|---|---|---|---|
| base_new_value | 60 | 10 | `nonreturned_lines` | 0.000871 | 0 |
| new_value__duration_1 | 36 | 6 | `nonreturned_lines` | 0.000159 | 0 |
| new_value__duration_20 | 150 | 25 | `nonreturned_lines` | 0.003525 | 0 |
| new_value__fix_after_2 | 42 | 7 | `nonreturned_lines` | 0.000871 | 0 |
| new_value__fix_after_20 | 150 | 25 | `nonreturned_lines` | 0.000871 | 0 |
| new_value__precision_0.7 | 60 | 10 | `nonreturned_lines` | 0.000584 | 0 |

Mọi cặp vi phạm đều là báo cáo `nonreturned_lines` (`COUNT(*) WHERE l_returnflag IN ('A', 'N')`), ở mọi lô có sự
cố. gate_revert (theo cột) bị đúng cùng các cặp đó; gate_drop không bị.

### Nguyên nhân

Giá trị lỗi 'X' và giá trị đúng 'R' nằm **cùng phía** của bộ lọc `IN ('A', 'N')`: cả hai đều không được đếm. Vì vậy trên
dữ liệu bẩn báo cáo này **đúng tuyệt đối** (`nothing` có sai số 0). Hai cách hoàn tác đưa dòng về giá trị trước lần trả
hàng là 'N', nên dòng bị đếm thêm: sai số bằng số dòng 'X' chia tổng (0.0009 ở cấu hình gốc, 0.0035 khi drift kéo dài 20
lô). Loại dòng (drop) bỏ dòng khỏi cả tử lẫn mẫu nên vẫn đếm đúng.

Cổng chọn `clean` vì ở tau = 0 phép thử giả thuyết thấy độ lệch: `as:R` cho đúng số `full` nhưng `as:N` thì không, nên
max_dev > 0 và báo cáo không được `pass`. Ở tau = 0.01, max_dev ≈ 0.0009 < tau nên báo cáo sẽ `pass` (hiện số đúng kèm
khoảng). Đây không phải lỗi cài đặt; đây là giới hạn chung của mọi cách "hoàn tác về giá trị trước lỗi": với báo cáo
mà giá trị lỗi và giá trị đúng tác động như nhau, hoàn tác làm số tệ hơn không làm gì. Sai số rất nhỏ (< 0.004).

Ghi thêm: script vẫn báo `staleness_mean` của gate_revert = 0 ở mọi mức duration và fix_after; như các lần trước, đó là
đúng theo định nghĩa (clean đọc lô hiện tại), không tính là điều bất thường phải dừng.

### Hướng xử lý (chưa làm)

1. Giữ điều kiện nhưng thêm ngưỡng: chỉ dừng khi sai số ở clean lớn hơn sai số của `nothing` **quá tau mặc định hoặc
   một biên** (ví dụ 0.01), vì chênh lệch dưới 0.004 là kết quả thật, không phải lỗi.
2. Chỉ dừng khi gate_revert_event sai hơn `nothing` **và** sai hơn gate_drop trên cùng cặp (tức hoàn tác theo sự kiện
   kém hơn cả đối chứng đơn giản nhất), còn trường hợp như `nonreturned_lines` ghi vào báo cáo như một giới hạn.
3. Chấp nhận như kết quả, bỏ điều kiện, và nêu trong báo cáo: "hoàn tác có thể làm số tệ hơn không làm gì khi giá
   trị lỗi và giá trị đúng có cùng tác động lên báo cáo".

**Cổng bậc 2 (lần 3): KHÔNG ĐẠT. Dừng; chưa chạy lại bậc 3, bậc 4 và Phần E.**

## Bậc 2 lần 4: pilot sau quyết định về điều kiện clean (2026-11-07) — ĐẠT

Quyết định (DECISIONS.md, "quyết định sau pilot lần 3"): dừng ở chế độ clean của gate_revert_event khi sai số >
`nothing` + 0.01 hoặc > 0.1; đánh đổi giữa các chiến lược thì ghi lại, không dừng. `runs/` và `cache/streams/` xóa,
pilot chạy lại (12 cấu hình, SF 0.1, seed 0, 153 giây cả replay, không lỗi).

| Mã | Kết quả | Số đo |
|---|---|---|
| P1 | ĐẠT | 8/8 cấu hình oracle hoàn hảo đóng đúng F |
| P2 | ĐẠT | staleness_mean cb_branch 3.9315 > 1.2891 > 0.6562 |
| P3 | ĐẠT | 3.9315 > 1.2891 > 0.8077 |
| P4 | ĐẠT | q1 `truth` không có (R, O)/(A, O) |
| P5 | ĐẠT | hold_recall gate_revert_event = 1.0 |
| P6 | ĐẠT | bất biến 16/16, 16/16, 8/8, 16/16, 5/5 |
| P7 | ĐẠT | factor 2 + rules: mark_recall = 0; factor 1000 + rules: 1.0 / 1.0 |
| P8 | ĐẠT | unit__recall_0.7: pin_fallback_rate gate_revert_event = 1.0, wrong_unlabeled = 0 |
| P9 | ghi lại | 32.3 s/lần chạy trung bình (4 song song) |
| P10 | ĐẠT | precision 0.7 và recall 0.7 đóng ở lô 20 = F |
| P11 | ĐẠT | new_value gốc 396, duration 1 → 72; unit 3572; null_spike 309 |

Điều bất thường phải dừng: **không có** (gate_revert_event không có cặp clean nào sai hơn `nothing` quá 0.01 hay sai
số > 0.1).

**Đánh đổi ghi lại (không dừng): cặp clean sai hơn "không làm gì"**

| Cấu hình | Chiến lược | Số cặp | Sai số lớn nhất | Báo cáo |
|---|---|---|---|---|
| base_new_value | gate_revert, gate_revert_event | 10 mỗi chiến lược | 0.0009 | `nonreturned_lines` |
| new_value__duration_1 | gate_revert, gate_revert_event | 6 | 0.0002 | `nonreturned_lines` |
| new_value__duration_20 | gate_revert, gate_revert_event | 25 | 0.0035 | `nonreturned_lines` |
| new_value__fix_after_2 | gate_revert, gate_revert_event | 7 | 0.0009 | `nonreturned_lines` |
| new_value__fix_after_20 | gate_revert, gate_revert_event | 25 | 0.0009 | `nonreturned_lines` |
| new_value__precision_0.7 | gate_revert, gate_revert_event | 10 | 0.0006 | `nonreturned_lines` |
| new_value__precision_0.7 | gate_drop | 19 | 0.0027 | `nonreturned_lines`, `returned_qty` |

`nonreturned_lines` không phải lỗi: báo cáo đúng tuyệt đối trên dữ liệu bẩn vì bộ lọc `IN ('A', 'N')` loại cả giá trị
lỗi 'X' lẫn giá trị đúng 'R'; hoàn tác đưa dòng về giá trị trước lỗi 'N' nên đếm thêm; sai số 0.0009–0.0035; báo cáo
được `pass` khi tau ≥ 0.01. Với precision 0.7, gate_drop loại cả dòng bị đánh dấu nhầm nên lệch ở `returned_qty`.

**Sai số clean lớn nhất của ba cách làm sạch (seed 0):** như bảng ở lần 3 (không đổi): ví dụ base_new_value gate_drop
0.0027, gate_revert 0.1080, gate_revert_event 0.0027 (q1, lô 17); duration 20: 0.0110 / 0.4507 / 0.0110 (q1, lô 29).

**Cổng bậc 2: ĐẠT.** Cấu hình tạm `unit__factor_2__rules` xóa khỏi `runs/` sau khi ghi kết quả.

## Bậc 3 lần 2: vừa, 5 seed, sau C13 (2026-11-07) — KHÔNG ĐẠT, đã dừng

Lệnh: `python -m cg run-all --configs configs --runs runs --jobs 4 --seeds 5` (37 × 5 = 185 lần chạy; 11 lần của pilot
được dùng lại), 1371 giây (23 phút) cả replay. `seeds-needed` vẫn chạy và ghi `runs/seeds_needed.json` (n* chốt = 20).

| Kiểm tra | Kết quả |
|---|---|
| Không lần chạy nào lỗi, đủ 5 seed | ĐẠT (185/185) |
| Bất biến §11.5, refresh 1 và 3 (gồm gate_revert_event) | ĐẠT: 230/230, 230/230, 115/115, 230/230, 45/45 |
| Mọi sự cố của cấu hình có lô sửa đều đóng | ĐẠT |
| Cache = không cache (`unit__precision_0.7`, `new_value__recall_0.7`, seed 0) | ĐẠT (giống hệt `results`, `incidents`, `marking`) |
| Không NaN, không widespread ở new_value, không `wrong_releases > 0` ở oracle hoàn hảo, không chỉ số đứng yên theo tham số | ĐẠT |
| gate_revert_event ở clean: sai số ≤ `nothing` + 0.01 và ≤ 0.1 | **KHÔNG ĐẠT**: vế "sai số > 0.1" ở báo cáo `top10_parts` |

**Các cặp vi phạm** (tất cả là `top10_parts`, kind `topk`; vế "> nothing + 0.01" không bị chạm ở cặp nào):

| Cấu hình | Seed vi phạm (số cặp) | Sai số lớn nhất gate_revert_event | `nothing` cùng lô (nhỏ nhất) | cb_branch (lớn nhất) | gate_drop (lớn nhất) |
|---|---|---|---|---|---|
| unit__duration_20 | 0 (6), 1 (11), 2 (12), 3 (4) | 0.4 | 0.9 | 0.5 | 0.4 |
| unit__update_frac_0 | 3 (4) | 0.2 | 0.9 | 0.3 | 0.2 |
| unit__fix_after_20 | 2 (1) | 0.2 | 1.0 | 0.5 | 0.2 |
| unit__fix_after_null | 2 (1) | 0.2 | 1.0 | — | 0.2 |

### Nguyên nhân

`top10_parts` là top 10 part theo `SUM(l_extendedprice)`; độ lệch topk là `1 − |giao| / 10`, nên chỉ nhận các bậc 0.1, 0.2, …
Với drift unit, dòng **chèn mới** trong cửa sổ drift có giá × 1000 và không có giá trị sạch nào. Theo §6 và §6.4, cả hai
cách hoàn tác (và drop) đều **loại** các dòng đó, nên tổng của vài part giảm và thứ hạng ở biên top 10 đổi. Ví dụ
`unit__duration_20`, seed 2, lô 16: đáp án có part 13973 và 19804, khung nhìn hoàn tác có 18947 và 19611 thay vào (tổng
của part thứ 10 trong đáp án 2 269 338 so với 2 242 343 của part thay vào), độ lệch 0.2. Drift kéo dài 20 lô thì
nhiều dòng bị loại hơn, nên tới 0.4.

Đây không phải lỗi code: gate_drop và gate_revert (theo cột) lệch y hệt (với unit hai cách hoàn tác trùng nhau, đã có
test), `nothing` lệch 0.9–1.0 (giá × 1000 chiếm hết top 10), cb_branch lệch tới 0.5. Đây là giới hạn "khung nhìn sạch
làm số thiếu" (mục 11 của báo cáo) gặp một báo cáo topk có độ lệch rời rạc, nhạy với dòng bị loại. Vế "> 0.1" của điều
kiện dừng được đặt với tinh thần bắt sai số lớn kiểu (N, F) ở q1 (0.45), nhưng với topk một lần đổi chỗ đã là 0.1.

### Hướng xử lý (chưa làm)

1. Áp vế "> 0.1" chỉ cho báo cáo `scalar` và `grouped`; với `topk` chỉ dùng vế "> `nothing` + 0.01" (độ lệch topk rời rạc
   theo bậc 0.1, và ở mọi cặp vi phạm gate_revert_event vẫn tốt hơn hoặc bằng cb_branch và drop).
2. Giữ điều kiện nhưng coi trường hợp này là đánh đổi (dòng chèn trong cửa sổ drift không có giá trị sạch thì phải bị
   loại), ghi vào báo cáo và đi tiếp.
3. Đổi ngưỡng tuyệt đối thành 0.2 hoặc 0.5 cho mọi loại báo cáo.

**Cổng bậc 3 (lần 2): KHÔNG ĐẠT. Dừng; chưa chạy bậc 4 và Phần E.**

## Bậc 3 lần 2, kiểm lại với tiêu chí cuối (2026-11-07) — ĐẠT

Quyết định (DECISIONS.md, "quyết định sau bậc 3 lần 2 — tiêu chí cuối"): ở chế độ clean của gate_revert_event, dừng
khi (a) sai số > `nothing` + 0.01, hoặc (b) sai số > 0.1 **và** > `gate_drop` + 0.01. Không chạy lại; kiểm trên đúng
dữ liệu bậc 3 lần 2.

| Kiểm tra | Kết quả |
|---|---|
| Lần chạy lỗi, đủ 5 seed | ĐẠT (0 lỗi, 37/37 cấu hình đủ seed) |
| Bất biến §11.5 (refresh 1 và 3) | ĐẠT: 230/230, 230/230, 115/115, 230/230, 45/45 |
| Sự cố có lô sửa mà không đóng | ĐẠT (không có) |
| Cache = không cache | ĐẠT (`unit__precision_0.7`, `new_value__recall_0.7`, seed 0 giống hệt) |
| NaN | ĐẠT (không có) |
| Điều kiện clean của gate_revert_event | ĐẠT (không cặp nào vi phạm (a) hoặc (b)) |

**Ghi lại (không dừng):**

- Cặp clean sai hơn `nothing`: gate_revert và gate_revert_event ở mọi cấu hình new_value, chỉ `nonreturned_lines`, lớn
  nhất 0.005 (`update_frac = 0.7`); ở unit với precision < 1, 4–16 cặp, lớn nhất 0.0001 (q1, rev_*). gate_drop với
  unit precision 0.5 có 17 cặp, lớn nhất 0.1 (có `top10_parts`), vì loại cả dòng bị đánh dấu nhầm.
- Cặp clean sai số > 0.1: gate_revert (theo cột) ở mọi cấu hình new_value, chỉ q1 (tổ hợp (N, F)), lớn nhất 0.653
  (`update_frac = 0.7`), trong khi gate_drop cùng cặp ≤ 0.015; ba cổng ở unit `duration_20`, `fix_after_20`,
  `fix_after_null`, `update_frac_0`, chỉ `top10_parts`, lớn nhất 0.4, gate_drop cùng cặp bằng đúng như vậy.
- Không có sự cố widespread ở new_value.

**Cổng bậc 3: ĐẠT.** n* = 20 (chốt; `seeds-needed` thô 480 994, tiêu chí suy biến khi chênh lệch gần 0).

## Bậc 4 (20 seed) — KHÔNG ĐẠT (2026-11-07)

Lệnh: `python -m cg run-all --configs configs --runs runs --jobs 4 --seeds 20`. 740 lần chạy (185 có sẵn từ bậc 3,
555 mới), 0 lỗi, 4332 giây phần chạy, khoảng 83 phút tính cả replay và metrics. Kiểm cổng (`runs/gate_tier4.txt`):

| Kiểm tra | Kết quả |
|---|---|
| Lần chạy lỗi, đủ 20 seed | ĐẠT (0 lỗi, 37/37 cấu hình đủ seed) |
| Bất biến §11.5 (refresh 1 và 3) | ĐẠT: 920/920, 920/920, 460/460, 920/920, 180/180 |
| Sự cố có lô sửa mà không đóng | ĐẠT (không có) |
| Cache = không cache | ĐẠT (`unit__precision_0.7`, `new_value__recall_0.7`, seed 0 giống hệt) |
| NaN | ĐẠT (không có) |
| Điều kiện clean của gate_revert_event (điều kiện 1) | **KHÔNG ĐẠT**: vế (b), 15 cặp |

**Các cặp vi phạm** (đều ở `unit__duration_20`, báo cáo `top10_parts`; không cặp nào chạm vế (a); seed 0–4 của bậc 3
không có cặp nào):

| Seed | Lô | gate_revert_event | gate_drop | nothing | cb_branch |
|---|---|---|---|---|---|
| 5 | 19 | 0.2 | 0.1 | 1.0 | 0.2 |
| 7 | 33, 34 | 0.4 | 0.3 | 1.0 | 0.6, 0.5 |
| 11 | 22 | 0.3 | 0.1 | 1.0 | 0.3 |
| 11 | 23–26 | 0.3 | 0.2 | 1.0 | 0.3 |
| 11 | 31–34 | 0.2 | 0.1 | 1.0 | 0.2 |
| 15 | 29–31 | 0.3 | 0.2 | 1.0 | 0.3 |

gate_revert (theo cột) có đúng các sai số này (với unit hai cách hoàn tác trùng nhau). Ở mọi cặp vi phạm,
gate_revert_event không tệ hơn cb_branch.

### Nguyên nhân (đã kiểm từng dòng, seed 11 lô 22)

Dựng lại trạng thái tới lô 22 không dùng cache (`diag_top10.py` ở scratchpad), so từng dòng với `v_truth`:

- `v_revert_event` thiếu 7 683 dòng: các dòng chèn trong cửa sổ drift, không có giá trị sạch. `v_drop` cũng thiếu
  đúng các dòng này. Đây là cơ chế đã ghi ở bậc 3.
- **Cơ chế mới:** `v_revert_event` có 1 206 dòng mà `l_extendedprice` khác đáp án, tỉ lệ 0.91–1.11 (không phải × 1000).
  Mỗi dòng trong số đó đều có một sự kiện `'u'` bị đánh dấu ở `l_extendedprice` và bị bỏ qua (sự kiện gây lỗi), và
  giữ đúng giá trị sạch có trước sự kiện đó, tức là **giá trị cũ**. `v_drop` loại hẳn 1 206 dòng này (thiếu 8 889 =
  7 683 + 1 206).
- Không có giá trị bẩn nào trong `v_revert_event` (0 dòng có tỉ lệ > 100), và `v_revert_event` = `v_revert` từng dòng.

Ở lô 22, giá cũ đẩy part 10955 và 13973 vào top 10, đẩy 10991, 11931, 16774 ra (chênh nhau ở biên chỉ vài nghìn
trên tổng khoảng 2.2–2.3 triệu). Kết quả: hoàn tác trượt 3/10, drop trượt 1/10.

**Đây không phải lỗi code.** Cài đặt đúng §6.4: hệ quả của mệnh đề đã nói khung nhìn "không bằng đáp án: thao tác bị
bỏ qua không được phản ánh, nên số liệu thiếu hoặc **cũ**". Đây là một đánh đổi giữa giữ giá trị cũ (hoàn tác) và loại
dòng (drop) trên một báo cáo topk có độ lệch rời rạc. Ở `unit__duration_20`, `top10_parts`, trên 500 cặp mà cả hai cổng
đều clean, hoàn tác thua drop hơn 0.01 ở 17 cặp, drop thua hoàn tác ở 51 cặp. Tính trung bình cả cấu hình (mặc định,
20 seed): err_mean gate_revert_event 0.0251, gate_drop 0.0273, cb_branch 0.0286, nothing 0.788.

Vì sao chỉ thấy ở 20 seed: drift 20 lô thì có nhiều sự kiện cập nhật giá bị bỏ qua hơn. Ở 5 seed đầu, hai cơ chế cho
cùng thứ hạng với drop ở mọi lô.

Ghi lại khác (không dừng; cùng loại đã ghi ở bậc 3):
- clean sai hơn `nothing`: chỉ `nonreturned_lines` ở new_value (≤ 0.0036, ở `duration_20`) và q1/rev_* ở unit
  precision < 1 (≤ 0.0001). gate_drop với unit precision 0.5/0.7 tới 0.1 (`top10_parts`).
- clean > 0.1: gate_revert (theo cột) ở q1 của new_value, lớn nhất 0.653 (`update_frac_0.7`), gate_drop cùng cặp
  ≤ 0.015; `top10_parts` ở unit cho cả ba cổng, ≤ 0.5.
- Không có sự cố widespread ở new_value.

**Cổng bậc 4: KHÔNG ĐẠT** theo luật "vi phạm điều kiện 1 thì dừng". Dữ liệu 20 seed đã đủ và qua mọi kiểm tra lỗi
code. Chưa làm Phần E; chưa quyết định.

### Quyết định sau bậc 4 (2026-11-07)

Đây là đánh đổi, không phải lỗi: không sửa định nghĩa, không chạy lại, làm Phần E. Báo cáo bổ sung: cơ chế "giữ giá
cũ" trong mục giới hạn (ví dụ seed 11 lô 22; 15 cặp vi phạm vế (b) đều thuộc `unit__duration_20` / `top10_parts`), mục
2d đối đầu từng cặp, mục "Kết quả chính" có KTC 95%. Ghi ở DECISIONS.md ("quyết định sau bậc 4"). **Bậc 4 coi như
xong** với dữ liệu đã chạy.

## Phần E (2026-11-07)

- `python -m cg plot` (8 hình ở `runs/figures/`), `python -m cg report` → `BAO_CAO_BENCHMARK.md` (mẫu cố định, 37 cấu
  hình × 20 seed, n* = 20 kèm lý do ở mục 0).
- Báo cáo thêm: mục "Kết quả chính" (7 ý, hiệu theo cặp seed và KTC 95%), mục 2d (đối đầu từng cặp), các ý giới hạn
  mới (giữ giá cũ, thả nhầm khi recall thấp, NaN khi tập báo cáo bị ảnh hưởng rỗng). Test mới `tests/test_bao_cao.py`;
  `pytest`: 71 qua.
- Ghi lại (không dừng): err_mean NaN ở các tổ hợp replay **không mặc định** khi không báo cáo nào lệch quá tau
  (null_spike với tau ≥ 0.01; `err_mean_scalar` khi không báo cáo scalar nào bị ảnh hưởng). Đây là trung bình trên tập
  rỗng, đã có từ v1 (null_spike, tau 0.05). `unit__recall_0.5`: wrong_releases của gate_revert_event 0.40 ± 0.38, của
  cb_branch 0: khi bộ phát hiện bỏ sót, phép thử giả thuyết không thấy lỗi chưa đánh dấu.

## So sánh v1 và v2

Tham số mặc định, 20 seed, số dạng trung bình ± nửa KTC 95%. v1 lấy từ `BAO_CAO_BENCHMARK_v1.md` (ở v1, "gate_revert"
là "Cổng + hoàn tác (đề tài)"; v1 chưa có gate_revert_event).

| Cấu hình | Chiến lược | err_mean v1 | err_mean v2 | staleness_mean v1 | staleness_mean v2 | unnecessary_holds v1 | unnecessary_holds v2 |
|---|---|---|---|---|---|---|---|
| base_new_value | cb_branch | 0.1329 ± 0.0004 | 0.0019 ± 0.0001 | 15.38 | 1.29 | 81.0 | 10.0 |
| base_new_value | gate_revert (theo cột) | 0.1650 ± 0.0001 | 0.0116 ± 0.0002 | 0.00 | 0.00 | 48.0 | 10.0 |
| base_new_value | gate_revert_event | — | 0.0009 ± 0.0000 | — | 0.00 | — | 10.0 |
| base_unit | cb_branch | 0.1676 ± 0.0042 | 0.0122 ± 0.0028 | 15.38 | 1.29 | 0.2 ± 0.2 | 0.2 ± 0.2 |
| base_unit | gate_revert (theo cột) | 0.4094 ± 0.0074 | 0.0062 ± 0.0025 | 0.00 | 0.00 | 0.0 | 0.0 |
| base_unit | gate_revert_event | — | 0.0062 ± 0.0025 | — | 0.00 | — | 0.0 |

Giải thích:

1. Ở v1, cổng thua cb_branch về err_mean (0.165 so với 0.133 ở new_value, 0.409 so với 0.168 ở unit). Nguyên nhân là
   kịch bản, không phải cơ chế cổng: sự cố không bao giờ đóng (không có đội nguồn sửa), và `N_MAX_HOLD = 48` chỉ áp cho
   cổng. Sau 48 lô cổng bị buộc chuyển sang `warn` và hiện số bẩn (hold_recall v1 = 0.593), còn cb_branch giữ mãi. Lợi
   thế unnecessary_holds của cổng ở v1 (48 so với 81) cũng đến từ chính mốc này: 48/81 = 0.593, đúng bằng hold_recall.
2. Ở v2 (C1, C2, C9), nguồn sửa sau 5 lô và hạn giữ áp đều, nên sai số của mọi chiến lược giảm một tới hai bậc độ lớn
   và cổng thấp hơn cb_branch: 0.0009 so với 0.0019 (new_value), 0.0062 so với 0.0122 (unit). Số v1 và v2 không so
   trực tiếp được vì kịch bản khác (100 lô so với 30, new_value rate 0.1 so với 1.0, C3, C4). Chênh lệch tuyệt
   đối nhỏ (0.001 và 0.006 đơn vị sai số), vì khi sự cố ngắn thì cb_branch chỉ cũ khoảng 1.3 lô.
3. Lợi thế của cổng nhỏ đi ở hai chỗ. Ở new_value với tau = 0, unnecessary_holds bằng nhau (10.0 cả hai); cổng chỉ bớt
   giữ khi tau ≥ 0.01 (0 so với 40). Độ cũ (staleness) giảm từ 15.4 xuống 1.3 lô cho cb_branch, nên khoảng cách độ cũ
   còn lại cũng nhỏ đi. Lợi thế lớn trở lại khi nguồn không sửa (`fix_after = null`: unit 0.0132 so với 0.0454) hoặc
   drift kéo dài (độ cũ 3.9 lô ở `duration = 20`).
4. Hoàn tác theo cột (đề tài ở v1) tệ hơn cb_branch ở new_value v2 (0.0116 so với 0.0019), vì tạo tổ hợp (N, F). Kết
   quả này dẫn tới C13. Hoàn tác theo sự kiện sửa được điều đó, nhưng ở new_value vẫn nhỉnh hơn loại dòng một chút
   (0.0009 so với 0.0008; loại dòng thắng ở 10 939 cặp, thua ở 1 656 cặp, đều do `nonreturned_lines`, `return_rate`,
   `rev_total`, mỗi cặp chênh dưới 0.001). Ở unit, hoàn tác thắng loại dòng ở 19 168 cặp và thua ở 17 cặp.

### Ba cách làm sạch: loại dòng, hoàn tác theo cột, hoàn tác theo sự kiện

Ví dụ `q1` (gộp theo `l_returnflag`, `l_linestatus`), `base_new_value`, seed 0, lô 14 (drift new_value lô 10–14). Bộ
sinh trả hàng 395 dòng trong cửa sổ drift; luồng sạch ghi (R, F), luồng bẩn ghi (X, F). Sự kiện trả hàng đổi **hai**
cột: `l_returnflag` N → R/X và `l_linestatus` O → F.

| Nhóm (flag, status) | Đáp án | Không làm sạch (`full`) | Loại dòng | Hoàn tác theo cột | Hoàn tác theo sự kiện |
|---|---|---|---|---|---|
| (A, F) | 146 861 | 146 861 | 146 861 | 146 861 | 146 861 |
| (N, F) | 3 670 | 3 670 | 3 670 | **4 065** | 3 678 |
| (N, O) | 302 774 | 302 774 | 302 774 | 302 774 | 303 161 |
| (R, F) | 147 338 | 146 943 | 146 943 | 146 943 | 146 943 |
| (X, F) | — | **395** | — | — | — |
| Sai số (trace) | 0 | 1.000 | 0.0027 | **0.1076** | 0.0027 |

(Số là `count_order`.)
- **Loại dòng** bỏ 395 dòng bị đánh dấu: (R, F) thiếu 395, sai số 395 / 147 338 = 0.0027.
- **Hoàn tác theo cột** chỉ đưa cột drift về giá trị sạch trước đó (X → N) mà giữ `l_linestatus = F` của chính sự kiện
  lỗi. Kết quả là 395 dòng (N, F), tổ hợp không có trong dữ liệu sạch, làm nhóm (N, F) lệch 10.8%.
- **Hoàn tác theo sự kiện** bỏ qua cả sự kiện trả hàng nên dòng quay về trạng thái trước đó: 387 dòng (N, O) và 8 dòng
  (N, F) (đã giao trước khi trả hàng). Mọi tổ hợp đều có thể có; số liệu chỉ "cũ" (chưa phản ánh lần trả hàng), nên
  sai số bằng loại dòng (vẫn thiếu đúng 395 dòng ở (R, F)).

Với drift unit, sự kiện gây lỗi chỉ đổi một cột, nên hai cách hoàn tác trùng nhau từng dòng. Khác với loại dòng, hoàn
tác giữ lại dòng có sự kiện gây lỗi với giá trị trước đó (giá cũ nếu sự kiện là một lần đổi giá thật), còn loại dòng bỏ
hẳn dòng. Với báo cáo tổng (q1, q6, rev_*), giá trước gần đáp án hơn là bỏ cả dòng, nên gộp mọi cấu hình unit hoàn tác
thắng loại dòng ở 19 168 cặp. Với `top10_parts`, giá cũ đôi khi đổi thứ hạng ở biên top 10, nên hoàn tác thua ở 17 cặp
(đều ở `unit__duration_20`, là 15 cặp vi phạm vế (b) cộng 2 cặp có sai số ≤ 0.1; mục giới hạn của báo cáo).

## Ablation 2×2 và đường Pareto theo tau (2026-11-07)

Replay lại 37 cấu hình × 20 seed trên `runs/` hiện có (không chạy lại hệ thống; 794 giây, `runs/replay_ablation.log`),
với hai chiến lược mới `lin_clean`, `hyp_pin` và 5 mức tau thêm ở tham số mặc định. **Kiểm tra đạt:** số của 8 chiến lược
cũ ở tau 0, 0.01, 0.05 giống hệt bản trước (mọi ô metrics từng seed, vết, metrics_summary và 5 148 ô bảng của báo cáo
trước); bất biến §11.5 đạt toàn bộ. Chi tiết trong `DECISIONS.md`.

Kết quả (mục 2e, 4b của báo cáo; hiệu theo cặp seed, 20 seed):

- Hai thành phần tách bạch. **Khung nhìn sạch** giảm sai số và độ cũ: `lin_clean − pin_only` err_mean −0.0010 ± 0.0001
  (new_value, tau 0), −0.0060 ± 0.0023 (unit), −0.0322 ± 0.0068 (unit không sửa), staleness −1.29 (−6.94 khi không sửa);
  không đổi unnecessary_holds. **Phép thử giả thuyết** giảm giữ không cần thiết: `hyp_pin − pin_only` unnecessary_holds
  −40 (new_value và null_spike, tau 0.01), −10 (null_spike, tau 0), −0.2 ± 0.2 (unit); không đổi err_mean.
- `gate_revert_event − lin_clean` có err_mean bằng **đúng 0** ở mọi ô (báo cáo được pass không lệch đáp án quá tau), và
  `gate_revert_event − hyp_pin` có unnecessary_holds bằng đúng 0: hai thành phần cộng dồn, không chồng lấn.
- Ở tau = 0 với new_value, phép thử giả thuyết không bớt được lần giữ nào (unnecessary_holds 10 ở cả bốn ô): mọi giả
  thuyết đều lệch `full` một chút. Lợi ích của nó chỉ hiện khi tau > 0.
- null_spike: sự cố có `certainty = approx`, nên khung nhìn sạch không bao giờ dùng được (`lin_clean` = `pin_only`);
  chỉ phép thử giả thuyết có tác dụng.
- Unit × 1000: kết quả ở tau 0 và 0.01 như nhau (độ lệch của mọi giả thuyết lớn hơn nhiều so với 0.01).
- Pareto: unnecessary_holds của gate_revert_event về 0 từ tau 0.002 (new_value), 0.002 (null_spike), luôn ≈ 0 (unit),
  trong khi cb_branch tăng tới 40 vì định nghĩa "bị ảnh hưởng" đổi theo tau. err_mean của gate_revert_event không tăng
  đáng kể theo tau (new_value 0.0009 → 0.0007, unit 0.0062 → 0.0066; null_spike 0.0021 → 0.0048 ở tau 0.001, sau đó tập
  tính rỗng). Không có đánh đổi rõ: tập tính err_mean co lại khi tau tăng, nên đây không phải đường Pareto theo nghĩa chặt.
- wrong_releases = 0 và wrong_unlabeled_all = 0 ở cả hai chiến lược mới, bốn cấu hình ablation, tham số mặc định.

## Sửa đường cong tau: sai số trên tập báo cáo cố định (2026-11-07)

Replay lại 37 cấu hình × 20 seed (922 giây, `runs/replay_fixed.log`) với `err_mean_fixed`, `err_mean_scalar_fixed`.
Kiểm tra đạt: ở tau = 0 mọi ô của 10 chiến lược giống hệt bản trước (chi tiết trong `DECISIONS.md`).

Đường cong (mục 4b, 20 seed): tăng tau từ 0 lên 0.1, gate_revert_event
- new_value: unnecessary_holds 10 → 0 (từ tau 0.002), err_mean_fixed **không đổi** (0.0009); không có đánh đổi.
- null_spike: unnecessary_holds 0.1 → 0, err_mean_fixed **giảm** 0.0021 → 0.0003 (pass hiện số mới thay cho pin cũ).
- unit: unnecessary_holds ≈ 0 ở mọi tau; err_mean_fixed tăng nhẹ 0.0062 → 0.0063 (tau 0.05) → 0.0066 (tau 0.1),
  err_mean_scalar_fixed 0.0016 → 0.0027: đánh đổi duy nhất trong ba kiểu drift.
- cb_branch (một điểm): err_mean_fixed 0.0019 (new_value), 0.0122 (unit), 0.0021 (null_spike).

## M7: demo trên Iceberg + Trino + Superset (2026-11-07)

Chạy `base_new_value` và `base_unit`, seed 0, SF 0.1, 30 lô (namespace `cg` và `cg_unit`). Nhật ký:
`runs/m7/*.log`, `runs/<cfg>/seed=0/m7/<ns>/serve_log.jsonl`, `serve_summary.json`, `check_variants.json`.

| Mã | Kết quả |
|---|---|
| T1 | **Đạt**: `deploy/khoi_dong.sh` trên volume rỗng đưa 5 container về `healthy` sau 60 giây. Image đã có sẵn trên máy, không phải tải. Sau hai lần sửa cấu hình (Trino, REST catalog; xem dưới), dựng lại bằng cùng script đều healthy sau 30–50 giây, nhưng chưa thử lại trên volume rỗng với cấu hình cuối. |
| T2 | **Đạt**: 0 lệch. (a) Trong vòng chạy, mọi kết quả Trino mà `results.parquet` cũng có, ở **mọi** lô: 1 412 kết quả (new_value), 1 292 (unit). (b) `cg check-trino` ở B ∈ {5, 12, 15, 20, 30}, mọi biến thể × 16 báo cáo, so với SQL tham chiếu chạy trên DuckDB: new_value 9 biến thể (full, truth, revert, drop, revert_event, 4 giả thuyết) → 720 kết quả; unit 7 biến thể → 560 kết quả. |
| T3 | **Đạt**: chế độ và `read_batch` của gate_revert_event trên Trino giống `trace.parquet` ở 496/496 cặp (báo cáo, lô) mỗi cấu hình. |
| T4 | Đo ở SF 0.1 (dưới). SF 1: **không chạy, vì không đủ RAM** (dưới). |
| T5 | **Đạt**: dashboard "ContractGate" hiện đủ ba phần, không lỗi; ảnh bản đầu (lô 9, 12, 20, 25) đã thay bằng ảnh của hai màn demo (mục "M7: hoàn thiện"). |

Test integration (`pytest -m integration tests/integration`, 5 lô đầu, namespace `cg_test`): 2 đạt.

**T4, ms/lô trên Trino, SF 0.1** (trung bình; làm sạch và giả thuyết chỉ tính 10 lô có sự cố mở, 6 báo cáo đọc cột drift):

| Phần | new_value | unit |
|---|---|---|
| 16 báo cáo trên `full` (31 lô) | 3 598 | 4 738 |
| Biến thể làm sạch: revert, drop, revert_event × 6 báo cáo (18 truy vấn) | 6 508 | 13 274 |
| Giả thuyết × 6 báo cáo (24 truy vấn new_value, 12 unit) | 5 617 | 5 790 |
| Cập nhật `revert_event_lineitem` (áp lô + ghi đè bảng Iceberg + tag) | 721 | 714 |
| Tạo view của lô | 393 | 236 |
| 16 báo cáo trên `truth` (chỉ cho demo) | 873 | 816 |

4 truy vấn song song (`CG_TRINO_WORKERS=4`), Trino một nút, heap 2,4 GB. Số của unit đo khi máy đang làm việc khác
(dựng dashboard), nên chỉ để tham khảo. So với DuckDB của cùng lần chạy (`timing.parquet` của
`base_new_value` seed 0, chạy song song 4 tiến trình; làm sạch và giả thuyết chỉ tính 10 lô có sự cố): truth + full
254 ms/lô so với 4 471 ms trên Trino (≈ 18 lần), ba khung nhìn sạch 605 so với 6 508 (≈ 11 lần), giả thuyết 251 so
với 5 617 (≈ 22 lần). Không lấy số của mục 7 trong báo cáo: ở đó `run_views`, `run_hyp` là trung bình trên mọi lô,
kể cả các lô không có sự cố (bằng 0). Lý do: mỗi truy vấn tính lại trạng thái hiện tại từ toàn bộ log bằng hàm
cửa sổ (SQL tham chiếu §6.1), còn DuckDB đọc bảng `cur` duy trì tăng dần.

**SF 1 không chạy, vì không đủ RAM.** Ở SF 0.1, Trino đã dùng 3,79/4 GiB. SF 1 có log khoảng 6 triệu dòng, mỗi lô phải
ghi đè `revert_event_lineitem` 6 triệu dòng, và bước stage dựng DuckDB của cả lần chạy SF 1. Máy này có 14,6 GB, đã
treo một lần vì hết RAM ở SF 0.1 (dưới), nên không thử.

**RAM:** stack M7 lúc nghỉ dùng khoảng 5,4 GiB: Trino 3,79, REST catalog 0,64, MinIO 0,48, Superset 0,43, catalog-db
0,03. Lúc chạy kiểm, RAM khả dụng của máy thấp nhất 3,1–3,9 GB. Ngoài stack, máy còn VS Code, trình duyệt, stack
`contractgate-demo` cũ và một stack khác.

**Bất thường đã gặp, đã sửa, rồi đi tiếp:**

- **Lần chạy đầu (lô 0–5) lệch 10/32 kết quả mỗi lô.** Cả 10 là báo cáo dùng `AVG`. Trino `avg(decimal)` trả DECIMAL
  cùng scale (0.0500817 → 0.05), còn DuckDB trả DOUBLE. Đây là lỗi của lớp dịch SQL viết mới cho M7, không phải khác
  biệt logic của `cg/`. Sửa: `AVG(x)` → `AVG(CAST(x AS DOUBLE))` khi dịch. Sau đó chạy lại từ lô 0, mọi số liệu ở bảng
  trên lấy từ lần chạy sau khi sửa. Ghi lại vì tiêu chí dừng có "kết quả Trino khác DuckDB": kết quả khác do lớp dịch,
  không còn khác sau khi sửa.
- **Trino bị OOM-kill** ở 3 GB với heap 80% của image. Sửa: heap 60%, giới hạn 4 GB.
- **REST catalog bị OOM-kill** ở 512 MB (mức của `demo/`) khi kiểm nhiều view song song. Sửa: 1 GB.
- **Máy treo vì hết RAM (cả máy, phải khởi động lại).** Lệnh `cg check-trino` bản đầu dựng đáp án `revert_event` bằng
  cài đặt tham chiếu Python (`revert_event_rows`): nó giữ cả log trong dict Python, cỡ vài GB. Lệnh này chạy cùng lúc
  với Trino 4 GB, REST catalog 1 GB, Superset và các ứng dụng khác của máy. Không mất dữ liệu hay mã. Sửa: dựng đáp án
  tăng dần trong DuckDB (`apply_batch`, `memory_limit` 2 GB), tắt Superset khi kiểm, chạy mỗi lần một việc nặng dưới
  một watchdog dừng lệnh khi RAM khả dụng < 3 GB (< 2 GB khi chụp ảnh).
- **Ảnh chụp có lúc chỉ có chữ "Waiting on trino_iceberg"**, vì Chrome headless không đợi truy vấn thật. Sửa: chụp lại
  tới khi ảnh ≥ 100 KB; cả bốn ảnh đã xem lại bằng mắt.

**Điều cần biết khi trình bày:**

- Với new_value, đường "Cổng" của `rev_total` và `return_rate` trùng đường "Không làm gì". Hoàn tác sự kiện trả hàng
  đưa dòng về 'N', và hai báo cáo này đếm 'N' như 'X'. Lợi thế của cổng ở hai biểu đồ này là độ mới so với circuit
  breaker (giữ số lô 9 suốt lô 10–19), không phải độ chính xác.
- Ở lô 12 không có báo cáo `pass` (6 `clean`, 10 `full`), vì τ = 0 với mọi báo cáo; không đổi τ để có `pass`.

## M7: hoàn thiện (2026-11-07)

**T1 chạy lại với cấu hình cuối trên volume rỗng (đạt).** `cd deploy && docker compose down -v` xóa hết volume của
`cg-m7` (MinIO, catalog-db, Superset), rồi chạy `deploy/khoi_dong.sh`. Cả 5 container `healthy` sau **35 giây** chờ;
cả script, gồm build image từ cache và tạo container, hết **45 giây**. Image đã có sẵn trên máy, không phải tải.

**RAM lúc nghỉ** (`docker stats`, 1 phút sau khi healthy, chưa có dữ liệu): Trino 693 MiB, Superset 404 MiB, REST
catalog 125 MiB, MinIO 108 MiB, catalog-db 48 MiB → **≈ 1,4 GiB**. Sau khi chạy các vòng `serve-trino`, Trino giữ heap
đã cấp nên cả stack khoảng 5,4 GiB lúc nghỉ (mục M7 ở trên).

**Chế độ `--production` của `serve-trino`** chỉ chạy những gì sản phẩm cần để quyết định và hiển thị: 16 báo cáo trên
`full`; `revert_event` và các giả thuyết cho báo cáo đọc cột của sự cố đang mở. Bỏ revert theo cột, drop, truth,
`report_compare`, `report_variants`. Chạy đủ 31 lô cho mỗi cấu hình, có so với DuckDB:

| | Kết quả so khớp `results.parquet` | Lệch | Quyết định lệch `trace.parquet` |
|---|---|---|---|
| base_unit | 676 | 0 | 0 / 496 |
| base_new_value | 796 | 0 | 0 / 496 |

**Bảng chi phí ở chế độ production** (Trino một nút, 4 truy vấn song song, SF 0.1; ms/lô trung bình; "÷ full" là tỉ lệ
so với chạy 16 báo cáo trên `full` của cùng loại lô). Lô có sự cố: 10 lô (10–19), 6 báo cáo đọc cột drift. Lô không có
sự cố: 21 lô.

| Phần | base_unit, có sự cố | ÷ full | base_unit, không có | ÷ full | base_new_value, có sự cố | ÷ full | base_new_value, không có | ÷ full |
|---|---|---|---|---|---|---|---|---|
| 16 báo cáo trên `full` | 3 054 | 1.00 | 3 511 | 1.00 | 3 705 | 1.00 | 3 616 | 1.00 |
| `revert_event` × 6 báo cáo | 604 | 0.20 | 0 | 0 | 149 | 0.04 | 0 | 0 |
| Giả thuyết × 6 báo cáo (12 truy vấn unit, 24 new_value) | 3 656 | 1.20 | 0 | 0 | 6 184 | 1.67 | 0 | 0 |
| Cập nhật `revert_event_lineitem` | 670 | 0.22 | 707 | 0.20 | 673 | 0.18 | 695 | 0.19 |
| Tạo view của lô | 345 | 0.11 | 137 | 0.04 | 407 | 0.11 | 82 | 0.02 |
| `decide_core` | 9 | 0.00 | 9 | 0.00 | 9 | 0.00 | 10 | 0.00 |
| Ghi `report_results` | 71 | 0.02 | 65 | 0.02 | 65 | 0.02 | 64 | 0.02 |
| **Tổng một lô** | **8 411** | **2.75** | **4 428** | **1.26** | **11 192** | **3.02** | **4 467** | **1.24** |

- Lô không có sự cố: ContractGate tốn thêm khoảng 25% so với chỉ chạy báo cáo, chủ yếu do ghi đè
  `revert_event_lineitem` (0.2 lần full).
- Lô có sự cố: gấp 2,75–3,0 lần, gần hết do các giả thuyết. Mỗi giả thuyết là một view dựng lại trạng thái từ log bằng
  hàm cửa sổ; new_value có 4 giả thuyết, unit có 2. Báo cáo trên `revert_event` rẻ (0.04–0.2 lần) vì chỉ đọc một bảng
  đã duy trì sẵn.
- Bảng này không đưa vào `BAO_CAO_BENCHMARK.md`: báo cáo đó sinh tự động bằng `cg/bench/report.py`, mà yêu cầu lần này
  không cho đổi gì trong `cg/` ngoài `engines/trino.py` và `cli.py` (DECISIONS.md, M7).
- Nhật ký: `runs/m7/base_unit_production.log`, `runs/m7/base_new_value_production.log`,
  `runs/<cfg>/seed=0/m7/<ns>/serve_summary.json` (mục `ms_by_kind`).

**Kịch bản demo hai màn** (`docs/KICH_BAN_DEMO.md`). Màn 1 dùng `base_unit` (ngưỡng của benchmark). Màn 2 dùng
`base_new_value` với ngưỡng của demo (`deploy/demo/nguong_demo_man2.yaml`: `rev_total`, `nonreturned_lines`,
`return_rate` = 0.01) và bảng q1 theo nhóm. Ảnh: `docs/anh/man1_*`, `docs/anh/man2_*`, đã xem lại từng ảnh. Diễn tập
đúng các lệnh của kịch bản (thời gian chờ):

| Bước | Thời gian |
|---|---|
| Chuẩn bị màn 1 (`--reset --until 9`) / màn 2 (`--reset --until 11`) | 55 s / 131 s |
| Màn 1: lô 10 / lô 11–14 / lô 15–19 / lô 20 | 13 s / 49 s / 65 s / 9 s |
| Màn 2: lô 12 / lô 13–14 | 31 s / 54 s |

**Điều thấy được ở màn 1, ghi lại để không trình bày sai.** Với `rev_total` ở base_unit seed 0:

| Lô | Không làm gì | Cổng | Circuit breaker |
|---|---|---|---|
| 14 | +765% | −0,68% | −0,11% |
| 19 | +759% | −0,67% | −0,17% |
| 20 | 0 | 0 | 0 |

Cổng cập nhật theo từng lô nhưng thiếu các dòng chèn trong cửa sổ drift (không có giá sạch trước đó), nên thấp hơn
đáp án khoảng 0,7%. Circuit breaker giữ số lô 9; với báo cáo tổng, số chèn và số xóa mỗi lô gần cân nhau, nên số cũ
vẫn sát đáp án. Trên riêng báo cáo này, circuit breaker gần đáp án hơn cổng. Trên toàn benchmark unit, tính trung bình
trên các báo cáo bị ảnh hưởng, cổng vẫn thắng (0.0062 so với 0.0122, mục "Kết quả chính" của báo cáo). Kịch bản ghi
đúng như vậy.

**Q1 ở lô 14 trên dashboard màn 2** khớp từng số với bảng "Ba cách làm sạch" ở trên (seed 0, lô 14): (N, F) đáp án
3 670, theo cột 4 065, theo sự kiện 3 678; (N, O) theo sự kiện 303 161; (R, F) đáp án 147 338, các cách khác 146 943;
(X, F) 395 chỉ ở "Không làm gì".

## M7: dải khoảng của cổng và mục chi phí Trino trong báo cáo (2026-11-08)

- **Biểu đồ `rev_total` bốn đường (màn 1)** có thêm dải tô [`range_min`, `range_max`] của cổng, lấy từ
  `report_results`, chỉ ở các lô có sự cố (lô 10–19). Ở base_unit, mép dưới của dải đúng bằng đáp án (giả thuyết
  ÷ 1000), còn mép trên bằng giá trị "Không làm gì" (giả thuyết giữ nguyên). Ví dụ lô 19: [15,507; 133,142] tỷ, đáp án
  15,507 tỷ. Dưới biểu đồ có chú thích: err_mean trên cả cửa sổ sự cố (cổng 0,0062, circuit breaker từng nhánh
  0,0122) và range_coverage = 1,0, lấy từ `BAO_CAO_BENCHMARK.md` mục 2.2. Kịch bản ở lô 19 nói thẳng là circuit
  breaker tình cờ gần hơn, rồi chỉ vào dải khoảng. Ảnh màn 1 đã chụp lại.
- **Báo cáo benchmark có mục mới "7b. Chi phí trên Trino (chế độ production)"**, đọc
  `runs/m7/t4_production_<cấu hình>.json`. Lần đo T4 ở trên có `serve_summary.json` đã bị các lần chạy demo sau đó
  (`--reset`) ghi đè, nên hai file JSON được dựng lại từ log của lần đo đó (`runs/m7/*_production.log`, mỗi lô một
  dòng). Số trùng bảng ở mục "M7: hoàn thiện", trừ hai ô lệch 1 ms vì log ghi ms đã làm tròn: tổng lô có sự cố của
  base_new_value 11 191 (bảng trên ghi 11 192), `decide_core` lô có sự cố của base_unit 10 (bảng trên ghi 9). Từ nay
  `serve-trino --production` chạy trọn từ lô 0 tự ghi file này, các lần chạy demo không ghi đè.

## Cấu hình bổ sung khi chốt khóa luận: `unit__factor_2__detector_rules` (2026-11-10)

Yêu cầu: lỗi đổi đơn vị hệ số 2, bộ phát hiện bằng luật của sản phẩm (`RulesDetector`), so cổng (`gate_revert_event`)
với circuit breaker từng nhánh (`cb_branch`), 20 seed, SF 0.1, tham số replay mặc định. Lệnh:
`python -m bench run-all --configs <thư mục chỉ có cấu hình này> --jobs 4 --seeds 20` (139 giây, không lần chạy nào
lỗi; `runs/run_factor2_rules.log`). Cửa sổ đánh giá như mọi cấu hình khác.

### Trước khi sửa luật quyết định (lần chạy đầu, code ở tag `v1.0-khoa-luan`)

| Chỉ số (cửa sổ đánh giá, TB ± KTC 95%) | `nothing` | `cb_branch` | `gate_revert_event` |
|---|---|---|---|
| Lượt giữ số (`n_held`) | 0 | 24 ± 0 | 0 |
| Sai số TB, báo cáo scalar (`err_mean_scalar`) | 0,00202 ± 0,00006 | 0,00177 ± 0,00004 | 0,00202 ± 0,00006 |
| Sai số TB, mọi báo cáo (`err_mean`) | 0,0140 ± 0,0036 | 0,0118 ± 0,0027 | 0,0140 ± 0,0036 |
| Hiện số sai không nhãn (`wrong_unlabeled`) | 56,6 ± 1,7 | 33,95 ± 0,95 | 33,95 ± 0,95 |
| Thả số sai (`wrong_releases`) | 56,6 ± 1,7 | 33,95 ± 0,95 | 56,6 ± 1,7 |
| Độ cũ TB (`staleness_mean`) | 0 | 0,234 | 0 |
| Khoảng [min, max] chứa đáp án (`range_coverage`) | — | — | **0** |

Cổng thua `cb_branch`: sai số bằng đúng "không làm gì", và ở lô 11–14 chọn `pass` cho 6 báo cáo đọc giá, hiện số sai
kèm khoảng [min, max] không chứa đáp án. Đây là **lỗi của luật quyết định**, sửa ở mục dưới.

### Sau khi sửa luật: không pass khi tập giả thuyết rỗng nghĩa (tag `v1.0.1-khoa-luan`)

Chạy lại 20 seed (`runs/run_factor2_rules_sau_sua.log`, 65 giây, không lỗi):

| Chỉ số (cửa sổ đánh giá, TB ± KTC 95%) | `nothing` | `cb_branch` | `gate_revert_event` |
|---|---|---|---|
| Lượt giữ số (`n_held`) | 0 | 24 ± 0 | **24 ± 0** |
| Sai số TB, báo cáo scalar (`err_mean_scalar`) | 0,00202 ± 0,00006 | 0,00177 ± 0,00004 | **0,00177 ± 0,00004** |
| Sai số TB, mọi báo cáo (`err_mean`) | 0,0140 ± 0,0036 | 0,0118 ± 0,0027 | **0,0118 ± 0,0027** |
| Hiện số sai không nhãn (`wrong_unlabeled`) | 56,6 ± 1,7 | 33,95 ± 0,95 | 33,95 ± 0,95 |
| Thả số sai (`wrong_releases`) | 56,6 ± 1,7 | 33,95 ± 0,95 | **33,95 ± 0,95** |
| Độ cũ TB (`staleness_mean`) | 0 | 0,234 | 0,234 |
| Khoảng [min, max] chứa đáp án (`range_coverage`) | — | — | — (không còn `pass`) |

Sau khi sửa, cổng **bằng đúng** `cb_branch` ở mọi chỉ số: tập giả thuyết của sự cố `l_extendedprice@11` chỉ có `div:1`
và `keep` (rỗng nghĩa), nên cổng không pass; bộ phát hiện không đánh dấu dòng nào và mức chắc chắn là `low`, nên không
clean; còn lại `pin` ở lô 10 cho 6 báo cáo đọc giá ở lô 11–14 (nhãn "Không có cách hiểu thay thế (hệ số ước = 1) · đang
hiển thị số liệu đến lô 10"), đúng như circuit breaker giữ số lần trước. Cổng không còn thua, nhưng cũng không hơn: khi
bộ phát hiện không xác định được dòng lỗi, cổng chỉ an toàn được bằng circuit breaker. Còn lại 33,95 lượt số sai không
nhãn ở cả hai: lô 10 (sự cố mở chậm một lô) và từ lô 15 (bộ phát hiện không còn báo sự cố dù giá sai vẫn còn).

37 cấu hình cũ không đổi: replay lại toàn bộ 37 cấu hình × 20 seed bằng luật mới, 1 517 file (`trace.parquet`,
`metrics.parquet` từng seed, `metrics_summary.csv`) khớp từng byte với trước khi sửa. Với oracle, hệ số ước luôn là hệ
số thật (≠ 1), nên không có tập giả thuyết rỗng nghĩa nào; test bất biến xác nhận trên cả 38 cấu hình.

### Phân tích bộ phát hiện (giới hạn, không sửa)

Nguyên nhân (đã kiểm ở seed 0, 20/20 seed như nhau):
1. Giá nhân 2 không làm r = giá đơn vị / giá đơn vị lô 0 vượt ngưỡng 5, nên `RulesDetector` không đánh dấu dòng nào
   (`n_suspect_cur` = 0, `mark_recall` = 0).
2. Luật mức lô (trung vị r > 1,05 hai lô liền) mở sự cố `l_extendedprice@11` mức `low`, chậm một lô so với lô bắt đầu 10;
   cổng chỉ phản ứng ở lô 11–14; từ lô 15 mọi báo cáo về `full` dù giá sai còn nằm trong dữ liệu tới lô sửa.
3. Hệ số ước bằng lũy thừa 10 gần nhất: 10^round(log10 1,3) = 1. Trước khi sửa luật, `div:1` và `keep` cho cùng kết
   quả nên cổng chọn `pass` (hiện số sai kèm khoảng không chứa đáp án); sau khi sửa, cổng nhận ra không có cách hiểu
   thay thế và giữ số lô 10.

Phần còn lại là giới hạn của bộ phát hiện bằng luật (ngưỡng 5 và cách ước hệ số theo lũy thừa 10):
với oracle cùng hệ số 2 (`unit__factor_2`), cổng có sai số 0,00193 so với 0,00194 của `cb_branch` và không có số sai
không nhãn. Theo phạm vi đã chốt, không sửa bộ phát hiện; ghi ở mục giới hạn của khóa luận.

## M14: chạy lại các bậc sau khi thêm hợp đồng báo cáo, gate_policy, wap_table, chỉ số mới (2026-11-12)

Đặc tả: SPEC §21; quyết định: DECISIONS.md, mục M14. Script chạy và nhật ký: `runs/m14/` (`pilot.py`, `tier.py`,
`check_tier.py`, `*.log`). Bản chụp trước M14: mọi `metrics.parquet`, `trace.parquet` theo seed và báo cáo sinh bằng
code của commit ea71ff2 trên cùng `runs/`.

**Khớp từng byte (nguyên tắc §21).** Chạy lại không cache `base_new_value`, `base_unit`, `new_value__type_null_spike`
seed 0 SF 0.1: `results`, `incidents`, `marking` giống hệt `runs/`. Sau replay lại, dòng của 10 chiến lược cũ và chỉ
số cũ trong `metrics.parquet`, `trace.parquet` giống hệt bản chụp ở **760/760 seed**. Báo cáo mới chứa mọi dòng của báo
cáo trước M14 (nguyên văn, hoặc là tiền tố của dòng có thêm cột), trừ các ngoại lệ đã khai báo (thời điểm, commit,
"phép thử giả thuyết" → "phép thử độ nhạy").

| Bậc | Việc | Thời gian | Cổng |
|---|---|---|---|
| 1 smoke | `runs_smoke_m14/`: 3 cấu hình gốc + 2 cấu hình nghĩa hỗn hợp, SF 0.01, seed 0 | 61 s + 14 s báo cáo | ĐẠT: 0 lỗi, đủ file (thêm `coverage.parquet`), mọi sự cố đóng ở F = 20, báo cáo sinh được |
| 2 pilot | 2 cấu hình nghĩa hỗn hợp seed 0; replay lại seed 0 của 12 cấu hình pilot | 205 s | ĐẠT: P1, P11 cho cấu hình mới; bất biến §11.5 cho gate_policy, wap_table; dòng cũ khớp 12/12 |
| 3 vừa | nghĩa hỗn hợp seed 1–4; replay lại seed 0–4 của 40 cấu hình | 850 s | ĐẠT: 0 lỗi; dòng cũ khớp 190/190 seed; bất biến, sự cố đóng, NaN, điều kiện clean |
| 4 full | nghĩa hỗn hợp seed 5–19; replay lại seed 5–19; tập giữ lại 6 cấu hình × seed 20–39 (`runs_holdout/`) | 3266 s, cộng `plot`, `report` (2 phút, đỉnh 4,5 GB RAM) | Xem dưới |

**Bậc 4.** 0 lần chạy lỗi; dòng cũ khớp 760/760 seed; bất biến §11.5 cho gate_policy 1040/1040 (wrong_unlabeled,
wrong_releases, unnecessary_holds) và 520/520 (pass đúng đáp án); không NaN; mọi sự cố có lô sửa đều đóng. Điều kiện
clean vế (b) có vi phạm, **cùng loại đã được chấp nhận ở bậc 4 trước** ("giữ giá cũ", `top10_parts`, drift
unit, đánh đổi chứ không phải lỗi; không dừng):
- seed 0–19: đúng 15 cặp cũ của `unit__duration_20` (seed 5, 7, 11, 15), không có cặp mới;
- tập giữ lại: `base_unit` seed 32 lô 13–19, `top10_parts`, gate_revert_event 0.2, gate_drop 0.1, cb_branch 0.2 (cùng
  các cặp ở `unit__detector_rules` seed 32, cùng luồng dữ liệu). gate_policy dùng hoàn tác theo sự kiện ở unit nên có
  cùng sai số.

Sửa trong lúc chạy: `report` bị tràn RAM (exit 137) vì `Data` giữ `metrics.csv` (~150 MB mỗi cấu hình sau M14) của cả
40 cấu hình; giới hạn bộ nhớ đệm còn 3 cấu hình gần nhất, cột chữ dạng `category`. Số liệu không đổi.

**Kết quả chính của M14** (chi tiết: `BAO_CAO_BENCHMARK.md`, ý 8–11 của "Kết quả chính", mục 12–16):
- gate_policy trên tập giữ lại: new_value thấp hơn gate_revert_event (0.0008 so với 0.0009, hiệu −0.0002) và bằng
  gate_drop; unit, null_spike bằng gate_revert_event. Trùng đúng chiều đo trên seed 0–19 (mục 12.3). Một sự cố một kiểu
  lỗi thì gate_policy trùng hẳn gate_drop (new_value) hoặc gate_revert_event (unit, null_spike), nên chỉ là "chọn đúng
  một trong hai", không hơn cả hai.
- Nghĩa hỗn hợp: coverage của báo cáo "bảo đảm" = 1.000 ở cả hai cấu hình; báo cáo "không bảo đảm" 0.602 (70/30) và
  0.535 (50/50): `q1` 0.265 / 0.135, `avg_qty_by_flag` 0.540 / 0.470; `return_rate` (AVG, không bảo đảm) vẫn 1.000 vì mẫu
  số không đổi giữa các giả thuyết thay giá trị.
- wap_table khác cb_single (giữ ít hơn 20 lần mỗi lần chạy: `orders_total`, `order_status_mix`), nhưng giữ không cần
  thiết 80–100 lần nhiều hơn cb_branch; err_mean bằng cb_branch.
- err_now_mean trùng err_mean (chênh 0): err_mean đã so với đáp án ở lô hiện tại. bad_unlabeled_or_stale: cổng 0 ở
  new_value và unit (cb_branch 60, 57); null_spike cổng 30 so với cb_branch 40 (cổng pin nên số cũ vẫn bị tính).
- Chỗ cổng thua (mục 16): err_mean của gate_revert_event cao hơn gate_drop ở 12 cấu hình new_value (hiệu ≤ 0.0008);
  wrong_releases cao hơn cb_branch và wap_table ở `unit__recall_0.5` (0.40 so với 0). Không có chỗ nào gate_policy
  thua đối chứng trên tập giữ lại.

## B1: tái lập sạch toàn bộ benchmark (2026-11-18)

Chạy từ cây sạch ở commit `8d5cbdf` (không file nào đổi), vào thư mục riêng rồi so với kết quả cũ trước khi thay:
`gen-configs` (40 file, không file nào khác bản trong git) → `run-all --jobs 3 --seeds 20` → `run-holdout --jobs 3` →
`seeds-needed` → `plot` → `report`. 3 tiến trình thay vì 4 vì máy chỉ còn khoảng 4 GB RAM trống (đang chạy container
khác). Cache luồng (`bench/cache/streams`) đã bị xóa trước đó nên mọi luồng được sinh lại.

| Việc | Thời gian | Kết quả |
|---|---|---|
| 800 lần chạy + replay (40 cấu hình × seed 0–19) | 11 308 s | 0 lỗi |
| Tập giữ lại (6 cấu hình × seed 20–39) + replay | 6 327 s | 0 lỗi |
| `seeds-needed`, `plot`, `report` | 144 s | n* = 20 |

**So với kết quả cũ (920 seed):**
- `results`, `incidents`, `marking`, `trace`, `coverage` và `config.yaml`: khớp từng byte ở 920/920 seed.
- `metrics.parquet`: khóa (chiến lược, tham số, chỉ số) và thứ tự dòng khớp ở 920/920 seed. Giá trị khớp ở mọi dòng trừ
  chỉ số thời gian (`cost_ms_*`, `run_seconds`, đo đồng hồ thật) và **`storage_ratio`** ở 131 seed (lệch tương đối
  lớn nhất 4,1e-4; số in trong báo cáo, 1.212 / 1.217 / 1.211, không đổi). Nguyên nhân: `storage.json` đo byte của
  file parquet do DuckDB xuất bằng nhiều luồng; thứ tự dòng trong file khác giữa các lần nên dung lượng sau nén lệch
  vài KB, số dòng (`storage_ratio_rows`) giống hệt. Trước B1 chưa ghi nhận điều này.
- Biểu đồ: 8/9 khớp từng byte; `chi_phi_va_luu_tru.png` khác vì có thời gian chạy.
- Báo cáo: mọi dòng giống bản trước, trừ thời điểm, commit, thời gian chạy (máy lúc này chạy nhanh hơn: trung bình
  26,1 s một lần chạy so với 29,6 s), n* thô (480 994 → 1 515 794 545; số này chỉ là cận trên khi hiệu gần 0, cả hai
  đều kẹp về 20) và dòng mới "Cấu hình trong `bench/configs/`".

**Thay kết quả:** `bench/runs/`, `bench/runs_holdout/` là bản B1. Giữ nguyên từ bản cũ những gì benchmark không sinh
lại: `m7/` (số đo chi phí trên Trino của mục 7b, cần Docker), `_moc_m12/`, `m14/`, các log bậc trước. Log của B1:
`runs/run_all_tier5_b1.log`, `runs_holdout/run_holdout_b1.log`.
