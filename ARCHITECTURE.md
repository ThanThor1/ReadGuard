# Kiến trúc: bản đồ để đọc code

`SPEC.md` nói hệ thống **phải** làm gì. File này nói code **nằm ở đâu**: bốn folder, đọc gì trước, mỗi file trả lời
câu hỏi gì, điều gì luôn đúng, và mỗi thuật ngữ của SPEC mang tên gì trong code.

## Bốn folder

| Folder | Là gì | Môi trường |
|---|---|---|
| [`readguard/`](readguard/) | **Sản phẩm** ReadGuard: nhận dữ liệu từng lô, quyết định mỗi báo cáo hiển thị gì. Mang sang hệ thống khác dùng được | `readguard/pyproject.toml`: duckdb, sqlglot, pandas, pyarrow, numpy, pyyaml; `[trino]` thêm trino, pyiceberg |
| [`bench/`](bench/) | **Benchmark**: sinh dữ liệu giả lập có đáp án, chạy sản phẩm, so với các cách làm khác, chỉ số, biểu đồ, báo cáo. Kèm `configs/`, `reports/` (16 báo cáo), `runs*/`, `cache/`, `PILOT.md`, `BAO_CAO_BENCHMARK*.md` | `bench/pyproject.toml`: `cg` + matplotlib |
| [`demo/`](demo/) | **Demo** trên hạ tầng thật: Docker (`deploy/`: MinIO, Iceberg REST, Trino, Superset), nạp dữ liệu, dashboard, kịch bản trình bày (`docs/`), cú pháp hạ tầng đã kiểm (`NOTES.md`) | `demo/pyproject.toml`: `readguard[trino]` + `bench` |
| [`tests/`](tests/) | **Kiểm thử**, chia theo khối: `tests/readguard/`, `tests/bench/`, `tests/demo/` (cần hạ tầng), cộng `test_architecture.py` | `tests/pyproject.toml` (cấu hình pytest), `tests/requirements.txt` |

**Chiều phụ thuộc chỉ đi một hướng: `demo → bench → readguard`.** Sản phẩm không import benchmark hay demo và không biết chúng
tồn tại; benchmark không import demo. `tests/test_architecture.py` kiểm điều này.

## Đọc theo thứ tự này

1. [`readguard/overview.py`](readguard/overview.py): sản phẩm trong một trang. Lớp `ReadGuard` có hai bước, `ingest` (nhận một
   lô) và `decide` (mỗi báo cáo hiển thị gì); mỗi dòng có chú thích chỉ tới file chi tiết.
2. [`readguard/gate/decide.py`](readguard/gate/decide.py), hàm `decide_core`: lõi của đề tài, năm nấc quyết định.
3. [`readguard/state/views.py`](readguard/state/views.py): bảng các biến thể (cách nhìn dữ liệu) mà báo cáo chạy trên đó.
4. [`bench/overview.py`](bench/overview.py): benchmark đánh giá sản phẩm thế nào.
5. [`tests/bench/test_hanh_trinh.py`](tests/bench/test_hanh_trinh.py): vòng đời một sự cố, kể bằng test.
6. [`demo/docs/KICH_BAN_DEMO.md`](demo/docs/KICH_BAN_DEMO.md): kịch bản trình bày trên Trino + Superset.

Xem sản phẩm chạy mà không cần Docker: `python -m demo decide --batch 12` in quyết định của 16 báo cáo ở một lô.

## Một lô đi qua sản phẩm

```
nguồn CDC ghi nhật ký dirty_*_log                                    (benchmark giả lập; hệ thống thật: CDC)
readguard/overview.py  ReadGuard.ingest(B, events)
  readguard/detect/        bộ phát hiện đánh dấu sự kiện nghi lỗi, mở sự cố  → suspect_events
  readguard/state/incremental.py  áp lô lên trạng thái: cur, lastclean, replay
  readguard/detect/base.py  đóng sự cố khi dữ liệu đã sạch; lan rộng, phần dư
readguard/overview.py  ReadGuard.decide(B, state, reports)
  readguard/gate/lineage.py     báo cáo có đọc cột của sự cố không
  readguard/gate/hypotheses.py  các cách hiểu giá trị nghi lỗi → biến thể (readguard/state/views.py)
  readguard/gate/deviation.py   kết quả lệch nhau bao nhiêu
  readguard/gate/decide.py      full | pass | warn | clean | pin
```

