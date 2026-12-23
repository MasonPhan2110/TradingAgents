# Màn "Kết quả" Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Màn `#/results` cho biết kế hoạch, lời khuyên và kết luận của AI sau này đúng hay sai, và đã đủ bằng chứng chưa.

**Architecture:** `ui/measure.py` là các hàm thuần, nhận bản ghi và bảng giá, trả các lượt đo. `ui/results.py` tải giá, gọi `measure`, soạn câu trả lời, lưu một file JSON và chạy việc tính ở một luồng nền. Trang chỉ hiển thị JSON đó.

**Tech Stack:** Python 3, pandas, FastAPI, React 19, TypeScript 7, Vitest 5, CSS thuần. Không thêm thư viện.

**Spec:** `docs/superpowers/specs/2026-12-23-results-screen-design.md`. **Mẫu bắt buộc theo:** `docs/design/trading-agents-design.html`: CSS dòng 211–241, logic `manKQ` dòng 621–668, HTML là các đoạn `laKQ` trong JSON `id="mau"`. Mở mẫu bằng `#man=ketqua&kqt=thuong|chua|du|tinh|thieu|loi`.

## Global Constraints

- Không commit. Mỗi task kết thúc bằng chạy test.
- Bố cục và chữ theo file mẫu từng chữ; spec và kế hoạch này thắng khi khác nhau. Code, docstring, comment bằng tiếng Anh; chữ cho người dùng bằng tiếng Việt.
- Không gọi model. Không ghi vào xếp hạng, nhật ký, memory log hay tài khoản giả lập.
- Test không gọi mạng, dùng số giả (repo công khai). Không viết cứng số liệu của file mẫu vào trang.
- Lợi nhuận là số thập phân (`0.014` = 1,4%) trong Python và JSON; trang đổi sang chữ.
- Xanh, đỏ chỉ dùng cho lợi nhuận và chênh lệch. "Đúng", "sai", "cắt đúng", "bán hụt" dùng biểu tượng và chữ.
- Tên module không trùng tên component khi bỏ hoa thường. Dùng lại `format.ts`, biến màu và lớp CSS có sẵn.
- Không đụng `tradingagents/llm_clients/`. Không chạy `tradingagents executions --capture`. Không ghi vào `~/.tradingagents`. Không chạy `npm run build` vào `ui/dist` trước Task 6.
- Kiểm tra: `.venv/bin/python -m pytest -q <file>`; `uvx ruff check tradingagents cli tests`; trong `ui/`: `npx vitest run`, `npm run typecheck`.

## Review Focus

1. **Mã ngừng giao dịch vài phiên:** số phiên đếm trên nến của chính mã đó, ETF lấy giá gần nhất của ngày ra. Không lỗi, không lệch ngày. (Task 1)
2. **Báo cáo sáng viết lúc 09:26, trong phiên:** mức cắt lỗ của nó không áp dụng cho phiên hôm đó. (Task 2)
3. **Bấm Tính lại hai lần, hoặc ở hai tab:** chỉ một lần tính. (Task 3)
4. **Máy chủ tắt giữa lúc tính:** lần mở sau không kẹt ở "đang tính"; kết quả cũ còn nguyên. (Task 3)
5. **Liên kết màn con trỏ tới bản xếp hạng hoặc nhóm không còn:** quay về màn chính, không trắng trang. (Task 5)

## Các file

| File | Vai trò |
|---|---|
| `tradingagents/ui/measure.py` (mới) | Quy tắc đo năm câu, đợt tách biệt, mức bằng chứng |
| `tradingagents/ui/results.py` (mới) | Tải giá, câu trả lời, lưu, luồng nền |
| `tradingagents/rank.py` | Tách `holdings_at` ra từ `watch` |
| `tradingagents/ui/app.py`, `views.py` | Hai địa chỉ mới; biểu đồ cho mã ngoài kế hoạch |
| `ui/src/resultsModel.ts`, `ResultsScreen.tsx`, `ResultsDetail.tsx` (mới) | Trang |
| `ui/src/nav.ts`, `App.tsx`, `ReportsScreen.tsx`, `TasksScreen.tsx`, `api.ts`, `styles.css` | Menu, đường về, kiểu dữ liệu |

