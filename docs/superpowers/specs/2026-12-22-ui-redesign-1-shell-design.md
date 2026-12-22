# Thiết kế lại giao diện, phần 1: khung chung

Ngày 22/12/2026. Trạng thái: người dùng đã duyệt ngày 22/12/2026.

## Mục đích

Người dùng muốn làm lại toàn bộ UI/UX. Bản thiết kế nằm ở `docs/design/`:

- `trading-agents-design.html`: bản tổng kết, mở bằng trình duyệt.
- `prototype-source.html`: mã nguồn prototype (CSS, chữ, trạng thái). Lấy kích thước và chữ từ đây; dữ liệu trong đó là minh họa.
- `tokens.css`: màu, cỡ chữ, khoảng cách.

Phần 1 dựng khung mà mọi màn dùng chung. Các phần sau thay từng màn bên trong khung này.

| Phần | Nội dung |
|---|---|
| **1 (tài liệu này)** | Màu, font, menu, tìm nhanh, dòng đầu màn, băng báo hệ thống, dải lệnh đang chạy |
| 2 | Hôm nay và Chi tiết một mã, bỏ Văn phòng AI và Dashboard |
| 3 | Tài khoản |
| 4 | Tác vụ và hệ thống, kèm API trạng thái từng bước và từng agent |
| 5 | Báo cáo và Backtest |

## Cách làm

1. **Thay dần trong app hiện tại (cách dùng trong tài liệu này).** Màn cũ nằm trong khung mới và nhận màu mới ngay. Dùng thử được sớm, mỗi phần đều chạy được. Đổi lại, trong lúc chuyển thì màn cũ và mới chưa đồng bộ.
2. **Làm bản mới song song, chuyển một lần.** Không có giai đoạn lẫn lộn, nhưng phải giữ hai khung và lỗi dồn về cuối.

Người dùng chọn cách 1 khi duyệt tài liệu này.

## Phạm vi

**Làm:** các mục từ "Màu và font" đến "Dải lệnh" bên dưới, API đi kèm, test, `HUONG_DAN.md` mục 3m, code graph.

**Không làm ở phần 1:** đổi bố cục bên trong màn cũ; nút Mua/Bán/đặt lệnh (không làm ở phần nào); tên phòng, bước hay lượt tranh luận trong dải lệnh (phần 4); kết luận Hold/Buy trong dải lệnh (phần 4).

**Coi là hỏng nếu:** một chức năng hiện có không còn đường vào; số cũ trông như số mới; liên kết sâu cũ (`#/control?report=…`, `#/?section=…`, `#/chart/HPG`, `#/office?room=…`) không còn chạy.

## Màu và font

Giữ **tên biến đang dùng** trong `styles.css` và chỉ đổi giá trị, để màn cũ nhận màu mới mà không phải sửa từng chỗ.

| Biến | Token thiết kế | Tối | Sáng |
|---|---|---|---|
| `--bg` | nen | #15181B | #F5F6F7 |
| `--panel` | mat | #1C2024 | #FFFFFF |
| `--panel-2` | mat2 | #272C32 | #E5E8EB |
| `--line` | vien | #30363C | #D6DBDF |
| `--line-strong` (mới) | vien2 | #68737E | #7F8992 |
| `--text` | chu | #E9EBED | #15181B |
| `--text-2` (mới) | chu2 | #B4BBC2 | #465058 |
| `--muted` | chu3 | #9DA6AF | #566069 |
| `--up` | tang | #4CC38A | #0B7547 |
| `--down` | giam | #FF7587 | #C01F3D |
| `--flat` (mới) | tc | #E8D05A | #756000 |
| `--accent`, `--info` | nhan | #8FB3FF | #2354C4 |
| `--accent-bg` | nhan-nen | #2A3A5C | #D3DFFB |
| `--warn` | cb | #FF9F47 | #A34700 |
| `--warn-bg`, `--bad-bg` | cb-nen | #33271B | #FFECD8 |
| `--on-warn` (mới) | tren-cb | #1D1206 | #FFFFFF |

