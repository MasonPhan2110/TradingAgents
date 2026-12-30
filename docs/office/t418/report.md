# Task 418 · Dòng tiền và cung cầu cho Market Analyst

## Thay đổi

- AC-1–11. Tính dòng tiền chủ động, cửa sổ 15 phút, trung bình 5 và 20 phiên, dòng tiền theo nhóm và khối ngoại, lệnh lớn, mức giá khớp, giá bình quân, sổ lệnh và giao dịch thỏa thuận.
- AC-12–22. Lượt chạy ngày quá khứ đọc dữ liệu đã lưu theo ngày yêu cầu. Lượt chạy trực tiếp ưu tiên kho và stream còn mới, dùng REST cho phần thiếu, xác minh ngày phiên và gắn nhãn tạm thời trong phiên.
- AC-23–29. Sau khi phiên đóng, lưu phần dữ liệu đã xác minh theo định dạng của `collect`. Giữ kết quả phân tích khi lưu gặp lỗi và giữ riêng trạng thái của lần thu thập `collect`.
- AC-30–40. Giới hạn tốc độ GET và lượt thử lại, ghi lý do theo phần dữ liệu bị thiếu. Văn bản gửi cho agent có nguồn, đơn vị, ngày và độ phủ phiên.
- AC-41–46. Đăng ký `get_order_flow` cho Market Analyst, ràng buộc mã và ngày theo lượt phân tích, cập nhật hướng dẫn trích dẫn số liệu. Kiểm thử đầu cuối bao gồm cổ phiếu Mỹ và cổ phiếu Việt Nam khi TCBS chưa đăng nhập.
- AC-47–50. Cập nhật `HUONG_DAN.md`, `CLAUDE.md` và sơ đồ mã. Kiểm thử toàn bộ trên nhánh s9 đã chứa s1–s8 và ghi lượt kiểm tra trực tiếp trong [live-check.md](live-check.md).

## Kiểm thử

- Chạy `PATH=/usr/bin:/bin:/usr/sbin:/sbin PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider -o faulthandler_timeout=90` trên worktree s9 ở commit `6bf80afc4453e6d2b514e368e451b63e41c114d5`. Kết quả `4199 passed, 2 skipped, 1 deselected, 34 warnings in 401.79s (0:06:41)`.
- Các bài kiểm thử order flow dùng dữ liệu giả và SQLite tạm để kiểm tra số liệu, ngày phiên, nguồn, lưu dữ liệu, lỗi REST/SQLite và việc cấp công cụ cho Market Analyst. Nhóm kiểm thử tài liệu và sơ đồ mã đạt 11 bài. PATH được giới hạn vào công cụ hệ thống vì một test CLI cũ gọi đăng nhập Claude nếu tìm thấy `ant` trên máy.
- `scripts/codegraph.py --check` đạt. Ruff 0.17.2 từ môi trường cục bộ báo cùng 61 kết quả trên nhánh tích hợp trước s9 và trên s9 khi bỏ qua vị trí dòng/cột. Số kết quả mới là 0.

## Kiểm tra thực tế và giới hạn

- Lượt kiểm tra FPT.VN lúc 13:40 ngày 30/12/2026 gửi 41 GET đến TCBS trong 17,062 giây. Hai yêu cầu đối chiếu riêng cho thấy khối lượng mua và bán của khối ngoại lần lượt khớp 266.856 và 380.170 cổ phiếu. Room chênh 200 cổ phiếu giữa hai lần đọc. Tỷ lệ mua khớp ở độ chính xác TCBS công bố.
- Market Analyst chạy bằng Claude Sonnet 5.5 với kết quả trực tiếp đã ghi lại. Báo cáo gọi công cụ một lần, ghi đúng số khối ngoại, ngày phiên và nhãn tạm thời. Văn bản công cụ và báo cáo nằm trong [live-check.md](live-check.md).
- Lượt trực tiếp diễn ra trong phiên. Không phát sinh trạng thái lưu và cơ sở dữ liệu tạm không được tạo. Việc lưu sau phiên được kiểm tra bằng dữ liệu giả.
- Một lượt kiểm thử trước gặp lỗi gián đoạn ở bài backup khi stream đang ghi. File tạm `market.db-journal` biến mất lúc đóng gói. Bài này đạt trong lượt kiểm thử toàn bộ được ghi ở trên.
- Tester tự động của s9 dừng vì giới hạn tuần của Claude. Codex kiểm thử, rà soát QC và lập báo cáo thủ công trong phiên này.

## Điểm khác với thiết kế

- s2 dùng một kết nối SQLite chỉ đọc với thời gian chờ một giây. Các hàm đọc sẵn có mở kết nối riêng cho từng truy vấn và `collect.py` thuộc s1. Cách triển khai này giữ hợp đồng dữ liệu và dừng đọc ngay khi gặp lỗi SQLite đầu tiên.
- s6 làm theo AC-17, kiểm tra 20 ngày làm việc gần nhất trước phiên để quyết định tải tháng tỷ lệ, kể cả khi bản ghi của phiên hiện tại có trạng thái `ok`.

## Nhánh tích hợp

`office/t418/main` chờ Duyệt 3. Nhánh cơ sở và remote chưa nhận thay đổi.
