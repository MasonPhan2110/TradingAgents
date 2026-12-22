# Thiết kế lại giao diện, phần 2: Hôm nay và Chi tiết một mã

Ngày 22/12/2026. Trạng thái: người dùng đã duyệt ngày 22/12/2026, gồm cả ba đề xuất ở mục "Ba điểm cần bạn quyết".

## Mục đích

Mở trang là biết ngay có việc gì cần xử lý, mã nào sát cắt lỗ hoặc vào vùng mua, và hôm nay lãi hay lỗ. Người dùng xem nhiều lần trong phiên, thêm một lần trước phiên và một lần sau phiên.

Nguồn thiết kế: `docs/design/` (bố cục, kích thước, chữ lấy từ `prototype-source.html`, dữ liệu trong đó là minh họa). Khung chung đã có từ phần 1.

**Lỗi hiện tại phải hết:**

- Mã đang giữ nhưng không có trong kế hoạch bị ghi "Giữ", trong khi máy quét báo "theo kế hoạch cần bán". Ngày 02/12 có 4 mã như vậy.
- Mã trong kế hoạch nhưng chưa giữ không có mức cắt lỗ, dù kế hoạch có ghi.
- Cảnh báo được ghi một lần trong ngày nên có thể đã hết đúng. Ngày 02/12, MSN báo dưới cắt lỗ lúc 14:33, tới 14:35 giá đã lên trên.
- Mức cắt lỗ có thể là mức cũ: khi một ngày có cả báo cáo sáng và chiều, mã lấy bản sáng. Ngày 01/12, TCB dùng 19.700 thay vì 20.350.
- Nút "1 phút" ở biểu đồ không làm gì: máy chủ chỉ có nến ngày.

## Cách làm

| Việc | Cách chọn | Cách khác, vì sao không chọn |
|---|---|---|
| Quy tắc "có việc gì" | Máy chủ tính, dùng chung hàm với `scan.evaluate`. Trang chỉ đổi thành chữ | Trang tự tính: hai nơi hai quy tắc, đúng lỗi "Giữ" ở trên |
| Biểu đồ | Giữ `lightweight-charts` đang dùng, chỉnh theo thiết kế: có zoom, kéo, chạm | Tự vẽ SVG như prototype: giống hơn, nhưng phải viết lại zoom và cảm ứng |
| Văn phòng AI | Bỏ trong phần này, địa chỉ cũ chuyển hướng | Giữ tới phần 4: hai màn chính nói khác nhau |

Khác với prototype do dùng thư viện biểu đồ: lệnh giả lập là mũi tên màu xám nhạt thay vì tam giác rỗng, và vùng thiếu dữ liệu không gạch chéo mà báo bằng một dòng phía trên.

## Ba điểm cần bạn quyết

Bản này viết theo cách tôi đề xuất. Muốn khác thì chỉ cần nói số.

1. **Thiếu tiền mua.** Ngày 02/12 tiền mặt không đủ mua một cổ phiếu mà kế hoạch có 5 mã cần mua. Đề xuất: mã không đủ tiền mua một cổ phiếu ghi "Chưa đủ tiền mặt" và nằm ở "Chờ điều kiện", không tính là việc hôm nay. Cách khác: vẫn tính là việc cần làm.
2. **Mã cần bán kéo dài nhiều ngày** (TCB, GAS, HDB, TCX). Đề xuất: nằm ở "Kế hoạch còn mở"; "Cần xem bây giờ" chỉ dành cho diễn biến giá, để cảnh báo gần cắt lỗ không bị lẫn. Cách khác: đưa cả bốn mã lên đầu suốt phiên.
3. **Mã vượt tỷ trọng.** Báo cáo sáng ra lệnh bán bớt mọi mã vượt mục tiêu, còn máy quét chỉ báo khi kế hoạch ghi "giảm bớt". Đề xuất: máy quét theo quy tắc của báo cáo sáng, nên `scan` và Telegram có thể có thêm cảnh báo "cần bán bớt". Cách khác: giữ máy quét như cũ, màn hình ghi rõ chỗ khác nhau.

## Phạm vi

