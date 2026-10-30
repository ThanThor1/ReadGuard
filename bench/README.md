# Thí nghiệm (SPEC mục 13)

Đo **lõi** của ContractGate trên môi trường nhẹ: dữ liệu TPC-H và đáp án tính bằng DuckDB trong bộ nhớ, lõi gọi trực
tiếp (không Iceberg/Trino, không Docker). Chỉ chạy khi bộ luật khớp tag `rules-frozen-v2` (so nội dung bốn file
`core/drift.py`, `lineage.py`, `rules.py`, `profile.py` với tag).

```bash
pip install -e "contractgate[dev]" -e "demo[dev]" -e "bench[dev]"   # cgbench dùng contractgate.core và cgdemo.nguon
python -m cgbench rules                  # 13.1 độ chính xác bộ luật → bench/results/rules_*
python -m cgbench timeline               # 13.2 thí nghiệm dòng thời gian W0/W1/S/D → bench/results/timeline_*
python -m cgbench timeline --seeds 1 2   # thử nhanh
(cd bench && pytest)                     # test bắt buộc của 13.2
```

Kết quả và cách đọc: README gốc (mục "Thí nghiệm và benchmark"), `results/rules_summary.md`, `results/timeline_summary.md`.
