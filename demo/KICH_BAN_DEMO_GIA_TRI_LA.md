# Kịch bản demo ReadGuard: giá trị lạ (khoảng 7 phút)

Demo chạy trên đường ống thật: Postgres → Debezium → Iceberg → ReadGuard → Superset, với 7 báo cáo.

**Sự cố mẫu:** từ lô 10 tới lô 14, hệ thống bán hàng ghi hàng bị trả với cờ `X` thay vì `R` (cột `l_returnflag`).
`X` là mã chưa từng có. Ở lô 20 nguồn sửa xong. Lô B ứng với ngày 02/08/1998 cộng B ngày, nên lô 9 là 11/08/1998 và
lô 10 là 12/08/1998.

**Điều demo cần chứng minh:**
1. ReadGuard chỉ đụng tới đúng những báo cáo đọc cột bị lỗi. Ở đây là 3 trên 7 báo cáo; 4 báo cáo còn lại chạy như
   thường.
2. Mã lạ `X` không lọt lên báo cáo.
3. ReadGuard không tự đoán `X` nghĩa là gì. Nó bày ra kết quả theo từng cách hiểu để người có nghiệp vụ quyết định, và
   một trong các cách hiểu đó khớp đúng đáp án.

Số đo trên chính đường ống ngày 2026-12-14, SF 0,1, seed 0, lô 10:

| Báo cáo | Đọc cờ trả hàng? | ReadGuard | Không làm gì | Đáp án |
|---|---|---|---|---|
| Số dòng hàng theo cờ trả hàng | có | A, N, R (đã loại 72 dòng) | A, N, R và **X: 72 (nhóm lạ)** | A, N, R |
| Tỷ lệ dòng hàng bị trả | có | 0,2457 (đã loại 72 dòng) | 0,2457 | 0,2458 |
| Doanh thu thực thu (trừ hàng trả) | có | 15.485.291.680 (đã loại 72 dòng) | 15.485.291.680 | 15.482.811.523 |
| Giá thấp nhất, Tổng giá trị đơn hàng, Q6, Doanh thu theo phương thức giao | không | số mới, khớp đáp án | khớp đáp án | |

---

## Chuẩn bị (trước giờ demo, không tính giờ)

1. Bật hạ tầng: `demo/deploy/khoi_dong.sh`. Đợi dòng "Tất cả healthy".
2. Chỉ mở **một** trình duyệt và đóng các tab không cần. Máy có 14,6 GB RAM, demo đã dùng khoảng 5 GB.
3. Mở trang điều khiển http://localhost:18095/. Ở thẻ **Kịch bản lỗi**:
   - chọn **Cờ trả hàng có giá trị lạ**;
   - ô "rồi chạy tới lô" để **9**;
   - bấm **↺ Đặt lại và chạy**, rồi bấm OK ở hộp xác nhận.

   Mất khoảng 3–4 phút. Xong khi nhật ký cuối trang báo "Xong: Đặt lại đường ống (Cờ trả hàng có giá trị lạ) rồi ghi
   tới lô 9". Dashboard Superset được tự dựng lại.
4. Mở ba tab, theo thứ tự từ trái sang phải:
   - **Tab 1, Dashboard:** http://localhost:18088/superset/dashboard/readguard-duong-ong/ (đăng nhập `admin` / `admin`)
   - **Tab 2, Trang điều khiển:** http://localhost:18095/
   - **Tab 3, Trang quản trị:** http://localhost:18090/
5. Ở mỗi tab bấm **Ctrl +** hai lần (phóng to khoảng 125%).

---

## Cảnh 1: bài toán (1 phút). Tab 1, Dashboard

**Làm:** bấm F5. Chỉ lần lượt:
- dải trên cùng "✅ Dữ liệu bình thường";
- ô **Tỷ lệ dòng hàng bị trả** (khoảng 24,6%);
- biểu đồ **Số dòng hàng theo cờ trả hàng**: ba cột A · Không trả, N · Chưa tới hạn, R · Bị trả.

**Nói:**
> "Đây là dashboard của một công ty bán hàng, số liệu cập nhật đến 11/08/1998. Dữ liệu đi từ hệ thống bán hàng, tức
> Postgres, qua CDC vào kho Iceberg, rồi các báo cáo đọc từ kho.
> Mỗi dòng hàng có một cờ trả hàng, chỉ có ba giá trị: A, N, R. R nghĩa là hàng bị trả.
> Câu hỏi của đề tài: **khi hệ thống nguồn ghi sai, những con số này sẽ ra sao?**"

## Cảnh 2: lỗi xảy ra (1 phút 30). Tab 2, Trang điều khiển

**Làm:** bấm **▶ Ghi lô tiếp theo (lô 10)**. Trong lúc chờ khoảng 20 giây, lần lượt chỉ bốn ô của khung "Đường đi
của một lô": 1 · OLTP → 2 · CDC → 3 · Cổng đọc → 4 · Hiển thị.

