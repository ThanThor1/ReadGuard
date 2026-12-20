# ReadGuard: dữ liệu lỗi không làm sai báo cáo, cũng không làm dừng cả hệ thống

ReadGuard là một **cổng đọc** đặt giữa kho dữ liệu và các báo cáo. Sau mỗi lô dữ liệu mới, nếu có lỗi, ReadGuard quyết
định **riêng cho từng báo cáo** nên hiển thị con số nào, thay vì dừng cả đường ống như cách làm thường gặp.

![Trang quản trị ReadGuard khi có sự cố ở lô 10](demo/docs/anh/quan_tri_lo10_co_su_co.png)

## Bài toán

Phần lớn lỗi dữ liệu nguy hiểm không làm hỏng định dạng: một bản cập nhật ứng dụng quên chia cho 1.000, một mã mới
xuất hiện trong cột cờ, một cột bỗng nhiều NULL. Dữ liệu vẫn đúng kiểu, không ràng buộc nào chặn lại, nhưng con số mang
**nghĩa sai** và đi thẳng lên dashboard.

Các công cụ kiểm tra chất lượng dữ liệu (Great Expectations, dbt tests, …) phát hiện được lỗi, nhưng sau đó chỉ có hai
lựa chọn thô: để số sai đi tiếp, hoặc chặn cả đường ống, khiến mọi báo cáo cùng đứng lại, kể cả báo cáo không dính gì
tới cột lỗi.

## Cách ReadGuard xử lý

ReadGuard nhận kết quả của bộ phát hiện lỗi (dòng nào nghi lỗi, lỗi có thể hiểu theo những cách nào), chạy từng báo cáo
trên các cách hiểu đó, rồi chọn một trong năm chế độ, xét theo thứ tự:

| Chế độ | Khi nào | Báo cáo hiển thị |
|---|---|---|
| `full` | Báo cáo không đọc cột lỗi (theo dòng dõi dữ liệu của câu SQL) | Số mới, như bình thường |
| `pass` | Mọi cách hiểu lỗi cho kết quả lệch trong mức chủ báo cáo cho phép | Số mới, kèm khoảng độ nhạy [min; max] |
| `warn` | Chủ báo cáo chọn "chỉ cảnh báo" | Số đang có trong kho, kèm cảnh báo |
| `clean` | Chỉ ra được chính xác dòng nào lỗi | Số tính lại như thể các lần ghi sai chưa xảy ra |
| `pin` | Không tách được dòng lỗi | Số của lô an toàn gần nhất |

Mọi con số được điều chỉnh đều kèm **nhãn giải thích** bằng tiếng Việt gửi tới dashboard: người xem luôn biết số nào đã
được xử lý và vì sao. Mức lệch cho phép và chế độ "chỉ cảnh báo" do **chủ báo cáo** đặt trên trang quản trị, áp dụng từ
lô kế tiếp và được ghi lại ai đổi, vì sao. Sự cố tự đóng khi nguồn đã sạch.

Ví dụ trong demo (giá ghi gấp 1.000 lần ở lô 10): doanh thu đúng là 15,48 tỷ; không có ReadGuard dashboard hiện
38,6 tỷ (sai 149%); có ReadGuard hiện 15,46 tỷ (lệch 0,13%). Cùng lúc đó ba báo cáo không đọc cột giá vẫn chạy bình
thường.

## Kiến trúc

```
Ứng dụng bán hàng → Postgres → Debezium (CDC) → Iceberg (MinIO) ─┐
                                                                 ├→ ReadGuard (Trino) → Superset
                          Bộ phát hiện lỗi (Great Expectations) ─┘
```

- **Sản phẩm** (`readguard/`) không viết sẵn bảng, cột hay luật nào: mọi thứ khai báo trong `readguard.yaml` và các
  file hợp đồng báo cáo. Chạy trên DuckDB (không cần hạ tầng) hoặc Trino + Iceberg.
