# Tác vụ và hệ thống (phần 4) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Màn Tác vụ và hệ thống mới, và màn chạy hiện đúng từng agent, từng bước, từng mã.

**Architecture:** `tradingagents/ui/progress.py` biến trạng thái của graph, mốc của báo cáo và tiến độ thu thập thành một cấu trúc JSON; `CommandRunner` giữ nó và trả qua `/api/run`. `views.tasks` dựng 7 tác vụ, hoạt động và phân tích hôm nay. Trang chỉ đổi dữ liệu thành chữ và hình.

**Tech Stack:** Python 3 + FastAPI, React 19, TypeScript 7, Vitest 5, CSS thuần. Không thêm thư viện.

**Spec:** `docs/superpowers/specs/2026-12-23-ui-redesign-4-tasks-design.md`. **Mẫu bắt buộc theo:** `docs/design/prototype-source.html`: HTML dòng 315–329, chữ và quy tắc dòng 398–418 và 540–605, CSS dòng 95–217.

## Global Constraints

- Không commit. Mỗi task kết thúc bằng chạy test.
- Bố cục và chữ theo file mẫu từng chữ; spec và kế hoạch này thắng khi khác nhau. Tên trong code, docstring, comment bằng tiếng Anh.
- Dữ liệu mẫu trong file mẫu (HPG, Hold, 30 mã, giờ) không được viết cứng.
- Không CDN, không nút Mua, Bán, đặt lệnh, không `window.confirm`/`alert`. KILL chỉ xem. Mở trang không bao giờ tự chạy lệnh.
- Mọi chữ từ lệnh, lỗi, agent qua `redact`. OTP không vào log, URL, state lâu dài.
- Lệnh từ terminal chạy y như cũ khi không truyền callback mới.
- Test không gọi mạng, không gọi model. Dùng số giả.
- Dùng lại biến màu và lớp CSS đã có; trạng thái luôn có chữ kèm màu. Trên ổ đĩa này tên module không được trùng tên component khi bỏ hoa thường.
- Không đụng `tradingagents/llm_clients/`. Không chạy `tradingagents executions --capture`. Không ghi vào `~/.tradingagents`.
- Kiểm tra: `.venv/bin/python -m pytest -q`; `uvx ruff check tradingagents cli tests`; trong `ui/`: `npx vitest run`, `npm run build`.

## Review Focus

1. **Lưu báo cáo lỗi sau khi Quản lý đã kết luận:** cả 12 agent vẫn "Xong", lệnh vẫn báo lỗi, không đổ lỗi cho agent nào. (Task 1, 5)
2. **TCBS từ chối giữa lúc thu thập:** `collect.run` không ném lỗi mà trả `stopped`; phải hiện lỗi và mã đang dở, không ghi "đã xong". (Task 1)
3. **Lệnh thoát bằng `typer.Exit` hoặc `SystemExit`:** không được kẹt "đang chạy" mãi; lỗi lấy từ log vì chuỗi lỗi rỗng. (Task 1)
4. **Lệnh mới bắt đầu ở tab khác khi tab này đang đọc nội dung lệnh cũ:** phòng đã chọn và log phải đặt lại theo lệnh mới. (Task 5)
5. **Mất kết nối khi đang ở màn chạy:** giữ nội dung cuối và ghi rõ mất kết nối, không quay về "chưa có lệnh". (Task 5)

## Các file

| File | Vai trò |
|---|---|
| `tradingagents/ui/progress.py` (mới) | Tiến độ của ba loại lệnh |
| `tradingagents/ui/runner.py`, `cli/run.py`, `collect.py` | Nối tiến độ vào lệnh |
| `tradingagents/ui/scanloop.py`, `views.py`, `app.py` | Ngày lễ, `/api/tasks` |
| `ui/src/Reports.tsx` (mới) | Phần báo cáo tách từ `Control.tsx` |
| `ui/src/tasksModel.ts`, `TasksScreen.tsx` (mới) | Màn Tác vụ; thay `Control.tsx` |
| `ui/src/runModel.ts`, `RunScreen.tsx`, `useRun.ts` (mới) | Màn chạy |
| `ui/src/OfficeFloor.tsx` (mới) | Hình văn phòng |

