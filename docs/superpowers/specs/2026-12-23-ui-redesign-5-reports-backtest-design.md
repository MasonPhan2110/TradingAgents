# Thiết kế lại giao diện, phần 5: Báo cáo và Backtest

Ngày 23/12/2026. Trạng thái: người dùng đã duyệt ngày 23/12/2026. Sửa sau khi duyệt: bỏ ý "báo cáo hiện hai lần", vì kiểm tra tên file thật cho thấy bản cũ là file, bản mới là thư mục, không trùng nhau.

## Mục đích

Đọc báo cáo dài thoải mái, tìm lại được báo cáo cũ; và chạy backtest có số đúng, tua được. Đây là phần cuối của đợt làm lại giao diện.

**Bố cục, chữ, hình và trạng thái lấy đúng từ `docs/design/prototype-source.html`** (dòng 330–331, `manBC`, `manBT` ở dòng 643–672 và CSS của `.dbc`, `.doc-luoi`, `.muc-luc`, `.bai`, `.bt-*`). Tài liệu này chỉ ghi phần file thiết kế không có: dữ liệu thật lấy từ đâu và các tình huống ngoài thiết kế.

**Lỗi hiện tại phải hết** (đã chạy thử backtest trên bản sao dữ liệu ngày 23/12/2026):

- **Backtest quá chậm:** sau 4 phút mới qua khoảng 18 trong 46 phiên. Một câu lệnh đọc giá đóng cửa mất 15 giây mỗi phiên; viết lại thì cả 46 phiên chạy trong khoảng 1 giây.
- **Backtest nhìn trước tương lai:** kế hoạch lưu lúc 23:11 ngày 02/11 được dùng để mua lúc 09:15 cùng ngày.
- **Backtest đổi đồng hồ của cả chương trình** trong lúc chạy. Lần quét giá chạy cùng lúc có thể ghi sai giờ.
- **Đổi tốc độ khi đang chạy không có tác dụng.** Dừng hẳn thì mất kết quả.
- **Phân tích NVDA, BTC và GC=F** bị xếp nhầm: hai mã đầu nằm trong "Ranking", GC=F không thuộc loại nào.

## Cách làm

| Việc | Cách chọn | Cách khác, vì sao không chọn |
|---|---|---|
| Chạy backtest | Máy chủ tính một lần hết mọi phiên rồi trả về; phát, tạm dừng, tốc độ và tua đều làm trong trình duyệt | Giữ máy chủ phát từng phiên: tua là phải tính lại từ đầu, và phải giữ nhiều trạng thái chạy ngầm |
| Biểu đồ backtest | Hình SVG như file thiết kế | Thư viện biểu đồ nến: thừa cho hai đường, và khác bản thiết kế |
| Mục lục báo cáo | Lấy từ tiêu đề trong chính báo cáo | Viết mục lục riêng khi tạo báo cáo: báo cáo cũ sẽ không có |

## Báo cáo (`#/reports`)

**Danh sách**

- Nhóm theo ngày, mới nhất trước. Mỗi dòng là tên và giờ, ví dụ "Báo cáo sáng 22/12", "Phân tích HPG", "Xếp hạng VN30".
- Bộ lọc: Tất cả, Báo cáo sáng, Báo cáo chiều, Phân tích mã, Xếp hạng, kèm số lượng. Chỉ tên rổ đã biết (VN30) mới là xếp hạng; còn lại là phân tích mã.
- Ô tìm khớp với mã, tên và ngày (`21/12`, `21/12/2026`), không phân biệt dấu và chữ hoa.
- Dòng phụ ghi "N báo cáo". Bản thiết kế ghi "gần đây", nhưng danh sách thật là toàn bộ.

**Đọc**

- **Báo cáo sáng, chiều:** đọc liền một bài, mục lục lấy từ các tiêu đề. Bản từ 16/11/2026 lưu thành thư mục nhiều file nhỏ; máy chủ ghép lại thành một bài.
- **Xếp hạng** dạng thư mục: danh sách file bên trái, nút Trước và Tiếp ở cuối bài.
- **Phân tích mã và xếp hạng cũ** chỉ có một file: đọc liền một bài có mục lục.
- Mục lục gồm hai cấp tiêu đề đầu; mục lục dài thì tự cuộn riêng.
- Tên file hiện bằng tiếng Việt, ví dụ "Quyết định của CIO", "Quan điểm thị trường", "Phản biện danh mục". File lạ giữ tên gốc.
- Tên tiếng Anh ở đầu bài ("Daily morning report") được thay bằng tên tiếng Việt. Tiêu đề mục do chương trình đặt (tên agent, tên phần) cũng hiện bằng tiếng Việt; nội dung bên trong giữ nguyên.
- Địa chỉ ghi báo cáo và file đang đọc, nên nút Back của trình duyệt và liên kết đều đúng. Liên kết cũ `?report=` và `?filter=` vẫn chạy.
- Đang đọc mà có báo cáo mới thì chỗ đang đọc không đổi.

