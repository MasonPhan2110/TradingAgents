# Bàn giao: giao diện web TradingAgents

Cập nhật: 23/12/2026 · Nhánh `vn-market` · Giao diện 5 phần đã commit; màn "Kết quả" đã làm, đã commit

## Mở lại ở phiên Claude mới

Dán câu sau:

> Đọc `docs/superpowers/HANDOFF.md` (mục "Thiết kế lại giao diện"). Cả 5 phần của giao diện và màn "Kết quả" đã làm xong, đã commit. Hỏi tôi muốn làm gì tiếp; việc nhỏ còn lại nằm ở các mục "Còn nhỏ, chưa sửa".

Các skill của superpowers 5.0.7 đã cài và bật, nhưng có thể không hiện trong danh sách skill của phiên. Khi đó, đọc trực tiếp các file sau:

- `~/.claude/plugins/cache/superpowers-marketplace/superpowers/5.0.7/skills/brainstorming/SKILL.md` (kèm `visual-companion.md`)
- `.../skills/writing-plans/SKILL.md`
- `.../skills/subagent-driven-development/SKILL.md` (kèm `implementer-prompt.md`, `spec-reviewer-prompt.md`, `code-quality-reviewer-prompt.md`)

## Thiết kế lại giao diện

Đã làm xong cả 5 phần; thay cho các màn của dự án con B–G bên dưới. Thiết kế: `docs/design/`. Spec phần 1: `docs/superpowers/specs/2026-12-22-ui-redesign-1-shell-design.md`. Plan phần 1: `docs/superpowers/plans/2026-12-22-ui-redesign-1-shell.md`.

| Phần | Nội dung | Trạng thái |
|---|---|---|
| 1 | Nền và khung | xong, đã push |
| 2 | Hôm nay + Chi tiết một mã, bỏ Văn phòng AI và Dashboard | xong, đã push |
| 3 | Tài khoản | xong, đã commit |
| 4 | Tác vụ và hệ thống, màn chạy | xong, đã commit |
| 5 | Báo cáo + Backtest | đã làm, đã commit |

- `/api/status` là chỗ đọc dùng chung duy nhất của khung (ngày, phiên, giá, TCBS, KILL, quét, lệnh đang chạy).
- `StatusProvider` (`ui/src/status.tsx`) là nơi duy nhất gọi nó, 10 giây một lần; màn nào cần thì dùng `useStatus()`.
- `ui/src/statusText.ts` giữ toàn bộ chữ và quy tắc của dòng đầu màn, băng báo và dải lệnh.
- **Sự cố 22/12/2026:** test đăng nhập TCBS gọi `_share_to_vnstock` thật, ghi token giả vào keyring của vnstock, rồi `tcbs.token()` chép sang `~/.tradingagents/tcbs-auth.json` và làm mất `api_key`. Đã chặn trong `tests/conftest.py`. Cần đăng nhập lại bằng `tradingagents login tcbs`.
- **Đã sửa (duyệt 22/12/2026):** `tcbs.token()` giữ `api_key` và các trường khác khi chép token mới hơn từ vnstock.

### Phần 2: đã làm, đã push

Spec `specs/2026-12-22-ui-redesign-2-today-design.md`, plan `plans/2026-12-22-ui-redesign-2-today.md`, sổ ghi `.superpowers/sdd/2026-12-22-ui-redesign-2-today/progress.md`.

- **File mới:** `ui/src/today.ts` (mọi chữ và quy tắc của hai màn), `TodayScreen.tsx` (không đặt là `Today.tsx`: trùng tên với `today.ts` trên ổ đĩa không phân biệt hoa thường), `TodaySide.tsx`, `AfterSession.tsx`, `Ruler.tsx`, `CopyCommand.tsx`; `Chart.tsx` là màn Chi tiết một mã. Đã bỏ Dashboard, Văn phòng AI, `/api/office`. Địa chỉ cũ chuyển hướng bằng `redirectOf` trong `nav.ts`.
- **Phần sau phải giữ:**
  - "Mã này có việc gì" và "mức cắt lỗ nào" chỉ có một quy tắc: `scan.todo` và `scan.stop_of` (lần xem lại từ `daily.latest_review`). Máy quét và `views` cùng gọi; màn mới (Tài khoản) không tự tính lại.
  - Trang không tự tính số: chữ nằm ở `today.ts`, số lấy từ tile của máy chủ: `todo`, `target`, `review`, `order`, `waiting_for`, `stop`, `session_stop` (câu "đóng cửa dưới cắt lỗ"), `plan_stop` (câu "đừng mua theo"), `take_profit`, `shares`, `available`, `settling`, `value`, `unrealized`, `unrealized_pct`, `day`, `at_stop`. API chỉ thêm trường; trang phải chịu được máy chủ cũ.
  - Mua khi giá ở hoặc dưới `plan_stop` được gửi là `todo: "wait"`, `waiting_for: {"kind": "stop"}`, nên không tính là việc.
  - Câu về phiên ATC theo đồng hồ (14:15, 14:30, 14:45).
  - **Một bản xếp hạng nhận diện bằng tên file** (`Watch.ranking`), ghi vào nhật ký ở `scans.ranking`, `evening.plan.ranking`, `morning.ranking`. Số nào tính từ kế hoạch (mục tiêu, đợt đã đạt, tỷ trọng, tín hiệu xếp hạng lại, lệnh sáng) chỉ dùng khi `views._same_ranking` đúng. Bản ghi cũ không có tên thì so theo ngày, và chỉ khi ngày đó có đúng một bản xếp hạng.
  - **`/api/events` gửi lại số khi `views.signature` đổi**: `loop.version`, ngày, phiên, giờ sửa mới nhất của nhật ký và xếp hạng của rổ. Màn mới không cần tự hỏi lại; dữ liệu nằm ngoài các file đó thì phải thêm vào `signature`.