**Làm:** hai màn mới, trường API đi kèm, bỏ Dashboard cũ và Văn phòng AI (mã, CSS, test, `/api/office`), `HUONG_DAN.md` 3m, `HANDOFF.md`, code graph. Kèm hai việc phần 1 để lại: vùng `role="status"` gắn sẵn cho băng báo, và dòng đầu màn đọc lại khi có số mới.

**Không làm:** nút Mua/Bán/đặt lệnh; màn Tài khoản (phần 3); trạng thái từng agent (phần 4); chạy xếp hạng từ web (chỉ có nút chép lệnh); khung 1 phút.

**Coi là hỏng nếu:** hai chỗ nói khác nhau về cùng một mã; số cũ trông như số mới; giá đang khớp được gọi là giá đóng cửa; liên kết sâu cũ không còn chạy; màn hình gọi mạng hay model khi đọc số.

**Mất tạm tới phần 4:** danh sách 7 agent, dải "Đang diễn ra", số mã nghiêng mua/bán theo phân tích hôm nay. Lệnh đang chạy vẫn có dải báo, báo cáo vẫn mở được ở Báo cáo.

## Việc của từng mã

Máy chủ gắn cho mỗi mã một `todo`. `scan.evaluate` và màn hình dùng cùng một hàm:

| `todo` | Khi nào |
|---|---|
| `sell` | Đang giữ mà không có trong kế hoạch, hoặc lần xem lại gần nhất ghi bán |
| `trim` | Có trong kế hoạch, đợt đã tới, tỷ trọng cao hơn mục tiêu quá 0,5 điểm %, dù kế hoạch ghi hành động gì (như `rank.rebalance`) |
| `buy` | Kế hoạch ghi mua hoặc mua thêm, đợt đã tới (đợt 0 hoặc điều kiện đã đạt), tỷ trọng thấp hơn mục tiêu quá 0,5 điểm %, đủ tiền mua ít nhất một cổ phiếu |
| `wait` | Kế hoạch ghi mua hoặc mua thêm, nhưng đợt chưa tới hoặc chưa đủ tiền mặt |
| không có | Còn lại: chỉ giữ, hoặc "Theo dõi" nếu chưa nắm giữ |

Mục tiêu tỷ trọng và các đợt đã tới: lấy từ lần quét hôm nay (lần quét ghi thêm vào nhật ký), nếu không có thì từ báo cáo chiều gần nhất của cùng bản xếp hạng, nếu cũng không có thì tính bằng `rank.allocate` với chỉ đợt 0 được coi là đã tới. Màn hình không tự gọi mạng để tính. Chưa có xếp hạng thì không mã nào có `todo`, trừ mã mà lần xem lại ghi bán.

Khi kế hoạch và lần xem lại nói khác nhau (ví dụ kế hoạch bỏ GAS, lần xem lại ghi giữ), màn ghi cả hai, không chọn hộ.

**Mức cắt lỗ** dùng một quy tắc ở mọi nơi (máy quét, hai màn, tài khoản): mức của lần xem lại mới nhất, trong cùng ngày thì bản chiều trước bản sáng; không có thì lấy mức của kế hoạch. Riêng câu "đóng cửa dưới cắt lỗ" so với mức đang dùng trong phiên, không so với mức mà báo cáo chiều vừa đổi.

## Cảnh báo còn đúng hay không

Mỗi cảnh báo hôm nay có thêm `active`. Mỗi lần quét ghi vào nhật ký những cảnh báo nó đang nêu (mã, loại, mức); cảnh báo còn đúng khi lần quét gần nhất có nêu. Nhật ký cũ không có danh sách này thì coi mọi cảnh báo hôm nay là còn đúng. Quét lỗi thì giữ trạng thái cũ và ghi giờ của lần quét đó. Ngoài phiên không có cảnh báo nào `active`. Danh sách "Xem N cảnh báo hôm nay" vẫn đủ cả ngày; cảnh báo đã qua ghi thêm "đã qua".

## Màn Hôm nay

Hai cột từ 1200px: bên trái là việc, bên phải là số. Hẹp hơn thì cột phải xuống dưới. Điện thoại có thêm hai số "Hôm nay" và "Lãi/lỗ chưa chốt" ngay dưới tiêu đề.

### Tiêu đề

