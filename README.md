# ReadGuard: cách ly theo từng báo cáo ở tầng đọc

Đặc tả: [`SPEC.md`](SPEC.md) (v2). Quyết định khi đặc tả chưa rõ: [`DECISIONS.md`](DECISIONS.md). Bản đồ code:
[`ARCHITECTURE.md`](ARCHITECTURE.md).

Repo có bốn folder, mỗi folder một môi trường riêng (`pyproject.toml`). Chiều phụ thuộc: `demo → bench → readguard`.

| Folder | Là gì | Đọc trước |
|---|---|---|
| [`readguard/`](readguard/) | Sản phẩm: sau mỗi lô dữ liệu, quyết định mỗi báo cáo hiển thị gì | [`readguard/overview.py`](readguard/overview.py) |
| [`bench/`](bench/) | Benchmark: dữ liệu giả lập có đáp án, so sản phẩm với các cách làm khác | [`bench/overview.py`](bench/overview.py) |
| [`demo/`](demo/) | Demo trên Iceberg + Trino + Superset (Docker) | [`demo/docs/KICH_BAN_DEMO.md`](demo/docs/KICH_BAN_DEMO.md) |
| [`tests/`](tests/) | Kiểm thử, chia `tests/readguard`, `tests/bench`, `tests/demo` | [`tests/bench/test_hanh_trinh.py`](tests/bench/test_hanh_trinh.py) |

## Cài đặt và kiểm thử

```bash
uv venv --python 3.11 .venv-cg
uv pip install --python .venv-cg/bin/python -e "./readguard[trino]" -e ./bench -e ./demo -r tests/requirements.txt
.venv-cg/bin/python -m pytest tests                                   # không cần Docker
.venv-cg/bin/ruff check readguard bench demo tests && .venv-cg/bin/ruff format readguard bench demo tests
```

Chỉ dùng sản phẩm: `uv pip install -e ./readguard` (thêm `[trino]` để chạy trên Trino + Iceberg, `[web]` cho trang theo dõi).
Hướng dẫn dùng nhanh, bảng biến môi trường và giới hạn của sản phẩm: [`readguard/README.md`](readguard/README.md) (M16).

## Dùng ReadGuard cho dữ liệu của bạn (SPEC §20)

`readguard/` không viết sẵn bảng hay cột nào. Một nơi triển khai cần ba thứ:

1. **`readguard.yaml`**: bảng nguồn (khóa, cột, kiểu), bảng tĩnh, bảng giám sát và kiểu lỗi của từng cột giám sát
   (`new_value`, `unit`, `null_spike`), luật phát hiện viết bằng SQL (khối `checks`), bộ phát hiện (`sql` chạy luật
   thẳng trên DuckDB, `gx` chạy bằng Great Expectations, cần `pip install './readguard[gx]'`, hoặc `external`; SPEC §7.5).
   Mã của ReadGuard không có luật phát hiện nào. Mẫu đầy đủ: `readguard/config.py`; ví dụ
   [`bench/readguard.yaml`](bench/readguard.yaml) (TPC-H) và
   [`tests/readguard/shop/readguard.yaml`](tests/readguard/shop/readguard.yaml) (cửa hàng).
2. **Hợp đồng báo cáo**: mỗi báo cáo một file YAML (`id`, `kind`, `sql`, `threshold`, `owner`, `description`,
   `clean_variant`, `max_range_rel`, …; bảng trường ở SPEC §21.1), SQL đọc bảng không ghi schema. Kiểm trước khi triển
   khai: `python -m readguard contract check --config readguard.yaml --reports 'reports/*.yaml'` (lỗi in tiếng Việt, mã
   thoát 1 khi có lỗi). Khối tùy chọn `clean_policy` trong `readguard.yaml` chọn khung nhìn sạch theo kiểu lỗi
   (ví dụ `new_value: drop`, SPEC §21.2).
3. **Nhật ký CDC trên Iceberg**: mỗi bảng nguồn một bảng `dirty_<bảng>_log` (cột của bảng + `_batch_id`, `_lsn`,
   `_op`), mỗi lô gắn tag `b<B>` sau khi ghi xong; bảng tĩnh ghi một lần. Đủ chi tiết ở SPEC §20.3.

Rồi chạy dịch vụ (kèm trang theo dõi):

```bash
export CG_NAMESPACE=<namespace Iceberg>   # và CG_TRINO_HOST, CG_ICEBERG_REST, CG_S3_ENDPOINT, … (readguard/engines/trino.py)
python -m readguard serve --config readguard.yaml --reports 'reports/*.yaml' --web-port 8090
```

