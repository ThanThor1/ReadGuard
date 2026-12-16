# Kịch bản demo ReadGuard (khoảng 15 phút, ba kịch bản lỗi)

Demo chạy trên đường ống thật (M18): Postgres → Debezium → Iceberg → ReadGuard → Superset. Có 7 báo cáo. Trang điều
khiển chọn được ba kịch bản lỗi. Ở cả ba, lỗi bắt đầu từ lô 10, kéo dài tới lô 14, và nguồn sửa xong ở lô 20. Lô B
ứng với ngày 02/08/1998 cộng B ngày, nên lô 9 là 11/08/1998 và lô 10 là 12/08/1998.

| Phần | Kịch bản | Chuyện gì xảy ra | ReadGuard cho thấy |
|---|---|---|---|
| A | **Giá ghi gấp 1.000 lần** | Hệ thống bán hàng ghi giá theo đồng thay vì nghìn đồng | Ba cách đối xử: để yên (FULL), vẫn hiện số mới (PASS), loại dòng nghi lỗi (CLEAN) |
| B | **Giá bị nhân đôi** | Giá gấp đôi vẫn trông như giá thật, nên không chỉ ra được dòng nào sai | Tạm giữ số của lô an toàn (PIN) |
| C | **Cờ trả hàng có giá trị lạ** | Hàng bị trả ghi cờ `X` thay vì `R` | Chỉ báo cáo đọc cờ trả hàng bị đụng; nhóm `X` không lọt lên báo cáo |

Số trong kịch bản này đo trên chính đường ống ngày 2026-12-08 (phần A) và 2026-12-13 (phần B, C), SF 0,1, seed 0.
Nếu màn hình khác vài phần nghìn thì đọc theo màn hình.

**Thiếu thời gian:** chỉ làm phần A, rồi kể phần B bằng lời. Phần C làm sau cùng, hoặc để dành cho phần hỏi đáp.

---

## Chuẩn bị (trước giờ demo, không tính giờ)

1. Bật hạ tầng: `demo/deploy/khoi_dong.sh`. Đợi dòng "Tất cả healthy".
2. Chỉ mở **một** trình duyệt và đóng các tab không cần. Máy có 14,6 GB RAM, demo đã dùng khoảng 5 GB.
3. Mở trang điều khiển http://localhost:18095/. Ở thẻ **Kịch bản lỗi**:
   - chọn **Giá ghi gấp 1.000 lần**;
   - ô "rồi chạy tới lô" để **9**;
   - bấm **↺ Đặt lại và chạy**, rồi bấm OK ở hộp xác nhận.

   Mất khoảng 3–4 phút. Xong khi nhật ký cuối trang báo "Xong: Đặt lại đường ống (Giá ghi gấp 1.000 lần) rồi ghi tới
   lô 9", và bảng "Báo cáo ở lô 9" hiện ra. Dashboard Superset được tự dựng lại.
4. Mở ba tab, theo thứ tự từ trái sang phải:
   - **Tab 1, Dashboard:** http://localhost:18088/superset/dashboard/readguard-duong-ong/ (đăng nhập `admin` / `admin`)
   - **Tab 2, Trang điều khiển:** http://localhost:18095/
   - **Tab 3, Trang quản trị:** http://localhost:18090/
5. Ở mỗi tab bấm **Ctrl +** hai lần (phóng to khoảng 125%).

Mỗi lô mất khoảng 10–20 giây. Đổi kịch bản mất khoảng 3–4 phút (dừng và bật lại CDC, ReadGuard, rồi chạy lại từ lô 0).

---

# Phần A: giá ghi gấp 1.000 lần (khoảng 9 phút)

## A1. Bài toán (1 phút). Tab 1, Dashboard

**Làm:** bấm F5. Chỉ vào ô **Doanh thu thực thu** (khoảng 15 tỷ), rồi chỉ biểu đồ doanh thu theo ngày (đường đi ngang).

**Nói:**
> "Đây là dashboard kinh doanh của một công ty, số liệu cập nhật đến 11/08/1998. Dữ liệu đi từ hệ thống bán hàng,
> tức Postgres, qua CDC vào kho Iceberg, rồi các báo cáo đọc từ kho. Doanh thu đang ổn định quanh 15 tỷ.
> Câu hỏi của đề tài: **khi hệ thống nguồn ghi sai, những con số này sẽ ra sao?**"

## A2. Lỗi xảy ra (1 phút 30). Tab 2, Trang điều khiển

