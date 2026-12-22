# Thiết kế lại toàn bộ UI/UX cho TradingAgents

## Việc cần làm

Thiết kế lại từ đầu giao diện web của TradingAgents: cấu trúc thông tin, điều hướng, bố cục từng màn, hệ thống hình ảnh và tương tác. Bạn không cần giữ bố cục hay phong cách hiện tại. Phần phải giữ là dữ liệu, tính năng và các ràng buộc ghi bên dưới.

Làm theo hai bước:

1. **Bước 1 (làm ngay):** đưa ra 3 hướng thiết kế khác nhau cho màn hình chính, ở 1440px, dùng chung bộ dữ liệu mẫu bên dưới. Ba hướng phải khác nhau về cách tổ chức thông tin, không chỉ khác màu. Mỗi hướng kèm 2–3 câu: ý tưởng chính, điểm mạnh, điểm phải đánh đổi. Sau đó dừng lại để tôi chọn.
2. **Bước 2 (sau khi tôi chọn):** làm đủ các màn thành prototype bấm được, kèm bộ design token và component.

## Sản phẩm và người dùng

TradingAgents là công cụ nghiên cứu đầu tư chạy trên máy cá nhân. Nhiều agent AI phân tích thị trường Việt Nam, xếp hạng rổ VN30 và lập kế hoạch mua. Code (không phải AI) tính lệnh, theo dõi giá và cảnh báo.

Người dùng là **một người duy nhất**: nhà đầu tư cá nhân Việt Nam, có tài khoản ở công ty chứng khoán TCBS, tự đặt lệnh trong app của TCBS. Giao diện này để xem và quyết định, **không đặt lệnh**.

Các lúc mở trang, theo thứ tự quan trọng:

| Lúc | Câu hỏi cần trả lời |
|---|---|
| Trong phiên (09:00–15:00), liếc nhanh nhiều lần | Có gì cần xử lý ngay không? Mã nào sát cắt lỗ hoặc vào vùng mua? Hôm nay lãi hay lỗ? |
| Sáng, trước phiên | Hôm nay kế hoạch là gì, mua hoặc bán mã nào, ở giá nào? |
| Tối, sau phiên | Hôm nay ra sao, kế hoạch còn đúng không, có nên xếp hạng lại không? |
| Khi rảnh | Đọc báo cáo dài, thử giả định giá, chạy backtest |

Trong phiên, màn chính phải trả lời được câu "có gì cần xử lý ngay không" trong khoảng 5 giây.

## Vấn đề của giao diện hiện tại

- **Hai màn tổng quan trùng nhau.** "Văn phòng AI" (màn mặc định, vẽ mặt bằng văn phòng 8 phòng) và "Dashboard" cùng hiện tài khoản, danh mục, cảnh báo, thị trường. Người dùng không biết nên nhìn màn nào.
- **Màn "Điều khiển" ôm quá nhiều việc:** đăng nhập OTP, chạy lệnh, log, danh sách báo cáo và đọc báo cáo. Báo cáo dài bị ép giữa cây thư mục và danh sách.
- **Việc cần làm bị chôn trong chữ.** Cột "Mục tiêu hôm nay" nối hành động, đợt mua, cắt lỗ và vùng mua thành một chuỗi. Cảnh báo là các dòng chữ liền nhau, không lọc được.
- **Không thấy khoảng cách tới các mức giá.** Người dùng phải tự nhẩm xem giá còn cách cắt lỗ hay vùng mua bao xa.
- **Bảng Tài khoản quá rộng:** 11 cột, mỗi dòng còn có một thanh trượt.
- **Độ mới của số liệu nằm ở cuối trang**, dù nó quyết định có nên tin số hay không.
- **Lẫn tiếng Anh:** Morning, Evening, Collect, Research, Trim, Ranking.
- **Mọi khối trông giống nhau:** cùng loại hộp viền, gần như không có thứ bậc.
- **Backtest sơ sài:** không có ô nhập vốn, không tua được, các chỉ số là một hàng chữ.

## Dữ liệu và tính năng có thật

Chỉ thiết kế với những gì có ở đây. Nếu một ý tưởng cần dữ liệu khác, ghi riêng vào mục "Cần backend bổ sung", đừng đưa vào thiết kế như thể đã có.

**Tài khoản:** tổng tài sản, giá trị cổ phiếu, tiền mặt, lãi/lỗ chưa chốt (tiền và %), lãi/lỗ hôm nay, lãi/lỗ nếu bán hết (đã trừ phí và thuế bán).

