# Kịch bản demo ReadGuard: giá ghi gấp 1.000 lần (khoảng 10 phút)

Demo chạy trên đường ống thật: Postgres → Debezium → Iceberg → ReadGuard → Superset, với 7 báo cáo. Lô B ứng với ngày
02/08/1998 cộng B ngày: lô 9 là 11/08, lô 10 là 12/08, lô 15 là 17/08, lô 20 là 22/08/1998.

## Câu chuyện nền: vì sao giá bị ghi gấp 1.000 lần

Đọc kỹ phần này trước buổi demo để kể tự nhiên. Nó cũng là câu trả lời khi hội đồng hỏi "lỗi này có thật không".

**1. Công ty lưu giá theo nghìn đồng.** Ở Việt Nam đây là thói quen rất phổ biến: bảng giá, phần mềm kế toán, báo cáo
tài chính hay ghi "đơn vị: nghìn đồng". Trong cơ sở dữ liệu bán hàng, cột giá dòng hàng ghi `150` nghĩa là 150.000
đồng. Đơn vị không nằm trong dữ liệu; nó chỉ là một quy ước mà mọi người trong công ty đều ngầm hiểu.

**2. Ngày 12/08 (lô 10), công ty đưa vào dùng phiên bản mới của ứng dụng bán hàng.** Phiên bản này kết nối thêm một
kênh bán mới (sàn thương mại điện tử, cổng thanh toán). Các hệ thống bên ngoài này trả số tiền theo **đồng**, vì tiền
Việt không có phần lẻ. Lập trình viên đưa thẳng số tiền đó vào cột giá mà quên chia 1.000. Từ đây, mọi dòng hàng do
phiên bản mới ghi hoặc sửa đều có giá `150000` thay vì `150`.

**3. Không có lớp kiểm tra nào ở nguồn bắt được lỗi.** Kiểu dữ liệu vẫn đúng (vẫn là số), không rỗng, không âm, khóa
vẫn hợp lệ. Cơ sở dữ liệu nhận hết. Test của phiên bản mới chạy trên vài đơn hàng mẫu nên không ai để ý. Lỗi chỉ sai
về **nghĩa**, mà nghĩa thì chỉ người đọc báo cáo mới thấy, và thường là thấy quá muộn.

**4. Ngày 17/08 (lô 15), công ty quay về phiên bản cũ.** Bộ phận kế toán thấy doanh thu vô lý nên báo lên. Từ lô 15,
dòng mới được ghi đúng trở lại. Nhưng **các dòng đã ghi sai trong năm ngày vẫn nằm nguyên trong dữ liệu**: quay về bản
cũ chỉ chặn lỗi mới, không sửa được lỗi cũ.

**5. Ngày 22/08 (lô 20), đội nguồn chạy script sửa dữ liệu**, chia lại giá của các dòng đã ghi sai cho 1.000. Từ đây dữ
liệu sạch hoàn toàn.

**Vì sao chuyện này đáng tin:**
- Lỗi đơn vị là loại lỗi kinh điển. Ví dụ nổi tiếng nhất là tàu Mars Climate Orbiter của NASA bị mất năm 1999: một
  bên tính theo đơn vị Anh (pound-force), bên kia hiểu là đơn vị mét (newton).
- Trong thanh toán điện tử, nhiều API tính tiền theo đơn vị nhỏ nhất của tiền tệ: Stripe dùng cent cho USD và đồng cho
  VND. Nhầm giữa "đồng" và "nghìn đồng", hay giữa "đô" và "cent", là lỗi tích hợp rất hay gặp.
- Diễn biến "phát hành lỗi → quay về bản cũ → chạy script sửa dữ liệu" là quy trình xử lý sự cố bình thường của các
  đội phần mềm.

**Vì sao ReadGuard nhận ra đúng dòng nào sai:** bộ phát hiện so giá mỗi đơn vị hàng với giá niêm yết của chính sản phẩm
đó trong danh mục. Dòng nào có giá cao gấp đúng khoảng 1.000 lần giá niêm yết thì gần như chắc chắn là lỗi đơn vị. Vì
vậy nó chỉ ra được chính xác từng dòng.