---

### Task 1: Tiến độ thật ở máy chủ

**Files:** Create `tradingagents/ui/progress.py`, `tests/test_ui_progress.py`. Modify `tradingagents/ui/runner.py`, `cli/run.py` (`run_analysis`), `tradingagents/collect.py` (`run`), `tradingagents/ui/app.py` (routes run). Test: thêm vào `tests/test_ui_runner.py`, `tests/test_ui_app.py`.

**Interfaces — Produces:**

```python
# progress.py; now() trả datetime, note(str) ghi một dòng vào log chạy
AGENTS = ("market", "sentiment", "news", "fundamentals", "bull", "bear", "manager",
          "trader", "aggressive", "conservative", "neutral", "portfolio")
ROOMS = ((0, 4), (4, 3), (7, 1), (8, 3), (11, 1))      # first agent, how many

class AgentProgress:
    def __init__(self, now, note): ...
    def feed(self, state: dict, config: dict) -> None
    def finish(self) -> None
    def fail(self) -> None
    def view(self, texts: bool = True) -> dict

class StepProgress:      # __init__(command, now, note); say(msg); finish(); fail(); view(texts=True)
class CollectProgress:   # __init__(now, note); say(msg); finish(result); fail(); view(texts=True)
```

```text
AgentProgress.view:   {kind:"agents", started:bool, room:int|null, rounds:{debate:int,risk:int},
                       failed:{room:int, agent:str|null}|null, rating:str|null,
                       agents:[{id, state, started, ended, turn, of, turns:[str]}]}     # turns bỏ khi texts=False
  state: waiting | running | between | done | error | stopped | not_run
StepProgress.view:    {kind:"steps", steps:[{id, ai:bool, state, started, ended}]}
  state: waiting | running | done | skipped | error | not_run
  id sáng:  plan, world, news, news_ai*, holdings*, report        (* ai = true)
  id chiều: screen, breadth, indices, holdings*, paper, report
CollectProgress.view: {kind:"collect", symbol:str|null, index:int, done:int, total:int, stopped:str|null}
CommandRunner.status(texts=False) thêm: id:int, began:iso|null, ended:iso|null, elapsed_s:int|null, progress:dict|null
CommandRunner.log(since) -> {lines:[{at:"HH:MM", text:str, note:bool}], total:int}
CommandRunner.history -> list[dict]   # {id, command, ticker, began, ended, status, error, report, rating}, của lần mở máy chủ này
CommandRunner.start(command, config, basket, ticker=None, no_session=False)
run_analysis(checkpoint=None, portfolio=None, flags=None, on_state=None)   # on_state(state, config)
collect.run(..., progress=None, no_session=False)
```

Quy tắc của `AgentProgress`:
- `run_analysis` gọi `on_state(chunk, config)` cho mọi chunk khác `None`, sau phần xử lý sẵn có. `config` là config của lần chạy, nơi có `max_debate_rounds`, `max_risk_discuss_rounds`.
- Lần `feed` đầu: `started=True`, bốn agent đầu `running`. Báo cáo nào có thì agent đó `done`. Đủ bốn thì `bull` chạy.
- Lượt đếm từ `count` của `investment_debate_state` (Bull, Bear luân phiên) và `risk_debate_state` (Aggressive, Conservative, Neutral). Nội dung một lượt là phần mới thêm vào `bull_history`, `bear_history`, `aggressive_history`, … so với lần trước.
- `investment_plan`: `manager` xong, `trader` chạy. `trader_investment_plan`: `trader` xong, `aggressive` chạy. `final_trade_decision`: `portfolio` xong.
- `fail`: ở phòng 0 thì `failed={room:0, agent:None}`, agent chưa xong thành `stopped`; phòng khác thì agent đang chạy thành `error`. Agent chưa tới lượt thành `not_run`. Đã xong cả 12 hoặc chưa `started` thì `failed=None`.
- `rating` = `run_rating` của state đã gộp sau khi `portfolio` xong; REVIEW thì `None`.
- `note` ghi: "Bắt đầu phân tích HPG", "Phòng Phân tích bắt đầu", "Thị trường xong", "Phe mua xong lượt 1/2" (chỉ ghi lượt khi lớn hơn 1); tên theo `PHONG`, `AG` của file mẫu.

