# t425: giá và cảnh báo mỗi 5 giây từ websocket, tách khỏi vòng quét 2 phút

Bộ pytest và `ruff check .` đạt. **Test và build của `ui/` chưa được xác nhận**, và ba múi giờ chưa chạy (xem mục 3).
Chưa thử trên dữ liệu thật hay Raspberry Pi.

Để dùng, sau khi bạn gộp nhánh: build lại giao diện (`cd ui && npm install && npm run build`) rồi khởi động lại `ui`.

## 1. Đã làm gì

### Nhịp nhanh (AC-1 đến AC-11)

- Trong phiên, `ui` có thêm một nhịp khoảng 5 giây. Nhịp này đọc `market.db` ở chế độ chỉ đọc, tính lại giá, chỉ số
  và cảnh báo bằng các hàm của `scan.py`, rồi đẩy ra màn hình qua SSE sẵn có (AC-1, AC-2, AC-28).
- Không gọi mạng, model hay websocket mới (AC-4). Hai nhịp cách nhau ít nhất 5 giây, không chạy bù (AC-3).
- Chạy 09:00-11:30 và 13:00-15:00, nghỉ cuối tuần và ngày không có phiên (AC-7, AC-8).
- Chỉ chạy sau lần quét chậm tốt đầu tiên trong ngày, dùng tài khoản, kế hoạch và mức cắt lỗ của lần quét gần nhất
  (AC-6, AC-9). Quét chậm giữ nguyên lịch 2 phút (AC-5).
- Mỗi nhịp mở kho một lần, tối đa hai câu truy vấn, không đọc bảng phút (AC-10). Thay đổi của chỉ số tính theo giá
  đóng cửa phiên trước (AC-11).

### Dự phòng và giờ đọc (AC-12 đến AC-19)

- Mã hoặc chỉ số không có dòng, khác ngày, thiếu mức tham chiếu hoặc quá 60 giây thì về nhịp 2 phút; có lại websocket
  thì được phục vụ lại ngay (AC-12, AC-14, AC-18).
- Giữ giá mới nhất kèm đúng giờ đọc (AC-13, AC-19). Một lần đọc lỗi chưa làm mã rơi về dự phòng (AC-16).
- Kho vắng, khóa, hỏng hoặc thiếu bảng không làm hỏng màn hình, và cùng một lỗi chỉ ghi log một lần (AC-15, AC-17).

### Cảnh báo (AC-20 đến AC-30)

- Hiện ngay, gỡ sau 2 phút liên tục không còn đúng; giá dao động quanh mức không làm báo lặp (AC-20, AC-21).
- Mỗi mã, loại và mức chỉ là mới một lần mỗi ngày; mức cao thay mức thấp (AC-22, AC-24).
- Mã ở dự phòng thì lần quét chậm quyết định (AC-23). `no_quote`, lực bán, khối ngoại và bên mua cạn chỉ theo quét
  chậm (AC-25, AC-26). Cắt lỗ sau 14:15 lên mức hành động (AC-27).
- Mã đang chờ mua mà chạm cắt lỗ chuyển sang "chờ" ngay; phần `todo` còn lại chỉ đổi theo quét chậm (AC-29, AC-30).

### Nhật ký và hai nhịp chạy cùng lúc (AC-31 đến AC-40)

- Nhịp nhanh chỉ thêm cảnh báo mới vào `scans.alerts`, một lần; ghi lỗi thì thử lại. Không thêm điểm hay lần chạy
  (AC-31 đến AC-34).
- Quét chậm treo hay lỗi không làm nhịp nhanh dừng, và ngược lại. Lần quét kết thúc trễ không mang giá cũ trở lại.
  Mỗi câu trả lời dùng một trạng thái duy nhất; dừng `ui` thì dừng cả hai (AC-35 đến AC-40).

### Đẩy màn hình và giao diện (AC-41 đến AC-47)

- Không có gì đổi thì không đẩy; không đọc lại tệp nhật ký chưa đổi (AC-41, AC-42).
- Nến hôm nay theo giá mới, đường giá vẫn là của nhật ký, sau 15:00 giữ giá cuối kèm giờ (AC-43 đến AC-45).
- Khi có số mới, màn hình giữ danh sách đang mở, bộ lọc, tiêu điểm, cuộn, phóng to và số giả định; trình đọc màn
  hình không đọc lại mỗi lần giá đổi (AC-46, AC-47).