- **Benchmark** (`bench/`) sinh dữ liệu TPC-H có lỗi kèm đáp án đúng, so ReadGuard với ba cách làm thường gặp (chỉ cảnh báo,
  ngắt lan truyền, loại bỏ bản ghi lỗi). Tóm tắt kết quả: [`experiments/TOM_TAT_THUC_NGHIEM.md`](experiments/TOM_TAT_THUC_NGHIEM.md).
- **Demo** (`demo/`) dựng toàn bộ đường ống thật bằng Docker, có trang điều khiển để ghi từng lô và chọn kịch bản lỗi.

## Chạy thử nhanh

```bash
demo/deploy/khoi_dong.sh      # build và bật mọi container (lần đầu cần mạng)
```

Rồi mở trang điều khiển <http://localhost:18095/>, chọn kịch bản "Giá ghi gấp 1.000 lần", bấm **Đặt lại và chạy**
(chạy tới lô 9), rồi **Ghi lô tiếp theo** để đưa lô lỗi vào. Xem kết quả ở trang quản trị ReadGuard
<http://localhost:18090/> và dashboard Superset <http://localhost:18088/> (`admin` / `admin`).

Không cần Docker: `python -m demo decide --batch 12` in quyết định cho từng báo cáo ở một lô.

## Cấu trúc repo

Bản đồ code: [`ARCHITECTURE.md`](ARCHITECTURE.md). Bốn folder, mỗi folder một môi trường riêng (`pyproject.toml`),
chiều phụ thuộc `demo → bench → readguard`.

| Folder | Là gì | Đọc trước |
|---|---|---|
| [`readguard/`](readguard/) | Sản phẩm: sau mỗi lô dữ liệu, quyết định mỗi báo cáo hiển thị gì | [`readguard/overview.py`](readguard/overview.py) |
| [`bench/`](bench/) | Benchmark: dữ liệu giả lập có đáp án, so sản phẩm với các cách làm khác | [`bench/overview.py`](bench/overview.py) |
| [`demo/`](demo/) | Demo đủ đường ống Postgres → Debezium → Iceberg → ReadGuard → Superset (Docker) | [`demo/deploy/khoi_dong.sh`](demo/deploy/khoi_dong.sh) |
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

## Dùng ReadGuard cho dữ liệu của bạn

`readguard/` không viết sẵn bảng hay cột nào. Một nơi triển khai cần ba thứ:

1. **`readguard.yaml`**: bảng nguồn (khóa, cột, kiểu), bảng tĩnh, bảng giám sát và kiểu lỗi của từng cột giám sát
   (`new_value`, `unit`, `null_spike`), luật phát hiện viết bằng SQL (khối `checks`), bộ phát hiện (`sql` chạy luật
   thẳng trên DuckDB, `gx` chạy bằng Great Expectations, cần `pip install './readguard[gx]'`, hoặc `external`).
   Mã của ReadGuard không có luật phát hiện nào. Mẫu đầy đủ: `readguard/config.py`; ví dụ
   [`bench/readguard.yaml`](bench/readguard.yaml) (TPC-H) và
   [`tests/readguard/shop/readguard.yaml`](tests/readguard/shop/readguard.yaml) (cửa hàng).
2. **Hợp đồng báo cáo**: mỗi báo cáo một file YAML (`id`, `kind`, `sql`, `threshold`, `owner`, `description`,
   `clean_variant`, `max_range_rel`, …), SQL đọc bảng không ghi schema. Kiểm trước khi triển
   khai: `python -m readguard contract check --config readguard.yaml --reports 'reports/*.yaml'` (lỗi in tiếng Việt, mã
   thoát 1 khi có lỗi). Khối tùy chọn `clean_policy` trong `readguard.yaml` chọn khung nhìn sạch theo kiểu lỗi
   (ví dụ `new_value: drop`).