Trên Trino + Iceberg, `readguard/engines/trino.py::TrinoGate.serve_batch` làm đúng các bước của `decide`, với dữ liệu nằm
trong Iceberg; kết quả ghi vào bảng `report_results`.

Thao tác của người vận hành (M12, SPEC §19), cùng một lớp cho cả hai đường:

```
python -m readguard incident accept|reopen   readguard/ops/actions.py::request   → incident_actions (dòng yêu cầu)
đầu lô B   readguard/ops/override.py::Overrides.begin   áp dụng yêu cầu đang chờ, hiệu lực từ B (dòng áp dụng)
sau phát hiện   Overrides.view       sự cố khớp chữ ký lỗi đã xác nhận → bỏ qua; giá trị lạ mới → sự cố dẫn xuất
sau decide_core Overrides.annotate   nhãn "kiểm tra SQL" trong K lô
trang /bao-cao/<mã>   readguard/ops/settings.py::request   → report_settings (chủ báo cáo đổi τ, cách xử lý; M19)
đầu lô B   Overrides.begin cũng áp dụng cài đặt đang chờ; Overrides.report(rep) → τ, owner_mode đang hiệu lực
python -m readguard serve   readguard/ops/service.py: vòng lặp TrinoGate.serve_batch trên mọi lô mới
```

## Benchmark quanh sản phẩm

```
bench/gen/      sinh thao tác của lô, áp lên hai luồng (sạch = đáp án, bẩn = có drift), ghi nhật ký như CDC
bench/sim.py    luồng sạch cập nhật song song; luồng bẩn đưa cho readguard.overview.ReadGuard.ingest
bench/run.py    mọi báo cáo trên truth, full; báo cáo ứng viên thêm khung nhìn sạch, giả thuyết → results.parquet
  ── hết phần chạy; phần dưới chỉ đọc log ──
bench/replay.py mỗi chiến lược × tổ hợp tham số: báo cáo hiện gì; cổng gọi readguard/gate/decide.py → metrics, trace
bench/metrics.py, plots.py, report.py   gộp seed, biểu đồ, BAO_CAO_BENCHMARK.md
```

## Demo quanh sản phẩm

```
demo/deploy/    docker compose: MinIO, Iceberg REST, Trino, Superset, (M18) Postgres nguồn, bộ nạp CDC, dịch vụ ReadGuard
demo/pipeline/  (M18) đủ đường ống: ứng dụng → Postgres → Debezium → Iceberg → ReadGuard → Superset
demo/load.py    sinh lại một lần chạy của benchmark, nạp vào Iceberg, mỗi lô một snapshot
demo/serve.py   chạy readguard.engines.trino.TrinoGate từng lô, thêm bảng cho dashboard và so với DuckDB
demo/deploy/superset/build_dashboard.py  dựng dashboard đọc report_results, report_compare
```

## Bản đồ code

Mỗi module có đúng một dòng ở đây; `tests/test_architecture.py` kiểm điều này.

**Sản phẩm (`readguard/`)**

