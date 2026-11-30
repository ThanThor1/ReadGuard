# Thực nghiệm bổ sung v3 của ReadGuard

| Mốc | Commit |
|---|---|
| Kế hoạch v3 (`plan_v3.md`), khóa trước khi chạy bất kỳ cấu hình v3 nào | `be9782f` |
| Mã mô phỏng v3 (`rgx3/`, `run_v3.py`), dùng cho mọi lần mô phỏng | `1893f8e` |
| Mã tính độ đo, bảng, hình và báo cáo | `{{hash_phan_tich}}` |
| Đối chiếu: kế hoạch v2, mã v2 | `03c004f`, `308ea61` |

Mã đo gồm cả thay đổi **chưa commit** "pin theo chuỗi sự cố" trong `cg/` (như v2, `code_state.patch`). Ba cải tiến là
**nguyên mẫu ở tầng thực nghiệm** (`rgx3/`); sản phẩm `cg/` chưa có chúng. Mọi số trong các bảng được chèn tự động từ
`results_v3/tables/`. Trong ngoặc vuông là KTC 95%. Seed 31–60.

## Kiểm tra hồi quy

Mã v3 tắt hết cờ, seed 1–3, bốn cấu hình chính của v2: 24 file, 77 008 dòng, **1 688 560 ô, 0 ô khác** kết quả v2 đã
lưu (không so cột thời gian `proc_s`). Chạy hai lần: trước khi commit mã v3 và trên đúng mã đã commit. Chi tiết:
`results_v3/hoi_quy.csv`. Trước lần hồi quy đầu có chạy test mã (SF 0,01, seed 1000, ngoài dải đánh giá).

## Thay đổi so với kế hoạch

1. **Chặn mẫu số bằng 0 ở E** (quyết định trước mọi lần chạy đánh giá). Chạy thử TLC với seed 1000 thì bộ luật của sản
   phẩm sập (`OverflowError`, `cg/detect/rules.py`): luật đổi đơn vị chia cước cho quãng đường mà không loại chuyến 0
   dặm, trong khi phần dư (`violations`) thì có loại. E dùng lớp con `TlcRules` bỏ dòng mẫu số 0 trước luật này.
   **`cg/` chưa được sửa.**
2. **Chạy thử TLC bằng seed 1000** sau hồi quy, trước khi commit mã, để kiểm mã và đo thời gian. Lần đó đã thấy chế độ
   và sai số của Cảnh báo, ReadGuard, ReadGuard+B trên báo cáo bị chạm, và phần dư 152 dòng của cột cước. Sau đó chỉ
   thêm phần chặn ở mục 1; không đổi tham số, cấu hình lỗi hay luật quyết định.
3. **Phân tích thêm sau khi đã xem kết quả** (mô tả, không dùng để kết luận giả thuyết): bảng mốc `B_moc` (Cảnh báo,
   Loại bỏ, Ngắt lan truyền ở bốn cấu hình của B); tỷ lệ "cặp CLEAN sai > ε / cặp CLEAN"; kiểm lô của sự kiện được A
   đánh dấu ở E; phân rã sai số theo báo cáo khi không chèn lỗi.
4. Không cắt phần nào. Mô phỏng xong lúc 01:17; phần xử lý kết quả bắt đầu muộn vì lệnh chờ của tôi bị lỗi (tự khớp
   chính nó), không ảnh hưởng số liệu.

## Kết quả giả thuyết

### Họ Holm (6 phép)

{{kiem_dinh_holm}}
Cả 6 phép được xác nhận. Hiệu của H-B1 **rất nhỏ** (dưới 0,1 điểm %), xem Bảng B.

### Không kém hơn (ngoài Holm)

{{kiem_dinh_khong_kem_hon}}
Cả 8 phép "xác nhận" nhưng **không mang thông tin**: hiệu bằng 0 ở mọi seed. H-A2: dưới M2 các dòng bị sót không vi phạm
luật nên A không đánh dấu gì (dự đoán đã ghi trong kế hoạch). H-B2: ở k = 1000 và giá trị mới, B không lần nào chọn
WARN_AUTO (0 cặp, Bảng B).