3. **Nhật ký CDC trên Iceberg**: mỗi bảng nguồn một bảng `dirty_<bảng>_log` (cột của bảng + `_batch_id`, `_lsn`,
   `_op`), mỗi lô gắn tag `b<B>` sau khi ghi xong; bảng tĩnh ghi một lần.

Rồi chạy dịch vụ (kèm trang theo dõi):

```bash
export CG_NAMESPACE=<namespace Iceberg>   # và CG_TRINO_HOST, CG_ICEBERG_REST, CG_S3_ENDPOINT, … (readguard/engines/trino.py)
python -m readguard serve --config readguard.yaml --reports 'reports/*.yaml' --web-port 8090
```

Hoặc dùng image `demo/deploy/readguard/Dockerfile`, mount đè `/app/readguard.yaml` và `/app/reports/`.
Trong một chương trình Python (DuckDB, không cần Trino): xem ví dụ ở [`tests/readguard/test_shop.py`](tests/readguard/test_shop.py)
(`readguard.schema.use(readguard.config.load(...))`, `init_state`, `ReadGuard(con, SqlDetector())`, `ingest`, `decide`).

### Nhãn trên báo cáo (M17)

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
`bench/runs_v1/`. Benchmark chạy theo 4 bậc có cổng kiểm tra (smoke → pilot → 5 seed → n* seed).
`bench/cache/` giữ lô 0 của `dbgen` và log hai luồng để dùng lại giữa các cấu hình chỉ khác bộ phát hiện;
xóa được bất cứ lúc nào. Lần đo hiện tại: 40 cấu hình × 20 seed (SF 0.1), cộng 6 cấu hình × seed 20–39 của tập
giữ lại (M14), sinh lại từ cây sạch ở B1. Mục 17 (B4) là bảng quy công: thành phần nào của cổng cải thiện
độ đo nào, ở kiểu lỗi nào. Báo cáo mở đầu bằng mục "Kết quả chính" (KTC 95% theo cặp seed); mục 2d đối đầu từng cặp hoàn tác theo
sự kiện với loại dòng và với hoàn tác theo cột; mục 2e là ablation 2×2 (phép thử độ nhạy × khung nhìn sạch); mục 4b
và `bench/runs/figures/pareto_tau.png` là đường Pareto theo tau. M14 thêm: mục 12 `gate_policy` (khung
nhìn sạch theo kiểu lỗi) trên tập seed giữ lại, mục 13 khoảng độ nhạy và thí nghiệm nghĩa hỗn hợp, mục 14 đối chứng
Write-Audit-Publish `wap_table`, mục 15 chỉ số kết hợp độ cũ và sai số, mục 16 chỗ cổng thua. Giới hạn: mỗi sự cố
được xét riêng, không tổ hợp chéo giả thuyết giữa nhiều sự cố; khoảng [min, max] là khoảng độ nhạy, chỉ bao trọn
đáp án khi nghĩa của dòng lỗi hỗn hợp ở báo cáo được phân loại "bảo đảm".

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

Nghiên cứu trường hợp trên dữ liệu thật (M15), không cần Docker:

```bash
.venv-cg/bin/python -m demo tlc-fetch                         # tải 9 tháng Yellow Taxi (~520 MB), dựng mẫu 1/20
.venv-cg/bin/python -m demo tlc                               # demo/tlc/BAO_CAO_TLC.md
```

35 tuần chuyến đi thật của NYC TLC đi qua sản phẩm với `SqlDetector` (luật SQL ở `demo/tlc/readguard.yaml`), không chèn lỗi, không có đáp án. Bộ phát hiện
tự mở sự cố khi mã hãng 6 và 7 xuất hiện và khi ô trống `RatecodeID` tăng vọt; báo cáo so cổng với `cb_branch` và
`wap_table` bằng số cặp hiện số cũ và độ cũ, kèm kịch bản người vận hành xác nhận. Kết quả:
[`demo/tlc/BAO_CAO_TLC.md`](demo/tlc/BAO_CAO_TLC.md). Test `tests/demo/test_tlc.py` chạy trên mẫu nhỏ 1/400 đi kèm repo.