Hoặc dùng image `demo/deploy/readguard/Dockerfile`, mount đè `/app/readguard.yaml` và `/app/reports/`.
Trong một chương trình Python (DuckDB, không cần Trino): xem ví dụ ở [`tests/readguard/test_shop.py`](tests/readguard/test_shop.py)
(`readguard.schema.use(readguard.config.load(...))`, `init_state`, `ReadGuard(con, SqlDetector())`, `ingest`, `decide`).

### Nhãn trên báo cáo (M17, SPEC §21.9)

Báo cáo một số (scalar một cột số) ở chế độ `pass` hay `clean` có nhãn nói rõ con số ứng với cách hiểu nào, ví dụ:

> Số theo dữ liệu trước sự cố: đã hoàn tác 319 dòng nghi lỗi ở price. Theo từng cách hiểu: nếu các dòng nghi lỗi bị
> ghi dư 1.000 lần: 15.146.692 · nếu các dòng nghi lỗi là đúng: 210.734.908.

Báo cáo nhiều ô (`grouped`, `topk`, scalar nhiều cột) giữ nhãn khoảng `[min; max]` của M14. Chỉ chữ của nhãn đổi:
chế độ, khoảng `range_min`/`range_max` và mọi đầu ra benchmark như trước.

## Benchmark (`bench/`)

**Thực nghiệm của khóa luận (2026-11-18):** 3 thí nghiệm và 1 ví dụ dữ liệu thật theo
[`KE_HOACH_THUC_NGHIEM.md`](KE_HOACH_THUC_NGHIEM.md) (đã khóa). Một lệnh tái lập toàn bộ (khoảng 40 phút với 2 tiến trình):

```bash
.venv-cg/bin/python -m bench thuc_nghiem --jobs 2     # chạy, đo, TLC, sinh bench/BAO_CAO_THUC_NGHIEM.md
.venv-cg/bin/python -m bench thuc_nghiem --chi-bao-cao  # chỉ sinh lại báo cáo từ số đã đo
```

Kết quả: [`bench/BAO_CAO_THUC_NGHIEM.md`](bench/BAO_CAO_THUC_NGHIEM.md), hình ở `bench/hinh_thuc_nghiem/`, số thô ở
`bench/runs/thuc_nghiem/` (`cap.parquet`: mọi cặp báo cáo × lô; `chi_so_seed.parquet`). Nhãn báo cáo:
`bench/nhan_bao_cao.yaml`. Phần TLC cần mẫu `demo/tlc/cache/yellow_1_20.parquet` (`python -m demo tlc-fetch`).

> **2026-11-18:** thực nghiệm thử nghiệm (40 cấu hình × 20 seed, B1, B4) cùng cấu hình, kết quả thô, báo cáo và nhật
> ký đã chuyển sang [`archive/2026-11-18_pilot/`](archive/2026-11-18_pilot/) để thay bằng thiết kế thực nghiệm mới ([`KE_HOACH_THUC_NGHIEM.md`](KE_HOACH_THUC_NGHIEM.md)).
> Các lệnh dưới vẫn chạy được; muốn sinh lại báo cáo cũ: `python -m bench report --runs archive/2026-11-18_pilot/runs --out archive/2026-11-18_pilot/BAO_CAO_BENCHMARK.md`.

Đường dẫn mặc định (`bench/configs`, `bench/runs`, `bench/cache`, `bench/BAO_CAO_BENCHMARK.md`) tính từ folder
`bench/`, nên chạy từ đâu cũng được.

```bash
PY=.venv-cg/bin/python
$PY -m bench gen-configs                                     # 40 cấu hình vào bench/configs/ (2 của M14: nghĩa hỗn hợp)
$PY -m bench run --config configs/base_new_value.yaml --seed 0 [--sf 0.01]   # 1 cấu hình × 1 seed → bench/runs/
$PY -m bench run-all --jobs 4 --seeds 5                      # N seed đầu của mọi cấu hình, rồi replay + metrics
$PY -m bench seeds-needed                                    # KTC 95% hiện tại và số seed n* cần thêm
$PY -m bench run-holdout --jobs 4                            # M14: tập seed giữ lại 20–39 → bench/runs_holdout/
$PY -m bench replay --config-id base_new_value               # dựng lại 12 chiến lược → metrics.csv (--force: replay lại)
$PY -m bench metrics --config-id base_new_value              # trung bình + KTC 95% → metrics_summary.csv
$PY -m bench plot                                            # bench/runs/figures/*.png, *.pdf
$PY -m bench report                                          # bench/BAO_CAO_BENCHMARK.md (mẫu cố định)
$PY -m bench gen --config configs/base_new_value.yaml --seed 0 [--sf 0.01]   # chỉ sinh log hai luồng
```