| File | Trả lời câu hỏi |
|---|---|
| `readguard/overview.py` | Một lô đi qua sản phẩm theo thứ tự nào? |
| `readguard/config.py` | File cấu hình `readguard.yaml` khai báo gì? (bảng, khóa, cột giám sát, luật) |
| `readguard/schema.py` | Tên bảng, khóa, cột giám sát, kiểu cột lấy ở đâu? (từ cấu hình đang dùng) |
| `readguard/clock.py` | Mỗi pha của một lô tốn bao lâu? |
| `readguard/state/incremental.py` | Trạng thái lô 0 dựng thế nào? Áp một lô lên `cur`, `lastclean`, `replay` ra sao? |
| `readguard/state/views.py` | Có những biến thể nào, mỗi biến thể là view gì? Khung nhìn sạch theo phạm vi sự cố (M16)? |
| `readguard/state/reference.py` | Khung nhìn tính thẳng từ log (dùng trên Trino) ra sao? Luật `replay_event`? |
| `readguard/detect/base.py` | Sự cố là gì, đóng khi nào? Ghi sự kiện nghi lỗi, tính lan rộng và phần dư thế nào? |
| `readguard/detect/checks.py` | Luật kiểm tra của đội dữ liệu (khối `checks`): kết quả của luật → sự cố, độ chắc chắn (Q2, `CheckDetector`); hợp đồng lớp chạy luật (`CheckRunner`) và lớp chạy SQL thuần (`SqlRunner`, `detector: sql`) (SPEC §7.5) |
| `readguard/detect/gx.py` | Lớp chạy luật bằng Great Expectations (`GXRunner`, `UnexpectedRowsExpectation`); `GXDetector` = `CheckDetector(GXRunner())` (SPEC §7.5) |
| `readguard/gate/lineage.py` | Báo cáo đọc những (bảng, cột) nào? |
| `readguard/gate/hypotheses.py` | Mỗi kiểu drift có những cách hiểu (giả thuyết) nào? Mỗi cách hiểu nói bằng lời thế nào (`describe`, M17)? |
| `readguard/gate/deviation.py` | Hai kết quả báo cáo lệch nhau bao nhiêu? Khoảng [min, max]? |
| `readguard/gate/decide.py` | Báo cáo hiển thị gì ở lô B? (năm chế độ, nhãn) |
| `readguard/gate/policy.py` | Chế độ clean dùng khung nhìn sạch nào? (`clean_policy` theo kiểu lỗi, M14) |
| `readguard/gate/guarantee.py` | Khoảng [min, max] có bảo đảm bao trọn đáp án khi nghĩa của dòng lỗi hỗn hợp không? (M14) |
| `readguard/reports/registry.py` | Một báo cáo (hợp đồng báo cáo) khai báo những gì? |
| `readguard/reports/contract.py` | `python -m readguard contract check`: bộ hợp đồng báo cáo có lỗi gì? (M14) |
| `readguard/engines/duck.py` | Chạy SQL báo cáo trên một biến thể DuckDB |
| `readguard/engines/trino.py` | Cổng trên Trino + Iceberg (`TrinoGate`) |
| `readguard/engines/local_detect.py` | Bộ phát hiện chạy bên trong dịch vụ trên Trino (đầu vào chỉ là nhật ký CDC) |
| `readguard/ops/actions.py` | Thao tác của người vận hành lưu thế nào? Khi nào có hiệu lực? (`incident_actions`, file DuckDB) |
| `readguard/ops/iceberg.py` | `incident_actions`, `report_settings` trên Iceberg, ghi đồng thời từ nhiều tiến trình |
| `readguard/ops/signature.py` | "Xác nhận không phải lỗi" xác nhận cái gì? (chữ ký lỗi) |
| `readguard/ops/override.py` | Thao tác đổi quyết định của cổng ra sao? (lớp ghi đè, nhãn) |
| `readguard/ops/settings.py` | Chủ báo cáo đổi mức lệch τ và cách xử lý thế nào? (`report_settings`, xem trước, hiệu lực từ lô kế tiếp) |
| `readguard/ops/service.py` | Dịch vụ chạy liên tục `python -m readguard serve` |
| `readguard/cli.py`, `readguard/__main__.py` | Lệnh `python -m readguard …` nào gọi hàm nào? |
| `readguard/web/app.py` | Trang theo dõi: đường dẫn nào, nút bấm gọi gì? (FastAPI + Jinja, `readguard/web/templates/`) |
| `readguard/web/view.py` | Trang theo dõi hiện gì, lấy từ cột nào của bảng nào? |

**Benchmark (`bench/`)**