---

## Điều demo cần chứng minh

ReadGuard không chặn cả hệ thống, cũng không để số sai lọt ra. Nó xét **từng báo cáo**. Số đo trên chính đường ống ngày
2026-12-08, SF 0,1, seed 0, ở lô 10:

| Cách đối xử | Báo cáo | Vì sao | Không có ReadGuard | Có ReadGuard |
|---|---|---|---|---|
| Để yên (FULL) | Tổng giá trị đơn hàng; Tỷ lệ dòng hàng bị trả; Số dòng hàng theo cờ trả hàng | Không đọc cột giá dòng hàng | đúng | đúng |
| Vẫn hiện số mới (PASS) | Giá dòng hàng thấp nhất | Có đọc cột giá, nhưng giá to lên không làm đổi giá thấp nhất | đúng | đúng |
| Loại dòng nghi lỗi (CLEAN) | Doanh thu thực thu; Q6; Doanh thu theo phương thức giao hàng | Giá ×1000 làm doanh thu sai rất lớn | Doanh thu thực thu **+149%** (38,6 tỷ thay vì 15,5 tỷ); Q6 **+27%** | Doanh thu thực thu lệch 0,13%; Q6 khớp đáp án |

---

## Chuẩn bị (trước giờ demo, không tính giờ)

1. Bật hạ tầng: `demo/deploy/khoi_dong.sh`. Đợi dòng "Tất cả healthy".
2. Chỉ mở **một** trình duyệt và đóng các tab không cần. Máy có 14,6 GB RAM, demo đã dùng khoảng 5 GB.
3. Mở trang điều khiển http://localhost:18095/. Ở thẻ **Kịch bản lỗi**:
   - chọn **Giá ghi gấp 1.000 lần**;
   - ô "rồi chạy tới lô" để **9**;
   - bấm **↺ Đặt lại và chạy**, rồi bấm OK ở hộp xác nhận.

   Mất khoảng 3–4 phút. Xong khi nhật ký cuối trang báo "Xong: Đặt lại đường ống (Giá ghi gấp 1.000 lần) rồi ghi tới
   lô 9". Dashboard Superset được tự dựng lại.
4. Mở ba tab, theo thứ tự từ trái sang phải:
   - **Tab 1, Dashboard:** http://localhost:18088/superset/dashboard/readguard-duong-ong/ (đăng nhập `admin` / `admin`)
   - **Tab 2, Trang điều khiển:** http://localhost:18095/
   - **Tab 3, Trang quản trị:** http://localhost:18090/
5. Ở mỗi tab bấm **Ctrl +** hai lần (phóng to khoảng 125%).

Mỗi lô mất khoảng 10–20 giây.

---

## Cảnh 1: bài toán (1 phút). Tab 1, Dashboard

**Làm:** bấm F5. Chỉ vào ô **Doanh thu thực thu** (khoảng 15 tỷ), rồi chỉ biểu đồ doanh thu theo ngày (đường đi ngang).

**Nói:**
> "Đây là dashboard kinh doanh của một công ty, số liệu cập nhật đến 11/08/1998. Dữ liệu đi từ hệ thống bán hàng, tức
> Postgres, qua CDC vào kho Iceberg, rồi các báo cáo đọc từ kho. Doanh thu đang ổn định quanh 15 tỷ.
> Công ty này, như nhiều công ty Việt Nam, lưu giá theo **nghìn đồng**: trong cơ sở dữ liệu, 150 nghĩa là 150 nghìn.
> Câu hỏi của đề tài: **khi hệ thống nguồn ghi sai, những con số này sẽ ra sao?**"

## Cảnh 2: lỗi xảy ra (1 phút 30). Tab 2, Trang điều khiển

**Làm:** bấm **▶ Ghi lô tiếp theo (lô 10)**. Trong lúc chờ khoảng 20 giây, lần lượt chỉ bốn ô của khung "Đường đi
của một lô": 1 · OLTP → 2 · CDC → 3 · Cổng đọc → 4 · Hiển thị.

