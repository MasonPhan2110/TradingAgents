# Thiết kế lại giao diện, phần 3: Tài khoản

Ngày 23/12/2026. Trạng thái: người dùng đã duyệt ngày 23/12/2026. Người dùng đã chọn thước giá chỉ gồm mã đang giữ (phương án A).

## Mục đích

Xem tài khoản đang có gì, lãi hay lỗ bao nhiêu, mỗi mã còn cách cắt lỗ bao xa, và thử "nếu giá thay đổi thì sao" mà không nhầm với số thật.

Nguồn thiết kế: màn Tài khoản trong `docs/design/prototype-source.html`. Số trong đó và trong tài liệu này là minh họa.

**Lỗi hiện tại phải hết:**

- Trong phiên mà chưa đọc được tài khoản, kết quả của phiên trước vẫn ghi "Hôm nay".
- Bảng 11 cột, mỗi dòng một thanh trượt; trên điện thoại phải cuộn ngang.
- Trang tự đọc lại mỗi 2 phút, nên có thể lệch với màn Hôm nay.
- Thiếu giá một mã thì tổng vẫn hiện như đủ.

## Cách làm

| Việc | Cách chọn | Cách khác, vì sao không chọn |
|---|---|---|
| Mã trên thước giá | Chỉ mã đang giữ | Thêm mã kế hoạch chưa giữ như prototype: dài và trùng màn Hôm nay |
| Thước giá | Kiểu riêng: giá thật luôn ở giữa, đo khoảng cách theo % | Dùng thước của Hôm nay (neo ở cắt lỗ): không vẽ được mã thiếu cắt lỗ và không có chỗ cho giá giả định |
| Tính giả định | Giữ `/api/account/whatif` | Tính ở trang: hai nơi hai công thức lãi/lỗ |
| Làm mới | Đọc lại khi máy chủ báo có số mới (kênh của màn Hôm nay) | Hẹn giờ 2 phút như cũ: chậm và lệch màn khác |

## Màn hình, từ trên xuống

**1. Tiêu đề**

| Tình huống | Tiêu đề | Dòng phụ |
|---|---|---|
| Bình thường | Tổng tài sản 312.465.000, hôm nay +265.000 | Cổ phiếu chiếm 69,1% vốn. Kế hoạch lúc này 65%, tối đa 80%. |
| Số của phiên khác | Tổng tài sản 312.465.000, phiên 01/12 +265.000 | Số của 01/12. (thêm câu trên) |
| Chưa có kết quả ngày | Tổng tài sản 312.465.000 | như trên |
| Không biết tiền mặt | Cổ phiếu 216.065.000, chưa đọc được tiền mặt | Chưa tính được tổng tài sản và tỷ trọng. |
| Thiếu giá | Thiếu giá FPT, tổng chưa đầy đủ | Các tổng bên dưới chưa gồm 500 cp FPT. |
| Không giữ mã nào | Tổng tài sản 96.400.000, chưa giữ mã nào | (không có) |
| Chưa đọc được tài khoản lần nào | Chưa có số tài khoản | Đăng nhập TCBS để đọc. Kèm liên kết |

- Nhãn ngày dùng đúng `dayLabel` của phần 2: "Hôm nay", "Phiên 01/12" hoặc "Từ 27/11 tới 30/11".
- Đang có số cũ mà lần đọc mới lỗi: giữ số cũ, thêm dòng "Không đọc được tài khoản" kèm lý do và liên kết đăng nhập.
- Chưa có kế hoạch thì bỏ câu về kế hoạch.

**2. Hàng số chính:** kết quả ngày; lãi/lỗ chưa chốt (tiền và %); "Nếu bán hết" (đã trừ phí và thuế); tổng tài sản; cổ phiếu và % vốn; tiền mặt và % vốn. Số nào chưa gồm mã thiếu giá thì ghi "chưa gồm FPT".

**3. Khoảng cách tới các mức giá**

