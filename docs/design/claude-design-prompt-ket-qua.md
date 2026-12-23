# Thêm màn "Kết quả" cho TradingAgents

## Việc cần làm

Thiết kế thêm **một màn mới, "Kết quả"**, vào bản thiết kế TradingAgents đã có. Tôi gửi kèm hai file:

- `trading-agents-design.html`: toàn bộ thiết kế hiện tại.
- `tokens.css`: màu, cỡ chữ, khoảng cách.

Giữ nguyên các màn cũ, khung chung, token và component. Màn mới phải trông như đã có từ đầu: dùng lại kiểu bảng, bộ lọc, nhãn, nút và cách ghi độ mới của số liệu. Nếu thật sự cần token hoặc component mới, liệt kê riêng kèm lý do.

Làm luôn bản hoàn chỉnh, không cần đưa nhiều hướng. Trả lại file thiết kế đầy đủ, bấm được, đã có màn mới và mục "Kết quả" trong menu. Cho biết bạn đặt mục này ở đâu trong menu và vì sao.

## Màn này để làm gì

AI lập kế hoạch mua cho rổ VN30, khuyên giữ hay bán từng mã, và kết luận về từng mã. Màn "Kết quả" cho biết **những lời đó sau này đúng hay sai**.

Người dùng là một nhà đầu tư cá nhân, không phải chuyên gia thống kê. Họ mở màn này khoảng mỗi tuần một lần, ngoài giờ giao dịch, để quyết định có nên tin kế hoạch của AI hơn, hay chưa.

Trong khoảng 10 giây đầu, màn phải trả lời được: **"Đến giờ AI có đáng tin không, và đã đủ bằng chứng để nói vậy chưa?"**

Điều quan trọng nhất là **không làm người xem tin quá mức**. Số lượt đo còn ít. Một con số xanh đẹp dựa trên 4 lượt không được trông chắc chắn như một con số dựa trên 40 lượt.

## Năm câu hỏi

Phần đầu màn tóm tắt cả năm câu. Mỗi câu có câu trả lời ngắn bằng lời, con số chính, số lượt đo và mức bằng chứng. Bên dưới là chi tiết từng câu. Bạn chọn cách bố trí: một trang cuộn, thẻ chuyển, hoặc cách khác.

1. **Mã được chọn có hơn VN30 không?** Với từng bản xếp hạng: lợi nhuận của các mã được chọn (tính theo tỷ trọng), so với ETF VN30 và trung bình cả rổ. Đổi được giữa 5 phiên và 20 phiên sau.
2. **Giữ tiền mặt và mua theo đợt có ích không?** Với từng bản xếp hạng: lợi nhuận trên toàn bộ vốn khi làm đúng kế hoạch, so với mua hết cùng các mã đó ngay từ đầu. Chỉ có 20 phiên.
3. **Cắt lỗ có đúng không?** Với từng lần giá đóng cửa thủng mức cắt lỗ: sau 5 và 20 phiên giá giảm tiếp (cắt đúng) hay hồi lại (bán hụt).
4. **Lời khuyên cho mã đang giữ có đúng không?** Theo bốn lời khuyên: mua thêm, giữ, bán bớt, bán hết. So với ETF VN30 sau 5 phiên.
5. **Kết luận phân tích từng mã có đúng không?** Theo năm mức: Buy, Overweight, Hold, Underweight, Sell. So với ETF VN30 sau 5 phiên.

## Các thao tác

- Câu 1: đổi giữa 5 phiên và 20 phiên.
- Bấm một bản xếp hạng để xem chi tiết từng mã trong bản đó, và mở báo cáo gốc ở màn Báo cáo.
- Bấm một lời khuyên hoặc một mức kết luận để xem các lượt đã gộp vào: ngày, mã, lợi nhuận, chênh lệch so với VN30.
- Bấm một mã để tới màn chi tiết của mã đó.
- Tính lại: miễn phí, không gọi model AI, nên không cần bước xác nhận.

Không có thao tác nào khác. Không có nút Mua, Bán hay Đặt lệnh.

## Mức bằng chứng

Máy chủ gửi sẵn một trong bốn mức cho mỗi câu, giao diện chỉ hiển thị:

- **Chưa có dữ liệu:** chưa lượt nào tới hạn.
- **Chưa đủ để kết luận:** đã có số nhưng còn ít lượt. Đây là trạng thái thường gặp nhất trong vài tháng đầu, nên phải trông tự nhiên, không giống lỗi hay cảnh báo.
- **Đủ để tin là có ích.**
- **Đủ để tin là không có ích.**

Quy tắc đi kèm:

