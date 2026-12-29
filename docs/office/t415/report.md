# t415: đọc phần còn lại của API thị trường cơ sở TCBS

**Tóm tắt:** sáu hàm đã viết xong và qua test với câu trả lời mẫu. **Chưa đơn vị hay định dạng nào được xác minh với TCBS thật**, vì lần chạy thật bị từ chối đăng nhập (HTTP 401). Cần chạy lại trước khi task khác lưu hay dùng số liệu này.

## Đã làm

Module mới `tradingagents/dataflows/vendors/tcbs_market.py` và file test `tests/test_tcbs_market.py`. Chưa nơi nào gọi tới, không có thay đổi người dùng nhìn thấy.

| Hàm | Nội dung |
|---|---|
| `supply_demand_windows` | cung cầu trong ngày theo khung 15 hoặc 60 phút, theo nhóm nhà đầu tư |
| `supply_demand_day` | tỷ lệ cung cầu trong ngày |
| `supply_demand_month` | tỷ lệ cung cầu một tháng, tự suy ra năm |
| `trades` | khớp lệnh trong ngày, đọc hết các trang, cũ nhất trước |
| `board` | bảng giá cả rổ trong một request, 3 mức giá mua/bán, room ngoại |
| `put_through` | giao dịch thỏa thuận của HOSE, HNX, UPCOM |

Theo tiêu chí trong `requirements.md`:

- **Cách gọi và lỗi (AC-1 đến AC-5):** mặc định dùng `tcbs._get`, cho truyền `get` giả hoặc `collect.Client(...).call`. Mã không phải cổ phiếu niêm yết bị từ chối trước khi gửi request. Lỗi từ `get` đi thẳng tới nơi gọi, và `trades` không trả danh sách dở dang.
- **Cung cầu (AC-6 đến AC-12):** kiểm tra `group` và `window` trước khi gửi, giờ chuẩn `HH:MM:SS`, `at` theo giờ Hà Nội, dòng tháng có ngày sai bị bỏ kèm cảnh báo.
- **Khớp lệnh (AC-13, AC-14):** 100 dòng một trang, `side` là `buy`, `sell` hoặc `None`, kết thúc sớm thì ghi cảnh báo.
- **Bảng giá (AC-15 đến AC-20):** giá 0 thành `None`, khối lượng và room bằng 0 giữ `0.0`.
- **Thỏa thuận (AC-21 đến AC-23):** `floor` 1, 2, 3; `time` và `status` giữ nguyên như TCBS gửi.
- **Câu trả lời rỗng hoặc hỏng (AC-24, AC-25):** `NoMarketDataError` khi không còn dòng dùng được; số không đọc được là `None`.
- **Đơn vị (AC-26):** giá trị được chuyển nguyên, không quy đổi, với giả định giá là VND và khối lượng là cổ phiếu. **Chưa xác minh.**
- **Test và phạm vi (AC-27, AC-28):** test đạt; kết quả ruff chưa được xác nhận (xem bên dưới). So với `vn-market` chỉ có module, file test và `docs/office/t415/` thay đổi. `collect.py`, `tcbs.py` và các tài liệu chung giữ nguyên.
- **Chạy thật (AC-29 đến AC-32):** đã thử một lần, chỉ đọc. Docstring ghi "not verified" kèm lý do cho từng điểm, nêu TCBS không công bố ngưỡng sheep/wolf/shark, và nêu giới hạn của `trades`.

## Test

- Lệnh: `.venv/bin/python -m pytest -q`
- Kết quả mới nhất: **3073 passed, 2 skipped, 1 deselected** (410,74 giây), có 34 cảnh báo. Hai test bị bỏ qua vì thiếu `langchain_aws` và chưa cài `flock`.
- Test của task nằm ở `tests/test_tcbs_market.py`, dùng câu trả lời mẫu, đánh dấu `unit`, không ra mạng.

## Rủi ro còn mở

