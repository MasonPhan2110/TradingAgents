# t416: lưu cung cầu, khối ngoại, room và thỏa thuận cuối ngày vào `market.db`

**Tóm lại:** mã đã xong và bộ test đạt. Nhưng **phần lưu mới chưa chạy lần nào với TCBS thật** (AC-42), và **`ruff` chưa chạy** (một phần AC-41).

**Việc gấp:** các dữ liệu này (trừ một tháng tỷ lệ) chỉ có trong ngày. Muốn giữ phiên 29/12 thì phải chạy sau 15:00 và trước nửa đêm hôm nay (xem mục 4).

## 1. Đã làm gì

**Kiểm tra thật trước khi viết mã lưu (AC-1 đến AC-6)**
- Chạy chỉ đọc lúc 12:29–12:35 ngày 29/12/2026 (giờ nghỉ trưa). Kết quả ghi trong docstring của `tcbs_market.py`.
- Khối lượng và room tính bằng cổ phiếu, giá và giá trị bằng VND, `bup`/`sdp` là tỷ lệ 0–1.
- `bsa-ext` trả mỗi phút một dòng, nên khung 15 phút được tự cộng từ `bu`/`sd`.
- Giao dịch thỏa thuận chỉ ghi giờ, không ghi ngày.
- `board` đọc được theo danh sách mã: 600 mã một request được, 711 mã bị từ chối.

**Bảng và đọc dữ liệu (AC-7, AC-8, AC-29 đến AC-32)**
- Thêm bốn bảng `flow_15m`, `flow_ratio_1d`, `day_summary`, `put_through`; ba bảng cũ không đổi.
- Mỗi mã/ngày hoặc sàn/ngày được ghi trọn trong một transaction; kết quả kém hơn không đè kết quả đã lưu.
- Năm hàm đọc trong `collect.py`: `flow_windows`, `flow_days`, `day_summaries`, `put_through_deals`, `flow_coverage`. Chúng mở file chỉ đọc và không trả dữ liệu sau ngày `until`.

**Thu dữ liệu (AC-9 đến AC-28)**
- Cung cầu 15 phút theo bốn nhóm, chỉ lưu khi mọi dòng ghi đúng ngày của nến.
- Khối ngoại, room, tổng khối lượng, giá trị và sổ lệnh 3 mức, đối chiếu ngày và khối lượng với nến.
- Thỏa thuận đã khớp của cả ba sàn, theo quy tắc ngày của AC-21.
- Một tháng tỷ lệ từ `bsa-month`, bảng riêng, không có khối lượng.
- `run` gửi tối đa 9 request/giây, kể cả khi `--rate` lớn hơn.
- Với 30 mã: thêm 124 request mỗi lượt, 244 ở lượt đầu (test đếm bằng dữ liệu giả). Thời gian khoảng 40 và 80 giây ở 3 request/giây là **ước tính**.

**Nơi gọi và tài liệu (AC-33 đến AC-40)**
- CLI, `collect --status` và bot Telegram hiện dữ liệu mới; trang web không đếm sàn thành mã.
- Đã cập nhật `HUONG_DAN.md` 3i, `CLAUDE.md` và `docs/codegraph/`.

### Khác với thiết kế
- **s1:** `supply_demand_windows` gộp dòng theo phút thành khung, tự tính tổng cộng dồn và ba tỷ lệ, vì `bms`/`sms` của TCBS là tổng trượt. `time`/`at` là giờ bắt đầu khung.
- **s1:** `bup` và `sdp` cùng bằng 0 được trả là None (số không biết là NULL, không phải 0).
- **s1:** `BOARD_TICKERS = 400`, thấp hơn mức 600 đã thử được.
- **s3:** sửa `_slot` trong `tcbs_market.py`: dòng có `s` mà không đọc được `t` lấy giờ từ `at`. Nếu không, hai dòng trùng khóa chính sẽ làm cả lượt dừng vì `IntegrityError`.
- **s5:** câu trả lời thật không ghi ngày cho thỏa thuận, nên luôn theo quy tắc "không ghi ngày". Nhánh "có ghi ngày" của AC-21 chỉ được thử bằng dữ liệu giả.
- **s6:** thêm module `tradingagents/collect_summary.py` để CLI và bot dùng chung câu chữ và cách đếm.
- **s7:** không làm lượt chạy thật vì lúc 13:12 phiên 29/12 còn đang giao dịch.
- **s7:** số request và thời gian trong `HUONG_DAN.md` chưa sửa theo số đo thật; thời gian được ghi là ước tính.
- **s7:** chưa chạy `uvx ruff check tradingagents cli tests` vì chưa được cấp quyền và máy không cài `ruff`.