---

### Task 1: Quy tắc đo, câu 1 và câu 2

**Files:** Create `tradingagents/ui/measure.py`, `tests/test_ui_measure.py`. Modify `tradingagents/rank.py` (`watch`), `tests/test_rank.py`.

**Interfaces — Produces:**

```python
# rank.py: the exposure and holdings part of watch(), moved out; watch() calls it
def holdings_at(picks: list, stance: MarketStance, hits: dict[str, str | None], day: str) -> tuple[float, dict[str, float]]
    # hits: trigger label ("1", "2"..., "cut") -> date met; only hits <= day count. Returns (exposure_pct, holdings)

# ui/measure.py
HORIZONS = (5, 20)
MIN_WINDOWS = 10
T_MIN = 2.8

@dataclass
class Prices:
    bars: dict[str, pd.DataFrame]      # Date, Close; closed sessions only; one scale per listing
    etf: pd.Series                     # date-indexed closes, same scale throughout
    raw: dict[str, dict[str, float]]   # symbol -> day -> the close as it was collected, VND
@dataclass
class Span:
    start: str | None; end: str | None; ret: float | None; etf: float | None; done: int   # sessions elapsed, capped at the horizon
    @property
    def diff(self) -> float | None
def span(prices: Prices, symbol: str, after: str, horizon: int) -> Span
def windows(items: list[tuple[str, str, float]]) -> list[float]     # (start, end, value) -> one mean per window
def level(values: list[float]) -> str                                # "none" | "few" | "useful" | "useless"
def plans(rankings: list[tuple[Path, dict]]) -> list[tuple[Path, dict]]   # the last of each as_of, newest first
def picks(rankings, prices) -> list[dict]
def tranches(rankings, prices, index_bars: dict[str, pd.DataFrame], breadth: list[tuple[str, dict]]) -> list[dict]
```

`picks` trả mỗi bản: `{"id": tên file bỏ .json, "as_of", "start", "h5": {...}, "h20": {...}, "rows": [{"rank","symbol","weight","r5","r20"}], "lesson"}`; mỗi `hN` là `{"done","picks","basket","etf","diff","beat","of","end"}`, các số là `None` khi chưa đủ phiên. `tranches` trả `{"id","as_of","start","end","done","exposure","plan","all_in","diff","unchecked":[nhãn đợt],"reason": None|"no_stance"}`.

- [ ] **Step 1: Test cho `holdings_at`:** test hiện có của `watch` vẫn qua; thêm test đợt 1 đạt ngày D chỉ có trong kết quả từ ngày D, và điều kiện "cut" thu nhỏ mọi mã theo tỷ lệ.
- [ ] **Step 2: Test cho nền chung**

```python
def test_windows_merge_only_overlapping_spans():
    items = [("2026-10-06", "2026-11-03", .008), ("2026-10-07", "2026-11-04", .006),
             ("2026-10-27", "2026-11-24", -.013), ("2026-11-17", "2026-12-15", .007)]
    assert windows(items) == pytest.approx([(.008 + .006 - .013) / 3, .007])
def test_a_window_can_start_on_the_close_the_last_one_ended():
    assert len(windows([("2026-10-06", "2026-10-13", .1), ("2026-10-13", "2026-10-20", .2)])) == 2
def test_level_needs_ten_windows():
    assert level([]) == "none"
    assert level([.01, .012] * 4 + [.01]) == "few"            # nine
    assert level([.01, .012] * 5) == "useful"
    assert level([-.01, -.012] * 5) == "useless"
    assert level([.05, -.05] * 5) == "few"
```

  Thêm test cho `span`: có 5 phiên sau điểm bắt đầu thì đo được, có 4 thì `done == 4` và `ret is None`; mã thiếu một phiên; ETF hết dữ liệu trước ngày ra thì `etf is None`.
