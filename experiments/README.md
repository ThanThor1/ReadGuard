# Thực nghiệm bản 2

| File | Nội dung |
|---|---|
| `PLAN.md` | Kế hoạch khóa trước khi chạy (commit `03c004f`). Không sửa. |
| `CHANGES.md` | Thay đổi so với kế hoạch |
| `REPORT.md` | Báo cáo: mọi bảng, kết luận H1–H19, bất thường, lỗi đã sửa |
| `figures/` | Hình PNG 300 dpi |

```bash
.venv-cg/bin/python experiments/run_all.py --profile quick   # kiểm tra nhanh, ghi vào results_quick/
.venv-cg/bin/python experiments/run_all.py --profile full    # ghi vào results/ (không đưa vào git)
bash experiments/chay_tiep.sh [chay|xem|dung]                # chạy nền, tắt máy rồi chạy tiếp được
.venv-cg/bin/python experiments/step0.py                     # Bước 0: tái tạo bảng cũ
.venv-cg/bin/python experiments/phan_tich_bo_sung.py         # phân tích sau khi xem kết quả
.venv-cg/bin/python experiments/su_kien_moi_lo.py            # số sự kiện mỗi lô theo SF
```

E9 cần mẫu NYC TLC của demo; không có thì bước `tlc` ghi log và bỏ qua. Mã đo là HEAD cộng `code_state.patch`
nếu phần "pin theo chuỗi sự cố" chưa được commit.
