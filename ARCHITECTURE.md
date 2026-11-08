# Kiến trúc: bản đồ để đọc code

`SPEC.md` nói hệ thống **phải** làm gì. File này nói code **nằm ở đâu**: đọc gì trước, mỗi file trả lời câu hỏi gì,
điều gì luôn đúng, và mỗi thuật ngữ của SPEC mang tên gì trong code.

## Đọc theo thứ tự này

1. [`cg/overview.py`](cg/overview.py): cả hệ thống trong một trang. Mỗi dòng là một bước, chú thích bên phải chỉ tới
   file chi tiết.
2. [`tests/test_hanh_trinh.py`](tests/test_hanh_trinh.py): một sự cố từ lúc drift bắt đầu tới lúc đội nguồn sửa xong,
   kể bằng test.
3. [`cg/gate/decide.py`](cg/gate/decide.py), hàm `decide_core`: lõi của đề tài, năm nấc quyết định.
4. [`cg/state/views.py`](cg/state/views.py): bảng các biến thể mà báo cáo có thể chạy trên đó.
5. Các file chi tiết khác, theo bản đồ bên dưới.

Muốn xem hệ thống chạy mà không cần cả thí nghiệm: `python -m cg demo --batch 12`, lệnh này in quyết định của 16 báo
cáo ở một lô.

## Một lô đi qua hệ thống

```
gen/ops.py            thao tác nghiệp vụ của lô (xóa, chèn, trả hàng, đổi giá, chốt đơn), sinh từ luồng sạch
gen/streams.py        áp thao tác lên hai luồng; gen/inject.py chèn drift vào luồng bẩn   → *_log, truth_events
detect/oracle.py      đánh dấu sự kiện nghi lỗi, mở sự cố (hoặc detect/rules.py)          → suspect_events
state/incremental.py  áp lô lên trạng thái tăng dần: cur, lastclean, replay
detect/base.py        đóng sự cố khi dữ liệu đã sạch; bench/sim.py tính lan rộng, phần dư
bench/run.py          mọi báo cáo trên truth, full; báo cáo ứng viên thêm khung nhìn sạch, giả thuyết → results.parquet
  ── hết phần chạy; phần dưới đọc log, không chạy lại ──
bench/replay.py       mỗi chiến lược × tổ hợp tham số: báo cáo hiện gì; cổng gọi gate/decide.py → metrics, trace
bench/metrics.py      gộp các seed: trung bình + KTC 95%                                    → metrics_summary.csv
```

Trên Trino (M7), `engines/trino.py` làm lại đúng các bước này với dữ liệu trong Iceberg, và gọi cổng trực tiếp
mỗi lô thay vì qua replay.

## Bản đồ code

Mỗi module của `cg/` có đúng một dòng ở đây; `tests/test_architecture.py` kiểm điều này.