- Bảy biến riêng của Văn phòng AI (`--floor --floor-line --wall --room-floor --desk --screen --board-bg`) giữ nguyên giá trị; màn đó bị bỏ ở phần 2.
- Thêm biến cỡ chữ `--fs-1..7` = 12/13/15/17/22/28/32px, khoảng cách `--sp-1..6` = 4/8/12/16/24/32px, bo góc `--r-1/2` = 2/4px. Khung mới dùng chúng; màn cũ chưa đổi.
- Vẫn có đủ ba chế độ Tối, Sáng, Theo hệ thống, mặc định Tối, và quy tắc trong `index.html` giữ nguyên.
- Font Source Sans 3, độ đậm 400 và 600, tự phục vụ từ bản build, không gọi CDN. Thêm gói `@fontsource/source-sans-3` (giấy phép OFL-1.1) và chỉ nhập các tập `latin`, `latin-ext`, `vietnamese`. Font dự phòng: `"Segoe UI", system-ui, sans-serif`. Cỡ chữ gốc của trang vẫn là 14px để màn cũ không xô lệch; khung mới dùng 15px.
- Không đặt chữ màu `--up`/`--down` trên nền `--accent-bg`: độ tương phản chỉ 4,31–4,48.

## Menu và đường dẫn

| Mục | Mở (phần 1) | Nhãn ở 390px |
|---|---|---|
| Hôm nay | `#/` (Dashboard cũ) | Hôm nay |
| Tài khoản | `#/account` | Tài khoản |
| Báo cáo | `#/control?section=reports` | Báo cáo |
| Backtest | `#/replay` | Backtest |
| Tác vụ và hệ thống | `#/control` | Tác vụ |
| Văn phòng AI (tạm, tới hết phần 2) | `#/office` | không có, mở bằng ô tìm |

- Từ 761px: cột trái rộng 208px, gồm tên app, nút tìm, menu, nút giao diện. Từ 760px trở xuống: hàng trên có tên app, nút tìm và nút giao diện; menu 5 mục dính cạnh dưới; vùng bấm cao ít nhất 44px. Ngăn kéo ☰ bị bỏ.
- Mục đang xem có `aria-current="page"`. `#/chart/<MÃ>` tính là Hôm nay. `#/control` có tham số `section=reports`, `report` hoặc `filter` tính là Báo cáo; còn lại tính là Tác vụ và hệ thống.
- Địa chỉ trống hoặc lạ mở **Hôm nay** thay cho Văn phòng AI. Các chuyển hướng cũ giữ nguyên, riêng `#/reports` chuyển tới `#/control?section=reports`.
- Bấm một mục menu không kèm tham số thì cuộn về đầu trang. Các quy tắc focus của liên kết sâu giữ nguyên. Đưa focus vào tiêu đề màn sẽ làm cùng từng màn mới, vì phần lớn màn cũ chưa có tiêu đề.
- Giữ liên kết "Bỏ qua tới nội dung".

## Tìm nhanh

- Nút "Tìm màn, mã" (ở 390px chỉ có biểu tượng) hoặc Ctrl/⌘+K mở hộp nhỏ có nhãn "Tìm màn hoặc mã". Dùng lại `PageSearch` hiện có: bỏ dấu, phím mũi tên, Enter, combobox ARIA.
- Khi ô trống: hiện sáu màn trong bảng menu. Gõ 2–5 chữ hoặc số thì có thêm mã đó, ghi chú "Chi tiết mã", mở `#/chart/<MÃ>`.
- Escape, bấm ra ngoài, nút Đóng, hoặc chọn một kết quả đều đóng hộp. Escape và Đóng trả focus về nút tìm.
- Không khớp: "Không tìm thấy màn hay mã nào."
- Mã không có trong kế hoạch lẫn danh mục thì màn biểu đồ báo "Chưa có dữ liệu cho mã XYZ. Chỉ xem được mã trong kế hoạch hoặc đang giữ." thay cho lỗi 404 thô.

## Dòng đầu màn

Hiện ở mọi màn, phía trên nội dung: `Thứ Ba 22/12/2026, trong phiên · Giá đang khớp, quét lúc 10:42 · TCBS còn 6 giờ 20 phút`.

**Phiên** (theo giờ Hà Nội của máy chủ):

| `phase` | Khi | Chữ |
|---|---|---|
| `none` | cuối tuần, hoặc vòng quét đã xác định hôm nay không có phiên | không có phiên |
| `before` | trước 09:00 | trước phiên |
| `open` | 09:00–15:00 | trong phiên |
| `after` | từ 15:00 | sau phiên |

**Giá:** dựa trên quy tắc của `views.overview`, chặt hơn ở hai điểm: ngày không có phiên luôn dùng giá đóng cửa gần nhất, và một điểm quét không có giá nào thì không tính là đã quét.

