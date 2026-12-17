# Kịch bản demo 5 phút: ReadGuard trên Iceberg + Trino + Superset (M7)

Hai màn, mỗi màn một dashboard. Số liệu trong kịch bản lấy từ lần chạy thật (seed 0, SF 0.1, 30 lô). Thời gian chờ
đo trong buổi diễn tập ngày 2026-11-07.

| Màn | Cấu hình | Namespace | Dashboard |
|---|---|---|---|
| 1 (chính) | `base_unit`: giá `l_extendedprice` × 1000 ở lô 10–14, nguồn sửa ở lô F = 20 | `cg_unit` | http://localhost:18088/superset/dashboard/readguard-man1/ |
| 2 | `base_new_value`: cờ trả hàng `'X'` thay cho `'R'` ở lô 10–14, F = 20, **ngưỡng của demo** | `cg` | http://localhost:18088/superset/dashboard/readguard-man2/ |

> **Ngưỡng ở màn 2 là cấu hình của demo, không phải của benchmark.** Benchmark dùng `threshold = 0` cho mọi báo cáo.
> Màn 2 nới `rev_total`, `nonreturned_lines`, `return_rate` lên 0.01 (`demo/nguong_demo_man2.yaml`) để
> dashboard có đủ các chế độ pass, clean, full trong cùng một lô. Màn 1 dùng đúng ngưỡng của benchmark.

Dashboard tự làm mới 10 giây một lần. Các lệnh dài cho chạy nền (`&`) rồi vừa nói vừa xem dashboard cập nhật.

## Chuẩn bị (trước giờ trình bày, không tính thời gian, khoảng 5 phút)

```bash
demo/deploy/khoi_dong.sh
PY=.venv-cg/bin/python
# Nạp dữ liệu (mỗi cấu hình khoảng 1 phút)
CG_M7_NS=cg_unit $PY -m demo load-trino --run archive/2026-11-18_pilot/runs/base_unit/seed=0 --reset
CG_M7_NS=cg      $PY -m demo load-trino --run archive/2026-11-18_pilot/runs/base_new_value/seed=0 --reset
# Tham số của hai màn
M1="--run archive/2026-11-18_pilot/runs/base_unit/seed=0 --no-compare --clean-variants revert_event"
M2="--run archive/2026-11-18_pilot/runs/base_new_value/seed=0 --no-compare --demo-config demo/nguong_demo_man2.yaml --clean-variants revert,revert_event"
# Màn 1 dừng ở lô 9, màn 2 dừng ở lô 11 (55 s và 130 s)
CG_M7_NS=cg_unit $PY -m demo serve-trino $M1 --reset --until 9
CG_M7_NS=cg      $PY -m demo serve-trino $M2 --reset --until 11
# Người xem không chuyên (ví dụ giáo viên): bảng trạng thái chỉ 6 báo cáo một con số, tên và chế độ tiếng Việt.
BC="rev_total:Doanh thu thuần,q6:Doanh thu đơn ưu đãi (1994),return_rate:Tỉ lệ trả hàng,returned_qty:Số lượng hàng bị trả,line_count:Số dòng đơn hàng,avg_discount:Mức chiết khấu trung bình"
$PY demo/deploy/superset/build_dashboard.py --ns cg_unit --slug readguard-man1 --bao-cao "$BC" \
    --title "ReadGuard · Màn 1: đổi đơn vị giá (base_unit)" --charts rev_total_band,rev_total_zoom \
    --note "$(.venv-cg/bin/python -c 'import sys; sys.path.insert(0, "demo/docs/anh"); import chup_man_hinh as c; print(c.NOTE_MAN1)')"
$PY demo/deploy/superset/build_dashboard.py --ns cg --slug readguard-man2 --bao-cao "$BC" \
    --title "ReadGuard · Màn 2: cờ trả hàng lạ (base_new_value, ngưỡng của demo)" --q1
```

