## Nhận xét

1. **Phần lớn lợi ích đến từ cơ chế giữ riêng từng báo cáo, không phải từ bộ luật.** So với P1, P3 giảm S trung bình
   523 báo cáo-lô. Trong đó 457 (87%) đã có ở P3b (giữ riêng từng báo cáo theo lineage cột); bộ luật thêm 66 (13%).
   Hiệu P3b − P3 = 65,9 [58,8; 73,0], 20/20 seed cùng chiều (kiểm định dấu p ≈ 2·10⁻⁶): có ý nghĩa thống kê nhưng nhỏ.
   Tỉ lệ này giữ nguyên ở SF 0,1 (5 seed: cơ chế 426,4, bộ luật 64,0 ở cả hai quy mô).
2. **Nhóm nhất quán có giá:** P3 giữ oan nhiều hơn P3a 67,5 [53,3; 81,6] báo cáo-lô (+16%), đổi lại lệch nhóm từ 184,6
   về 0. Khi trộn chính sách, nhóm vẫn đưa lệch nhóm về 0 (P3a: 159,7) với giá +55 S.
3. **Không có điểm giao trong khoảng đã quét** (drift chạm toàn bộ lô): lợi thế (W+S) của P3 so với P1 dương ở mọi giá trị,
   KTC 95% không chạm 0. Lợi thế giảm gần tuyến tính theo tỉ lệ báo cáo dùng cột bị drift (415 ở 10% → 68 ở 90%), ngoại
   suy chạm 0 quanh 100%; tăng theo M và theo tỉ lệ báo nhầm.
4. **Drift chạm một phần lô là điểm yếu lớn nhất, và nó thuộc về bộ phát hiện, không phải cơ chế giữ:**
   - 50% đơn bị chạm: bộ phát hiện bỏ sót hoàn toàn 1,5/6 sự kiện và 14,1/24 lô drift. W của mọi cách có cổng là
     248–249 so với 395 của P0, tức chỉ chặn được khoảng 37% số sai.
   - 10% đơn bị chạm: bỏ sót 5,8/6 sự kiện, 23,8/24 lô. W của mọi cách có cổng gần bằng P0 (361–362 so với 365), trong
     khi P1, P3, P3b vẫn giữ oan 207–287 (do báo nhầm): **các cổng gần như không có ích mà vẫn có giá**.
   - Ở 50%, P3 có **16,6 vi phạm an toàn** (lần trước 0, vì drift luôn chạm toàn bộ lô). Đã kiểm seed 2: bộ phát hiện chỉ
     gắn nhãn `l_extendedprice` với k = 100 (thật là 1000), bỏ sót `o_totalprice` cũng bị nhân; các báo cáo chỉ dùng
     `o_totalprice` (T04, T09, T13…) được kết luận Không sai theo G1 trong khi thật ra sai. Bộ luật đúng với nhãn nó nhận;
     lỗi là **nhãn thiếu cột**. P2 và P3b cũng có đúng 16,6 vi phạm vì cùng dựa vào nhãn đó.
5. **Báo nhầm làm hại cả P3:** từ 0% lên 50% báo nhầm, S của P3 tăng 277 → 1361 (P1: 740 → 2152). Một nhãn "đổi đơn vị"
   giả trên cột tiền khiến bộ luật kết luận Sai cho mọi báo cáo tổng tiền; ContractGate chỉ giữ ít hơn giữ cả bảng.
6. **Độ bền theo quy mô:** SF 0,1 (5 seed) cho W, S gần như SF 0,01 cùng seed (P3: S 456 so với 469; P1: 946 so với 959);
   kết luận không đổi. KTC ở 5 seed rộng hơn ở 20 seed.

## Đánh đổi giữa P2 (gắn cờ) và P3 (giữ)

Không có bên thắng hẳn; hai cách đổi loại lỗi này lấy loại lỗi khác (cấu hình mặc định, mỗi seed 11 780 báo cáo-lô):

