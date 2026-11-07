# Kịch bản demo 5 phút: ContractGate trên Iceberg + Trino + Superset (M7)

Cấu hình `base_new_value`, seed 0, SF 0.1, 30 lô: từ lô 10 đến lô 14, mỗi lô có một phần sự kiện trả hàng ghi
`l_returnflag = 'X'` thay vì `'R'`. Đội nguồn sửa ở lô F = 20. Mỗi bước dưới đây gồm lệnh cần gõ, điều cần chỉ ra trên
dashboard và một câu thoại. Số liệu lấy từ lần chạy thật (seed 0).

Dashboard: http://localhost:18088/superset/dashboard/contractgate/. Dashboard tự làm mới 10 giây một lần; có thể
nhấn F5 để làm mới ngay.

## Chuẩn bị (trước giờ trình bày, không tính thời gian)

```bash
deploy/khoi_dong.sh
R=runs/base_new_value/seed=0
.venv-cg/bin/python -m cg load-trino --run $R --reset              # nạp đủ 30 lô vào Iceberg (≈ 1 phút)
.venv-cg/bin/python -m cg serve-trino --run $R --reset --until 8   # ContractGate xử lý tới lô 8
.venv-cg/bin/python deploy/superset/build_dashboard.py
```

Mở dashboard và một terminal ở thư mục repo, đặt `R=runs/base_new_value/seed=0`. Mỗi lô không có sự cố mất khoảng
6 giây. Lô có sự cố mất khoảng 18 giây, vì phải chạy 16 báo cáo cùng các khung nhìn sạch và giả thuyết trên Trino.

## Các bước

| Thời gian | Lệnh | Chỉ ra trên dashboard | Câu thoại |
|---|---|---|---|
| 0:00–0:40 | `.venv-cg/bin/python -m cg serve-trino --run $R --next` (lô 9) | Ô lớn: **Lô 9**, "Không có sự cố đang mở". Bảng: 16 báo cáo đều ⬜ `full`, đọc lô 9. Hai biểu đồ: bốn đường trùng nhau. | "Dữ liệu sạch: cổng không làm gì cả, mọi báo cáo hiện số mới nhất." |
| 0:40–1:40 | `… serve-trino --run $R --next` (lô 10, chờ ≈ 18 giây) | Ô lớn: sự cố `l_returnflag` · `new_value` · chắc chắn `exact` · 72 dòng nghi lỗi. Bảng: 6 báo cáo đọc `l_returnflag` chuyển 🟩 `clean`, nhãn "Đã hoàn tác 72 dòng nghi lỗi…". 10 báo cáo còn lại vẫn ⬜ `full`, ví dụ `line_count`, `orders_total`. | "Bộ phát hiện thấy giá trị lạ 'X'. Cổng chỉ chặn đúng 6 báo cáo đọc cột đó; 10 báo cáo khác vẫn hiện số mới, không bị dừng oan." |
| 1:40–2:40 | `… --next` hai lần (lô 11, lô 12) | Biểu đồ `rev_total`: đường **Circuit breaker từng nhánh** (cam) nằm ngang ở 15 480,8 triệu từ lô 9, còn đường **Cổng** (xanh lá) vẫn đi lên theo từng lô. Ở lô 12: cổng 15 499,1 triệu, đáp án 15 490,9 triệu, circuit breaker 15 480,8 triệu. | "**Circuit breaker đứng yên, cổng vẫn cập nhật**: circuit breaker giữ số của lô 9, còn cổng tiếp tục đọc dữ liệu mới, chỉ hoàn tác các dòng lỗi." |
| 2:40–3:40 | `… serve-trino --run $R --until 19` (chạy nền, ≈ 2 phút) | Vừa nói vừa xem dashboard tự làm mới: lô 13–19 lần lượt xuất hiện. Đường cam vẫn phẳng, đường xanh vẫn đi. Ô lớn: số dòng nghi lỗi tăng tới 395 ở lô 14 (khi drift dừng) rồi giữ quanh mức đó; sự cố vẫn mở vì chưa sửa. | "Lỗi vẫn nằm trong dữ liệu cho tới khi nguồn sửa. Suốt thời gian đó cổng vẫn hiện số theo lô mới, có nhãn nói rõ đã hoàn tác bao nhiêu dòng." |
| 3:40–4:20 | `… --next` (lô 20 = F) | Ô lớn: "Không có sự cố đang mở". Bảng: 16 báo cáo về ⬜ `full`. Biểu đồ: điểm đỏ "Lô sửa F" ở lô 20; đường cam nhảy về khớp đáp án; bốn đường gặp nhau ở 15 509,5 triệu. | "Nguồn đã sửa, sự cố tự đóng, mọi báo cáo về số mới mà không ai phải bấm gì." |
| 4:20–5:00 | `… serve-trino --run $R --until 25` (≈ 30 giây) | Lô 25: mọi báo cáo ⬜ `full`, các đường trùng nhau. | "Trên benchmark 37 cấu hình × 20 seed, sai số trung bình của cổng là 0.0009 so với 0.0019 của circuit breaker (new_value), và số hiện ra không bao giờ cũ hơn lô hiện tại." |

## Điều cần nói thật khi có người hỏi

- **Ở cấu hình này, trên `rev_total` và `return_rate`, đường "Cổng" trùng hẳn đường "Không làm gì".** Hoàn tác sự kiện
  trả hàng đưa dòng về `'N'` (trạng thái trước khi trả). Hai báo cáo này đếm `'N'` và `'X'` như nhau (đều khác
  `'R'`), nên khung nhìn sạch cho cùng số với dữ liệu bẩn. Cả hai lệch đáp án khoảng 0,05% ở lô 12. Ở đây cổng hơn
  circuit breaker về độ mới, không phải về độ chính xác của hai báo cáo này. Khung nhìn sạch là "thiếu hoặc cũ" chứ
  không phải "đúng" (mục 11 của `BAO_CAO_BENCHMARK.md`).
- Ở lô 12 không có báo cáo `pass`. Ngưỡng τ của mọi báo cáo bằng 0, và với new_value mọi giả thuyết đều lệch `full`
  một chút, nên phép thử giả thuyết không thả được báo cáo nào. Ablation (mục 2e của báo cáo benchmark) cho thấy
  phép thử chỉ có tác dụng khi τ > 0.
- Muốn thấy rõ khung nhìn sạch sửa số trên `rev_total`, dùng `base_unit`: giá × 1000, đường "Không làm gì" vọt lên
  gấp 1000 lần (trục log), còn cổng bám sát đáp án. Chạy demo đó bằng `R=runs/base_unit/seed=0` rồi lặp lại các lệnh
  chuẩn bị với `--reset`. Lệnh này ghi đè dữ liệu demo trong namespace `cg`.