| File | Trả lời câu hỏi |
|---|---|
| `cg/overview.py` | Hệ thống chạy theo thứ tự nào? (một lô, một lần chạy, replay, cả thí nghiệm) |
| `cg/cli.py`, `cg/__main__.py` | Lệnh `python -m cg …` nào gọi hàm nào? |
| `cg/config.py` | Một cấu hình thí nghiệm gồm những gì? Lô sửa F tính thế nào? |
| `cg/schema.py` | Tên bảng, khóa, cột giám sát, kiểu cột là gì? |
| `cg/gen/initial.py` | Lô 0 nạp từ TPC-H thế nào? Cache lô 0 ở đâu? |
| `cg/gen/ops.py` | Mỗi lô có những thao tác nghiệp vụ nào? |
| `cg/gen/streams.py` | Một thao tác thành sự kiện CDC ở hai luồng ra sao? Đội nguồn sửa dữ liệu ở lô F thế nào? |
| `cg/gen/inject.py` | Drift biến đổi thao tác nào, thành giá trị gì? |
| `cg/state/incremental.py` | Áp một lô lên `cur`, `lastclean`, `replay` thế nào? |
| `cg/state/reference.py` | Khung nhìn tính lại từ toàn bộ log (cho test và Trino) ra sao? Luật `replay_event`? |
| `cg/state/views.py` | Có những biến thể nào, mỗi biến thể là view gì? |
| `cg/detect/base.py` | Sự cố là gì, đóng khi nào? Phần dư, lỗi lan rộng tính thế nào? |
| `cg/detect/oracle.py` | Bộ phát hiện dựa trên nhãn thật, cộng nhiễu precision/recall |
| `cg/detect/rules.py` | Bộ phát hiện bằng luật thống kê |
| `cg/gate/lineage.py` | Báo cáo đọc những (bảng, cột) nào? |
| `cg/gate/hypotheses.py` | Mỗi kiểu drift có những cách hiểu (giả thuyết) nào? |
| `cg/gate/deviation.py` | Hai kết quả báo cáo lệch nhau bao nhiêu? Khoảng [min, max]? |
| `cg/gate/decide.py` | Báo cáo hiển thị gì ở lô B? (năm chế độ) |
| `cg/reports/registry.py` | Một báo cáo khai báo những gì? |
| `cg/bench/sim.py` | Thế giới của một lần chạy: kết nối, bộ sinh, bộ phát hiện, cache luồng |
| `cg/bench/run.py` | Báo cáo nào chạy trên biến thể nào? Đầu ra parquet gồm gì? |
| `cg/bench/replay.py` | Mỗi chiến lược hiện gì? Chỉ số tính thế nào? |
| `cg/bench/metrics.py` | Gộp seed, KTC 95%, cần bao nhiêu seed? |
| `cg/bench/configs.py` | 37 cấu hình của thí nghiệm là gì? |
| `cg/bench/plots.py` | Biểu đồ §13 |
| `cg/bench/report.py` | Báo cáo benchmark Markdown (mẫu cố định) |
| `cg/bench/demo.py` | In quyết định của 16 báo cáo ở một lô (`cg demo`) |
| `cg/engines/duck.py` | Chạy SQL báo cáo trên một biến thể DuckDB |
| `cg/engines/trino.py` | M7: nạp vào Iceberg, chạy cùng logic trên Trino, so với DuckDB |

## Muốn đổi … thì mở …

| Muốn | Mở |
|---|---|
| Đổi luật chọn chế độ | `gate/decide.py`, hàm `decide_core` |
| Thêm chiến lược để so sánh | `bench/replay.py`, bảng `STRATEGY_RULES` |
| Thêm hoặc đổi chỉ số | `bench/replay.py`, hàm `_metrics` |
| Đổi cách sinh dữ liệu | `gen/ops.py`, hàm `generate_ops` |
| Thêm kiểu drift | `gen/inject.py`, `detect/`, `gate/hypotheses.py`, `detect/base.py::violations` |
| Thêm báo cáo | `reports/*.yaml` |
| Đổi bảng hay cột | `schema.py` (mọi file khác lấy tên từ đây) |
| Hiểu một dòng nhật ký Trino | `engines/trino.py`, hàm `_serve_batch` |

## Điều luôn đúng

- **Tất định.** Mọi lựa chọn ngẫu nhiên đi qua `numpy.random.Generator` có seed tường minh, không dùng `random`
  (test kiểm). Mỗi nguồn ngẫu nhiên có một độ lệch seed riêng, để đổi một phần không làm đổi phần khác:

  | Nguồn | Seed | Hằng |
  |---|---|---|
  | Thao tác nghiệp vụ | `seed` | (trong `gen/streams.py`) |
  | Chèn drift | `seed + 1` | `gen/streams.py::INJECT_SEED_OFFSET` |
  | Nhiễu của oracle | `seed + 7919` | `detect/oracle.py::NOISE_SEED_OFFSET` |
  | Sự cố giả / bỏ sót mức lô | `seed + 104729` | `bench/replay.py::SEED_OFFSET_FPFN` |

