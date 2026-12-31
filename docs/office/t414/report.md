# t414 — Báo cáo: client websocket TCBS (bảng giá, khớp lệnh, lịch sử giá, cung cầu)

**Tóm tắt:** client đã viết xong và test bằng kết nối giả. Lúc làm t414 chưa xác minh được câu nào vì token TCBS đã hết
hạn; phần lớn đã được xác minh bằng lần chạy thật 13:31 đến 13:35 ngày 2026-12-29 trong task t417 (mục Live check). Còn
chưa rõ nghĩa của `C002S900`, việc `tmh` có ghi mã hay không, và những gì chưa gặp: phiên ATO/ATC, nghỉ trưa, ngày lễ.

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
- Nguồn khung mẫu (cập nhật ở t417): khung `s|38` (ảnh chụp) theo dạng khung thật đã thấy, một phần giá trị được điền
  thêm; các khung còn lại lấy hoặc dựng lại từ tài liệu TCBS.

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

- **Mới thấy vài phút giữa phiên chiều** (mục Live check). Phiên ATO/ATC, nghỉ trưa, trước 09:00, ngày lễ và token hết
  hạn khi đang nối chưa được kiểm. Nên tắt chương trình khác đang dùng cùng token, vì tài liệu khuyên mỗi token một
  kết nối.
- **Tên trường sai so với server** sẽ cho ra `None` mà không báo lỗi; khi thấy thiếu dữ liệu, hãy so bản ghi với `raw`
  và xem hai bộ đếm khung hỏng, khung lạ. Khung `tmh` nhị phân hiện bị tính là khung hỏng.
- **`C002S900` chưa rõ nghĩa** (`meaning_clear=False`).
- **Người gọi phải đọc liên tục.** Ngừng đọc quá thời hạn của server thì bị ngắt. `close()` gọi từ luồng khác trong lúc
  client đang chờ kết nối lại chỉ có hiệu lực sau khi chờ xong (tối đa 30 giây).
- **Ngoài phiên,** nếu server cứ ngắt kết nối im lặng mà chưa gửi khung dữ liệu nào, client bỏ cuộc sau 10 lần kết nối
  lại (tổng thời gian chờ khoảng 3 phút). `stream-recorder` cần tính đến việc này.
- **Dữ liệu mất quanh lúc kết nối lại:** server không gửi lại phần đã qua, client không lọc trùng, và chỉ xin lại ảnh
  chụp khi người gọi dùng `every_sign_in=True`.
- **Mỗi đăng ký đi trong một tin,** client không tự chia lô theo số mã; 711 mã vẫn được nhận.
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

Run on 2026-12-29, 13:31 Hanoi time to 13:35, with `probe.py both`, `replay` and `many` during task t417; the source is
the "Seen live" table of [docs/office/t417/requirements.md](../t417/requirements.md). Two earlier tries that morning
(10:05 and 10:30) received no data because the stored token had expired (error `211110`); they are in
[live-check.md](live-check.md).

1. **Both streams open at once with one token:** yes. They stayed open together for nearly 3 minutes and were not cut.
2. **`C002S900`, foreign trading or 15-minute supply and demand:** not verified — no message came during the session.
   Its meaning stays unclear.
3. **Symbols per subscription:** 10, 30, 100 and 711 were accepted on both streams (`bp+bi+tm`, `C001`).
4. **Price unit on each stream:** VND on both, equal to REST; volumes in shares.
5. **Earlier part of the session, on subscribing and after a reconnect:** not sent again.
6. **`C001` per match or per minute; `tmh` naming its symbol:** `C001` is one record per match. Whether `tmh` names its
   symbol: not verified — the session's `tmh` frames were binary.

Also seen in the frames:

- `C001`: `timeSec` is the match's epoch second and the running totals (`totalTrading`, `buyUpAcc`, `sellDownAcc`)
  include that match. Records of one second arrive out of order and often share one `totalTrading`, which can also lag
  by a match.
- `C002S60` arrives 0.1 to 0.3 s after each minute; `timeSec` is the start of the minute it describes; a side with no
  volume can lack its field (`totalBUVol`).
- The band (`ceilPrice`, `floorPrice`, `refPrice`) came only in the snapshot `s|38`; no `s|4` came.
- The snapshot is `{"data": [{"symbol": ..}, ..], "tradingDate": "29/12/2026"}`, one frame for the listings asked (2
  were asked), numbers as text; it also holds the last match, book, day totals, foreign trading and room.
- Index id 1 is VNINDEX, id 2 is VN30; about every 5 s; VN30 has no ceiling or floor counts; volume and value are
  running totals.
- The board sends `d|34|1` about every 5 s, the history stream `d|pi` about every 10 s.
- `tmh` frames (`s|22`) are binary in base64; the client counts them as malformed.

Not seen: the opening and closing auctions, the lunch break, the time before 09:00, a holiday, a token expiring while
connected, a snapshot of over 2 listings, held listings outside HOSE.