Lấy dòng đầu tiên đúng:

| Khi nào | Tiêu đề |
|---|---|
| Chưa có tài khoản, xếp hạng lẫn lần quét | Chưa có dữ liệu (kèm ba bước: đăng nhập TCBS, thu thập dữ liệu, xếp hạng) |
| Trong phiên, có mã dưới cắt lỗ từ 14:15 | MSN dưới cắt lỗ: quyết định trước phiên ATC |
| Trong phiên, chỉ số vượt ngưỡng giảm tỷ trọng hoặc giảm từ 3% | VNINDEX đang vượt ngưỡng giảm tỷ trọng, chỉ tính khi đóng cửa |
| Trong phiên, có mã có cảnh báo giá còn đúng | Cần xem 2 mã: VCB gần cắt lỗ, ACB trong vùng mua |
| Trong phiên, còn lại | Chưa có gì cần xem ngay |
| Trước phiên, có việc | Kế hoạch hôm nay có 2 việc: ACB mua, MWG giảm bớt |
| Trước phiên, không có việc | Kế hoạch hôm nay không có việc mới |
| Không có phiên | Hôm nay không có phiên |
| Sau phiên, không có giá nào của hôm nay | Chưa có số của hôm nay |
| Sau phiên, có giá đóng cửa nhưng không đọc được tài khoản | Đã có giá đóng cửa, chưa đọc được tài khoản |
| Sau phiên, chưa có giá đóng cửa | Hôm nay lãi 265.000, chưa có kết luận theo giá đóng cửa |
| Sau phiên, đã có giá đóng cửa | Hôm nay lãi 265.000, không mã nào đóng cửa dưới cắt lỗ (hoặc: 1 mã đóng cửa dưới cắt lỗ: VCB) |

"Hôm nay lãi/lỗ" chỉ dùng khi số tài khoản là của hôm nay và mốc so sánh là phiên liền trước; nếu không thì ghi rõ khoảng ngày ("Từ 27/11 tới 30/11 lãi …"). Báo cáo chiều chạy trước 15:00 không được coi là giá đóng cửa (dùng `_price_stamp` của phần 1).

Tiêu đề nêu nhiều nhất 3 mã, sau đó "và 4 mã khác". Dòng phụ bên dưới: số việc còn lại, số lệnh khớp hôm nay, giờ ATC khi cần, hoặc việc nên làm tiếp ("Chạy báo cáo chiều để có giá đóng cửa").

### Các nhóm mã

| Lúc | Nhóm, theo thứ tự |
|---|---|
| Trong phiên | Cần xem bây giờ (cảnh báo giá còn đúng, không tính `to_sell`), Kế hoạch còn mở (`sell`, `trim`, `buy`), Chờ điều kiện, Chỉ giữ, Theo dõi |
| Trước phiên, ngày nghỉ | Việc theo kế hoạch (`sell`, `trim`, `buy`), Chờ điều kiện (`wait`), Chỉ giữ, Theo dõi |
| Sau phiên | Tổng kết, Kế hoạch còn mở, Chờ điều kiện, Chỉ giữ, Theo dõi |

- "Cần xem bây giờ" xếp theo mức (hành động, theo dõi, thông tin) rồi tỷ trọng lớn trước. Nhóm khác xếp theo tỷ trọng rồi mã.
- Mỗi mã nằm ở đúng một nhóm. Nhóm rỗng không hiện. "Chỉ giữ" thu gọn được.
- Mỗi hàng: mã và giá; số cổ phiếu và tỷ trọng; mức cảnh báo kèm giờ; **một câu vì sao**; thước giá; thay đổi hôm nay; lãi/lỗ. Bấm mã để mở chi tiết.
- Câu vì sao tính từ giá hiện tại, không chép lại lời cảnh báo cũ. Ví dụ: "Cách mức cắt lỗ 300 đồng (0,5%). Nếu đóng cửa ở mức đó, lỗ 870.000.", "Không có trong kế hoạch, cần bán. Lần xem lại 02/12 ghi giữ.", "Chờ đợt 3: VNINDEX đóng cửa từ 1.745 trở lên, 2 phiên liên tiếp.", "Chờ đợt 2: từ 40% số mã trên MA50 và khối ngoại mua ròng, 3 phiên liên tiếp.", "Giá đang dưới mức cắt lỗ của kế hoạch, đừng mua theo." (cả khi đợt chưa tới).
- Số cổ phiếu cần bán hoặc mua chỉ hiện khi báo cáo sáng **hôm nay** có, cùng bên với `todo`, lớn hơn 0, lấy số đã qua kiểm tra rủi ro, và ghi "theo báo cáo sáng".
- KILL bật: hàng có `todo` là `buy` ghi "KILL đang bật, không mua mới".