Kết quả: [`archive/2026-11-18_pilot/BAO_CAO_BENCHMARK.md`](archive/2026-11-18_pilot/BAO_CAO_BENCHMARK.md) (v2), nhật ký các bậc chạy
[`archive/2026-11-18_pilot/PILOT.md`](archive/2026-11-18_pilot/PILOT.md); kết quả v1 ở [`archive/2026-11-18_pilot/BAO_CAO_BENCHMARK_v1.md`](archive/2026-11-18_pilot/BAO_CAO_BENCHMARK_v1.md) và
`bench/runs_v1/`. Benchmark chạy theo 4 bậc có cổng kiểm tra (smoke → pilot → 5 seed → n* seed, SPEC §12.1).
`bench/cache/` giữ lô 0 của `dbgen` và log hai luồng để dùng lại giữa các cấu hình chỉ khác bộ phát hiện (SPEC
§10.4); xóa được bất cứ lúc nào. Lần đo hiện tại: 40 cấu hình × 20 seed (SF 0.1), cộng 6 cấu hình × seed 20–39 của tập
giữ lại (M14), sinh lại từ cây sạch ở B1. Mục 17 (B4, SPEC §24.2) là bảng quy công: thành phần nào của cổng cải thiện
độ đo nào, ở kiểu lỗi nào. Báo cáo mở đầu bằng mục "Kết quả chính" (KTC 95% theo cặp seed); mục 2d đối đầu từng cặp hoàn tác theo
sự kiện với loại dòng và với hoàn tác theo cột; mục 2e là ablation 2×2 (phép thử độ nhạy × khung nhìn sạch); mục 4b
và `bench/runs/figures/pareto_tau.png` là đường Pareto theo tau. M14 (SPEC §21) thêm: mục 12 `gate_policy` (khung
nhìn sạch theo kiểu lỗi) trên tập seed giữ lại, mục 13 khoảng độ nhạy và thí nghiệm nghĩa hỗn hợp, mục 14 đối chứng
Write-Audit-Publish `wap_table`, mục 15 chỉ số kết hợp độ cũ và sai số, mục 16 chỗ cổng thua. Giới hạn: mỗi sự cố
được xét riêng, không tổ hợp chéo giả thuyết giữa nhiều sự cố (§17); khoảng [min, max] là khoảng độ nhạy, chỉ bao trọn
đáp án khi nghĩa của dòng lỗi hỗn hợp ở báo cáo được phân loại "bảo đảm" (§21.4).

## Demo (`demo/`)

Xem sản phẩm quyết định gì ở một lô, không cần Docker:

```bash
.venv-cg/bin/python -m demo decide --batch 12                 # 16 báo cáo ở lô 12 của base_new_value (SF 0.01)
.venv-cg/bin/python -m demo vi-du [--out vi_du.md]            # bảng số liệu ví dụ cửa hàng cho slide (M14)
```

`demo vi-du` dựng cửa hàng 3.000 đơn, cho dữ liệu đi qua sản phẩm thật (`ReadGuard` + `SqlDetector`) và in bảng
Markdown cho hai ví dụ (60 đơn trả hàng ghi `PENDING_REFUND`; 2% đơn sửa giá bị ghi theo đồng thay vì nghìn đồng) ×
năm báo cáo: đáp án, chỉ cảnh báo, `cb_branch`, `gate_revert_event`, `gate_policy`, chế độ và nhãn. Mọi số trên slide
lấy từ bảng này; ảnh chụp `tests/demo/snapshots/vi_du.md` giữ bảng không đổi (test `tests/demo/test_vi_du.py`).

Nghiên cứu trường hợp trên dữ liệu thật (M15, SPEC §22), không cần Docker:

```bash
.venv-cg/bin/python -m demo tlc-fetch                         # tải 9 tháng Yellow Taxi (~520 MB), dựng mẫu 1/20
.venv-cg/bin/python -m demo tlc                               # demo/tlc/BAO_CAO_TLC.md
```

