# Kịch bản quay video demo ReadGuard: giá ghi gấp 1.000 lần, phát hiện bằng Great Expectations (khoảng 7 phút)

Video quay màn hình kèm lời nói. Mỗi cảnh có hai phần: **Làm** (thao tác trên màn hình) và **Nói** (lời đọc). Chỗ nào
phải chờ máy chạy thì ghi **[CẮT]**: dừng quay hoặc cắt đoạn chờ khi dựng video.

Mọi con số dưới đây đo trên chính đường ống ngày 2026-12-14, bộ phát hiện Great Expectations, SF 0,1, seed 0, ở lô 10;
đo lại ngày 2026-12-17 với bộ phát hiện chạy luật SQL (UnexpectedRowsExpectation), ra đúng các số này.
Chạy lại sẽ ra đúng các số này.

| Báo cáo | Không có ReadGuard | Đáp án | ReadGuard hiện |
|---|---|---|---|
| Doanh thu thực thu | 38.597.070.238 (**+149,29%**) | 15.482.811.523 | 15.462.102.669 (**−0,13%**), loại dòng nghi lỗi |
| Q6 (doanh thu từ chiết khấu) | 14.862.981 (**+27,21%**) | 11.683.791 | 11.683.972, khớp đáp án |
| Doanh thu theo phương thức giao hàng | +100% đến +136% mỗi nhóm | | lệch khoảng −0,1% mỗi nhóm |
| Giá dòng hàng thấp nhất | 851,34 | 851,34 | 851,34, vẫn hiện số mới (PASS) |
| Tổng giá trị đơn hàng, Tỷ lệ dòng hàng bị trả, Số dòng hàng theo cờ trả hàng | đúng | | để yên (FULL) |

Great Expectations đánh dấu **697 dòng nghi lỗi** ở lô 10, mức chắc chắn **high**.

---

## Chuẩn bị trước khi bấm quay

1. **RAM:** chỉ mở **một** trình duyệt. Đóng hẳn trình duyệt còn lại (lúc kiểm tra, Chrome và Brave mở cùng lúc chiếm
   khoảng 3 GB). Đóng OnlyOffice. Demo đã dùng khoảng 5,5 GB.
2. **Bật demo** nếu đang tắt: `demo/deploy/khoi_dong.sh`, đợi dòng "Tất cả healthy".
3. **Đưa về lô 9:** mở http://localhost:18095/. Ở thẻ **Kịch bản lỗi**: chọn **Giá ghi gấp 1.000 lần**, ô lô để **9**,
   bấm **↺ Đặt lại và chạy**, bấm OK. Đợi nhật ký cuối trang báo "Xong: Đặt lại đường ống (Giá ghi gấp 1.000 lần) rồi
   ghi tới lô 9" (khoảng 3 phút).
4. **Mở ba tab theo thứ tự:**
   - Tab 1, Dashboard: http://localhost:18088/superset/dashboard/readguard-duong-ong/ (đăng nhập `admin` / `admin`)
   - Tab 2, Trang điều khiển: http://localhost:18095/
   - Tab 3, Trang quản trị ReadGuard: http://localhost:18090/
5. Ở mỗi tab bấm **Ctrl +** hai lần (khoảng 125%) để chữ đọc được trong video. Bật chế độ toàn màn hình (F11).
6. Thử micro. Tắt thông báo hệ thống (Không làm phiền) để không bị bật thông báo giữa video.

---

## Cảnh 1: bài toán (khoảng 40 giây). Tab 1, Dashboard

**Làm:** bấm F5. Rê chuột chậm vào ô **Doanh thu thực thu** (khoảng 15 tỷ), rồi dọc theo đường doanh thu theo ngày.

**Nói:**
> "Đây là dashboard kinh doanh của một công ty bán hàng, cập nhật đến ngày 11/08. Dữ liệu chạy trên một đường ống
> thật: hệ thống bán hàng ghi vào Postgres, Debezium bắt từng thay đổi và đưa vào kho dữ liệu Iceberg, rồi các báo cáo
> đọc từ kho qua Trino và hiện lên Superset. Doanh thu đang ổn định quanh 15 tỷ.
> Công ty này, như rất nhiều công ty Việt Nam, lưu giá theo **nghìn đồng**: trong cơ sở dữ liệu, 150 nghĩa là 150
> nghìn. Đơn vị không nằm trong dữ liệu, nó chỉ là quy ước mọi người ngầm hiểu.
> Câu hỏi của đề tài là: **khi hệ thống nguồn ghi sai nghĩa của dữ liệu, các con số trên dashboard này sẽ ra sao?**"