**Nói:**
> "Lô này đi qua đường ống thật: ứng dụng ghi vào Postgres, Debezium bắt thay đổi và nạp vào Iceberg, ReadGuard kiểm
> tra, rồi Superset hiển thị.
> Ở lô này, hệ thống bán hàng vừa nâng cấp và bắt đầu ghi hàng bị trả là **X** thay vì **R**. Không ai báo trước.
> Lỗi kiểu này ngoài đời rất hay gặp: đổi mã, thêm trạng thái mới mà bên báo cáo không được biết."

**Làm:** khi ô **3 · Cổng đọc** sang lô 10, kéo xuống:
1. Chỉ dải đỏ **"Đang có sự cố"**: cột `l_returnflag`, kiểu new_value, chắc chắn **exact**, **72 dòng nghi lỗi**.
2. Chỉ dòng **Số dòng hàng theo cờ trả hàng**, đọc từ trái sang phải:
   - cột **Không làm gì** có thêm dòng đỏ **"X: 72 (nhóm lạ)"**;
   - cột **ReadGuard hiện** chỉ có A, N, R;
   - cột **Đáp án** cũng chỉ có A, N, R.

**Nói:**
> "Nếu không có ReadGuard, báo cáo này sẽ mọc ra một nhóm X mà không ai hiểu là gì. ReadGuard nhận ra X là giá trị
> chưa từng thấy, và biết chính xác 72 dòng nào mang giá trị đó, nên loại đúng 72 dòng ấy khỏi phép tính."

**Làm:** chỉ bốn báo cáo đang **Bình thường** và đều "khớp đáp án": Giá dòng hàng thấp nhất, Tổng giá trị đơn hàng,
Q6, Doanh thu theo phương thức giao hàng.

**Nói:**
> "Bốn báo cáo này không đọc cờ trả hàng nên vẫn hiện số mới. Một hệ thống kiểu 'có lỗi là dừng hết' sẽ làm cả bảy báo
> cáo đứng lại vô ích."

## Cảnh 3: ai bị ảnh hưởng, và vì sao (2 phút). Tab 3, Trang quản trị

**Làm:** bấm F5. Chỉ bốn ô đầu trang: Lô hiện tại **10**, Sự cố đang mở **1**, Báo cáo hiện số mới **4**, Báo cáo
đang được bảo vệ **3**.

**Làm:** chỉ khung **Sự cố đang mở**: "lineitem.l_returnflag · Xuất hiện giá trị lạ 'X' · Từ lô 10 · 72 dòng nghi lỗi
· 3 báo cáo bị ảnh hưởng".

**Nói:**
> "ReadGuard biết những báo cáo nào đọc cột này. Ba báo cáo bị ảnh hưởng: số dòng theo cờ, tỷ lệ trả hàng, và cả
> doanh thu thực thu, vì doanh thu thực thu tính bằng cách **trừ hàng có cờ R**. Hàng bị trả mà ghi X thì sẽ bị tính
> nhầm là doanh thu."

**Làm:** ở bảng báo cáo, bấm **Chi tiết** ở dòng **Tỷ lệ dòng hàng bị trả**. Chỉ phần nhãn có các dòng "nếu giá trị lạ
thật ra là A: 0,24573 · … là N: 0,24573 · … là R: 0,245849 …".

**Nói:**
> "ReadGuard **không tự đoán** X nghĩa là gì. Nó tính sẵn kết quả theo từng cách hiểu: nếu X thật ra là A, là N, hay
> là R. Ở đây, cách hiểu 'X thật ra là R' cho 0,2458, **đúng bằng đáp án**. Người có hiểu biết nghiệp vụ nhìn vào là
> nhận ra ngay. Quyết định thuộc về con người, không phải máy."

**Làm:** bấm **Back**. Ở khung sự cố, chỉ nút **Xác nhận không phải lỗi**, **không bấm**.

**Nói:**
> "Nếu X là một mã mới hợp lệ, ví dụ trạng thái 'đổi hàng', người vận hành bấm nút này và từ lô sau báo cáo sẽ hiện X
> như một nhóm bình thường. Ở đây X là lỗi, nên mình để nguyên. Mọi thao tác đều được ghi lại kèm tên và lý do."

## Cảnh 4: người dùng cuối thấy gì (1 phút)

**Làm trước, ở Tab 2:** ở dòng nút ghi lô, nhập **20** vào ô "Chạy liền tới lô" rồi bấm **Chạy**. Chuyển tab ngay,
không cần chờ (chạy ngầm khoảng 3 phút).

**Làm, ở Tab 1:** bấm F5. Chỉ lần lượt:
- dải trên cùng: "⚠️ Dữ liệu nguồn có thay đổi bất thường · Cột cờ trả hàng, từ ngày 12/08/1998";
- biểu đồ **Số dòng hàng theo cờ trả hàng**: vẫn chỉ ba cột A, N, R, không có X;
- bảng **Danh mục báo cáo**: ba báo cáo ghi "🟧 Đã loại … dòng nghi lỗi", bốn báo cáo ghi "✅ Số mới nhất".