- Con số nào cũng đi cùng số lượt đo, ngay bên cạnh.
- Khi chưa đủ để kết luận, con số phải nhẹ hơn về hình ảnh so với khi đã đủ. Không dùng màu xanh hoặc đỏ nổi bật cho phần kết luận.
- Các bản xếp hạng có thời gian đo trùng nhau không phải bằng chứng riêng. Luôn ghi cả hai số, ví dụ "4 bản, 2 đợt tách biệt", kèm một câu giải thích dễ hiểu.
- Lời khuyên giống nhau cho cùng một mã trong nhiều ngày liền chỉ tính là một lượt.

## Quy tắc hiển thị

Giữ mọi quy tắc của bản thiết kế hiện tại. Nhắc lại các điểm dễ sai ở màn này:

- Xanh lá là tăng, đỏ là giảm, vàng là không đổi, xám là không có dữ liệu. Các màu này chỉ dùng cho lợi nhuận và chênh lệch. **"AI đúng" hay "AI sai" không dùng xanh và đỏ:** một lời khuyên bán đúng đi cùng giá giảm, nên dùng chung màu sẽ gây hiểu nhầm. Dùng chữ hoặc biểu tượng.
- Luôn có dấu + hoặc −, không chỉ dựa vào màu.
- Số kiểu Việt Nam: `+2,4%`, `27.650`. Cột số căn phải. Không có dữ liệu thì hiện `—`, khác với `0`.
- Lợi nhuận ghi bằng %. Chênh lệch giữa hai lợi nhuận ghi bằng "điểm %".
- Lượt chưa tới hạn ghi rõ đang ở đâu, ví dụ "chờ, 4/5 phiên". Lượt này không được tính vào trung bình.
- Ghi rõ: đo từ giá đóng cửa phiên đầu tiên sau ngày xếp hạng, chưa trừ phí và thuế.
- Chữ tiếng Việt đủ dấu, câu ngắn. Tránh thuật ngữ thống kê như "alpha", "mẫu", "ý nghĩa thống kê".
- Biểu đồ chỉ dùng khi giúp hiểu nhanh hơn bảng. Không nối các lượt đo rời nhau thành một đường.

## Dữ liệu mẫu (hư cấu)

Thời điểm: thứ Ba 22/12/2026, 10:42, trong phiên. Kết quả tính tới giá đóng cửa ngày 21/12.

### Câu 1: mã được chọn so với VN30

Sau 20 phiên. Trung bình **+0,2 điểm %** so với ETF VN30, 3/4 bản hơn. 4 bản đã đo, 2 đợt tách biệt. Chưa đủ để kết luận.

| Ngày xếp hạng | Mã được chọn | Trung bình rổ | ETF VN30 | Chênh với ETF | Số mã hơn trung bình rổ |
|---|---|---|---|---|---|
| 14/12 | — | — | — | chờ, 4/20 phiên | — |
| 30/11 | — | — | — | chờ, 14/20 phiên | — |
| 16/11 | +1,4% | +0,3% | +0,7% | +0,7 | 6/10 |
| 26/10 | −3,1% | −2,2% | −1,8% | −1,3 | 5/10 |
| 06/10 | +1,9% | +0,9% | +1,3% | +0,6 | 6/10 |
| 05/10 | +2,4% | +1,1% | +1,6% | +0,8 | 6/10 |

Sau 5 phiên. Trung bình **−0,1 điểm %**, 3/5 bản hơn. 5 bản đã đo, 4 đợt tách biệt. Chưa đủ để kết luận.

| Ngày xếp hạng | Mã được chọn | ETF VN30 | Chênh với ETF |
|---|---|---|---|
| 14/12 | — | — | chờ, 4/5 phiên |
| 30/11 | −1,4% | −0,8% | −0,6 |
| 16/11 | +1,0% | +0,4% | +0,6 |
| 26/10 | −1,7% | −0,8% | −0,9 |
| 06/10 | +0,5% | +0,4% | +0,1 |
| 05/10 | +0,9% | +0,6% | +0,3 |

### Chi tiết một bản: 26/10, sau 20 phiên

| Hạng | Mã | Tỷ trọng | Lợi nhuận | So với trung bình rổ (−2,2%) |
|---|---|---|---|---|
| 1 | HPG | 17% | −4,2% | kém |
| 2 | MWG | 15% | −5,6% | kém |
| 3 | HDB | 13% | −1,0% | hơn |
| 4 | MSN | 12% | −6,1% | kém |
| 5 | CTG | 10% | +0,8% | hơn |
| 6 | TCB | 9% | −2,0% | hơn |
| 7 | VHM | 8% | −3,5% | kém |
| 8 | GAS | 6% | −5,0% | kém |
| 9 | VNM | 5% | +1,6% | hơn |
| 10 | MBB | 5% | −1,3% | hơn |

