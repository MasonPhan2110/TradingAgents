# Màn "Kết quả": lời của AI sau này đúng hay sai

Ngày 23/12/2026. Trạng thái: người dùng đã duyệt ngày 23/12/2026.

## Mục đích

Người dùng cần biết đến giờ có nên tin kế hoạch, lời khuyên và kết luận của AI không, và đã đủ bằng chứng để nói vậy chưa. Đây là căn cứ trước khi tính tới backtest nhiều cấu hình và đặt lệnh thật.

**Bố cục, chữ, hình và trạng thái lấy đúng từ `docs/design/trading-agents-design.html`** (bản 23/12/2026: `manKQ` dòng 621–668, CSS dòng 211–241, các đoạn `laKQ` trong mẫu). Số liệu trong đó là hư cấu. Tài liệu này chỉ ghi phần file thiết kế không có: cách tính, nguồn dữ liệu và các tình huống ngoài thiết kế.

**Không làm:** gọi model; đặt lệnh; sửa xếp hạng, nhật ký, memory log hay tài khoản giả lập; chấm từng agent (hiện chỉ lưu kết luận cuối); đưa bảng vào báo cáo chiều hay thêm lệnh CLI.

## Cách làm

| Việc | Cách chọn | Cách khác, vì sao không chọn |
|---|---|---|
| Nơi xem | Màn riêng trên web (người dùng đã chọn) | Báo cáo chiều: dài thêm, chỉ có khi chạy báo cáo. Lệnh terminal: khó so sánh |
| Tính kết quả | Tính lại toàn bộ từ bản ghi và một bộ giá, cùng một quy tắc cho cả năm câu | Đọc `outcome` do `rank.settle` ghi và số trong memory log: hai cách đo khác nhau, chỉ có 20 hoặc 5 phiên, và phải chạy `rank` mới có |
| Lúc tính | Khi bấm "Tính lại"; kết quả được lưu để mở lại là thấy | Tự tính mỗi lần mở màn: mỗi lần mất gần một phút tải giá |

## Giá

- Giá ngày của từng mã lấy từ `vnstock_source.fetch_bars`, có nghỉ giữa các lần gọi. Chạy thử 30 mã mất 46 giây.
- **ETF VN30 cũng lấy từ vnstock** (mã `E1VFVN30`), không dùng Yahoo. Khi thử, Yahoo chậm 3 phiên, làm mất kết quả của một bản xếp hạng; trên các ngày cả hai cùng có, giá hai nguồn khớp nhau.
- Chỉ dùng giá đóng cửa đã chốt (`rank.closed_bars`): trước 15:00 thì bỏ nến hôm nay.
- **Giá đã điều chỉnh cổ tức.** vnstock sửa lại giá quá khứ khi mã chia cổ tức; khi thử có 4 mã như vậy. Lợi nhuận tính trên giá này là đúng. Mức cắt lỗ thì được ghi theo giá lúc đó, nên phải nhân với tỷ lệ (giá điều chỉnh / giá đã thu thập trong `market.db` của cùng ngày) trước khi so. Ngày ghi mức không có trong `market.db` thì dùng ngày thu thập gần nhất trước đó; không có ngày nào thì giữ nguyên mức.

## Quy tắc đo chung

- **Điểm bắt đầu:** giá đóng cửa phiên đầu tiên sau ngày của lời khuyên (`screen_backtest.forward_return`). Riêng cắt lỗ đo từ giá đóng cửa ngày thủng.
- **Chênh lệch:** lợi nhuận của mã trừ lợi nhuận ETF VN30 trên cùng các phiên, ghi bằng "điểm %".
- Chưa trừ phí và thuế.
- Lượt chưa đủ phiên ghi "chờ, 4/5 phiên" và không vào trung bình.

## Năm câu

