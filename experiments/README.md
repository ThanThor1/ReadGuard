# Thực nghiệm bản 2

| File | Nội dung |
|---|---|
| `PLAN.md` | Kế hoạch khóa trước khi chạy (commit `03c004f`). Không sửa. |
| `CHANGES.md` | Thay đổi so với kế hoạch |
| `REPORT.md` | Báo cáo: mọi bảng, kết luận H1–H19, bất thường, lỗi đã sửa |
| `muc_4_4_viet_lai.md` | Mục 4.4 viết lại (dựng từ `muc_4_4.mau.md` bằng `dung_muc_4_4.py`; sửa chữ ở bản mẫu) |
| `cau_can_sua.md` | Câu cần sửa ở Tóm tắt, 4.5, 5.1, 5.2 và chỗ liên quan |
| `figures/` | Hình PNG 300 dpi |

```bash
.venv-cg/bin/python experiments/run_all.py --profile quick   # kiểm tra nhanh, ghi vào results_quick/
.venv-cg/bin/python experiments/run_all.py --profile full    # ghi vào results/ (không đưa vào git)
bash experiments/chay_tiep.sh [chay|xem|dung]                # chạy nền, tắt máy rồi chạy tiếp được
.venv-cg/bin/python experiments/step0.py                     # Bước 0: tái tạo bảng cũ
.venv-cg/bin/python experiments/phan_tich_bo_sung.py         # phân tích sau khi xem kết quả
.venv-cg/bin/python experiments/su_kien_moi_lo.py            # số sự kiện mỗi lô theo SF
.venv-cg/bin/python experiments/dung_muc_4_4.py              # dựng lại mục 4.4
```

E9 cần mẫu NYC TLC của demo; không có thì bước `tlc` ghi log và bỏ qua. Mã đo là HEAD cộng `code_state.patch`
nếu phần "pin theo chuỗi sự cố" chưa được commit.
