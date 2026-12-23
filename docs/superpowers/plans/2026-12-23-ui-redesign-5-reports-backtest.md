# Báo cáo và Backtest (phần 5) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Danh sách và màn đọc báo cáo mới; backtest đúng số, chạy khoảng 1 giây, tua được.

**Architecture:** `tradingagents/ui/backtest.py` tính một lần mọi phiên bằng `rank.watch` và `paper` với thời điểm truyền vào, trong thư mục tạm, rồi trả JSON. Trang giữ kết quả và tự phát, tạm dừng, tua. `reports.py` phân loại, ghép báo cáo và đọc danh sách file từ `_index.md`; trang dựng mục lục từ tiêu đề markdown.

**Tech Stack:** Python 3 + FastAPI, React 19, TypeScript 7, Vitest 5, `marked` (đã có), CSS thuần. Không thêm thư viện.

**Spec:** `docs/superpowers/specs/2026-12-23-ui-redesign-5-reports-backtest-design.md`. **Mẫu bắt buộc theo:** `docs/design/prototype-source.html`: HTML dòng 330–331; chữ và quy tắc ở `manBC`, `btS`, `btChay`, `manBT` (dòng 643–672); CSS tìm `.o-dai`, `.dbc`, `.doc-luoi`, `.muc-luc`, `.ml-`, `.bai`, `.cuon`, `.chip.gl`, `.bt-`, và các luật `@container` của chúng.

## Global Constraints

- Không commit. Mỗi task kết thúc bằng chạy test.
- Bố cục và chữ theo file mẫu từng chữ; spec và kế hoạch này thắng khi khác nhau. Tên trong code, docstring, comment bằng tiếng Anh; chữ cho người dùng bằng tiếng Việt.
- Số liệu mẫu trong file mẫu (240 phiên, giá, danh sách báo cáo) không được viết cứng.
- Không CDN, không thư viện mới, không nút đặt lệnh, không `window.confirm`/`alert`.
- Lệnh sáng, chiều và tài khoản giả lập chạy y như cũ khi không truyền tham số mới.
- Test không gọi mạng, không gọi model, dùng số giả (repo công khai).
- Dùng lại biến màu, lớp CSS và hàm có sẵn (`format.ts`, `statusText.ts`); tăng, giảm luôn có dấu kèm màu. Tên module không được trùng tên component khi bỏ hoa thường.
- Không đụng `tradingagents/llm_clients/`. Không chạy `tradingagents executions --capture`. Không ghi vào `~/.tradingagents`.
- Kiểm tra: `.venv/bin/python -m pytest -q <file>`; `uvx ruff check tradingagents cli tests`; trong `ui/`: `npx vitest run`, `npm run typecheck`. Không chạy `npm run build` vào `ui/dist`.

## Review Focus

1. **Kế hoạch lưu lúc 00:02 hoặc 12:43 của ngày D:** bản 00:02 dùng được sáng D, bản 12:43 thì không. (Task 1)
2. **Mã đang giữ thiếu nến một phiên:** tài sản dùng giá gần nhất, không tụt về 0. (Task 1)
3. **Bấm "Chạy lại từ đầu" hoặc rời màn khi đang tính:** kết quả về muộn không đè lượt mới, không lỗi khi màn đã đóng. (Task 3)
4. **Báo cáo có tiêu đề trùng nhau, hoặc tiêu đề chứa `**`, dấu `#`, HTML:** mục lục vẫn nhảy đúng chỗ, chữ sạch. (Task 4)
5. **Liên kết trong bài trỏ tới file khác của cùng báo cáo** (`1_decision/cio.md`): mở file đó trong màn đọc, không rời trang. (Task 4)

## Các file

| File | Vai trò |
|---|---|
| `tradingagents/ui/backtest.py` (mới, thay `replay.py`) | Tính backtest |
| `tradingagents/rank.py`, `paper.py` | Nhận thời điểm tính |
| `tradingagents/ui/reports.py`, `app.py` | Danh sách, file của báo cáo; địa chỉ mới |
| `ui/src/backtestModel.ts`, `BacktestScreen.tsx` (mới, thay `Replay.tsx`) | Màn Backtest |
| `ui/src/reportsModel.ts`, `ReportsScreen.tsx`, `ReportReader.tsx` (mới, thay `Reports.tsx`) | Danh sách và màn đọc |