**Nói:**
> "Lô này đi qua đường ống thật: ứng dụng ghi vào Postgres, Debezium bắt thay đổi và nạp vào Iceberg, ReadGuard kiểm
> tra, rồi Superset hiển thị.
> Sáng 12/08, công ty đưa vào dùng phiên bản mới của ứng dụng bán hàng, có kết nối với một sàn thương mại điện tử. Sàn
> trả giá theo **đồng**, lập trình viên quên chia 1.000, nên từ hôm nay mọi giá mới bị ghi to gấp 1.000 lần. Cơ sở dữ
> liệu không báo lỗi gì: kiểu dữ liệu vẫn đúng, chỉ có **nghĩa** là sai."

**Làm:** khi ô **3 · Cổng đọc** sang lô 10, kéo xuống bảng **"Báo cáo ở lô 10: ReadGuard hiện gì"**. Chỉ dòng
**Doanh thu thực thu**, đọc lần lượt ba cột.

**Nói:**
> "Đây là bằng chứng quan trọng nhất. Cột 'Không làm gì' là số dashboard sẽ hiện nếu không có ReadGuard: khoảng
> **38,6 tỷ**, gấp 2,5 lần thực tế. Cột 'Đáp án' là số đúng, tính từ dữ liệu không có lỗi: **15,5 tỷ**. ReadGuard
> hiện **15,46 tỷ**, lệch 0,13%. Không có ReadGuard, sáng mai ban giám đốc đọc thấy doanh thu tăng 149% và có thể
> quyết định sai dựa trên con số đó."

Chỉ thêm dòng **Q6**: không làm gì lệch 27%, ReadGuard khớp đáp án.

## Cảnh 3: ba cách đối xử (2 phút 30). Tab 3, Trang quản trị

**Làm:** bấm F5 (trang chỉ tự làm mới 30 giây một lần). Chỉ bốn ô đầu trang: Lô hiện tại 10, Sự cố đang mở 1, Báo
cáo hiện số mới 4, Báo cáo đang được bảo vệ 3.

**Nói:**
> "ReadGuard thấy cột giá có thay đổi bất thường: nó so giá từng dòng với giá niêm yết của sản phẩm, và thấy nhiều dòng
> đắt gấp đúng khoảng 1.000 lần. Nó **không chặn cả hệ thống**. Nó xét **từng báo cáo một**."

**Làm:** kéo xuống bảng báo cáo, đi qua ba nhóm.

1. **Tổng giá trị đơn hàng, Tỷ lệ dòng hàng bị trả, Số dòng hàng theo cờ trả hàng** (Bình thường):
   > "Ba báo cáo này không đọc cột giá dòng hàng, nên vẫn hiện số mới. Một hệ thống kiểu 'có lỗi là dừng hết' sẽ làm
   > chúng đứng lại vô ích."
2. **Giá dòng hàng thấp nhất.** Bấm **Chi tiết**:
   > "Báo cáo này **có** đọc đúng cột bị lỗi. ReadGuard thử mọi cách hiểu dữ liệu lỗi: giá đúng, giá chia 1.000, bỏ
   > dòng đó. Cách nào cũng cho cùng một giá thấp nhất, vì giá bị to lên chứ không nhỏ đi. Nên báo cáo vẫn hiện số
   > mới. ReadGuard không chặn chỉ vì báo cáo chạm vào cột lỗi, mà vì kết quả có thật sự bị ảnh hưởng hay không."

   Bấm **Back** trên trình duyệt.
3. **Doanh thu thực thu, Q6, Doanh thu theo phương thức giao hàng.** Bấm **Chi tiết** ở Doanh thu thực thu:
   > "Với báo cáo doanh thu, các cách hiểu cho kết quả khác nhau rất xa. Bộ phát hiện biết chính xác dòng nào bị ghi
   > sai, nên ReadGuard bỏ đúng những dòng đó và tính trên phần còn lại. Mất vài trăm dòng trong khoảng 600 nghìn, nên
   > số chỉ lệch 0,13% thay vì 149%."

   Bấm **Back**.

**Chốt:**
> "Cùng một lỗi, mỗi báo cáo được đối xử theo đúng mức nó bị ảnh hưởng."

## Cảnh 4: người dùng cuối thấy gì (1 phút 30)