Mở hai dashboard trong hai tab. Mở một terminal đã đặt `PY`, `M1`, `M2`.

## Bản rút gọn cho người xem không chuyên (2026-11-29): chỉ màn 1 + trang quản trị cùng sự cố

Dashboard màn 1 (người ra quyết định) và trang quản trị (data engineer) cùng theo dõi một sự cố giá × 1000, cùng 6
báo cáo, tên tiếng Việt:

```bash
PY=.venv-cg/bin/python
M1="--run archive/2026-11-18_pilot/runs/base_unit/seed=0 --no-compare --clean-variants revert_event --actions"
CG_M7_NS=cg_unit $PY -m demo serve-trino $M1 --reset --until 9   # --actions: ghi sự cố cho trang quản trị
cd demo/deploy && docker compose stop readguard && cd ../..   # nhường cổng 18090 (dịch vụ của màn 3 cũ)
setsid nohup demo/deploy/trang_quan_tri_man1.sh > /dev/null 2>&1 &  # trang quản trị: http://localhost:18090/
```

Rồi đi từng lô bằng các lệnh `serve-trino $M1 --next` / `--until N` như bảng dưới; cả hai màn hình đổi cùng lúc.
Nút "Xác nhận không phải lỗi" trên trang quản trị tác động lên chính màn 1 từ lô kế tiếp. Dừng trang quản trị:
`pkill -f "[#] trang_quan_tri_man1"`.

**Tập lại từ đầu sau khi đã bấm xác nhận:** `--reset` cố ý giữ nhật ký thao tác (như sản phẩm thật), nên lần xác nhận cũ
sẽ được áp lại. Xóa nhật ký thao tác của riêng màn 1 rồi mới `--reset`:

```bash
set -a; . demo/deploy/.env; set +a
CG_S3_KEY="$MINIO_USER" CG_S3_SECRET="$MINIO_PASSWORD" CG_NAMESPACE=cg_unit $PY -c "
import bench
from readguard.engines.trino import iceberg_catalog
c = iceberg_catalog()
c.table_exists('cg_unit.incident_actions') and c.drop_table('cg_unit.incident_actions')"
CG_M7_NS=cg_unit $PY -m demo serve-trino $M1 --reset --until 9
```

## Màn 1 (khoảng 3 phút): đổi đơn vị giá, biểu đồ `rev_total`

Dashboard màn 1 có bảng trạng thái và hai biểu đồ `rev_total`. Biểu đồ trái có bốn đường: cổng, không làm gì,
circuit breaker từng nhánh, đáp án; thêm **dải xanh nhạt** là khoảng [min, max] của cổng (`range_min`–`range_max` của
`report_results`), chỉ ở các lô có sự cố. Dưới biểu đồ là chú thích: err_mean trên cả cửa sổ sự cố của benchmark
(`base_unit`, 20 seed: cổng 0,0062, circuit breaker từng nhánh 0,0122) và range_coverage = 1,0 (lấy từ
`BAO_CAO_BENCHMARK.md`, mục 2.2). Biểu đồ phải phóng to, bỏ đường "Không làm gì" để thấy ba đường còn lại.

