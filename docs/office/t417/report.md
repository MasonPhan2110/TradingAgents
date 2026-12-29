# t417 — Báo cáo: chạy nền luồng websocket trong phiên, lưu bảng giá, khớp lệnh và cung cầu theo phút

**Tóm tắt:** đã viết xong lệnh `tradingagents stream` và luồng nền trong `tradingagents ui`. Bộ test đạt: 3915 passed.
**Vòng chạy mới chưa được chạy thật lần nào**, vì đến bước chạy thật thì phiên đã đóng. Kiểm lint (`ruff`) cũng
**chưa chạy**.

## Đã làm gì

| Tiêu chí | Nội dung |
|---|---|
| AC-1 đến AC-6 (gộp tin) | `tradingagents/market_stream.py` gộp hai websocket thành trạng thái mới nhất của từng mã (giá, 3 mức mua/bán, trần/sàn/tham chiếu, khối ngoại, room, mua/bán chủ động lũy kế) và của VNINDEX, VN30. |
| AC-7 đến AC-13 (chuỗi phút) | Mỗi phút giao dịch một dòng cho mỗi mã và mỗi chỉ số, ghi 5 đến 15 giây sau khi phút kết thúc. Phút không có khớp lệnh có `volume` 0. Nghỉ trưa và ngoài phiên không có dòng. |
| AC-14 đến AC-19 (mất kết nối) | Dữ liệu mất để `NULL` hoặc không có dòng, không nội suy. Im lặng quá 30 giây coi là mất và nối lại. Hai luồng hỏng độc lập. Client bỏ cuộc thì một phút sau mở lại. |
| AC-20 đến AC-24 (phiên) | Chỉ nối trong phiên, giữ kết nối qua trưa, nhận ra ngày lễ. Theo dõi rổ và mã đang giữ, đọc lại mỗi phiên và thử lại khi đọc lỗi. |
| AC-25 đến AC-27 (token) | Token bị từ chối thì đóng cả hai luồng, báo cần `tradingagents login tcbs`, tự dùng token mới. Token và số tài khoản được che trong thông báo lỗi. |
| AC-28 đến AC-31 (một tiến trình) | Khóa `tcbs-stream.lock` cạnh tệp đăng nhập TCBS, tự nhả khi tiến trình chết. |
| AC-32 đến AC-36 (lệnh và web) | `tradingagents stream [RỔ] [--portfolio tcbs\|FILE]`; `ui` chạy cùng vòng lặp trong luồng nền; `TRADINGAGENTS_MARKET_STREAM=false` để tắt. |
| AC-37 đến AC-43 (dữ liệu) | Bốn bảng mới `stream_latest`, `stream_index_latest`, `stream_1m`, `stream_index_1m` trong `market.db`. Không bật WAL, không ghi vào `ticks`. Hàm đọc `latest`, `latest_indices`, `minutes`, `index_minutes`. |
| AC-44, AC-45, AC-47, AC-48 (test, tài liệu) | Test dùng client và đồng hồ giả. Cập nhật `HUONG_DAN.md`, `CLAUDE.md`, `CHANGELOG.md`, `.env.example`, code graph, docstring của `tcbs_stream.py` và mục Live check trong báo cáo t414. |
| AC-46 (chạy thật) | Không chạy được; lý do và lệnh chạy cả phiên nằm trong [live-check.md](live-check.md). |

`tcbs_stream.py` cũng được sửa: đọc đúng dạng ảnh chụp thật, báo được kết nối còn sống, xin lại ảnh chụp sau mỗi lần
đăng nhập, gọi được từ luồng khác.

Kênh đăng ký thật là `bp`, `bi`, `op`, `tm`, `fe`, khác với danh sách trong AC-2 (`bp`, `bi`, `fe`, `mp`). Theo thiết kế,
giá bán đến từ `op` và khớp lệnh từ `tm`, còn `mp` không có cột nào để lưu.

## Test

- Lệnh: `.venv/bin/python -m pytest -q`
- Kết quả mới nhất: **3915 passed, 2 skipped, 1 deselected** (34 cảnh báo, 7 phút 14 giây). Hai test bị bỏ qua do thiếu
  `langchain_aws` và `flock`.
- Test của phần này: `tests/test_market_stream_{store,state,minutes,loop,recovery,cli,closing,docs}.py`,
  `tests/test_tcbs_stream.py`, `tests/test_tcbs_stream_live.py` (tên có "live" nhưng chỉ dùng kết nối giả), và
  `tests/test_settings_store.py` được sửa thêm.

## Sai khác so với thiết kế

- **s2:** hàm đọc dùng lại `collect._read` và `collect._iso_day` thay vì chép lại. `day` sai thì ném `ValueError` với
  thông báo riêng.
- **s2:** không tạo được thư mục của database (`OSError`) thì `Store` đổi thành `sqlite3.OperationalError`, để `write`
  chỉ ném `sqlite3.Error`.