### H-C

{{kiem_dinh_H_C}}
**Xác nhận:** không (cụm, lô) nào vi phạm khi đồng bộ theo nhóm. Cái giá ở Bảng C.

## Bảng A: đánh dấu bổ sung từ phần dư

"Sai dưới nhãn CLEAN" = số cặp CLEAN có δ > ε chia cho **mọi** cặp. "Sự kiện đánh dấu bổ sung" tính trên cả lần chạy.

### M1: sót nhưng luật vẫn thấy

{{A_M1}}
Kết quả này gần như **chắc chắn theo cách dựng**: luật thấy đúng những gì bị xóa khỏi đầu ra bộ phát hiện. Nó chỉ nói
được về bộ phát hiện bị trễ hoặc lỗi đường ống.

### M2: sót mà luật không thấy

{{A_M2}}
{{A_M2_trung_nhau}}
v2+A **trùng hẳn** v2 ở cả sáu cấu hình. Sai không nhãn bằng 0 vì số CLEAN luôn có nhãn, không phải vì số đúng.

Ở đổi đơn vị, M2 mức 50% có sai số và tỷ lệ sai **thấp hơn** mức 100%. Không nên đọc là "sót nhiều thì tốt hơn": các mức
M2 không cùng độ lớn lỗi (phần bị sót là lỗi ×2 thay cho ×1000). Một cách giải thích số học là dòng ×2 còn lại trong
khung nhìn sạch bù cho dòng mới bị loại; **tôi chưa chạy thí nghiệm riêng để kiểm cách giải thích này.**

Mốc của sáu cách ở cùng các mức: `results_v3/tables/A_phu_sau_cach.md`.

## Bảng B: lùi theo độ lệch

{{B}}
Hiệu v2+B − v2:

{{B_hieu}}
Mốc so sánh trên cùng bốn cấu hình (bảng thêm sau):

{{B_moc}}

### Độ nhạy λ

{{B_lambda}}
d_r **không phải** cận trên chắc chắn của sai số thật: ở k = 2, có cặp WARN_AUTO sai quá θ_r.

## Bảng C: nhóm báo cáo

Hai nhóm: `doanh_thu_chiet_khau` (9 báo cáo, gồm hai cụm chồng nhau) và `tra_hang` (3 báo cáo). Hai cụm đầu dùng chung
một nhóm nên cột chi phí của chúng giống nhau.

{{C_theo_cum}}
Trên cả 44 báo cáo:

{{C_tong}}

### Từng thành viên

{{C_thanh_vien}}

## Bảng D: độ lớn lỗi đổi đơn vị

### Oracle (như v2)

{{D}}
![Hình D](figures_v3/hinh_D_theo_k.png)

### Bộ luật của sản phẩm

{{D_bo_luat}}
![Hình D, bộ luật](figures_v3/hinh_D_theo_k_bo_luat.png)

### Mức chắc chắn của sự cố

{{D_muc_chac_chan}}
Ở k = 5, bộ luật ước hệ số bằng cách làm tròn về lũy thừa của 10 (`rules.py::unit_marks`), nên ghi hệ số 10 và mức
`high` dù lỗi thật là ×5.

## Bảng E: sự cố mô phỏng trên NYC TLC

### Báo cáo bị chạm

{{E_bao_cao_bi_cham}}

### Cả 8 báo cáo

{{E_ca_8_bao_cao}}

### Mốc không chèn lỗi

{{E_khong_chen_loi}}

### Phát hiện

{{E_phat_hien}}
Sự cố ở `fare_amount`, `VendorID`, `RatecodeID` mở **cả khi không chèn lỗi** (báo nhầm của luật đơn giá, và thay đổi hợp
lệ trong dữ liệu thật). Dòng "Lần chạy có sự cố ở cột đó" của "Không chèn lỗi" lấy cột `fare_amount`.