- Theo thiết kế còn có thanh báo cảnh báo mới ở đầu màn và chữ "Mới" trên dòng của mã.

### Chữ trên màn hình (AC-48 đến AC-55)

- `/api/status` và `/api/overview` có thêm `scan.fast` (AC-48).
- Dòng trạng thái, "giá lúc HH:MM" cho mã dự phòng, băng báo tài khoản cũ, dòng "Quét giá", chữ dưới biểu đồ, dòng
  khởi động và trợ giúp của `ui` đã nói đúng hai nhịp (AC-49 đến AC-55).

### Chất lượng và tài liệu (AC-56 đến AC-61)

- `scan.run`, `tradingagents scan` và `/scan` được thiết kế để giữ nguyên hành vi (AC-56). Một test cũ trong
  `tests/test_rank.py` được sửa để không gắn cứng năm 2026 vào tên báo cáo; việc này không liên quan tính năng.
- Đã thêm test với đồng hồ giả (AC-57), cập nhật `HUONG_DAN.md`, `CLAUDE.md`, `CHANGELOG.md`, code graph, và ghi
  `live-check.md` (AC-60, AC-61). AC-58 và AC-59 mới xác nhận được một phần (mục 3).

### Khác thiết kế kỹ thuật

- **s3**: `scan._scan` ghi thêm giờ đọc của VNINDEX và VN30 vào `Basis.read_at` (thiết kế chỉ nói giờ đọc từng mã).
  Lý do: không có giờ này thì không xếp được thứ tự giữa cảnh báo chỉ số và số websocket trong cùng một phút.
- **s3**: một test "quét xong giữ cảnh báo chỉ số đang ở dự phòng" được thêm giờ đọc chỉ số vào dữ liệu đầu vào, như
  lần quét thật; điều kiện kiểm giữ nguyên.
- **s3**: với chỉ số đang được websocket phục vụ, `merge_scan` không lấy cảnh báo giá nào của lần quét, theo luật giữ
  số websocket của thiết kế.
- **s6**: `last_good` là giờ của dòng mới nhất còn tươi, không phải giờ của nhịp, và không đổi khi câu trả lời rỗng
  hoặc cũ. Sửa này cho AC-48 và nằm ở `fastbeat.py` của s3.
- **s6**: mã không có trong vị thế của bản ghi buổi tối (ví dụ mã được chọn mà chưa giữ) **vẫn hiện giá nhanh cuối
  cùng** sau khi đã ghi giá đóng cửa, vì bản ghi không có giá đóng cửa của mã đó.
- **s7**: `views.signature` dùng `FastState.data_rev` và `ScanLoop.slow_version` mới, thay cho `fast.rev` và
  `loop.version`. Lý do: hai số cũ cũng tăng khi chỉ tập mã được phục vụ đổi, khiến một thay đổi bị đẩy hai lần.
- **s11**: thêm `orderKey` vào `ui/src/today.ts` và làm `keepOrder` tổng quát, để Hôm nay và dải mã trên biểu đồ dùng
  chung một luật sắp lại.
- **s11**: trên biểu đồ, rê chuột trong cùng phiên đã đọc thì không đọc lại, dù giá đã đổi (theo mục 5 của thiết kế
  giao diện).
- **s11**: test UX-28 cho trường hợp thứ Bảy nay truyền `phase: "none"` như máy chủ gửi; điều kiện kiểm giữ nguyên.

## 2. Test

- Lệnh: `.venv/bin/python -m pytest -q && .venv/bin/python -m ruff check .`
- Kết quả gần nhất: **4732 passed, 3 skipped, 1 deselected**, 34 cảnh báo, 107 subtest đạt, 745 giây;
  `ruff`: `All checks passed!`.
- Ba test bị bỏ qua vì máy thiếu `langchain_aws`, `flock` và `pdfplumber`.
- Test Python của thay đổi này: `tests/test_scan_basis*.py`, `test_scan_index_read_at.py`,
  `test_market_stream_live_state.py` và các tệp `tests/test_ui_*` mới (cảnh báo giữ, trạng thái nhanh, vòng 5 giây,
  nhật ký, các màn, đẩy SSE, cả chuỗi, chữ khởi động, tài liệu).