---

### Task 1: Backtest đúng thời điểm ở máy chủ

**Files:** Create `tradingagents/ui/backtest.py`, `tests/test_ui_backtest.py`. Delete `tradingagents/ui/replay.py`, `tests/test_ui_replay.py` (chuyển các test đọc `market.db` còn giá trị sang file mới). Modify `tradingagents/rank.py` (`watch`), `tradingagents/paper.py` (`place`), `tradingagents/ui/app.py`, nơi tạo `ReplayEngine` (tìm trong `cli/main.py`), `tests/test_ui_app.py`, `tests/test_ui_cf_access_app.py`.

**Interfaces — Produces:**

```python
# rank.py
def watch(config, basket, today=None, index_bars=None, breadth=None, now: datetime | None = None) -> Watch | None
# paper.py
def place(config, basket, w, day, price=None, limits=None, now: datetime | None = None) -> list[guard.Decision]
# ui/backtest.py
MIN_CAPITAL = 10_000_000
MAX_CAPITAL = 999_999_999_999
def run(config: dict, basket: str, capital: float, index_bars: Callable | None = None) -> dict
```

```text
POST /api/backtest {capital:int} -> 200
  {reason: null|"no_data"|"no_plan", capital, vn30: bool,
   days:   [{day, equity, vn30: int|null, positions:[{symbol, shares, cost, price}]}],
   trades: [{day, time: str|null, symbol, side, shares, price}]}
  reason khác null thì days và trades rỗng. capital sai kiểu hoặc ngoài khoảng -> 400.
```

**Quy tắc:**

- `watch(now=...)`: chỉ nhận xếp hạng có giờ trong tên file (`<BASKET>_YYYY-MM-DD_HHMMSS.json`) `<= now`; tên không đọc được giờ thì cần `as_of < now.date()`. Độ rộng chỉ của các ngày đã đóng cửa tại `now`. Mọi chỗ dùng nến chỉ số, kể cả `last_close`, đi qua `closed_bars(series, today, now)`. `now=None`: giữ nguyên hành vi cũ.
- Mỗi phiên `now` là 08:30 ngày đó. Phiên bắt đầu là phiên đầu tiên có một phiên trước nó trong `market.db` và `watch` trả về khác `None`. Từ đó, phiên nào `watch` trả `None` thì không đặt lệnh, vẫn ghi tài sản.
- Giá truyền cho `paper.place` là giá đóng cửa gần nhất trước phiên. Đọc bằng một câu `SELECT symbol, close, MAX(ts) ... WHERE day = ? GROUP BY symbol`, cộng dồn vào một dict nên mã thiếu nến giữ giá cũ.
- Tài sản cuối phiên là tiền mặt cộng số cp nhân giá gần nhất trong dict đó, tính trong `backtest.py`.
- Mốc VN30 là đóng cửa của phiên trước phiên bắt đầu: `vn30 = capital * close / base`. Thiếu mốc: mọi `vn30` là null và `vn30: false`; thiếu một phiên: null ở phiên đó.
- Nến chỉ số tải một lần cho mỗi mã chỉ số, tới phiên cuối, rồi cắt theo ngày.
- `results_dir` của tài khoản nằm trong `tempfile.TemporaryDirectory()`; `market.db` mở ở chế độ chỉ đọc.
- Bỏ mọi `/api/replay/*`, tham số `replay` của `create_app`, `_sse_with_replay` và sự kiện `replay`; `/api/events` chỉ còn một nhánh.

- [ ] **Step 1: Viết test hỏng**

```python
def test_an_evening_plan_is_not_traded_that_morning(...)     # ranking 2026-11-02_231142 -> first day is 2026-11-03, no trade on 11-02
def test_a_plan_saved_after_midnight_counts_that_morning(...)  # _000256 usable at 08:30, _124317 not until the next session
def test_breadth_of_the_day_is_not_read_before_its_close(...)
def test_watch_last_close_is_the_previous_session_with_now(...)
def test_watch_and_place_without_now_are_unchanged(...)
def test_the_shared_clock_is_never_replaced(...)             # a sentinel rank.hanoi_now is the same object during index_bars() and after
def test_nothing_is_written_under_results_dir(...)           # file tree identical before and after
def test_a_held_listing_without_bars_keeps_its_last_price(...)
def test_missing_vn30_is_null_not_zero(...)                  # vn30 False, every day's vn30 is None
def test_no_database_and_no_plan_have_reasons(...)           # "no_data", "no_plan"
def test_index_bars_are_fetched_once_per_code(...)
def test_backtest_route_checks_capital(...)                  # 9_999_999, "abc", true, null, NaN -> 400
def test_replay_routes_are_gone(...)                         # 404 or 405
```