### Sự kiện được A đánh dấu

{{E_danh_dau_bo_sung}}
Mỗi seed đúng 820 sự kiện (tổng 5 mẫu: 152+156+178+175+159), và ở mọi lần chạy chúng đều được đánh dấu ngay ở lô 1.
Kiểm trực tiếp trên một mẫu: **152/152 là dòng cước của lô 0**; với bốn mẫu còn lại tôi **suy ra** điều tương tự (ở lô 1
bộ luật đã tự đánh dấu các dòng vi phạm của lô 1), chưa kiểm từng dòng. Phần dư của sản phẩm xét cả lô 0, là dữ liệu mốc
mà bộ luật không bao giờ đánh dấu; vì vậy ở v2 CLEAN trên cột cước bị khóa suốt, còn A mở khóa bằng cách **loại dữ liệu
mốc** khỏi khung nhìn sạch.

## 10 kết quả chính

1. **A dưới M1 làm đúng việc nó được dựng để làm.** Độ cũ về 0 (giá trị mới từ 0,17–0,18; đổi đơn vị từ 0,45–0,46) và
   sai số trung bình về đúng mức phát hiện 100% (0,32% và 0,58%) ở mọi mức. Cái giá: 13–556 sự kiện đánh dấu bổ sung
   mỗi seed; ở giá trị mới 90%, tỷ lệ sai > ε tăng nhẹ (3,97% → 4,10%). Đây là kết quả gần như chắc chắn theo cách dựng.
2. **A vô dụng khi luật không thấy lỗi (M2).** 0 cặp khác v2. H-A2 được xác nhận chỉ vì hai bên trùng nhau.
3. **Nhãn CLEAN không có nghĩa là số đúng trong 1%.** Ngay ở phát hiện 100%, **77,7%** cặp CLEAN (giá trị mới) và
   **46,7%** (đổi đơn vị) có δ > ε; mọi cặp sai > ε của ReadGuard ở hai dạng lỗi này đều là cặp CLEAN. "Sai không nhãn
   = 0" không nói gì về độ đúng.
4. **B có tác dụng đúng hướng nhưng gần như không đáng kể ở λ = 3.** NULL: 1,35% → 1,34%; k = 2: 1,67% → 1,61%.
   ReadGuard vẫn có sai số khoảng 2,6 lần Cảnh báo ở cả hai (0,51% và 0,63%). Ở k = 2 tỷ lệ sai > ε còn tăng (6,34% →
   6,44%). Ở k = 1000 và giá trị mới, B không bao giờ kích hoạt.
5. **Tăng λ không giải quyết được.** λ = 10: sai số NULL 1,12%, k = 2 0,92%, vẫn thua Cảnh báo. Ở k = 2, cặp WARN_AUTO
   vượt θ_r: 6/125 (λ = 3), 105/908 (λ = 10). Ở NULL không cặp nào vượt (0/40, 0/468).
6. **Nhóm báo cáo đưa vi phạm nhất quán về 0** (từ 36,6–44,9% ở cụm bị ảnh hưởng), **nhưng trả giá rõ.** NULL: sai số
   TB 1,35% → 2,16%, can thiệp nhầm 1,09% → 5,45%, độ cũ 0,24 → 0,37 lô. Đổi đơn vị: can thiệp nhầm 0 → 3,58%, sai số
   0,58% → 0,74%. Từng thành viên chịu nặng hơn nhiều: `recent_gross` dưới NULL từ sai số 0 và can thiệp nhầm 0 thành
   11,56% và 44,92%.
7. **ReadGuard chỉ tốt nhất về sai số trung bình khi k ≥ 10** (oracle: 0,58–0,59%, so với Loại bỏ 1,01% và Ngắt lan
   truyền 1,86%). Ở k = 2, ReadGuard (1,61–1,67%) thua Cảnh báo (0,63%) và Loại bỏ (1,01%); ở k = 5 (1,76–1,77%) hơn
   Cảnh báo (2,49%) nhưng thua Loại bỏ. B hầu như không đổi bức tranh; ở oracle v3 trùng v2+B. Với **bộ luật** ở k = 2,
   30/30 seed không phát hiện gì: cả sáu cách như nhau, 7,49% cặp sai không nhãn.