**Làm:** bấm **▶ Ghi lô tiếp theo (lô 10)**. Trong lúc chờ khoảng 20 giây, lần lượt chỉ bốn ô của khung "Đường đi
của một lô": 1 · OLTP → 2 · CDC → 3 · Cổng đọc → 4 · Hiển thị.

**Nói:**
> "Lô này đi qua đường ống thật: ứng dụng ghi vào Postgres, Debezium bắt thay đổi và nạp vào Iceberg, ReadGuard
> kiểm tra, rồi Superset hiển thị. Ở lô này, hệ thống bán hàng vừa nâng cấp và bắt đầu ghi giá theo **đồng** thay vì
> **nghìn đồng**, nên mọi giá mới to gấp 1.000 lần. Không ai báo trước."

**Làm:** khi ô **3 · Cổng đọc** sang lô 10, kéo xuống bảng **"Báo cáo ở lô 10: ReadGuard hiện gì"**. Chỉ dòng
**Doanh thu thực thu**, đọc lần lượt ba cột.

**Nói:**
> "Đây là bằng chứng quan trọng nhất. Cột 'Không làm gì' là số dashboard sẽ hiện nếu không có ReadGuard: khoảng
> **38,6 tỷ**, gấp 2,5 lần thực tế. Cột 'Đáp án' là số đúng, tính từ dữ liệu không có lỗi: **15,5 tỷ**. ReadGuard
> hiện **15,46 tỷ**, lệch 0,13%. Không có ReadGuard, sáng mai ban giám đốc đọc thấy doanh thu tăng 149%."

Chỉ thêm dòng **Q6**: không làm gì lệch 27%, ReadGuard khớp đáp án.

## A3. Ba cách đối xử (2 phút 30). Tab 3, Trang quản trị

**Làm:** bấm F5 (trang chỉ tự làm mới 30 giây một lần). Chỉ bốn ô đầu trang: Lô hiện tại 10, Sự cố đang mở 1, Báo
cáo hiện số mới 4, Báo cáo đang được bảo vệ 3.

**Nói:**
> "ReadGuard thấy cột giá có thay đổi bất thường. Nó **không chặn cả hệ thống**. Nó xét **từng báo cáo một**."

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
   > sai, nên ReadGuard bỏ đúng những dòng đó và tính trên phần còn lại. Mất vài trăm dòng trong khoảng 600 nghìn,
   > nên số chỉ lệch 0,13% thay vì 149%."

   Bấm **Back**.

**Chốt:**
> "Cùng một lỗi, mỗi báo cáo được đối xử theo đúng mức nó bị ảnh hưởng."

## A4. Người dùng cuối thấy gì (1 phút 30)

**Làm, ở Tab 2:** ở dòng nút ghi lô, nhập **20** vào ô "Chạy liền tới lô", bấm **Chạy**. Chuyển tab ngay, không cần
chờ (chạy ngầm khoảng 3 phút).

**Làm, ở Tab 1:** bấm F5.

**Nói:**
> "Người xem dashboard không cần biết kỹ thuật. Ngày đã sang 12/08. Doanh thu vẫn quanh 15 tỷ, đường xu hướng không
> vọt lên. Bảng 'Danh mục báo cáo' ghi rõ báo cáo nào là số mới bình thường, báo cáo nào đã loại bao nhiêu dòng nghi
> lỗi. **Không có con số sai nào lọt ra mà không được đánh dấu.**"

## A5. Nguồn sửa xong (1 phút). Tab 2

**Làm:** chỉ thanh lô 0 → 30: vùng đỏ là các lô nguồn ghi sai, ô xanh ở lô 20 là lô nguồn sửa.

**Nói:**
> "Đội nguồn phát hiện lỗi và sửa ở lô 20. Các lô ở giữa vẫn chạy bình thường, không ai phải bấm dừng."

**Làm:** khi nhật ký báo "Xong: Ghi tới lô 20", sang Tab 3 bấm F5, rồi Tab 1 bấm F5.

**Nói:**
> "Tới lô 20 sự cố tự đóng, mọi báo cáo trở lại bình thường mà không cần người can thiệp."

Nếu chưa tới lô 20 mà đã hết giờ: nói ý này bằng lời rồi sang A6.

## A6. Ai quyết định "lệch bao nhiêu thì được" (1 phút 30). Tab 3