**Thước giá:** mọi hàng cùng tỷ lệ, từ 1,5% dưới cắt lỗ tới 13% trên cắt lỗ, có cắt lỗ, vùng mua, giá vốn, giá. Điểm nằm ngoài khoảng thì đứng ở mép kèm mũi tên. Không có cắt lỗ thì thay thước bằng chữ "Chưa có mức cắt lỗ". Trình đọc màn hình đọc được các mức bằng chữ.

### Tổng kết sau phiên

Kết quả ngày và lãi/lỗ hôm nay của từng mã (cột xanh, đỏ); "Có nên xếp hạng lại không?" với các tín hiệu đang có; ô Báo cáo chiều.

Báo cáo chiều chạy được ngay tại đây bằng API có sẵn, sau một bước xác nhận: "Báo cáo gọi model AI nên tốn tiền. Đã chạy thì không hủy được." Nút không hiện khi TCBS chưa đăng nhập, đang có lệnh khác chạy hoặc mất kết nối; chỗ đó ghi lý do. Đã có báo cáo thì nút là "Đọc báo cáo".

### Cột phải

- **Tài khoản:** hôm nay, tổng tài sản, cổ phiếu, tiền mặt, lãi/lỗ chưa chốt, nếu bán hết. Không đọc được tài khoản thì báo ngay tại đây kèm liên kết đăng nhập.
- **Kế hoạch:** quan điểm (phòng thủ, trung lập, tích cực, giữ tiền mặt), ngày xếp hạng, thanh tỷ trọng gồm thực tế, kế hoạch lúc này, tối đa. Trong phiên và trước phiên có thêm tín hiệu xếp hạng lại. Chưa có kế hoạch thì hiện lệnh để chép.
- **Thị trường:** VNINDEX, VN30, số mã tăng/giảm, trên MA50, trên MA200, khối ngoại, rồi thế giới. Số trong nước không phải của hôm nay thì ghi ngày.

## Màn Chi tiết một mã

Địa chỉ giữ nguyên `#/chart/<MÃ>`.

- **Đầu màn:** nút về màn trước (Hôm nay hoặc Tài khoản), dãy mã để chuyển nhanh, mã, giá, thay đổi, số đang giữ, và cùng câu vì sao như màn Hôm nay.
- **Biểu đồ nến ngày** có khối lượng; 1 tháng hoặc 3 tháng (mặc định 3); nút phiên trước, phiên sau; dòng đọc số Mở, Cao, Thấp, Đóng, %, KL. Đường cắt lỗ, chốt lời, giá vốn, vùng mua. Lệnh thật và giả lập khác nhau rõ, có chú thích. Nến hôm nay ghi "Giá" thay cho "Đóng" khi chưa đóng cửa; khối lượng hôm nay chưa có thì ghi "—".
- **Thiếu dữ liệu:** nến cuối cũ hơn ngày làm việc liền trước, hoặc có dưới 20 phiên, thì báo phía trên biểu đồ ("Dữ liệu đến 02/12") kèm nút tới Thu thập dữ liệu. Hiện dữ liệu thật đang ở tình trạng này.
- **Cột phải:** Các mức giá (xếp cao tới thấp, kèm khoảng cách %), Đang giữ (số lượng, bán được, đang về, giá vốn, lãi/lỗ, hôm nay, tỷ trọng, nếu đóng cửa ở cắt lỗ), Kế hoạch (hành động, vùng mua, tỷ trọng mục tiêu, cắt lỗ, lý do của kế hoạch), Cảnh báo hôm nay.
- **Lệnh:** bảng lọc Tất cả / Khớp thật / Giả lập, mới nhất trước. Ghi rõ lệnh thật chỉ gồm lệnh hệ thống đã ghi lại.
- Mã không có trong kế hoạch lẫn danh mục: giữ câu báo của phần 1.

