# Thiết kế lại giao diện, phần 4: Tác vụ và hệ thống

Ngày 23/12/2026. Trạng thái: người dùng đã duyệt ngày 23/12/2026.

## Mục đích

Biết hệ thống có chạy được không, chạy một lệnh, và theo dõi lệnh đó tới từng bước hoặc từng agent.

**Bố cục, chữ, hình và trạng thái lấy đúng từ `docs/design/prototype-source.html`** (dòng 315–329, 398–412, 540–600), gồm hình văn phòng 5 phòng, 12 agent. Tài liệu này chỉ ghi phần file thiết kế không có: dữ liệu thật lấy từ đâu và các tình huống ngoài thiết kế.

**Lỗi hiện tại phải hết:**

- Trang chỉ biết "đang chạy, xong, lỗi" và một khối log, không biết đang ở bước nào.
- Thu thập dữ liệu không báo tiến độ. Bấm trong phiên thì luôn lỗi, vì chỉ chạy được sau 15:00.
- Màn đang mở không thấy lệnh do tab khác chạy.
- Khởi động lại máy chủ sau 15:00 của ngày lễ giữa tuần thì trang ghi "sau phiên" và mời chạy báo cáo chiều.

## Cách làm

| Việc | Cách chọn | Cách khác, vì sao không chọn |
|---|---|---|
| Trạng thái từng agent | Lệnh phân tích gọi thêm một hàm sau mỗi bước của graph; máy chủ đổi thành trạng thái và nội dung từng agent | Đọc màn hình terminal của lệnh: nội dung phe mua và phe bán đè lên nhau, mất lượt trước |
| Bước của báo cáo sáng, chiều | Các mốc mà lệnh đã báo sẵn, gắn với một danh sách bước cố định | Đoán từ log: đổi một câu log là sai |
| Gửi lên trang | `/api/status` mang tóm tắt; màn đang chạy hỏi `/api/run` mỗi 2 giây | Thêm kênh đẩy riêng: thêm mã mà không nhanh hơn đáng kể |

## Hai màn và một địa chỉ mới

- **`#/control`, Tác vụ và hệ thống:** chạy lệnh, trạng thái 7 tác vụ, hoạt động hôm nay; bên phải là đăng nhập TCBS, hệ thống, phân tích AI hôm nay.
- **`#/run`, màn chạy:** lệnh đang chạy hoặc vừa xong. Dải lệnh ở các màn khác trỏ tới đây. Chưa có lệnh nào thì chuyển về `#/control`.
- **`#/reports`, Báo cáo:** danh sách và nội dung báo cáo rời khỏi `#/control`, giữ hình thức hiện nay; phần 5 mới làm lại. Liên kết cũ (`#/control?section=reports`, `?report=`, `?filter=`) tự chuyển.

## Dữ liệu thật thay cho dữ liệu mẫu

**Phân tích một mã**

- Mỗi agent có: trạng thái, giờ bắt đầu, giờ xong, số lượt, nội dung đã viết. Bốn agent phòng Phân tích chạy cùng lúc; các phòng sau lần lượt từng agent.
- Nội dung chỉ có khi agent viết xong một lượt; không hiện chữ đang gõ dở.
- Kết luận đọc bằng hàm đọc xếp hạng đã có. Không đọc được thì tiêu đề ghi "đã xong, chưa đọc được kết luận", không ghi "Hold".
- Ô mã nhận "HPG" và tự thêm ".VN"; vẫn nhận "HPG.VN". Mã VN có thể gồm chữ và số, ba ký tự.

**Báo cáo sáng và chiều:** sáu bước mỗi lệnh, đúng tên trong file thiết kế; mã hiện nay đã đi qua đúng các bước đó. Bước "Phân tích tin" và "Đánh giá danh mục" có gọi AI.

Bước mà lần chạy đó không cần thì ghi "Bỏ qua".

