# t420: dòng tiền và bảng giá trực tiếp trong xếp hạng, bản tin sáng/tối và quét trong phiên

Code và test đã xong, nhưng **chưa được chạy thật trên dữ liệu thị trường**. Xem mục 3 trước khi dùng.

## 1. Đã làm gì

| Tiêu chí | Nội dung |
|---|---|
| AC-1..AC-7 | Module mới `tradingagents/money_flow.py`: đọc `market.db` (chỉ đọc) một lượt cho cả rổ, chỉ lấy phiên đã đóng tới ngày D. Mỗi mã tối đa 4 dòng: tỷ lệ mua chủ động phiên, 5 và 20 phiên; tổ chức lớn; khối ngoại; room. Có tổng hợp của rổ. Dữ liệu cũ quá 10 ngày coi như thiếu. |
| AC-8..AC-13 | `rank.py`: dòng tiền vào thẻ từng mã, phần đưa cho hội đồng/CIO và nhận định thị trường, kèm câu nhắc rằng dòng tiền chưa được chứng minh là dự báo được giá. Thiếu dữ liệu thì thêm một dòng báo thiếu. Điểm sàng lọc, tỷ trọng, lệnh và `guard` không đổi. |
| AC-14, AC-15 | `morning`, `evening`, `scan --review`: mỗi mã đang giữ có dòng tiền trong lời nhắc rà soát. `morning` chỉ dùng phiên trước ngày D. |
| AC-16..AC-21 | Bản tin tối có mục "Dòng tiền": tối đa 3 mã mỗi danh sách mua/bán chủ động ròng và khối ngoại mua/bán ròng, ghi nguồn (`collect` hay websocket), lưu vào nhật ký ngày. |
| AC-22..AC-29 | Quét lấy giá từ trạng thái websocket khi không quá 60 giây, nếu không thì gọi REST. Đủ số mới thì không gửi request giá nào. |
| AC-30..AC-37, AC-39 | Ba cảnh báo mức "theo dõi" (bảng dưới). Cảnh báo giá cũ và kế hoạch không đổi. |
| AC-38 | Một dòng "Thiếu số liệu: …" trong terminal, Telegram `/scan`, nhật ký và màn Hôm nay. |
| AC-40..AC-45 | Màn Hôm nay và màn chi tiết mã hiện ba loại cảnh báo mới. Bán áp đảo và bên mua cạn lên "Cần xem bây giờ"; khối ngoại bán ròng chỉ nằm trong danh sách cảnh báo. |
| AC-46, AC-47 | Lỗi đọc kho thì chạy tiếp như khi thiếu dữ liệu. Có test cho cả hai trường hợp. |
| AC-48 | `docs/office/t420/live-check.md`, **chỉ làm được một phần** (mục 3). |
| AC-49, AC-50 | Đã cập nhật `HUONG_DAN.md`, `CLAUDE.md`, `CHANGELOG.md` và code graph. |

| Cảnh báo | Điều kiện (hằng số đầu `scan.py`) |
|---|---|
| `sell_pressure` | Giá không quá mức cắt lỗ + 3%, bán chủ động từ 65% trong 30 phút giao dịch gần nhất, khớp từ 2 tỷ |
| `bid_dry` | Giá không quá sàn + 2%, ba giá mua tốt nhất không quá 20% ba giá bán, phía bán từ 1 tỷ |
| `foreign_sell` | Khối ngoại bán ròng từ 15% khối lượng khớp và từ 10 tỷ, tính từ đầu phiên |

## 2. Test

| Lệnh | Kết quả |
|---|---|
| `.venv/bin/python -m pytest -q` | 4463 pass, 2 skip, 1 deselected (kết quả Office cung cấp). Hai test skip: thiếu `langchain_aws` và thiếu `flock`. |
| `npm test` trong `ui/` | 38 file, 1134 test pass (chạy lại khi viết báo cáo này) |
| `npm run build` trong `ui/` | Pass, có cảnh báo chunk JS lớn hơn 500 kB (chạy lại khi viết báo cáo này) |
| `scripts/codegraph.py --check` | Code graph đã mới (chạy lại khi viết báo cáo này) |
| `ruff` | Không chạy được khi viết báo cáo này (lệnh bị từ chối quyền) |

Test mới nằm ở `tests/test_money_flow*.py`, `test_rank_flow*.py`, `test_daily_flow_s3*.py`, `test_evening_flow*.py`, `test_scan_*.py`, `test_flow_routines.py`, `test_flow_docs.py`, `ui/src/t420_ui.test.tsx` và `ui/src/t420_checks.test.tsx`.

## 3. Rủi ro còn mở

**Chưa kiểm được**