- [ ] **Step 3: Viết nền chung.** `span` theo đúng quy tắc của `screen_backtest.forward_return` và `benchmark_return` (gọi lại hai hàm đó). Đợt: xếp theo `start`, đợt kết thúc ở `end` của lượt **đầu tiên**, lượt có `start` trước mốc đó thì vào đợt. Độ lệch chuẩn bằng 0 mà trung bình khác 0 thì coi là vượt ngưỡng.
- [ ] **Step 4: Test cho `picks`:** lợi nhuận theo tỷ trọng; hai bản cùng `as_of` chỉ giữ bản cuối; thiếu giá một mã được chọn thì bản đó không đo; thiếu mã khác thì trung bình rổ tính trên phần còn lại, dưới nửa rổ thì `basket is None`.
- [ ] **Step 5: Test cho `tranches`**
  - Không đợt nào đạt, `exposure_pct` 30, các mã tăng 10%: `plan == 0.03`, `all_in == 0.10`.
  - Đợt đạt lúc đóng cửa ngày D: mua ở giá đóng cửa phiên sau D. Giá phiên D tăng vọt không được vào lợi nhuận của phần mua thêm.
  - `cut` đạt thì tỷ trọng giảm từ phiên sau.
  - Đợt đạt sau phiên thứ 20 không có tác dụng.
  - Đợt không có `rule` và `breadth_rules`, hoặc cần `breadth` mà thiếu bản ghi của một phiên trong khoảng đo: có trong `unchecked`.
  - Bản không có `stance`: `reason == "no_stance"`.
- [ ] **Step 6: Viết `picks` và `tranches`.** Ngày đạt điều kiện lấy từ `rank.first_hit` và `rank.first_breadth_hit`; tỷ trọng lấy từ `rank.holdings_at` với ngày của phiên **trước**. Danh mục giữ số cổ phần (cho phép lẻ) và tiền mặt; chỉ cân lại khi tập đợt đã đạt thay đổi.
- [ ] **Step 7:** `pytest -q tests/test_ui_measure.py tests/test_rank.py tests/test_ui_backtest.py` và ruff. Kỳ vọng: qua hết.

### Task 2: Câu 3, 4 và 5

**Files:** Modify `tradingagents/ui/measure.py`, `tests/test_ui_measure.py`.

**Interfaces — Consumes:** `Prices`, `span`, `plans`. **Produces:**

```python
def stops(rankings, days: list[tuple[str, dict]], prices) -> list[dict]
    # {"day","symbol","stop","close","r5","r20","done","end5","end20"}, newest first; stop and close in VND of that day
def advice(days, prices) -> dict[str, list[dict]]        # "add" | "hold" | "trim" | "sell" -> lots
def ratings(entries: list[dict], prices) -> dict[str, list[dict]]   # "Buy" ... "Sell" -> lots
    # lot: {"day","symbol","ret","etf","diff","done","start","end"}, newest first
```

- [ ] **Step 1: Test cho `stops`**
  - Thủng, đóng cửa lại trên mức, rồi thủng lần nữa: hai lần. Ở dưới mức nhiều phiên liền: một lần.
  - Đóng cửa đúng bằng mức: không phải thủng.
  - Mức trong lần xem lại viết sau 09:00 ngày D (gồm báo cáo chiều ngày D): áp dụng từ phiên sau D. Viết lúc 07:54 thì áp dụng cho D.
  - Bản xếp hạng lưu lúc 12:43 ngày D: không áp dụng cho D (`rank._saved_by` với 09:00).
  - Mức của lần xem lại thắng mức của kế hoạch (`scan.stop_of`).
  - Mã chia cổ tức: giá thu thập 60.000, giá điều chỉnh nay là 54.000, mức 58.000. Đóng cửa điều chỉnh 53.000 không phải thủng (mức quy đổi 52.200); đóng cửa 52.000 là thủng.
  - Mức chỉ bằng lời: bỏ qua.
