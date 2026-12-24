# t355: Màn Hôm nay dẫn tới Xếp hạng lại thay vì lệnh terminal

## Đã làm gì

Trên màn Hôm nay, hai khối chép lệnh được thay bằng liên kết **"Mở Chạy lệnh để xếp hạng"** tới
`#/control?section=run`. Tên này khác ví dụ trong ý tưởng ("Mở Tác vụ để xếp hạng"): nó khớp với liên kết
"Mở Chạy lệnh để xếp hạng lại" đã có.

Ý tưởng nêu ba chỗ. Chỗ thứ nhất, tín hiệu nên xếp hạng lại (`RerankSignals`), đã được t354 đổi sang liên kết,
nên lần này không sửa.

| Tiêu chí | Kết quả |
|---|---|
| AC-1 đến AC-3 | Khối "Chưa có kế hoạch" giữ câu giải thích và có liên kết, ở cả bốn giai đoạn. Không còn câu về terminal, lệnh hay nút "Chép". |
| AC-4 đến AC-6 | Bước 3 của phần bắt đầu dùng cùng liên kết. Bước 1 và 2 giữ nguyên. |
| AC-7, AC-8 | Tín hiệu và danh sách lý do giữ nguyên. Đã có kế hoạch thì không hiện liên kết mới. |
| AC-9, AC-10 | Liên kết là thẻ `<a class="btn">`, không phải nút chính, chỉ mở màn. Test xác nhận bấm vào không gửi `POST` và không hiện câu xác nhận. |
| AC-11 | Thêm quy tắc CSS để tên dài xuống dòng không chạm viền. **Chưa xem trên trình duyệt** (xem phần rủi ro). |
| AC-12, AC-13 | Bỏ `RANK_COMMAND`, import `CopyCommand` ở hai tệp và style `.steps .command`. `CopyCommand` vẫn giữ cho màn Tác vụ. |
| AC-14 đến AC-18 | Đã cập nhật test, mục "Màn Hôm nay" trong `HUONG_DAN.md` và mục "[Unreleased]" trong `CHANGELOG.md`. Các lệnh `tradingagents rank` trong hướng dẫn CLI giữ nguyên. |

## Test

- **Test giao diện:** `ui/src/TodayScreen.test.tsx` (hai chỗ đặt liên kết, bốn giai đoạn, trường hợp chưa xếp hạng
  được) và `ui/src/todayRankLink.test.ts` mới (dọn dẹp mã và CSS).
- **Test tài liệu:** ba test mới trong `tests/test_ui_docs.py`.
- **Lệnh test của dự án**, `.venv/bin/python -m pytest -q`: **2831 passed, 2 skipped, 1 deselected**, 24 warnings.
  Hai test bị bỏ qua vì máy thiếu `langchain_aws` và `flock`.
- Lệnh trên không chạy test giao diện, nên khi viết báo cáo tôi chạy thêm trong `ui/`: `npm run build` thành công
  (có cảnh báo một gói JavaScript lớn hơn 500 kB), và vitest **1080 passed** trong 36 tệp.

## Rủi ro còn lại

- **Chưa kiểm tra bằng mắt.** jsdom không đo được bố cục, và tôi không thấy ghi nhận nào về việc đã xem trên trình
  duyệt. Nên xem:
  - ở 360 px: trang không cuộn ngang, tên liên kết không bị cắt (AC-11);
  - ở khoảng 800 px: tên xuống hai dòng, canh giữa, không chạm viền;
  - viền focus và màu khi rê chuột, ở cả giao diện sáng và tối.
- **Chưa thử trên ứng dụng đang chạy:** bấm liên kết, thấy mục "Chạy lệnh" được đánh dấu, không có câu hỏi xác nhận
  nào đang mở.
- Quy tắc CSS mới áp cho mọi `.btn` trong cột bên của Hôm nay, không riêng liên kết mới. Theo thiết kế, nút một
  dòng không đổi kích thước.
- Liên kết vẫn hiện khi chưa chạy được lệnh (chưa đăng nhập, đang có lệnh khác). Lý do khoá nút nằm ở màn Tác vụ.
- Chuỗi `RANK_COMMAND` còn đúng một chỗ trong `ui/src`: test khẳng định nó đã biến mất
  (`ui/src/todayRankLink.test.ts`). Mã của ứng dụng không còn dùng.

## Kết quả nằm ở đâu

Trên nhánh tích hợp **`office/t355/main`**, dựng trên `office/t354/main` (cần phần việc của t354). Chưa gộp gì vào
nhánh gốc và chưa đẩy (push) gì lên remote.