**Thu thập:** mã đang tải và số mã đã xong trên tổng số thật, không cố định 30.

**Hoạt động hôm nay:** lệnh đã chạy từ trang, báo cáo và lần thu thập đã ghi trong ngày (kể cả chạy từ terminal), cảnh báo trong nhật ký. Khởi động lại máy chủ thì mất phần "bắt đầu" và "lỗi" của lệnh, vì chúng không được ghi ra file.

**Phân tích AI hôm nay:** mọi mã có báo cáo phân tích trong ngày, kết luận từng mã, và số mã nghiêng mua, trung lập, nghiêng bán, chưa rõ.

**Trạng thái 7 tác vụ:** máy chủ tính, trang chỉ hiện chữ.

**Ngày lễ:** máy chủ mở sau 15:00 ngày thường mà nhật ký không có lần quét nào của hôm nay thì đọc chỉ số một lần để biết có phiên hay không. Không đọc được thì giữ như hiện nay.

## Tình huống ngoài thiết kế

| Tình huống | Màn hiện |
|---|---|
| Một agent phòng Phân tích lỗi | "Phòng Phân tích báo lỗi lúc 10:44. Không xác định được agent nào lỗi." |
| Lệnh lỗi trước khi agent nào chạy (thiếu API key, sai mã) | "Không bắt đầu được", kèm nội dung lỗi; không tô phòng nào |
| Tắt máy chủ khi lệnh đang chạy | Lệnh mất. Mở lại thì màn về trạng thái chưa có lệnh; không tự chạy lại |
| Tab khác chạy lệnh | Màn này thấy trong vòng 10 giây, các nút khóa lại |
| Hai tab cùng bấm | Lệnh thứ hai bị từ chối: "Đang có lệnh khác chạy. Mỗi lúc chỉ chạy một lệnh." |
| Thu thập trong phiên | Nút khóa, ghi "Chạy được sau 15:00". Cuối tuần và ngày lễ thì chạy được |
| Đăng nhập TCBS lỗi | Giữ ô nhập, ghi lý do thật. Không hiện hay ghi OTP ở đâu |
| Lệnh từ terminal đang chạy | Trang không thấy; ghi trong hướng dẫn |

## Không đổi

- Mỗi lúc một lệnh, không hủy được, lệnh gọi AI phải xác nhận. Xác nhận nằm trong trang, không dùng hộp thoại trình duyệt.
- KILL chỉ xem. Không có nút đặt lệnh. Không tự chạy lệnh nào khi mở trang.
- Log và nội dung lỗi vẫn qua bộ lọc che thông tin nhạy cảm (`redact`) như hiện nay.
- Lệnh chạy từ terminal hoạt động y như cũ.
- Điện thoại và cửa sổ hẹp: ẩn hình, dùng danh sách phòng, đúng như thiết kế.
- Hình không phải nơi duy nhất nói trạng thái: mỗi phòng và agent đều có chữ. Tắt chuyển động khi hệ điều hành yêu cầu.

## Phạm vi

**Làm:** hai màn trên, chuyển Báo cáo sang `#/reports`, dữ liệu tiến độ ở máy chủ, sửa lỗi ngày lễ, `HUONG_DAN.md` 3m, `HANDOFF.md`, code graph.

**Không làm:** hủy lệnh giữa chừng, lưu lịch sử lệnh ra file, chạy `rank` từ trang, thiết kế lại Báo cáo, Backtest và Cài đặt.

## Kiểm tra

- Tiến độ được thử bằng chuỗi bước giả, không gọi model: 1 và 2 lượt tranh luận, lỗi ở từng phòng, bước bị bỏ qua.
- Mỗi dòng của bảng tình huống có một test.
- Chạy thật: thu thập và các màn xem bằng Chrome trên thư mục tạm, 1440, 1024, 390, 360px, sáng và tối. **Phân tích một mã thật tốn tiền model, nên tôi sẽ hỏi trước khi chạy.**