- **Hai luồng chung một chuỗi `_lsn`** và chỉ khác nhau ở giá trị cột. Thao tác sinh từ luồng sạch nên không phụ
  thuộc drift; bản sửa của đội nguồn ở lô F không dùng Generator nào.
- **Báo cáo chạy SQL không sửa đổi**; chỉ đổi `search_path` sang schema của biến thể. Mọi biến thể có đúng cột và
  thứ tự cột như bảng TPC-H gốc.
- **Replay không chạy lại hệ thống.** Mọi kết quả cần thiết đã nằm trong `results.parquet`; cổng trong replay và trên
  Trino là cùng một hàm `decide_core`.
- **Cache luồng tự hết hạn khi mã đổi.** Khóa cache gồm băm của mã sinh luồng (`bench/sim.py::_KEY_SOURCES`), nên sửa
  `schema.py`, `config.py`, `gen/`, `state/views.py` hay `reports/*.yaml` thì lần chạy sau sinh lại.
- **`overview.py` đứng trên cùng.** Chỉ các lệnh đầu vào (`cli.py`, `bench/demo.py`, `engines/trino.py`) được import
  nó; các file chi tiết không gọi ngược lên (test kiểm).

## Thuật ngữ trong SPEC và tên trong code

| SPEC (tiếng Việt) | Trong code |
|---|---|
| lô | `batch`, `B`, `b`, cột `_batch_id` |
| luồng sạch, luồng bẩn | `stream = "clean"`, `"dirty"`; bảng `clean_*`, `dirty_*` |
| sự kiện nghi lỗi | `suspects`, bảng `suspect_events`, cờ `_sus_<cột>` |
| nhãn thật | bảng `truth_events` |
| sự cố | `Incident`; `incident_id = "<cột>@<lô mở>"` |
| mức chắc chắn | `certainty`: `exact`, `high`, `low`, `approx` |
| trạng thái sự cố ở một lô | `IncidentStats`: `widespread`, `n_suspect_cur`, `residual*` |
| lỗi lan rộng | `widespread` |
| phần dư | `residual` (trên `v_revert`), `residual_drop`, `residual_event` |
| biến thể | `variant`: `truth`, `full`, `revert`, `drop`, `revert_event`, `hyp:<cột>:<tên>` |
| khung nhìn sạch | `CLEAN_VARIANTS` = `revert`, `drop`, `revert_event` |
| hoàn tác theo cột | `revert`, V_revert, bảng `dirty_lastclean_lineitem` |
| hoàn tác theo sự kiện | `revert_event`, V_revert_event, bảng `dirty_replay_lineitem` |
| giả thuyết | `Hypothesis` |
| báo cáo ứng viên | `candidates`; sự cố mà báo cáo đọc cột: `hit` |
| độ lệch | `deviation`, `max_dev` |
| ngưỡng | `tau` (replay), `threshold` (của báo cáo) |
| chế độ | `mode`: `full`, `pass`, `clean`, `pin`, `warn`; `hold` là circuit breaker giữ lần trước |
| lô dữ liệu đang hiện | `read_batch` |
| chiến lược | `strategy` |
| tổ hợp tham số replay | `combo = (tau, refresh_every, batch_fp, batch_fn, hyp_set, max_hold)` |
| lô sửa F | `cfg.fix_batch` |
| cửa sổ đánh giá | `eval_window` |

## Đầu ra

`runs/<cấu hình>/seed=<s>/`: `results.parquet`, `incidents.parquet`, `marking.parquet`, `timing.parquet`,
`storage.json`, `config.yaml` (do `cg run`); `metrics.parquet`, `trace.parquet` (do `cg replay`).
`runs/<cấu hình>/metrics.csv` (mọi seed) và `metrics_summary.csv` (gộp, do `cg metrics`).
