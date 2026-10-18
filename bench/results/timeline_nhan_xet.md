## Nhận xét (viết tay, SPEC v3)

Mọi số dưới đây lấy từ các bảng ở trên (20 seed, τ = 0,1%); "theo cặp" là hiệu trên cùng seed.

1. **Cấu hình mặc định là cận trên.** Nhãn biết trước, không báo nhầm, không bỏ sót. Mọi cách có cổng (P1, P2, P3…) đều
   có W0 = 0. Khác nhau nằm ở chỗ số sai được hiện **kèm cờ** (P2: W1 = 401,9) hay **bị giữ** (P3: W1 = 0, đổi lại
   S = 276,6 và D = 678,6), và giữ **bao nhiêu báo cáo đúng** (P1: S = 740,0, D = 1 142,0).
2. **So với P1 (giữ cả bảng):** P3 giảm S và D đi 463,4 [425,5; 501,3] báo cáo-lô (63% S của P1), 20/20 seed.
   Trong đó cơ chế giữ theo từng báo cáo (P3b, lineage cột) đã giảm 409,2; **bộ luật thêm 54,2 [50,7; 57,7]** (12% phần
   giảm, tức S của P3b lớn hơn P3 16%), có ý nghĩa (20/20 seed) nhưng **ở mức vừa phải**, đúng như SPEC dự đoán.
3. **So với P2 (gắn cờ):** P3 không hiện số sai nào kể cả có cờ (W1 = 0 so với 401,9), nên Wp thấp hơn 201,0 khi người
   xem bỏ qua cờ một nửa số lần (p = 0,5) và 401,9 khi bỏ qua hết (p = 1). **Giá phải trả:** S = 276,6 và D = 678,6 mà
   P2 không có (P2: S = D = 0). Khi p = 0 (người xem luôn đọc cờ) P3 không hơn P2 về số sai người xem dùng, chỉ thua về S, D.
4. **Nhóm nhất quán:** P3 giữ oan nhiều hơn P3a 49,6 [40,2; 59,0] báo cáo-lô (+22%) để đưa lệch nhóm từ 136,4 về 0.
5. **Không có điểm giao trong khoảng đã quét** cho cả năm tham số, ở cả bốn so sánh (P1 về S, D; P2 về W1, Wp):
   - *Tỉ lệ báo cáo dùng cột bị drift* 10% → 90%: lợi thế về S so với P1 giảm gần tuyến tính 352,8 → 55,2; ngoại suy
     về 0 quanh 100%, tức khi gần như mọi báo cáo đều dùng cột bị drift thì giữ theo từng báo cáo không còn lợi hơn giữ cả
     bảng. Lợi thế so với P2 về W1 tăng theo (31,0 → 257,9).
   - *M* 1 → 15: mọi lợi thế tăng gần tỉ lệ với M (sửa càng chậm, cả giữ cả bảng lẫn gắn cờ càng tốn).
   - *Báo nhầm* 0% → 50%: lợi thế so với P1 tăng (463 → 819) nhưng S của chính P3 tăng gấp gần 5 lần (277 → 1 334):
     một nhãn đổi đơn vị giả trên cột tiền làm bộ luật kết luận Sai cho mọi báo cáo tổng tiền.
   - *Bỏ sót* 0% → 50%: W0 của **mọi** cách có cổng tăng như nhau (0 → 129,2; P0: 401,9): cổng chỉ bảo vệ ở lô có nhãn.
     Lợi thế của P3 so với P1 về S giảm (463 → 325) và so với P2 về W1 giảm (402 → 273), vẫn dương.
   - *Hạn giữ N* ở M = 4: đường cong phẳng, vì người duyệt luôn sửa trước hạn (M < N), không có lần hết hạn nào.
   - *Hạn giữ N khi M = 15* (bổ sung): N là núm đánh đổi. N = 5: P3 hết hạn 169,7 lần, W1 = 1 043,5 (67% của P2),
     S = 344,2. N = 10: W1 = 525,6, S = 674,5. N ≥ 15 (≥ M): không hết hạn, W1 = 0, S = 997,2, D = 2 544,8. Lợi thế so
     với P2 về W1 không về 0 ở N nào trong khoảng, nhưng ở N = 5 chỉ còn 504,1.
6. **Drift chạm một phần lô, bộ phát hiện thật (mục 8.1):** ở 50%, bộ phát hiện bỏ sót 14,1/24 lô drift; W0 của mọi cách
   có cổng là 247,8–249,3 (so với 395,4 của P0), tức chỉ chặn được khoảng 37% số sai. Ở 10%, bỏ sót 23,8/24 lô, các cổng
   gần như không có tác dụng (W0 362,1 so với 364,6). Vi phạm an toàn ở đây **toàn bộ thuộc loại (a) thiếu nhãn**, 0 ca
   loại (b) (xem phần 5 trong `NOTES.md`).
7. **Độ bền theo quy mô:** SF 0,1 (5 seed) cho W0, W1, S gần như SF 0,01 cùng seed (P3: S 265,2 so với 278,4); D giống
   hệt vì D chỉ phụ thuộc vị trí sự kiện, không phụ thuộc dữ liệu.

## Giới hạn của thí nghiệm (giả định có lợi cho ContractGate)

1. **Kết quả mặc định là cận trên:** nhãn biết trước, đúng cột, đúng hệ số, không báo nhầm, không bỏ sót. Bộ phát hiện
   thật (mục 8.1) bỏ sót drift chạm một phần lô (bảng bổ sung). Lỗi kiểu thiếu một phần giá trị ở ít dòng, luật thống kê
   đơn giản khó bắt.
2. **Báo nhầm chỉ ở lô có thay đổi hợp lệ**, với xác suất cố định, và nhãn nhầm luôn là "đổi đơn vị k = 10 trên
   `l_extendedprice`". Bỏ sót mô phỏng bằng cách bỏ **hết** nhãn của lô, không mô phỏng nhãn thiếu một phần cột.
3. **Người duyệt luôn sửa đúng sau đúng M lô**, bản sửa khôi phục 100% dữ liệu, gỡ ghim ngay ở lô sửa. Không có sửa sai,
   sửa thiếu, hay chấp nhận nhầm.
4. **Mọi báo cáo benchmark có chính sách hold** trong bảng chính; cấu hình trộn cho thấy kết quả đổi đáng kể khi một nửa là warn.
5. **Nhóm nhất quán do tôi tự đặt** (5 nhóm, 13 báo cáo), không lấy từ dashboard thật.
6. **Báo cáo và dữ liệu là TPC-H**; báo cáo mẫu do tôi viết. Tỉ lệ báo cáo dùng cột bị drift (71% trong bộ 62 báo cáo)
   quyết định lợi thế của giữ theo từng báo cáo (đường cong 1).
7. **Sự kiện drift không chồng nhau**, mỗi lần một loại; không có drift cấu trúc.
8. **Chi phí bằng nhau cho mọi báo cáo-lô**: W0, W1, S, D không có trọng số theo tầm quan trọng hay mức sai. Wp giả định
   người xem bỏ qua cờ với một tỉ lệ cố định, không đo hành vi thật.
9. **Hạn giữ N chỉ áp cho P3, P3a, P3b**; P1 giữ tới khi sửa (hành vi của công cụ được mô phỏng).
10. **SF 0,01 cho thí nghiệm chính**; không chạy trên hệ thống Iceberg thật. Độ trễ cổng đo khi 11 tiến trình chạy song
    song nên cao hơn khi chạy một mình.
