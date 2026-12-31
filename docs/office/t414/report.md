# t414 — Báo cáo: client websocket TCBS (bảng giá, khớp lệnh, lịch sử giá, cung cầu)

**Tóm tắt:** client đã viết xong và test bằng kết nối giả. Phần chạy thật **chưa xác minh được câu nào** vì token TCBS đã
hết hạn, nên chưa có khung dữ liệu thật nào đi qua client. Đừng dựa vào giả định nào về server khi thiết kế
`stream-recorder` trước khi chạy lại phần này.

## Đã làm gì

Mã nằm ở `tradingagents/dataflows/vendors/tcbs_stream.py`. Đây chỉ là thư viện: không chạy nền, không lưu, chưa module
nào dùng nó.

- **Kết nối và xác thực (AC-1 đến AC-7):** `BoardStream` và `HistoryStream`, mỗi đối tượng là một kết nối. Đăng ký chỉ
  gửi sau khi server chấp nhận token; chờ tối đa 10 giây. Không có token, token bị từ chối, hoặc HTTP 401/403 thì báo
  `VendorNotConfiguredError` và không thử lại. Ping tự động đã tắt, khung nhận tối đa 16 MiB, chỉ nhận địa chỉ `wss://`.
- **Đăng ký và hủy (AC-8 đến AC-12):** cổ phiếu, chỉ số, thỏa thuận, ảnh chụp một lần, và ba kênh lịch sử.
  `C002S900` chỉ đăng ký khi gọi đích danh. Mã không phải cổ phiếu, danh sách rỗng hay kênh lạ bị từ chối trước khi gửi.
- **Giữ kết nối (AC-13 đến AC-16):** `d|p|||` hoặc `d|po` mỗi 1,9 giây trong lúc người gọi đang đọc. Im lặng không bị coi
  là mất kết nối. `close()` và khối `with` đóng kết nối.
- **Kết nối lại (AC-17 đến AC-21):** chờ 1, 2, 4, 8, 16, rồi 30 giây, tối đa 10 lần, sau đó báo
  `VendorUnavailableError`. Số lần chỉ đặt lại khi có khung dữ liệu. Đăng ký còn hiệu lực được gửi lại; thuộc tính
  `reconnects` cho biết đã kết nối lại mấy lần.
- **Bản ghi có kiểu (AC-22 đến AC-29):** mọi id bảng giá và code lịch sử trong yêu cầu. Số gửi dạng chuỗi được đổi thành
  số; thiếu hoặc không hữu hạn thành `None`; giá giữ nguyên như server gửi; `raw` giữ JSON gốc. Khung hỏng và khung lạ
  được bỏ qua và đếm riêng (`malformed_frames`, `unknown_frames`).
- **Không lộ token (AC-30):** logger của `websockets` được thay bằng logger đã tắt, lỗi gốc không được nối vào lỗi ném ra.
- **Phụ thuộc và phân lớp (AC-31, AC-32):** thêm `websockets>=15.0,<18` vào `pyproject.toml`; test phân lớp chặn việc
  import `websockets` ngoài `dataflows`.
- **Chạy thật (AC-34, AC-35):** đã thử hai lần trong phiên, chỉ đọc, không đăng nhập lại; kết quả ở mục Live check.
- **Hai luồng độc lập (AC-36):** mỗi luồng chạy được một mình, lỗi ở luồng này không dừng luồng kia.

## Test

- Test của client nằm trong `tests/test_tcbs_stream.py`, dùng kết nối, đồng hồ và hàm chờ giả: giải mã, xác thực hỏng,
  giữ kết nối, đăng ký, khung hỏng, mất kết nối và kết nối lại, không lộ token, hai luồng độc lập. Một số test dùng
  lớp kết nối của chính thư viện `websockets`, không mở socket thật. `tests/test_layering.py` kiểm quy tắc import.
- Lệnh: `.venv/bin/python -m pytest -q`
- Kết quả gần nhất: **3225 passed, 2 skipped, 1 deselected** (34 cảnh báo, 6 phút 47 giây). Hai test bị bỏ qua là do
  thiếu `langchain_aws` và `flock`, không thuộc task này.
- Sau khi viết báo cáo này, chạy lại `tests/test_tcbs_stream.py` và `tests/test_layering.py`: **376 passed**.
- Nguồn khung mẫu: không khung nào bắt từ server thật. Chúng lấy hoặc dựng lại từ tài liệu TCBS. Khung `s|38` (ảnh chụp)
  là **khung bịa để test**, vì tài liệu không có ví dụ hay trường nào.

## Sai khác so với thiết kế

- **s1:** `probe.py` có thêm kịch bản `refused`, ghi lại cách mỗi luồng trả lời token hết hạn.
- **s1:** `live-check.md` không có khung dữ liệu mẫu nào (kể cả `s|38`) vì token bị từ chối. Khung `d|0` được rút gọn còn
  cờ thành công và mã lỗi, không nguyên văn.
- **s1:** luồng lịch sử báo `d|33|30`, trong khi thiết kế và ý tưởng giả định 15 giây. Nhịp giữ kết nối 2 giây không bị
  ảnh hưởng.
- **s2:** thiết kế bảo tạo mới `tests/test_tcbs_stream.py`, nhưng s1 đã tạo tệp này, nên test giải mã được thêm vào đó và
  docstring của tệp được viết lại để ghi nguồn từng khung mẫu.