- **Còn nhỏ, chưa sửa:**
  - `todo` bán cả mã ngoài kế hoạch chiếm dưới 0,5% vốn, còn `rank.rebalance` để yên.
  - Ngưỡng lệch tỷ trọng là từ 0,5 điểm % trở lên (như `rebalance`), spec ghi "quá 0,5".
  - `chart.kind` và `chart.as_of` có thể ghi hai ngày khác nhau khi chỉ sổ hôm nay có giá (trang không dùng `as_of`); tile dùng điểm quét cuối còn nến dùng bar đã thu thập; độ rộng đọc cả bản `evening` chạy sớm (có ghi ngày); mã chưa nắm giữ lấy giá đóng cửa từ `market.db` nên có thể mới hơn ngày ở dòng đầu màn (đều ghi ngày).
  - Mỗi lần dựng `overview` đọc cả nhật ký; vài trăm ngày thì nên có cache. Một lần quét đẩy 2–3 bản `overview`.
  - Phiên sau ngày lễ không hiện phần trăm trên biểu đồ (chưa biết ngày lễ); build còn cảnh báo chunk trên 500 kB.
  - CSS cũ của các màn đã bỏ từ trước (`.alerts-screen`, `.run-panel`…) vẫn còn trong `styles.css`.

### Phần 3: đã làm, đã commit

Spec `specs/2026-12-23-ui-redesign-3-account-design.md`, plan `plans/2026-12-23-ui-redesign-3-account.md`, sổ ghi `.superpowers/sdd/2026-12-23-ui-redesign-3-account/progress.md`.

- **File mới:** `ui/src/accountModel.ts` (chữ và quy tắc; không đặt là `account.ts`: trùng `Account.tsx` trên ổ đĩa không phân biệt hoa thường), `useAccount.ts` (số thật và số giả định giữ riêng, đọc cùng lúc), `Distances.tsx`, `PriceScale.tsx`. `pnl.table` có thêm tổng `at_stop`.
- **Phải giữ:** băng báo giả định phụ thuộc vào `moves`, không phụ thuộc câu trả lời của máy chủ; nhãn ngày chỉ lấy từ `dayLabel`; thứ tự mã trên thước theo số thật.
- **Còn nhỏ, chưa sửa:** màn Hôm nay hiện lãi/lỗ 0 thay vì "—" khi không mã nào có giá vốn, và chưa nói kết quả ngày thiếu mã mới mua; màn Hôm nay vẫn hiện tỷ trọng tính trên tổng chưa đủ khi thiếu giá một mã; `PriceScale` và `Ruler` có vài dòng gần giống nhau; sau khi build lại, trình duyệt có thể giữ `index.html` cũ một lúc (máy chủ không gửi `Cache-Control`), tải lại trang là hết.
- **Kho GitHub là công khai:** test, tài liệu và ảnh mới chỉ dùng số giả (`held` trong `fixtures.ts`). Một số test và tài liệu cũ từ tháng 11 vẫn có số thật.

### Phần 4: đã làm, đã commit

Spec `specs/2026-12-23-ui-redesign-4-tasks-design.md`, plan `plans/2026-12-23-ui-redesign-4-tasks.md`, sổ ghi `.superpowers/sdd/2026-12-23-ui-redesign-4-tasks/progress.md`.