| Thời gian | Lệnh (chờ) | Chỉ ra trên dashboard | Câu thoại |
|---|---|---|---|
| 0:00–0:30 | (đang ở lô 9) | Ô lớn: **Lô 9**, không có sự cố. 16 báo cáo ⬜ `full`. Bốn đường `rev_total` trùng nhau ở 15,48 tỷ. | "Dữ liệu sạch: cổng không can thiệp, mọi báo cáo hiện số mới nhất." |
| 0:30–1:00 | `CG_M7_NS=cg_unit $PY -m demo serve-trino $M1 --next` (13 s) | Lô 10: sự cố `l_extendedprice` · `unit` · chắc chắn `high` · 697 dòng nghi lỗi. 6 báo cáo đọc giá chuyển 🟩 `clean`: `q1`, `q6`, `rev_by_priority`, `rev_by_shipmode`, `rev_total`, `top10_parts`. 10 báo cáo còn lại vẫn ⬜ `full`. | "Một phần giá bị nhân 1000. Cổng chỉ chặn 6 báo cáo đọc cột giá, các báo cáo khác vẫn chạy bình thường." |
| 1:00–2:00 | `CG_M7_NS=cg_unit $PY -m demo serve-trino $M1 --until 14 &` (49 s) | Biểu đồ trái: đường **Không làm gì** vọt lên 134 tỷ ở lô 14, gấp 8,7 lần đáp án (+765%). Cổng và circuit breaker nằm sát đáp án ở dưới. Dải xanh mở ra từ lô 10, từ đáp án lên tới đường "Không làm gì". | "Nếu không làm gì, dashboard báo doanh thu gấp gần 9 lần thật. Cổng không để con số đó lọt ra." |
| 2:00–2:50 | `CG_M7_NS=cg_unit $PY -m demo serve-trino $M1 --until 19 &` (65 s) | Biểu đồ phải (phóng to): **Circuit breaker** (cam) nằm ngang ở số lô 9. **Cổng** (xanh lá) vẫn đổi theo từng lô. Đáp án (đen) đi lên chậm. Ở lô 19: đáp án 15,507 tỷ, cổng 15,403 tỷ (−0,67%), circuit breaker 15,481 tỷ (−0,17%). Rồi chỉ sang biểu đồ trái: **dải khoảng** từ 15,507 tỷ tới 133,1 tỷ, đáp án nằm đúng ở mép dưới; đọc chú thích dưới biểu đồ. | "**Circuit breaker đứng yên, cổng vẫn cập nhật.** Ở lô 19, trên riêng báo cáo này, circuit breaker gần đáp án hơn cổng, nhưng đó là **tình cờ**: số lô 9 vẫn sát vì mỗi lô số dòng chèn và xóa gần cân nhau. Circuit breaker không biết số của nó đúng tới đâu. Cổng thấp hơn đáp án 0,7% vì các dòng chèn trong lúc drift chưa có giá sạch nên bị bỏ ra. Nhưng cổng **nói rõ khoảng** mà số thật có thể nằm trong: dải này luôn chứa đáp án (range_coverage = 1,0 trên benchmark). Tính trên cả sự cố và 20 seed, sai số trung bình của cổng là 0,0062, của circuit breaker 0,0122." |
| 2:50–3:10 | `CG_M7_NS=cg_unit $PY -m demo serve-trino $M1 --next` (9 s) | Lô 20 = F: không còn sự cố. Mọi báo cáo về ⬜ `full`. Cả bốn đường gặp nhau ở đáp án 15,510 tỷ; chấm đỏ "Lô sửa F". | "Nguồn đã sửa, sự cố tự đóng, mọi báo cáo về số mới mà không ai phải bấm gì." |

## Màn 2 (khoảng 2 phút): cờ trả hàng lạ, ngưỡng của demo