**Làm, ở Tab 2:** ở dòng nút ghi lô, nhập **20** vào ô "Chạy liền tới lô", bấm **Chạy**. Chuyển tab ngay, không cần
chờ (chạy ngầm khoảng 3 phút).

**Làm, ở Tab 1:** bấm F5.

**Nói:**
> "Người xem dashboard không cần biết kỹ thuật. Doanh thu vẫn quanh 15 tỷ, đường xu hướng không vọt lên. Dải trên cùng
> báo dữ liệu nguồn đang có vấn đề ở cột giá. Bảng 'Danh mục báo cáo' ghi rõ báo cáo nào là số mới bình thường, báo cáo
> nào đã loại bao nhiêu dòng nghi lỗi. **Không có con số sai nào lọt ra mà không được đánh dấu.**"

## Cảnh 5: quay về bản cũ, rồi sửa dữ liệu (1 phút 30). Tab 2

**Làm:** chỉ thanh lô 0 → 30: vùng đỏ là lô 10–14, ô xanh là lô 20.

**Nói:**
> "Ngày 17/08, tức lô 15, kế toán báo doanh thu vô lý và công ty quay về phiên bản cũ. Từ đó dòng mới ghi đúng trở
> lại. Nhưng năm ngày dữ liệu sai vẫn còn nằm trong kho, nên sự cố chưa đóng và ReadGuard vẫn tiếp tục bảo vệ các báo
> cáo doanh thu. Ngày 22/08, lô 20, đội nguồn chạy script sửa lại các dòng sai. Suốt thời gian đó, không ai phải bấm
> dừng hay khởi động lại gì."

**Làm:** khi nhật ký báo "Xong: Ghi tới lô 20", sang Tab 3 bấm F5, rồi Tab 1 bấm F5.

**Nói:**
> "Tới lô 20 dữ liệu sạch, sự cố tự đóng, cả bảy báo cáo trở lại bình thường mà không cần người can thiệp."

Nếu chưa tới lô 20 mà đã hết giờ: nói ý này bằng lời rồi sang Cảnh 6.

## Cảnh 6: ai quyết định "lệch bao nhiêu thì được" (1 phút 30). Tab 3

Làm sau Cảnh 5, khi sự cố đã đóng, để thay đổi ở đây không làm đổi các con số khán giả vừa xem.

**Làm:** chỉ cột **Mức lệch cho phép** (đang 0% cho mọi báo cáo). Bấm **Đổi** ở dòng **Doanh thu thực thu**.

**Nói:**
> "Mức lệch chấp nhận được là quyết định nghiệp vụ, nên người chọn là chủ báo cáo chứ không phải kỹ sư dữ liệu. Họ
> không cần sửa file cấu hình, chỉ cần vào trang này."

**Làm:** chỉ bảng **"Chọn mức lệch chấp nhận được"** và ba cột: *Số lô vẫn hiện số mới*, *Số lô được bảo vệ*, *Lệch
lớn nhất người xem có thể gặp*.

**Nói:**
> "Mỗi dòng cho biết, nếu dùng mức này ở các lô có sự cố vừa qua, thì bao nhiêu lô vẫn hiện số mới, bao nhiêu lô được
> bảo vệ. Với doanh thu, dù nới tới 10% thì lô nào cũng vẫn được bảo vệ, vì giá gấp 1.000 lần làm số lệch quá xa.
> Chủ báo cáo nhìn bảng là biết nới ngưỡng không giúp gì ở đây."

**Làm:**
1. Chọn dòng **1%**. Giữ lựa chọn "Tự bảo vệ số liệu (khuyên dùng)".
2. Ô **Tên người thay đổi**: gõ `Lan`. Ô **Lý do (bắt buộc)**: gõ `theo dõi xu hướng`.
3. Bấm **Lưu, áp dụng từ lô kế tiếp**.

**Nói:**
> "Thay đổi có hiệu lực từ lô kế tiếp; các lô đã qua không bị sửa. Mọi thay đổi được ghi lại kèm tên và lý do ở mục
> Lịch sử thay đổi."

## Kết (1 phút)