- **File mới:** `tradingagents/ui/progress.py` (tiến độ agent, bước, mã); `ui/src/tasksModel.ts`, `TasksScreen.tsx`, `Confirm.tsx`; `runModel.ts`, `useRun.ts`, `RunScreen.tsx`, `OfficeFloor.tsx`, `StateIcon.tsx`; `Reports.tsx` (tách nguyên từ `Control.tsx`, phần 5 đã thay). Đã bỏ `Control`, `StatusBar`, `TopbarInfo`.
- **Phải giữ:**
  - Bước của báo cáo nhận từ chuỗi `say(...)` trong `daily.py`, so bằng tiền tố. Đổi câu ở đó thì đổi cả `progress.py`; có test chạy `daily` thật với fake để bắt lỗi này.
  - Trạng thái agent suy từ state của graph (`count`, các `*_history`), qua `run_analysis(on_state=)`. Lỗi hiển thị tiến độ chỉ ghi log, không làm hỏng lệnh.
  - Quy tắc "được thu thập chưa" chỉ ở `views.collect_gate`.
  - `/api/run/log` trả `{at, text, note}`; `note` là dòng hiện trong log gọn.
  - `POST /api/run/*` chỉ nhận yêu cầu từ chính trang (so Origin với Host, người dùng duyệt 23/12/2026). Vì vậy bấm chạy lệnh dưới `npm run dev` bị 403; dùng bản build.
  - Mọi dòng log và lỗi của lệnh đi qua `settings_store.redact_ids` (che số tài khoản); chữ của agent chỉ qua `redact` để không che nhầm số liệu.
- **Còn nhỏ, chưa sửa:** nhiều lần thu thập từ terminal trong một ngày gộp thành một dòng hoạt động; phân tích nối tiếp từ checkpoint gộp các lượt cũ thành một đoạn; chạy lại báo cáo cùng tên thì bản đang mở ở Báo cáo chưa tự đổi.

### Phần 5: đã làm, đã commit

Spec `specs/2026-12-23-ui-redesign-5-reports-backtest-design.md`, plan `plans/2026-12-23-ui-redesign-5-reports-backtest.md`, sổ ghi `.superpowers/sdd/2026-12-23-ui-redesign-5-reports-backtest/progress.md`.

- **File mới:** `tradingagents/ui/backtest.py` (thay `replay.py`); `ui/src/backtestModel.ts`, `BacktestScreen.tsx` (thay `Replay.tsx`); `reportsModel.ts` (tên tiếng Việt, tìm, dựng HTML và mục lục), `ReportsScreen.tsx`, `ReportReader.tsx` (thay `Reports.tsx`). Đã bỏ `/api/replay/*`, sự kiện `replay` và `/api/reports/{name}/tree`.
- **Phải giữ:**
  - Backtest chỉ dùng thứ đã có trước 08:30 của phiên: `rank.watch(now=)` và `paper.place(now=)`. Không truyền `now` thì chạy như cũ. Không thay đồng hồ chung `rank.hanoi_now`.
  - `POST /api/backtest` tính hết các phiên một lần, trong thư mục tạm; phát, tua, dừng đều ở trang.
  - Báo cáo có chữ do model và báo chí viết: HTML đi ra trang chỉ qua `reportsModel.render`, nơi mọi thẻ HTML thành chữ và liên kết theo danh sách cho phép.
  - Số La Mã ở `##` là dấu hiệu tiêu đề của chương trình; mục lục dựa vào đó để bỏ qua tiêu đề của model. Đổi tên phần hoặc tên agent trong `rank.py`, `reporting.py` thì đổi cả bảng tên trong `reportsModel.ts`.
  - Địa chỉ `#/reports?filter=&report=&file=` là trạng thái của màn; bấm mục lục không đổi địa chỉ.
- **Còn nhỏ, chưa sửa:** `rank.settle` ghi file không nguyên tử (có từ trước); yêu cầu backtest không bao giờ trả lời thì nút chạy bị khóa tới khi tải lại trang; phần nào của xếp hạng quá ngắn thì nằm thẳng trong `_index.md` nên không có trong danh sách file (chưa gặp trên dữ liệu thật).

### Màn "Kết quả": đã làm, đã commit

Spec `specs/2026-12-23-results-screen-design.md`, plan `plans/2026-12-23-results-screen.md`, sổ ghi `.superpowers/sdd/2026-12-23-results-screen/progress.md`.