| Thời gian | Lệnh (chờ) | Chỉ ra trên dashboard | Câu thoại |
|---|---|---|---|
| 3:10–3:50 | `CG_M7_NS=cg $PY -m demo serve-trino $M2 --next` (31 s; vừa chờ vừa nói ngưỡng) | Lô 12, sự cố `l_returnflag` · `new_value` · `exact` · 242 dòng. Đủ ba chế độ. 🟦 `pass`: `rev_total` [15,4909; 15,4991] tỷ, `return_rate` [0,245144; 0,245547], `nonreturned_lines` [453 074; 453 316]. 🟩 `clean`: `avg_qty_by_flag`, `q1`, `returned_qty`. ⬜ `full`: 10 báo cáo khác. | "Ở màn này chủ báo cáo chấp nhận sai lệch 1% cho ba báo cáo; đây là cấu hình của demo. Mọi cách hiểu giá trị 'X' đều cho kết quả trong khoảng đó, nên cổng **thả** số mới kèm khoảng [min, max] thay vì giữ." |
| 3:50–4:50 | `CG_M7_NS=cg $PY -m demo serve-trino $M2 --until 14 &` (54 s) | Bảng **q1 ở lô hiện tại** (lô 14): nhóm (N, F) có đáp án 3 670, hoàn tác theo cột **4 065**, hoàn tác theo sự kiện (cổng) **3 678**. Nhóm (N, O): cổng 303 161 so với đáp án 302 774. Nhóm (R, F): đáp án 147 338, các cách khác 146 943. Nhóm (X, F): 395 dòng chỉ có ở "Không làm gì". | "Sự kiện trả hàng đổi cả hai cột: cờ trả và trạng thái. Hoàn tác theo cột chỉ trả cờ về 'N' mà giữ trạng thái 'F' của sự kiện lỗi, nên tạo ra 395 dòng (N, F) không có trong dữ liệu thật. Hoàn tác theo sự kiện bỏ cả sự kiện, dòng về đúng trạng thái trước đó: thiếu một lần trả hàng, nhưng không sai." |
| 4:50–5:00 | — | — | "Trên benchmark 40 cấu hình × 20 seed, sai số trung bình của cổng là 0.0009 so với 0.0019 của circuit breaker (new_value), 0.0062 so với 0.0122 (unit), và số hiện ra không cũ hơn lô hiện tại." |

## Điều cần nói thật khi có người hỏi

- **Màn 1, `rev_total`:** trong lô 10–19, circuit breaker gần đáp án hơn cổng (−0,17% so với −0,67% ở lô 19). Lý do:
  với một báo cáo tổng, số chèn và số xóa mỗi lô gần cân nhau, nên số cũ của lô 9 vẫn sát đáp án. Khung nhìn sạch thì
  bỏ hẳn các dòng chèn trong cửa sổ drift. Trên toàn benchmark unit, tính trung bình trên các báo cáo bị ảnh hưởng,
  cổng thắng (0.0062 so với 0.0122). Lợi thế của cổng nằm ở độ mới và ở các báo cáo nhóm/top-k, không phải ở mọi
  báo cáo.
- **Màn 2:** nếu dùng ngưỡng của benchmark (τ = 0), không báo cáo nào được `pass`. Mọi giả thuyết đều lệch `full` một
  chút, nên cả 6 báo cáo đọc `l_returnflag` đều `clean` (mục 2e "Ablation" của `BAO_CAO_BENCHMARK.md`). Với τ = 0,
  đường "Cổng" của `rev_total` và `return_rate` trùng đường "Không làm gì": hoàn tác đưa dòng về 'N', mà hai báo cáo
  này đếm 'N' như 'X'.
- **Tốc độ:** Trino ở đây chạy một nút trên laptop; một lô có sự cố mất 13–31 giây vì phải chạy thêm các giả thuyết và
  khung nhìn sạch. Bảng chi phí ở `PILOT.md` (mục "M7: hoàn thiện").

Ảnh dashboard ở `demo/docs/anh/`: `man1_lo09_*`, `man1_lo12_*`, `man1_lo20_*`, `man1_lo25_*`, `man2_lo12_*`,
`man2_lo14_*`, `man2_lo20_*`. Chụp lại bằng `$PY demo/docs/anh/chup_man_hinh.py` (chỉ màn 1: `--man 1`).

---

## Màn 3 (M12): trang theo dõi và "Xác nhận không phải lỗi"