Quy tắc còn lại:
- `StepProgress.say` nhận đúng chuỗi mà `daily.morning`/`evening` và runner đang gửi, so bằng tiền tố; bước đầu chạy ngay khi lệnh bắt đầu; bước bị nhảy qua là `skipped`. Chuỗi lạ thì bỏ qua.
- Runner: nhận cả `SystemExit`; lỗi có chuỗi rỗng thì lấy tối đa 3 dòng log cuối không phải `note` hay dòng nhịp. `collect` trả `stopped` hoặc danh sách mã rỗng là lỗi: "TCBS từ chối ở VNM. Chạy lại để tải tiếp." / "Không đọc được danh sách mã của rổ."
- `log.total` đếm mọi dòng từ đầu lệnh; `since` vẫn đúng sau khi bộ đệm 500 dòng đã đầy.
- `GET /api/run` trả `status(texts=True)`; `/api/status` trả `status()`.
- `POST /api/run/research`: nhận `^[A-Z0-9]{3}(\.VN)?$` sau khi viết hoa, tự thêm `.VN`; khác thì 400 "Mã không hợp lệ". `POST /api/run/collect` trong phiên: 409 "Chạy được sau 15:00", trừ khi `loop.state.no_session` là hôm nay; khi đó truyền `no_session=True`. Câu 409 khi bận: "Đang có lệnh khác chạy. Mỗi lúc chỉ chạy một lệnh."

- [ ] **Step 1: Viết test thất bại** cho `progress.py`:
  - `test_analysts_run_together_and_finish_in_any_order`: state chỉ có `news_report` → news `done`, ba agent kia `running`, `room == 0`.
  - `test_two_debate_rounds`: `count` 0→4, R=2 → sau 1: bull `between`, `turn == 1`, bear `running`; sau 4: `bull["turns"] == ["Bull Analyst: a", "Bull Analyst: b"]`, manager `running`.
  - `test_risk_order`: Aggressive, Conservative, Neutral, rồi `portfolio`.
  - `test_an_analyst_failure_names_the_room_only`, `test_a_debate_failure_names_the_agent`, `test_a_failure_before_the_graph_names_nothing`, `test_a_failure_after_the_decision_keeps_twelve_done`.
  - `test_an_unreadable_decision_has_no_rating`.
  - `test_a_resumed_run_starts_from_its_saved_state`: `feed` đầu đã có 4 báo cáo và `count == 1`.
  - `test_view_without_texts`: không có khóa `turns`.
  - `test_every_morning_step_is_reached`, `test_every_evening_step_is_reached`: chạy `daily.morning`/`daily.evening` thật với fake sẵn có trong `tests/test_daily.py`, đưa `progress=` vào `StepProgress`; không bước nào còn `waiting`. Test này giữ chuỗi hai bên khớp nhau.
  - `test_a_skipped_step`, `test_collect_counts`: "HPG (3/30)" → `symbol "HPG", index 3, done 2, total 30`.
- [ ] **Step 2: Test runner và route:** `test_typer_exit_is_an_error_with_the_log`, `test_system_exit_does_not_leave_it_running`, `test_collect_stopped_is_an_error`, `test_collect_without_symbols_is_an_error`, `test_log_since_after_the_buffer_wrapped`, `test_agent_text_is_redacted`, `test_run_ids_grow`, `test_research_adds_vn`, `test_research_refuses_a_bad_code`, `test_collect_in_session_is_409`, `test_collect_on_a_holiday_runs`, và ở test của `cli/run.py`: `test_on_state_sees_each_state`. Chạy, thấy đỏ.
- [ ] **Step 3: Viết code** theo hai mục trên.
- [ ] **Step 4:** `pytest -q tests/test_ui_progress.py tests/test_ui_runner.py tests/test_ui_runner_redact.py tests/test_ui_app.py tests/test_collect.py` và ruff: đạt.