- **File mới:** `tradingagents/ui/measure.py` (đo và mức bằng chứng), `tradingagents/ui/results.py` (tính, lưu, `GET`/`POST /api/results`); `ui/src/resultsModel.ts`, `ResultsScreen.tsx`, `ResultsDetail.tsx`, `ResultsParts.tsx`. `rank.holdings_at` tách từ `rank.watch`.
- **Phải giữ:**
  - Mọi con số, câu trả lời ngắn và mức bằng chứng do máy chủ gửi; trang chỉ hiển thị. Tiêu đề và câu trả lời không được mâu thuẫn với số hay với mức bằng chứng.
  - Mức cắt lỗ ghi theo giá lúc đó, còn giá vnstock đã điều chỉnh cổ tức: đổi mức theo tỷ lệ với giá đã thu thập, ưu tiên bảng từng lệnh khớp vì nến 1 phút cũ có thể bị ghi đè bằng giá đã điều chỉnh.
  - Ngưỡng 10 đợt tách biệt và 2,8 lần sai số chuẩn không được hạ để có kết luận sớm. Các đợt vẫn chồng nhau một phần, nên 2,3 cho khoảng 10% kết luận do may rủi (mô phỏng); 2,8 đưa về khoảng 5%.
  - Báo cáo của bản xếp hạng được lưu ngay trước file xếp hạng (cho lệch tối đa 60 giây); không khớp rõ một bản thì ẩn nút.
- **Còn nhỏ, chưa sửa:** bấm chạy một lệnh khác trong lúc đang tính kết quả thì không bị chặn (chiều ngược lại có chặn); mã đã chia cổ tức mà không có giá thu thập vào hoặc trước ngày ghi mức thì mức không được đổi, có thể báo thủng sai; chép lại file xếp hạng làm đổi giờ file thì câu 3 mất mức cắt lỗ của bản đó mà không báo.

### Việc còn lại