Có thể có thêm một đoạn "Bài học" 2–3 câu do AI viết. Mẫu: "Kế hoạch đặt nhiều vào thép và bán lẻ khi thị trường còn yếu. Ngân hàng giữ giá tốt hơn nhưng chỉ chiếm tỷ trọng nhỏ." Có bản không có đoạn này.

### Câu 2: giữ tiền mặt và mua theo đợt

Trung bình **−0,2 điểm %** so với mua hết ngay từ đầu, 1/4 bản hơn. 4 bản đã đo, 2 đợt tách biệt. Chưa đủ để kết luận. Điều cần thấy được: cách này đỡ lỗ khi thị trường giảm, và bớt lãi khi thị trường tăng.

| Ngày xếp hạng | Cổ phiếu lúc đầu | Theo kế hoạch | Mua hết ngay | Chênh |
|---|---|---|---|---|
| 16/11 | 65% | +0,9% | +1,4% | −0,5 |
| 26/10 | 40% | −1,3% | −3,1% | +1,8 |
| 06/10 | 50% | +1,0% | +1,9% | −0,9 |
| 05/10 | 50% | +1,3% | +2,4% | −1,1 |

### Câu 3: cắt lỗ

Sau 20 phiên: 2/4 lần giá thấp hơn lúc thủng, trung bình +0,5%. Sau 5 phiên: 4/5 lần thấp hơn, trung bình −1,1%. Chưa đủ để kết luận.

| Ngày thủng | Mã | Mức cắt lỗ | Đóng cửa | Sau 5 phiên | Sau 20 phiên | Kết quả |
|---|---|---|---|---|---|---|
| 11/12 | VIB | 17.600 | 17.450 | −0,7% | chờ, 6/20 phiên | chờ |
| 19/11 | VHM | 92.000 | 91.300 | +1,8% | +3,9% | bán hụt |
| 10/11 | HPG | 26.500 | 26.350 | −3,0% | −1,2% | cắt đúng |
| 20/10 | GAS | 68.000 | 67.400 | −2,4% | −3,6% | cắt đúng |
| 15/10 | ACB | 24.000 | 23.900 | −1,1% | +2,9% | bán hụt |

### Câu 4: lời khuyên cho mã đang giữ

31 lượt, sau 5 phiên. Chưa đủ để kết luận.

| Lời khuyên | Số lượt | Hơn ETF VN30 | Chênh trung bình |
|---|---|---|---|
| Mua thêm | 6 | 3 | +0,2 |
| Giữ | 14 | 8 | +0,4 |
| Bán bớt | 7 | 3 | −0,3 |
| Bán hết | 4 | 1 | −1,6 |

Lời khuyên mua là đúng khi mã hơn VN30, lời khuyên bán là đúng khi mã kém VN30. Người xem phải hiểu được điều này mà không cần đọc hướng dẫn dài.

### Câu 5: kết luận phân tích từng mã

30 lượt, sau 5 phiên. Chưa đủ để kết luận.

| Kết luận | Số lượt | Hơn ETF VN30 | Chênh trung bình |
|---|---|---|---|
| Buy | 2 | 1 | +0,5 |
| Overweight | 9 | 4 | −0,6 |
| Hold | 11 | 6 | +0,3 |
| Underweight | 8 | 3 | −0,9 |
| Sell | 0 | — | — |

Nếu AI đánh giá đúng, chênh lệch phải giảm dần từ Buy xuống Sell. Thiết kế nên giúp nhìn ra ngay thứ tự này đúng hay bị ngược.

## Các trạng thái phải có

- Dữ liệu mẫu ở trên: có số, mọi câu đều chưa đủ để kết luận. Đây là màn chính.
- Chưa có gì: mới có một bản xếp hạng, chưa lượt nào tới hạn. Cho biết khi nào có kết quả đầu tiên.
- Đã đủ bằng chứng: một câu "có ích", một câu "không có ích", ba câu còn lại chưa đủ. Tự đặt số liệu cho trạng thái này và ghi rõ là minh họa.
- Đang tính: có thể mất vài chục giây vì phải tải giá. Vẫn hiện kết quả lần trước kèm giờ.
- Thiếu giá của vài mã: vẫn hiện kết quả, ghi rõ thiếu mã nào.
- Không tính được: giữ kết quả lần trước kèm giờ, có nút thử lại.

Làm đủ giao diện tối và sáng, ở 1440px, 1024px và 390px. Ở 390px không được phải cuộn ngang cả trang.

## Khi giao lại

Kèm danh sách ngắn: các component đã dùng lại, phần nào mới thêm, và những chỗ bạn thấy yêu cầu chưa rõ cùng cách bạn đã chọn.