**Nói:**
> "Người xem dashboard không cần biết kỹ thuật. Họ thấy ngay dữ liệu nguồn đang có vấn đề ở cột nào, báo cáo nào đã
> được xử lý, báo cáo nào vẫn bình thường. **Không có mã lạ nào lọt lên, và không có con số nào bị ảnh hưởng mà không
> được đánh dấu.**"

## Cảnh 5: nguồn sửa xong (1 phút). Tab 2

**Làm:** chỉ thanh lô 0 → 30: vùng đỏ là các lô 10–14 nguồn ghi sai, ô xanh ở lô 20 là lô nguồn sửa.

**Nói:**
> "Đội nguồn phát hiện lỗi và sửa ở lô 20. Các lô ở giữa vẫn chạy bình thường, không ai phải bấm dừng hay khởi động
> lại gì."

**Làm:** khi nhật ký báo "Xong: Ghi tới lô 20", sang Tab 3 bấm F5, rồi Tab 1 bấm F5.

**Nói:**
> "Tới lô 20 sự cố tự đóng, cả bảy báo cáo trở lại bình thường mà không cần người can thiệp."

Nếu chưa tới lô 20 mà đã hết giờ: nói ý này bằng lời rồi sang phần kết.

## Kết (30 giây)

> "Tóm lại, ReadGuard nằm ở tầng đọc và quyết định cho **từng báo cáo**. Báo cáo không đọc cột lỗi thì để yên. Báo cáo
> đọc cột lỗi thì loại đúng các dòng nghi lỗi và gắn nhãn rõ ràng. Còn câu hỏi 'mã lạ này nghĩa là gì' thì ReadGuard
> không đoán, mà đưa ra kết quả theo từng cách hiểu để con người quyết định. Phần thực nghiệm đo thêm các loại lỗi khác
> như đổi đơn vị giá, nhiều lần chạy."

---

## Câu hỏi hay gặp (trả lời trung thực)

- **"Vậy con số ReadGuard hiện có đúng hơn không?"**
  > Ở loại lỗi này thì không. Tỷ lệ trả hàng ReadGuard hiện (0,2457) bằng đúng số không làm gì, vẫn lệch đáp án
  > khoảng 0,05%. Lý do: ReadGuard không biết X thật ra là R, nên không tính lại được số đúng. Cái nó làm được là không
  > để mã lạ lọt lên báo cáo, đánh dấu đúng ba báo cáo bị ảnh hưởng, và bày sẵn cách hiểu "X là R" cho ra đúng đáp án.
- **"Sao lệch nhỏ vậy?"**
  > Hàng bị trả hiếm: mỗi lô chỉ vài chục dòng mang X, trong khoảng 600 nghìn dòng. Lỗi mã lạ nguy hiểm vì sai ý nghĩa
  > (một nhóm không ai hiểu, hàng trả bị tính là doanh thu) hơn là vì sai lớn về số. Loại lỗi làm số sai lớn, như giá ghi
  > gấp 1.000 lần, có trong phần thực nghiệm.
- **"Nếu X là mã mới hợp lệ thì sao?"**
  > Người vận hành bấm "Xác nhận không phải lỗi" trên trang sự cố. Từ lô sau, X được coi là giá trị bình thường. Thao tác
  > có ghi tên, lý do, và mở lại được.
- **"Có phải báo cáo được chọn sẵn cho đẹp không?"**
  > Demo chọn 7 báo cáo cho vừa một màn hình. Thực nghiệm chạy 44 báo cáo, nhiều loại lỗi và nhiều seed, và có ghi cả
  > những chỉ số mà ReadGuard thua.
- **"Dữ liệu này có thật không?"**
  > Đường ống là thật: Postgres, Debezium, Iceberg, Trino và Superset đều chạy trong Docker. Dữ liệu bán hàng sinh theo
  > chuẩn TPC-H, và lỗi được bơm có chủ đích để biết đáp án đúng. Riêng nút "Ghi lô" đóng vai hệ thống bán hàng.

## Muốn tập lại

Ở Tab 2, thẻ **Kịch bản lỗi**: chọn **Cờ trả hàng có giá trị lạ**, ô lô để **9**, bấm **↺ Đặt lại và chạy**. Khi
đang có việc chạy, các nút bị khóa; đợi nhật ký báo "Xong" rồi mới bấm tiếp. Kịch bản đã chọn được giữ cả khi tắt
rồi bật lại máy.

Kịch bản chính (giá ghi gấp 1.000 lần): `demo/KICH_BAN_DEMO.md`; cả ba loại lỗi: `demo/KICH_BAN_DEMO_BA_KICH_BAN.md`.