- [ ] **Step 2:** `pytest -q tests/test_ui_backtest.py`, các test trên hỏng.
- [ ] **Step 3:** Viết `now` trong `watch` và `place`, rồi `backtest.run`, rồi route; xóa phần cũ.
- [ ] **Step 4:** `pytest -q tests/test_ui_backtest.py tests/test_ui_app.py tests/test_ui_cf_access_app.py tests/test_paper*.py tests/test_rank*.py` đạt; ruff sạch.

### Task 2: Danh sách và file của báo cáo ở máy chủ

**Files:** Modify `tradingagents/ui/reports.py`, `tradingagents/ui/app.py`. Test: `tests/test_ui_reports.py`.

**Interfaces — Produces:**

```text
GET /api/reports -> [{name, type, date:"YYYY-MM-DD", time:"HH:MM"|null, ticker:str|null, basket:str|null, is_dir}]
  type: morning | evening | ranking | research
GET /api/reports/{name}/files -> [{path, title, group}]     # theo thứ tự liên kết trong _index.md
```

**Quy tắc:**

- Rổ lấy từ `screen.BASKETS`: phần trước `_` là tên rổ thì `ranking`, còn lại là `research` (gồm `NVDA`, `BTC-USD`, `GC=F`, `VWCE.DE`). Bỏ loại `other`; file không có ngày trong tên thì không liệt kê.
- Mới nhất trước, theo ngày rồi giờ.
- `files` chỉ nhận liên kết tương đối tới file `.md` có thật bên trong thư mục (đường dẫn đã resolve); `group` là tiêu đề `##` đứng trên, bỏ số La Mã. File `.md` có thật mà không được liên kết xếp cuối, `group: ""`.
- `GET /api/reports/{name}/full` của thư mục ghép các file theo thứ tự của `files`: `## <group>`, `### <title>`, rồi nội dung; chỉ đọc file mà `files` trả về.
- Giữ `/full`, `/{name}/{path}` và `/{filename}`; bỏ `/tree` nếu Task 4 không còn dùng (Task 4 xóa).

- [ ] **Step 1: Viết test hỏng**

```python
def test_full_joins_the_files_under_their_titles(tmp_path)        # ## group, ### title, content; index's inline text kept
def test_only_known_baskets_are_rankings(tmp_path)                # NVDA, BTC-USD, GC=F, VWCE.DE -> research, ticker set
def test_time_comes_from_the_name_and_orders_the_list(tmp_path)   # _14-26-12 -> "14:26"
def test_files_follow_the_index_with_groups(tmp_path)
def test_files_ignore_links_outside_the_folder(tmp_path)          # ../x.md, /etc/x.md, https://..., symlink leaving the folder
```

- [ ] **Step 2:** Chạy, thấy hỏng. **Step 3:** Viết. **Step 4:** `pytest -q tests/test_ui_reports.py tests/test_ui_app.py` đạt; ruff sạch.

### Task 3: Màn Backtest

**Files:** Create `ui/src/backtestModel.ts`, `ui/src/BacktestScreen.tsx` và test. Delete `Replay.tsx`, `Replay.test.tsx`. Modify `api.ts`, `App.tsx`, `App.test.tsx`, `styles.css` (bỏ `.replay-*`).

**Interfaces — Consumes:** `POST /api/backtest` của Task 1. **Produces:**