---

### Task 2: Trạng thái tác vụ, hoạt động, ngày lễ

**Files:** Modify `tradingagents/ui/scanloop.py`, `views.py`, `app.py`. Test: `tests/test_ui_scanloop.py`, `tests/test_ui_views.py`, `tests/test_ui_app.py`.

**Interfaces:**
- Consumes: `runner.status()`, `runner.history` (Task 1).
- Produces: `views.tasks(config, basket, loop, now, runner) -> dict`, route `GET /api/tasks`; `ScanLoop(index_dates=...)`.

```text
{tasks:[{id: scan|morning|evening|collect|research|tcbs|docgraph,
         state: ready|running|blocked|off|waiting, at:iso|null, error:str|null, ...}],
 activity:[{at:"HH:MM", kind: run_start|run_done|run_error|report|collect|alert, ...}],      # mới nhất trước
 analyses:{rows:[{symbol, at, rating:str|null, report}], buy:int, hold:int, sell:int, unknown:int},
 rounds:{debate:int, risk:int}, collect_allowed:bool}
```

Quy tắc:
- `scan`: vòng quét không chạy → `off`; `red` hoặc TCBS chưa đăng nhập → `blocked`; trong phiên → `running`; còn lại `ready`. Thêm `phase`, `last_ok`, `failures`.
- `morning`, `evening`: đang chạy → `running`; TCBS chưa đăng nhập → `blocked`; còn lại `ready`. Lần chạy lỗi gần nhất nằm ở `error`.
- `collect`: trong phiên → `waiting`. `collect_allowed = not rank.session_open(day, now) or no_session`.
- `activity`: một lần chạy từ trang và báo cáo hoặc dòng thu thập của chính nó chỉ hiện một lần: bỏ `report` có tên trùng `history[].report`, bỏ dòng thu thập nằm giữa `began` và `ended`. Cảnh báo lấy từ `scans.alerts` hôm nay.
- `analyses`: lấy lại cách đọc của `views._debate_rooms`, `_analysis`, `_report_time`, `_LEANS` tại `git show 661af8f:tradingagents/ui/views.py`: bản mới nhất của mỗi mã hôm nay; buy = buy, overweight; sell = sell, underweight.
- **Ngày lễ:** trong `_loop`, một lần mỗi ngày: ngày thường, từ 15:00, `last_ok` không phải hôm nay, nhật ký hôm nay không có `scans`. Đọc ngày nến mới nhất của các chỉ số `rank.INDICES` bằng `index_dates(day) -> list[str]` (mặc định dùng `rank._index_bars`); có ít nhất một ngày và tất cả trước hôm nay thì `no_session = day`. Lỗi hoặc rỗng: giữ nguyên, không thử lại trong ngày.
- **Vừa khởi động giữa phiên:** `start()` ghi `self.started`; khi `last_ok is None`, `stale` tính từ `started`. Chưa `start()` thì như cũ.

- [ ] **Step 1: Test thất bại:** `test_tasks_ready`, `test_tasks_blocked_without_tcbs`, `test_collect_waits_in_session`, `test_collect_allowed_on_a_holiday`, `test_activity_names_a_run_once`, `test_activity_includes_terminal_reports`, `test_leans_count_the_newest_analysis`, `test_a_broken_report_is_unknown`, `test_holiday_found_after_a_late_start`, `test_a_trading_day_without_scans_stays_after`, `test_holiday_check_failure_changes_nothing`, `test_holiday_checked_once`, `test_not_stale_just_after_start`, `test_stale_when_no_scan_succeeds`.
- [ ] **Step 2:** Viết code. **Step 3:** chạy ba file test và ruff: đạt.

