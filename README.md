# ContractGate: cách ly theo từng báo cáo ở tầng đọc (hệ thống thí nghiệm theo SPEC.md)

Đặc tả: [`SPEC.md`](SPEC.md) (v2; mục "Thay đổi so với v1"). Quyết định khi đặc tả chưa rõ: [`DECISIONS.md`](DECISIONS.md).
Kết quả benchmark: [`BAO_CAO_BENCHMARK.md`](BAO_CAO_BENCHMARK.md) (v2, sinh bằng `python -m cg report`), nhật ký các bậc
chạy: [`PILOT.md`](PILOT.md); kết quả v1 giữ ở [`BAO_CAO_BENCHMARK_v1.md`](BAO_CAO_BENCHMARK_v1.md) và `runs_v1/`.

**Đọc code:** bắt đầu từ [`cg/overview.py`](cg/overview.py) (cả hệ thống trong một trang), rồi
[`ARCHITECTURE.md`](ARCHITECTURE.md) (bản đồ code, thuật ngữ ↔ tên trong code) và
[`tests/test_hanh_trinh.py`](tests/test_hanh_trinh.py) (vòng đời một sự cố, kể bằng test).

```bash
uv venv --python 3.11 .venv-cg && uv pip install --python .venv-cg/bin/python -e ".[dev]"
.venv-cg/bin/python -m pytest -q                                     # test (không cần Docker)
.venv-cg/bin/python -m cg gen --config configs/base_new_value.yaml --seed 0 [--sf 0.01]   # chỉ sinh log hai luồng
```

```bash
.venv-cg/bin/python -m cg gen-configs                                 # 37 cấu hình vào configs/
.venv-cg/bin/python -m cg run --config configs/base_new_value.yaml --seed 0 [--sf 0.01]  # 1 cấu hình × 1 seed → runs/
.venv-cg/bin/python -m cg run-all --configs configs --jobs 4 --seeds 5   # N seed đầu của mọi cấu hình, rồi replay + metrics
.venv-cg/bin/python -m cg seeds-needed                                # KTC 95% hiện tại và số seed n* cần thêm
.venv-cg/bin/python -m cg replay --config-id base_new_value           # dựng lại 10 chiến lược → metrics.csv (--force: replay lại)
.venv-cg/bin/python -m cg metrics --config-id base_new_value          # trung bình + KTC 95% → metrics_summary.csv
.venv-cg/bin/python -m cg plot                                        # runs/figures/*.png, *.pdf
.venv-cg/bin/python -m cg report                                      # BAO_CAO_BENCHMARK.md (mẫu cố định)
.venv-cg/bin/python -m cg demo --batch 12                             # quyết định của 16 báo cáo ở một lô (SF 0.01)
```

Benchmark chạy theo 4 bậc có cổng kiểm tra (smoke → pilot → 5 seed → n* seed, SPEC §12.1). `cache/` giữ lô 0 của
`dbgen` và log hai luồng để dùng lại giữa các cấu hình chỉ khác bộ phát hiện (SPEC §10.4); xóa được bất cứ lúc nào.
Lần đo v2 hiện tại: 37 cấu hình × 20 seed (SF 0.1). Báo cáo mở đầu bằng mục "Kết quả chính" (KTC 95% theo cặp seed);
mục 2d đối đầu từng cặp hoàn tác theo sự kiện với loại dòng và với hoàn tác theo cột; so sánh v1–v2 ở cuối `PILOT.md`.
Mục 2e là ablation 2×2 (phép thử giả thuyết × khung nhìn sạch: `pin_only`, `lin_clean`, `hyp_pin`,
`gate_revert_event`); mục 4b và `runs/figures/pareto_tau.png` là đường Pareto theo tau (8 mức, tham số khác mặc định).
Giới hạn: mỗi sự cố được xét riêng, không tổ hợp chéo giả thuyết giữa nhiều sự cố (§17).

## Demo (M7: Iceberg + Trino + Superset)

Chạy lại đúng logic của `cg/` trên hạ tầng thật (SPEC §14). Cần Docker và `.venv-cg` có extra `[trino]`. Các lần chạy
DuckDB `runs/base_unit/seed=0` và `runs/base_new_value/seed=0` phải có sẵn (`cg run` rồi `cg replay`), vì bước nạp sinh
lại chính lần chạy đó và so kết quả với nó. Máy cần khoảng 6 GB RAM trống cho cả stack khi chạy.

```bash
uv pip install --python .venv-cg/bin/python -e ".[dev,trino]"
deploy/khoi_dong.sh                                 # MinIO, REST catalog, Trino, Superset; đợi mọi container healthy
PY=.venv-cg/bin/python
CG_M7_NS=cg_unit $PY -m cg load-trino --run runs/base_unit/seed=0 --reset        # sinh lại lần chạy, nạp 30 lô
CG_M7_NS=cg      $PY -m cg load-trino --run runs/base_new_value/seed=0 --reset
CG_M7_NS=cg_unit $PY -m cg serve-trino --run runs/base_unit/seed=0 --reset --production   # T2, T3, T4 (chi phí)
CG_M7_NS=cg_unit $PY -m cg check-trino --run runs/base_unit/seed=0          # T2: mọi biến thể ở lô 5, 12, 15, 20, 30
$PY docs/anh/chup_man_hinh.py                       # chạy hai màn demo, dựng dashboard, chụp docs/anh/*.png
$PY -m pytest -m integration tests/integration      # T2, T3 ở 5 lô đầu (namespace cg_test)
```

Kịch bản trình bày 5 phút, hai màn, kèm lệnh chuẩn bị: [`docs/KICH_BAN_DEMO.md`](docs/KICH_BAN_DEMO.md). Kết quả T1–T5,
bảng chi phí ở chế độ production và RAM: `PILOT.md` (mục "M7" và "M7: hoàn thiện"). Dừng hạ tầng:
`cd deploy && docker compose stop` (giữ dữ liệu) hoặc `down -v` (xóa dữ liệu).

---

## Hệ thống cũ (đã xóa khỏi `master`)

Hệ thống của hướng cũ (ContractGate trên Iceberg/Trino với bộ luật dự đoán báo cáo sai, demo Docker, thí nghiệm
W0/W1/S/D; các folder `contractgate/`, `demo/`, `bench/`, `cdc/`, `spikes/`) đã được xóa ngày 2026-11-08. Xem lại
bằng git: commit trước khi xóa trên `master`, hoặc nhánh `luu-he-thong-cu` (có thêm các thay đổi chưa commit lúc xóa).
`NOTES.md` vẫn giữ cú pháp và phiên bản đã xác minh ở hướng cũ, `deploy/` dựa vào đó.