- Mỗi mã đang giữ một hàng: mã, số cổ phiếu; giá và % thay đổi; thước; cách cắt lỗ; lãi/lỗ; "Nếu đóng cửa ở cắt lỗ". Bấm mã thì mở Chi tiết, nút về quay lại Tài khoản.
- Thước từ −13% tới +11% quanh giá thật, cùng tỷ lệ cho mọi mã. Có phần dưới cắt lỗ, vùng mua, giá vốn, và đoạn từ giá tham chiếu tới giá. Mức nằm ngoài thì đứng ở mép kèm mũi tên.
- Giá ở hoặc dưới cắt lỗ: hàng được làm nổi và ghi "Dưới 1,5%". Không có cắt lỗ thì ghi "Chưa có mức cắt lỗ". Không có giá thì ghi "Không có giá", không vẽ thước.
- Sắp xếp: "Gần cắt lỗ trước" (mặc định), "Gần vùng mua trước", "Tỷ trọng lớn trước". Mã thiếu số liệu của cách sắp xếp đang chọn nằm cuối.
- Dưới cùng: "Nếu mọi mã đóng cửa ở mức cắt lỗ: −13.230.000, chưa trừ phí và thuế." Có mã thiếu mức cắt lỗ thì ghi rõ: "… (7/8 mã; HPG chưa có mức cắt lỗ)".

**4. Chi tiết từng mã đang giữ:** 8 cột: Mã, Số lượng (dòng dưới: bán được, đang về), Giá vốn, Giá (dòng dưới: tham chiếu), Hôm nay, Lãi/lỗ, Giá trị, Tỷ trọng; có dòng tổng. Cột "Hôm nay" cũng theo nhãn ngày. Thiếu giá một mã thì mọi tỷ trọng hiện "—", vì chia cho tổng chưa đủ sẽ sai. Điện thoại đổi thành danh sách, không cuộn ngang. Dưới bảng giữ ghi chú về lãi vay margin và mã đã bán hết trong ngày.

## Giả định giá

- Nút "Giả định giá" ở đầu màn. Bấm thì hiện một thanh trượt cho cả danh mục và một thanh cho mỗi mã, từ −10% tới +10%, bước 0,5%. Kéo thanh của cả danh mục thì mọi mã theo cùng mức; kéo riêng một mã sau đó thì mã ấy theo mức riêng và thanh chung ghi "khác nhau".
- Băng báo luôn hiện ở đầu màn: "Đang giả định giá. Các số bên dưới không phải số thật.", kèm nút "Về số thật". Mọi số bị ảnh hưởng ghi thêm số thật bên cạnh.
- Tiêu đề đổi thành, ví dụ, "Nếu cả danh mục giảm 5%: lỗ chưa chốt 6.688.250", dòng phụ nêu mã nào xuống dưới cắt lỗ. Kết quả ngày hiện "—".
- Thước giữ giá thật ở giữa và thêm một vòng nét đứt ở giá giả định. "Nếu đóng cửa ở cắt lỗ" không đổi.
- Có số mới trong lúc giả định: tính lại từ giá mới, giữ nguyên các thanh. Rời màn thì hết giả định.
- Lần tính lỗi: giữ số đang hiện cùng băng báo, và ghi lỗi. Không bao giờ hiện số giả định mà thiếu băng báo.
- Thiếu giá một mã thì nút bị khóa và ghi lý do.

## Máy chủ

- `pnl.table` thêm `at_stop` (tổng, chỉ gồm mã có đủ cắt lỗ và giá vốn). Tên mã thiếu lấy từ `rows`.
- Không đổi công thức lãi/lỗ, cách chọn cắt lỗ (`scan.stop_of`) và nguồn số. Màn chỉ đọc: không ghi file, không gọi TCBS.
- Mọi số trên màn này lấy từ cùng một bản ghi. Vì vậy khi chưa đọc được tài khoản hôm nay, giá ở đây là của phiên cũ và ghi rõ ngày, dù màn Hôm nay có giá mới hơn.

## Phạm vi

**Làm:** màn `#/account`, trường `at_stop`, `HUONG_DAN.md` 3m, `HANDOFF.md`, code graph.

**Không làm:** lịch sử tài sản theo ngày, tách tiểu khoản, dư nợ margin (TCBS không trả), nút đặt lệnh, thư viện mới.

## Kiểm tra

- Test cho từng dòng của bảng tiêu đề, từng cách sắp xếp, thước có mức nằm ngoài, thiếu giá, thiếu cắt lỗ, thiếu tiền mặt, không giữ mã nào.
- Giả định: băng báo còn nguyên khi lỗi, trả lời cũ tới muộn không đè số mới, về số thật.
- Nhãn ngày của màn này và Hôm nay giống nhau trên cùng dữ liệu.
- Test, tài liệu và ảnh dùng số giả, không dùng số của tài khoản thật (kho công khai).
- Chạy thật, chỉ đọc, trên bản sao nhật ký: 1440, 1024, 390, 360px, sáng và tối, không tràn ngang, không lỗi console; nhật ký thật không đổi.