```ts
// api.ts
export type Backtest = { reason: null | "no_data" | "no_plan"; capital: number; vn30: boolean; days: BacktestDay[]; trades: BacktestTrade[] };
export function postBacktest(capital: number): Promise<Backtest>;
// backtestModel.ts
export type Play = { state: "idle" | "playing" | "paused" | "done" | "stopped"; at: number };   // at: phiên, số thực
export function parseCapital(text: string): number;              // "300.000.000" -> 300000000, bỏ mọi ký tự không phải số, tối đa 12 chữ số
export function step(p: Play, speed: number, sessions: number): Play;       // mỗi 200 ms cộng speed/5; tới phiên cuối thì "done"
export function seek(p: Play, to: number, sessions: number): Play;          // đang phát vẫn phát; tới cuối là "done"; còn lại "paused"
export function figures(b: Backtest, at: number): { equity; pct; gain; vn30; alpha; drawdown };  // vn30, alpha null khi thiếu
export function chart(b: Backtest, at: number): {...};           // toạ độ SVG 1000x320 như manBT: đường, lưới, nhãn
```

**Quy tắc:**

- Chữ, nút, 6 số, chú giải, bảng theo `manBT`. Vốn mặc định `300.000.000`, tốc độ mặc định ×10. Sụt giảm tính từ đỉnh, đỉnh khởi đầu là vốn.
- Dòng phụ khi có kết quả: "Ngày DD/MM/YYYY. Mua bán giả lập, không đụng tới tài khoản thật. Dữ liệu DD/MM đến DD/MM/YYYY."
- Kết quả và `Play` giữ ở biến cấp module; rời màn khi đang phát thì chuyển "paused". Mỗi lần bấm chạy có số lượt riêng, câu trả lời của lượt cũ bị bỏ.
- Đang tính: nút khóa, ghi "Đang tính…". Lỗi mạng hoặc máy chủ: hiện câu lỗi với `role="alert"`, kết quả cũ giữ nguyên.
- `no_data`: "Chưa có dữ liệu 1 phút để chạy backtest." và liên kết "Thu thập dữ liệu" tới `#/control?section=run`. `no_plan`: "Chưa có kế hoạch nào trong khoảng dữ liệu, nên chưa chạy được backtest."
- Thiếu VN30: hai ô hiện "—", dòng nhỏ "không có dữ liệu VN30"; không vẽ đường VN30 và nhãn của nó. Thiếu lẻ một phiên: đường đứt ở đó.
- Bảng lệnh: 8 lệnh gần nhất, nút "Xem tất cả N lệnh" khi nhiều hơn 8.

- [ ] **Step 1: Viết test hỏng** cho `parseCapital`, `step`, `seek`, `figures` (sụt giảm, VN30 null), `chart` (đứt đoạn, một phiên duy nhất không chia cho 0); và cho màn: vốn dưới 10 triệu khóa nút và hiện câu cảnh báo; chạy, tạm dừng, tiếp tục, dừng hẳn giữ số; tua đổi số, vị thế, lệnh; rời màn rồi quay lại còn kết quả; lượt cũ về muộn bị bỏ; `no_data`, `no_plan`, thiếu VN30.
- [ ] **Step 2:** `npx vitest run src/backtest`, thấy hỏng. **Step 3:** Viết. **Step 4:** `npx vitest run` và `npm run typecheck` đạt.

### Task 4: Danh sách, màn đọc báo cáo và tài liệu

**Files:** Create `ui/src/reportsModel.ts`, `ReportsScreen.tsx`, `ReportReader.tsx` và test. Delete `Reports.tsx`, `Reports.test.tsx`, `ReportsDeepLink.test.tsx` (chuyển test liên kết còn giá trị). Modify `api.ts`, `App.tsx`, `styles.css` (bỏ `.reports-*`, `.report-*`, `.control-*`, `.tree-*`, `.markdown-body` không còn dùng), `contrast.test.ts` nếu cần, `HUONG_DAN.md` mục 3m, `tests/test_ui_docs.py`, `docs/superpowers/HANDOFF.md`; xóa `/tree` và `report_tree` ở máy chủ và test của nó; chạy `scripts/codegraph.py`.

**Interfaces — Consumes:** Task 2. **Produces:**

```ts
export function reportTitle(r: Report): string;      // "Báo cáo sáng 22/12" | "Báo cáo chiều 22/12" | "Phân tích HPG" (bỏ đuôi .VN) | "Xếp hạng VN30"
export function matches(r: Report, query: string): boolean;   // tên, mã, dd/mm, dd/mm/yyyy, yyyy-mm-dd; bỏ dấu, không phân biệt hoa thường
export function fileTitle(title: string): string;    // tiêu đề tiếng Anh -> tiếng Việt; lạ thì giữ nguyên
export function render(markdown: string): { html: string; toc: { id: string; text: string; level: 1 | 2 }[] };
```