**Mỗi mã đang giữ:** số lượng, số bán được, số đang về (T+2), giá vốn, giá, giá tham chiếu, thay đổi hôm nay, lãi/lỗ (tiền và %), tỷ trọng, giá cắt lỗ, lãi/lỗ nếu chạm cắt lỗ, vùng mua, đường giá nhỏ trong ngày.

**Kế hoạch:** ngày xếp hạng, quan điểm (tấn công / trung lập / phòng thủ / giữ tiền), tỷ trọng cổ phiếu hiện tại và mục tiêu, trạng thái các điều kiện kích hoạt, các lý do nên xếp hạng lại. Mỗi mã trong kế hoạch có hành động (mua / mua thêm / giữ / giảm bớt), đợt mua (0 là mua ngay; 1, 2… là chờ điều kiện của đợt đó), vùng mua, cắt lỗ. Có mã trong kế hoạch nhưng chưa nắm giữ.

**Cảnh báo trong ngày:** giờ, mã hoặc chỉ số, nội dung, một trong 3 mức: hành động, theo dõi, thông tin.

**Thị trường:** VNINDEX và VN30 (điểm, %), số mã tăng/giảm, % số mã trên MA50 và MA200, % số mã tăng trong 20 phiên, khối ngoại ròng (% khối lượng), các thị trường thế giới (chỉ số, giá hàng hóa, lợi suất tính bằng bp).

**Hệ thống:** 7 tác vụ (Quét giá, Báo cáo sáng, Báo cáo chiều, Thu thập dữ liệu, Phân tích mã, Đăng nhập TCBS, DocGraph), mỗi tác vụ ở một trạng thái: sẵn sàng, đang chạy, bị chặn, tắt. Thời gian đăng nhập TCBS còn lại. Giờ quét thành công gần nhất. Giờ thu thập dữ liệu gần nhất. Khóa lệnh KILL bật hay tắt (chỉ hiển thị, không bật/tắt được từ giao diện). Nhà cung cấp và tên model AI. Dòng hoạt động trong ngày.

**Phân tích AI hôm nay:** các mã đã phân tích, kết luận (Buy / Overweight / Hold / Underweight / Sell), số mã nghiêng mua, trung lập, nghiêng bán.

**Hành động người dùng làm được:**

- Chạy: Báo cáo sáng, Báo cáo chiều, Thu thập dữ liệu, Phân tích một mã (nhập mã). Mỗi lúc chỉ chạy một lệnh. Có log chạy trực tiếp. **Không hủy được** lệnh đang chạy.
- Báo cáo sáng, báo cáo chiều và phân tích mã gọi model AI nên **tốn tiền**: luôn có bước xác nhận ghi rõ điều này. Không hiện số tiền ước tính vì không có dữ liệu.
- Báo cáo sáng và chiều cần TCBS còn đăng nhập.
- Đăng nhập lại TCBS bằng Smart OTP 6 số. Nếu máy chưa lưu API key thì chỉ hướng dẫn chạy `tradingagents login tcbs` trong terminal.
- Xem, lọc và đọc báo cáo (markdown dài, nhiều bảng). Một số báo cáo là thư mục nhiều file, có cây mục lục.
- Giả định giá: đổi −10% đến +10% cho cả danh mục hoặc từng mã, xem lãi/lỗ thay đổi.
- Backtest: nhập vốn, bắt đầu, tạm dừng, tiếp tục, dừng hẳn, tốc độ ×1/×10/×50/×100, tua tới một phiên.

## Các màn cần có

Bạn được gộp, tách hoặc đổi tên màn, nhưng phải đủ các chức năng sau và giải thích ngắn cấu trúc bạn chọn. Đề xuất ban đầu của tôi:

1. **Hôm nay** (màn chính, gộp Văn phòng AI và Dashboard): việc cần xử lý, tài khoản, danh mục với vị trí giá so với cắt lỗ và vùng mua, kế hoạch, thị trường.
2. **Chi tiết một mã:** biểu đồ nến ngày có khối lượng, các đường cắt lỗ / chốt lời / giá vốn / vùng mua, điểm khớp lệnh thật và lệnh giả lập (phân biệt rõ), danh sách lệnh, cảnh báo của mã. Chỉ có nến ngày, không có khung 1 phút.
3. **Tài khoản:** bảng chi tiết và chế độ giả định giá.
4. **Báo cáo:** danh sách có lọc theo loại, và màn đọc thoải mái cho văn bản dài.
5. **Tác vụ và hệ thống:** chạy lệnh, log, trạng thái tác vụ, đăng nhập TCBS.
6. **Backtest:** đường tài sản so với mua và giữ VN30, vốn, lãi/lỗ %, VN30 %, alpha, mức sụt giảm lớn nhất, vị thế, lệnh khớp.