| Trường hợp | `price.kind`, `price.at` | Chữ |
|---|---|---|
| Từ 15:00, và có báo cáo chiều hôm nay viết từ 15:00 trở đi | `close`, ngày hôm nay | Giá đóng cửa 22/12 |
| Hôm nay đã quét, chưa tới 15:00 | `live`, giờ điểm quét cuối | Giá đang khớp, quét lúc 10:42 |
| Hôm nay đã quét, từ 15:00 | `last`, giờ điểm quét cuối | Giá quét cuối phiên 14:58 |
| Hôm nay chưa quét được giá nào, hoặc không có phiên | `close`, ngày báo cáo chiều gần nhất | Giá đóng cửa 21/12 |
| Chưa có gì | `null` | Chưa quét giá lần nào |

Báo cáo chiều chạy trước 15:00 hoặc vào cuối tuần chỉ là bản tạm: nó không bao giờ được coi là giá đóng cửa của ngày đó, kể cả khi xem lại hôm sau với ngày cuối tuần.

Khi `price.kind` là `live` và đang có băng số cũ, quét lỗi hoặc mất kết nối, phần giá đổi thành "Số cũ, quét lúc 10:42" màu cảnh báo. Giá `last` và `close` không bị đổi, vì chúng không cần quét thêm.

**TCBS:** "TCBS còn 6 giờ 20 phút". Dưới 60 phút thì đổi màu cảnh báo và có "Đăng nhập lại". Hết hạn: "TCBS đã hết hạn lúc 17:02" kèm "Đăng nhập lại". Chưa đăng nhập: "TCBS chưa đăng nhập" kèm "Đăng nhập". Đã đăng nhập nhưng không đọc được hạn: "TCBS chưa rõ hạn" màu cảnh báo, kèm "Đăng nhập lại". Các liên kết mở `#/control?section=login`. Khối đăng nhập ở màn Điều khiển hiện chỉ có khi hết hạn hoặc chưa đăng nhập; sửa để nó cũng hiện khi còn dưới 60 phút.

## Băng báo hệ thống

Nằm trên dòng đầu màn, chữ và viền màu cảnh báo, mỗi loại một băng, theo thứ tự:

| Khi | Chữ | Nút |
|---|---|---|
| KILL bật | Khóa lệnh KILL đang bật. Chỉ tắt được ngoài giao diện này. | không có |
| Hai lần liền không đọc được `/api/status` | Mất kết nối tới TradingAgents từ 10:44. Mọi màn đang giữ số cũ. | Thử lại |
| Đang trong phiên và quét lỗi từ 3 lần liên tiếp | Quét giá lỗi 3 lần liên tiếp, lần cuối lúc 10:48: (nội dung lỗi) | Xem tác vụ |
| `scan.stale` đúng, `price.kind` là `live`, và không thuộc hai dòng trên | Số liệu đã cũ. Lần quét gần nhất lúc 10:42, bình thường quét mỗi 2 phút. | Xem tác vụ |

- Giờ trong băng số cũ là `price.at`, không phải `scan.last_ok`, vì `last_ok` có thể là của hôm trước. Đầu phiên, khi chưa quét được lần nào, không có băng số cũ; dòng đầu màn vẫn ghi giá đóng cửa hôm trước.
- Ngoài phiên không báo quét lỗi, vì vòng quét không chạy nên số lần lỗi không tự hết.
- "Từ 10:44" là giờ của lần đọc thành công cuối. Khi mất kết nối, các băng khác giữ nội dung đọc được lần cuối.
- "Xem tác vụ" mở `#/control?section=run`. "Thử lại" đọc ngay.
- Dashboard bỏ các băng trùng: quét lỗi, số cũ, TCBS hết hạn hoặc sắp hết, không có phiên. Giữ băng "Không đọc được tài khoản". Văn phòng AI không đổi.

## Dải lệnh

| Trạng thái | Chữ | Bấm mở |
|---|---|---|
| Đang chạy | "Đang phân tích HPG" · "Đang chạy báo cáo sáng" · "Đang chạy báo cáo chiều" · "Đang thu thập dữ liệu" | `#/control?section=run` |
| Xong | "Đã phân tích xong HPG" · "Báo cáo sáng đã xong" · "Báo cáo chiều đã xong" · "Thu thập dữ liệu đã xong" | báo cáo vừa tạo (`#/control?report=…`); không có thì `#/control?section=run` |
| Lỗi | "Phân tích HPG đã dừng vì lỗi" · "Báo cáo sáng đã dừng vì lỗi" · … | `#/control?section=run` |

- Nằm dưới băng báo, ở mọi màn trừ `#/control` (kể cả khi đang xem Báo cáo), vì màn đó đã hiện lệnh và log.
- Tải lại trang khi lệnh đang chạy thì dải vẫn có.
- "Xong" và "Lỗi" chỉ hiện nếu tab này đã thấy lệnh đó đang chạy, và mất khi người dùng bấm dải hoặc mở `#/control`. Nhờ vậy lệnh đã xong từ sáng không hiện lại cả ngày.