Làm sau A5, khi sự cố đã đóng, để thay đổi ở đây không làm đổi các con số khán giả vừa xem.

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
> "Thay đổi có hiệu lực từ lô kế tiếp; các lô đã qua không bị sửa. Mọi thay đổi được ghi lại kèm tên, lý do, ở mục
> Lịch sử thay đổi."

---

# Phần B: giá bị nhân đôi, ReadGuard tạm giữ số cũ (khoảng 3 phút cộng 3–4 phút chờ)

## B1. Đổi kịch bản. Tab 2

**Làm:** ở thẻ **Kịch bản lỗi**:
- chọn **Giá bị nhân đôi**;
- ô "rồi chạy tới lô" để **10**;
- bấm **↺ Đặt lại và chạy**, rồi OK.

**Nói trong lúc chờ (3–4 phút; có thể dùng lúc này để trả lời câu hỏi của phần A):**
> "Lỗi vừa rồi dễ: giá to gấp 1.000 lần thì nhìn là biết dòng nào sai. Giờ thử lỗi khó hơn: giá chỉ bị nhân đôi. Một
> món hàng giá gấp đôi vẫn trông như giá thật, nên không ai chỉ ra được dòng nào sai."

## B2. Lô 10: chưa đủ bằng chứng. Tab 2

**Làm:** khi xong, kéo xuống bảng "Báo cáo ở lô 10": mọi báo cáo vẫn **Bình thường**.

**Nói:**
> "Ở lô đầu tiên bị lỗi, ReadGuard chưa thấy gì: giá nhân đôi trong một lô chưa đủ để kết luận là bất thường. Đây là
> giới hạn thật của bộ phát hiện."

## B3. Lô 11: tạm giữ số cũ. Tab 2 rồi Tab 3

**Làm:** bấm **▶ Ghi lô tiếp theo (lô 11)**. Khi xong, chỉ dải đỏ "Đang có sự cố": cột `l_extendedprice`, chắc chắn
**low**, **0 dòng nghi lỗi**.

**Nói:**
> "Từ lô 11, giá của cả lô cao bất thường nên ReadGuard mở sự cố. Nhưng nó ghi rõ: **không chỉ ra được dòng nào**.
> Không loại được dòng sai thì phải làm khác."

**Làm:** chỉ bốn báo cáo có tình trạng **Tạm giữ số cũ** (pin, số của lô 10): Giá thấp nhất, Q6, Doanh thu thực thu,
Doanh thu theo phương thức giao hàng. Ba báo cáo còn lại vẫn Bình thường.

**Nói:**
> "Bốn báo cáo đọc cột giá được **giữ số của lô cuối trước khi sự cố bắt đầu**, kèm ghi chú rõ đó là số cũ. Ba báo cáo
> không đọc cột giá vẫn chạy bình thường. Người xem thà thấy số của hôm qua, có ghi rõ, còn hơn thấy số mới mà sai."

**Làm:** sang Tab 3 bấm F5, bấm **Chi tiết** ở Doanh thu thực thu. Chỉ lý do "không có cách hiểu thay thế". Rồi sang
Tab 1 bấm F5: ô doanh thu ghi "⏸️ Tạm giữ số ngày 12/08/1998".

**Số đo được (lô 12, nói nếu bị hỏi):** Doanh thu thực thu: giữ số cũ lệch +0,10%, không làm gì lệch +0,46%. Với Q6
thì ngược lại: giữ số cũ lệch +0,24%, không làm gì chỉ +0,05%. Lý do: sự cố chỉ được thấy từ lô 11, nên số được giữ
là số của lô 10, mà lô 10 đã có lỗi. Đây là cái giá của việc phát hiện trễ một lô; nói thẳng nếu hội đồng hỏi.

---

# Phần C: cờ trả hàng có giá trị lạ (khoảng 2 phút cộng 3–4 phút chờ)

## C1. Đổi kịch bản. Tab 2

**Làm:** ở thẻ **Kịch bản lỗi**:
- chọn **Cờ trả hàng có giá trị lạ**;
- ô lô để **10**;
- bấm **↺ Đặt lại và chạy**, rồi OK.

**Nói trong lúc chờ:**
> "Loại lỗi thứ ba: không phải số sai, mà là **mã lạ**. Hệ thống bán hàng bắt đầu ghi hàng bị trả là `X` thay vì `R`,
> một mã chưa từng có."

## C2. Chỉ báo cáo đọc cột đó bị đụng. Tab 2