---

### Task 3: Báo cáo có địa chỉ riêng

**Files:** Create `ui/src/Reports.tsx`. Modify `Control.tsx` (bỏ phần báo cáo), `App.tsx`, `nav.ts`, `hashParams.ts`, `statusText.ts`, và mọi nơi trỏ tới báo cáo: `AfterSession`, `TodaySide`, `TodayScreen`, `Chart`, `Account`, `PageSearch` (dùng `rg "#/control"`), `HUONG_DAN.md`. Test: `nav`/`App`, `ControlDeepLink`, `deepLinkDocs`.

**Interfaces — Produces:** route `#/reports`, tham số `report`, `filter`; `redirectOf` đổi `#/control?section=reports|report=|filter=` thành `#/reports` kèm tham số còn lại; `#/reports` không còn chuyển hướng. `CONTROL_SECTIONS = ["run", "login"]`.

- [ ] **Step 1: Test thất bại:** ba liên kết cũ chuyển đúng và giữ tên báo cáo có ký tự đặc biệt; menu Báo cáo sáng ở `#/reports`; `#/control` không tải danh sách báo cáo; không còn `#/control?report=` trong `ui/src` ngoài test chuyển hướng.
- [ ] **Step 2:** Chuyển nguyên khối danh sách, cây file, nội dung, bộ lọc sang `Reports.tsx`, không đổi hình thức. **Step 3:** vitest và build: đạt.

---

### Task 4: Màn Tác vụ và hệ thống

**Files:** Create `ui/src/tasksModel.ts`, `TasksScreen.tsx`, test của hai file. Delete `Control.tsx`, `Control.test.tsx`; chuyển test còn giá trị của `ControlDeepLink.test.tsx`. Xóa `StatusBar.tsx`, `TopbarInfo.tsx` và CSS `.control-*` nếu không còn ai dùng. Modify `api.ts`, `App.tsx`, `fixtures.ts`, `styles.css`.

**Interfaces:**
- Consumes: `/api/tasks` (Task 2), `useStatus()`, `RunStatus` mới (Task 1).
- Produces: `getTasks(): Promise<Tasks>`; `heading(status, tasks): {title, sub}`; `commandRow(id, status, tasks, code, lost): {locked, note, warn}`; `taskRow(task, status): {state, note}`; `activityText(item): string`; `leansText(analyses): string`; component `Confirm({text, onOk, onLater})` dùng chung với Task 5 và `AfterSession`.

Quy tắc: chữ theo `manTV` (file mẫu dòng 553–573); thứ tự tiêu đề: mất kết nối, quét lỗi, TCBS hết hạn, chưa đăng nhập, đang chạy, sắp hết hạn, sẵn sàng. Tải lại `/api/tasks` khi mở màn, mỗi 10 giây, và ngay khi `run.id` hoặc `run.status` đổi. Gửi lệnh thành công thì sang `#/run`; 409 thì hiện câu của máy chủ tại dòng lệnh. Xác nhận đặt tiêu điểm vào "Để sau". Bấm hai lần chỉ gửi một lần. OTP: 6 số, Enter gửi được, lỗi thì xóa ô và giữ form, thành công thì gọi lại trạng thái.

- [ ] **Step 1: Test thất bại:** một test cho mỗi nhánh tiêu đề; mỗi lý do khóa nút (mất kết nối, trong phiên, cần TCBS, đang chạy, mã sai); lệnh AI không gửi trước khi xác nhận; thu thập gửi ngay; "Để sau" không gửi gì; 409 hiện tại chỗ; lệnh của tab khác khóa nút; OTP sai và đúng, không có API key; `?section=login` và `?section=run` cuộn đúng chỗ; phân tích hôm nay rỗng, có, và chưa rõ.
- [ ] **Step 2:** Viết code. **Step 3:** vitest và build: đạt.

---

### Task 5: Màn chạy