1. **Mã được chọn.** Mỗi ngày xếp hạng lấy bản cuối cùng, giống lúc `rank` đọc lại lịch sử. Lợi nhuận theo tỷ trọng, so với ETF và trung bình rổ, sau 5 và 20 phiên. Mức bằng chứng tính riêng cho từng kỳ; phần tóm tắt dùng kỳ 20 phiên.
2. **Giữ tiền mặt và mua theo đợt.**
   - "Theo kế hoạch": mua phần đầu theo `rank.allocate` ở phiên bắt đầu. Khi một đợt hoặc điều kiện giảm tỷ trọng đạt vào lúc đóng cửa, điều chỉnh ở giá đóng cửa **phiên sau**. Tiền mặt không sinh lãi.
   - "Mua hết ngay": cùng các mã, cùng tỷ trọng, 100% vốn từ đầu.
   - Mỗi bản đo riêng đủ 20 phiên, kể cả khi đã có bản mới hơn. Không áp dụng cắt lỗ, vì đã đo ở câu 3.
   - Bản không có quan điểm thị trường thì không đo được, ghi "không có kế hoạch theo đợt".
   - Đợt có điều kiện chỉ bằng lời, hoặc cần độ rộng thị trường mà thiếu báo cáo chiều, thì coi là chưa đạt và ghi rõ ở màn chi tiết của bản đó.
3. **Cắt lỗ.** Mỗi phiên lấy mức đang có hiệu lực trước phiên đó theo `scan.stop_of`: mức của lần xem lại gần nhất, không có thì mức trong kế hoạch. Xét cả mã đang giữ và mã trong kế hoạch. Một lần thủng là phiên đầu tiên đóng cửa dưới mức; phải đóng cửa lại trên mức rồi thủng lần nữa mới tính lần mới. Sau 20 phiên giá thấp hơn lúc thủng là "cắt đúng", cao hơn là "bán hụt", bằng nhau thì không tính bên nào. Mức chỉ ghi bằng lời thì không đo được.
4. **Lời khuyên cho mã đang giữ.** Lấy từ báo cáo sáng và chiều. Lời khuyên giống nhau liền nhau cho cùng một mã là một lượt, tính từ lần đầu. Mua thêm đúng khi mã hơn VN30, bán bớt và bán hết đúng khi mã kém VN30. Giữ thì không chấm.
5. **Kết luận từng mã.** Ngày, mã và mức lấy từ memory log; lợi nhuận tính lại bằng quy tắc chung. **Chỉ tính cổ phiếu Việt Nam**, vì so NVDA, BTC hay vàng với VN30 là vô nghĩa. Hold không chấm.

## Khi nào thì đủ để kết luận

- **Đợt tách biệt:** xếp các lượt theo ngày; lượt có thời gian đo chồng lên đợt đang xét thì gộp vào đợt đó. Mỗi đợt chỉ góp **một** giá trị, là trung bình các lượt trong đợt. Áp dụng cho cả năm câu, vì các mã trong cùng một tuần thường lên xuống cùng nhau.
- **Giá trị đem xét:** câu 1 và 2 là chênh lệch; câu 3 là lợi nhuận sau 20 phiên, đổi dấu; câu 4 và 5 là chênh lệch, đổi dấu với lời khuyên bán, bỏ Giữ và Hold.
- **Mức:**
  - không lượt nào tới hạn: "Chưa có dữ liệu";
  - dưới 10 đợt: luôn là "Chưa đủ để kết luận";
  - từ 10 đợt: nếu trung bình lớn hơn 2,8 lần sai số chuẩn thì "Đủ để tin là có ích"; nhỏ hơn −2,8 lần thì "không có ích"; ở giữa vẫn là "Chưa đủ".