35 tuần chuyến đi thật của NYC TLC đi qua sản phẩm với `SqlDetector` (luật SQL ở `demo/tlc/readguard.yaml`), không chèn lỗi, không có đáp án. Bộ phát hiện
tự mở sự cố khi mã hãng 6 và 7 xuất hiện và khi ô trống `RatecodeID` tăng vọt; báo cáo so cổng với `cb_branch` và
`wap_table` bằng số cặp hiện số cũ và độ cũ, kèm kịch bản người vận hành xác nhận. Kết quả:
[`demo/tlc/BAO_CAO_TLC.md`](demo/tlc/BAO_CAO_TLC.md). Test `tests/demo/test_tlc.py` chạy trên mẫu nhỏ 1/400 đi kèm repo.

Trên hạ tầng thật (SPEC §14): cần Docker, khoảng 6 GB RAM trống, và các lần chạy DuckDB
`archive/2026-11-18_pilot/runs/base_unit/seed=0`, `archive/2026-11-18_pilot/runs/base_new_value/seed=0` (`bench run` rồi `bench replay`), vì bước nạp sinh
lại chính lần chạy đó và so kết quả với nó.

```bash
demo/deploy/khoi_dong.sh                            # MinIO, REST catalog, Trino, Superset; đợi mọi container healthy
PY=.venv-cg/bin/python
CG_M7_NS=cg_unit $PY -m demo load-trino --run archive/2026-11-18_pilot/runs/base_unit/seed=0 --reset   # sinh lại lần chạy, nạp 30 lô
CG_M7_NS=cg      $PY -m demo load-trino --run archive/2026-11-18_pilot/runs/base_new_value/seed=0 --reset
CG_M7_NS=cg_unit $PY -m demo serve-trino --run archive/2026-11-18_pilot/runs/base_unit/seed=0 --reset --production   # T2, T3, T4
CG_M7_NS=cg_unit $PY -m demo check-trino --run archive/2026-11-18_pilot/runs/base_unit/seed=0     # T2: mọi biến thể ở lô 5, 12, 15, 20, 30
$PY demo/docs/anh/chup_man_hinh.py                  # chạy hai màn demo, dựng dashboard, chụp demo/docs/anh/*.png
$PY -m pytest tests -m integration                  # T2, T3 ở 5 lô đầu (namespace cg_test)
```

Kịch bản trình bày 5 phút, hai màn: [`demo/docs/KICH_BAN_DEMO.md`](demo/docs/KICH_BAN_DEMO.md). Kết quả T1–T5, chi phí
ở chế độ production và RAM: `archive/2026-11-18_pilot/PILOT.md` (mục "M7"). Cú pháp hạ tầng đã kiểm: [`demo/NOTES.md`](demo/NOTES.md).
Dừng hạ tầng: `cd demo/deploy && docker compose stop` (giữ dữ liệu) hoặc `down -v` (xóa dữ liệu).

## Demo đủ đường ống (M18): Postgres → Debezium → Iceberg → ReadGuard → Superset

Mọi thành phần chạy trong `demo/deploy/docker-compose.yml`: `app` (ứng dụng bán hàng + trang điều khiển) ghi vào
`source-db` (**Postgres 16.14**), mỗi lô một giao dịch; `cdc` (**Debezium 3.6.3** nhúng) đọc WAL và ghi thêm vào nhật ký
**Iceberg** (MinIO + REST catalog); `readguard` (dịch vụ; bộ phát hiện mặc định của demo là Great Expectations, `CG_SVC_DETECTOR=rules` để dùng bộ luật tự viết) quyết định từng báo cáo trên
**Trino 480**; `superset` (**6.0.0**) hiện kết quả. Lỗi được chèn ngay ở nguồn: luồng là luồng có lỗi của bộ mô phỏng
benchmark (cùng cấu hình, seed).

```bash
demo/deploy/khoi_dong.sh        # một lệnh: build (lần đầu cần mạng) và bật mọi container, đợi healthy
```