8. **Lỗi giá trị hợp lệ thì không cách nào thấy.** Giá trị mặc định trong miền và dùng lại mã cũ: 0/150 lần phát hiện;
   ReadGuard = Cảnh báo = Ngắt lan truyền, **43,3%** cặp của `ti_le_the` sai > ε mà không có nhãn. Loại bỏ còn tệ hơn
   (65,9%) vì loại dòng theo các sự cố khác. Đây là câu trả lời cho "lỗi trên TPC-H quá dễ nhận". Ngược lại, giá trị
   ngoài miền (−1) thì ReadGuard rất tốt: sai số 0,06%, 0% cặp sai > ε, độ cũ 0 (Ngắt lan truyền 0,22%, độ cũ 1,56 lô).
9. **Đổi đơn vị trên dữ liệu thật: v2 kẹt ở PIN, A gỡ kẹt bằng cách có hại.** v2: CLEAN bị khóa vì dòng lô 0 vi phạm
   luật, báo cáo `gia_moi_dam` có độ cũ 9,19 lô và sai số 21,58% (Loại bỏ 5,22%). v3 đạt 4,95% và độ cũ 0, nhưng tỷ lệ
   cặp sai > ε cao hơn v2 (60,23% so với 45,76%) và can thiệp nhầm 28,11%. **Khi không chèn lỗi**, v2 đúng hoàn toàn trên
   báo cáo này còn v3 làm 21,3% cặp sai > ε, do A loại dữ liệu mốc hợp lệ. Không nên đưa A vào sản phẩm ở dạng hiện tại.
10. **Trên cả 8 báo cáo TLC, ReadGuard thua Cảnh báo về sai số ở mọi dạng lỗi, kể cả khi không có lỗi.** Không chèn lỗi:
    sai số TB 12,54%, 20,39% cặp sai > ε, can thiệp nhầm 20,67%, so với 0 của Cảnh báo. Khoảng 11,7 trong 12,6 điểm sai số
    đến từ `chuyen_theo_hang`: mã hãng mới **hợp lệ** bị bộ luật coi là lỗi chắc chắn, và CLEAN bỏ cả nhóm hãng đó (khi
    chạy này không có người vận hành xác nhận). ReadGuard vẫn tốt hơn Ngắt lan truyền trên cả 8 báo cáo (độ cũ 0,4–1,6
    so với 6,5–6,7 lô; sai số 12,5–15,3% so với 18,7–18,9%).

## Thời gian chạy thực tế

Máy Ryzen 5 6600H, 15 GB RAM.

{{thoi_gian}}
Tính độ đo: khoảng 36 giây (6 tiến trình); dựng bảng và hình: dưới 1 phút. Tổng mô phỏng từ 22:10 đến 01:17, khoảng 3 giờ
7 phút (ước lượng trong kế hoạch: 3–3,5 giờ).

## Giới hạn

- A, B, C được đề xuất sau khi xem v2 và chỉ là nguyên mẫu đánh giá offline; chưa có trong sản phẩm.
- E: mỗi dạng lỗi chỉ chạm 1 trong 8 báo cáo; 5 mẫu chung lịch nên đơn vị thống kê là seed. KTC ở E chỉ phản ánh biến
  thiên theo (S, D) và vị trí lỗi trên một bộ dữ liệu.
- E không có người vận hành xác nhận thay đổi hợp lệ (v2 E9 có).

## Chạy lại

```bash
.venv-cg/bin/python experiments/make_reports_v3.py
.venv-cg/bin/python experiments/run_v3.py regress
.venv-cg/bin/python experiments/run_v3.py sim --jobs 5
.venv-cg/bin/python experiments/run_v3.py metrics
.venv-cg/bin/python experiments/dung_report_v3.py
```
