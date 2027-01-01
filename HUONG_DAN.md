# Hướng dẫn sử dụng TradingAgents cho thị trường Việt Nam

Tài liệu này liệt kê mọi lệnh cho thị trường Việt Nam: tra cứu, sàng lọc và xếp hạng VN30, kế hoạch giải ngân, lịch chạy hằng ngày, quét trong phiên, tài khoản giả lập, lớp rủi ro và lưu trữ dữ liệu. Công cụ chỉ đọc tài khoản và đề xuất lệnh, **không tự đặt lệnh**: bạn tự đặt lệnh trên TCInvest. Mọi lệnh chạy trong thư mục dự án sau khi kích hoạt môi trường ảo.

```bash
cd /Users/nhatminhphan/Desktop/Code/TradingAgents
source .venv/bin/activate
```

Nếu chưa có môi trường ảo:

```bash
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -e ".[dev]"
uv pip install --python .venv/bin/python --extra-index-url https://vnstocks.com/api/packages vnstock vnstock_quant
```

`vnstock_quant` (tuỳ chọn) tính chỉ báo kỹ thuật và chỉ số tài chính cho mã Việt Nam trên dữ liệu đã tải. Cấp Community tính 10 chỉ báo (SMA, EMA, RSI, MACD, Bollinger, ATR...) và 10 chỉ số (P/E, P/B, EPS, BVPS, ROE, ROA, biên gộp, biên ròng, thanh toán hiện thời, nợ/vốn chủ), chung 30 lượt/ngày. Chỉ báo hay chỉ số ngoài cấp, hết lượt, hoặc chưa cài thì tự tính như cũ (stockstats, công thức nội bộ). Lệnh `screen`/`screen-backtest` không dùng nó để khỏi tiêu hết lượt.

---

## Bật và tắt dịch vụ nền

```bash
tradingagents up              # bật DocGraph; chờ tối đa 90 giây tới khi sẵn sàng
tradingagents up --telegram   # bật cả bot Telegram
tradingagents status          # DocGraph, bot, hạn đăng nhập TCBS, ổ đĩa trống
tradingagents down            # tắt những gì `up` đã bật
```

Lần đầu, thêm vào `.env` đường dẫn tới thư mục mã nguồn DocGraph: `TRADINGAGENTS_DOCGRAPH_DIR=...` (`up` tìm môi trường Poetry đã cài DocGraph của thư mục đó và chạy `docgraph serve`).

- Hai dịch vụ này chạy độc lập với terminal, nên đóng terminal không làm chúng tắt. Khởi động lại máy thì chạy lại `up`.
- Log và pid nằm ở `~/.tradingagents/run/`.
- DocGraph không nạp sẵn mô hình xếp hạng lại (reranker) để đỡ tốn RAM, nên lần tìm kiếm đầu tiên cần tới nó sẽ chậm hơn. Muốn nạp sẵn thì đặt `DOCGRAPH_RERANK_PREWARM=true` trong shell trước khi chạy `up` (đặt trong `.env` của dự án này không có tác dụng).
- DocGraph do nơi khác bật vẫn được nhận ra và dùng tiếp, nhưng `down` không tắt nó.
- `up` không chạy `morning`, `evening` hay `collect`: các lệnh này vẫn do bạn chạy.

## Một ngày giao dịch

| Lúc | Lệnh | Để làm gì |
|---|---|---|
| Trước 9:00 | `tradingagents login tcbs` | Lấy token mới (sống 24 giờ) để không hết hạn giữa phiên |
| Trước 9:00 | `tradingagents morning VN30 --portfolio tcbs` | Thế giới, nhận định, tin qua đêm, chiến lược mã đang giữ, lệnh cần đặt; đặt lệnh cho tài khoản ảo |
| Trong phiên | `tradingagents scan VN30 --portfolio tcbs` | So giá trực tiếp với các mức của kế hoạch, báo biến động, tự lưu lệnh khớp thật |
| Sau 15:00, trước nửa đêm | `tradingagents evening VN30 --portfolio tcbs` | Chấm lại theo giá đóng cửa, khớp tài khoản ảo, cho biết có nên xếp hạng lại không |
| Sau 15:00, cùng ngày | `tradingagents collect VN30 --portfolio tcbs` | Lưu nến 1 phút, từng lệnh khớp, cung cầu, khối ngoại, room và giao dịch thỏa thuận; trừ nến và một tháng tỷ lệ cung cầu, TCBS chỉ có dữ liệu trong ngày |
| Khi `evening` hoặc `scan` báo cần, hoặc 1–2 tuần một lần | `tradingagents rank VN30 --portfolio tcbs` | Lập lại kế hoạch (tốn chi phí model nhất) |
| Bất cứ lúc nào | `tradingagents paper status`, `tradingagents db summary` | Xem tài khoản ảo so với tài khoản thật và VN30 |

Nguyên tắc: `rank` lập kế hoạch cho vài tuần; các lần chạy hằng ngày chỉ để thực hiện và đo kết quả. Lãi/lỗ của một ngày không phải lý do để đổi kế hoạch.

---

## 1. Cấu hình một lần

Có ba cách đặt cài đặt (API key, model, ...):

- Trang **Cài đặt** của giao diện web (`#/settings`, mục 3m): giá trị được lưu mã hóa.
- Lệnh `tradingagents settings set TÊN`: cũng lưu mã hóa, hỏi giá trị với ô nhập ẩn.
- Ghi trong file `.env`: chữ thường, không mã hóa.

