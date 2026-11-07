# PILOT.md: nhật ký chạy benchmark v2 theo bậc (SPEC §12.1)

Mỗi bậc có cổng kiểm tra tự động; một kiểm tra không đạt thì dừng ở bậc đó. Kết quả ghi ngay khi xong bậc, kể cả khi
đạt. Cổng được kiểm bằng script đọc đầu ra trong `runs_smoke/` hoặc `runs/` (`incidents.parquet`,
`metrics_summary.csv`, `trace.parquet`, `marking.parquet`); các bất biến §11.5 dùng `invariant_checks` trong
`cg/bench/report.py`.

## Bậc 1: smoke (2026-11-07)

Lệnh: `python -m cg run-all --configs <3 cấu hình> --runs runs_smoke --jobs 3 --sf 0.01 --seeds 1`, rồi
`python -m cg report --runs runs_smoke --out runs_smoke/BAO_CAO_SMOKE.md`. Thời gian: 15 giây (cả replay).

| Kiểm tra | Kết quả |
|---|---|
| Không có lỗi | ĐẠT (3/3 lần chạy "xong", exit 0) |
| Mỗi lần chạy đủ 6 file đầu ra | ĐẠT |
| `report` sinh được file | ĐẠT (`runs_smoke/BAO_CAO_SMOKE.md`, 641 dòng) |
| Mọi sự cố đều đóng | ĐẠT: `l_returnflag@11`, `l_extendedprice@10`, `l_discount@10` đều đóng ở lô 20 = F |

Ghi nhận (không phải điều kiện dừng): ở SF 0.01 drift new_value chỉ có vài sự kiện mỗi lô (sự cố mở ở lô 11 vì lô 10
không có lần trả hàng nào trúng drift). Bất biến §11.5 đạt ở refresh 1 và 3 trên 3 cấu hình.

**Cổng bậc 1: ĐẠT.**