| File | Trả lời câu hỏi |
|---|---|
| `bench/overview.py` | Benchmark chạy theo thứ tự nào? (một lô, một lần chạy, replay, cả thí nghiệm) |
| `bench/cli.py`, `bench/__main__.py` | Lệnh `python -m bench …` nào gọi hàm nào? |
| `bench/config.py` | Một cấu hình thí nghiệm gồm những gì? Lô sửa F tính thế nào? |
| `bench/configs.py` | 40 cấu hình của thí nghiệm là gì? (37 cấu hình v2 + `unit__factor_2__detector_rules` + 2 cấu hình nghĩa hỗn hợp của M14); tập seed giữ lại |
| `bench/gen/initial.py` | Lô 0 nạp từ TPC-H thế nào? Cache lô 0 ở đâu? |
| `bench/gen/ops.py` | Mỗi lô có những thao tác nghiệp vụ nào? |
| `bench/gen/streams.py` | Một thao tác thành sự kiện CDC ở hai luồng ra sao? Đội nguồn sửa dữ liệu ở lô F thế nào? |
| `bench/gen/inject.py` | Drift biến đổi thao tác nào, thành giá trị gì? |
| `bench/oracle.py` | Bộ phát hiện dựa trên nhãn thật, cộng nhiễu precision/recall |
| `bench/sim.py` | Nguồn dữ liệu giả lập quanh sản phẩm; cache luồng |
| `bench/run.py` | Báo cáo nào chạy trên biến thể nào? Đầu ra parquet gồm gì? |
| `bench/replay.py` | Mỗi chiến lược hiện gì? Chỉ số tính thế nào? |
| `bench/metrics.py` | Gộp seed, KTC 95%, cần bao nhiêu seed? |
| `bench/plots.py` | Biểu đồ §13 |
| `bench/report.py` | Báo cáo benchmark Markdown (mẫu cố định) |
| `bench/report_m14.py` | Các mục M14 của báo cáo: gate_policy trên tập giữ lại, nghĩa hỗn hợp, wap_table, err_now, chỗ cổng thua |
| `bench/report_b4.py` | Mục 17 của báo cáo (B4): bảng quy công, thành phần nào cải thiện độ đo nào ở kiểu lỗi nào |
| `bench/thuc_nghiem/kich_ban.py` | Thực nghiệm 2026-11-18: rút S, W theo seed; các nhánh thí nghiệm; cửa sổ đánh giá |
| `bench/thuc_nghiem/chay.py` | Một (nhánh, seed): như run_one, thêm v_drop cho mọi báo cáo và số dòng thay đổi kể từ S |
| `bench/thuc_nghiem/do_luong.py` | Độ đo ε = 1%: dựng lại 4 cách xử lý + 2 bản bỏ thành phần, ghi mọi cặp (báo cáo, lô) |
| `bench/thuc_nghiem/bao_cao.py` | `python -m bench thuc_nghiem`: chạy, đo, sinh BAO_CAO_THUC_NGHIEM.md (bảng, hình, quy tắc kết luận) |
| `bench/thuc_nghiem/thoi_gian.py` | Thời gian phát hiện mỗi lô: luật so với GX, đo riêng (`--thoi-gian-phat-hien`) |

**Demo (`demo/`)**

| File | Trả lời câu hỏi |
|---|---|
| `demo/cli.py`, `demo/__main__.py` | Lệnh `python -m demo …` nào gọi hàm nào? |
| `demo/decide.py` | Sản phẩm quyết định gì ở một lô? (DuckDB, không cần Docker) |
| `demo/vi_du.py` | Số liệu ví dụ cửa hàng trên slide (`python -m demo vi-du`, M14) |
| `demo/tlc/data.py` | Dữ liệu NYC TLC lấy ở đâu, lấy mẫu và chia lô thế nào? (M15) |
| `demo/tlc/study.py` | Dữ liệu thật đi qua sản phẩm ra sao? So cổng với `cb_branch`, `wap_table` bằng chỉ số nào khi không có đáp án? (M15) |
| `demo/tlc/thuc_nghiem.py` | Thực nghiệm 2026-11-18, mục 6: bốn cách xử lý trên TLC, trước/sau xác nhận → cap_tlc.parquet (bench đọc file) |
| `demo/tlc/report.py` | Báo cáo nghiên cứu trường hợp `demo/tlc/BAO_CAO_TLC.md` (`python -m demo tlc`, M15) |
| `demo/load.py` | Dữ liệu giả lập vào Iceberg thế nào? |
| `demo/serve.py` | Chạy cổng trên Trino kèm bảng cho dashboard và so với DuckDB |
| `demo/pipeline/source.py` | Postgres nguồn (M18): bảng, publication, slot; sự kiện nhật ký → câu SQL |
| `demo/pipeline/app.py` | Ứng dụng nghiệp vụ (M18): thực hiện luồng có lỗi của bộ mô phỏng lên Postgres, mỗi lô một giao dịch |
| `demo/pipeline/cdc.py` | Bộ nạp CDC (M18): Debezium nhúng → journal → nhật ký Iceberg, mỗi lô một snapshot gắn tag |
| `demo/pipeline/compare.py` | Bảng `report_compare` cho dashboard của đường ống (M18); đợi một lô qua CDC và ReadGuard |
| `demo/pipeline/check.py` | Kiểm tra cầu nối (M18): nhật ký Debezium và quyết định của dịch vụ có trùng bộ mô phỏng, DuckDB không? |
| `demo/pipeline/dashboard.py` | Dashboard kinh doanh trên Superset như ngoài đời: chỉ số, xu hướng, cơ cấu, danh mục báo cáo kèm tình trạng (M18) |
| `demo/pipeline/ops.py` | Đặt lại đường ống và dựng dashboard từ trong container `app` (Docker Engine API qua socket) (M18) |
| `demo/pipeline/web.py` | Trang điều khiển demo đủ đường ống (M18): bấm ghi lô, xem từng chặng |
| `demo/check.py` | Mọi biến thể trên Trino có khớp DuckDB không? (T2) |
| `demo/deploy/superset/build_dashboard.py` | Dashboard Superset dựng qua REST API |
| `demo/deploy/superset/superset_config.py` | Cấu hình Superset trong container |
| `demo/docs/anh/chup_man_hinh.py` | Chụp ảnh dashboard của hai màn demo |