Nếu một cài đặt có ở cả hai nơi thì `.env` thắng giá trị trong kho mã hóa (biến môi trường thật thắng cả hai). Đang dùng `.env` mà muốn chuyển sang kho thì chạy `tradingagents settings migrate`, xem [mục 3n](#3n-kho-cài-đặt-mã-hóa) và [Chuyển từ .env vào kho](#chuyển-từ-env-vào-kho).

### File `.env`

Nằm ở gốc dự án, không bị commit. Các dòng quan trọng:

| Biến | Để làm gì | Lấy ở đâu |
|---|---|---|
| `ANTHROPIC_API_KEY` | Chạy Claude qua API key | console.anthropic.com, tài khoản Console có nạp tiền |
| `TRADINGAGENTS_LLM_PROVIDER` | `anthropic`, `claude` (đăng nhập), `chatgpt`, `openai`, `google`, ... | |
| `TRADINGAGENTS_DEEP_THINK_LLM` / `TRADINGAGENTS_QUICK_THINK_LLM` | Model cho tầng sâu (manager) và tầng nhanh (analyst) | ví dụ `claude-opus-5-5` và `claude-sonnet-5-5` |
| `TRADINGAGENTS_ANTHROPIC_EFFORT` | `low`, `medium`, `high` | |
| `TCBS_API_KEY` | Key TCBS để `login tcbs` chỉ hỏi OTP | Tạo trên TCInvest |
| `VNSTOCK_API_KEY` | Báo cáo tài chính Việt Nam | vnstocks.com, tài khoản Community miễn phí, key ở `/account#api-key` |
| `FRED_API_KEY` | Vĩ mô Mỹ và toàn cầu | fred.stlouisfed.org, miễn phí |
| `SEC_EDGAR_USER_AGENT` | Email liên hệ khi đọc báo cáo công ty Mỹ | tự điền |
| `TRADINGAGENTS_OUTPUT_LANGUAGE` | `Vietnamese` để báo cáo tiếng Việt | |
| `TRADINGAGENTS_MAX_DEBATE_ROUNDS` / `TRADINGAGENTS_MAX_RISK_ROUNDS` | Số vòng tranh luận, 1 là rẻ nhất | |

Đặt đủ các biến `TRADINGAGENTS_*` ở trên thì mọi lệnh chạy không hỏi gì.

### Đăng nhập

```bash
tradingagents login tcbs        # API key từ .env, hỏi Smart OTP từ app TCInvest; JWT sống ~24 giờ
tradingagents login claude      # đăng nhập Anthropic qua Anthropic CLI (brew install anthropics/tap/ant); tính phí tổ chức Console
tradingagents login chatgpt     # dùng gói ChatGPT Plus/Pro qua trình duyệt
tradingagents logout tcbs|claude|chatgpt
```

Token TCBS sống 24 giờ tính từ lúc đăng nhập, và mỗi lần đăng nhập cần OTP. Nếu hôm qua đăng nhập lúc 14:00 thì hôm nay token hết hạn lúc 14:00, giữa phiên, nên hãy đăng nhập lại trước giờ mở cửa. Khi lệnh báo "Not signed in to TCBS" thì đăng nhập lại.

**Chỉ cần đăng nhập 1 lần:** `tradingagents login tcbs` hoặc `vnstock auth tcbs` đều được — token tự đồng bộ giữa hai bên. Không cần đăng nhập riêng cho vnstock nữa.

---

## 2. Tra cứu nhanh

### Danh sách mã theo rổ

```bash
tradingagents tickers                 # VN30, bảng giá trong phiên
tradingagents tickers HOSE            # HOSE, VN30, HNX, HNX30, UPCOM, VN100, VN50, MIDCAP, ...
tradingagents tickers VN30 --plain    # mỗi dòng một mã dạng FPT.VN, để đưa vào script
```

Cần đăng nhập TCBS.

### Danh mục thật từ TCBS

```bash
tradingagents portfolio                   # cổ phiếu, giá vốn, giá trị, lãi lỗ, tiền mặt, tài khoản phái sinh
tradingagents portfolio --ticker TCB.VN   # thêm dòng: mã này có đang cầm không
```

---

## 3. Sàng lọc VN30 trước khi phân tích sâu

Không tốn token. Mỗi mã nhận hai điểm là thứ hạng phần trăm trong rổ: **ngắn hạn** (động lượng 20 và 60 ngày, vị trí so với MA50 và MA200, dải RSI, khối lượng, khối ngoại trong phiên) và **dài hạn** (P/E, P/B, ROE, tăng trưởng lợi nhuận và doanh thu). Mã thiếu dữ liệu không được xếp hạng.

```bash
tradingagents screen VN30 --top 10                 # bảng gộp, cache theo ngày
tradingagents screen VN30 --horizon short          # xếp theo động lượng
tradingagents screen VN30 --horizon long           # xếp theo định giá và tăng trưởng
tradingagents screen VN30 --as-of 2026-06-30       # chấm như ngày đó có thể thấy
tradingagents screen VN30 --refresh                # đọc lại, bỏ cache hôm nay
tradingagents screen VN30 --deep 3 --portfolio tcbs    # rồi phân tích sâu 3 mã đầu, lưu HTML và PDF
```

Lưu ý: backtest 34 ngày từ 1/2025 cho thấy trọng số hiện tại chưa có sức dự báo rõ. Dùng `screen` như danh sách rút gọn, không dùng như tín hiệu mua.

### Kiểm chứng tầng sàng lọc

```bash
tradingagents screen-backtest VN30 --start 2025-01-01 --every 20 --top 5 --csv picks.csv
```

Xếp hạng tại mỗi ngày trong lưới, đo lợi nhuận 20 và 60 phiên sau của top và bottom so với ETF VN30 và trung bình rổ. Dữ liệu tải một lần và cache theo ngày. Khung dài hạn chỉ chấm được khoảng một năm trở lại do vnstock Community chỉ cho 8 quý.

---

## 3b. Xếp hạng top 10 VN30 bằng hội đồng agent

Khác `screen` (chỉ chấm điểm bằng số), `rank` cho các mã cạnh tranh nhau qua các tầng:

1. **Sàng lọc** bằng số liệu (như `screen`).
2. **Bối cảnh**: analyst vĩ mô và analyst ngành viết một lần cho cả rổ.
2b. **Mức giải ngân** (tắt bằng `--no-stance`): Market Strategist đọc xu hướng VN-Index và VN30 (lợi nhuận 20/60 phiên, MA50, MA200, khoảng cách tới đỉnh 1 năm, RSI, biến động) độ rộng của rổ (bao nhiêu mã trên MA50/MA200, tăng trong 20 phiên, khối ngoại mua/bán ròng), thị trường thế giới, nhận định của Vietstock trong 3 ngày và báo cáo chiến lược của công ty chứng khoán trong 30 ngày. Agent này quyết định: bao nhiêu % vốn vào cổ phiếu **ngay**, phần còn lại giữ tiền mặt và giải ngân theo **từng đợt** với điều kiện cụ thể (ví dụ "VN-Index đóng cửa trên 1.800"), và tín hiệu để **giảm tỷ trọng**.
3. **Thẻ mã** cho cả 30 mã, và cho mã đang giữ nằm ngoài rổ: luận điểm, điểm mạnh, rủi ro, chất xúc tác, và nhãn Ứng viên / Theo dõi / Loại. Mỗi thẻ đọc giá và MA50/MA200 bằng VND, các lần nhận định trước của mã đó, và khuyến nghị của công ty chứng khoán nếu có.
4. **Phân tích sâu** (tuỳ chọn `--deep N`): analyst và tranh luận Bull/Bear tới Research Manager cho N mã đầu danh sách rút gọn.
5. **Hội đồng**: người ủng hộ tăng trưởng, người ủng hộ giá trị, người phản biện danh mục (giới hạn ngành, rủi ro trùng nhau, mã đang cầm), và trọng tài ở ranh giới hạng 10. Mã đang giữ không lọt danh sách rút gọn vẫn được đưa vào kèm thẻ, để quyết định giữ hay bán dựa trên số liệu của chính nó.
6. **CIO** chốt top 10 với tỷ trọng, vùng mua, cắt lỗ; thêm 5 mã dự bị, các mã bị loại, tỷ trọng theo ngành và thay đổi so với lần trước. Danh mục được chọn theo mức giải ngân (thận trọng thì ưu tiên mã ít biến động).

Bảng kết quả của CIO:
- **Hành động**: mua mới / mua thêm / giữ, không mua thêm / bán bớt về mức này. "Giữ" và "bán bớt" không bao giờ tạo lệnh mua.
- **Khi nào**: ngay, hoặc chờ đợt nào.
- **Tỷ trọng**: tỷ lệ trong phần tiền đã giải ngân.
- **Vốn ngay** và **Đủ kế hoạch**: % tổng vốn lúc này và khi mọi đợt đã đạt. Phần giải ngân ngay chỉ chia cho các mã mua ngay; mỗi đợt chia cho các mã chờ đợt đó.

Các thẻ mã, phần hội đồng/CIO và nhận định Market Strategist có thêm **Dòng tiền**: tỷ lệ mua chủ động của phiên gần nhất cùng trung bình 5/20 phiên, dòng tổ chức lớn, khối ngoại ròng và room. Đây là số liệu hỗ trợ, chưa chứng minh dự báo được giá; dòng tiền không tự đổi điểm, tỷ trọng hay kế hoạch. Nếu kho thiếu, báo cáo ghi một dòng thiếu số liệu và vẫn chạy tiếp.

```bash
tradingagents rank VN30 --portfolio tcbs                 # top 10, danh sách rút gọn 15 mã
tradingagents rank VN30 --deep 5 --portfolio tcbs        # thêm phân tích sâu cho 5 mã đầu
tradingagents rank VN30 --top 8 --max-sector 30          # top 8, mỗi ngành tối đa 30%
tradingagents rank VN30 --as-of 2026-06-30 --no-context  # xếp hạng như ngày đó có thể làm
tradingagents rank VN30 --open                           # chạy xong mở luôn báo cáo HTML, không hỏi
tradingagents rank VN30 --no-stance                      # bỏ tầng giải ngân: danh mục chiếm 100% vốn
```

Chi phí: không có `--deep` khoảng 2–3 lượt phân tích một mã (tầng giải ngân thêm 1 lần gọi model deep); mỗi mã `--deep` thêm khoảng 60% một lượt.

Trên giao diện web (mục 3m) cũng chạy được `rank`: màn Tác vụ và hệ thống, mục Chạy lệnh, dòng "Xếp hạng lại". Trang dùng các tùy chọn mặc định trên rổ của giao diện (`POST /api/run/rank`); cần tùy chọn khác thì chạy lệnh trong terminal như trên.

Báo cáo mở đầu bằng quyết định của CIO (top 10), rồi tới tranh luận của hội đồng, thẻ từng mã và bối cảnh thị trường. Bản HTML để xem ở `~/.tradingagents/logs/reports/VN30_<thời gian>/complete_report.html` (lệnh in ra đường dẫn khi chạy xong); bản `.md` ở `~/.tradingagents/final_reports/VN30_<ngày>_<giờ>.md` cho DocGraph index; bản JSON ở `~/.tradingagents/logs/rankings/`. Sau khoảng 20 phiên, lần chạy `rank` kế tiếp tự chấm lần xếp hạng cũ (lợi nhuận top 10 so với cả rổ và ETF VN30, và lợi nhuận trên tổng vốn khi tính phần tiền mặt), rút bài học (kể cả việc giữ tiền mặt là đúng hay sai), và đưa vào hội đồng lẫn Market Strategist. Khi chấm, tiền mặt được tính lợi nhuận 0 và các đợt giải ngân sau không được mô phỏng lại.

### Trí nhớ: memory log và DocGraph

- **Thẻ mã** đọc 2 lần nhận định gần nhất của mã đó, lấy từ `final_reports`. Mỗi lần nhận định đã có kết quả thì kèm lợi nhuận và bài học từ memory log.
- **Chiến lược mã đang giữ trong `morning`** đọc các đoạn trích từ những lần phân tích trước của mã đó. `evening` và `scan --review` không đọc phần này.
- **Hội đồng và CIO** đọc thêm các đoạn trích từ những lần phân tích đầy đủ trước của mỗi mã trong danh sách rút gọn (luận điểm, rủi ro, giá mục tiêu, cắt lỗ). Các đoạn này lấy từ DocGraph bằng tìm kiếm theo ngữ nghĩa. Mã chạy `--deep` tự đọc phần này trong lần phân tích của nó.
- **Market Strategist** đọc các đoạn trích từ các báo cáo `VN30_*.md` trước (nhận định thị trường, mức giải ngân, lý do) để xem lần trước đúng hay sai.

Phần đọc từ DocGraph cần `TRADINGAGENTS_DOCGRAPH_URL` và server DocGraph đang chạy. Server tắt thì các phần này được bỏ qua, lần chạy vẫn tiếp tục.

### Theo dõi các đợt giải ngân

Mỗi đợt giải ngân và điều kiện giảm tỷ trọng có điều kiện máy kiểm tra được:
- theo chỉ số, ví dụ `VNINDEX >= 1,800.00, 2 closes in a row`, đối chiếu với giá đóng cửa từ sau ngày xếp hạng;
- theo độ rộng hoặc khối ngoại, ví dụ `listings above MA50 >= 50%, 2 evenings in a row`, đối chiếu với số liệu `evening` đã ghi.

Đợt không có điều kiện nào kiểm tra được thì hiện "tự kiểm tra". Phiên chưa đóng cửa không được tính.

```bash
tradingagents rank-watch VN30                    # đợt nào đã đạt, cách bao nhiêu %, mức giải ngân hôm nay
tradingagents rank-watch VN30 --portfolio tcbs   # thêm so với tài khoản thật và in lệnh cần đặt
tradingagents rank-watch VN30 --as-of 2026-11-05 # như ngày đó
```

Lệnh không gọi model. `morning` và `evening` đã gồm phần này.

---

## 3c. Trước phiên: `morning`

Chạy trước 9:00. Chạy trong phiên vẫn được, nhưng lệnh sẽ cảnh báo: giá là giá đang khớp, điều kiện các đợt chỉ tính phiên đã đóng cửa, và tài khoản ảo giữ lệnh đã đặt trước đó. Bản ghi đầu tiên trong ngày là mốc để `evening` đo lệnh đã thực hiện, nên hãy chạy lần đầu trước khi đặt lệnh.

```bash
tradingagents morning VN30 --portfolio tcbs            # đầy đủ
tradingagents morning VN30 --portfolio tcbs --deep 1   # phân tích đầy đủ tối đa 1 mã cần thiết
tradingagents morning VN30 --portfolio tcbs --no-news --no-holdings   # không gọi model
```

Lệnh in:
- **Thị trường thế giới** ở phiên đã đóng cửa gần nhất: S&P 500, Nasdaq, Nikkei, Hang Seng, dầu Brent, vàng, chỉ số USD, lợi suất Mỹ 10 năm, USD/VND, Bitcoin. Báo cáo ghi thay đổi so với phiên trước, 5 phiên và 20 phiên; Bitcoin giao dịch mọi ngày nên mỗi "phiên" của nó là một ngày. Các số này chỉ là bối cảnh cho cổ phiếu, hệ thống không giao dịch ngoại hối hay crypto.
- **Nhận định thị trường** từ phiên trước (Vietstock).
- **Báo cáo phân tích mới nạp** về mã đang giữ hoặc trong kế hoạch.
- **Tín hiệu cần xếp hạng lại**, nếu tối qua có.
- **Kế hoạch** và **lệnh cần đặt** trên tài khoản thật, kèm cột "Rủi ro".
- **Lệnh của tài khoản ảo** cho phiên hôm nay.
- **Tin cần đọc** của mã đang giữ và mã trong kế hoạch: một lần gọi model nhẹ, lọc tin về kết quả kinh doanh, cổ tức, phát hành thêm, pháp lý, nhân sự. `--no-news` để bỏ.
- **Chiến lược từng mã đang giữ**: một lần gọi model nhẹ, `--no-holdings` để bỏ. Gồm giá vốn, lãi/lỗ, % vốn, hành động (giữ / mua thêm / bán bớt / bán hết), mức cắt lỗ, chốt lời, vùng mua thêm, lý do và điều kiện đổi quan điểm. Kế hoạch của `rank` là mốc; chỉ đi ngược khi có thông tin mới hơn kế hoạch. Model cũng đọc các đoạn trích từ những lần phân tích trước của mã đó qua DocGraph (chỉ tài liệu có ngày trước hôm chạy), để so luận điểm và các mức giá cũ với số liệu hôm nay. Server DocGraph tắt thì phần này được bỏ qua.
- **Dòng tiền trong rà soát mã đang giữ**: mỗi mã có tỷ lệ mua chủ động và dòng ròng theo nhóm, khối ngoại và room từ các phiên đã đóng. Chạy `collect` **trước `evening`** sẽ có số liệu cuối ngày đầy đủ hơn; thiếu dữ liệu chỉ hiện một dòng nhắc, không dừng rà soát.
- **Lịch sử vị thế** theo nhật ký buổi tối: giữ từ ngày nào, giá khi đó và hiện nay, thấp/cao nhất, lãi/lỗ.
- **Phân tích sâu**: mã chiếm từ 30% vốn, có tin mức "CAO", hoặc giá đã chạm mức cắt lỗ được gợi ý phân tích đầy đủ. `--deep N` chạy luôn cho tối đa N mã, mỗi mã tốn một lượt đầy đủ. Mã đã phân tích trong ngày thì hiện kết quả của bản đó.

---

## 3d. Trong phiên: `scan`

```bash
tradingagents scan VN30 --portfolio tcbs             # quét một lần, không gọi model
tradingagents scan VN30 --portfolio tcbs --every 5   # quét lại mỗi 5 phút tới 15:00 (Ctrl-C để dừng)
tradingagents scan VN30 --portfolio tcbs --review    # thêm đọc tin và phân tích lại mã đang giữ (gọi model nhẹ)
```

Lệnh đọc giá trực tiếp từ TCBS, so với mức cắt lỗ, chốt lời của phân tích gần nhất và vùng mua của kế hoạch, rồi báo theo 3 mức (**cần xử lý / theo dõi / thông tin**), đánh dấu **MỚI** những gì chưa báo trong ngày:
- **Mã đang giữ:** cần bán theo kế hoạch (gồm cả mã có tỷ trọng vượt mục tiêu từ 0,5 điểm % trở lên, dù kế hoạch ghi giữ hay mua thêm), dưới hoặc sát mức cắt lỗ, tới mức chốt lời, sát giá sàn hoặc trần, biến động từ 3%.
- **Mã cần mua:** giá trong vùng mua, hoặc đã dưới mức cắt lỗ.
- **Chỉ số:** đang vượt điều kiện một đợt hoặc ngưỡng giảm tỷ trọng, VN-Index giảm từ 1,5%.
- **Có thể cần xếp hạng lại:** chỉ số vượt ngưỡng giảm tỷ trọng, VN-Index giảm từ 3%, từ 3 mã đang giữ dưới mức cắt lỗ, hoặc giảm trên diện rộng.

Mức cắt lỗ lấy theo **lần xem lại mới nhất** (trong cùng một ngày, bản của `evening` đè bản của `morning`); chưa xem lại lần nào thì lấy mức của kế hoạch. Màn Hôm nay và Chi tiết một mã dùng đúng quy tắc này.

**Kế hoạch không tự đổi trong phiên.** Mức cắt lỗ và điều kiện các đợt tính theo giá đóng cửa, nên trong phiên chúng chỉ là cảnh báo. Từ 14:15, cảnh báo cắt lỗ chuyển thành "cần xử lý" để kịp quyết định trước ATC. Với `--portfolio tcbs`, mỗi lần quét cũng tự lưu lệnh khớp thật. Có cảnh báo mới ở mức "cần xử lý" thì terminal kêu một tiếng.

Giá trong phiên lấy từ trạng thái websocket còn mới trong `market.db`; nếu thiếu, cũ quá 60 giây hoặc ngoài phiên thì dùng REST. Quét không gọi model và không đổi kế hoạch. Ba cảnh báo dòng tiền là các ước lượng ban đầu, chưa hiệu chỉnh bằng dữ liệu lịch sử: **bán chủ động áp đảo gần cắt lỗ** khi giá không quá 3% trên cắt lỗ, bán chiếm ít nhất 65% trong 30 phút giao dịch và giá trị khớp ít nhất 2 tỷ; **bên mua cạn gần sàn** khi giá trong 2% trên sàn, khối lượng ở ba giá mua tốt nhất không quá 20% ba giá bán tốt nhất và bên bán trị giá ít nhất 1 tỷ; **khối ngoại bán ròng** khi bán trừ mua đạt ít nhất 15% khối lượng khớp và 10 tỷ đồng từ đầu phiên. Hai cảnh báo đầu hiện ở mức theo dõi trong "Cần xem bây giờ"; khối ngoại chỉ ở danh sách cảnh báo. Dòng "Thiếu số liệu: …" nghĩa là lần quét chưa đủ lực bán 30 phút hoặc sổ lệnh của các mã được nêu; đó không phải cảnh báo và không dừng các cảnh báo khác.

---

## 3e. Sau phiên: `evening`

Chạy sau 15:00 và trước nửa đêm, vì sau đó TCBS tạm không trả số dư. Chạy trước 15:00 thì lệnh cảnh báo số liệu là tạm thời và chưa khớp tài khoản ảo; chạy lại sau 15:00 là được.

```bash
tradingagents evening VN30 --portfolio tcbs                  # đầy đủ
tradingagents evening VN30 --portfolio tcbs --no-holdings    # không gọi model
```

Lệnh này:
- chấm lại rổ theo giá đóng cửa (khoảng 1,5–2 phút, dòng trạng thái hiện tiến độ) và ghi **độ rộng thị trường**;
- kiểm tra kế hoạch theo giá đóng cửa;
- so tài khoản với kế hoạch: mức lệch, và lệnh trong bản `morning` đầu tiên đã thực hiện được bao nhiêu;
- khớp lệnh của **tài khoản ảo** theo nến phút của ngày;
- lưu thêm **lệnh khớp thật** nếu TCBS vẫn còn dữ liệu;
- phân tích lại từng mã đang giữ theo giá đóng cửa (`--no-holdings` để bỏ), kèm lịch sử vị thế và gợi ý phân tích sâu (`--deep N`);
- in lợi nhuận tài khoản từ ngày bắt đầu kế hoạch so với VN30 (chưa tách tiền nạp/rút);
- cho biết có **nên xếp hạng lại** không: ngưỡng giảm tỷ trọng đã chạm, từ 3 mã dưới mức cắt lỗ, độ rộng đổi chiều qua mốc 50% số mã trên MA50, hoặc kế hoạch đã quá 15 phiên.

**Báo cáo của `morning` và `evening`:**
- Trang **HTML** ở `~/.tradingagents/logs/reports/DAILY-VN30-<morning|evening>_<thời gian>/complete_report.html`. Lệnh in đường dẫn và hỏi có mở trình duyệt không; `--open` mở luôn, `--no-open` không hỏi.
- File **markdown** ở `~/.tradingagents/final_reports/DAILY-VN30-<morning|evening>_<ngày>_<giờ>.md` để DocGraph index. Tiền tố `DAILY-` giữ chúng tách khỏi các phân tích mã và các lần xếp hạng `VN30_*.md`.
- **Nhật ký** mỗi ngày ở `~/.tradingagents/logs/journal/VN30/<ngày>.json`, gồm `morning`, `evening`, `scans`, `executions`.
- **Dòng tiền buổi tối** nằm trong mục "I. Phiên hôm nay" của báo cáo, gồm các mã mua/bán chủ động mạnh nhất và khối ngoại; nguồn (`collect` hoặc websocket) và số mã có dữ liệu cũng được ghi trong nhật ký.

---

## 3f. Lớp rủi ro

**Lớp rủi ro** (`tradingagents/guard.py`) xét **mọi lệnh** trước khi đặt, cả lệnh trên tài khoản thật (`morning`, `evening`, `rank-watch --portfolio`, cột "Rủi ro") lẫn lệnh của tài khoản giả lập. Lớp này là code thuần, không dùng model. Mỗi lệnh có một trong ba kết quả: **qua**, **giảm** (còn bao nhiêu cổ), hoặc **chặn**, kèm lý do:

| Luật | Mặc định |
|---|---|
| Nút dừng khẩn cấp: có file `~/.tradingagents/logs/KILL` thì chặn mọi lệnh | tắt |
| Không dùng margin: lệnh mua bị cắt cho vừa tiền mặt sau khi trừ tiền bán (lệnh bán được xét trước) | bật |
| Một mã sau lệnh tối đa | 30% vốn |
| Một ngành sau lệnh tối đa | 45% vốn |
| Một lệnh tối đa | 20% vốn |
| Giá lệnh trong biên độ của sàn / lệch giá khớp gần nhất tối đa | ±7% / 3% |
| Lỗ trong ngày / trong 5 buổi vượt mức thì dừng mua (vẫn cho bán) | 3% / 7% |
| Chỉ bán cổ phiếu đã về tài khoản (T+2) | bật |
| Số lệnh mỗi ngày tối đa; một mã một chiều mỗi ngày | 12 |

Đổi giới hạn trong cấu hình bằng `risk_limits`, ví dụ `{"max_position_pct": 25, "daily_loss_pct": 2}`.

Bảng lệnh của `morning`, `evening`, `rank-watch --portfolio` có cột "Rủi ro" với kết quả cho từng lệnh. Công cụ không tự đặt lệnh, nên trên tài khoản thật cột này là khuyến nghị.

---

## 3g. Tài khoản giả lập

Tài khoản ảo thực hiện đúng kế hoạch theo giá thật, không đụng tới tiền thật. Mục đích là đo xem chiến lược có thực sự sinh lời sau phí, trước khi nghĩ tới tự động đặt lệnh. Dữ liệu chỉ nằm trên máy, ở `~/.tradingagents/logs/paper/VN30.json`.

```bash
tradingagents paper start --capital 10000000   # mở tài khoản ảo (--replace để làm lại từ đầu)
tradingagents paper status                     # giá trị, lợi nhuận so với VN30, sụt giảm lớn nhất, vị thế, phí
```

Sau khi mở, không cần làm gì thêm ngoài chạy `morning` và `evening`:
- **`morning`** đặt lệnh của kế hoạch qua lớp rủi ro, mỗi ngày một lần. Chạy lại trong phiên thì giữ lệnh đã đặt. Nếu lần đầu chạy trong phiên thì lệnh chỉ khớp từ phút đặt.
- **`evening`** khớp lệnh theo **nến 1 phút** của ngày, lần lượt từ phiên ATO 09:15 tới phiên ATC 14:45:
  - lô chẵn mua khớp ở phút đầu tiên giá chạm giới hạn, giá khớp là min(giá mở của phút đó, giá giới hạn); bán khớp từ giá mở ATO;
  - mỗi phút khớp tối đa **10% khối lượng** của phút đó (`paper_participation`), nên lệnh lớn có thể khớp dần hoặc chỉ **khớp một phần**;
  - **lô lẻ** (phần dưới 100 cổ) khớp riêng, không tham gia ATO/ATC, chỉ khớp khi bảng chính đã vượt giá giới hạn ít nhất `paper_odd_ticks` bước giá (mặc định 1), và luôn khớp đúng giá giới hạn;
  - không có nến phút thì dùng nến ngày theo cùng quy tắc;
  - phí 0,15% mỗi chiều, thuế bán 0,1%, T+2, lệnh không khớp hết hạn trong ngày;
  - cuối ngày tính giá trị theo giá ATC, ghi kèm VN30.
- **Cắt lỗ:** mã đóng cửa dưới mức cắt lỗ của kế hoạch thì sáng hôm sau bị bán hết.

Mô hình vẫn là ước lượng: chưa có sổ lệnh thật và khối lượng thật của bảng lô lẻ, chưa tính tác động của chính lệnh lên giá, chưa biết ngày nghỉ lễ (T+2 tính theo ngày làm việc).

---

## 3h. Lệnh khớp thật và hiệu chỉnh lô lẻ

TCBS chỉ giữ chi tiết khớp lệnh **trong ngày** và không công bố giờ xóa, nên cần đọc trong phiên. `scan --portfolio tcbs` đã tự làm việc này. Nếu không chạy `scan`:

```bash
tradingagents executions --capture --quiet    # đọc lệnh khớp hôm nay, gộp vào nhật ký, in một dòng
tradingagents executions --capture            # như trên, rồi hiện bảng đo
tradingagents executions                      # chỉ xem các lệnh đã lưu và bảng đo
```

- Mỗi lần đọc chỉ thêm lần khớp mới, không xóa dữ liệu đã lưu, nên chạy nhiều lần cũng không sao.
- Mỗi lần đọc ghi lại thời điểm và số bản ghi (`executions.reads` trong nhật ký). Sau vài ngày sẽ thấy TCBS xóa dữ liệu khoảng mấy giờ.
- Lệnh đo từng lần khớp lô lẻ so với nến phút của bảng chính, **tính từ lúc lệnh được đặt**: bảng chính chạm giá lúc nào, khớp trễ bao nhiêu phút (không tính giờ nghỉ trưa), đã vượt giá bao nhiêu bước. Lần khớp không có giờ đặt vẫn được liệt kê nhưng không tính vào phép đo.
- Từ 10 lần khớp lô lẻ trở lên, lệnh gợi ý giá trị `paper_odd_ticks` cho tài khoản ảo.

---

## 3i. Thu thập dữ liệu thị trường: `collect`

Lưu lại **nến 1 phút** và **từng lệnh khớp của toàn thị trường** (giờ, giá, khối lượng, mua hay bán chủ động) cho VN30 và các mã đang giữ, để sau này backtest. Dữ liệu này ẩn danh và chỉ có bảng chính, không có lô lẻ.

Cùng lượt đó, lệnh lưu thêm dữ liệu cuối ngày để sau này so sánh nhiều phiên:

- **Cung cầu theo khung 15 phút** của từng mã, tách bốn nhóm: `sheep` (cá nhân), `wolf` (tổ chức vừa), `shark` (tổ chức lớn) và `all` (tất cả). TCBS không công bố ngưỡng chia nhóm.
- **Tổng kết ngày** của từng mã: giá tham chiếu, mở, cao, thấp, đóng, trung bình, tổng khối lượng và giá trị, khối ngoại mua và bán, room còn lại (có thể âm), sổ lệnh 3 mức lúc lấy (chưa kiểm chứng TCBS còn giữ gì trong sổ lệnh sau giờ đóng cửa; mức không có thì để trống).
- **Giao dịch thỏa thuận đã khớp** của cả ba sàn HOSE, HNX, UPCOM (mọi mã, không chỉ mã đang thu; không lưu lệnh rao).
- **Một tháng tỷ lệ cung cầu** ở lần chạy đầu của mỗi mã (lấy chưa được thì lần sau thử lại). Phần này **chỉ có tỷ lệ, không có khối lượng**, nên để ở bảng riêng và ghi nguồn `bsa-month`.

```bash
tradingagents collect VN30 --portfolio tcbs --backfill   # lần đầu: tải bù nến 1 phút xa nhất có thể
tradingagents collect VN30 --portfolio tcbs              # các ngày sau, một lần sau 15:00
tradingagents collect --symbols HDB,FPT                  # chỉ vài mã
tradingagents collect --status                           # xem đã lưu được gì
```

- **Phải chạy trong ngày (sau 15:00, trước nửa đêm):** TCBS chỉ giữ từng lệnh khớp, cung cầu, khối ngoại, room, sổ lệnh và thỏa thuận của ngày hiện tại, ngày nào không lưu là mất ngày đó. Riêng thỏa thuận không ghi ngày, nên sang hôm sau thì không lưu được nữa. Nến 1 phút thì lùi được khoảng 27 phiên, nên lỡ vài ngày thì lần chạy sau tự lấy bù. Lệnh không chạy khi phiên còn đang giao dịch.
- Phân tích mã sau giờ đóng cửa cũng lưu dữ liệu TCBS của mã đó vào `market.db` nếu vượt qua kiểm tra ngày và khối lượng. Việc này không thay thế `collect`: `collect` vẫn cần để thu thập cả rổ và dữ liệu thỏa thuận của ba sàn. Vì thỏa thuận không có ngày trong dữ liệu TCBS, thỏa thuận của ngày trước không lưu được vào ngày sau.
- **Thời gian:** ước lượng khoảng 10 phút và 1.800 request một ngày cho VN30. Lần `--backfill` đầu tiên tốn thêm khoảng 900 request nữa.
- **Dữ liệu cuối ngày tốn thêm:** với 30 mã, 124 request mỗi lượt (4 request cung cầu mỗi mã, 1 bảng giá, 3 sàn), khoảng 40 giây ở 3 request/giây. Lượt đầu thêm 120 request cho một tháng tỷ lệ (tổng 244, khoảng 80 giây). Số request đã được test đếm; thời gian là ước tính, chưa đo trên lượt chạy thật.
- **Tốc độ:** mặc định 3 request/giây (`--rate`), dưới mức TCBS khuyên là 10. TCBS không trả lời thì đợi 5, 15, 45 giây rồi thử lại; vẫn lỗi thì dừng. Chạy lại lệnh sẽ làm tiếp từ chỗ dừng, không tải lại phần đã có.
- **Kiểm tra ngày:** dữ liệu từng lệnh khớp không có trường ngày, nên lệnh lấy ngày từ nến 1 phút và chỉ lưu khi tổng khối lượng hai bên lệch không quá 5%. Lệch nhiều hơn thì không lưu và báo "lệch khối lượng". Cung cầu chỉ được lưu khi mọi dòng ghi đúng ngày của nến và nhóm `all` không vượt khối lượng nến quá 5% (thấp hơn là bình thường, vì ATO/ATC không có bên chủ động). Tổng kết ngày chỉ được lưu khi bảng giá ghi đúng ngày đó, phiên đã đóng và khối lượng lệch không quá 5%. Thỏa thuận không ghi ngày, nên chỉ được lưu trong chính ngày phiên sau 15:00 và khi danh sách khác lần lưu trước.
- **Trạng thái của dữ liệu cuối ngày** (lệnh in ra sau mỗi lượt):
  - `ok` ("đã lưu"): đã lưu đủ.
  - `partial` ("thiếu vài nhóm"): vài nhóm nhà đầu tư không có dòng nào, các nhóm còn lại đã lưu.
  - `empty` ("không có dữ liệu"): TCBS không có gì, ví dụ sàn hôm đó không có thỏa thuận.
  - `undated` ("không xác định được ngày"): không chứng minh được dữ liệu thuộc ngày nào, không lưu.
  - `mismatch` ("lệch ngày hoặc khối lượng"): ghi ngày khác, khối lượng không khớp với nến, phiên chưa đóng, hoặc danh sách thỏa thuận giống hệt ngày trước; không lưu.

  Phần đã `ok` thì chạy lại không hỏi TCBS nữa; các trạng thái khác được thử lại. Kết quả kém hơn không ghi đè dữ liệu đã lưu.
- **Nơi lưu:** `~/.tradingagents/data/market.db` (SQLite), gồm bảng `bars_1m`, `ticks`, `collect_runs` và bốn bảng mới: `flow_15m` (cung cầu 15 phút), `flow_ratio_1d` (một tháng tỷ lệ), `day_summary` (tổng kết ngày), `put_through` (thỏa thuận); lệnh `stream` (mục 3i-2) ghi thêm `stream_latest`, `stream_index_latest`, `stream_1m`, `stream_index_1m`. Giá và giá trị tính bằng VND, khối lượng bằng cổ phiếu, tỷ lệ từ 0 đến 1, số không biết để trống. Dữ liệu này **không dựng lại được** và đã nằm trong `tradingagents backup`.
- **`collect --status`** không gửi request nào. Ngoài bảng nến và lệnh khớp, bảng "Cung cầu, khối ngoại và thỏa thuận" cho biết theo từng ngày: số mã có cung cầu, số mã có khối ngoại và room, số sàn đã trả lời, số thỏa thuận (3 sàn và 0 thỏa thuận là hôm đó không có; 0 sàn là chưa thu), và số mã có tỷ lệ từ tháng.

---

## 3i-2. Theo dõi trong phiên qua websocket: `stream`

Giữ hai kết nối websocket của TCBS suốt phiên (bảng giá và khớp lệnh) và ghi vào `market.db`, để scan, rank hay phân tích một mã đọc được dữ liệu đang chạy mà không mở thêm kết nối. Lệnh chỉ đọc từ TCBS, không đặt lệnh, không gọi model.

```bash
tradingagents login tcbs                        # cần token còn hạn
tradingagents stream VN30 --portfolio tcbs      # rổ VN30 và các mã đang giữ, chạy tới khi Ctrl+C
tradingagents stream                            # chỉ rổ VN30
tradingagents ui                                # giao diện web, kèm luồng này chạy nền
```

**Lưu những gì** (giá và giá trị bằng VND, khối lượng bằng cổ phiếu, số không biết để trống):

| Bảng trong `market.db` | Nội dung |
|---|---|
| `stream_latest` | Trạng thái mới nhất mỗi mã: giá, 3 mức mua và bán, trần/sàn/tham chiếu, khối ngoại, room, mua/bán chủ động lũy kế |
| `stream_index_latest` | Trạng thái mới nhất của VNINDEX và VN30 |
| `stream_1m` | Mỗi mã mỗi phút: giá, khối lượng, mua/bán chủ động của phút, độ lệch sổ lệnh (từ -1 đến 1), khối ngoại lũy kế |
| `stream_index_1m` | Mỗi chỉ số mỗi phút: điểm, thay đổi, khối lượng, giá trị, số mã tăng giảm |

Không ghi từng tin và không ghi vào `ticks`: `collect` (mục 3i) vẫn là nguồn đầy đủ của từng lệnh khớp, vẫn chạy sau 15:00 như cũ.

**Dữ liệu này không dựng lại được:** TCBS không gửi lại phần đã qua của phiên, kể cả sau khi nối lại. Đoạn nào không nhận được thì mất. Các bảng nằm trong `tradingagents backup`.

**Khi nào chạy:** chỉ nối trong phiên (ngày làm việc 09:00 đến 15:00), giữ qua nghỉ trưa; ngoài phiên, cuối tuần thì ngủ và tự nối khi đến phiên. Từ 09:20, nếu cả hai luồng đã sống 5 phút mà chưa có gì của hôm nay thì coi là ngày nghỉ.

**Với `ui`:** luồng chạy nền cạnh vòng quét, mặc định bật, theo rổ VN30 và các mã đang giữ. Muốn tắt thì đặt `TRADINGAGENTS_MARKET_STREAM=false` (trong `.env` hoặc màn Cài đặt) rồi khởi động lại `ui`. Cài đặt này không ảnh hưởng lệnh `stream`. Luồng lỗi thì giao diện và vòng quét vẫn chạy.

**Một kết nối cho mỗi token:** TCBS khuyên như vậy, nên chỉ một tiến trình trên máy giữ kết nối, bằng file khóa `~/.tradingagents/tcbs-stream.lock`. Chạy `stream` lần hai thì nó báo và thoát; `ui` mở khi đã có tiến trình khác giữ thì vẫn mở bình thường và tự nối khi tiến trình kia dừng. Tiến trình chết thì khóa tự nhả, không phải xóa file. Khóa **không chặn được máy khác** (ví dụ Raspberry Pi) dùng cùng token: tự bảo đảm chỉ một máy chạy.

**Đăng nhập lại:** token hết hạn hoặc bị từ chối thì luồng ngừng và báo cần `tradingagents login tcbs`. Đăng nhập ở terminal khác là nó tự nối lại trong khoảng 30 giây, không phải khởi động lại. Nếu đang đặt biến môi trường `TCBS_TOKEN` thì biến này được ưu tiên: bỏ hoặc thay nó rồi khởi động lại.

**Khoảng mất dữ liệu trông thế nào** (không nội suy):

- Phút **yên ắng** (có theo dõi, không khớp lệnh nào): có dòng, `volume` = 0.
- Phút **mất dữ liệu**: `volume`, `buy_volume`, `sell_volume` để trống (NULL), hoặc không có dòng khi cả hai luồng đều mất. Cột lấy từ luồng nào đang mất thì để trống.
- Nghỉ trưa và ngoài phiên không có dòng.
- Một luồng im lặng quá 30 giây được coi là mất và nối lại.

Trong code, đọc bằng `market_stream.latest` / `latest_indices` (dòng quá 60 giây bị bỏ) và `minutes` / `index_minutes` theo mã và ngày.

**Trên terminal** chỉ có một dòng cho mỗi sự kiện (theo dõi mã nào, đã kết nối, mất, nối lại, ngủ đến khi nào, cần đăng nhập). Khi dừng bằng Ctrl+C, nếu đã từng kết nối thì có thêm dòng `Khung tin lạ/hỏng: ...` đếm số tin không đọc được.

Đã kiểm chứng thật ngày 29/12/2026 (13:31 đến 13:35): hai luồng mở cùng lúc được. **Chưa thấy:** phiên ATO/ATC, nghỉ trưa, trước 09:00, ngày lễ, token hết hạn khi đang nối, mã đang giữ ngoài HOSE. Lệnh này cũng chưa được chạy thật trọn một phiên.

---

## 3j. Dùng qua Telegram

Nhắn lệnh cho bot và nhận phân tích, báo cáo ngay trong chat.

**Cài đặt một lần:**
1. Trên Telegram, nhắn `@BotFather`, gửi `/newbot`, đặt tên, rồi lấy token.
2. Thêm vào `.env`: `TELEGRAM_BOT_TOKEN=<token>`. Đừng dán token vào chat nào khác.
3. Chạy `tradingagents telegram`, rồi nhắn cho bot một tin bất kỳ. Bot trả lời ID của bạn.
4. Thêm vào `.env`: `TELEGRAM_ALLOWED_USERS=<ID>`, tắt bot (Ctrl-C) và chạy lại.

**Chạy:** `tradingagents telegram`, để cửa sổ terminal mở. Bot chạy ngay trên máy này: máy ngủ hoặc tắt terminal thì bot ngừng trả lời. Không cần máy chủ, không mở cổng.

| Lệnh | Việc | Chi phí |
|---|---|---|
| `/scan` | Quét giá trong phiên, tự lưu lệnh khớp | Không gọi model |
| `/plan` | Kế hoạch, các đợt, lệnh cần đặt | Không gọi model |
| `/morning` | Báo cáo trước phiên, kèm file HTML | Vài lần gọi model nhẹ |
| `/evening` | Báo cáo sau 15:00, kèm file HTML | Gọi model nhẹ, khoảng 2 phút |
| `/paper`, `/summary` | Tài khoản ảo; thật, ảo, VN30 | Không gọi model |
| `/capture`, `/collect` | Lưu lệnh khớp; lưu nến, từng lệnh khớp và dữ liệu cuối ngày | Không gọi model |
| `/report morning`, `evening` hoặc `rank` | Gửi lại báo cáo gần nhất | Không gọi model |
| `/analyze TCB ok` | Phân tích đầy đủ một mã | Một lượt đầy đủ |
| `/rank ok` | Lập lại kế hoạch VN30 | Nhiều nhất |

Gõ `/` trong chat để xem danh sách lệnh gợi ý; bot tự đăng ký danh sách này mỗi khi khởi động. Chọn một lệnh trong danh sách là gửi đi ngay. `/analyze` và `/rank` thiếu chữ `ok` thì bot chỉ hỏi xác nhận, không chạy; `/report` không kèm gì thì gửi báo cáo sáng.

**An toàn:**
- Bot **không có lệnh đặt lệnh giao dịch**, và chỉ nhận đúng các lệnh trên: tin nhắn thường không được đưa cho model.
- Chỉ trả lời ID trong `TELEGRAM_ALLOWED_USERS`, trong chat riêng. Người khác nhắn không nhận được gì.
- Mỗi lúc chạy một lệnh. Lệnh gửi lúc bot đang tắt bị bỏ qua khi bot khởi động, nên `/rank ok` cũ không tự chạy lại.
- Số dư và lệnh của bạn sẽ đi qua máy chủ Telegram, và chat với bot **không mã hóa đầu cuối**. Nếu lộ token, vào `@BotFather` đổi ngay bằng `/revoke`.
- Không gửi OTP cho bot. Token TCBS hết hạn thì bot báo, và bạn chạy `tradingagents login tcbs` trên máy.

---

## 3k. Báo cáo phân tích của công ty chứng khoán

Có hai cách nạp báo cáo. Nếu email có link tải (như email của TCBS), dán link vào lệnh. Nếu đã có file PDF từ trang của các công ty chứng khoán (Vietcap, SSI Research, VNDIRECT, MBS, KBSV, BSC…) hoặc từ TCInvest, bỏ file vào `~/.tradingagents/research/inbox/`.

```bash
uv pip install --python .venv/bin/python "pdfplumber>=0.11"   # một lần, để đọc PDF
tradingagents research-ingest                                 # đọc các file trong inbox
tradingagents research-ingest --url 'link1, link2'            # tải theo link rồi đọc; nhớ để link trong dấu nháy đơn
tradingagents research-ingest --reread                        # đọc lại toàn bộ archive, tốn một lần gọi model cho mỗi báo cáo
tradingagents research-ingest --reread --only MWG --only VCB  # chỉ đọc lại các file có tên chứa từ này
```

- Link theo dõi trong email được gỡ tự động để tải thẳng file gốc. Link cần đăng nhập hoặc không trả về PDF sẽ được báo trong cột "Vấn đề"; khi đó hãy tải tay rồi bỏ vào inbox.
- Mỗi báo cáo tốn một lần gọi model nhẹ để trích ra: công ty chứng khoán, ngày, từng mã với khuyến nghị và giá mục tiêu, các mã được nhắc đến nhưng không có khuyến nghị (như bảng so sánh trong báo cáo ngành), nhận định thị trường (với báo cáo chiến lược), luận điểm, rủi ro.
- Báo cáo đã đọc rồi không tốn thêm lần gọi model nào, kể cả khi đổi tên file. Nếu model lỗi giữa chừng, những báo cáo đã đọc vẫn được giữ, báo cáo lỗi nằm lại trong inbox để lần sau đọc tiếp.
- File không phải PDF, markdown hay text được báo trong cột "Vấn đề" và giữ nguyên trong inbox.
- Kết quả lưu ở `~/.tradingagents/research/reports/` (markdown, có kèm toàn văn để DocGraph index nếu bạn thêm thư mục này vào watcher) và `index.json`. File gốc được chuyển vào `archive/`.
- PDF dạng ảnh scan không có chữ thì không đọc được; file đó được giữ lại trong inbox.

`rank` dùng các báo cáo này như sau:
- thẻ mã, hội đồng và CIO thấy khuyến nghị hiện hành của từng công ty chứng khoán kèm luận điểm và rủi ro (mỗi công ty lấy báo cáo mới nhất trong 180 ngày, chỉ những báo cáo có ngày trước ngày xếp hạng; báo cáo ra đúng ngày chạy phải chờ đến hôm sau), mức đồng thuận, và giá mục tiêu trung bình so với giá hiện tại. Báo cáo không có khuyến nghị hiện là "no rating" và không được tính như một khuyến nghị;
- thẻ của một mã cũng thấy các báo cáo khác nói gì về mã đó, nếu có nhắc đến (tối đa 4 báo cáo mới nhất);
- báo cáo của TCBS về TCB và TCX được đánh dấu là không độc lập (cùng nhóm), để hội đồng không coi đó là ý kiến bên ngoài; công ty chứng khoán khác thì không bị đánh dấu;
- Market Strategist đọc tối đa 5 báo cáo chiến lược và 3 báo cáo ngành trong 30 ngày.

**Lấy báo cáo mới của TCBS:** [trang danh sách](https://www.tcbs.com.vn/thong-tin/bao-cao-phan-tich/) trả về 403 với lệnh tự động (Cloudflare) nên `evening` mặc định không quét. Có hai cách:
- Trong phiên Claude Code, nói "quét báo cáo": Claude mở trang bằng Chrome của bạn, lấy link mới rồi nạp bằng `--url`, bỏ qua báo cáo đã có.
- Tự dán link trong email vào `research-ingest --url`.

`evening --reports` vẫn thử trang một lần; nếu bị chặn, báo cáo của `evening` sẽ ghi rõ.

`morning` liệt kê các báo cáo mới nạp về mã đang giữ hoặc trong kế hoạch, kể cả báo cáo chỉ nhắc đến mã đó. Phần xem xét từng mã đang giữ cũng đọc luận điểm và rủi ro như trên.

---

## 3l. Lưu trữ dữ liệu

Dữ liệu được chia thành 3 lớp:

| Lớp | Ở đâu | Đặc điểm |
|---|---|---|
| **Gốc** (sự kiện thật) | `~/.tradingagents/logs/journal/VN30/<ngày>.json`, `logs/paper/VN30.json`, `logs/rankings/`, `research/`, `memory/`, `data/market.db` (kể cả bốn bảng `stream_latest`, `stream_index_latest`, `stream_1m`, `stream_index_1m`), log từng lần phân tích | Không dựng lại được, cần sao lưu. Ghi an toàn (file tạm → fsync → đổi tên, có khóa khi ghi), có `schema_version`. Chạy lại `morning`/`evening` trong ngày thì 5 lần chạy trước được giữ ở `morning_runs`/`evening_runs` |
| **Dẫn xuất** | `~/.tradingagents/data/tradingagents.db` (SQLite) | Dựng lại được từ lớp gốc. Tự cập nhật sau mỗi lần `morning`/`scan`/`evening` |
| **Trình bày và dữ liệu tạm** | `logs/reports/` (trang HTML), `cache/` | Xóa thoải mái. Bản markdown trong `final_reports/` vẫn giữ cho DocGraph |

**Kho SQLite** có các bảng `days`, `equity_daily`, `positions_daily`, `orders`, `guard_decisions`, `executions`, `paper_trades`, `holdings_reviews`, `scan_alerts`, `rankings`, `picks`, `research_calls`, `accounts`, và view `v_equity` (tài khoản thật, tài khoản ảo và VN30 tính từ lúc bắt đầu).

```bash
tradingagents db summary                                  # thật / ảo / VN30, lớp rủi ro, khớp giả lập, khớp thật
tradingagents db sql "SELECT day, account, capital FROM v_equity ORDER BY day"
tradingagents db rebuild                                  # dựng lại toàn bộ từ các file JSON
```

Có thể mở file `.db` bằng bất kỳ công cụ SQLite nào (DB Browser for SQLite, DBeaver, pandas `read_sql`).

**Dọn dẹp và sao lưu:**

```bash
tradingagents housekeeping                                # liệt kê trang HTML > 60 ngày, cache > 30 ngày
tradingagents housekeeping --yes                          # xóa chúng
tradingagents backup --dest /Volumes/USB/backup           # một file .tar.gz có ngày
```

File sao lưu gồm: nhật ký, tài khoản ảo, các lần xếp hạng, log phân tích, `final_reports`, `research`, memory log và kho SQLite. **Không** gồm token TCBS (`tcbs-auth.json`), cache, trang HTML, file khóa. Nhật ký và tài khoản ảo chứa số dư và lệnh thật của bạn: nên sao lưu ra ổ ngoài, hoặc nếu dùng cloud thì mã hóa trước.

---

## 3m. Giao diện web: `ui`

Một trang web chạy trên máy bạn, không đặt lệnh; chỉ đọc, trừ màn **Cài đặt** (lưu và xóa giá trị cài đặt).

```bash
uv pip install --python .venv/bin/python -e ".[ui]"     # một lần
cd ui && npm install && npm run build && cd ..          # một lần, và sau mỗi lần cập nhật giao diện
tradingagents ui --open                                 # http://127.0.0.1:8700
```

Mở trang không kèm đường dẫn (hoặc đường dẫn lạ) thì vào **Hôm nay**.

Trong phiên, `ui` còn chạy nền luồng websocket của TCBS và ghi bảng giá, khớp lệnh, cung cầu theo phút vào `market.db` ([mục 3i-2](#3i-2-theo-dõi-trong-phiên-qua-websocket-stream)); tắt bằng `TRADINGAGENTS_MARKET_STREAM=false`. Nhịp nhanh của giao diện chỉ đọc các bảng giá mới nhất trong kho này, không mở thêm websocket.

**Cài đặt qua web** (`GET`, `PUT`, `DELETE /api/settings`): đọc thì masked (khóa bí mật chỉ hiện dạng che, không bao giờ rõ). Ghi (`PUT`/`DELETE /api/settings/<TÊN>`) chỉ được từ chính máy chạy dịch vụ (127.0.0.1 / localhost), kèm header `X-TradingAgents-Settings: 1`; qua tên miền công khai (kể cả đã qua Cloudflare Access) sẽ bị từ chối 403. Muốn cho phép ghi từ xa phải đặt rõ `TRADINGAGENTS_UI_SETTINGS_REMOTE_WRITES` (mặc định tắt). Khóa đang được đặt trong `.env` hoặc biến môi trường thì không sửa được từ web (409): hãy xóa nó khỏi `.env` (hoặc môi trường) trước.

**Màn Cài đặt** (`#/settings`, hoặc gõ "cai" ở ô tìm nhanh) liệt kê mọi cài đặt theo nhóm. Mỗi dòng có mô tả, tên biến, nhãn nguồn và giá trị đang dùng (nếu đã đặt). Bốn nguồn:

| Nhãn | Nghĩa | Sửa trên trang |
|---|---|---|
| `Biến môi trường` | đặt bằng biến môi trường | không, chỉ đọc |
| `.env` | có trong file `.env` | không, chỉ đọc |
| `Đã lưu mã hóa` | nằm trong kho mã hóa (mục 3n) | thay hoặc xóa |
| `Chưa đặt` | chưa có giá trị | thêm mới |

- **Dòng chỉ đọc**: muốn sửa trên trang, xóa dòng của cài đặt khỏi `.env` (hoặc xóa biến môi trường) rồi khởi động lại `tradingagents ui`. Với các dòng nguồn `.env`, lệnh `tradingagents settings migrate` (mục 3n) chuyển giá trị vào kho mã hóa nên các dòng đó sửa được trên trang.
- **Khóa bí mật** chỉ hiện dạng che (ví dụ `••••abcd`). Ô nhập luôn để trống và không có nút xem: chỉ thay được bằng giá trị mới hoặc xóa.
- Nhập giá trị rồi bấm **Lưu** (hoặc Enter). **Xóa** chỉ có ở dòng `Đã lưu mã hóa` và hỏi xác nhận trước; đã xóa thì không hoàn tác được.
- **Chỉ ghi được khi mở giao diện trên máy, 127.0.0.1** (hoặc localhost). Mở qua tên miền công khai, lưu hoặc xóa sẽ bị từ chối và dòng đó hiện lỗi của máy chủ.
- Khi dòng báo **cần khởi động lại**, dừng rồi chạy lại `tradingagents ui` để thay đổi có hiệu lực.

### Khung trang

Khung này giống nhau ở mọi màn.

**Menu**

| Mục | Mở | Nhãn trên điện thoại |
|---|---|---|
| Hôm nay | `#/` (biểu đồ một mã cũng tính là mục này) | Hôm nay |
| Tài khoản | `#/account` | Tài khoản |
| Báo cáo | `#/reports` | Báo cáo |
| Kết quả | `#/results` | Kết quả |
| Backtest | `#/replay` | Backtest |
| Tác vụ và hệ thống | `#/control` | Tác vụ |
| Cài đặt | `#/settings` | không có; mở từ màn Tác vụ hoặc ô tìm nhanh |

Bấm vào một mã ở bất kỳ đâu thì mở màn **Chi tiết một mã** (`#/chart/<MÃ>`).

- Màn rộng từ 761px: menu là cột bên trái, cùng tên app, nút tìm và nút giao diện.
- Điện thoại (760px trở xuống): hàng trên có tên app, nút tìm và nút giao diện. Menu 6 mục dính ở cạnh dưới.
- Mục đang xem được tô nền.

**Tìm nhanh**

- Bấm "Tìm màn, mã" (điện thoại chỉ có hình kính lúp), hoặc nhấn **Ctrl+K** (macOS: **⌘K**) từ bất kỳ đâu.
- Ô trống hiện bảy màn trong bảng trên. Gõ tên màn không cần dấu, không phân biệt hoa thường ("tac vu" ra "Tác vụ và hệ thống").
- Gõ 2–5 chữ hoặc số thì có thêm mã đó, ghi "Chi tiết mã", mở biểu đồ của mã.
- Mũi tên lên/xuống để chọn, Enter để mở. Escape, nút "Đóng" hoặc bấm ra ngoài để đóng hộp.
- Không khớp thì hiện "Không tìm thấy màn hay mã nào."

**Dòng đầu màn**, ví dụ: `Thứ Ba 22/12/2026, trong phiên · Giá đang khớp, cập nhật lúc 10:42 · TCBS còn 6 giờ 20 phút`.

- Ngày và phiên (giờ Hà Nội): trước phiên (trước 09:00), trong phiên (09:00–15:00), sau phiên (từ 15:00), không có phiên (cuối tuần, ngày lễ).
- Giá:
  - "Giá đang khớp, cập nhật lúc …": hôm nay có số mới; nhịp nhanh đọc giá khoảng 5 giây một lần khi websocket còn phục vụ mã đó. Có phần phải dùng nhịp chậm thì thêm đuôi, ví dụ ", 2 mã và 1 chỉ số cập nhật mỗi 2 phút".
  - "Giá đang khớp, quét lúc …": nhịp nhanh đang không phục vụ mã hay chỉ số nào, ví dụ giờ nghỉ trưa hoặc websocket tắt; giờ này là giờ của lần quét chậm gần nhất.
  - Khi websocket không có giá, giá quá 60 giây, hoặc đang nghỉ giữa phiên, mã dùng nhịp chậm dự phòng khoảng 2 phút một lần; dòng giá chỉ hiện giờ đọc thực tế của giá.
  - "Giá quét cuối phiên …": đã qua 15:00, chưa có báo cáo chiều.
  - "Giá đóng cửa dd/mm": giá của báo cáo chiều. Báo cáo chiều chạy trước 15:00 hoặc vào cuối tuần chỉ là bản tạm, không được tính.
  - "Số cũ, quét lúc …" (màu cảnh báo): giá trong phiên đã không còn mới.
  - "Chưa quét giá lần nào": chưa có số nào.
- TCBS: còn bao lâu thì hết hạn. Còn dưới 60 phút, đã hết hạn, chưa đăng nhập hoặc chưa rõ hạn thì đổi màu cảnh báo, kèm liên kết đăng nhập.

**Băng báo** nằm trên dòng đầu màn, chỉ hiện khi có chuyện:

| Băng báo | Khi nào | Nút |
|---|---|---|
| Khóa lệnh KILL đang bật | đang bật KILL; chỉ tắt được ngoài giao diện web: xóa file `~/.tradingagents/logs/KILL` (xem mục 3f) | không có |
| Mất kết nối tới TradingAgents | sau khoảng 20 giây không đọc được máy chủ; mọi màn giữ số cũ | Thử lại |
| Quét giá lỗi … lần liên tiếp | trong phiên, lỗi từ 3 lần liền | Xem tác vụ |
| Số liệu đã cũ | trong phiên, quá 5 phút không quét được | Xem tác vụ |
| Tài khoản và lệnh khớp là số lúc …, giá vẫn cập nhật | thay cho hai băng báo ngay trên khi nhịp chậm lỗi hoặc đã cũ nhưng nhịp nhanh vẫn có giá; mã và chỉ số không được nhịp nhanh phục vụ thì ghi sau chữ "trừ" | Xem tác vụ |

**Dải lệnh** nằm dưới băng báo, ở mọi màn trừ màn chạy.

- Đang chạy: nói rõ đang tới đâu, ví dụ "Đang phân tích HPG, phòng Tranh luận" hoặc "Đang thu thập dữ liệu, HPG (3/30)". Bấm để mở màn chạy. Tải lại trang thì dải vẫn còn.
- "Xong" và "Lỗi" chỉ hiện ở tab đã thấy lệnh đang chạy. Bấm vào dải hoặc mở màn chạy thì nó mất.

**Nút giao diện**: bấm để xoay vòng **Tối → Sáng → Theo hệ thống → Tối**. Lần đầu là Tối; trình duyệt nhớ lựa chọn.

### Màn Hôm nay (`#/`)

Mở trang là thấy: có việc gì cần xử lý, mã nào sát cắt lỗ hoặc vào vùng mua, hôm nay lãi hay lỗ. Màn chỉ đọc: không có nút mua, bán hay đặt lệnh. Trong phiên, giá và cảnh báo đổi theo nhịp nhanh khoảng 5 giây khi websocket phục vụ mã đó; tài khoản, lệnh khớp và mã dự phòng đổi theo nhịp chậm khoảng 2 phút. Ngoài ra số đổi khi có báo cáo hay bản xếp hạng mới; không cần tải lại trang.

Giá đổi tại chỗ, không nháy; giờ cập nhật nằm ở dòng đầu màn. Mã đang dùng giá dự phòng ghi thêm giờ của riêng nó, "giá lúc 10:41", ở cạnh giá trên màn này và trên biểu đồ. Chỉ số ở phần số và giá ở màn Tài khoản ghi gọn "lúc 10:41".

Khi có cảnh báo mới, một **thanh báo** bám ở đầu màn hình, ví dụ "HPG vừa xuống dưới cắt lỗ lúc 10:42": bấm vào mã để tới dòng của nó, bấm **Đóng** để cất. Nhiều cảnh báo gộp vào một thanh: màn rộng hiện 3 cảnh báo đầu, điện thoại hiện 1, còn lại ghi "và 4 cảnh báo khác". Dòng của mã được tô nền và ghi "**Mới**" trong một phút. Khi giá hồi, mã ở lại "Cần xem bây giờ" thêm tối đa 2 phút; thanh báo vẫn còn tới khi bạn đóng. Ở màn Báo cáo, Kết quả, Tác vụ và Cài đặt, thanh chỉ thêm cảnh báo mới khi bạn quay lại Hôm nay, Biểu đồ hoặc Tài khoản.

Màn rộng từ 1200px: việc ở bên trái, số ở bên phải. Hẹp hơn thì phần số xuống dưới. Điện thoại có thêm hai số "Hôm nay" và "Lãi/lỗ chưa chốt" ngay dưới tiêu đề.

**Tiêu đề** nói điều quan trọng nhất lúc này:

| Lúc | Tiêu đề, ví dụ |
|---|---|
| Chưa có tài khoản, kế hoạch lẫn lần quét | "Chưa có dữ liệu", kèm ba bước: **Đăng nhập** TCBS (để lấy tài khoản, danh mục, giá), thu thập dữ liệu, xếp hạng rổ VN30 (liên kết "Mở Chạy lệnh để xếp hạng" dẫn tới mục Chạy lệnh) |
| Trước phiên | "Kế hoạch hôm nay có 2 việc: ACB mua, MWG giảm bớt", hoặc "Kế hoạch hôm nay không có việc mới" |
| Trong phiên, có mã dưới cắt lỗ từ 14:15 | "MSN dưới cắt lỗ: quyết định trước phiên ATC" |
| Trong phiên, chỉ số vượt ngưỡng giảm tỷ trọng hoặc giảm mạnh | "VNINDEX đang vượt ngưỡng giảm tỷ trọng, chỉ tính khi đóng cửa" |
| Trong phiên, có mã cần xem | "Cần xem 2 mã: VCB gần cắt lỗ, ACB trong vùng mua" |
| Trong phiên, còn lại | "Chưa có gì cần xem ngay" |
| Không có phiên | "Hôm nay không có phiên" |
| Sau phiên | Kết quả ngày và kết luận theo giá đóng cửa, ví dụ "Hôm nay lãi 265.000, không mã nào đóng cửa dưới cắt lỗ". Chưa có giá đóng cửa hoặc chưa đọc được tài khoản thì tiêu đề nói đúng như vậy |

Tiêu đề nêu nhiều nhất 3 mã, sau đó "và 4 mã khác". Nếu số tài khoản không phải của hôm nay hoặc mốc so sánh không phải phiên liền trước, chữ "Hôm nay" được thay bằng ngày ("Phiên 01/12", "Từ 27/11 tới 30/11").

**Câu nói về phiên ATC đổi theo giờ**, với mã đang dưới mức cắt lỗ:

| Giờ | Câu ghi ở mã |
|---|---|
| Trước 14:15 | "Chưa phải tín hiệu bán, vì cắt lỗ tính theo giá đóng cửa. Xem lại từ 14:15." |
| 14:15 đến 14:30 | "Quyết định trước phiên ATC 14:30." |
| 14:30 đến 14:45 | "Đang là phiên ATC, tới 14:45." |
| Từ 14:45 | "Chờ giá đóng cửa." |

**Các nhóm mã.** Mỗi mã chỉ nằm ở một nhóm; nhóm rỗng không hiện.

| Nhóm | Gồm những gì |
|---|---|
| Cần xem bây giờ (chỉ trong phiên) | Các **diễn biến giá** còn đúng và hai cảnh báo dòng tiền: dưới hoặc gần cắt lỗ, tới mức chốt lời, sát sàn hoặc trần, biến động mạnh, vào vùng mua, không đọc được giá, bị bán mạnh gần cắt lỗ hoặc bên mua cạn gần sàn. Việc bán còn tồn từ trước không lên đây mà nằm ở "Kế hoạch còn mở", để cảnh báo gần cắt lỗ không bị lẫn |
| Kế hoạch còn mở (trước phiên và ngày nghỉ tên là "Việc theo kế hoạch") | Mã cần bán, bán bớt, hoặc mua |
| Chờ điều kiện | Mã kế hoạch muốn mua nhưng chưa tới đợt, chưa đủ tiền, giá đã xuống dưới cắt lỗ của kế hoạch, hoặc KILL đang bật |
| Chỉ giữ | Đang giữ, không có việc. Bấm "Thu gọn" để gọn lại. Chưa có kế hoạch thì tên là "Đang giữ" |
| Theo dõi | Có trong kế hoạch, chưa nắm giữ |

Mỗi hàng có: mã và giá; số cổ phiếu và tỷ trọng; mức cảnh báo kèm giờ; **một câu vì sao** tính từ giá hiện tại; thước giá; thay đổi hôm nay; lãi/lỗ. Giá của ngày khác được ghi ngày ngay cạnh, ví dụ "giá 01/12"; ghi "giá quét 01/12" khi báo cáo chiều hôm đó chạy trước 15:00, vì đó chưa phải giá đóng cửa.

Vài câu hay gặp:

- "**Không có trong kế hoạch**, cần bán.": bạn đang giữ mã mà kế hoạch không chọn. Nếu lần xem lại gần nhất nói khác (ví dụ ghi giữ), câu ghi cả hai; bạn quyết.
- "Tỷ trọng 12,0%, mục tiêu 8,0%: cần bán bớt.": vượt mục tiêu từ 0,5 điểm % trở lên.
- "**Chưa đủ tiền mặt để mua**.": kế hoạch muốn mua nhưng tiền mặt không đủ mua nổi một cổ phiếu. Mã nằm ở "Chờ điều kiện" và không tính là việc của hôm nay.
- "Chờ đợt 3: VNINDEX đóng cửa từ 1.745 trở lên, 2 phiên liên tiếp.": điều kiện giải ngân của đợt đó chưa đạt.
- "Giá đang dưới mức cắt lỗ của kế hoạch, đừng mua theo."
- "**KILL đang bật**, không mua mới.": mã nằm ở "Chờ điều kiện" và không tính là việc, ở tiêu đề cũng vậy. Việc bán vẫn tính.
- "Theo báo cáo sáng: bán 300 cổ phiếu.": số lượng chỉ hiện khi báo cáo sáng **hôm nay** có ghi và chạy trên đúng bản xếp hạng hiện tại. Vừa xếp hạng lại thì chạy lại báo cáo sáng để có số.

**Thước giá**: mọi hàng cùng tỷ lệ, từ 1,5% dưới cắt lỗ tới 13% trên cắt lỗ, gồm cắt lỗ, vùng mua, giá vốn và giá hiện tại. Điểm nằm ngoài khoảng đứng ở mép kèm mũi tên. Không có mức cắt lỗ thì ghi "Chưa có mức cắt lỗ".

**Cảnh báo**: nút "Xem N cảnh báo hôm nay" mở danh sách cả ngày, lọc theo Hành động, Theo dõi, Thông tin. Cảnh báo không còn đúng ghi "đã qua". Trong phiên, bên dưới nút có thể có dòng mờ "Thiếu số liệu: …"; dòng này nói lần quét gần nhất chưa xét được phần dữ liệu nào và không tính vào N. Cảnh báo **bị bán mạnh gần cắt lỗ** và **bên mua cạn gần sàn** hiện trong nhóm "Cần xem bây giờ"; **khối ngoại bán ròng lớn** chỉ hiện trong danh sách "Cảnh báo" và bộ lọc "Theo dõi".

**Sau phiên** có thêm mục **Tổng kết**: kết quả ngày của từng mã đang giữ; "Có nên xếp hạng lại không?"; và báo cáo chiều. Nút "Chạy báo cáo chiều" hỏi lại một lần: "Báo cáo gọi model AI nên tốn tiền. Đã chạy thì không hủy được." Bấm "Xác nhận chạy" hoặc "Để sau". Chưa đăng nhập TCBS, đang chạy lệnh khác hoặc mất kết nối thì không có nút, chỗ đó ghi lý do. Đã có giá đóng cửa của hôm nay thì nút là "Đọc báo cáo".

**Phần số**:

- **Tài khoản**: kết quả ngày, tổng tài sản, cổ phiếu, tiền mặt, lãi/lỗ chưa chốt, "Nếu bán hết" (đã trừ phí và thuế). Số của ngày khác được ghi ngày. Không đọc được tài khoản thì báo ngay ở đây, kèm liên kết đăng nhập.
- **Kế hoạch**: quan điểm (phòng thủ, trung lập, tích cực, giữ tiền mặt), ngày xếp hạng, tỷ trọng cổ phiếu (thực tế, kế hoạch lúc này, tối đa). Trong và trước phiên có thêm tín hiệu nên xếp hạng lại (sau phiên thì nằm ở mục Tổng kết). Ở cả hai mục, bấm "Xem lý do" thì hiện các lý do và liên kết "Mở Chạy lệnh để xếp hạng lại", dẫn tới mục Chạy lệnh của màn Tác vụ và hệ thống; bấm liên kết chưa chạy gì. Chưa có kế hoạch thì có liên kết "Mở Chạy lệnh để xếp hạng", cũng dẫn tới mục Chạy lệnh của màn Tác vụ và hệ thống; bấm liên kết chưa chạy gì.
- **Thị trường**: VNINDEX, VN30, số mã tăng/giảm, trên MA50, trên MA200, khối ngoại ròng, thế giới. Số trong nước không phải của hôm nay được ghi ngày.

Nếu trang mới nhưng máy chủ còn là bản cũ (chưa khởi động lại sau khi cập nhật), mã hiện chung trong một nhóm "Danh mục và kế hoạch", không có câu vì sao.

### Màn Chi tiết một mã (`#/chart/<MÃ>`)

- **Đầu màn**: nút về màn trước (Hôm nay hoặc Tài khoản), dãy mã để chuyển nhanh, giá, thay đổi, số đang giữ, và cùng câu vì sao như màn Hôm nay.
- **Nến ngày** có khối lượng, xem 1 tháng hoặc 3 tháng (mặc định 3 tháng); nút "Phiên trước", "Phiên sau"; dòng đọc số Mở, Cao, Thấp, Đóng, %, KL. Nến hôm nay chưa đóng cửa thì ghi "Giá" thay cho "Đóng". Trên biểu đồ có cắt lỗ, chốt lời, giá vốn, vùng mua; mũi tên màu là lệnh khớp thật, mũi tên xám là giả lập.
- **Thiếu dữ liệu**: nến mới nhất cũ hơn ngày làm việc liền trước, hoặc có dưới 20 phiên, thì có dòng báo phía trên biểu đồ ("Dữ liệu đến 02/12.") kèm liên kết tới Thu thập dữ liệu. Khi đó đừng đọc biểu đồ như thể nó liền mạch.
- **Bên phải**: Các mức giá (cao xuống thấp, kèm khoảng cách %), Đang giữ (số lượng, bán được, đang về, giá vốn, lãi/lỗ, tỷ trọng, nếu đóng cửa ở cắt lỗ), Kế hoạch (hành động, vùng mua, tỷ trọng mục tiêu, cắt lỗ, lý do), Cảnh báo hôm nay.
- **Lệnh**: lọc Tất cả, Khớp thật, Giả lập; mới nhất trước. Lệnh thật chỉ gồm lệnh hệ thống đã ghi lại.
- Mã không nằm trong kế hoạch lẫn danh mục thì màn báo "Chưa có dữ liệu cho mã …".

### Màn Tài khoản (`#/account`)

- **Tiêu đề**: tổng tài sản và kết quả ngày, ví dụ "Tổng tài sản 312.465.000, hôm nay +265.000". Số của phiên khác được ghi ngày ("phiên 01/12"). Thiếu giá một mã thì tiêu đề nói "Thiếu giá FPT, tổng chưa đầy đủ", tỷ trọng hiện "—", và số nào chưa gồm mã đó thì ghi "chưa gồm FPT". Mã thiếu giá vốn, hoặc mới mua nên chưa có giá tham chiếu, cũng được nêu tên như vậy ở lãi/lỗ hoặc kết quả ngày.
- **Hàng số**: kết quả ngày, lãi/lỗ chưa chốt, "Nếu bán hết" (đã trừ phí và thuế), tổng tài sản, cổ phiếu, tiền mặt.
- **Khoảng cách tới các mức giá**: mỗi mã đang giữ một thước, giá thật luôn ở cùng một vị trí, từ −13% tới +11%, có cắt lỗ, vùng mua và giá vốn. Mức nằm ngoài đứng ở mép kèm mũi tên. Mã ở hoặc dưới cắt lỗ được làm nổi. Sắp theo: gần cắt lỗ, gần vùng mua, tỷ trọng lớn. Bấm mã để mở Chi tiết. Dòng cuối là tổng lãi/lỗ nếu mọi mã đóng cửa ở mức cắt lỗ, chưa trừ phí và thuế; mã chưa có mức cắt lỗ được nêu tên.
- **Chi tiết từng mã đang giữ**: số lượng (bán được, đang về), giá vốn, giá, kết quả ngày, lãi/lỗ, giá trị, tỷ trọng. Trên điện thoại bảng thành danh sách.
- **Giả định giá**: bấm nút, rồi kéo thanh cho cả danh mục hoặc từng mã, từ −10% tới +10%. Băng "Đang giả định giá. Các số bên dưới không phải số thật." hiện suốt lúc đó, và số thật ghi ngay cạnh số giả định. Bấm "Về số thật" hoặc rời màn là hết. Có giá mới thì tính lại, thanh giữ nguyên. Thiếu giá một mã thì chưa giả định được.

Tài khoản và lệnh khớp ở màn này lấy từ lần đọc tài khoản gần nhất. Giá và cảnh báo đổi theo nhịp nhanh khoảng 5 giây khi websocket phục vụ mã đó; mã dự phòng, tài khoản và lệnh khớp đổi theo nhịp chậm khoảng 2 phút. Khi hôm nay chưa đọc được tài khoản, giá vẫn có thể là số mới hơn từ websocket; giờ đọc giá được hiển thị riêng và không cần tải lại trang.

### Màn Tác vụ và hệ thống (`#/control`)

- **Tiêu đề** nói điều quan trọng nhất lúc này: mất kết nối, quét giá lỗi, TCBS hết hạn hoặc sắp hết hạn, đang chạy lệnh gì, hoặc hệ thống sẵn sàng.
- **Chạy lệnh**: Phân tích một mã, Báo cáo sáng, Báo cáo chiều, Thu thập dữ liệu, Xếp hạng lại. Mọi lệnh trừ Thu thập dữ liệu đều gọi model AI nên hỏi xác nhận ngay trong trang. Mỗi lúc chỉ chạy một lệnh, đã chạy thì không hủy được. Nút bị khóa thì có ghi lý do.
  - Xếp hạng lại lập lại kế hoạch của rổ (mục 3b). Nó gọi model AI, tốn tiền, là lệnh tốn nhất, thường 20–40 phút, và cần TCBS còn đăng nhập. Chạy được cả trong phiên. Chạy xong thì kế hoạch hiện tại được thay.
  - Phân tích một mã nhận mã Việt Nam 3 ký tự (`HPG` hoặc `HPG.VN`). Mã nước ngoài và hợp đồng tương lai thì chạy từ terminal (mục 4).
  - Thu thập dữ liệu không chạy được từ 09:00 đến 15:00 ngày có phiên.
- **Trạng thái tác vụ**: 8 tác vụ (có Xếp hạng), mỗi tác vụ sẵn sàng, đang chạy, bị chặn, chờ hết phiên hoặc tắt.
- **Hoạt động hôm nay**: lệnh đã chạy từ trang, báo cáo và lần thu thập trong ngày (kể cả chạy từ terminal), cảnh báo. Khởi động lại giao diện thì mất dòng "bắt đầu" và "lỗi" của lệnh đã chạy.
- **Đăng nhập TCBS**: thời gian còn lại; bấm "Đăng nhập lại" rồi nhập Smart OTP. Chưa từng lưu API key thì trang hiện lệnh cần chạy trong terminal.
- **Hệ thống**: KILL (chỉ xem), lần quét và lần thu thập gần nhất, nhà cung cấp AI, model, số lượt tranh luận.
- **Phân tích AI hôm nay**: kết luận từng mã, và số mã nghiêng mua, trung lập, nghiêng bán, chưa rõ.

### Màn chạy (`#/run`)

Tự mở khi bạn chạy một lệnh từ trang. Rời màn thì lệnh vẫn chạy.

- **Phân tích một mã**: hình 5 phòng với 12 agent (cửa sổ hẹp và điện thoại dùng danh sách phòng). Bấm một phòng để đọc từng agent viết gì; nội dung hiện ra khi agent viết xong một lượt. Xong thì tiêu đề là kết luận, ví dụ "HPG: kết luận Hold". Đây là ý kiến của AI, không phải lệnh. Không đọc được kết luận thì trang nói vậy, hãy mở báo cáo để xem.
- **Báo cáo sáng, chiều**: sáu bước; bước lần này không cần, hoặc không đọc được tài khoản, thì ghi "Bỏ qua".
- **Xếp hạng lại**: chín bước: Đọc tài khoản và tổng kết xếp hạng cũ; Lọc cổ phiếu trong rổ; Phân tích vĩ mô và ngành; Quan điểm thị trường; Viết thẻ từng mã; Đọc lại phân tích cũ; Hội đồng tranh luận; Quyết định của CIO; Viết báo cáo. Bước có gọi model ghi "(gọi model AI)". Xong mà có báo cáo thì có nút "Đọc báo cáo". Lỗi thì không có kế hoạch mới, kế hoạch cũ (nếu có) vẫn đang được dùng.
- **Thu thập dữ liệu**: mã đang tải và số mã đã xong. Xong mà có mã chưa lưu được đủ (không có dữ liệu, hoặc lệch khối lượng) thì trang nêu tên các mã đó; chạy lại trong hôm nay để lấy bù. TCBS từ chối giữa chừng thì báo lỗi kèm tên mã; chạy lại để tải tiếp.
- **Lỗi**: nói dừng ở agent hoặc bước nào, kèm nội dung lỗi và nút "Chạy lại từ đầu". Bốn agent phòng Phân tích chạy cùng lúc, nên khi phòng đó lỗi thì không biết chắc agent nào.
- **Log chạy**: 8 dòng mới nhất; bấm "Xem cả log" để xem đủ (giữ 500 dòng cuối).

Tắt giao diện khi lệnh đang chạy thì lệnh mất và không tự chạy lại. Lệnh chạy từ terminal không hiện ở màn này.

### Màn Báo cáo (`#/reports`)

**Danh sách**: mọi báo cáo đã lưu, nhóm theo ngày, mới nhất trước.

- Bộ lọc kèm số lượng: Tất cả, Báo cáo sáng, Báo cáo chiều, Phân tích mã, Xếp hạng.
- Ô "Mã hoặc ngày" tìm theo mã, tên và ngày (`21/12`, `21/12/2026`), không cần gõ dấu. Ô này không tìm trong nội dung báo cáo.

**Đọc**: bấm một dòng để mở; nút "Danh sách báo cáo" hoặc nút Back của trình duyệt để quay lại.

- **Báo cáo sáng, chiều, phân tích mã, và xếp hạng cũ**: đọc liền một bài. Mục lục ở bên trái, bấm để nhảy tới phần đó.
- **Xếp hạng**: gồm nhiều file, danh sách "Các file" ở bên trái ("Quan điểm thị trường", "Quyết định của CIO", thẻ từng mã…), nút "Trước" và "Tiếp" ở cuối bài.
- Cửa sổ hẹp và điện thoại: mục lục và danh sách file thu lại thành một nút ở đầu bài.
- Tên phần và tên agent do chương trình đặt hiện bằng tiếng Việt; nội dung giữ nguyên như đã lưu.
- Ngày và giờ dưới tiêu đề là lúc lưu báo cáo; riêng báo cáo sáng, chiều, ngày ghi ở đó là ngày của báo cáo, không phải ngày lưu. Với báo cáo đọc liền một bài, ngày phân tích khác ngày lưu thì đầu bài ghi thêm "Ngày phân tích".
- Chạy xong một báo cáo thì danh sách tự có thêm báo cáo đó, bài đang đọc không đổi.

### Màn Kết quả (`#/results`)

Trả lời câu hỏi: những gì AI đã nói, sau này đúng hay sai, và đã đủ bằng chứng để tin chưa. Màn này không gọi model nên không tốn tiền, không đặt lệnh và không sửa bản ghi nào.

- **Tính lại**: bấm nút để tải giá ngày từ vnstock rồi tính lại từ đầu, mất khoảng một phút. Kết quả được lưu lại nên lần sau mở là thấy ngay. Đang chạy báo cáo, thu thập hoặc phân tích thì nút bị khóa và ghi lý do.
- Tính lỗi thì trang giữ kết quả cũ kèm giờ. Thiếu giá mã nào, hoặc bỏ qua bản ghi hỏng nào, trang ghi rõ.

**Năm câu hỏi**

| Câu | Đo thế nào |
|---|---|
| Mã được chọn có hơn VN30 không? | Lợi nhuận theo tỷ trọng của các mã trong bản xếp hạng, so với ETF VN30 và trung bình rổ, sau 5 và 20 phiên |
| Giữ tiền mặt và mua theo đợt có ích không? | Làm theo kế hoạch so với mua hết ngay từ đầu, cùng mã và cùng tỷ trọng, sau 20 phiên |
| Cắt lỗ có đúng không? | Sau 20 phiên, giá thấp hơn lúc thủng là "cắt đúng", cao hơn là "bán hụt" |
| Lời khuyên cho mã đang giữ có đúng không? | Sau 5 phiên: mua thêm đúng khi mã hơn VN30, bán bớt và bán hết đúng khi mã kém VN30. Giữ không chấm |
| Kết luận phân tích từng mã có đúng không? | Như trên, cho các mức từ Buy tới Sell. Hold không chấm; chỉ tính cổ phiếu Việt Nam |

Bấm một dòng để xem từng mã hoặc từng lượt. Từ đó mở được biểu đồ của mã và báo cáo gốc; nút quay lại đưa về đúng chỗ vừa xem. Bản xếp hạng nào không tìm được chắc chắn báo cáo gốc thì không có nút "Mở báo cáo gốc".

**Mức bằng chứng**

| Nhãn | Nghĩa |
|---|---|
| Chưa có dữ liệu | Chưa lượt nào tới hạn |
| Chưa đủ để kết luận | Có số rồi, nhưng còn ít lượt hoặc kết quả chưa rõ; có thể đảo ngược |
| Đủ để tin là có ích | Từ 10 đợt tách biệt, và kết quả tốt vượt xa mức may rủi thường gặp |
| Đủ để tin là không có ích | Từ 10 đợt tách biệt, và kết quả xấu vượt xa mức may rủi thường gặp |

**Vì sao phải chờ lâu**: các lượt có thời gian đo chồng lên nhau thì cùng gặp một đoạn thị trường, nên gộp thành một "đợt tách biệt". Cần 10 đợt: với câu đo sau 5 phiên là ít nhất khoảng hai tháng rưỡi, với câu đo sau 20 phiên là khoảng mười tháng. Trước đó, đừng đổi cách đầu tư chỉ vì một con số trên màn này.

**Cách đo**

- Bắt đầu từ giá đóng cửa của phiên đầu tiên sau ngày có lời khuyên; riêng cắt lỗ bắt đầu từ ngày thủng. Chưa trừ phí và thuế.
- Lượt chưa đủ phiên ghi "chờ, 3/5 phiên" và không tính vào trung bình.
- Lời khuyên giống nhau cho một mã trong nhiều ngày liền là một lượt.
- Dấu ⚠ ở câu 2: có điều kiện mua hoặc giảm tỷ trọng chưa kiểm tra được đầy đủ trên bản ghi, nên có thể đã đạt sớm hơn, hoặc đã đạt mà không thấy.
- Ngày ở "Kết quả sắp có" là dự kiến, chưa trừ các ngày nghỉ lễ ngoài 01/01.

### Màn Backtest (`#/replay`)

Thử lại các kế hoạch xếp hạng đã lưu trên nến 1 phút đã thu thập, bằng tài khoản giả lập tạm: cùng luật khớp lệnh, phí, thuế và giới hạn rủi ro. Màn này không gọi model nên không tốn tiền, và không đụng tới tài khoản thật hay tài khoản giả lập của bạn.

- **Vốn**: mặc định 300.000.000, tối thiểu 10.000.000. Bấm "Bắt đầu"; máy chủ tính hết mọi phiên một lần, rồi trang phát lại từng phiên.
- **Tốc độ**: ×1 (1 phiên mỗi giây), ×10 (mặc định), ×50, ×100; đổi được khi đang chạy.
- **Tạm dừng, Tiếp tục, Dừng hẳn**: dừng hẳn vẫn giữ kết quả tới phiên đó. Kéo thanh "Tua tới phiên" thì các số, vị thế và lệnh đổi theo.
- **Kết quả**: tài sản, lãi/lỗ, VN30 mua và giữ, Alpha (chênh lệch với VN30), sụt giảm lớn nhất, biểu đồ, vị thế và lệnh khớp giả lập. Không lấy được VN30 thì hai ô VN30 và Alpha hiện "—".
- Rời màn rồi quay lại thì còn kết quả, ở trạng thái tạm dừng. Tải lại trang thì mất.

**Kế hoạch được dùng thế nào**: backtest bắt đầu từ phiên đầu tiên có kế hoạch, nên lúc này mới có 21 phiên (03/11 đến 02/12/2026); thu thập thêm dữ liệu thì có thêm phiên. Mỗi sáng chỉ dùng thứ đã có trước 08:30 hôm đó: kế hoạch lưu trong ngày hoặc buổi tối thì từ sáng phiên sau mới được dùng. Chưa có dữ liệu 1 phút hoặc chưa có kế hoạch thì trang nói rõ.

**Kết quả backtest xem trước 23/12/2026 không dùng được**: bản cũ mua theo cả những kế hoạch lúc đó chưa được viết. Hãy chạy lại. Vài chục phiên vẫn là quá ít để kết luận chiến lược tốt hay xấu.

### Liên kết sâu và liên kết cũ

**Liên kết sâu**: thêm tham số sau dấu `?` để mở đúng chỗ thay vì đầu trang.

| Liên kết | Kết quả |
|---|---|
| `#/reports?report=…` | Mở sẵn báo cáo có tên đó; không còn báo cáo đó thì trang nói rõ |
| `#/reports?report=…&file=…` | Mở sẵn một file của báo cáo nhiều file |
| `#/reports?filter=all\|morning\|evening\|ranking\|research` | Chọn sẵn bộ lọc báo cáo |
| `#/results?ranking=…`, `?advice=…`, `?rating=…` | Mở sẵn chi tiết một bản xếp hạng, một nhóm lời khuyên hoặc một mức kết luận |
| `#/control?section=run\|login` | Cuộn tới và làm nổi khối nút lệnh hoặc khối đăng nhập TCBS |
| `#/?section=holdings\|alerts\|market\|plan` | Cuộn tới và làm nổi danh sách mã, cảnh báo, thị trường hoặc kế hoạch |
| `#/?symbol=…` | Cuộn tới và làm nổi dòng của mã (không phân biệt hoa thường); mã ở nhóm "Chỉ giữ" đang thu gọn thì nhóm tự mở |

Các tham số kết hợp được bằng `&`, ví dụ `#/reports?filter=ranking&report=…`. Khi có cả `symbol` và `section` hợp lệ, chỉ dòng của mã được làm nổi. Phần được làm nổi nhận focus bàn phím; viền nổi mất sau 2 giây, và không có hiệu ứng chuyển động nếu hệ điều hành bật giảm chuyển động. Tham số sai hoặc không tồn tại sẽ bị bỏ qua, màn mở như bình thường. `section=alerts` mở sẵn danh sách cảnh báo.

**Liên kết cũ** vẫn dùng được, trang tự chuyển sang địa chỉ mới (nút Back không quay lại địa chỉ cũ). Màn "Văn phòng AI" đã bỏ:

| Địa chỉ cũ | Địa chỉ mới |
|---|---|
| `#/office` | `#/` |
| `#/office?room=market` | `#/?section=market` |
| `#/office?room=strategy` | `#/?section=plan` |
| `#/office?room=trading` | `#/?section=holdings` |
| `#/office?room=risk` | `#/?section=alerts` |
| `#/office?room=account` | `#/account` |
| `#/office?room=analysts\|news\|debate` | `#/reports?filter=research` |
| `#/status`, `#/alerts` | `#/control`, `#/` |
| `#/control?section=reports` | `#/reports` |
| `#/control?report=…` | `#/reports?report=…` |
| `#/control?filter=…` | `#/reports?filter=…` |

### Dữ liệu và vận hành

Trong phiên (09:00–15:00, thứ Hai đến thứ Sáu), giao diện có hai nhịp. Nhịp nhanh khoảng 5 giây chỉ đọc giá và chỉ số mới nhất từ `market.db`, tính lại cảnh báo giá/chỉ số và đẩy màn hình; không gọi TCBS, model hay nguồn mạng khác. Websocket ghi số khoảng mỗi 3 giây nên một giá khớp có thể tới màn hình sau khoảng 10 giây. Nhịp nhanh nghỉ 11:30–13:00, ngoài phiên và ngày không có phiên.

Nhịp chậm khoảng 2 phút đọc tài khoản TCBS, lệnh khớp và các mã websocket không phục vụ được, rồi tính phần còn lại. Nếu websocket mất, tắt, giá quá 60 giây, thiếu số hoặc thiếu mức tham chiếu thì mã đó dùng giá dự phòng này; **giờ đọc** hiển thị là giờ giá thực sự được đọc, không phải giờ đẩy lên trang. Sau lần quét chậm tốt đầu tiên của ngày, nhịp nhanh dùng cùng tài khoản, kế hoạch và mức cắt lỗ cho tới lần quét chậm kế tiếp.

Cảnh báo giá/chỉ số mới xuất hiện ngay, nhưng sau khi giá hồi chúng có thể ở lại tối đa 2 phút trước khi biến mất. Cảnh báo **lực bán 30 phút**, **khối ngoại**, **bên mua cạn** và **không đọc được giá** chỉ do nhịp chậm quyết định. Thanh báo ở đầu màn hình gom cảnh báo mới, dẫn tới đúng dòng mã hoặc khu vực chỉ số và giữ nguyên cho tới khi bấm **Đóng**; mỗi cảnh báo chỉ báo mới một lần trong ngày. Cách đọc thanh báo và chữ "Mới": xem mục "Màn Hôm nay".

Cảnh báo, giá và lệnh khớp trong ngày được ghi vào nhật ký như khi bạn chạy `scan`; nhịp nhanh không thêm điểm hay một lần chạy mới. Ngoài phiên, trang đọc số của `morning`/`evening`. Mỗi số có nhãn "giá đang khớp", "giá quét cuối phiên" (sau 15:00 trước khi `evening` chạy), hoặc "giá đóng cửa" và giờ.

- **Biểu đồ mã**: xem mục "Màn Chi tiết một mã" ở trên. Trong phiên, giá và nến hôm nay đổi theo nhịp nhanh khi mã được phục vụ; mã dự phòng đổi theo nhịp chậm. Ngoài phiên dùng nến 1 phút đã thu thập.
- **Làm dừng**: Ctrl+C dừng server trong vài giây, kể cả khi trang đang mở.
- **An toàn**: trang chỉ nghe trên 127.0.0.1 hoặc localhost, từ chối yêu cầu từ máy khác.
- **An toàn khi chạy lệnh**: lệnh chỉ chạy khi bấm từ trang TradingAgents hoặc gọi bằng script; trang web khác đang mở trong trình duyệt gửi lệnh tới thì bị từ chối.
- TCBS hết đăng nhập: trang giữ số cũ kèm giờ. Dòng đầu màn có liên kết đăng nhập lại; nếu chưa từng lưu API key thì chạy `tradingagents login tcbs`.
- Quét lỗi hoặc số cũ trong phiên: xem băng báo ở mục "Khung trang".
- Ngày lễ: sau 9:20 nếu chỉ số chưa có phiên hôm nay, giao diện dừng quét đến hôm sau. Mở giao diện sau 15:00 mà hôm nay chưa quét lần nào thì trang cũng tự kiểm tra chỉ số để biết có phiên hay không.
- Lãi/lỗ chưa trừ lãi vay margin (API không trả dư nợ), dùng phí 0,15% mỗi chiều và thuế 0,1% (đổi phí trong `risk_limits.fee_pct`).

---

## 3n. Kho cài đặt mã hóa

Ngoài `.env`, các cài đặt có thể được lưu trong một kho mã hóa (Fernet). Có hai cách dùng kho: màn Cài đặt của giao diện web và nhóm lệnh `tradingagents settings`.

### Trang "Cài đặt"

Trang "Cài đặt" (`#/settings`, nhóm `HỆ THỐNG` trên sidebar) liệt kê các cài đặt theo nhóm, kèm nguồn của từng giá trị, và cho lưu hoặc xóa giá trị trong kho. Cách dùng xem [mục 3m](#3m-giao-diện-web-ui).

### Giá trị nằm ở đâu

Ba tệp trong `~/.tradingagents` (hoặc thư mục `TRADINGAGENTS_SETTINGS_DIR`):

- `settings.enc`: các giá trị đã mã hóa bằng Fernet.
- `settings.key`: khóa mã hóa, quyền 0600 (chỉ chủ tài khoản đọc và ghi). Tệp này chỉ dùng khi khóa không nằm trong Keychain.
- `settings-audit.log`: nhật ký ghi thời gian, tên cài đặt, hành động và nguồn (`ui`/`cli`), không bao giờ ghi giá trị.

Khóa mã hóa nằm trong Keychain (keyring của hệ điều hành) chỉ khi gói Python `keyring` đã được cài và dùng được; ngược lại nó nằm trong `settings.key`. `keyring` không phải là gói phụ thuộc của dự án, nên nếu bạn không tự cài thì khóa nằm trong `settings.key`.

### Giá trị được bảo vệ thế nào

- Kho được mã hóa; không có lệnh hay trang nào in ra đầy đủ một khóa bí mật.
- Khóa bí mật không bao giờ được gửi lại đầy đủ cho trình duyệt, chỉ có dạng che (ví dụ `••••abcd`).
- Trang chỉ ghi được từ 127.0.0.1 (chính máy chạy dịch vụ) và yêu cầu ghi phải có header `X-TradingAgents-Settings: 1`, nên trang web lạ không tự ghi vào được. Muốn ghi từ xa phải tự bật (mục 3m).
- Mọi lần lưu và xóa được ghi vào nhật ký `settings-audit.log`; nhật ký không chứa giá trị nào.
- Thứ tự ưu tiên: biến môi trường thật > `.env` > kho. Kho chỉ bổ sung những khóa chưa có (`.env.enterprise` cũng đứng trước kho).

### Sao lưu khóa

Hãy sao lưu khóa (tệp `settings.key`, hoặc mục trong Keychain có dịch vụ `tradingagents`, tài khoản `settings`) **tách riêng** khỏi `settings.enc`. Mất khóa thì không đọc được kho nữa; ai có cả khóa và `settings.enc` thì đọc được mọi giá trị. Lệnh `tradingagents backup` không sao lưu khóa và cũng không sao lưu `settings.enc`, nên bạn phải tự sao lưu cả hai.

### Lệnh `tradingagents settings`

```bash
tradingagents settings list                  # mọi cài đặt, nguồn và giá trị (khóa bí mật được che)
tradingagents settings set OPENAI_API_KEY    # hỏi giá trị với ô nhập ẩn rồi lưu vào kho
tradingagents settings unset OPENAI_API_KEY  # xóa khỏi kho, không đụng tới .env
tradingagents settings migrate               # chuyển các giá trị trong .env vào kho
```

`set` hỏi giá trị chứ không nhận trên dòng lệnh, để giá trị không lọt vào lịch sử shell. Nếu cài đặt đó đang có trong `.env` hoặc biến môi trường thì giá trị vẫn được lưu nhưng chưa có tác dụng cho đến khi bạn xóa nó ở đó.

### Chuyển từ .env vào kho

`tradingagents settings migrate` làm việc với tệp `.env` tìm được từ thư mục hiện tại:

1. In đường dẫn `.env`, tên các cài đặt sẽ chuyển (khóa bí mật được che) và tên các cài đặt ở lại kèm lý do, rồi hỏi xác nhận. Mặc định là "không".
2. Khi bạn đồng ý, bản gốc được chép sang `.env.bak` cạnh `.env`, quyền 0600. Nếu `.env.bak` đã có thì giữ nguyên và dùng `.env.bak.1`, `.env.bak.2`, ...
3. Giá trị được lưu vào kho (thay giá trị cũ cùng tên trong kho), rồi mỗi dòng đã chuyển trong `.env` được thay bằng một dòng chú thích không còn giá trị.

**Bản `.env.bak` vẫn chứa mọi giá trị dạng chữ thường**: hãy xóa nó khi mọi thứ đã chạy đúng. Sau đó khởi động lại `tradingagents ui` hoặc bot đang chạy.

Những thứ ở lại trong `.env`:

- Tên không thuộc danh sách cài đặt, dòng chú thích và dòng để trống.
- Giá trị không hợp lệ hoặc có ký tự xuống dòng.
- `TRADINGAGENTS_DATA_DIR`, vì `docker-compose.yml` đọc thẳng từ `.env`.
- Cài đặt được dòng khác còn ở lại tham chiếu dạng `${TÊN}`.
- Cài đặt mà `.env.enterprise` cũng đặt giá trị (nếu chuyển, giá trị ở đó sẽ được dùng thay).

**Docker vẫn cần `.env`**: container lấy cài đặt từ `.env` và không thấy các giá trị đã chuyển vào kho. Nếu chạy bằng Docker thì giữ các khóa container cần trong `.env`.

## 4. Phân tích sâu một mã

Market Analyst đọc thêm dòng tiền và cung cầu của mã Việt Nam qua `get_order_flow`: tỷ lệ mua chủ động, diễn biến 15 phút, dòng ròng theo nhóm nhà đầu tư, khối ngoại, lệnh lớn, vùng giá giao dịch nhiều, giá bình quân, sổ lệnh trong phiên và thỏa thuận. Dùng các số có ngày để xác nhận hoặc phản bác xu hướng; một phiên đơn lẻ không phải xu hướng. Với ngày quá khứ, chỉ dùng dữ liệu đã lưu trong `market.db`, không hỏi TCBS ngày hôm nay. Trong phiên, số liệu là tạm tính, chưa phải số cuối ngày. Khi chưa có dữ liệu, analyst nêu rõ và tiếp tục mà không ước tính. Lượt đầu cho một mã có thể cần thêm tới hàng chục request, ước tính thêm vài giây đến vài chục giây tùy số lệnh khớp; dữ liệu đã lưu thì không cần request lại.

```bash
tradingagents                                                        # menu tương tác
tradingagents --ticker TCB.VN --date 2026-10-26                      # không hỏi gì nếu .env đủ
tradingagents --ticker TCB.VN --date 2026-10-26 --portfolio tcbs     # agent biết vị thế và tiền mặt thật
tradingagents --ticker TCB.VN --date 2026-10-26 --analysts market,news,fundamentals   # bỏ Sentiment
tradingagents --ticker VN30F1M --date 2026-10-26                     # hợp đồng tương lai VN30, tự nhận diện
tradingagents --ticker NVDA --date 2026-10-24                        # cổ phiếu Mỹ vẫn chạy như cũ
```

Cờ thường dùng:

| Cờ | Ý nghĩa |
|---|---|
| `--ticker` | Mã. Việt Nam ghi `FPT.VN`; `FPT` trần cũng được khi TCBS đã đăng nhập |
| `--date` | Ngày phân tích, YYYY-MM-DD. Ngày quá khứ sẽ tự ẩn dữ liệu chưa công bố lúc đó |
| `--analysts` | `market,social,news,fundamentals`; `social` là Sentiment Analyst |
| `--portfolio` | `tcbs` hoặc file JSON `{"cash":..., "currency":"VND", "positions":[{"ticker":"TCB","quantity":276,"average_price":34379}]}` |
| `--save/--no-save`, `--show/--no-show` | Lưu báo cáo, hiện báo cáo cuối run |
| `--html/--no-html`, `--pdf/--no-pdf` | Trang HTML và bản PDF (PDF in từ HTML bằng Chrome hoặc WeasyPrint) |
| `--checkpoint` | Lưu tiến độ để chạy tiếp nếu gián đoạn |

Hợp đồng tương lai: `VN30F1M`, `VN30F2M` (tháng gần, tháng kế), `VN30F1Q`, `VN30F2Q` (quý), hoặc `VN30F2611`. Rating Sell nghĩa là short.

### Báo cáo được lưu ở đâu

`~/.tradingagents/results/reports/<MÃ>_<thời gian>/`:

- `complete_report.md`, `complete_report.html`, `complete_report.pdf`
- từng mục trong thư mục con theo analyst

Mọi lượt chạy (kể cả khi không chọn lưu, và backtest) đều ghi báo cáo cuối dạng `.md` vào một thư mục phẳng `~/.tradingagents/final_reports/`, tên `<MÃ>_<YYYY-MM-DD>_<HH-MM-SS>.md` theo lúc tạo (ví dụ `TCX.VN_2026-10-29_10-13-02.md`). File HTML và PDF chỉ nằm ở thư mục báo cáo ở trên để xem. Chỉ thêm, không ghi đè hay xoá. Đổi chỗ bằng `TRADINGAGENTS_FINAL_REPORTS_DIR`.

Lượt phân tích sau của cùng mã đọc lại thư mục này:

- **Lịch sử nhận định**: 5 ngày phân tích gần nhất trước ngày đang phân tích (mỗi ngày lấy báo cáo mới nhất), gồm rating, tóm tắt của Portfolio Manager, và khi đã chấm thì lợi nhuận thực tế cùng bài học từ memory log. Đọc thẳng từ file, không cần DocGraph. Bull, Bear, Trader, ba Risk Analyst, Research Manager và Portfolio Manager đều nhận, và được yêu cầu nói rõ hôm nay khác lần trước ở đâu.
- **Đoạn liên quan** từ DocGraph (cần `TRADINGAGENTS_DOCGRAPH_URL` và watcher trỏ vào thư mục này): Bull, Bear, Research Manager và Portfolio Manager nhận thêm.

Chỉ báo cáo có ngày phân tích trước ngày đang phân tích mới được đọc, nên backtest không thấy dữ liệu tương lai.

Mục **V. Portfolio Manager Decision** là kết luận cuối cùng. Rating theo thang Strong Buy, Overweight, Hold, Underweight, Strong Sell.

---

## 5. Backtest pipeline agent

```bash
tradingagents backtest FPT.VN,TCB.VN --start 2026-09-01 --end 2026-10-20 --every 7
tradingagents backtest VN30F1M --start 2026-09-01 --end 2026-10-20 --asset-type futures
tradingagents backtest FPT.VN --start ... --end ... --run-id <id>    # chạy tiếp lưới dở
```

Mỗi ô là một lượt phân tích đầy đủ, tốn token. Kết quả chấm sau 5 phiên so với ETF VN30, ghi vào memory log `~/.tradingagents/memory/trading_memory.md` và được Portfolio Manager đọc ở các lần sau. Với mã Việt Nam, tin tức và diễn đàn chỉ có vài ngày gần nhất nên backtest lùi xa thiếu hai analyst.

---

## 6. Nguồn dữ liệu theo loại

| Dữ liệu | Mã Việt Nam | Mã Mỹ |
|---|---|---|
| Giá, chỉ báo | TCBS, rồi vnstock, rồi Yahoo; chỉ báo do vnstock_quant tính nếu có cài, không thì stockstats | Yahoo |
| Quote trong phiên, room ngoại | TCBS | |
| Báo cáo tài chính, P/E, P/B, EPS, ROE | vnstock (cần `VNSTOCK_API_KEY`); chỉ số do vnstock_quant tính (không có thì tự tính) từ báo cáo đã nộp, số cổ phiếu và giá TCBS, kèm số Yahoo để đối chiếu | SEC EDGAR, rồi Yahoo |
| Tin doanh nghiệp | Trang tin theo mã của CafeF (bài báo và công bố thông tin, lùi được vài tháng), rồi RSS CafeF, Vietstock, VnEconomy, VnExpress, VTV, Thanh Niên, Tuổi Trẻ | Yahoo |
| Nhận định thị trường | RSS Vietstock: Nhận định thị trường, Phân tích kỹ thuật, Ý kiến chuyên gia | |
| Báo cáo công ty chứng khoán | PDF bạn tự tải hoặc link trong email, qua `research-ingest` | |
| Thị trường thế giới trong `morning` và `rank` | Yahoo | |
| Nến 1 phút, chỉ số VN-Index/VN30 | vnstock | |
| Lưu trữ nến 1 phút, từng lệnh khớp, cung cầu, khối ngoại, room và thỏa thuận (`collect`) | TCBS | |
| Dòng tiền và cung cầu cho Market Analyst (`get_order_flow`) | TCBS và `market.db`; ngày quá khứ chỉ đọc dữ liệu đã lưu | |
| Lệnh khớp thật, số dư | TCBS | |
| Tin toàn cầu | Yahoo | Yahoo |
| Tâm lý nhà đầu tư | Diễn đàn F319 (newf319.com) | StockTwits, Reddit |
| Vĩ mô | World Bank (`vn_cpi`, `vn_gdp_growth`, `vn_lending_rate`, ...) và FRED | FRED |
| Thị trường dự đoán | Polymarket, chỉ khi ngày phân tích là hôm nay | |

---

## 7. Lỗi hay gặp

| Thông báo | Nguyên nhân và cách xử lý |
|---|---|
| `Not signed in to TCBS` | Token hết hạn (sống 24 giờ), chạy `tradingagents login tcbs` |
| `Se info not found` (806003) ở mọi tiểu khoản | TCBS đang xử lý ban đêm, khoảng từ nửa đêm; thử lại vào buổi sáng, hoặc dùng file JSON danh mục |
| `TCBS could not list VN30: ReadTimeout` | TCBS chậm một lần; lệnh tự lấy danh sách từ vnstock và chạy tiếp |
| `vnstock không lấy được chính sách máy khách` | Chỉ là cảnh báo; vnstock dùng bản đã lưu trên máy |
| `Vietstock ... feed failed: HTTPError` | Một feed tạm lỗi; lệnh bỏ qua feed đó và chạy tiếp với các nguồn khác |
| `market.equity.odd_lot không thuộc quyền` | Dữ liệu bảng lô lẻ cần gói vnstock trả phí |
| `the session is still trading` khi chạy `collect` | Chạy lại sau 15:00 |
| `TCBS refused ... waiting 5s` khi chạy `collect` | TCBS chậm hoặc từ chối một lần; lệnh tự thử lại |
| `Đã dừng vì TCBS từ chối` khi chạy `collect` | Thử lại sau, lệnh làm tiếp từ chỗ dừng. Nếu lặp lại nhiều, giảm `--rate` |
| Lệnh `evening` đứng yên một lúc | Đang chấm 30 mã, khoảng 1,5–2 phút; xem tiến độ ở dòng trạng thái |
| `không thuộc quyền của cấp Khách` / `Cộng đồng` | vnstock thiếu key hoặc tính năng thuộc hạng Sponsor; điền `VNSTOCK_API_KEY` |
| `FRED_API_KEY environment variable is not set` | Điền key FRED vào `.env` |
| Polymarket bị chặn | Ngày phân tích trong quá khứ; chạy với ngày hôm nay |
| StockTwits HTTPError, Reddit refused | Nguồn Mỹ không có mã Việt Nam và bị chặn mạng; mã `.VN` đã tự dùng F319 |
| `PDF report not written` | Cài Google Chrome hoặc `pip install weasyprint` |
| `no score: too few factors` trong `screen` | Mã thiếu dữ liệu giá hoặc báo cáo; không phải lỗi |
| `Một tiến trình khác đang giữ kết nối TCBS` | Đã có `stream` hoặc `ui` chạy trên máy này; dùng tiến trình đó hoặc dừng nó |
| `Chưa đăng nhập TCBS` / `TCBS không nhận phiên đăng nhập` khi chạy `stream` | Chạy `tradingagents login tcbs`; luồng tự nối lại. Kiểm tra cả biến `TCBS_TOKEN` |
| `Mất kết nối ... đang nối lại` | Mạng hoặc TCBS ngắt; tự nối lại, đoạn mất để trống |
| `Không đọc được rổ` / `Không đọc được tài khoản` | TCBS không trả lời; luồng tự thử lại (rổ mỗi phút, tài khoản mỗi 10 phút) |
| `Hôm nay không có giao dịch (ngày nghỉ)` | Không nhận được gì của hôm nay; nếu thật ra có phiên thì khởi động lại lệnh |
| `Luồng dữ liệu TCBS không chạy được` / `đã dừng` trong `ui` | Giao diện vẫn chạy; xem lỗi ghi kèm rồi khởi động lại `ui` |
| `Storing the stream failed` | `market.db` đang bị khóa lâu hoặc đĩa đầy; dòng chưa ghi được giữ trong bộ nhớ và ghi lại sau, đừng tắt lệnh trước khi thấy `Đã ghi lại được` |

---

## 7b. Theo dõi bằng Lookout

Khi máy có cài `lookout` (SDK của Lookout), mỗi lần chạy `rank`, `morning`, `evening`, `scan`,
`research-ingest` hay phân tích một mã hiện thành một run riêng trên Lookout, mang đúng tên lệnh. Mọi lần
gọi model của lần chạy đó (kèm token và chi phí) nằm bên dưới run, cùng các bước lấy dữ liệu dưới dạng
`tool.*`: `tool.screen`, `tool.listing_metrics`, `tool.index_bars`, `tool.world_markets`, `tool.news`,
`tool.market_views`, `tool.recall`, `tool.prior_calls`, `tool.broker_views`, `tool.overnight_news`,
`tool.market_commentary`, `tool.quotes` (tham số, thời gian, lỗi và 2.000 ký tự đầu của kết quả). Phân tích
sâu chạy trong `morning` hay `rank` nằm dưới run của lệnh đó. `scan` chỉ thành một run khi có `--review`
(lần quét có gọi model); các lần quét 2 phút của giao diện web không tạo run. Bảng bên trái của run
hiện input (tham số của lệnh: rổ, ngày, tuỳ chọn; config và danh mục chỉ ghi tên kiểu) và output (2.000 ký tự
đầu của kết quả); `scan --review` và phân tích một mã qua giao diện web chưa ghi phần này. Collector đọc ở `LOOKOUT_ENDPOINT` (mặc định `http://127.0.0.1:4318`).

Không cài Lookout, hoặc collector không chạy, thì các lệnh chạy như cũ, chỉ không có trace.

## 8. Kiểm tra mã nguồn

```bash
.venv/bin/python -m pytest -q          # toàn bộ test, không cần mạng
uvx ruff check .                       # lint
.venv/bin/python scripts/codegraph.py  # cập nhật sơ đồ code trong docs/codegraph sau khi sửa code
```