## Cảnh 2: lỗi xảy ra (khoảng 1 phút). Tab 2, Trang điều khiển

**Làm:** bấm **▶ Ghi lô tiếp theo (lô 10)**.

**Nói (trong lúc lô chạy):**
> "Sáng 12/08, công ty đưa vào dùng phiên bản mới của ứng dụng bán hàng, có kết nối với một sàn thương mại điện tử.
> Sàn trả số tiền theo **đồng**, còn lập trình viên quên chia cho 1.000. Thế là từ hôm nay, giá của mọi dòng hàng mới
> bị ghi to gấp 1.000 lần.
> Điều nguy hiểm là **không có gì báo lỗi**. Giá vẫn là số, không rỗng, không âm, cơ sở dữ liệu nhận hết. Lỗi này chỉ
> sai về **nghĩa**. Người ta gọi đó là semantic drift: dữ liệu vẫn đúng hình thức nhưng đã đổi ý nghĩa."

**[CẮT]** khi lô đang chạy, nếu lâu quá 20 giây.

**Làm:** khi ô **3 · Cổng đọc** sang lô 10, kéo xuống bảng **"Báo cáo ở lô 10: ReadGuard hiện gì"**. Chỉ dòng
**Doanh thu thực thu**, rê chuột qua ba cột từ phải sang trái: Đáp án → Không làm gì → ReadGuard hiện.

**Nói:**
> "Cột 'Đáp án' là con số đúng, tính từ dữ liệu không có lỗi: **15,48 tỷ**. Cột 'Không làm gì' là số dashboard sẽ
> hiện nếu không có ReadGuard: **38,6 tỷ, sai 149%**. Sáng mai ban giám đốc sẽ đọc thấy doanh thu tăng gấp rưỡi.
> Cột ReadGuard hiện **15,46 tỷ, chỉ lệch 0,13%**. Bây giờ ta xem ReadGuard làm điều đó như thế nào."

## Cảnh 3: Great Expectations phát hiện lỗi (khoảng 1 phút 20). Tab 3, Trang quản trị

**Làm:** bấm F5. Chỉ vào nhãn **"Bộ phát hiện: Great Expectations"** ở đầu trang, rồi bốn ô: Lô hiện tại 10, Sự cố
đang mở 1, Báo cáo hiện số mới 4, Báo cáo đang được bảo vệ 3.

**Nói:**
> "Phần phát hiện lỗi, em dùng **Great Expectations**, một công cụ kiểm tra chất lượng dữ liệu mã nguồn mở rất phổ
> biến. Cách làm của nó là **khai báo luật**: mỗi 'expectation' là một điều dữ liệu phải thỏa mãn."

**Làm:** ở khung sự cố đang mở, bấm vào sự cố **l_extendedprice** để mở trang sự cố. Chỉ lần lượt các dòng: **Kiểu
lỗi: đổi đơn vị (chắc chắn: high)**, **Luật đã báo lỗi: UnexpectedRowsExpectation (Great Expectations), luật SQL rows**, **Dòng nghi lỗi hiện tại:
697**.

**Nói:**
> "Nhưng nếu chỉ đặt luật 'giá không được quá X' thì không dùng được: một dòng hàng 15 triệu có thể là thật, vì khách
> mua nhiều món đắt. Nên đội dữ liệu viết luật bằng một câu SQL: với mỗi dòng, tính tỉ số **giá trên dòng, chia số
> lượng, chia giá chuẩn của chính sản phẩm đó** (giá chuẩn cũng do đội dữ liệu khai báo, lấy từ ngày đầu). Dòng bình
> thường có tỉ số bằng 1; câu SQL trả về những dòng có tỉ số từ 5 trở lên. Great Expectations chạy câu SQL đó: trả về
> dòng nào thì dòng đó vi phạm. Luật nằm trong file cấu hình, không nằm trong code của ReadGuard.
> Ở lô 10, có **697 dòng** có tỉ số khoảng **1.000**. Great Expectations chỉ ra đúng từng dòng đó, và vì tỉ số tròn
> 1.000, ReadGuard đoán được luôn đây là lỗi đổi đơn vị, với mức chắc chắn cao."

**Làm:** bấm **← Trang chính**.