**Cần làm trước khi dùng số liệu:**

- **Chưa có câu trả lời thật nào được xem.** Lần chạy ngày 2026-12-29 lúc 11:21 giờ Hà Nội bị HTTP 401 ở mọi request. Lần đó dùng Python hệ thống nên không đọc được phiên đăng nhập của vnstock, chỉ thử được token dự án đã lưu.
- **Các điểm chưa xác minh:** `bup`, `sdp` là tỷ lệ 0-1 và cộng lại bằng 1; `bsr` chia gì; `timeWindow=60` với `tWindow=15` có ra khung 60 phút không; `s` là mili giây và khớp giờ với `t`; đơn vị của `bu`, `sd`, khối lượng bảng giá, `room`, `vol`; giá, `totalVal`, `val` là VND; chữ của `a`; thứ tự dòng của TCBS; định dạng và múi giờ của `time` thỏa thuận.
- **Nếu TCBS trả mới nhất sau cùng** (ngược với giả định), `trades` sẽ trả danh sách bị đảo thứ tự.
- **Cách xử lý:** đăng nhập TCBS rồi chạy lại cả sáu hàm bằng Python của `.venv`. Khi cập nhật docstring theo kết quả, phải sửa cả hai test đang đòi câu "not verified" và "HTTP 401" (`test_each_point_of_the_live_check_is_marked_seen_or_not`, `test_each_function_says_what_was_not_verified_and_why`).

**Khác:**

- **Ruff:** s2 và s3 không chạy được `uvx ruff check tradingagents cli tests`, và bước viết báo cáo này cũng không. Nên chạy tay một lần.
- **`trades` trong phiên** có thể lặp hoặc sót dòng khi trang dịch chuyển. Mã cổ phiếu sôi động tốn nhiều request, nên truyền client có giới hạn tốc độ.
- **Trường hợp hiếm trong `trades` (đọc từ mã, chưa test):** nếu TCBS không gửi `total` và trang nào cũng đủ 100 dòng (ví dụ bỏ qua tham số `page`), vòng lặp không dừng.
- **Script chạy thật không được commit**, nên việc không in token và giới hạn tốc độ trong lần chạy đó không kiểm tra lại được từ repository.

## Khác với thiết kế kỹ thuật

- **s1:** `_num` cũng biến `OverflowError` từ số nguyên quá lớn thành `None`, vì `tcbs._number` không bắt lỗi này.
- **s1:** thêm hàm phụ `_usable` để ném `NoMarketDataError` khi không còn dòng nào; s2 dùng lại được.
- **s1:** `trades` giữ `total` TCBS nêu lần cuối nếu trang sau không có (ví dụ 404 trả `{}`), để kết thúc sớm vẫn có cảnh báo.
- **s1:** `s` bằng 0 hoặc âm cho `at: None` thay vì một giờ của năm 1970.
- **s2:** không chạy ruff và cả bộ test dù mô tả stream yêu cầu: ruff cần được phê duyệt, và vai Coder không được chạy cả bộ test.
- **s3:** không xem được câu trả lời thật (HTTP 401), nên mọi điểm của AC-30 ghi là chưa xác minh, không đổi đơn vị hay tham số nào.
- **s3:** chạy thật bằng Python hệ thống thay vì `.venv`, nên không đọc được phiên của vnstock; chỉ thử token dự án đã lưu.
- **s3:** script chạy thật tắt `tcbs._write_auth` trong tiến trình của nó, để việc đọc token không ghi vào file đăng nhập.
- **s3:** không chạy cả bộ test (vai Coder không được phép) và không chạy ruff (`uvx` cần phê duyệt, Python hệ thống không có ruff).

Cả bộ test đã chạy sau đó và đạt (kết quả ở mục Test).

## Kết quả nằm ở đâu

Nhánh tích hợp `office/t415/main`. Chưa merge gì vào nhánh gốc `vn-market` và chưa push.