| | P2 Gắn cờ theo lineage | P3 ContractGate |
|---|---|---|
| Người xem thấy số **sai** (kèm cờ) | 401,9 | 0 |
| Người xem thấy **cờ oan** trên số đúng | 478,4 | 0 |
| Người xem thấy **số cũ** khi số mới đúng (S) | 0 | 479,9 |
| Số **sai không cờ** (W) | 0 | 0 |

- P2 hợp với nơi người xem cần số mới ngay và chịu đọc cờ (vận hành theo giờ); rủi ro là số sai vẫn được dùng nếu cờ bị
  bỏ qua, và cờ oan nhiều (54% số cờ là oan) làm người xem quen bỏ qua cờ.
- P3 hợp với nơi số sai có hậu quả (tài chính, báo cáo cho lãnh đạo); giá là 480 báo cáo-lô hiện số cũ (đều có nhãn
  "Tạm giữ, tính đến lô X").
- Cấu hình trộn chính sách cho thấy hai cách kết hợp được theo từng báo cáo: P3 trộn có S 258,8, sai kèm cờ 177,9, cờ oan
  195,4, lệch nhóm 0. Mỗi chủ báo cáo chọn hold hay warn là chọn điểm trên đánh đổi này.

## Giới hạn của thí nghiệm (giả định có lợi cho ContractGate)

1. **Bảng chính dùng drift chạm toàn bộ lô**, nên bộ phát hiện bắt 100% sự kiện và W = 0 cho mọi cách có cổng. Với drift
   một phần (bảng bổ sung), lợi thế về W gần như mất.
2. **Bộ phát hiện chỉ báo nhầm ở lô có thay đổi hợp lệ**, với xác suất cố định, và nhãn nhầm luôn là "đổi đơn vị k = 10
   trên `l_extendedprice`". Báo nhầm thực tế có thể đa dạng hơn.
3. **Người duyệt luôn sửa đúng sau đúng M lô**, bản sửa khôi phục 100% dữ liệu, và mô phỏng gỡ ghim ngay ở lô sửa
   (nên thời gian khôi phục luôn 0). Không có sửa sai, sửa thiếu, hay quên hồ sơ.
4. **Mọi báo cáo benchmark có chính sách hold** trong bảng chính; P2 và P1 không có khái niệm chính sách. Cấu hình trộn
   cho thấy kết quả đổi đáng kể khi một nửa là warn.
5. **Nhóm nhất quán do tôi tự đặt** (`BENCH_GROUPS`, 5 nhóm, 13 báo cáo), không lấy từ dashboard thật. Giá của nhóm (S)
   và lợi ích (lệch nhóm) phụ thuộc trực tiếp vào cách ghép nhóm.
6. **Báo cáo và dữ liệu là TPC-H**: báo cáo mẫu do tôi viết để phủ các phép toán; nhiều truy vấn TPC-H lọc theo ngày
   không chạm lô drift. Tỉ lệ báo cáo dùng cột bị drift (71% trong bộ 62 báo cáo) quyết định lợi thế của giữ riêng
   (đường cong 1).
7. **Sự kiện drift không chồng nhau** (cách nhau ít nhất 17 lô) và mỗi lần chỉ một loại drift; không có drift cấu trúc.
8. **Chi phí bằng nhau cho mọi báo cáo-lô**: W và S đếm số báo cáo-lô, không có trọng số theo tầm quan trọng của báo cáo
   hay mức sai; một số sai lệch 0,2% và một số sai gấp 1000 lần tính như nhau khi vượt τ.
9. **Đáp án là kết quả trên dữ liệu sạch cùng lô**, coi thay đổi hợp lệ là đúng; chỉ số không đo việc người xem có thực sự
   bị đánh lừa hay không.
10. **SF 0,01 cho thí nghiệm chính** (SF 0,1 chỉ kiểm 5 seed ở cấu hình mặc định); không chạy trên hệ thống Iceberg thật.