**An toàn:** báo cáo có chữ do model viết và chữ từ báo chí. Mã HTML trong báo cáo hiện thành chữ thường, không được chạy. Liên kết ngoài chỉ nhận `http`, `https` và mở tab mới.

**Tình huống:** đang tải; không đọc được danh sách (có nút Thử lại); chưa có báo cáo; không có kết quả lọc; báo cáo trong liên kết không còn; một file không đọc được.

## Backtest (`#/replay`)

**Cách tính**

- Chạy bằng tài khoản giả lập sẵn có: cùng luật khớp lệnh, phí, thuế và giới hạn rủi ro. Không gọi model, không tốn tiền.
- **Bắt đầu từ phiên đầu tiên có kế hoạch**, để so với VN30 trên cùng khoảng thời gian. Với dữ liệu hiện có là 21 phiên, từ 03/11 tới 02/12/2026. Bản cũ tính cả 24 phiên đầu chỉ giữ tiền mặt.
- Mỗi sáng chỉ dùng thứ đã có trước 08:30 hôm đó: kế hoạch đã lưu, chỉ số và độ rộng của các phiên trước.
- Tài khoản tạm nằm trong thư mục tạm và bị xóa khi tính xong. Tài khoản giả lập của người dùng không bị đụng tới.
- Không đổi đồng hồ chung của chương trình.

**Màn hình**

- Ô vốn mặc định 300.000.000, tối thiểu 10.000.000. Máy chủ cũng kiểm tra lại.
- Tốc độ ×1 là 1 phiên mỗi giây; mặc định ×10.
- Kéo thanh "Tua tới phiên" thì các số, vị thế và lệnh đổi theo ngay.
- "Dừng hẳn" giữ kết quả tới phiên đó.
- Rời màn rồi quay lại thì còn kết quả, ở trạng thái tạm dừng. Tải lại trang thì mất.
- Dòng phụ có thêm khoảng dữ liệu, ví dụ "Dữ liệu 03/11 đến 02/12/2026".
- Bảng lệnh khớp hiện 8 lệnh gần nhất như bản thiết kế, có nút xem tất cả.

**Tình huống**

- **Đang tính:** nút khóa và ghi "Đang tính…".
- **Chưa có dữ liệu 1 phút:** ghi rõ và có nút tới Thu thập dữ liệu.
- **Chưa có kế hoạch nào trong khoảng dữ liệu:** ghi rõ, không vẽ đường.
- **Không lấy được VN30:** cột VN30 và Alpha hiện "—" kèm lý do. Bản cũ hiện 0%, trông như VN30 không đổi.
- **Một mã thiếu giá trong một phiên:** dùng giá gần nhất trước đó.

## Máy chủ

- Thêm `POST /api/backtest` nhận vốn, trả về toàn bộ các phiên. Bỏ các địa chỉ `/api/replay/*` và phần gửi backtest qua kênh đẩy.
- `GET /api/reports` thêm giờ, sửa phân loại.
- `rank.watch` và `paper.place` nhận thêm thời điểm tính. Không truyền thì chạy y như hiện nay, nên lệnh sáng, chiều và tài khoản giả lập không đổi.

## Không làm

- Backtest của `tradingagents backtest` (chạy lại agent, tốn tiền model).
- Chọn khoảng ngày, chiến lược khác, lưu hoặc so sánh nhiều lượt.
- Tìm trong nội dung báo cáo, xóa hoặc sửa báo cáo, dịch nội dung báo cáo cũ.
- Thư mục cũ `logs/_replay` để nguyên; không còn dùng, người dùng tự xóa nếu muốn.

## Kiểm tra

- **Test Python:** kế hoạch lưu buổi tối không được dùng sáng cùng ngày; đồng hồ chung không đổi; không ghi gì vào `results_dir`; thiếu VN30, thiếu dữ liệu, thiếu kế hoạch; vốn sai; phân loại và ghép báo cáo.
- **Test giao diện:** lọc, tìm, mục lục, Trước và Tiếp, HTML lạ không chạy, phát, tạm dừng, tua, dừng hẳn, quay lại màn.
- **Chạy thật, chỉ đọc:** backtest trên bản sao dữ liệu thật, mở các báo cáo thật. Xem bằng Chrome ở 1440, 1024, 390 và 360, nền sáng và tối.
- Cập nhật `HUONG_DAN.md` mục 3m, `HANDOFF.md` và codegraph.