Dịch vụ ReadGuard và trang theo dõi chạy chung một container (`readguard` trong `demo/deploy/docker-compose.yml`),
xử lý namespace riêng `cg_svc` (biến `CG_SVC_NS` trong `.env`), nên không đụng `cg`, `cg_unit` của màn 1, 2. Như một hệ
thống thật (SPEC §20.3): chỉ nạp nhật ký CDC và bảng tĩnh (`--logs-only`), dịch vụ tự chạy bộ phát hiện bằng luật với
cấu hình `bench/readguard.yaml` (không dùng oracle, không có đáp án).

**Chuẩn bị** (container dựng cùng các container khác bằng `demo/deploy/khoi_dong.sh`):

```bash
PY=.venv-cg/bin/python
export CG_NAMESPACE=cg_svc
$PY -m demo load-trino --run archive/2026-11-18_pilot/runs/base_new_value/seed=0 --until 12 --logs-only   # dịch vụ tự xử lý lô 0–12
docker logs -f cg-m7-readguard-1                                          # đợi dòng "lô 12; clean 6, full 10; …"
```

Mở <http://localhost:18090/> (cổng `CG_WEB_PORT`). Trang tự tải lại mỗi 30 giây.

**Trình bày:**

1. Lô 12: một sự cố `lineitem.l_returnflag` (giá trị lạ 'X', từ lô 10); 6 báo cáo đọc cột đó ở chế độ "Hoàn tác", lý
   do ghi từ `report_results` ("Đọc cột lỗi · lệch 0,2% > 0% · hoàn tác 242 dòng · phần dư 0"). Lưới lịch sử tô cột
   lô 10.
2. Giả sử công ty thật sự thêm mã trả hàng 'X'. Bấm **Xác nhận không phải lỗi** → form nêu lô hiệu lực (13), giá trị
   'X', 6 báo cáo sẽ về bình thường, nhắc kiểm tra SQL. Để trống lý do → báo lỗi cạnh ô, không ghi gì. Điền tên và lý
   do → thẻ sự cố hiện "Đang chờ áp dụng ở lô kế tiếp".
3. Nạp tiếp: `$PY -m demo load-trino --run archive/2026-11-18_pilot/runs/base_new_value/seed=0 --next --logs-only` (hai lần). Ở lô 13, 14: 16 báo cáo
   "Bình thường"; 6 báo cáo đọc `l_returnflag` có nhãn "Giá trị 'X' được xác nhận hợp lệ từ lô 13. Kiểm tra SQL báo cáo
   có cần xử lý giá trị này không." (giữ 5 lô). Thẻ sự cố chuyển sang "Đã đóng gần đây", ghi ai, lý do, bộ đếm "Từ lô 13
   có thêm M dòng nghi lỗi", nút **Mở lại**. Lô 10–12 trên lưới không đổi: thao tác không sửa ngược.
4. (Tùy chọn) Bấm **Mở lại**, nạp thêm một lô: báo cáo quay lại "Hoàn tác" như trước khi xác nhận.

Lệnh tương đương không cần web: `$PY -m readguard incident accept l_returnflag@10 --by Lan --reason "…"`,
`$PY -m readguard incident reopen …`, `$PY -m readguard incident list` (cùng hàm với nút bấm).

**Làm lại từ đầu** (xóa sổ sách của dịch vụ, nạp lại dữ liệu, xóa nhật ký thao tác):

```bash
cd demo/deploy && docker compose rm -sf readguard && docker volume rm cg-m7_cgstate && cd ../..
CG_NAMESPACE=cg_svc $PY -c "from readguard.ops.iceberg import drop; drop()"
CG_NAMESPACE=cg_svc $PY -m demo load-trino --run archive/2026-11-18_pilot/runs/base_new_value/seed=0 --until 12 --reset --logs-only
cd demo/deploy && docker compose up -d readguard
```

Lưu ý: `--reset` của `load-trino` chỉ xóa bảng đầu vào; dịch vụ phải bắt đầu với sổ sách trống (bước đầu) và chạy
lại từ lô 0 thì mới ghi `report_results` từ đầu. Ảnh chụp: `demo/docs/anh/m12/`.