- **s4:** một dòng phút đã trả về, sau đó mới biết lúc đó không luồng nào còn sống (với chỉ số là không có bảng giá),
  được trả lại với mọi số là `None`. Lý do: `Store.write` không xóa được dòng nên số cũ sẽ nằm lại. Thiết kế chỉ nói là
  không có dòng.
- **s4:** im lặng quá 30 giây bị tính là mất cho cả đoạn từ dấu hiệu sống cuối cùng. Mất kết nối được báo sau đó cũng
  lấy mốc này.
- **s6:** thiết kế nói nối ngay khi có mã. Khi mọi lần đọc danh sách đã trả về mà không có mã nào, luồng vẫn mở cho hai
  chỉ số, vì test vòng lặp của s5 yêu cầu vậy.
- **s6:** lượt bắt đầu đọc danh sách mã chờ tối đa 0,2 giây để dùng ngay câu trả lời nhanh. Lần đọc chậm để luồng phụ lo,
  không làm trễ phút nào.
- **s6:** thông báo cần đăng nhập nói một lần cho mỗi lần chờ. Token mới cũng bị từ chối thì nói lại.
- **s6:** `tcbs_stream._Stream` có thêm thuộc tính `sent_token` (token mà lần nối gần nhất dùng để đăng nhập), không có
  trong interface của s1. Vòng lặp cần nó để biết token nào bị từ chối; chỉ giữ trong bộ nhớ.
- **s6:** token bị từ chối mà đã có lần đăng nhập mới hơn thì không báo đăng nhập lại; mở lại cả hai luồng bằng token
  mới và báo mất, nối lại như thường.
- **s8:** `MarketStream.close()` in thêm một dòng `Khung tin lạ/hỏng: …` khi đã mở client, vì không có chỗ nào khác xem
  được số này.
- **s8:** không chạy thật, vì phiên đã đóng (15:01 Hà Nội).
- **s8:** không chạy `uvx ruff check tradingagents cli tests`, vì lệnh cần được phê duyệt mà lúc đó không ai duyệt được.
  Phần kiểm lint của AC-45 còn để ngỏ.
- **s8:** bước này không chạy cả bộ test (Office chạy sau khi merge; kết quả ở mục Test).

## Rủi ro còn mở

**Chưa kiểm**

- **Vòng chạy và `market.db` chưa gặp dữ liệu thật lần nào.** Những gì thấy thật là từ script probe, 13:31 đến 13:35 ngày
  2026-12-29. Nên chạy trọn một phiên trước khi dựa vào dữ liệu này. Đăng nhập trong buổi sáng, chạy trước 09:00:
  `TRADINGAGENTS_MARKET_DB_PATH=/tmp/stream-check.db tradingagents stream VN30 --portfolio tcbs`, rồi đối chiếu theo
  [live-check.md](live-check.md).
- **Chưa thấy trên server thật:** ATO/ATC, nghỉ trưa, trước 09:00, ngày lễ, token hết hạn khi đang nối, ảnh chụp cho hơn
  2 mã, mã đang giữ ngoài HOSE. Nghĩa của `C002S900` vẫn chưa rõ.
- **Server lặng lẽ bỏ qua một đăng ký** thì trông giống mã không giao dịch (`volume` 0). Nên so tổng khối lượng với REST.
- **Lint chưa chạy** (`uvx ruff check tradingagents cli tests`), và chưa so với nhánh gốc. Khi lập báo cáo tôi thử lại,
  lệnh cũng bị chặn vì cần phê duyệt.
- **Code graph:** bước s8 ghi `scripts/codegraph.py --check` báo đã cập nhật. Sau đó có một commit sửa `market_stream.py`
  (`f6a15ee`, đổi tên biến), và tôi chưa chạy lại được lệnh kiểm.
**Cần biết khi dùng**

- **Mặc định bật trong `ui`:** sau khi merge, lần mở `ui` kế tiếp trong phiên sẽ tự mở kết nối TCBS và ghi vào
  `market.db`. Tắt bằng `TRADINGAGENTS_MARKET_STREAM=false`.
- **Khóa chỉ có tác dụng trên một máy.** Máy khác (ví dụ Pi) dùng cùng token vẫn nối được, trái khuyến nghị của TCBS.
- **`TCBS_TOKEN` trong môi trường** được ưu tiên hơn lần đăng nhập mới; khi đó phải bỏ hoặc thay rồi khởi động lại.
- **Mất mạng dưới 30 giây mà không đứt kết nối** không bị coi là mất.
- **Dữ liệu không dựng lại được.** Khoảng trống sẽ nằm lại; `collect` vẫn là nguồn đầy đủ của từng lệnh khớp.
- **Chưa có nơi nào đọc dữ liệu này.** Scan, rank và phân tích một mã chưa được sửa để dùng (ngoài phạm vi task).
- **Quay lui:** tắt cấu hình hoặc revert. Bốn bảng mới có thể để nguyên.

## Mã ở đâu

Nhánh tích hợp `office/t417/main`. **Chưa merge gì vào nhánh gốc và chưa push gì.**