- Test giao diện nằm trong `ui/src/*.test.ts(x)`. Lệnh test ở trên **không chạy** chúng.

## 3. Rủi ro còn mở

### Kiểm tra chưa chạy được

- **AC-58**: chưa chạy pytest với `TZ` là `UTC`, `America/New_York` và `Asia/Ho_Chi_Minh`; kết quả trên chỉ là một
  lần chạy theo múi giờ của máy (lệnh cần phê duyệt không ai cấp được, QC).
- **AC-59, `npx vitest run` trong `ui/`**: không chạy được, không có kết quả (QC).
- **AC-59, `npm run build` trong `ui/`**: không chạy được, không có kết quả build (QC).
- **AC-59, QC chạy lại pytest và `ruff check .`**: không chạy được; QC dựa vào kết quả được cung cấp.
- **AC-60, `scripts/codegraph.py --check`**: không chạy được; QC chỉ so vài kích thước module và dòng symbol, thấy
  khớp.
- **CI**: chưa chạy ma trận Python 3.11 đến 3.14 và bài cài đặt sạch; chỉ có một `.venv` trên máy này (QC).
- **UX-8, UX-9, UX-35 trên trình duyệt thật** (không nhảy cuộn, băng giả định giá nằm dưới thanh báo, bố cục 360 px):
  QC không mở trình duyệt. `live-check.md` ghi không tràn ngang ở 360 px, nhưng không ghi gì về nhảy cuộn và băng giả
  định giá.
- **Trạng thái rỗng và bị vô hiệu trên trình duyệt** (Coder s11): giao diện chạy riêng không có máy chủ giả nên chỉ
  hiện đang tải hoặc lỗi.
- **Trong lúc làm từng phần**, các mục sau không chạy; kết quả cả bộ ở mục 2 đã bù cho pytest và ruff, không bù cho
  vitest:
  - Cả bộ pytest: Coder s3, s4, s5, s6, s11, s12; Tester s12, s13 (bị giới hạn theo vai trò hoặc phạm vi phần việc).
  - `ruff check .` toàn kho: Coder s4, s5, s6, s11, s12 (cùng lý do); Tester s4 (không có `ruff`).
  - `npx vitest run`: Tester s12 (phần đó không đổi tệp `ui/`, và không được chạy cả bộ).

### Nên tự kiểm

- **Chạy `cd ui && npx vitest run && npm run build` trước khi gộp.** Đây là khoảng trống lớn nhất.
- **Chạy thử đã cũ hơn mã cuối.** `live-check.md` được ghi trước lần sửa cuối của `fastbeat.py` (chọn số đọc khi hai
  số cùng giờ) và `ui/src/Distances.tsx`. Các sửa đó có test, nhưng không được xem lại trên trình duyệt.
- **Chỉ thử bằng dữ liệu giả.** Chưa nối websocket thật, chưa dùng tài khoản thật. Nên xem một phiên thật: giá lên
  màn, "giá lúc HH:MM" khi mất websocket, và nghỉ trưa.
- **Raspberry Pi chưa thử.** Trên máy Mac (`Nhats-MacBook-Pro.local`, arm64), với 30 mã và 250 ngày nhật ký: một
  nhịp nhanh 1,1 ms; một lần đẩy tổng quan 31 ms, biểu đồ 35 ms, cả hai 66 ms. Trên Pi sẽ chậm hơn.
- **Độ trễ thật** từ lúc khớp tới lúc hiện có thể khoảng 10 giây, vì luồng websocket ghi khoảng 3 giây một lần.
- **Mất websocket** thì giá của mã đó có thể cũ tới khoảng 3 phút cho đến lần quét chậm kế tiếp (màn hình ghi giờ).
- **Cảnh báo ở lại tối đa 2 phút** sau khi giá hồi; đây là lựa chọn của bạn.
- Quay lại: hoàn tác các commit của nhánh, không có dữ liệu cần chuyển đổi. Đặt
  `TRADINGAGENTS_MARKET_STREAM=false` đưa mọi mã về nhịp 2 phút.

## 4. Ở đâu

Thay đổi nằm trên nhánh tích hợp `office/t425/main`. Chưa gộp gì vào nhánh gốc `vn-market` và chưa push gì.