- **Hệ quả:** với kỳ 5 phiên cần ít nhất 50 phiên, khoảng hai tháng rưỡi có lời khuyên đều. Với kỳ 20 phiên cần ít nhất 200 phiên, khoảng **mười tháng**. Màn phải nói thật điều này, không hạ ngưỡng để có kết luận sớm.
- Mở màn nhiều lần làm tăng khả năng gặp kết quả đẹp do may mắn, nên 2,8 là ngưỡng tối thiểu, không phải bằng chứng tuyệt đối.
- Ngưỡng ban đầu là 2,3. Người dùng duyệt nâng lên 2,8 ngày 23/12/2026: các đợt vẫn chồng nhau một phần, nên với 10 đợt, ngưỡng 2,3 kết luận nhầm do may rủi khoảng 10% số lần (mô phỏng), gấp đôi dự tính.

## Máy chủ và lưu trữ

- File mới `tradingagents/ui/results.py`: các hàm tính thuần, nhận giá qua tham số để test không cần mạng.
- `GET /api/results`: kết quả đã lưu và trạng thái đang tính. `POST /api/results`: tính lại, dùng cùng lớp kiểm tra nguồn gốc với các lệnh chạy (`run_guard`).
- Mỗi lúc chỉ một lần tính. Đang chạy báo cáo, thu thập hay phân tích thì nút khóa và ghi lý do, vì dùng chung hạn mức vnstock.
- Kết quả lưu ở `<results_dir>/results/<BASKET>.json` bằng `write_json`, có `schema_version`. Đây là dữ liệu suy ra: xóa đi thì tính lại được.
- Trang chỉ hiển thị. Mọi con số, câu trả lời ngắn và mức bằng chứng do máy chủ gửi.

## Giao diện

- Địa chỉ `#/results`; màn con ghi trong địa chỉ (`?ranking=`, `?advice=`, `?rating=`), nên nút Back của trình duyệt chạy đúng.
- Menu: "Kết quả" nằm giữa Báo cáo và Backtest. App thật còn mục Cài đặt mà bản thiết kế không có. Trên máy tính menu có 7 mục; trên điện thoại giữ 6 mục như bản thiết kế, Cài đặt mở từ màn Tác vụ và ô tìm nhanh.
- Chi tiết mã mở được cả mã không còn trong kế hoạch, nếu đã có nến trong `market.db`. Hiện máy chủ trả về "không có".
- "Bài học" chỉ hiện khi xếp hạng đã có sẵn; màn này không tạo mới.
- "Kết quả sắp có" tính theo ngày làm việc, trừ 01/01, và ghi là dự kiến. Dịp Tết sẽ lệch.

## Tình huống

- **Chưa tính lần nào:** ghi rõ và có nút Tính.
- **Đang tính, tính xong, lỗi:** theo bản thiết kế. Lỗi thì giữ kết quả cũ kèm giờ.
- **Thiếu giá vài mã:** ghi tên mã. Thiếu mã được chọn thì bản đó không đo; thiếu mã khác trong rổ thì trung bình rổ tính trên các mã còn lại, cần ít nhất một nửa rổ.
- **Thiếu giá ETF:** coi là không tính được.
- **Một bản ghi hỏng:** bỏ qua bản đó và ghi rõ, không làm hỏng cả màn.

## Kiểm tra

- Test cho từng câu với giá giả: biên đúng 5 và 20 phiên, nến hôm nay chưa chốt, hai bản cùng ngày, lời khuyên lặp, thủng rồi hồi rồi thủng lại, mã chia cổ tức, gộp đợt, ngưỡng 9 và 10 đợt.
- Test không nhìn trước: đợt mua đạt điều kiện hôm nào thì chỉ tác động từ phiên sau; mức cắt lỗ đặt buổi chiều không áp dụng cho chính phiên đó.
- Test không ghi vào bản ghi gốc.
- Đối chiếu một lần trên dữ liệu thật, chỉ đọc, với `results_dir` tạm; so với bản tính thử độc lập ngày 23/12.
- So màn thật với bản thiết kế ở 1440, 1024 và 390px, giao diện tối và sáng.
- Cập nhật `HUONG_DAN.md`, `CLAUDE.md`, `HANDOFF.md` và code graph.