**Nói (câu chuyển, quan trọng):**
> "Đến đây, cách dùng thông thường của Great Expectations là: kiểm tra thất bại thì **dừng cả đường ống**. Toàn bộ
> dashboard đứng lại, kể cả những báo cáo không hề dính lỗi. Đề tài của em làm khác: Great Expectations chỉ là đôi mắt
> phát hiện; còn ReadGuard quyết định **cho từng báo cáo một**."

## Cảnh 4: ba cách đối xử với ba nhóm báo cáo (khoảng 1 phút 40). Tab 3

**Làm:** kéo xuống bảng báo cáo.

1. **Làm:** chỉ ba dòng **Tổng giá trị đơn hàng, Tỷ lệ dòng hàng bị trả, Số dòng hàng theo cờ trả hàng** (Bình thường).

   **Nói:**
   > "Ba báo cáo này không đọc cột giá dòng hàng, nên ReadGuard để yên, vẫn hiện số mới. Nếu dừng cả đường ống, chúng
   > đã đứng lại vô ích."

2. **Làm:** chỉ dòng **Giá dòng hàng thấp nhất**, bấm **Chi tiết**.

   **Nói:**
   > "Báo cáo này **có** đọc đúng cột bị lỗi. ReadGuard thử các cách hiểu giá trị lỗi: hoặc giá ghi là đúng, hoặc
   > phải chia 1.000. Cách nào cũng cho cùng một giá thấp nhất, 851, vì lỗi làm giá to lên chứ không nhỏ đi. Kết quả
   > không phụ thuộc vào lỗi, nên vẫn hiện số mới. ReadGuard không chặn chỉ vì báo cáo chạm vào cột lỗi; nó chặn khi
   > con số thật sự bị ảnh hưởng."

   **Làm:** bấm **Back**.

3. **Làm:** chỉ ba dòng **Doanh thu thực thu, Q6, Doanh thu theo phương thức giao hàng** (Đã loại dòng nghi lỗi). Bấm
   **Chi tiết** ở Doanh thu thực thu.

   **Nói:**
   > "Với doanh thu thì khác: hiểu theo cách này ra 15 tỷ, cách kia ra 38 tỷ. Con số phụ thuộc vào lỗi. Vì Great
   > Expectations chỉ ra được chính xác 697 dòng sai, ReadGuard tính báo cáo trên dữ liệu **như thể các thao tác ghi sai
   > chưa từng xảy ra**. Mất 697 dòng trong khoảng 600 nghìn dòng, nên số chỉ lệch 0,13% thay vì 149%."

   **Làm:** bấm **Back**.

**Nói (chốt cảnh):**
> "Cùng một lỗi, bảy báo cáo, ba cách đối xử: để yên, vẫn hiện số mới, và loại dòng nghi lỗi. Mỗi báo cáo được bảo vệ
> đúng bằng mức nó bị ảnh hưởng."

## Cảnh 5: người xem dashboard thấy gì (khoảng 50 giây)

**Làm, Tab 2:** nhập **20** vào ô "Chạy liền tới lô", bấm **Chạy**. Chuyển ngay sang Tab 1, bấm F5.

**Nói:**
> "Người xem dashboard không cần biết gì về kỹ thuật. Doanh thu vẫn quanh 15 tỷ, đường xu hướng không vọt lên. Dải
> trên cùng báo dữ liệu nguồn đang có vấn đề ở cột giá, và bảng 'Danh mục báo cáo' ghi rõ báo cáo nào là số mới, báo
> cáo nào đã loại dòng nghi lỗi. **Không có con số sai nào tới tay người đọc mà không được đánh dấu.**"

**[CẮT]** đoạn chờ chạy tới lô 20, khoảng 3 phút. Đợi nhật ký ở Tab 2 báo "Xong: Ghi tới lô 20".

## Cảnh 6: quay về bản cũ, sửa dữ liệu, tự hồi phục (khoảng 50 giây). Tab 2 rồi Tab 3

**Làm, Tab 2:** chỉ thanh lô 0 → 30: vùng đỏ là lô 10–14, ô xanh là lô 20.

**Nói:**
> "Câu chuyện tiếp diễn đúng như ngoài đời. Ngày 17/08, lô 15, kế toán thấy doanh thu vô lý và công ty quay về phiên
> bản cũ. Dòng mới được ghi đúng trở lại, nhưng năm ngày dữ liệu sai vẫn nằm trong kho. Mỗi lô, ReadGuard kiểm lại
> cả bảng theo đúng luật đó, vẫn thấy các dòng sai cũ, nên sự cố chưa đóng và các báo cáo doanh thu tiếp tục được bảo
> vệ. Ngày 22/08, lô 20, đội nguồn chạy script sửa
> lại giá."

