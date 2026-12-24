# t353: Máy chủ giao diện chạy được lệnh xếp hạng lại (`rank`)

`POST /api/run/rank` giờ chạy `tradingagents.rank.run` trong luồng nền, trên rổ của giao diện, với tùy chọn mặc định của CLI. Cả ba phần việc đã làm xong, không phần nào bị bỏ qua. Trang web chưa được đổi (thuộc tác vụ `rank-control`), nên còn vài chỗ hiển thị chưa đúng với `rank`, xem mục Rủi ro.

## Đã làm gì

**Khởi chạy** (`tradingagents/ui/runner.py`)

- **AC-1, AC-2:** route trả `started` ngay; `rank.run` được gọi một lần với rổ và config của máy chủ, không truyền thêm tùy chọn nào, nên dùng mặc định (top 10, shortlist 15, deep 0, có bối cảnh và quan điểm thị trường, trần ngành 35%, tính đến hôm nay).
- **AC-3, AC-4, AC-5:** đang có lệnh chạy thì trả 409; yêu cầu từ trang khác trả 403; không có runner trả 503; lệnh không tồn tại vẫn trả 400.

**Tài khoản**

- **AC-6, AC-9:** có `tcbs` thì danh mục đọc được được truyền vào `rank.run`; không cấu hình danh mục thì `book=None`.
- **AC-7, AC-8:** không đọc được tài khoản TCBS thì lệnh dừng với lỗi tiếng Việt kèm nguyên nhân, `rank.run` không được gọi, bước đầu là `error`, các bước sau là `not_run`.
- **AC-10:** báo cáo sáng, chiều và phân tích một mã vẫn chạy tiếp khi không có tài khoản.

**Tiến độ** (`tradingagents/ui/progress.py`, `tradingagents/rank.py`)

- **AC-11, AC-12:** chín bước `settle`, `screen`, `context`, `stance`, `cards`, `recall`, `debate`, `cio`, `report`, nhãn tiếng Việt, ghi đúng bước nào gọi model.
- **AC-13:** `rank.run` gửi thêm một thông báo `Writing the report` trước khi viết báo cáo. Đây là thay đổi duy nhất trong `rank.py`.
- **AC-14, AC-15:** thông báo `Card` đến cùng lúc từ nhiều luồng hay đến muộn không làm sai bước.
- **AC-16, AC-17:** `rank.run` ném lỗi thì bước đang chạy là `error` và chạy được lệnh mới; các bước của sáng và chiều không đổi.

**Kết quả**

- **AC-18, AC-19, AC-20:** `report` là tên thư mục do chính lần chạy này viết, mở được qua `GET /api/reports/{report}`; lần chạy không có thư mục báo cáo thì `report` là `null`, không lấy báo cáo khác.
- **AC-21, AC-22:** không đọc được quyết định của CIO thì lệnh kết thúc bằng `error`, nói rõ không lưu kế hoạch mới và kế hoạch cũ vẫn dùng, kèm tên thư mục báo cáo tranh luận nếu có. Bước `cio` là `error`, bước `report` là `done`.

**Lịch sử, log, tài liệu**

- **AC-23, AC-24, AC-25:** mỗi lần chạy vào `runner.history`; log và lỗi vẫn che số tài khoản và khóa; `/api/tasks` vẫn đúng bảy tác vụ.
- Thêm một câu trong `HUONG_DAN.md` và một dòng trong `CHANGELOG.md`.

Thuật toán xếp hạng, tùy chọn CLI và bot Telegram không đổi; không có đoạn nào đặt lệnh giao dịch. CLI `rank` sẽ hiện thêm dòng `Writing the report` trong vòng chờ.

## Test

- `tests/test_ui_rank_command.py` (mới): khởi chạy, 409/403/503, tài khoản.
- `tests/test_ui_rank_result.py` (mới): tên báo cáo, quyết định không đọc được, lịch sử, che thông tin, nhiều luồng, `/api/tasks`.
- `tests/test_ui_progress.py`, `tests/test_rank.py` (bổ sung): các bước và thứ tự thông báo của `rank.run` chạy với model giả.
- `tests/test_ui_runner.py`, `tests/test_ui_app.py`: đổi tên lệnh "không tồn tại" từ `rank` sang `nope`.

Test runner và route dùng `rank.run` giả; test của `rank.run` dùng model giả.

Lệnh: `.venv/bin/python -m pytest -q`. Kết quả mới nhất: **2817 passed, 2 skipped, 1 deselected**, 24 cảnh báo (414 giây). Hai test bị bỏ qua vì máy thiếu `langchain_aws` và `flock`.

Khi viết báo cáo này, tôi chạy lại riêng sáu tệp test nói trên: **199 passed**.

## Khác với thiết kế kỹ thuật

- **s2:** test mới nằm trong tệp mới `tests/test_ui_rank_command.py` thay vì nối vào `tests/test_ui_runner.py` và `tests/test_ui_app.py`, theo quy tắc cho tệp dùng chung.
- **s3:** test mới nằm trong tệp mới `tests/test_ui_rank_result.py` thay vì thêm vào `tests/test_ui_runner.py`, `tests/test_ui_app.py` và `tests/test_ui_progress.py`, cùng lý do.

## Rủi ro còn lại

**Trang web khi có một lần chạy `rank`** (đọc từ mã trong `ui/src`, chưa mở trình duyệt để thử):

- Màn Chạy có nút **"Chạy lại từ đầu"** khi lệnh lỗi. Với `rank`, nút này không bị khóa theo trạng thái đăng nhập TCBS, và sau khi xác nhận sẽ gọi `POST /api/run/rank`, tức là **chạy xếp hạng thật và tốn tiền model**. Hộp xác nhận gọi nó là "Báo cáo".
- Trang chưa biết tên lệnh này: tiêu đề và dòng hoạt động chỉ ghi "lệnh", dải trạng thái đang chạy không hiện.
- Các bước `settle`, `context`, `stance`, `cards`, `recall`, `debate`, `cio` hiện bằng mã thô. Tác vụ `rank-control` cần đặt tên cho chúng.

**Chưa được kiểm chứng:**

- Chưa chạy `rank` thật với model, mạng hay tài khoản TCBS. Nên chạy thử một lần qua route trước khi dựa vào nó.
- Chưa chạy lint (`uvx ruff check tradingagents cli tests`): lệnh cần được cho phép trong phiên viết báo cáo này.
- Test mở báo cáo (AC-19) tạo thư mục bằng `daily.write_parts_dir`, hàm mà `rank.write_report` cũng dùng, chứ không gọi `rank.write_report`.

**Giới hạn cần biết:**

- Đã chạy thì không hủy được.
- Quy tắc "mỗi lúc một lệnh" chỉ áp dụng cho các lệnh của máy chủ giao diện. Nó không chặn một lần `rank` chạy cùng lúc từ terminal hay bot Telegram.
- Tiến độ dựa vào chữ của thông báo `progress`. Đổi chữ trong `rank.run` sẽ làm bước đứng yên; test chạy với model giả sẽ phát hiện.

## Kết quả nằm ở đâu

Trên nhánh tích hợp `office/t353/main`. Chưa gộp gì vào nhánh gốc `vn-market` và chưa đẩy lên đâu cả.