- **Màn Cài đặt** (`#/settings`, PR #1) đã gộp vào khung mới: mục thứ 7 của menu (không có trên điện thoại), nội dung giữ như cũ, chưa thiết kế lại.

## Quy ước đã chốt (giữ nguyên cho các dự án con sau)

- **Commit:** chỉ khi người dùng yêu cầu, ghi đè quy trình superpowers. Spec và plan cũng không tự commit.
- **Worktree:** không dùng, làm trực tiếp trên `vn-market`.
- **Không đụng vào việc riêng của người dùng chưa commit:** `tradingagents/llm_clients/`, phần `services` (`services.py`, `tests/test_services.py`, các lệnh `up`/`down`/`status` trong `cli/main.py`, `.env.example`, `default_config.py`).
- **Model cho từng bước:**

  | Bước | Model |
  |---|---|
  | Brainstorm, viết spec và plan | phiên chính (Opus) |
  | Task máy móc, 1–2 file | Haiku |
  | Task tích hợp nhiều file | Sonnet |
  | Review spec, review chất lượng, review cuối | Opus |

- **Mỗi task phải qua 2 lượt review theo thứ tự:** đúng spec trước, chất lượng code sau. Lỗi Critical hoặc Important phải sửa rồi review lại.
- **Bước "đỏ" của TDD:** nếu subagent bỏ qua bước test hỏng trước, reviewer phải tự kiểm chứng bằng cách tạm bỏ phần code mới, thấy test hỏng, rồi khôi phục.
- **Xong mỗi dự án con:** chạy thật một lần trên `results_dir` tạm, gồm bản sao `logs/journal/VN30` và `logs/rankings`. TCBS thật nhưng chỉ đọc. Xem giao diện bằng Chrome, đối chiếu số liệu với `tradingagents portfolio`, và kiểm tra hash nhật ký thật không đổi.
- **Visual companion của brainstorming:** chạy bằng `.../skills/brainstorming/scripts/start-server.sh --project-dir <repo>`. Mockup lưu ở `.superpowers/` (đã có trong gitignore).

## Dự án A: đã xong

- **Spec:** `docs/superpowers/specs/2026-11-09-ui-foundation-design.md`
- **Plan:** `docs/superpowers/plans/2026-11-09-ui-foundation.md`. Code trong plan đã được sửa thêm qua các lượt review; code trong cây làm việc mới là bản đúng.
- **Chạy:** `uv pip install --python .venv/bin/python -e ".[ui]"`, sau đó `cd ui && npm install && npm run build`, rồi `tradingagents ui --open` (http://127.0.0.1:8700). Hướng dẫn cho người dùng ở mục 3m của `HUONG_DAN.md`.

### Đã làm
- **Backend:** thư mục `tradingagents/ui/`.
  - `scanloop.py`: chạy `scan.run` mỗi 2 phút trong phiên, không có review; đọc tài khoản một lần mỗi lần quét; `LoopState` được thay nguyên khối, nên chỉ đọc `loop.state` một lần mỗi lần dựng dữ liệu; che định danh tài khoản trong thông báo lỗi.
  - `views.py`: dữ liệu cho từng màn; mỗi giá có `kind` là `live`, `last` hoặc `close`, kèm `as_of`.
  - `pnl.py`: tính lãi lỗ và "giả sử giá thay đổi".
  - `app.py`: các route GET, SSE, `TrustedHostMiddleware`, phục vụ `ui/dist`.
- **Sửa ở code sẵn có:**
  - `scan.py`: thêm `Scan.quotes`, `scans.points` và ngày của nến chỉ số; phần gộp chạy trong khóa, điểm giá được sắp theo giờ, lần quét đến muộn không ghi đè trạng thái mới hơn.
  - `daily.update_top`, `tcbs.portfolio_from_book`.
  - Lệnh `ui` trong `cli/main.py` (`timeout_graceful_shutdown=2`, trình duyệt mở sau 1 giây).
  - Extra `ui` trong `pyproject.toml`.
  - Fixture `_no_tcbs_sign_in` trong `tests/conftest.py`.
- **Frontend:** thư mục `ui/` (React 19, Vite 8, TS 7, Vitest 5, lightweight-charts 5). Có 3 màn: Tổng quan (bố cục B, chart nhỏ, cột cảnh báo), Tài khoản (bảng "giả sử" có nhãn GIẢ ĐỊNH, tự làm mới 120 giây khi không đặt giả định) và Trạng thái.
- **Kiểm tra lần cuối:** 1892 test Python đạt; ruff chỉ còn 5 lỗi cũ; 41 test Vitest đạt; build thành công; `codegraph --check` sạch.
- **Chạy thật lúc 13:44–13:50 ngày 09/11:**
  - số liệu khớp với `tradingagents portfolio`;
  - quét đúng nhịp 2 phút và server đẩy dữ liệu sau mỗi lần quét;
  - "giả sử giá thay đổi" tính đúng;
  - request với tên máy lạ bị chặn (400);
  - Ctrl+C khi tab đang mở thì thoát sau 3 giây.

### Còn mở trong dự án A (nhỏ)
- Ngày lễ chưa được kiểm chứng thật. Cần xem khi đó TCBS có còn hiện `totalVol` của phiên trước không; nếu còn, vòng quét sẽ chạy cả ngày (`scanloop._no_session`).
- Các mã chỉ có trong kế hoạch chưa hiện % thay đổi trong ngày, vì chart nhỏ không có `ref`. Có thể lấy từ `quotes`.
- Test thứ tự cảnh báo trong `test_scan.py` chưa thực sự bắt được lỗi: hai lần quét cùng ra một cảnh báo.
- Khi tắt bằng Ctrl+C, log có một dòng traceback `CancelledError`. Vô hại nhưng trông đáng ngại.
- Chart nhỏ chỉ đổi màu theo chế độ sáng/tối ở lần đẩy dữ liệu kế tiếp.
- Spec ghi "Sau phiên: ưu tiên nến 1 phút", nhưng code hiện ưu tiên điểm quét trong ngày. Cần chọn một cách và ghi vào spec.

## Dự án B: chưa commit, chưa chạy thật

- **Spec:** `docs/superpowers/specs/2026-11-10-chart-screen-design.md`
- **Plan:** `docs/superpowers/plans/2026-11-10-chart-screen.md`
- **SDD ledger:** `.superpowers/sdd/2026-11-10-chart-screen/progress.md`

### Đã làm
- **Backend:**
  - `collect.daily_bars(db_path, symbols)`: gộp `bars_1m` thành nến ngày bằng SQL.
  - `views.chart(config, basket, symbol, loop, now, tf, days)`: nến ngày, nến hôm nay (ưu tiên `bars_1m`, rồi `scans.points`), mức giá, lệnh khớp thật và giả lập, cảnh báo. Trả `None` nếu mã không nằm trong kế hoạch hoặc danh mục.
  - `app.py`: route `GET /api/chart/{symbol}?tf=&days=` (200 hoặc 404). SSE `/api/events?symbol=` gửi thêm `event: chart` cạnh `event: overview`; không có `?symbol=` thì chỉ `overview` (tương thích ngược).
- **Frontend:**
  - Types `Candle`, `TradeMarker`, `Level`, `ChartData` và hàm `getChart()` trong `api.ts`.
  - `Chart.tsx`: nến (lightweight-charts v5 `CandlestickSeries`), mức giá (price lines), lệnh khớp (markers), cảnh báo, SSE cập nhật nến hôm nay qua `series.update()` (không dựng lại chart). Back link `← Tổng quan`.
  - `App.tsx`: route `#/chart/[A-Z0-9]+`. `Overview.tsx`: bấm vào ô mã mở chart.
  - Fixture `chartData` trong `fixtures.ts`.
- **Tests:** 33 test `test_ui_views.py`, 20 test `test_ui_app.py`, 56 test Vitest (7 file). Edge cases: odd-lot marker, paper-only symbol, no market.db, SSE backward compat.
- **Docs:** mục 3m `HUONG_DAN.md` cập nhật, `codegraph` cập nhật.

### Còn mở trong dự án B (nhỏ)
- `tf="1m"` chưa xây (backend `views.chart` chỉ trả `tf="day"`).
- Nến hôm nay từ scan points là nến gộp mỗi 2 phút, không phải nến 1 phút.
- `kind` không bao giờ trả `"last"`.
- SSE chart event không truyền `tf` từ client.
- Test chưa assert SSE → `series.update()` (chỉ assert cleanup).
- Chưa chạy thật trên Chrome.

## Dự án C: chưa commit, đã chạy thật

- **Spec:** `docs/superpowers/specs/2026-11-12-alerts-screen-design.md`
- **Plan:** `docs/superpowers/plans/2026-11-12-alerts-screen.md`

### Đã làm
- **Frontend:**
  - `Alerts.tsx`: màn `#/alerts` với `AlertsView` (pure) và `Alerts` (data-fetching). Lọc theo mức (action/watch/info toggle — tắt hết thì bật lại cả 3) và theo mã (chip). Bấm dòng cảnh báo mã → mở `#/chart/<symbol>`; chỉ số (VNINDEX, VN30…) không bấm được. SSE cập nhật giữ filter. Escape quay về Tổng quan.
  - `App.tsx`: route `#/alerts`, tab "Cảnh báo" trên nav.
  - `Overview.tsx`: link "Xem tất cả →" ở cột cảnh báo khi có alerts.
  - `styles.css`: CSS cho `.alerts-screen`, `.filter-bar`, `.level-toggle`, `.chip`, `.alert-row`, `.alert-badge`, `.see-all`.
- **Tests:** 11 test `Alerts.test.tsx`, 2 test `Overview.test.tsx`, 1 test `App.test.tsx`. Tổng 70 Vitest đạt, 1907 pytest đạt.
- **Docs:** mục 3m `HUONG_DAN.md` cập nhật.
- **Chạy thật:** nav → Cảnh báo, filter bar hiển thị đúng, link quay về Tổng quan hoạt động, chart bấm được.

### Còn mở trong dự án C (nhỏ)
- Chưa kiểm thật trong phiên (ngoài phiên → 0 cảnh báo).
- Chip mã chỉ hiện khi có dữ liệu alerts.

## Dự án D: chưa commit, chưa chạy thật

Đã được thay ở phần 5 của đợt làm lại giao diện: `ReplayEngine` và `/api/replay/*` không còn; nay là `tradingagents/ui/backtest.py` và `POST /api/backtest`.

- **Spec:** `docs/superpowers/specs/2026-11-12-replay-backtest-design.md`
- **Plan:** `docs/superpowers/plans/2026-11-12-replay-backtest.md`
- **SDD ledger:** `.superpowers/sdd/2026-11-12-replay-backtest/progress.md`

### Đã làm
- **Backend:**
  - `tradingagents/ui/replay.py`: `ReplayEngine` chạy trong background thread, đi qua từng phiên trong market.db. Mỗi phiên: `rank.watch` → `paper.place` (giá đóng hôm trước) → `paper.fill` (minute bars từ market.db). Paper state ở `results_dir/_replay` (temp), ranking đọc từ `results_dir` thật. VN30 benchmark từ vnstock (cache một lần). Data helpers: `_load_sessions`, `_db_minutes`, `_db_bar`, `_close_prices` (giá × 1000 VND factor).
  - `app.py`: 7 route replay (`GET /api/replay`, `POST start/pause/resume/speed/seek/stop`). SSE `event: replay` qua `_sse_with_replay` (chỉ khi replay engine có). Không replay → fallback sang `sse_stream` cũ (tương thích ngược).
- **Frontend:**
  - Types `ReplaySnapshot`, hàm `replayAction()` và `getReplay()` trong `api.ts`.
  - `Replay.tsx`: `ReplayView` (pure) với banner disclaimer, controls (start/pause/resume/stop, speed ×1–×100, progress), equity chart (lightweight-charts `LineSeries` — equity xanh vs VN30 mờ), stats row (vốn, tài sản, lãi/lỗ %, VN30 %, alpha, max DD), positions table, trades table. `Replay` (default) fetch + SSE `event: replay`.
  - `App.tsx`: route `#/replay`, tab "Backtest" trên nav.
  - `styles.css`: CSS cho `.replay-*`.
  - `test-setup.ts`: thêm `matchMedia` mock cho jsdom.
- **Tests:** 11 test `test_ui_replay.py` (data helpers + engine), 22 test `test_ui_app.py` (gồm 5 replay route), 74 Vitest (gồm 4 Replay). 1923 pytest đạt.
- **Docs:** mục 3m `HUONG_DAN.md` cập nhật, `codegraph` cập nhật.

### Còn mở trong dự án D (nhỏ)
- Chưa chạy thật trên Chrome với market.db thật.
- Seek giao diện (bấm vào progress bar) chưa xây — chỉ có API `POST /api/replay/seek`.
- `event: replay` SSE chưa test tích hợp (chỉ test route trả snapshot).
- `starting` status tồn tại rất ngắn (race window) — UI coi nó là "running".

## Dự án E: chưa commit, chưa chạy thật

- **Spec:** `docs/superpowers/specs/2026-11-12-run-buttons-design.md`
- **Plan:** `docs/superpowers/plans/2026-11-12-run-buttons.md`
- **SDD ledger:** `.superpowers/sdd/2026-11-12-run-buttons/progress.md`

### Đã làm
- **Backend:**
  - `tradingagents/ui/runner.py`: `CommandRunner` chạy một lệnh tại một thời điểm trong background thread. `COMMANDS = {"morning", "evening", "collect"}`. `start(command, config, basket)` → validate, check not running, launch thread. Collect lấy symbols từ `tcbs.list_symbols` + `rank.held_codes`.
  - `app.py`: `GET /api/run` (trạng thái), `POST /api/run/{command}` (400 nếu command lạ, 409 nếu đang chạy, 503 nếu không có runner).
- **Frontend:**
  - Types `RunStatus`, hàm `getRun()` và `postRun()` trong `api.ts`.
  - `Status.tsx`: thêm panel "Chạy lệnh" với 3 nút. Morning/evening cần `window.confirm`. Tất cả disabled khi đang chạy. Poll `/api/run` mỗi 2s khi running. Hiện "Xong lúc HH:MM" hoặc "Lỗi: …".
  - `styles.css`: CSS cho `.run-panel`, `.run-buttons`, `.run-status`.
- **Tests:** 6 test `test_ui_runner.py`, 26 test `test_ui_app.py` (gồm 4 run route), 81 Vitest (gồm 7 Status). 1933 pytest đạt.
- **Docs:** mục 3m `HUONG_DAN.md` cập nhật, `codegraph` cập nhật.

### Còn mở trong dự án E (nhỏ)
- Chưa chạy thật trên Chrome.
- Không truyền tham số cho lệnh (dùng config mặc định).
- Không streaming log — chỉ status.

## Dự án F: chưa commit, chưa chạy thật

- **Spec:** `docs/superpowers/specs/2026-11-12-reports-streaming-research-design.md`
- **Plan:** `docs/superpowers/plans/2026-11-12-reports-streaming-research.md`
- **SDD ledger:** `.superpowers/sdd/2026-11-12-reports-streaming-research/progress.md`

### Đã làm
- **Backend:**
  - `tradingagents/ui/runner.py`: mở rộng `CommandRunner` — thêm `_LogWriter(io.TextIOBase)` bắt stdout/stderr vào `deque(maxlen=500)`, `log(since)` trả log mới, `portfolio` param (default None; cli truyền "tcbs"), command `"research"` gọi `cli.run.run_analysis`, `_find_report()` tìm file `.md` mới nhất sau khi chạy xong.
  - `tradingagents/ui/reports.py` (mới): `report_type()`, `list_reports(config)`, `read_report(config, filename)` — traverse guard, glob `*.md`, sort newest first.
  - `app.py`: thêm `GET /api/run/log`, `POST /api/run/research`, `GET /api/reports`, `GET /api/reports/{filename}` (trước wildcard `/api/run/{command}`).
  - `cli/main.py`: `CommandRunner(portfolio="tcbs")`.
- **Frontend:**
  - `api.ts`: types `RunLog`, `Report`; hàm `getRunLog()`, `postResearch()`, `getReports()`, `getReportContent()`. `RunStatus` thêm `report`.
  - `Status.tsx`: log panel (auto-scroll, poll 1s khi running), research input + confirm, report link "Xem báo cáo" khi done.
  - `Reports.tsx` (mới): danh sách report bên trái (type badge, date, ticker/basket), markdown render bên phải (`marked` npm), filter chips (All/Morning/Evening/Ranking/Research). Route `#/reports`, tab "Báo cáo". URL param `?file=` auto-select.
  - `styles.css`: thêm `.run-log`, `.research-input`, `.reports-*`, `.report-*`, `.markdown-body`.
- **Tests:** 13 test `test_ui_runner.py`, 40 test `test_ui_app.py`, 6 test `test_ui_reports.py`, 91 Vitest (gồm 5 Reports, 11 Status, 4 App). 1955 pytest đạt.
- **Docs:** mục 3m `HUONG_DAN.md` cập nhật (Báo cáo, streaming log, research), `codegraph` cập nhật.

### Còn mở trong dự án F (nhỏ)
- Chưa chạy thật trên Chrome.
- `marked` render markdown nguyên bản, chưa sanitize HTML — an toàn vì chỉ 127.0.0.1 và nội dung do chính hệ thống tạo.
- Research chưa truyền `--portfolio` qua `run_analysis` flags (book truyền qua param).

## Dự án G: chưa commit, chưa chạy thật

- **Spec:** `docs/superpowers/specs/2026-11-12-ux-redesign-design.md`
- **Plan:** `docs/superpowers/plans/2026-11-12-ux-redesign.md`
- **SDD ledger:** `.superpowers/sdd/2026-11-12-ux-redesign/progress.md`

### Đã làm
- **Backend:**
  - `tcbs.py`: thêm `stored_api_key()` trả API key đã lưu từ lần sign-in trước.
  - `app.py`: thêm `GET /api/login/tcbs/ready` và `POST /api/login/tcbs` (nhập OTP, không lưu password trên browser).
  - `views.py`: tiles thêm `action`, `buy_on`, `entry_zone` từ ranking picks.
- **Frontend:**
  - Gộp 6 tab thành 3 màn: **Dashboard** (`#/`), **Điều khiển** (`#/control`), **Backtest** (`#/replay`).
  - `Dashboard.tsx`: summary cards, holdings table với cột "Mục tiêu hôm nay", alerts, market.
  - `Control.tsx`: TCBS OTP login banner, run buttons (Morning/Evening/Collect/Research), streaming log, report list với filter chips.
  - `StatusBar.tsx`: TCBS countdown/expiry, scan status, DocGraph, collect — ở cuối mỗi màn.
  - `App.tsx`: 3 tab, old hash redirects (`#/status` → `#/control`, `#/alerts` → `#/`, `#/reports` → `#/control`), `#/account` hidden route.
  - Xóa: `Overview.tsx`, `Status.tsx`, `Reports.tsx`, `Alerts.tsx` và tests tương ứng.
  - `api.ts`: thêm `postLogin()`, `getLoginReady()`, Tile mở rộng.
- **Tests:** 65 Vitest đạt (10 file), 1965 pytest đạt (1 pre-existing fail `test_vnnews`), build thành công.
- **Docs:** mục 3m `HUONG_DAN.md` cập nhật, `codegraph` cập nhật.

### Còn mở trong dự án G (nhỏ)
- Chưa chạy thật trên Chrome.
- Dashboard chưa có chart nhỏ (vẫn dùng link `#/chart/SYM`).
- `StatusBarView` chưa test auto-refresh (chỉ test pure view).

## Các dự án con tiếp theo

| # | Dự án con | Phụ thuộc | Ghi chú |
|---|---|---|---|
| **B** | ~~Màn chart đầy đủ~~ **Đã xong, đã commit** | A | Xem phần "Dự án B" ở trên |
| **C** | ~~Màn cảnh báo: lọc theo mã và mức, bấm mở chart~~ **Đã xong, đã commit** | A, B | Xem phần "Dự án C" ở dưới |
| **D** | ~~Bot trên dữ liệu test: phát lại market.db, equity vs VN30~~ **Đã xong, đã commit** | A, B | Xem phần "Dự án D" ở trên |
| **E** | ~~Nút chạy morning/evening/collect có xác nhận~~ **Đã xong, đã commit** | A | Xem phần "Dự án E" ở trên |
| **F** | ~~Xem báo cáo, streaming log, research mã~~ **Đã xong, đã commit** | E | Xem phần "Dự án F" ở trên |
| **G** | ~~UX redesign: gộp 6 tab thành 3 màn + status bar + TCBS OTP login~~ **Đã xong, đã commit** | A–F | Xem phần "Dự án G" ở trên |

## Việc khác chưa commit trong cây làm việc
- Phần BTC: xu hướng 5 và 20 phiên cùng Bitcoin trong `global_markets.py` và test của nó, và `docs/todo-btc.md`.
- Phần `services` của người dùng.
- `tradingagents/llm_clients/`: việc riêng của người dùng, không bao giờ commit.

Khi commit, tách theo chủ đề và kiểm tra từng snapshot đều qua test. Cách đã dùng trước đây: dựng snapshot trong một worktree tạm, rồi `git update-ref` cùng `git reset` mà không đụng vào cây làm việc.

## Lưu ý cho người dùng
- TCBS báo TCB chỉ **bán được 292/433 cổ**, và không có cổ nào đang về. 141 cổ còn lại có thể đang bị giữ bởi lệnh bán chưa khớp hoặc khoản vay margin; nên kiểm tra trên TCInvest.
- File `.claude/settings.local.json` có quy tắc rộng `Bash(.venv/bin/python -c ' *)`; có thể xóa nếu muốn.