**Làm:** kéo xuống bảng "Báo cáo ở lô 10". Dải đỏ: cột `l_returnflag`, chắc chắn **exact**.

**Làm:** chỉ dòng **Số dòng hàng theo cờ trả hàng**. Cột "Không làm gì" có thêm dòng tô đỏ **`X: … (nhóm lạ)`**; cột
"ReadGuard hiện" chỉ có A, N, R.

**Nói:**
> "Không có ReadGuard, báo cáo sẽ mọc ra một nhóm `X` mà không ai hiểu là gì. ReadGuard nhận ra `X` là giá trị chưa
> từng thấy và loại đúng các dòng đó. Chỉ ba báo cáo đọc cờ trả hàng bị đụng tới; bốn báo cáo khác, kể cả các báo cáo
> doanh thu theo giá, vẫn bình thường."

**Làm:** sang Tab 3 bấm F5, bấm **Chi tiết** ở Tỷ lệ dòng hàng bị trả. Chỉ các dòng "nếu giá trị lạ thật ra là A /
N / R thì …".

**Nói:**
> "ReadGuard không đoán `X` nghĩa là gì. Nó cho chủ báo cáo thấy kết quả theo từng cách hiểu, để người có hiểu biết
> nghiệp vụ quyết định."

**Nói trung thực nếu bị hỏi:** ở kịch bản này, con số một số mà ReadGuard hiện (ví dụ Tỷ lệ dòng hàng bị trả lệch
−0,16% ở lô 12) **bằng đúng** số "không làm gì". Lý do: ReadGuard không biết `X` thật ra là `R`, nên không tính lại
được số đúng. Thứ nó làm được là không để mã lạ lọt lên báo cáo và gắn nhãn cho đúng các báo cáo bị ảnh hưởng. Lỗi này
cũng nhỏ về số (hàng bị trả hiếm, khoảng 240 dòng sau ba lô).

---

## Kết (1 phút)

> "Tóm lại, ReadGuard nằm ở tầng đọc và quyết định cho **từng báo cáo**. Báo cáo không bị ảnh hưởng thì để yên. Báo
> cáo chạm vào dữ liệu lỗi nhưng kết quả không đổi thì vẫn hiện số mới. Biết dòng nào sai thì loại đúng dòng đó. Không
> biết dòng nào sai thì tạm giữ số của lô an toàn. Mức lệch chấp nhận được do chủ báo cáo chọn. Kết quả đo trên nhiều
> kịch bản và nhiều lần chạy có trong phần thực nghiệm."

## Câu hỏi hay gặp

- **"Bỏ dòng nghi lỗi thì số có còn đúng không?"**
  > Không đúng tuyệt đối: ở lô 10 của phần A lệch 0,13%, vì các dòng bị bỏ là giao dịch thật. Nhưng lệch 0,13% có
  > đánh dấu rõ, so với lệch 149% mà không ai biết. Khi nguồn sửa xong, số đúng trở lại.
- **"Giữ số cũ có phải lúc nào cũng tốt hơn không?"**
  > Không. Ở phần B, Q6 giữ số cũ còn lệch hơn không làm gì, vì sự cố được thấy trễ một lô. Giữ số cũ chỉ an toàn khi
  > phát hiện kịp; phần thực nghiệm đo điều này qua nhiều seed.
- **"Có phải báo cáo được chọn sẵn cho đẹp không?"**
  > Demo chọn 7 báo cáo cho vừa một màn hình. Thực nghiệm chạy 44 báo cáo, nhiều loại lỗi và nhiều seed, và có ghi cả
  > những chỉ số mà ReadGuard thua.
- **"Dữ liệu này có thật không?"**
  > Đường ống là thật: Postgres, Debezium, Iceberg, Trino và Superset đều chạy trong Docker. Dữ liệu bán hàng sinh
  > theo chuẩn TPC-H, và lỗi được bơm có chủ đích để biết đáp án đúng. Riêng nút "Ghi lô" đóng vai hệ thống bán hàng.

## Muốn tập lại

Ở Tab 2, thẻ **Kịch bản lỗi**: chọn kịch bản, đặt lô (9 cho phần A, 10 cho phần B và C), rồi bấm **↺ Đặt lại và
chạy**. Khi đang có việc chạy, các nút bị khóa; đợi nhật ký báo "Xong" rồi mới bấm tiếp. Đặt lại cũng xóa thay đổi
mức lệch của A6. Kịch bản đã chọn được giữ cả khi tắt rồi bật lại máy.