## API

Chỉ thêm trường, không bỏ trường nào của `/api/overview`, `/api/chart`, `/api/status`:

- `overview.tiles[]`: `todo`, `target` (tỷ trọng mục tiêu, cùng đơn vị với `weight`), `review` (hành động và ngày của lần xem lại), `order` (bên và số cổ phiếu đã qua kiểm tra của báo cáo sáng hôm nay), `waiting_for` (thiếu tiền, hoặc điều kiện của đợt gồm chỉ số, độ rộng và số phiên), các số của dòng tài khoản (`shares`, `unrealized`, `unrealized_pct`, `day`, `at_stop`); `stop` theo quy tắc chung ở trên.
- `overview.alerts[].active`, `overview.fills_today`, `overview.phase`.
- `chart`: `tile` (cùng dữ liệu như trên cho mã đó), `plan_reason`; mỗi cảnh báo có `active`. SSE của biểu đồ gửi cả `tile`, để giá và câu vì sao cập nhật cùng nhau.
- `status`: `llm` và `host`, chuyển từ `/api/office` sang vì cuối màn Tác vụ đang dùng.

Trang mới gặp máy chủ cũ (thiếu `todo`): hiện mã trong một nhóm "Danh mục và kế hoạch", không có câu vì sao, không báo lỗi.

## Bỏ Văn phòng AI

Mục menu, ô tìm, màn, `/api/office` và phần tính trong `views.py` được gỡ. Địa chỉ cũ chuyển hướng:

| Cũ | Mới |
|---|---|
| `#/office` | `#/` |
| `?room=market` | `#/?section=market` |
| `?room=strategy` | `#/?section=plan` |
| `?room=trading` | `#/?section=holdings` |
| `?room=risk` | `#/?section=alerts` |
| `?room=account` | `#/account` |
| `?room=analysts`, `news`, `debate` | `#/control?filter=research` |

`#/?section=holdings|alerts|market` và `#/?symbol=` vẫn chạy trên màn mới. `section=alerts` mở sẵn danh sách cảnh báo; `symbol=` mở nhóm "Chỉ giữ" nếu mã nằm trong đó.

## Kiểm tra

- **Python:** từng dòng của bảng `todo`, gồm 4 mã ngoài kế hoạch và mã thiếu tiền; `todo` khớp bên mua/bán với `rank.rebalance` trên cùng dữ liệu; `scan.evaluate` chỉ đổi ở cảnh báo vượt tỷ trọng và mức cắt lỗ mới nhất; `active` khi mã quay lại trên cắt lỗ, khi vừa khởi động lại, ngoài phiên; `order` chỉ của hôm nay; không gọi mạng.
- **Vitest:** từng dòng của bảng tiêu đề; mỗi mã đúng một nhóm; câu vì sao; thước khi thiếu cắt lỗ và khi vượt khoảng; xác nhận trước khi chạy báo cáo; chuyển hướng cũ; máy chủ cũ.
- **Chạy thật, chỉ đọc:** bản sao nhật ký ngày 02/12 và số thật hiện tại, 1440/1024/390/360px, sáng và tối, không tràn ngang.
- Câu vì sao và tiêu đề được đối chiếu với cảnh báo thật của ngày 01/12 và 02/12.

## Rủi ro

- Tài khoản có thể có một mã chiếm phần lớn vốn; cột kết quả theo mã phải chia theo mã lớn nhất, không theo một mức cố định.
- Lần quét ghi thêm mục tiêu, các đợt đã tới và cảnh báo còn đúng vào nhật ký. Nhật ký cũ không có thì dùng cách thay thế ở trên.
- Sửa quy tắc cắt lỗ làm đổi mức mà `scan` và Telegram đang dùng. Đây là sửa lỗi, nhưng số cảnh báo có thể khác trước.
- Gỡ Văn phòng AI xóa nhiều test. Test nào kiểm tra quy tắc còn dùng (khối ngoại, số mã tăng/giảm, chữ của KILL) phải chuyển sang màn mới.