**Files:** Create `ui/src/runModel.ts`, `useRun.ts`, `RunScreen.tsx`, test. Modify `App.tsx` (route `#/run`, menu sáng ở Tác vụ), `RunStrip.tsx`, `statusText.ts` (`runStrip`), `api.ts`, `styles.css`.

**Interfaces:**
- Consumes: `GET /api/run`, `GET /api/run/log` (Task 1), `Confirm` (Task 4).
- Produces: `useRun(): {run, log, lost}`; `roomViews(progress): {id, name, about, state, label}[]`; `agentViews(progress, room): {id, name, state, label, text}[]`; `runHeading(run): {title, sub}`. Task 6 dùng `roomViews`, `agentViews`.

Quy tắc: chữ theo `manCH` (dòng 574–605) và `chung3` cho dải lệnh. `useRun` hỏi mỗi 2 giây khi đang chạy, dừng khi xong. Dải lệnh luôn trỏ `#/run`, ẩn ở `#/run`, và nói phòng, lượt, bước hoặc mã đang tải. Phòng hiển thị là phòng đang chạy cho tới khi người dùng chọn phòng khác; `run.id` đổi thì bỏ lựa chọn. Log gọn: 8 dòng `note` mới nhất, mới trước; mở rộng: mọi dòng, cũ trước, chữ đều nét. Chữ của agent là văn bản thuần, không `innerHTML`. "Chạy lại từ đầu" hỏi xác nhận, trừ thu thập. Có `rating` thì "HPG: kết luận Hold"; không có thì "HPG: đã xong, chưa đọc được kết luận". Kèm câu "Đây là ý kiến của AI, không phải lệnh."

- [ ] **Step 1: Test thất bại:** mỗi hàng của bảng "Tình huống ngoài thiết kế" trong spec thuộc màn này; năm dòng Review Focus 1, 4, 5; hai lượt tranh luận; bước bỏ qua; thu thập 3/28; `idle` chuyển về `#/control`; máy chủ cũ không có `progress` vẫn hiện tiêu đề và log.
- [ ] **Step 2:** Viết code với danh sách phòng `.doc` hiện ở mọi bề rộng. **Step 3:** vitest và build: đạt.

---

### Task 6: Hình văn phòng

**Files:** Create `ui/src/OfficeFloor.tsx`, test. Modify `RunScreen.tsx`, `styles.css`.

**Interfaces — Consumes:** `roomViews`, `agentViews`. **Produces:** `OfficeFloor({rooms, agents, selected, onSelect})`.

Quy tắc: tọa độ, path và màu lấy nguyên từ SVG dòng 328 và CSS dòng 95–155 của file mẫu; vẽ một bàn làm component, 12 bàn từ một mảng tọa độ. Trên 1120px (container) hiện hình, ẩn danh sách phòng; từ 1120px trở xuống ngược lại. SVG `aria-hidden`; mỗi phòng là `<button aria-pressed>` có chữ trạng thái. Chuyển động chỉ khi `prefers-reduced-motion: no-preference`. Màu mới có cả sáng và tối.

- [ ] **Step 1: Test thất bại:** 5 nút phòng, 12 bàn đúng lớp trạng thái, chọn phòng gọi `onSelect`, trạng thái có trong tên nút; `contrast.test.ts` thêm cặp màu mới.
- [ ] **Step 2:** Viết code. **Step 3:** vitest và build: đạt.

---

### Task 7: Tài liệu và xem thật (người điều phối làm)

- [ ] `HUONG_DAN.md` 3m, `HANDOFF.md` (phần 4 xong, việc của phần 5), `scripts/codegraph.py`.
- [ ] Toàn bộ pytest, ruff, vitest, build, `codegraph --check`.
- [ ] Máy chủ trên thư mục tạm với runner giả phát từng trạng thái: Chrome 1440, 1024, 390, 360px, sáng và tối; không tràn ngang, không lỗi console. Thu thập thật vài mã vào thư mục tạm, sau 15:00.
- [ ] Phân tích một mã thật: **chỉ khi người dùng đồng ý chi phí.**
