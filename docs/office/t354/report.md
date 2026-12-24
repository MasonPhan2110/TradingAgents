# t354: "Xếp hạng lại" trên trang (chạy, theo dõi, xem trạng thái)

## Đã làm gì

**Mục Chạy lệnh của `#/control`**

- Thêm dòng thứ năm "Xếp hạng lại", có mô tả, ghi chú chi phí (phần chi phí in đậm) và câu xác nhận. Xác nhận thì gọi `POST /api/run/rank` rồi mở `#/run`. (AC-1 đến AC-6, AC-9)
- Nút bị khóa khi mất kết nối, chưa đăng nhập hoặc hết hạn TCBS, hay có lệnh khác đang chạy. Phiên đang mở không khóa nút. Tiêu đề màn nhắc xếp hạng khi bị chặn và khi đang chạy. (AC-7, AC-8, AC-10 đến AC-12)
- Câu hỏi của hai màn giờ lấy từ một hàm chung, `confirmText` trong `ui/src/tasksModel.ts`.

**Trạng thái tác vụ và hoạt động**

- `/api/tasks` có 8 tác vụ, `rank` đứng ngay sau `research`. Bảng có thêm dòng "Xếp hạng". (AC-13 đến AC-18)
- Hoạt động hôm nay ghi bắt đầu, xong, lỗi của lệnh xếp hạng. Lần chạy từ trang không hiện lại thành báo cáo đã lưu, kể cả khi lỗi vì không đọc được quyết định CIO. Báo cáo viết từ nơi khác vẫn hiện. (AC-19 đến AC-22)

**Màn chạy `#/run` và dải trạng thái**

- Có tên lệnh, chín bước tiếng Việt và nút "Đọc báo cáo". (AC-23 đến AC-25, AC-29)
- Khi lỗi có thêm dòng "Không có kế hoạch mới. Kế hoạch cũ, nếu có, vẫn đang được dùng." Nút "Chạy lại từ đầu" hỏi bằng lời của xếp hạng. (AC-26 đến AC-28)

**Màn Hôm nay**

- Sau "Xem lý do", lệnh terminal được thay bằng liên kết tới Chạy lệnh. Liên kết không tự chạy gì. (AC-30 đến AC-32)

**Điện thoại, bàn phím, tài liệu**

- Dòng mới dùng lại bố cục sẵn có. Nút và câu hỏi có thêm `aria-describedby` để trình đọc màn hình đọc được chi phí; thay đổi này áp dụng cho cả bốn lệnh cũ. (AC-33, AC-34)
- Đã cập nhật `HUONG_DAN.md` và `CHANGELOG.md`. (AC-35, AC-36)

## Kiểm thử

Lệnh: `.venv/bin/python -m pytest -q`

Kết quả mới nhất Office đưa: **2828 passed, 2 skipped, 1 deselected**, 24 warnings (456 giây). Hai test bị bỏ qua vì thiếu `langchain_aws` và `flock`.

Lệnh trên chỉ chạy test Python. Test mới hoặc đã sửa:

- **Python:** `tests/test_ui_views.py`, `tests/test_ui_rank_result.py`, `tests/test_ui_app.py`.
- **Giao diện:** `TasksScreen`, `tasksModel`, `RunScreen`, `RunStrip`, `runModel`, `statusText` và `TodayScreen`, trong `ui/src/`.

**Test giao diện chưa được kiểm chứng ở bước báo cáo này.** Tôi định chạy `npx vitest run`, `tsc --noEmit` và `ruff` nhưng lệnh bị từ chối quyền, nên không có kết quả nào. Phần lớn thay đổi nằm ở giao diện, vì vậy hãy chạy trước khi merge:

```
cd ui && npx vitest run && npm run build
uvx ruff check tradingagents cli tests
```

## Rủi ro còn mở

- **Giao diện:** như trên, tôi không có kết quả test, kiểm tra kiểu, build hay lint.
- **Chưa xem trên trình duyệt:** tôi không mở trang, và không thấy ghi nhận nào là đã xem. Nên kiểm tra tay:
  - màn rộng 360 px không cuộn ngang, chữ không bị cắt;
  - nút cao ít nhất 44 px từ 760 px trở xuống;
  - viền focus khi dùng bàn phím;
  - giao diện sáng và tối.
- **Chưa chạy xếp hạng thật:** theo yêu cầu, test không chạy xếp hạng thật. Lần bấm "Xác nhận chạy" đầu tiên sẽ tốn tiền model.
- **Ẩn báo cáo khi lỗi (AC-21):** cách này dựa vào việc lời lỗi có nêu tên thư mục báo cáo. Nếu đổi lời lỗi và bỏ tên, báo cáo sẽ hiện lại trong hoạt động.
- **Máy chủ cũ:** cần khởi động lại giao diện sau khi cập nhật (và build lại trang nếu bạn chạy bản build). Máy chủ cũ chỉ trả 7 tác vụ, không có dòng Xếp hạng.
- **Cố ý không đổi:** khi chưa có kế hoạch, màn Hôm nay vẫn hiện lệnh terminal.

## Mã nằm ở đâu

Nhánh tích hợp là `office/t354/main`, tách từ `office/t353/main`. Thay đổi này cần phần của t353 (route `POST /api/run/rank`).

Chưa có gì được merge vào nhánh gốc và chưa có gì được push.