Rồi mở **http://localhost:18095/**: ở thẻ "Kịch bản lỗi" chọn kịch bản, bấm "Đặt lại và chạy" (mặc định chạy luôn tới
lô 9), rồi "Ghi lô tiếp theo" để thấy một lô đi qua Postgres → Debezium → Iceberg → ReadGuard; dashboard Superset tự
dựng sau lô đầu tiên (http://localhost:18088/superset/dashboard/readguard-duong-ong/), trang quản trị ReadGuard ở
http://localhost:18090/. Ba kịch bản chọn được (SF 0,1, 31 lô; lỗi lô 10–14, nguồn sửa lô 20), mỗi kịch bản cho thấy
một cách đối xử: giá ghi gấp 1.000 lần (`base_unit`: FULL, PASS, CLEAN), giá bị nhân đôi (`unit__factor_2`: PIN), cờ
trả hàng có giá trị lạ (`base_new_value`: CLEAN chỉ ở báo cáo đọc cờ). Kịch bản chọn được giữ qua lần khởi động lại;
cấu hình khác vẫn đặt được bằng `DEMO_CONFIG`, `DEMO_SEED`, `DEMO_SF` trong `demo/deploy/.env`. Kịch bản trình bày:
`demo/KICH_BAN_DEMO.md`. Tắt: `cd demo/deploy && docker compose stop`.

Không dùng giao diện (từ máy, cần `.venv-cg`): `demo/deploy/duong_ong.sh reset | lo --next | lo --until 12 |
trang-thai | dashboard | kiem-tra` (kiểm tra cầu nối với benchmark). Chi tiết và kết quả kiểm: `DECISIONS.md` mục M18,
`demo/NOTES.md` mục M18.

## Dịch vụ, trang theo dõi, thao tác của người vận hành (M12, SPEC §19)

Container `readguard` trong `demo/deploy/` chạy dịch vụ (xử lý từng lô mới đã nạp vào namespace `cg_svc`) và trang
theo dõi ở <http://localhost:18090/>. Kịch bản trình bày: [`demo/docs/KICH_BAN_DEMO.md`](demo/docs/KICH_BAN_DEMO.md),
"Màn 3"; ảnh chụp: `demo/docs/anh/m12/`.

Chạy ngoài container (cần extra web: `uv pip install --python .venv-cg/bin/python -e "./readguard[trino,web]"`):

```bash
PY=.venv-cg/bin/python
export CG_NAMESPACE=cg_svc                               # namespace Iceberg đã nạp bằng demo load-trino
$PY -m readguard serve --config bench/readguard.yaml --reports 'bench/reports/*.yaml' --web-port 8090   # --once / --until B
$PY -m readguard incident accept l_returnflag@10 --by Lan --reason "mã trả hàng mới"   # hiệu lực từ lô kế tiếp
$PY -m readguard incident reopen l_returnflag@10 --by Lan --reason "xác nhận nhầm"
$PY -m readguard incident list                                           # nhật ký thao tác (bảng incident_actions)
```

Khi triển khai thật (M16, SPEC §23): đặt `CG_WEB_USER` và `CG_WEB_PASSWORD` để trang theo dõi đòi đăng nhập,
`CG_TRINO_PASSWORD` để đăng nhập Trino qua HTTPS, và khóa S3 riêng thay cho giá trị mặc định của demo. Giới hạn: khung
nhìn sạch theo phạm vi sự cố (§23.5) mới có trên đường DuckDB, `TrinoGate` chưa có.

"Xác nhận không phải lỗi" tác động theo chữ ký lỗi (bảng, cột, kiểu, giá trị lạ), có hiệu lực từ lô kế tiếp, không sửa
quyết định đã qua. Không có thao tác nào thì quyết định giống hệt trước M12. Bấm hai lần chỉ ghi một lần.

**Mức lệch chấp nhận được (M19, SPEC §19.7).** Chủ báo cáo chọn τ và cách xử lý ("tự bảo vệ số liệu" hay "chỉ cảnh
báo") trên trang theo dõi: nút "Đổi" ở cột "Mức lệch cho phép", hoặc mở `/bao-cao/<mã>`. Trang cho xem trước, ở các
lô có sự cố đã qua, mỗi mức sẽ cho bao nhiêu lô hiện số mới và lệch tối đa bao nhiêu. Thay đổi có hiệu lực từ lô kế
tiếp, ghi kèm tên và lý do (bảng `report_settings`); file YAML chỉ giữ giá trị mặc định.

---

## Hệ thống cũ (đã xóa khỏi `master`)

Hệ thống của hướng cũ (ReadGuard trên Iceberg/Trino với bộ luật dự đoán báo cáo sai, thí nghiệm W0/W1/S/D) đã
được xóa ngày 2026-11-08. Xem lại bằng git: commit trước khi xóa trên `master`, hoặc nhánh `luu-he-thong-cu`.
`demo/NOTES.md` vẫn giữ cú pháp và phiên bản đã xác minh ở hướng cũ, `demo/deploy/` dựa vào đó.
