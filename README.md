# ContractGate: cách ly theo từng báo cáo ở tầng đọc (hệ thống thí nghiệm theo SPEC.md)

Đặc tả: [`SPEC.md`](SPEC.md). Quyết định khi đặc tả chưa rõ: [`DECISIONS.md`](DECISIONS.md). Kết quả benchmark:
[`BAO_CAO_BENCHMARK.md`](BAO_CAO_BENCHMARK.md) (sinh bằng `python -m cg report`).

```bash
uv venv --python 3.11 .venv-cg && uv pip install --python .venv-cg/bin/python -e ".[dev]"
.venv-cg/bin/python -m pytest -q                                     # test (không cần Docker)
.venv-cg/bin/python -m cg gen --config configs/base_new_value.yaml --seed 0   # chỉ sinh log hai luồng
```

```bash
.venv-cg/bin/python -m cg gen-configs                                 # 32 cấu hình vào configs/
.venv-cg/bin/python -m cg run --config configs/base_new_value.yaml --seed 0   # 1 cấu hình × 1 seed → runs/
.venv-cg/bin/python -m cg run-all --configs configs --jobs 4          # mọi cấu hình × 20 seed, rồi replay + metrics
.venv-cg/bin/python -m cg replay --config-id base_new_value           # dựng lại 7 chiến lược → metrics.csv
.venv-cg/bin/python -m cg metrics --config-id base_new_value          # trung bình + KTC 95% → metrics_summary.csv
.venv-cg/bin/python -m cg plot                                        # runs/figures/*.png, *.pdf
.venv-cg/bin/python -m cg report                                      # BAO_CAO_BENCHMARK.md (mẫu cố định)
```

Một lần chạy SF 0.1 × 100 lô mất khoảng 75 giây (một mình) hoặc 113 giây (4 tiến trình song song); toàn bộ 640 lần
chạy với `--jobs 4` mất khoảng 5 giờ. Giới hạn: mỗi sự cố được xét riêng, không tổ hợp chéo giả thuyết giữa nhiều
sự cố (§17).

---

*Phần dưới là README của phiên bản cũ (folder `contractgate/`, `demo/`, `bench/`, `cdc/`), giữ nguyên.*

    git clone <địa-chỉ-repo> contractgate && cd contractgate/demo
    cp .env.example .env
    docker compose up -d

Các lệnh trên dựng toàn bộ demo (Postgres, CDC, Iceberg REST + MinIO, Trino, Superset, ContractGate, trang Điều khiển
demo) trên máy chỉ có Docker. Lần dựng đầu cần tải và build image rồi gửi 5 lô dữ liệu seed: đợi tới khi mọi container
`healthy` (`docker compose ps`, hoặc dùng `./khoi_dong.sh` để đợi và in địa chỉ). Sau đó mở:

- **ContractGate, khu xem:** http://localhost:8000/ (dòng thời gian snapshot, 5 báo cáo mẫu, nhật ký, Chạy bước kiểm)
- **ContractGate, khu duyệt:** http://localhost:8000/duyet (dòng nghi lỗi, ghi chú, nút **Thả: dữ liệu đúng**; không sửa dữ liệu)
- **Điều khiển demo:** http://localhost:8010/ (gửi lô, mô phỏng đội nguồn, Reset, đối chiếu với đáp án thật; **ngoài ContractGate**)
- **Superset**, dashboard "Báo cáo bán hàng": http://localhost:8088/superset/dashboard/bao-cao-ban-hang/ (`admin` / `admin`)

Tắt: `docker compose down` trong `demo/` (giữ dữ liệu; thêm `-v` để xóa sạch). Cổng, hạn giữ N, bật/tắt khu duyệt: sửa `demo/.env`.

# ContractGate

**Dự đoán báo cáo SQL nào bị sai khi dữ liệu nguồn drift ngữ nghĩa, bằng luật theo phép toán trên lineage cấp cột,
rồi tạm giữ riêng đúng các báo cáo đó.**

ContractGate đứng giữa kho Iceberg và báo cáo. Mỗi khi bảng nguồn có snapshot mới, nó:

1. lấy phần dữ liệu thay đổi và **gắn nhãn drift** (đổi đơn vị tiền, giá trị phân loại mới, null tăng vọt, đổi cấu trúc);
2. **phân tích câu SQL** của từng báo cáo (lineage cấp cột + bộ luật U1–U10, N1–N3, Z1–Z3, G1–G3) để dự đoán báo cáo nào **thật sự bị sai**, mà không cần chạy lại báo cáo;
3. chỉ giữ lại đúng các báo cáo đó: ⏸ **Tạm giữ** (kết quả ở snapshot của lô cuối cùng trước lỗi: "số tính đến lô X
   (trước lỗi)", không phải "số đúng") hoặc ⚠️ **Cảnh báo** (kết quả mới kèm cờ), còn lại ✅ **Bình thường**.
   "Tạm giữ" là ghim **con trỏ snapshot của từng báo cáo**: dữ liệu vẫn chảy vào `raw.orders` bình thường;
4. mở **hồ sơ** cho mọi drift, kèm **danh sách dòng nghi lỗi** (`row_keys`). Không phải lỗi thì người duyệt bấm
   **Thả** (bắt buộc ghi chú lý do). Lỗi thật thì **đội nguồn** tự sửa hoặc xóa ở nguồn bằng công cụ của họ; bản sửa
   đi qua đúng pipeline thật, và ở mỗi snapshot mới ContractGate **kiểm lại đúng các dòng đó**, tự thả khi mọi dòng đã
   sạch hoặc đã bị xóa. Quá N lô chưa xử lý thì báo cáo tự chuyển sang Cảnh báo.

**ContractGate không sửa dữ liệu** ở bất kỳ đâu: không ghi Postgres nguồn (người vận hành là data engineer, không có quyền
ghi vào database của ứng dụng), không sửa hay rollback `raw.*`, không xóa bảng nào, không lọc bỏ dòng khi công bố. Lần
đầu chạy nó **học từ dữ liệu đang có**, không xóa gì. Nó chỉ ghi sổ sách SQLite của nó, bảng đầu ra `bao_cao.*` và tag
giữ snapshot. Test kiến trúc kiểm luật này (`contractgate/tests/test_architecture.py`).

Đặc tả đầy đủ: [`SPEC.md`](SPEC.md). Cú pháp đã xác minh, quyết định kỹ thuật, phiên bản, RAM đo được: [`NOTES.md`](NOTES.md).
Kịch bản trình bày 8 phút: [`demo/docs/KICH_BAN_TRINH_BAY.md`](demo/docs/KICH_BAN_TRINH_BAY.md).

## Bốn thành phần, bốn folder

| Folder | Là gì | Tự chạy được? |
|---|---|---|
| [`contractgate/`](contractgate/README.md) | **Sản phẩm.** Lõi (bộ luật), vòng kiểm B1–B9, khu xem / khu duyệt, Dockerfile. Không chứa mã demo, không biết demo tồn tại | Có: `pip install ./contractgate`, trỏ vào kho Iceberg/Trino của bạn bằng biến `CG_*` |
| [`cdc/`](cdc/README.md) | Bộ nạp CDC: Debezium nhúng đọc WAL Postgres, mỗi lô thành một snapshot Iceberg. Đóng vai pipeline có sẵn của công ty | Có (container `cdc`) |
| [`demo/`](demo/README.md) | Mọi thứ để dựng lại demo từ đầu: hạ tầng Docker, Superset, ứng dụng nguồn giả lập, đội nguồn giả lập, Reset, đáp án `truth`, trang Điều khiển demo (cổng 8010), kịch bản trình bày, test toàn hệ thống | Cần `contractgate/` và `cdc/` |
| [`bench/`](bench/README.md) | Thí nghiệm của khóa luận (mục 13): độ chính xác bộ luật, thí nghiệm dòng thời gian W0/W1/S/D | Cần `contractgate/` (lõi) và `demo/` (bộ sinh lô) |

Luật phụ thuộc (mỗi folder có test kiểm phần của mình): `contractgate` không import `cgdemo`, `cdc_ingest`, `cgbench`,
`psycopg`; `cdc_ingest` không import folder nào khác; `cgdemo` dùng `contractgate` chỉ để đọc (adapter, `lineage`, `model`)
và gọi HTTP API của nó; `cgbench` dùng `contractgate.core` và `cgdemo.nguon`.

## Kiến trúc của demo

```
Ứng dụng nguồn giả lập ──▶ Postgres 16 (nguồn) ──WAL──▶ Bộ nạp CDC (cdc/, container `cdc`)
 (demo: cgdemo/nguon.py)                                  │ mỗi lô = 1 câu MERGE = 1 snapshot
                                                          ▼
                                  Iceberg: REST catalog + MinIO
                                  ├── raw.orders          (do CDC ghi)
                                  └── bao_cao.<report_id> (do ContractGate ghi)
                                         ▲        │
                              ghi qua Trino│        │đọc qua Trino
                                         │        ▼
                          ContractGate (contractgate/, container `contractgate`)
                          sổ sách: volume cgstate · khu xem :8000/ · khu duyệt :8000/duyet
                                         │ HTTP API
                          Điều khiển demo (demo/, :8010) ── gửi lô, sửa nguồn, Reset, đối chiếu `truth`
                                         │
                          Superset ◀─── đọc bao_cao.* qua Trino (:8088)
```

## Giới hạn (SPEC mục 11.3)

ContractGate **không sửa được lỗi, không rút ngắn thời gian sửa, và không phân biệt được lỗi với thay đổi có chủ đích.**

1. **Không phân biệt lỗi với thay đổi có chủ đích** lúc phát hiện: cả hai cho cùng độ lệch thống kê. Phân biệt là việc
   của người (liên hệ đội nguồn, nút Thả). Lần đầu gặp thay đổi có chủ đích vẫn bị giữ (giữ oan).
2. **Quyết định ở cấp lô và báo cáo, không ở từng dòng.** Lô trộn dòng đúng và dòng sai làm tín hiệu yếu đi: với
   `unit_change` chạm nửa lô, bộ phát hiện (luật trung vị, đóng băng) chỉ gắn nhãn 2/20 lô thử (đo ở `NOTES.md`). Nếu
   bị giữ thì các dòng đúng của lô cũng phải chờ (không mất, chỉ chậm).
3. **Đổi quy ước giữa chừng:** sau khi Thả, báo cáo theo thời gian (trung bình, xu hướng) có thể trộn hai đơn vị.
   ContractGate không phát hiện; đồng bộ dữ liệu lịch sử là việc migration của đội nguồn.
4. **Đội nguồn chỉ sửa code, quên sửa dòng cũ:** không có snapshot sửa, báo cáo bị giữ tới khi hết hạn rồi hiện số sai
   kèm cờ.
5. **Chỉ bảo vệ báo cáo đi qua ContractGate.** Ai đọc thẳng `raw.orders` (Trino, tải ra file) vẫn thấy dữ liệu lỗi.
6. **Phải chờ đội nguồn khi lỗi là thật.** ContractGate thu hẹp cái phải chờ (chỉ báo cáo sai) và giới hạn thời gian
   chờ (N lô), không làm việc sửa nhanh hơn.

Thêm hai giới hạn của cách kiểm lại theo dòng (`core/resolve.py`, quyết định ghi trong `NOTES.md`): đơn nghi lỗi đổi
đơn vị chọn theo ngưỡng giữa thang log quanh `k` của nhãn, và đơn "đã sạch" khi giá trị bằng giá trị lúc lỗi chia `k`.
Nếu bộ phát hiện gắn sai `k` (ví dụ 100 thay vì 1000 khi lỗi chỉ chạm một phần lô), bản sửa đúng của đội nguồn không
khớp `k` đó nên hồ sơ không tự đóng, chỉ Thả hoặc hết hạn.

## Ví dụ: một báo cáo được dự đoán ra sao

Lô mới có `price` và `discount` bị nhân 1000 (backend đổi sang đơn vị đồng):

| Báo cáo | SQL | Kết luận | Trace |
|---|---|---|---|
| Doanh thu theo ngày | `SUM(price) ... GROUP BY 1` | **Sai** → ⏸ | price của các đơn mới bị nhân 1000 (U1) → SUM(price) trộn đơn cũ và đơn mới (U2, PARTIAL) → cột đầu ra doanh_thu sai (U8) |
| Đơn giá trị cao | `COUNT(*) ... WHERE price > 1000` | **Sai** → ⚠️ | … → điều kiện price > 1000 so sánh giá trị bị nhân 1000 với ngưỡng cố định (U7) |
| Tỉ lệ khuyến mãi | `AVG(discount / price)` | **Không sai** → ✅ | … → discount / price: hai vế cùng bị nhân 1000 trên cùng dòng nên triệt tiêu (U4) → AVG gộp trên giá trị không bị ảnh hưởng (U2b) |
| Số đơn theo ngày | `COUNT(*)` | **Không sai** | báo cáo không tham chiếu cột bị drift (G1) |

Lineage cột thông thường (B4) sẽ giữ cả "Tỉ lệ khuyến mãi" vì nó dùng `price`; ContractGate thì không.

## Phát triển và kiểm thử

```bash
python3 -m venv .venv            # hoặc: uv venv --python 3.12 .venv
. .venv/bin/activate
pip install -e "contractgate[dev]" -e "cdc[dev]" -e "demo[dev]" -e "bench[dev]"

(cd contractgate && pytest)      # sản phẩm: lõi + API (TestClient) + adapter bộ nhớ, < 10 giây, không cần Docker
(cd cdc && pytest)               # phần thuần của bộ nạp CDC
(cd bench && pytest)             # test bắt buộc của thí nghiệm dòng thời gian
(cd demo && pytest)              # đối chiếu đáp án, trang Điều khiển, bộ sinh (không cần Docker)
(cd demo && docker compose up -d && pytest -m integration)   # toàn hệ thống thật, ~10 phút
ruff format && ruff check
```

Ma trận kết luận bắt buộc (mục 8.3 của SPEC) nằm ở `contractgate/tests/test_rules_matrix.py`; từng mã luật ở
`contractgate/tests/test_rules_cases.py`. `contractgate/` phải qua test trên một venv **chỉ cài `contractgate[dev]`**.

## Thí nghiệm và benchmark

Cả hai **chỉ đo lõi** nên chạy trên môi trường nhẹ: dữ liệu TPC-H và đáp án tính bằng **DuckDB trong bộ nhớ**, lõi
được gọi trực tiếp (không qua Iceberg/Trino, không cần Docker). Chỉ chạy khi bộ luật khớp tag `rules-frozen-v2`.

### Thí nghiệm dòng thời gian: W0, W1, S, D (mục 13.2, thí nghiệm chính)

```bash
python -m cgbench timeline              # 20 seed + SF 0,1, ~9 phút trên 12 lõi → bench/results/timeline_*
python -m cgbench timeline --seeds 1 2  # thử nhanh
```

Mô phỏng 200 lô TPC-H (SF 0,01) nạp theo `o_orderdate`, 6 sự kiện drift kéo dài tới khi được sửa sau M lô, hạn giữ N.
Cấu hình mặc định (M = 4, N = 10, **nhãn drift biết trước, báo nhầm 0%, bỏ sót 0%**, 62 báo cáo × 190 lô, 20 seed,
τ = 0,1%, trung bình [KTC 95%]). Vì giả định bộ phát hiện tốt, đây là **cận trên**:

| Cách làm | W0 sai, không cờ | W1 sai, có cờ | S giữ oan | D độ trễ | Wp (p = 0,5) | Lệch nhóm |
|---|---|---|---|---|---|---|
| P0 Không chặn | 401,9 [356,3; 447,6] | 0 | 0 | 0 | 401,9 | 0 |
| P1 Giữ cả bảng (kiểu Write-Audit-Publish) | 0 | 0 | 740,0 [715,8; 764,3] | 1 142,0 | 0 | 0 |
| P2 Gắn cờ theo lineage (vẫn hiện số mới) | 0 | 401,9 [356,3; 447,6] | 0 | 0 | 201,0 | 0 |
| P3 ContractGate | 0 | 0 | 276,6 [241,7; 311,6] | 678,6 | 0 | 0 |
| P3a ContractGate không nhóm | 0 | 0 | 227,1 [201,3; 252,8] | 629,0 | 0 | 136,4 |
| P3b Giữ từng báo cáo theo lineage cột | 0 | 0 | 330,9 [292,6; 369,1] | 732,8 | 0 | 0 |

So với P1, P3 giảm S 463,4; phần lớn đến từ **giữ theo từng báo cáo** (P1 → P3b: −409,2), **bộ luật thêm −54,2
[50,7; 57,7]** (P3b → P3): có ý nghĩa nhưng ở mức vừa phải. So với P2, P3 không hiện số sai nào (W1 = 0), đổi lại có S và D.
Không có điểm giao trong khoảng đã quét của cả năm tham số; lợi thế so với P1 về S giảm gần tuyến tính theo tỉ lệ báo cáo
dùng cột bị drift (ngoại suy về 0 quanh 100%). Khi bộ phát hiện bỏ sót, W0 của mọi cách có cổng tăng như nhau. Đường cong,
điểm giao, bảng bổ sung (drift một phần lô với bộ phát hiện thật, trộn chính sách, SF 0,1) và **giới hạn của thí nghiệm**:
`bench/results/timeline_summary.md`.

### Độ chính xác bộ luật (mục 13.1)

```bash
python -m cgbench rules               # 3 seed × 33 kịch bản × 62 báo cáo, ~3 phút → bench/results/rules_*
```

Workload: 22 truy vấn TPC-H (SF 0,1) + 40 báo cáo mẫu (12 giữ riêng làm tập kiểm thử). Với nhãn chuẩn, τ = 0,1%:
ContractGate lọt 0%, chặn oan 19,1% (lineage cột 23,2%), 0 vi phạm an toàn. Chi tiết: `bench/results/rules_summary.md`.

## Yêu cầu

| | Tối thiểu |
|---|---|
| Hệ điều hành | Linux hoặc macOS có Docker Engine ≥ 24 và Docker Compose v2 |
| Python | chỉ cần khi phát triển hoặc chạy test/benchmark: ≥ 3.11 (đã thử 3.12) |
| RAM trống | ~3,5 GB cho các container (xem `NOTES.md`) |
| Đĩa trống | ~8 GB cho image Docker (Trino 2,4 GB, Superset 1,1 GB…) |
| Cổng trống | 8000, 8010, 8080, 8088, 8181, 9000, 9001, 55432 |
| Mạng | Lần đầu cần Internet để kéo image và gói Python (benchmark tải extension `tpch` của DuckDB) |

Xử lý sự cố khi chạy demo: [`demo/README.md`](demo/README.md).