- **Chưa có lần chạy thật nào.** Lúc kiểm thị trường chưa mở cửa, không có phiên đăng nhập TCBS dùng được, và kho thật chỉ có `bars_1m`, `ticks`, `collect_runs`. Không có `flow_15m`, `day_summary`, `stream_latest`, `stream_1m`. Quét, mục "Dòng tiền" và dòng tiền trên thẻ chỉ được chạy trên dữ liệu giả.
- **Với kho hiện tại, bạn sẽ chưa thấy dòng tiền.** Cần chạy `tradingagents collect` và luồng websocket để có các bảng trên.
- **Kiểm màn Hôm nay bằng trình duyệt: hồ sơ mâu thuẫn, nên tự xem lại.** `live-check.md` ghi đã xem bằng Chrome ở 1440 và 360 px, sáng và tối. Các deviation của s9 và một bản trước của cùng file ghi là không xem được (lỗi ABI pandas/NumPy, không mở được cổng localhost). Tôi không xác nhận được bản nào đúng.
- **Lint chưa được xác nhận đầy đủ.** `live-check.md` ghi `ruff` toàn bộ còn 76 lỗi ở các file ngoài phạm vi và chỉ nêu `tests/test_flow_docs.py` là pass. Hãy chạy `uvx ruff check tradingagents cli tests`.

**Cần biết khi dùng**

- **Các ngưỡng cảnh báo là ước lượng**, chưa kiểm bằng số liệu. Lần chạy giả không kêu cảnh báo mới nào (0 cả ba loại), nên chưa biết ngoài thực tế chúng kêu nhiều hay ít.
- **Chưa biết TCBS gửi gì khi một phía sổ lệnh trống lúc giá sàn.** Nếu không có số nào, quét coi là chưa nhận và báo thiếu thay vì cảnh báo `bid_dry`.
- **Độ rộng rổ có thể lệch vài mã** nếu VN30 vừa đổi thành phần, chưa xếp hạng lại và trong ngày chưa lần quét nào hỏi REST. Cảnh báo từng mã không bị ảnh hưởng.
- **Mã lấy giá từ websocket không có giá thấp/cao trong ngày** (hiện "-").

**Việc dọn dẹp**

- Hai script tạm `docs/office/t420/design/check_tmp.py` và `gen_tmp.py` đã bị commit, nên xóa trước khi merge.
- Hàm `_websocket_quotes` trong `tradingagents/scan.py` không được gọi ở đâu.

**Quay lại:** revert nhánh. Không đổi schema; các khóa mới trong nhật ký là tùy chọn.

## Khác với thiết kế kỹ thuật (deviations)

| Luồng | Lý do được báo |
|---|---|
| s2 | Không chạy được ruff: môi trường thiếu ruff và `uvx` không truy cập được cache ngoài workspace (báo hai lần) |
| s4 | Không chạy được ruff: môi trường không có lệnh ruff |
| s6 | Ruff không chạy được: môi trường không cho `uv` ghi cache ngoài workspace |
| s7 | Không chạy được ruff vì `.venv/bin/ruff` không tồn tại; đã chạy 244 test liên quan, `py_compile` và `git diff --check` thành công |
| s9 | Ruff không chạy được: `uv` không ghi được cache ngoài workspace |
| s9 | Ruff không chạy được: `uvx` không tải được từ PyPI do DNS bị chặn; đã sửa tay các lỗi import xác định được (báo hai lần) |
| s9 | Ruff toàn bộ `tradingagents cli tests` còn 76 lỗi ở file ngoài phạm vi; ruff trên file đã sửa pass |
| s9 | Thị trường đóng cửa nên live-check dùng dữ liệu giả, ghi trong `live-check.md` |
| s9 | Thị trường đóng cửa nên live-check không mở `market.db` của người dùng và không kiểm Hôm nay bằng trình duyệt; dùng dữ liệu giả thay thế |
| s9 | Fixture cho trình duyệt không khởi động được: lỗi ABI pandas/NumPy và EPERM khi bind localhost |
| s9 | Thị trường đóng cửa và kho thật thiếu bảng dòng tiền nên live-check dùng dữ liệu giả; không kiểm được trình duyệt do lỗi ABI pandas/NumPy và bind localhost |
| s9 | Live-check dùng dữ liệu giả vì thị trường đóng cửa và kho thật thiếu bảng dòng tiền |

Các lý do của s9 không khớp nhau về việc có mở `market.db`, chạy ruff và xem trình duyệt hay không; có thể chúng thuộc những lần chạy khác nhau. `live-check.md` bản cuối ghi kho thật được mở chỉ đọc.

## 4. Kết quả nằm ở đâu

Nhánh tích hợp **`office/t420/main`** (nhánh gốc của việc này: `office/t420/base`). Chưa merge gì vào nhánh gốc và chưa push gì.