## Muốn đổi … thì mở …

| Muốn | Mở |
|---|---|
| Đổi luật chọn chế độ | `readguard/gate/decide.py`, hàm `decide_core` |
| Thêm bộ phát hiện | `readguard/detect/`, theo interface `Detector` trong `readguard/detect/base.py` |
| Đổi bảng hay cột | `readguard/schema.py` (mọi file khác lấy tên từ đây) |
| Thêm chiến lược để so sánh | `bench/replay.py`, bảng `STRATEGY_RULES` (thêm ở cuối để dòng cũ không đổi) |
| Đổi khung nhìn sạch theo kiểu lỗi | `clean_policy` trong `readguard.yaml`; hợp đồng báo cáo `clean_variant`; `readguard/gate/policy.py` |
| Thêm trường cho hợp đồng báo cáo | `readguard/reports/registry.py` (`Report`, `from_dict`), `readguard/reports/contract.py` (`FIELDS`, kiểm kiểu) |
| Thêm hoặc đổi chỉ số | `bench/replay.py`, hàm `_metrics` |
| Đổi cách sinh dữ liệu | `bench/gen/ops.py`, hàm `generate_ops` |
| Thêm kiểu drift | `bench/gen/inject.py`, `readguard/detect/`, `readguard/gate/hypotheses.py`, `readguard/detect/base.py::violations` |
| Thêm báo cáo | `bench/reports/*.yaml` |
| Đổi dashboard | `demo/deploy/superset/build_dashboard.py` |

## Điều luôn đúng

- **Sản phẩm không biết đáp án.** `readguard/` chỉ đọc luồng bẩn (`dirty_*`), là dữ liệu thật mà nó thấy. Luồng sạch, nhãn
  thật (`truth_events`) và biến thể `truth` chỉ có trong `bench/`; bộ phát hiện oracle đọc nhãn thật nên nằm ở
  `bench/oracle.py`, không ở `readguard/detect/`.
- **Tất định.** Mọi lựa chọn ngẫu nhiên đi qua `numpy.random.Generator` có seed tường minh, không dùng `random`
  (test kiểm). Mỗi nguồn ngẫu nhiên có một độ lệch seed riêng:

  | Nguồn | Seed | Hằng |
  |---|---|---|
  | Thao tác nghiệp vụ | `seed` | (trong `bench/gen/streams.py`) |
  | Chèn drift | `seed + 1` | `bench/gen/streams.py::INJECT_SEED_OFFSET` |
  | Nhiễu của oracle | `seed + 7919` | `bench/oracle.py::NOISE_SEED_OFFSET` |
  | Sự cố giả / bỏ sót mức lô | `seed + 104729` | `bench/replay.py::SEED_OFFSET_FPFN` |

- **Báo cáo chạy SQL không sửa đổi**; chỉ đổi `search_path` sang schema của biến thể. Mọi biến thể có đúng cột và
  thứ tự cột như bảng TPC-H gốc.