Khung chung: điều hướng, ô tìm nhanh (Ctrl/⌘ + K, tìm màn hoặc mã), độ mới của số liệu và trạng thái TCBS luôn nhìn thấy, nút đổi giao diện sáng/tối/theo hệ thống.

Về ý tưởng "văn phòng AI": trong 3 hướng, có thể có tối đa một hướng giữ tinh thần này nếu nó giúp hiểu hệ thống nhanh hơn. Nếu nó chỉ để trang trí thì bỏ.

## Quy tắc hiển thị bắt buộc

- **Màu giá theo chứng khoán Việt Nam:** xanh lá là tăng, đỏ là giảm, vàng là bằng tham chiếu, xám là không có dữ liệu. Không dùng tím (trần) và xanh lơ (sàn) cho giá, vì giao diện chưa nhận giá trần/sàn.
- **Tách màu giá khỏi màu trạng thái.** Lỗi hệ thống và cảnh báo không được trông giống một mã giảm giá. Màu nhấn không được là xanh lá hay đỏ.
- **Không chỉ dựa vào màu:** luôn kèm dấu +/−, biểu tượng hoặc chữ.
- **Số kiểu Việt Nam:** `27.650`, `+1,47%`, `−3.100.000`, đơn vị VND. Chữ số đều độ rộng, cột số căn phải.
- **Không có dữ liệu thì hiện `—`,** khác với `0`.
- **Số nào cũng phải biết là loại gì và lúc nào:** "giá đang khớp", "giá quét cuối phiên" hoặc "giá đóng cửa", kèm giờ. Đừng lặp nhãn ở mọi ô nếu cả khối chung một nguồn.
- **Giả định và giả lập không được nhầm với thật.** Khi đang giả định giá, cả màn phải đổi trạng thái rõ ràng và có nút về số thật.
- **Không có nút Mua, Bán hay Đặt lệnh** ở bất cứ đâu. Hành động trong kế hoạch là thông tin, không được trông như nút bấm.
- **Toàn bộ chữ bằng tiếng Việt, đủ dấu.** Giữ nguyên các tên riêng và thuật ngữ quen dùng: TCBS, VN30, Smart OTP, Backtest, MA50. Font phải hiển thị tốt dấu tiếng Việt chồng (ế, ữ, ặ).

## Phong cách

Bình tĩnh, chính xác, mật độ thông tin vừa phải: một công cụ làm việc cho người xem mỗi ngày, không phải trang giới thiệu sản phẩm hay sàn giao dịch nhấp nháy. Thứ bậc đến từ cỡ chữ, khoảng cách và vị trí trước, rồi mới đến màu và viền. Phần lớn màn hình nên trung tính để thứ bất thường tự nổi lên.

Thiết kế cả giao diện tối và sáng, ngang chất lượng nhau. Giao diện tối là mặc định.

Tránh: gradient trang trí, hiệu ứng kính mờ, phát sáng neon, mọi thứ đều là thẻ bo góc giống nhau, biểu tượng emoji, hình minh họa robot, chuyển động không mang thông tin.

## Dữ liệu mẫu (hư cấu, dùng thống nhất ở mọi màn)

Thời điểm: thứ Ba 22/12/2026, 10:42, trong phiên, giá đang khớp. TCBS còn 6 giờ 20 phút. Hôm nay chưa khớp lệnh nào.

- Tổng tài sản **312.465.000** = cổ phiếu 216.065.000 + tiền mặt 96.400.000
- Lãi/lỗ chưa chốt **+4.115.000** (+1,94%), hôm nay **+265.000**, nếu bán hết **+3.574.838** (phí 0,15%, thuế 0,1%)