**Làm, Tab 3:** bấm F5. Chỉ ô Sự cố đang mở = 0 và cả bảy báo cáo Bình thường.

**Nói:**
> "Khi không còn dòng nào vi phạm luật, sự cố tự đóng và cả bảy báo cáo trở lại bình thường. Từ đầu đến cuối,
> không ai phải dừng đường ống hay sửa tay một con số nào."

## Kết (khoảng 30 giây)

**Làm:** để màn hình ở Tab 3, hoặc chuyển sang slide kết.

**Nói:**
> "Tóm lại: Great Expectations cho biết dữ liệu nào sai. ReadGuard nằm ở tầng đọc và quyết định cho **từng báo cáo**:
> báo cáo không bị ảnh hưởng thì để yên; báo cáo chạm vào lỗi mà kết quả không đổi thì vẫn hiện số mới; báo cáo bị
> ảnh hưởng thật thì loại đúng các dòng nghi lỗi; còn khi không biết chắc dòng nào sai thì tạm giữ con số an toàn gần
> nhất. Nhờ vậy, lỗi ở nguồn không làm sai báo cáo, mà cũng không làm cả hệ thống đứng lại. Em cảm ơn đã theo dõi."

---

## Mẹo quay

- Nói chậm hơn bình thường một chút; rê chuột tới đâu thì nói tới đó.
- Quay từng cảnh thành một đoạn riêng, sai thì quay lại đúng cảnh đó. Muốn quay lại từ đầu: làm lại bước 3 của phần
  Chuẩn bị.
- Khi đang có việc chạy, các nút ở Tab 2 bị khóa: đợi nhật ký báo "Xong" rồi mới bấm tiếp.
- Trang quản trị tự làm mới 30 giây một lần; muốn thấy ngay thì bấm F5.

## Nếu người xem hỏi (để trả lời trong phần hỏi đáp, không đưa vào video)

- **"Great Expectations tự học được luật này à?"** Không. Expectation là luật khai báo. Luật ở đây là câu SQL do đội
  dữ liệu viết trong file cấu hình `readguard.yaml` (khối `checks`): cả bảng giá chuẩn lấy từ ngày đầu lẫn tỉ số đều nằm
  trong SQL. Great Expectations chạy câu SQL bằng `UnexpectedRowsExpectation`; ReadGuard chỉ nhận kết quả (dòng nào
  vi phạm) để quyết định cho từng báo cáo.
  Muốn đổi luật thì sửa file cấu hình `readguard.yaml`, không sửa mã.
- **"Không dùng Great Expectations thì sao?"** Great Expectations chỉ chạy luật và trả dòng vi phạm. Quyết định độ chắc
  chắn và cách hiện số nằm trong ReadGuard, chung cho mọi công cụ. Cùng luật đó chạy thẳng bằng SQL trên DuckDB
  (`detector: sql`) cho kết quả giống hệt; công cụ khác chỉ cần một lớp chạy luật mới.
- **"Lỗi nhỏ hơn thì sao, ví dụ giá gồm thêm VAT 10%?"** Tỉ số chỉ là 1,1, dưới ngưỡng 5, nên không chỉ ra được dòng
  nào sai. ReadGuard chỉ thấy giá trung bình cả lô cao bất thường hai lô liền, và tạm giữ số cũ cho các báo cáo đọc
  cột giá (luật SQL `lot`, cũng chạy bằng Great Expectations). Đây là giới hạn đã biết: phát hiện muộn một lô, và cảnh báo tắt khi nguồn ngừng ghi sai dù dòng sai cũ vẫn
  còn.
- **"Bỏ dòng nghi lỗi thì số có còn đúng không?"** Không tuyệt đối: lệch 0,13% vì các dòng bị bỏ là giao dịch thật.
  Nhưng 0,13% có đánh dấu rõ, so với 149% mà không ai biết. Khi nguồn sửa xong, số đúng hoàn toàn.
- **"Dữ liệu có thật không?"** Đường ống là thật, chạy trong Docker. Dữ liệu sinh theo chuẩn TPC-H, lỗi được bơm có
  chủ đích để biết đáp án đúng.