**Quy tắc:**

- Tên file và nhóm: Market Strategist "Quan điểm thị trường", CIO "Quyết định của CIO", Growth Advocate "Phe tăng trưởng", Value Advocate "Phe giá trị", Portfolio Critic "Phản biện danh mục", Cut-line Judge "Phán quyết vùng cắt", Summary "Tất cả các mã", Macro Analyst "Vĩ mô", Sector Analyst "Ngành", Numbers by sector "Số liệu theo ngành"; nhóm "Quyết định", "Hội đồng xếp hạng", "Thẻ từng mã", "Bối cảnh thị trường".
- Địa chỉ: `#/reports`, `?filter=` (all, morning, evening, research, ranking), `?report=<name>&file=<path>`. Mở bài, đổi file và quay về danh sách đều đổi hash nên nút Back đúng. `report` khớp `name`.
- Liên kết tới báo cáo chưa có trong danh sách: tải lại danh sách một lần; vẫn không có thì "Không tìm thấy báo cáo này." cùng nút về danh sách. Lệnh chạy xong thì danh sách tải lại, bài đang đọc không đổi.
- Báo cáo sáng, chiều dạng thư mục đọc qua `/full`, một bài có mục lục.
- Thư mục khác (xếp hạng): danh sách file, Trước và Tiếp như `manBC`; mặc định file đầu. Một file: bỏ `# ` đầu tiên; bài có `##` đánh số La Mã thì cấp 1 là các tiêu đề đó, cấp 2 là `###`; bài có `##` không đánh số thì lấy `##` và `###`; bài không có `##` thì lấy hai cấp nông nhất; bỏ số La Mã ở đầu. Tiêu đề khớp đúng một tên đã biết của chương trình (bảng tên ở trên và tên 12 agent trong `runModel.ts`) hiện bằng tiếng Việt ở cả mục lục lẫn bài. Bài không có tiêu đề thì không có cột mục lục.
- `render`: token HTML hiện thành chữ; liên kết chỉ nhận http, https (mở tab mới, `rel="noopener noreferrer"`), `#`, và đường dẫn `.md` tương đối; ảnh thay bằng chữ thay thế. `id` là `muc-<số thứ tự>`. Bảng nằm trong `.cuon`; cột mà mọi ô có chữ đều là số thì căn phải; ô bắt đầu bằng `+` hoặc `−`/`-` kèm chữ số có màu tăng, giảm.
- Tình huống: "Đang tải…"; không đọc được danh sách hoặc file kèm nút "Thử lại"; câu rỗng và câu không khớp bộ lọc theo `manBC`.
- HUONG_DAN: mô tả hai màn mới, cách backtest dùng kế hoạch, và ghi rõ kết quả backtest trước 23/12/2026 không dùng được. HANDOFF: phần 5 "đã làm, chưa commit", hết phần việc giao diện.

- [ ] **Step 1: Viết test hỏng** cho `reportTitle`, `matches`, `fileTitle`, `render` (`<script>`, `<img onerror>`, `javascript:`, `data:`, tiêu đề trùng, tiêu đề có `**`, bảng số); và cho màn: nhóm theo ngày, số đếm bộ lọc, tìm `21/12`, mở bài đổi hash, Back về danh sách, Trước và Tiếp, liên kết trong bài mở file cùng báo cáo, lỗi và Thử lại, báo cáo mới không làm đổi bài đang đọc.
- [ ] **Step 2:** `npx vitest run src/reports src/Report`, thấy hỏng. **Step 3:** Viết. **Step 4:** `npx vitest run`, `npm run typecheck`, `pytest -q tests/test_ui_docs.py tests/test_ui_reports.py tests/test_ui_app.py`, ruff và `codegraph.py --check` đạt.

## Sau cùng

Rà cả phần bằng một agent mạnh hơn, một đợt sửa. Rồi chạy toàn bộ test; chạy backtest trên bản sao dữ liệu thật và mở các báo cáo thật (chỉ đọc); xem bằng Chrome ở 1440, 1024, 390, 360, nền sáng và tối.
