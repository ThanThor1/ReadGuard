# ContractGate: cách ly theo từng báo cáo ở tầng đọc (hệ thống thí nghiệm theo SPEC.md)

Đặc tả: [`SPEC.md`](SPEC.md) (v2; mục "Thay đổi so với v1"). Quyết định khi đặc tả chưa rõ: [`DECISIONS.md`](DECISIONS.md).
Kết quả benchmark: [`BAO_CAO_BENCHMARK.md`](BAO_CAO_BENCHMARK.md) (v2, sinh bằng `python -m cg report`), nhật ký các bậc
chạy: [`PILOT.md`](PILOT.md); kết quả v1 giữ ở [`BAO_CAO_BENCHMARK_v1.md`](BAO_CAO_BENCHMARK_v1.md) và `runs_v1/`.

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
```

Benchmark chạy theo 4 bậc có cổng kiểm tra (smoke → pilot → 5 seed → n* seed, SPEC §12.1). `cache/` giữ lô 0 của
`dbgen` và log hai luồng để dùng lại giữa các cấu hình chỉ khác bộ phát hiện (SPEC §10.4); xóa được bất cứ lúc nào.
Lần đo v2 hiện tại: 37 cấu hình × 20 seed (SF 0.1). Báo cáo mở đầu bằng mục "Kết quả chính" (KTC 95% theo cặp seed);
mục 2d đối đầu từng cặp hoàn tác theo sự kiện với loại dòng và với hoàn tác theo cột; so sánh v1–v2 ở cuối `PILOT.md`.
Mục 2e là ablation 2×2 (phép thử giả thuyết × khung nhìn sạch: `pin_only`, `lin_clean`, `hyp_pin`,
`gate_revert_event`); mục 4b và `runs/figures/pareto_tau.png` là đường Pareto theo tau (8 mức, tham số khác mặc định).
Giới hạn: mỗi sự cố được xét riêng, không tổ hợp chéo giả thuyết giữa nhiều sự cố (§17).

## Demo (M7: Iceberg + Trino + Superset)

Chạy lại đúng logic của `cg/` trên hạ tầng thật (SPEC §14). Cần Docker và `.venv-cg` có extra `[trino]`; lần chạy DuckDB
`runs/base_new_value/seed=0` phải có sẵn (`cg run`), vì bước nạp sinh lại chính lần chạy đó và so kết quả với nó.

```bash
uv pip install --python .venv-cg/bin/python -e ".[dev,trino]"
.venv-cg/bin/python -m cg run --config configs/base_new_value.yaml --seed 0     # nếu chưa có runs/base_new_value/seed=0
.venv-cg/bin/python -m cg replay --config-id base_new_value                    # trace.parquet để so quyết định (T3)
deploy/khoi_dong.sh                                    # MinIO, REST catalog, Trino, Superset; đợi mọi container healthy
R=runs/base_new_value/seed=0
.venv-cg/bin/python -m cg load-trino --run $R --reset              # sinh lại lần chạy, nạp 30 lô vào iceberg.cg (tag b<B>)
.venv-cg/bin/python -m cg serve-trino --run $R --reset --until 9   # vòng của ContractGate tới lô 9 (so với DuckDB)
.venv-cg/bin/python deploy/superset/build_dashboard.py             # dashboard http://localhost:18088/superset/dashboard/contractgate/
.venv-cg/bin/python -m cg serve-trino --run $R --next              # từng lô một khi trình bày (load-trino --next tương tự)
.venv-cg/bin/python docs/anh/chup_man_hinh.py                      # ảnh docs/anh/*.png ở lô 9, 12, 20, 25
.venv-cg/bin/python -m pytest -m integration tests/integration     # T2, T3 ở 5 lô đầu (namespace cg_test)
```

Kịch bản trình bày 5 phút: [`docs/KICH_BAN_DEMO.md`](docs/KICH_BAN_DEMO.md). Kết quả nghiệm thu T1–T5 và số đo chi phí:
`PILOT.md` (mục "M7"). Dừng hạ tầng: `cd deploy && docker compose down` (thêm `-v` để xóa dữ liệu).

---

## Hệ thống cũ (đóng băng)

Các folder `contractgate/`, `demo/`, `bench/`, `cdc/`, `spikes/` là hệ thống của hướng cũ (ContractGate trên
Iceberg/Trino với bộ luật dự đoán báo cáo sai, demo Docker, thí nghiệm W0/W1/S/D). Chúng được giữ nguyên để đối chiếu
và không còn được sửa. Hướng dẫn chạy và mô tả đầy đủ: [`contractgate/README.md`](contractgate/README.md); luật làm
việc cũ: tài liệu cũ.