## 2. Test

Lệnh: `.venv/bin/python -m pytest -q`

Kết quả mới nhất: **3271 passed, 2 skipped, 1 deselected**, 34 warnings, 411 giây.
- Hai test bị bỏ qua vì thiếu `langchain_aws` và máy không có `flock`.

Test dùng dữ liệu giả, không ra mạng:
- Mới: `tests/test_tcbs_market_live.py` (mẫu giống câu trả lời thật, không gọi TCBS), `tests/test_collect_flow.py`, `tests/test_collect_read.py`, `tests/test_collect_callers.py`, `tests/test_collect_docs.py`.
- Sửa: `tests/test_tcbs_market.py` (docstring mới, theo AC-5), `tests/test_collect.py` (fake trả lời thêm đường dẫn mới), `tests/test_ui_views.py` (thêm test đếm mã).

## 3. Rủi ro còn lại

- **Chưa chạy thật phần lưu.** Chưa biết `collect.run` có lưu được dữ liệu thật hay ra `mismatch`/`undated`, cũng chưa đo số request và thời gian.
- **Chưa chạy `ruff`.** Nên chạy `uvx ruff check tradingagents cli tests` trước khi merge.
- **Chưa kiểm chứng với TCBS:**
  - Sổ lệnh còn gì sau giờ đóng cửa.
  - `tradingDate` của bảng giá trước 09:00.
  - Mọi đơn vị và cách ghi ngày mới chỉ thấy một lần, vào giờ nghỉ trưa một ngày.
- **Thỏa thuận là dữ liệu có bằng chứng ngày yếu nhất.** Nó chỉ được lưu trong ngày phiên, sau giờ đóng cửa, và khi danh sách khác lần lưu trước. Lần đầu chưa có gì để so. Sang hôm sau thì không lấy lại được.
- **Cung cầu thiếu vẫn có thể được ghi `ok`.** Tổng thấp hơn khối lượng nến được chấp nhận theo AC-11 (ATO/ATC không có bên chủ động), và mục đã `ok` không được hỏi lại.
- **Trang web khi lượt dừng ở bảng giá hoặc ở sàn** có thể báo thiếu một mã thực ra đã xong (đã chấp nhận trong thiết kế).
- **Nếu quay lại mã cũ:** các bảng thừa không ảnh hưởng, nhưng dòng `put_through` trong `collect_runs` có thể bị trang web cũ đếm như một mã.
- **Code graph:** bước viết báo cáo này không chạy lại được `scripts/codegraph.py --check` (cần quyền). Chỉ xác nhận `tcbs_market` và `collect_summary` có trong `docs/codegraph/MODULES.md`.

## 4. Nên kiểm tra bằng tay

Chạy sau 15:00, từ thư mục worktree `/Users/nhatminhphan/.office/worktrees/t416/main`. Nếu đăng nhập TCBS hết hạn, chạy `tradingagents login tcbs` trước.

Thử trước vào file tạm:

```bash
TRADINGAGENTS_MARKET_DB_PATH=/tmp/t416-market.db /Users/nhatminhphan/Desktop/Code/TradingAgents/.venv/bin/python -m cli.main collect --symbols HDB,FPT,SHS
```

Chạy lại đúng lệnh đó: phần đã `ok` không được hỏi lại. Nếu các trạng thái ổn, chạy lượt thật để giữ dữ liệu trong ngày:

```bash
/Users/nhatminhphan/Desktop/Code/TradingAgents/.venv/bin/python -m cli.main collect VN30 --portfolio tcbs
```

Lượt này ghi vào `market.db` thật (chỉ thêm bảng mới, không đổi bảng cũ).

## 5. Mã nằm ở đâu

Nhánh tích hợp: `office/t416/main`, dựng trên `office/t415/main`. **Chưa merge gì vào nhánh gốc và chưa push.**