- **s3:** gửi giữ kết nối mỗi 1,9 giây thay vì 2 giây, để một lần thức dậy trễ không đẩy khoảng cách quá 2 giây mà AC-13
  cho phép.
- **s4:** hàm nội bộ `_subscriptions()` trả các cặp (kênh, mã), mỗi cặp một tin, thay vì chuỗi tin dựng sẵn, để ghi nhận
  mã `tmh` đúng lúc gửi từng đăng ký.

## Rủi ro còn mở

- **Sáu câu hỏi về server chưa có câu trả lời** (mục Live check). Để chạy lại: `tradingagents login tcbs`, rồi trong phiên
  chạy ba kịch bản `both`, `replay`, `many` của `probe.py` theo lệnh trong [live-check.md](live-check.md). Ba kịch bản này
  chưa từng chạy quá bước xác thực, nên có thể phải sửa script. Nên tắt chương trình khác đang dùng cùng token, vì tài
  liệu khuyên mỗi token một kết nối.
- **Giải mã chưa gặp dữ liệu thật.** Tên trường sai so với server sẽ cho ra `None` mà không báo lỗi. Sau lần chạy thật
  đầu tiên, hãy so bản ghi với `raw` và xem hai bộ đếm khung hỏng, khung lạ.
- **`C002S900` chưa rõ nghĩa** (`meaning_clear=False`). Đơn vị giá của cả hai luồng cũng chưa rõ.
- **Người gọi phải đọc liên tục.** Ngừng đọc quá thời hạn của server thì bị ngắt. `close()` gọi từ luồng khác trong lúc
  client đang chờ kết nối lại chỉ có hiệu lực sau khi chờ xong (tối đa 30 giây).
- **Ngoài phiên,** nếu server cứ ngắt kết nối im lặng mà chưa gửi khung dữ liệu nào, client bỏ cuộc sau 10 lần kết nối
  lại (tổng thời gian chờ khoảng 3 phút). `stream-recorder` cần tính đến việc này.
- **Dữ liệu có thể lặp hoặc mất quanh lúc kết nối lại:** client không lọc trùng, và không xin lại ảnh chụp đã gửi.
- **Mỗi đăng ký đi trong một tin,** client không tự chia lô theo số mã, vì chưa biết giới hạn.
- **Test chỉ-đọc của `probe.py` chỉ phủ `both`, `replay`, `many`,** không phủ kịch bản `refused`.
- **Chưa kiểm trong lần lập báo cáo này:**
  - `ruff check .`: môi trường lúc lập báo cáo không chạy được `ruff` (không có trong `.venv` và `PATH`). Có commit sửa
    lỗi ruff (`5a7e420`), nhưng tôi không xác nhận được kết quả trên bản đã hợp nhất. Hãy chạy tay (AC-33).
  - `pip install .` sạch không có extras (AC-31), và bản tối thiểu `websockets` 15.0: môi trường đang dùng bản 16.0.
  - CI trên Python 3.11 đến 3.14 và múi giờ New York: chưa chạy, vì chưa push.

## Mã nằm ở đâu

Nhánh tích hợp `office/t414/main`. **Chưa merge gì vào nhánh gốc `vn-market` và chưa push.** `HUONG_DAN.md`,
`CLAUDE.md` và `docs/codegraph/` không đổi.

## Live check

Mục này giữ nguyên tiếng Anh vì test đọc nó và đối chiếu với docstring của module.

Tried twice inside the morning session: on 2026-12-29, 10:05 Hanoi time with `probe.py`, and at 10:30 with the client
(`BoardStream`, then `HistoryStream`, asking for FPT and VCB), followed by `probe.py both` at 10:31.
The stored TCBS token had expired about five days earlier and both streams refused it (error `211110`), so **none of
the six questions is verified**. Details, control frames and the commands to run again are in
[live-check.md](live-check.md).

No symbol was received on either stream. The client read no record, counted 0 unknown and 0 malformed frames, and
raised `VendorNotConfiguredError` on each stream without retrying.

1. **Both streams open at once with one token:** not verified — token refused at 10:05 and 10:30, so the two were
   never signed in together. Symbols: none.
2. **`C002S900`, foreign trading or 15-minute supply and demand (against `fe` and `C002S60`):** not verified — token
   refused at 10:05 and 10:30; no `C002S900` or `fe` frame. Symbols asked for: FPT, VCB. Its meaning stays unclear.
3. **Symbols per subscription:** not verified — token refused at 10:05 and 10:30. Largest number tried: 0.
4. **Price unit on each stream (against `tcbs.fetch_quote`, VND):** not verified — token refused at 10:05 and 10:30;
   REST answered HTTP 401 for FPT at 10:05.
5. **Earlier part of the session from `tmh` and `C001`, on subscribing and after a reconnect:** not verified — token
   refused at 10:05 and 10:30; no `tmh` or `C001` frame. Symbols asked for: FPT, VCB.
6. **`tmh` naming its symbol; `C001` per match or per minute:** not verified — token refused at 10:05 and 10:30; no
   `tmh` or `C001` frame. Symbols asked for: FPT, VCB.

Before the live check is tried again, someone needs to run `tradingagents login tcbs`.