| Mã | SL | Giá vốn | Giá | Tham chiếu | Hôm nay % | Hôm nay | Lãi/lỗ | % | Tỷ trọng | Cắt lỗ | Nếu chạm cắt lỗ | Kế hoạch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| HPG | 2.000 | 26.400 | 27.650 | 27.250 | +1,47% | +800.000 | +2.500.000 | +4,73% | 17,7% | 24.800 | −3.200.000 | Giữ |
| FPT | 500 | 118.500 | 112.300 | 113.400 | −0,97% | −550.000 | −3.100.000 | −5,23% | 18,0% | 108.000 | −5.250.000 | Giữ |
| TCB | 1.500 | 33.200 | 35.450 | 35.100 | +1,00% | +525.000 | +3.375.000 | +6,78% | 17,0% | 31.500 | −2.550.000 | Mua thêm, đợt 1, vùng mua 34.200–35.000 |
| MWG | 400 | 78.900 | 84.200 | 84.200 | 0,00% | 0 | +2.120.000 | +6,72% | 10,8% | 75.500 | −1.360.000 | Giảm bớt |
| VCB | 300 | 61.800 | 59.200 | 60.900 | −2,79% | −510.000 | −780.000 | −4,21% | 5,7% | 58.900 | −870.000 | Giữ |

Trong kế hoạch, chưa nắm giữ:

- ACB: mua ngay, giá 24.350 (tham chiếu 24.500), vùng mua 24.000–24.500, cắt lỗ 22.700
- MBB: mua ở đợt 2, giá 25.900 (tham chiếu 25.650), vùng mua 24.800–25.300, cắt lỗ 23.500

Kế hoạch: xếp hạng ngày 14/12, quan điểm trung lập, tỷ trọng cổ phiếu 65%, mục tiêu 80%. Một tín hiệu nên xếp hạng lại.

Cảnh báo:

- 10:42 · theo dõi · VCB · giá 59.200 sát mức cắt lỗ 58.900
- 10:20 · thông tin · ACB · giá 24.350 trong vùng mua 24.000–24.500

Thị trường: VNINDEX 1.782,40 (+0,38%), VN30 1.955,10 (+0,52%), 18 mã tăng / 9 mã giảm, 57% trên MA50, 63% trên MA200, khối ngoại −4,2% khối lượng. S&P 500 +0,31%, Brent −0,84%, lợi suất Mỹ 10 năm +3 bp.

## Trạng thái phải thiết kế (bước 2)

- Trong phiên, ngoài phiên, ngày không có phiên
- Đang tải; chưa có dữ liệu; chưa có kế hoạch; chưa giữ mã nào
- TCBS sắp hết hạn, đã hết hạn (giữ số cũ kèm giờ, có lối đăng nhập lại), chưa đăng nhập
- Số liệu cũ quá 5 phút; quét lỗi 3 lần liên tiếp; mất kết nối
- Lệnh đang chạy, xong, lỗi; bước xác nhận tốn tiền
- Nhiều cảnh báo cùng lúc (10 trở lên); không có cảnh báo nào
- KILL đang bật
- Thiếu giá một mã, nên tổng chưa đầy đủ

## Kỹ thuật và khả năng tiếp cận

- Sẽ được code bằng React 19 + TypeScript, CSS thuần với CSS variables, biểu đồ bằng lightweight-charts. Không dùng Tailwind hay thư viện component. Thiết kế phải làm được trong giới hạn này.
- Trang chạy cục bộ: không phụ thuộc font hay tài nguyên từ CDN. Nếu chọn font riêng, phải là font mã nguồn mở tự lưu được.
- Ba cỡ màn: 1440px (chính), 1024px, 390px. Trên điện thoại ưu tiên việc cần xử lý, danh mục và chi tiết mã; bảng rộng phải có cách trình bày khác, không chỉ cuộn ngang.
- Đạt WCAG AA về tương phản, dùng được hoàn toàn bằng bàn phím, focus nhìn rõ, tôn trọng cài đặt giảm chuyển động. Vùng chạm trên điện thoại tối thiểu 44px.
- Số cập nhật mỗi 2 phút: thay đổi phải nhận ra được nhưng không làm bố cục nhảy.

## Bàn giao ở bước 2

1. Prototype bấm được cho tất cả các màn, đủ sáng/tối và 3 cỡ màn.
2. Design token dưới dạng CSS variables cho cả hai giao diện: màu theo vai trò (nền, chữ, giá tăng/giảm/tham chiếu, trạng thái, nhấn), cỡ chữ, khoảng cách, bo góc.
3. Bảng component kèm các trạng thái.
4. Ghi chú bàn giao cho lập trình viên: cấu trúc màn, hành vi tương tác, và danh sách "Cần backend bổ sung" nếu có.

Bắt đầu với bước 1.