> "Tóm lại, ReadGuard nằm ở tầng đọc và quyết định cho **từng báo cáo**: báo cáo không bị ảnh hưởng thì để yên; báo cáo
> chạm vào dữ liệu lỗi nhưng kết quả không đổi thì vẫn hiện số mới; báo cáo bị ảnh hưởng thật thì loại dòng nghi lỗi.
> Khi không biết chắc dòng nào sai, nó tạm giữ số của lô an toàn gần nhất. Mức lệch chấp nhận được do chủ báo cáo
> chọn. Kết quả đo trên nhiều kịch bản và nhiều lần chạy có trong phần thực nghiệm."

---

## Câu hỏi hay gặp

- **"Lỗi gấp 1.000 lần dễ thấy quá, ai mà không nhận ra?"**
  > Con người nhận ra, nhưng thường là **sau khi** báo cáo sai đã được đọc: ở đây kế toán phải mất năm ngày mới báo.
  > Cơ sở dữ liệu và đường ống không nhận ra, vì dữ liệu vẫn đúng kiểu. ReadGuard nhận ra ngay ở lô đầu tiên và chặn
  > trước khi số sai tới người đọc. Với lỗi khó thấy hơn, như giá chỉ bị nhân đôi, bộ phát hiện không chỉ ra được dòng
  > nào sai và ReadGuard chuyển sang tạm giữ số cũ; phần thực nghiệm có đo trường hợp này.
- **"Sao không kiểm tra ngay ở nguồn cho xong?"**
  > Nên kiểm tra cả ở nguồn, nhưng ở nguồn không ai đặt được giới hạn "giá tối đa" cho mọi sản phẩm, và bên làm báo cáo
  > thường không kiểm soát được ứng dụng nguồn. ReadGuard là lớp bảo vệ cuối cùng, nằm ngay chỗ báo cáo đọc dữ liệu.
- **"Sao không thấy chế độ tạm giữ số cũ (PIN)?"**
  > Ở sự cố này bộ phát hiện biết chắc dòng nào sai, nên loại đúng dòng là đủ. PIN dùng khi không chỉ ra được dòng cụ
  > thể, ví dụ giá chỉ bị nhân đôi. Trang điều khiển có sẵn kịch bản "Giá bị nhân đôi" nếu muốn xem.
- **"Bỏ dòng nghi lỗi thì số có còn đúng không?"**
  > Không đúng tuyệt đối: ở lô 10 lệch 0,13%, vì các dòng bị bỏ là giao dịch thật. Nhưng lệch 0,13% có đánh dấu rõ, so
  > với lệch 149% mà không ai biết. Khi nguồn sửa xong, số trở lại đúng hoàn toàn.
- **"Có phải báo cáo được chọn sẵn cho đẹp không?"**
  > Demo chọn 7 báo cáo cho vừa một màn hình. Thực nghiệm chạy 44 báo cáo, nhiều loại lỗi và nhiều seed, và có ghi cả
  > những chỉ số mà ReadGuard thua.
- **"Dữ liệu này có thật không?"**
  > Đường ống là thật: Postgres, Debezium, Iceberg, Trino và Superset đều chạy trong Docker. Dữ liệu bán hàng sinh theo
  > chuẩn TPC-H, và lỗi được bơm có chủ đích để biết đáp án đúng. Riêng nút "Ghi lô" đóng vai hệ thống bán hàng.

## Muốn tập lại

Ở Tab 2, thẻ **Kịch bản lỗi**: chọn **Giá ghi gấp 1.000 lần**, ô lô để **9**, bấm **↺ Đặt lại và chạy**. Khi đang có
việc chạy, các nút bị khóa; đợi nhật ký báo "Xong" rồi mới bấm tiếp. Đặt lại cũng xóa thay đổi mức lệch của Cảnh 6.

Kịch bản khác: `demo/KICH_BAN_DEMO_GIA_TRI_LA.md` (cờ trả hàng có giá trị lạ), `demo/KICH_BAN_DEMO_BA_KICH_BAN.md`
(cả ba loại lỗi).

Bản quay video (bộ phát hiện Great Expectations, khoảng 7 phút): `demo/KICH_BAN_QUAY_VIDEO.md`.