- [ ] **Step 2: Viết `stops`.** Phiên lấy từ nến của từng mã, bắt đầu từ ngày sớm nhất có kế hoạch hoặc lần xem lại. Tỷ lệ quy đổi lấy ở ngày ghi mức, không có trong `raw` thì ngày gần nhất trước đó, không có ngày nào thì bằng 1.
- [ ] **Step 3: Test cho `advice` và `ratings`**
  - Sáng và chiều cùng "hold" suốt ba ngày: một lượt, tính từ ngày đầu. "sell", "hold", "sell": ba lượt.
  - Mã vắng mặt ở một báo cáo rồi trở lại với cùng lời khuyên: vẫn là một lượt.
  - Bản ghi có `action` lạ: bỏ qua.
  - `ratings` chỉ nhận mã đuôi `.VN`, nhận cả mục đang chờ; hai mục cùng ngày, cùng mã chỉ tính mục cuối.
- [ ] **Step 4: Viết hai hàm**, rồi chạy `pytest -q tests/test_ui_measure.py` và ruff. Kỳ vọng: qua hết.

### Task 3: Tính, lưu và địa chỉ của máy chủ

**Files:** Create `tradingagents/ui/results.py`, `tests/test_ui_results.py`. Modify `tradingagents/ui/app.py`, `tradingagents/ui/views.py` (`chart`), `tests/test_ui_app.py`, `tests/test_ui_views.py`.

**Interfaces — Consumes:** mọi hàm của Task 1 và 2. **Produces:**

```python
SCHEMA_VERSION = 1
PACE_SECONDS = 1.2
def path(config, basket) -> Path                  # <results_dir>/results/<BASKET>.json
def load_prices(config, symbols, start, now, fetch=None, pace=PACE_SECONDS) -> tuple[measure.Prices, list[str]]   # prices, missing symbols
def compute(config, basket, now, fetch=None, index_bars=None, pace=PACE_SECONDS) -> dict      # writes nothing
class Results:                                    # one per app
    def __init__(self, config, basket, now, busy: Callable[[], bool], compute=compute)
    def view(self) -> dict
    def start(self) -> dict                       # RuntimeError when already running or busy
```

`GET /api/results` trả `view()`; `POST /api/results` (có `run_guard`) gọi `start()`, 409 kèm lý do khi bận. Dạng dữ liệu, cũng là kiểu trong `api.ts`:

```ts
type Level = "none" | "few" | "useful" | "useless";
type Summary = { mean: number | null; good: number; measured: number; windows: number; level: Level };
type ResultsView = {
  running: boolean; started_at: string | null; blocked: string | null;      // why the button is locked
  error: { at: string; message: string } | null; result: Results | null };
type Results = {
  schema_version: 1; computed_at: string; closes_to: string; title: string; sub: string;
  missing: string[]; skipped: string[];
  questions: { id: "picks" | "tranches" | "stops" | "advice" | "ratings"; answer: string; value: string; count: string; level: Level }[];
  picks: { h5: Summary; h20: Summary; rows: PickRow[] };                    // rows as measure.picks
  tranches: Summary & { saved: Mean; given_up: Mean; rows: TrancheRow[] };  // Mean = { mean: number | null; count: number }
  stops: Summary & { lower5: number; measured5: number; mean5: number | null; rows: StopRow[] };
  advice: Summary & { groups: Group[] }; ratings: Summary & { groups: Group[] };
  upcoming: { date: string; label: string }[] };
type Group = { key: string; side: 1 | 0 | -1; count: number; beat: number; mean: number | null; right: number | null; order: string | null; lots: Lot[] };
```