Trên hạ tầng thật: cần Docker, khoảng 6 GB RAM trống, và các lần chạy DuckDB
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

Kết quả T1–T5, chi phí
ở chế độ production và RAM: `archive/2026-11-18_pilot/PILOT.md` (mục "M7").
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
cấu hình khác vẫn đặt được bằng `DEMO_CONFIG`, `DEMO_SEED`, `DEMO_SF` trong `demo/deploy/.env`. Quay về lô 9 nhanh (khoảng 1 phút) sau khi đã lưu bằng
`demo/deploy/lo9.sh luu`: `demo/deploy/lo9.sh nap`. Tắt: `cd demo/deploy && docker compose stop`.

Không dùng giao diện (từ máy, cần `.venv-cg`): `demo/deploy/duong_ong.sh reset | lo --next | lo --until 12 |
trang-thai | dashboard | kiem-tra` (kiểm tra cầu nối với benchmark).

## Dịch vụ, trang theo dõi, thao tác của người vận hành (M12)

Container `readguard` trong `demo/deploy/` chạy dịch vụ (xử lý từng lô mới đã nạp vào namespace `cg_svc`) và trang
theo dõi ở <http://localhost:18090/>. Ảnh chụp: `demo/docs/anh/m12/`.

Chạy ngoài container (cần extra web: `uv pip install --python .venv-cg/bin/python -e "./readguard[trino,web]"`):

```bash
PY=.venv-cg/bin/python
export CG_NAMESPACE=cg_svc                               # namespace Iceberg đã nạp bằng demo load-trino
$PY -m readguard serve --config bench/readguard.yaml --reports 'bench/reports/*.yaml' --web-port 8090   # --once / --until B
$PY -m readguard incident accept l_returnflag@10 --by Lan --reason "mã trả hàng mới"   # hiệu lực từ lô kế tiếp
$PY -m readguard incident reopen l_returnflag@10 --by Lan --reason "xác nhận nhầm"
$PY -m readguard incident list                                           # nhật ký thao tác (bảng incident_actions)
```

Khi triển khai thật (M16): đặt `CG_WEB_USER` và `CG_WEB_PASSWORD` để trang theo dõi đòi đăng nhập,
`CG_TRINO_PASSWORD` để đăng nhập Trino qua HTTPS, và khóa S3 riêng thay cho giá trị mặc định của demo. Giới hạn: khung
nhìn sạch theo phạm vi sự cố mới có trên đường DuckDB, `TrinoGate` chưa có.

"Xác nhận không phải lỗi" tác động theo chữ ký lỗi (bảng, cột, kiểu, giá trị lạ), có hiệu lực từ lô kế tiếp, không sửa
quyết định đã qua. Không có thao tác nào thì quyết định giống hệt trước M12. Bấm hai lần chỉ ghi một lần.

**Mức lệch chấp nhận được (M19).** Chủ báo cáo chọn τ và cách xử lý ("tự bảo vệ số liệu" hay "chỉ cảnh
báo") trên trang theo dõi: nút "Đổi" ở cột "Mức lệch cho phép", hoặc mở `/bao-cao/<mã>`. Trang cho xem trước, ở các
lô có sự cố đã qua, mỗi mức sẽ cho bao nhiêu lô hiện số mới và lệch tối đa bao nhiêu. Thay đổi có hiệu lực từ lô kế
tiếp, ghi kèm tên và lý do (bảng `report_settings`); file YAML chỉ giữ giá trị mặc định.

---

## Hệ thống cũ (đã xóa khỏi `master`)

Hệ thống của hướng cũ (ReadGuard trên Iceberg/Trino với bộ luật dự đoán báo cáo sai, thí nghiệm W0/W1/S/D) đã
được xóa ngày 2026-11-08. Xem lại bằng git: commit trước khi xóa trên `master`, hoặc nhánh `luu-he-thong-cu`.