- **Một cổng, ba nơi dùng.** DuckDB (`ReadGuard.decide`), replay của benchmark và Trino (`TrinoGate`) đều gọi
  cùng hàm `decide_core`.
- **Replay không chạy lại hệ thống.** Mọi kết quả cần thiết đã nằm trong `results.parquet`.
- **Cache luồng tự hết hạn khi mã đổi.** Khóa cache gồm băm của `readguard/schema.py`, `readguard/state/views.py`,
  `bench/config.py`, `bench/gen/`, `bench/reports/*.yaml` (`bench/sim.py::_KEY_SOURCES`).
- **File tổng quan đứng trên cùng.** Trong `readguard/` và `bench/`, file chi tiết không import ngược `overview.py` của
  chính nó (test kiểm).

## Thuật ngữ trong SPEC và tên trong code

| SPEC (tiếng Việt) | Trong code |
|---|---|
| lô | `batch`, `B`, `b`, cột `_batch_id` |
| luồng sạch, luồng bẩn | `stream = "clean"` (chỉ benchmark), `"dirty"` (dữ liệu sản phẩm thấy) |
| sự kiện nghi lỗi | `suspects`, bảng `suspect_events`, cờ `_sus_<cột>` |
| nhãn thật | bảng `truth_events` (chỉ benchmark) |
| sự cố | `Incident`; `incident_id = "<cột>@<lô mở>"` |
| mức chắc chắn | `certainty`: `exact`, `high`, `low`, `approx` |
| trạng thái sự cố ở một lô | `IncidentStats`: `widespread`, `n_suspect_cur`, `residual*` |
| lỗi lan rộng | `widespread` |
| phần dư | `residual` (trên `v_revert`), `residual_drop`, `residual_event` |
| biến thể | `variant`: `full`, `revert`, `drop`, `revert_event`, `hyp:<cột>:<tên>`; `truth` (chỉ benchmark) |
| khung nhìn sạch | `CLEAN_VARIANTS` = `revert`, `drop`, `revert_event` |
| hoàn tác theo cột | `revert`, V_revert, bảng `dirty_lastclean_lineitem` |
| hoàn tác theo sự kiện | `revert_event`, V_revert_event, bảng `dirty_replay_lineitem` |
| giả thuyết | `Hypothesis` |
| báo cáo ứng viên | `candidates`; sự cố mà báo cáo đọc cột: `hit` |
| độ lệch | `deviation`, `max_dev` |
| ngưỡng | `tau` (replay), `threshold` (của báo cáo) |
| hợp đồng báo cáo | file YAML của báo cáo, `Report` |
| khoảng độ nhạy, bảo đảm bao trọn | `range_min`/`range_max`, `range_guaranteed` |
| phép thử độ nhạy | nhánh `pass` của `decide_core` (giả thuyết, `hyp:`) |
| chế độ | `mode`: `full`, `pass`, `clean`, `pin`, `warn`; `hold` là circuit breaker giữ lần trước |
| lô dữ liệu đang hiện | `read_batch` |
| chiến lược | `strategy` |
| tổ hợp tham số replay | `combo = (tau, refresh_every, batch_fp, batch_fn, hyp_set, max_hold)` |
| lô sửa F | `cfg.fix_batch`; với sản phẩm: `detector.fix_batch`, lô từ đó được kiểm lại toàn bộ |
| cửa sổ đánh giá | `eval_window` |

## Đầu ra

Benchmark (thực nghiệm thử nghiệm lưu ở `archive/2026-11-18_pilot/` từ 2026-11-18): `bench/runs/<cấu hình>/seed=<s>/` gồm `results.parquet`, `incidents.parquet`, `marking.parquet`,
`timing.parquet`, `storage.json`, `config.yaml` (do `python -m bench run`); `metrics.parquet`, `trace.parquet` (do
`python -m bench replay`). `bench/runs/<cấu hình>/metrics.csv` (mọi seed), `metrics_summary.csv` (gộp).

Demo: bảng Iceberg `report_results` (sản phẩm), `report_compare`, `report_variants` (demo); sổ sách và nhật ký ở
`bench/runs/<cấu hình>/seed=<s>/m7/<namespace>/`.