- [ ] **Step 1: Test cho `load_prices`:** trước 15:00 không có nến hôm nay, từ 15:00 thì có; `fetch` lỗi ở một mã thì mã đó nằm trong `missing`; thiếu `E1VFVN30` thì lỗi với câu "Không tải được giá ETF VN30."; `raw` đọc từ `market.db`, không có file thì rỗng.
- [ ] **Step 2: Test cho `compute`** trên bản ghi giả trong `tmp_path`: đủ năm câu; không có bản ghi nào thì mọi câu "none" và không lỗi; một file xếp hạng hoặc nhật ký hỏng thì có trong `skipped`, phần còn lại vẫn tính; nội dung và giờ của mọi file bản ghi không đổi.
- [ ] **Step 3: Viết `load_prices` và `compute`.** Giá qua `vnstock_source.fetch_bars` rồi `rank.closed_bars`; mã cần tải là các rổ đã xếp hạng, các mã có lời khuyên và kết luận. `start` là ngày bản ghi sớm nhất trừ 10 ngày. Kết luận đọc bằng `load_entries()` của memory log. Câu chữ theo `manKQ` (`kqH1`, `kqPhu`, `bangT`, `sap`), chọn theo số liệu, gồm cả các trường hợp mẫu không có: 20 phiên kém và 5 phiên hơn, cả hai cùng kém, bằng 0. `order` theo `ss` của `nhomH`. Mức của câu 1 dùng kỳ 20 phiên. Ngày dự kiến đếm thứ Hai tới thứ Sáu, trừ 01/01.
- [ ] **Step 4: Test cho `Results`:** `start` hai lần liền thì lần hai lỗi; `busy()` đúng thì lỗi và `blocked` có chữ "Đang có lệnh khác chạy."; `compute` lỗi thì file cũ còn nguyên, `error` có giờ, `running` là false; tạo đối tượng mới thì không bao giờ ở trạng thái đang tính; file kết quả hỏng hoặc khác `schema_version` thì `result` là null.
- [ ] **Step 5: Viết `Results`** với một luồng daemon và một khóa; ghi bằng `dataflows.files.write_json`. Lỗi hiện cho người dùng là câu ngắn, chi tiết vào log.
- [ ] **Step 6: Địa chỉ và biểu đồ.** Test: `POST` từ trang khác là 403, đang chạy lệnh là 409. `views.chart` của mã không giữ, không trong kế hoạch: trả nến, `levels` toàn null, không có mục kế hoạch, nếu mã có nến trong `market.db`; không có nến thì vẫn 404. Mã đang giữ và trong kế hoạch trả về y như cũ.
- [ ] **Step 7:** `pytest -q tests/test_ui_results.py tests/test_ui_app.py tests/test_ui_views.py tests/test_ui_cf_access_app.py` và ruff. Kỳ vọng: qua hết.

### Task 4: Màn chính trên trang

**Files:** Create `ui/src/resultsModel.ts`, `resultsModel.test.ts`, `ResultsScreen.tsx`, `ResultsScreen.test.tsx`. Modify `ui/src/api.ts`, `nav.ts`, `App.tsx`, `PageSearch.test.tsx`, `App.test.tsx`, `TasksScreen.tsx`, `styles.css`.

**Interfaces — Produces:** `resultsModel.ts`: `points(x: number | null): string` ("+0,2", "−1,3", "0,0", "—"), `percent(x: number | null): string` ("+1,4%"), `waiting(done: number, of: number): string` ("chờ, 4/5 phiên"), `LEVELS: Record<Level, string>`, `position(x: number, max: number): number` (0–100, kẹp trong 1–99). `ResultsScreen` nhận kết quả qua `GET /api/results`, hỏi lại mỗi 2 giây chỉ khi `running`.