## Thông tin của thanh trên và thanh dưới cũ

Thanh trên (nhãn LLM, tên máy chủ) và thanh trạng thái cuối màn (DocGraph, Collect, vòng quét) bị bỏ khỏi khung. Chúng chuyển xuống cuối màn `#/control` cho tới khi phần 4 có mục "Hệ thống". Các màn khác nhờ vậy cũng không còn gọi `/api/office` mỗi 60 giây.

## Máy chủ

`GET /api/status` trả thêm, không bỏ trường nào:

```json
{
  "day": "2026-12-22",
  "phase": "open",
  "price": {"kind": "live", "at": "10:42"},
  "kill": false,
  "run": {"status": "running", "command": "research", "ticker": "HPG", "started_at": "10:31",
          "finished_at": null, "error": null, "report": null}
}
```

- `price` là `null` khi chưa có gì; `price.at` là `HH:MM` với `live`/`last`, là `YYYY-MM-DD` với `close`.
- `kill` lấy từ `guard.killed`. `run` lấy từ `runner.status()`, là `null` khi không có bộ chạy lệnh.
- `runner.status()` thêm `ticker`, nên `/api/run` cũng có.
- Chỉ đọc file và bộ nhớ: không gọi mạng, không gọi model, không ghi file.
- Khung đọc `/api/status` mỗi 10 giây khi tab đang hiện, và đọc ngay khi tab hiện lại. Một chỗ đọc duy nhất, dùng chung cho dòng đầu màn, băng báo, dải lệnh và phần trạng thái ở cuối `#/control`.

## Kiểm thử

- **Python:** từng dòng của bảng phiên và bảng giá, KILL bật/tắt, `run` khi có và không có bộ chạy, `ticker` trong trạng thái lệnh và được xóa khi chạy lệnh khác.
- **Vitest:** menu, mục đang xem với từng loại địa chỉ, địa chỉ mặc định, ô tìm (mở, đóng, focus, mã), dòng đầu màn, thứ tự và chữ của băng báo, vòng đời của dải lệnh, giá trị màu ở cả ba chế độ. Test gắn với ngăn kéo, thanh trên và màu cũ được viết lại theo khung mới. Test liên kết sâu phải qua mà không sửa phần địa chỉ, trừ `#/reports` có đích mới.
- **Tương phản:** test tính tỉ lệ cho `--text`, `--text-2`, `--muted`, `--up`, `--down`, `--flat`, `--warn` trên `--bg`, `--panel`, `--panel-2`, `--warn-bg`, đạt ít nhất 4,5 ở cả hai giao diện.
- **Chạy thật, chỉ đọc:** mở bằng Chrome trên `results_dir` tạm (bản sao nhật ký và xếp hạng), xem cả sáu địa chỉ ở 1440, 1024 và 390px, tối và sáng. Không có tràn ngang ngoài các bảng đã tự cuộn. Hash nhật ký thật không đổi.
- Toàn bộ pytest, ruff, vitest, build và `codegraph --check` phải qua.

## Tài liệu

`HUONG_DAN.md` mục 3m: viết lại "Khung trang", sửa câu về màn mặc định và chỗ nhắc băng báo của Dashboard. Cập nhật `docs/superpowers/HANDOFF.md`.

## Quyết định do Claude đề xuất, người dùng đã duyệt cùng tài liệu

- Địa chỉ trống mở Hôm nay thay cho Văn phòng AI.
- Văn phòng AI là mục menu tạm tới hết phần 2; trên điện thoại chỉ mở được bằng ô tìm.
- Giữ chế độ Theo hệ thống, dù thiết kế chỉ vẽ Tối và Sáng.
- Thông tin LLM, tên máy chủ, DocGraph và Collect tạm nằm cuối màn Tác vụ và hệ thống.
- Báo mất kết nối sau hai lần đọc lỗi (khoảng 20 giây), không phải ngay lần đầu.
- Dải "Xong"/"Lỗi" chỉ hiện ở tab đã thấy lệnh chạy.
- Các quy tắc về số cũ và quét lỗi ở trên.

## Việc để người viết code tự quyết

Tên component, cách chia file, cách truyền trạng thái chung, cách sắp xếp CSS. Ràng buộc: không thêm thư viện nào ngoài gói font; nhãn tiếng Việt, tên trong code tiếng Anh.