- [ ] **Step 1: Test cho `resultsModel`** với các giá trị trên, gồm `points(-0.0004)` là "0,0" (không phải "−0,0").
- [ ] **Step 2: Test cho màn:** đủ năm dòng tóm tắt với số lượt và mức; đổi 5 và 20 phiên đổi cả bảng, số và mức của câu 1; bấm một dòng tóm tắt thì tiêu điểm tới đúng phần; hàng chờ hiện "—" và "chờ, 4/20 phiên"; trên 10 hàng thì có "Xem cả N bản"; "đúng" và "bán hụt" không mang lớp màu tăng, giảm.
- [ ] **Step 3: Test cho trạng thái:** chưa tính lần nào có nút "Tính"; đang tính khóa nút, giữ số cũ và ghi giờ cũ; xong; thiếu giá ghi tên mã; lỗi có "Thử lại"; bận ghi lý do; không đọc được máy chủ thì giữ số đang có.
- [ ] **Step 4: Viết màn và CSS.** Chép CSS dòng 211–241 của mẫu, đổi tên lớp sang tiếng Anh theo `styles.css`, dùng lại nút, chip và cột phụ có sẵn. Bảng dùng `role="table"` như mẫu.
- [ ] **Step 5: Menu.** Thêm `{ href: "#/results", label: "Kết quả", short: "Kết quả" }` giữa Báo cáo và Backtest. Cài đặt có `phone: false`, ẩn khỏi menu điện thoại bằng CSS; màn Tác vụ có liên kết "Cài đặt". Test: menu có 7 mục, ô tìm nhanh tìm được cả hai.
- [ ] **Step 6:** `npx vitest run` và `npm run typecheck`. Kỳ vọng: qua hết.

### Task 5: Màn con và đường về

**Files:** Create `ui/src/ResultsDetail.tsx`, `ResultsDetail.test.tsx`. Modify `ResultsScreen.tsx`, `App.tsx`, `Chart.tsx`, `ReportsScreen.tsx`, `ReportReader.tsx`, `styles.css` và test của chúng.

**Interfaces — Consumes:** `Results` và `resultsModel` của Task 4. **Produces:** địa chỉ `#/results?ranking=<id>`, `?advice=<add|hold|trim|sell>`, `?rating=<Buy…Sell>`; báo cáo mở từ đây có thêm `&from=results`.

- [ ] **Step 1: Test:** bản xếp hạng hiện từng mã, "hơn" hoặc "kém" so với trung bình rổ, bài học khi có, đợt không kiểm tra được khi có; nhóm hiện từng lượt gồm cả lượt chờ, nhóm Giữ và Hold không có cột đúng, sai; địa chỉ trỏ tới thứ không còn thì hiện màn chính.
- [ ] **Step 2: Test đường về:** từ màn con mở mã rồi bấm nút quay lại thì về đúng màn con; nút ghi "Kết quả"; mở báo cáo gốc rồi quay lại cũng vậy; mở báo cáo từ danh sách vẫn ghi "Danh sách báo cáo"; tiêu điểm trở lại hàng đã bấm.
- [ ] **Step 3: Viết.** Báo cáo gốc tìm qua danh sách báo cáo của máy chủ theo giờ trong `id`; không có thì ẩn nút.
- [ ] **Step 4: Biểu đồ của mã ngoài kế hoạch:** ghi "Không có trong kế hoạch và chưa nắm giữ.", không có mục cắt lỗ và vùng mua trống.
- [ ] **Step 5:** `npx vitest run` và `npm run typecheck`. Kỳ vọng: qua hết.

### Task 6: Tài liệu và kiểm tra thật

**Files:** Modify `HUONG_DAN.md`, `CLAUDE.md`, `docs/superpowers/HANDOFF.md`, `docs/codegraph/*`.

- [ ] **Step 1: Đối chiếu độc lập:** chạy `results.compute` trên bản ghi thật, chỉ đọc; so câu 1, 3, 4, 5 với `kq_probe.py` và `kq_probe2.py` trong thư mục tạm của phiên. Mỗi chỗ lệch phải giải thích được bằng một quy tắc trong spec.
- [ ] **Step 2: Chạy máy chủ tạm** với `results_dir` là bản sao trong thư mục tạm; bấm Tính lại, xem trong Chrome ở 1440, 1024 và 390px, tối và sáng, cạnh file mẫu. Không cuộn ngang ở 390px. Dừng máy chủ đã mở.
- [ ] **Step 3: Tài liệu:** cách đọc màn, bốn mức bằng chứng, vì sao cần hai tháng rưỡi và mười tháng. Chỉ dùng số giả.
- [ ] **Step 4: Toàn bộ:** `pytest -q`, ruff, `scripts/codegraph.py` rồi `--check`, `npx vitest run`, `npm run typecheck`, `npm run build`. Kỳ vọng: qua hết.
