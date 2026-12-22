# Khung chung của giao diện mới (phần 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Thay khung của web UI (màu, font, menu, tìm nhanh, dòng đầu màn, băng báo, dải lệnh) mà các màn cũ vẫn chạy bên trong.

**Architecture:** `/api/status` trả thêm phiên, loại giá, KILL và lệnh đang chạy. Một `StatusProvider` ở frontend đọc API này mỗi 10 giây; dòng đầu màn, băng báo, dải lệnh và màn Điều khiển cùng dùng nó. Chữ hiển thị nằm trong các hàm thuần ở `statusText.ts`. Biến màu giữ tên cũ, chỉ đổi giá trị.

**Tech Stack:** Python 3 + FastAPI, React 19, TypeScript 7, Vite 8, Vitest 5, CSS thuần, `@fontsource/source-sans-3`.

**Spec:** `docs/superpowers/specs/2026-12-22-ui-redesign-1-shell-design.md`. Mẫu: `docs/design/prototype-source.html` (các lớp `.khung .ray .nav .day .hop .tuoi .bang-bao .dai`).

## Global Constraints

- Không commit: người dùng yêu cầu mới commit. Mỗi task kết thúc bằng việc chạy test, không phải bằng commit.
- Không thêm thư viện nào ngoài `@fontsource/source-sans-3`. Không gọi CDN.
- Nhãn trên màn bằng tiếng Việt, đúng từng chữ trong bảng của spec. Tên trong code, docstring, comment bằng tiếng Anh.
- `/api/status` chỉ đọc file và bộ nhớ, không bỏ trường nào đang có.
- Không có nút Mua, Bán hay đặt lệnh.
- Liên kết sâu cũ (`#/control?report=`, `?filter=`, `?section=`, `#/?section=`, `#/?symbol=`, `#/chart/<MÃ>`, `#/office?room=`) vẫn chạy.
- Không đụng `tradingagents/llm_clients/`. Không chạy `tradingagents executions --capture`.
- Lệnh kiểm tra: `.venv/bin/python -m pytest -q`; `uvx ruff check tradingagents cli tests`; trong `ui/`: `npx vitest run`, `npm run build`.

## Review Focus

1. **Trang mới, server cũ:** sau `npm run build` mà chưa khởi động lại `tradingagents ui`, `/api/status` thiếu `phase`, `price`, `kill`, `run`. Khung vẫn phải hiện, phần thiếu bị ẩn, không trắng trang. (Task 3)
2. **Mở trang khi server đã tắt:** chưa từng đọc được lần nào. Băng ghi "Mất kết nối tới TradingAgents." không kèm giờ, menu vẫn bấm được. (Task 3, 5)
3. **TCBS còn dưới một phút:** ghi "dưới 1 phút", không ghi "0 phút" hay số âm. (Task 3)
4. **Lỗi quét rất dài hoặc rỗng:** băng xuống dòng, không đẩy tràn ngang; `error` rỗng thì câu kết thúc bằng dấu chấm, không có dấu hai chấm treo. (Task 5)
5. **Chạy lại đúng lệnh cũ trong cùng một phút:** dải phải hiện lại dù lần trước đã bấm bỏ. (Task 5)

## Các file

| File | Vai trò |
|---|---|
| `tradingagents/ui/views.py` | `status()` thêm `day phase price kill run` |
| `tradingagents/ui/runner.py`, `app.py` | `ticker` trong trạng thái lệnh; truyền basket và runner vào `status()` |
| `ui/src/status.tsx` (mới) | `StatusProvider`, `useStatus`: chỗ đọc `/api/status` duy nhất |
| `ui/src/statusText.ts` (mới) | Hàm thuần ra chữ của dòng đầu màn, băng báo, dải lệnh |
| `ui/src/StatusLine.tsx`, `SystemBanners.tsx`, `RunStrip.tsx` (mới) | Ba phần của khung |
| `ui/src/App.tsx`, `nav.ts`, `PageSearch.tsx`, `ThemeButton.tsx` | Khung, menu, tìm nhanh |
| `ui/src/StatusBar.tsx`, `Control.tsx`, `Dashboard.tsx`, `Chart.tsx` | Chỗ mới của thông tin hệ thống; bỏ băng trùng; câu báo mã lạ |
| `ui/src/styles.css`, `main.tsx`, `package.json` | Màu, font, bố cục khung |

---

### Task 1: `/api/status` cho khung

**Files:**
- Modify: `tradingagents/ui/views.py` (`status`, `office`), `tradingagents/ui/runner.py` (`status`), `tradingagents/ui/app.py` (`/api/status`, `/api/run`)
- Test: `tests/test_ui_views.py`, `tests/test_ui_runner.py`, `tests/test_ui_app.py`

**Interfaces — Produces:**
- `views.status(config: dict, loop, now: datetime, basket: str = "VN30", runner=None) -> dict`: các khóa cũ, cộng `day: str`, `phase: "none"|"before"|"open"|"after"`, `price: {"kind": "live"|"last"|"close", "at": str} | None`, `kill: bool`, `run: dict | None`.
- `runner.status()` thêm `"ticker": str | None`.

- [ ] **Step 1: Viết test hỏng** trong `tests/test_ui_views.py` (dùng `_records`, `_live`, `config` có sẵn; 2026-11-09 là thứ Hai)

```python
def _at(hour, minute=0, day=9):
    return datetime(2026, 11, day, hour, minute, tzinfo=rank.HANOI)


@pytest.mark.unit
@pytest.mark.parametrize(("now", "phase"), [
    (_at(8, 59), "before"), (_at(9), "open"), (_at(14, 59), "open"), (_at(15), "after"),
    (_at(10, day=8), "none"),          # a Sunday
])
def test_status_says_the_phase_of_the_day(config, now, phase):
    s = views.status(config, None, now)
    assert s["phase"] == phase and s["day"] == now.date().isoformat()


@pytest.mark.unit
def test_status_price_follows_the_day(config):
    assert views.status(config, None, _at(8, 30))["price"] is None
    _records(config)
    assert views.status(config, None, _at(8, 30))["price"] == {"kind": "close", "at": "2026-11-06"}
    _live(config)
    assert views.status(config, None, _at(10))["price"] == {"kind": "live", "at": "09:58"}
    assert views.status(config, None, _at(15, 20))["price"] == {"kind": "last", "at": "09:58"}
    daily.write_day(config, "VN30", DAY, "evening", {"closes": {"VNINDEX": 1730.0}})
    assert views.status(config, None, _at(16))["price"] == {"kind": "close", "at": DAY}


@pytest.mark.unit
def test_status_ignores_points_without_prices_and_a_holidays_scan(config):
    _records(config)
    daily.write_top(config, "VN30", DAY, "scans", {"last_at": "09:04", "points": [{"at": "09:04", "prices": {}}]})
    assert views.status(config, None, _at(9, 5))["price"] == {"kind": "close", "at": "2026-11-06"}
    loop = _live(config)
    loop.state.no_session = DAY
    s = views.status(config, loop, _at(10))
    assert s["phase"] == "none" and s["price"] == {"kind": "close", "at": "2026-11-06"}


@pytest.mark.unit
def test_status_carries_the_kill_switch_and_the_run(config, monkeypatch):
    run = {"status": "running", "command": "research", "ticker": "HPG"}
    s = views.status(config, None, _at(10), runner=SimpleNamespace(status=lambda: run))
    assert s["kill"] is False and s["run"] == run
    monkeypatch.setattr(views.guard, "killed", lambda _config: True)
    s = views.status(config, None, _at(10))
    assert s["kill"] is True and s["run"] is None
```

  Trong `tests/test_ui_runner.py`, `test_status_names_the_ticker`: thay `cli.run.run_analysis` bằng hàm rỗng, chạy `start("research", config, "VN30", ticker="HPG")` rồi `status()["ticker"] == "HPG"`; chạy tiếp `start("morning", …)` theo mẫu `test_run_morning` thì `status()["ticker"] is None`.
  Trong `tests/test_ui_app.py`: `GET /api/status` với hồ sơ rỗng trả `price` là `None`, `run` là `None`; `GET /api/run` không có runner có khóa `ticker` bằng `None`.

- [ ] **Step 2:** Chạy `.venv/bin/python -m pytest -q tests/test_ui_views.py tests/test_ui_runner.py tests/test_ui_app.py`. Phải hỏng vì `KeyError: 'phase'` và `'ticker'`.

- [ ] **Step 3: Viết code.** Trong `views.py` thêm `_phase(now: datetime, no_session: bool) -> str` (cuối tuần hoặc `no_session` → `none`; còn lại dùng `rank.session_open`/`session_closed`) và `_price_stamp(days: list[tuple[str, dict]], day: str, phase: str) -> dict | None`. Hàm sau theo thứ tự: có báo cáo chiều của `day` → `close`/`day`; `phase` khác `none` và có điểm quét với `prices` khác rỗng → giờ của điểm cuối như vậy, `last` khi `phase == "after"`, còn lại `live`; ngày cuối của `_evenings` → `close`; không có gì → `None`. `no_session` lấy từ `scan_status`, để `loop.state` vẫn chỉ được đọc một lần. `office()` đang gọi `status(...)["docgraph"]`: tách `_docgraph(config) -> dict` và gọi nó ở cả hai nơi, tránh đọc nhật ký hai lần.

- [ ] **Step 4:** Chạy lại lệnh ở Step 2, cộng `tests/test_ui_office.py`. Phải qua hết.

---

### Task 2: Màu và font

**Files:**
- Modify: `ui/package.json` (qua npm), `ui/src/main.tsx`, `ui/src/styles.css:1-37`
- Test: `ui/src/Shell.test.tsx` (khối `describe("styles.css")`), Create: `ui/src/contrast.test.ts`

**Interfaces — Produces:** các biến CSS trong bảng màu của spec; `--fs-1..7`, `--sp-1..6`, `--r-1`, `--r-2` khai báo ở `:root`.

- [ ] **Step 1: Sửa test màu.** Trong `Shell.test.tsx`, danh sách `names` thêm `line-strong`, `text-2`, `flat`, `on-warn`; `dark` và `light` đổi sang giá trị trong bảng của spec, bảy biến của Văn phòng AI giữ giá trị cũ. Bốn khối theme vẫn phải khớp như test hiện nay.

- [ ] **Step 2: Viết `contrast.test.ts`.** Đọc hai khối `[data-theme]` từ `styles.css`, tính tỉ lệ tương phản WCAG 2 (độ sáng tương đối), và với mỗi theme:

```ts
const INK = ["text", "text-2", "muted", "up", "down", "flat", "warn"];
const PAPER = ["bg", "panel", "panel-2", "warn-bg"];
test.each(["dark", "light"])("%s: every ink reads on every paper (4.5:1)", (theme) => {
  for (const ink of INK) for (const paper of PAPER)
    expect(ratio(vars[theme][ink], vars[theme][paper]), `${ink} on ${paper}`).toBeGreaterThanOrEqual(4.5);
});
```

- [ ] **Step 3:** `cd ui && npx vitest run src/Shell.test.tsx src/contrast.test.ts`. Test màu phải hỏng.

- [ ] **Step 4: Viết code.** `npm install @fontsource/source-sans-3`. `main.tsx` nhập sáu file `latin-400.css latin-600.css latin-ext-400.css latin-ext-600.css vietnamese-400.css vietnamese-600.css` của gói, trước `./styles.css`. `:root` dùng `font-family: "Source Sans 3", "Segoe UI", system-ui, sans-serif`, cỡ 14px giữ nguyên. Đổi giá trị ở cả bốn khối theme.

- [ ] **Step 5:** Chạy `npx vitest run && npm run build`. Phải qua. `ls dist/assets | grep woff2` phải có file `vietnamese` ở cả 400 và 600; `grep -rE "fonts\.(googleapis|gstatic)" dist` không ra gì.

---

### Task 3: Nguồn trạng thái chung và dòng đầu màn

**Files:**
- Create: `ui/src/status.tsx`, `ui/src/statusText.ts`, `ui/src/StatusLine.tsx`
- Modify: `ui/src/api.ts` (`Status`, `RunStatus`), `ui/src/fixtures.ts` (`status`)
- Test: `ui/src/status.test.tsx`, `ui/src/statusText.test.ts`

**Interfaces — Produces:**

```ts
// api.ts: fields a server older than the page does not send are optional
export type Phase = "none" | "before" | "open" | "after";
export type Status = { /* existing */ day?: string; phase?: Phase; price?: { kind: PriceKind; at: string } | null;
  kill?: boolean; run?: RunStatus | null };
export type RunStatus = { /* existing */ ticker?: string | null };

// status.tsx
export type StatusState = { status: Status | null; lost: boolean; lastOk: string | null; refresh: () => void };
export function StatusProvider({ children }: { children: ReactNode }): JSX.Element;
export function useStatus(): StatusState;

// statusText.ts
export type Part = { text: string; warn: boolean; link?: { href: string; label: string } };
export type Trouble = "lost" | "failing" | "stale" | null;
export function trouble(s: StatusState): Trouble;
export function dayText(status: Status): string | null;
export function priceText(status: Status, t: Trouble): Part | null;
export function tcbsText(tcbs: Tcbs): Part;
```

- [ ] **Step 1: Viết test hỏng.** `statusText.test.ts`, với `S` là fixture `status` có `day: "2026-12-22"`, `phase: "open"`, `price: {kind: "live", at: "10:42"}`:

```ts
test.each([["none", "không có phiên"], ["before", "trước phiên"], ["open", "trong phiên"], ["after", "sau phiên"]])(
  "phase %s", (phase, text) => expect(dayText({ ...S, phase } as Status)).toBe(`Thứ Ba 22/12/2026, ${text}`));
test("Sunday has its own name", () =>
  expect(dayText({ ...S, day: "2026-12-20", phase: "none" })).toBe("Chủ Nhật 20/12/2026, không có phiên"));

test.each([
  [{ kind: "live", at: "10:42" }, null, "Giá đang khớp, quét lúc 10:42", false],
  [{ kind: "last", at: "14:58" }, null, "Giá quét cuối phiên 14:58", false],
  [{ kind: "close", at: "2026-12-21" }, null, "Giá đóng cửa 21/12", false],
  [null, null, "Chưa quét giá lần nào", false],
  [{ kind: "live", at: "10:42" }, "stale", "Số cũ, quét lúc 10:42", true],
  [{ kind: "live", at: "10:42" }, "lost", "Số cũ, quét lúc 10:42", true],
  [{ kind: "close", at: "2026-12-22" }, "lost", "Giá đóng cửa 22/12", false],
])("price %j with trouble %s", (price, t, text, warn) =>
  expect(priceText({ ...S, price } as Status, t as Trouble)).toMatchObject({ text, warn }));

const tc = (o: Partial<Tcbs>) => tcbsText({ signed_in: true, expired: false, expires_at: "2026-12-22T17:02+07:00", seconds_left: 22800, ...o });
test("TCBS", () => {
  expect(tc({})).toEqual({ text: "TCBS còn 6 giờ 20 phút", warn: false });
  expect(tc({ seconds_left: 3540 })).toMatchObject({ text: "TCBS còn 59 phút", warn: true, link: { label: "Đăng nhập lại" } });
  expect(tc({ seconds_left: 40 }).text).toBe("TCBS còn dưới 1 phút");
  expect(tc({ signed_in: false, expired: true, seconds_left: 0 })).toMatchObject({ text: "TCBS đã hết hạn lúc 17:02", warn: true });
  expect(tc({ signed_in: false, expires_at: null, seconds_left: null })).toMatchObject({ text: "TCBS chưa đăng nhập", link: { href: "#/control?section=login", label: "Đăng nhập" } });
  expect(tc({ expires_at: null, seconds_left: null })).toMatchObject({ text: "TCBS chưa rõ hạn", warn: true });
});

test("an older server: missing parts are hidden", () => {
  const { day, phase, price, kill, run, ...old } = S;
  expect(dayText(old)).toBeNull();
  expect(priceText(old, null)).toBeNull();     // absent, unlike null, which means never scanned
});
```

  Test cho `trouble`: `lost` thắng tất cả; `failing` cần `scan.red` và `scan.in_session`; `stale` cần `scan.stale` và `price.kind === "live"`; ngoài ra `null`.
  `status.test.tsx` (đồng hồ giả, `fetch` giả, một component in `useStatus()` ra JSON): đọc ngay khi mở; đọc lại sau 10 giây; không đọc khi tab ẩn; đọc ngay khi có `visibilitychange` sang hiện; lỗi lần một thì `lost` sai, lần hai thì `lost` đúng, `status` giữ số cũ và `lastOk` là giờ Hà Nội của lần đọc được cuối; đọc được lại thì `lost` sai; lỗi ngay từ đầu thì `status` và `lastOk` là `null`; tháo component thì không còn timer.

- [ ] **Step 2:** `npx vitest run src/status.test.tsx src/statusText.test.ts`. Phải hỏng vì chưa có module.

- [ ] **Step 3: Viết code.** `StatusLine` vẽ `<div className="status-line">` gồm ba phần, phần cảnh báo có lớp `warn`, liên kết đi kèm. Chưa có `status` và chưa `lost`: "Đang tải số liệu". Giờ Hà Nội dùng `Intl.DateTimeFormat` với `timeZone: "Asia/Ho_Chi_Minh"`.

- [ ] **Step 4:** Chạy lại lệnh ở Step 2 và `npm run typecheck`. Phải qua.

---

### Task 4: Khung, menu, tìm nhanh

**Files:**
- Modify: `ui/src/nav.ts`, `ui/src/App.tsx`, `ui/src/PageSearch.tsx`, `ui/src/ThemeButton.tsx`, `ui/src/styles.css` (khối "Shell" và "Page search")
- Test: `ui/src/App.test.tsx`, `Shell.test.tsx`, `ShellEdges.test.tsx`, `PageSearch.test.tsx`, `ThemeButton.test.tsx`

**Interfaces:**
- Consumes: `StatusProvider`, `StatusLine` (Task 3).
- Produces: `NAV: { href: string; label: string; short: string | null }[]` (`short: null` là không có trong menu điện thoại); `activeHref(hash: string): string`; trong `Shell`, thứ tự DOM trong cột phải là chỗ cho băng báo và dải lệnh (Task 5), rồi `<main id="main">` chứa `StatusLine` và nội dung.

- [ ] **Step 1: Sửa và thêm test.**

```ts
expect(NAV.map((i) => [i.href, i.label, i.short])).toEqual([
  ["#/", "Hôm nay", "Hôm nay"], ["#/account", "Tài khoản", "Tài khoản"],
  ["#/control?section=reports", "Báo cáo", "Báo cáo"], ["#/replay", "Backtest", "Backtest"],
  ["#/control", "Tác vụ và hệ thống", "Tác vụ"], ["#/office", "Văn phòng AI", null]]);

test.each([
  ["", "Dashboard screen", "Hôm nay"], ["#/xyz", "Dashboard screen", "Hôm nay"],
  ["#/?section=alerts", "Dashboard screen", "Hôm nay"], ["#/account", "Account screen", "Tài khoản"],
  ["#/replay", "Backtest screen", "Backtest"], ["#/office?room=risk", "Office screen", "Văn phòng AI"],
  ["#/control", "Control screen", "Tác vụ và hệ thống"], ["#/control?section=run", "Control screen", "Tác vụ và hệ thống"],
  ["#/control?section=login", "Control screen", "Tác vụ và hệ thống"],
  ["#/control?section=reports", "Control screen", "Báo cáo"], ["#/control?report=a.md", "Control screen", "Báo cáo"],
  ["#/control?filter=research", "Control screen", "Báo cáo"],
])("hash %j shows %s and marks only %s", …)          // same body as the current test
// "#/chart/TCB" marks "Hôm nay"; "#/reports" redirects to "#/control?section=reports"
```

  Bỏ các test ngăn kéo, thứ tự thanh trên, và "status bar ends the content". Giữ test bỏ qua tới nội dung, Ctrl+K chữ hoa, giao diện còn sau khi đổi màn. Thêm: bấm menu tới địa chỉ không có tham số thì `window.scrollTo` được gọi với `(0, 0)`, tới `#/control?section=reports` thì không.
  Test tìm nhanh: nút tên "Tìm màn hoặc mã" có `aria-expanded`; bấm hoặc Ctrl/⌘+K mở hộp và focus vào combobox "Tìm màn hoặc mã"; ô trống hiện sáu màn; `suggest("hpg")` có `{ href: "#/chart/HPG", label: "HPG", hint: "Chi tiết mã" }`; `suggest("bao")` có "Báo cáo" đứng trước mã "BAO"; không khớp thì "Không tìm thấy màn hay mã nào."; Escape và nút "Đóng" đóng hộp, xóa chữ, trả focus về nút; bấm ra ngoài hoặc chọn kết quả thì đóng; mũi tên và Enter như test hiện có.
  Test nút giao diện: chữ là "Giao diện: Tối" / "Giao diện: Sáng" / "Giao diện: Theo hệ thống"; tên truy cập giữ nguyên.
  Test CSS: cột trái `208px`; khối `@media (max-width: 760px)` có menu `position: fixed` dính đáy và `min-height: 44px`; không còn `.topbar`, `.scrim`, `.only-narrow`.

- [ ] **Step 2:** `npx vitest run src/App.test.tsx src/Shell.test.tsx src/ShellEdges.test.tsx src/PageSearch.test.tsx src/ThemeButton.test.tsx`. Phải hỏng.

- [ ] **Step 3: Viết code.**
  - Một `<nav aria-label="Các màn">` duy nhất, CSS đưa xuống đáy ở 760px. Mỗi mục là `<a href aria-label={label}>` với hai `span` dài và ngắn; mục có `short: null` ẩn ở 760px.
  - Tách `Shell` khỏi phần chọn màn, bọc bằng `StatusProvider`. Bỏ ngăn kéo, `inert`, `TopbarInfo` và `StatusBar` khỏi khung.
  - `PageSearch` không còn nhận `onShortcut`. Danh sách màn lấy từ `NAV`, ghi chú là "Màn".
  - Kích thước lấy từ `.khung .ray .nav .day .tim .hop` của prototype, đổi sang biến `--fs-* --sp-* --r-*`. `main` chừa 54px cộng `env(safe-area-inset-bottom)` ở đáy trên điện thoại.
  - Menu điện thoại có `z-index` dưới 40, để bảng chi tiết phòng (`.room-panel-layer`) vẫn phủ lên nó.

- [ ] **Step 4:** `npx vitest run && npm run typecheck`. Phải qua hết.

---

### Task 5: Băng báo và dải lệnh

**Files:**
- Create: `ui/src/SystemBanners.tsx`, `ui/src/RunStrip.tsx`
- Modify: `ui/src/statusText.ts`, `ui/src/App.tsx`, `ui/src/styles.css`
- Test: `ui/src/statusText.test.ts`, `ui/src/SystemBanners.test.tsx`, `ui/src/RunStrip.test.tsx`

**Interfaces:**
- Consumes: `StatusState`, `trouble`, `useStatus` (Task 3).
- Produces:

```ts
export type Banner = { id: "kill" | "lost" | "failing" | "stale"; text: string; action: "retry" | "tasks" | null };
export function banners(s: StatusState): Banner[];
export type Strip = { state: "running" | "done" | "error"; text: string; href: string };
export function runStrip(run: RunStatus): Strip | null;     // null when idle or the command is unknown
```

- [ ] **Step 1: Viết test hỏng.** `banners`:

| Trạng thái | Kết quả |
|---|---|
| bình thường | `[]` |
| `kill` | "Khóa lệnh KILL đang bật. Chỉ tắt được ngoài giao diện này.", `action: null` |
| `lost`, `lastOk: "10:44"` | "Mất kết nối tới TradingAgents từ 10:44. Mọi màn đang giữ số cũ.", `retry` |
| `lost`, `status` và `lastOk` là `null` | "Mất kết nối tới TradingAgents.", `retry` |
| quét lỗi, `failures: 3`, `last_try: "10:48"`, `error: "timeout"` | "Quét giá lỗi 3 lần liên tiếp, lần cuối lúc 10:48: timeout", `tasks` |
| như trên, `error: null` | "Quét giá lỗi 3 lần liên tiếp, lần cuối lúc 10:48." |
| như trên, `in_session: false` | `[]` |
| số cũ, giá `live` lúc 10:42 | "Số liệu đã cũ. Lần quét gần nhất lúc 10:42, bình thường quét mỗi 2 phút.", `tasks` |
| `stale` nhưng giá `close` | `[]` |
| `kill`, quét lỗi và số cũ cùng lúc | `["kill", "failing"]` |
| `lost`, dữ liệu đọc lần cuối đang quét lỗi | `["lost", "failing"]` |

  `runStrip`: đủ 12 tổ hợp lệnh × trạng thái, chữ như bảng "Dải lệnh" của spec, "started" tính như "running". `done` với `report: "HPG 1.md"` → `#/control?report=HPG%201.md`; không có `report` → `#/control?section=run`. Phân tích không có `ticker` → "Đang phân tích một mã" / "Đã phân tích xong" / "Phân tích mã đã dừng vì lỗi".

  `RunStrip.test.tsx`: lệnh đã xong từ trước khi mở tab thì không hiện; thấy chạy rồi xong thì hiện "Xong"; bấm dải thì nó mất và địa chỉ đổi; ở `#/control` không hiện, và rời `#/control` sau khi lệnh đã xong thì cũng không hiện lại; bấm bỏ rồi thấy lệnh chạy lần nữa với cùng `started_at` thì hiện lại.
  `SystemBanners.test.tsx`: "Thử lại" gọi `refresh`; "Xem tác vụ" là liên kết tới `#/control?section=run`; mỗi băng có `role="status"`.

- [ ] **Step 2:** Chạy ba file test. Phải hỏng.

- [ ] **Step 3: Viết code.** `RunStrip({ route }: { route: string })` giữ một cờ `watched`: bật khi thấy đang chạy; tắt khi bấm, hoặc khi lệnh không còn chạy mà `route` là `#/control`. CSS theo `.bang-bao` và `.dai`, chữ băng có `overflow-wrap: anywhere`; thêm vào test CSS.

- [ ] **Step 4:** `npx vitest run`. Phải qua.

---

### Task 6: Các màn cũ trong khung mới

**Files:**
- Modify: `ui/src/Control.tsx`, `ui/src/StatusBar.tsx`, `ui/src/Dashboard.tsx:6-19`, `ui/src/Chart.tsx:157`
- Test: `Control.test.tsx`, `ControlDeepLink.test.tsx`, `StatusBar.test.tsx`, `Dashboard.test.tsx`, `Chart.test.tsx`

**Interfaces — Consumes:** `useStatus()` (Task 3), `TopbarInfo` (có sẵn).

- [ ] **Step 1: Sửa và thêm test.**
  - `Control` lấy `status` từ `useStatus()`; các test dựng `<Control />` được bọc `StatusProvider`. Trong một lượt mở màn chỉ có một nguồn gọi `/api/status`. Đăng nhập xong thì gọi `refresh()`.
  - Khối đăng nhập hiện khi `seconds_left < 3600`, với chữ "Đăng nhập TCBS còn 59 phút"; từ 3600 giây trở lên thì ẩn. Test AC-16 hiện có dùng 82800 giây hoặc giá trị lớn hơn một giờ.
  - Cuối `#/control` có `StatusBar` (TCBS, vòng quét, DocGraph, Collect) và `TopbarInfo` (LLM, tên máy chủ). Không màn nào khác, trừ Văn phòng AI, gọi `/api/office`.
  - Dashboard: với `scan.red`, `scan.stale`, `tcbs.expired`, sắp hết hạn, `no_session` thì không có băng nào; với `scan.book_error` thì vẫn có "Không đọc được tài khoản".
  - Chart: lỗi 404 của mã `XYZ` ghi "Chưa có dữ liệu cho mã XYZ. Chỉ xem được mã trong kế hoạch hoặc đang giữ."; lỗi khác vẫn ghi "Lỗi tải biểu đồ: …".

- [ ] **Step 2:** Chạy năm file test. Phải hỏng ở các điểm mới.

- [ ] **Step 3: Viết code.** `StatusBar` nhận `status` qua tham số, bỏ phần tự đọc API; `StatusBarView` giữ nguyên. `getJSON` ném lỗi dạng `"<path>: <status>"`; nhận biết 404 bằng đuôi `: 404`. Liên kết quay lại ở Chart đổi thành "← Hôm nay".

- [ ] **Step 4:** `npx vitest run && npm run build`. Phải qua hết.

---

### Task 7: Hướng dẫn, code graph, chạy thật

**Files:**
- Modify: `HUONG_DAN.md` mục 3m, `docs/superpowers/HANDOFF.md`, `docs/codegraph/*` (sinh tự động)

- [ ] **Step 1:** Viết lại "Khung trang" trong mục 3m: menu, menu điện thoại, tìm nhanh, dòng đầu màn, băng báo, dải lệnh, ba chế độ giao diện, chỗ mới của LLM/DocGraph/Collect. Sửa câu "Mở trang không kèm đường dẫn…" thành mở **Hôm nay**, và mọi chỗ nói Dashboard có băng quét lỗi, số cũ hay TCBS. Giữ các chuỗi mà `tests/test_ui_docs.py`, `deepLinkDocs.test.ts`, `officeDocs.test.ts` kiểm tra. `HANDOFF.md` thêm mục "Thiết kế lại giao diện": năm phần, phần 1 xong, phần 2 tiếp theo.
- [ ] **Step 2:** `.venv/bin/python scripts/codegraph.py && .venv/bin/python scripts/codegraph.py --check`.
- [ ] **Step 3:** Chạy toàn bộ: pytest, ruff (chỉ còn các cảnh báo cũ của upstream, nếu có), vitest, build. Ghi lại số test thật.
- [ ] **Step 4: Chạy thật, chỉ đọc.** Chép `logs/journal/VN30` và `logs/rankings` sang `results_dir` tạm trong scratchpad, ghi hash nhật ký thật, chạy `tradingagents ui` với `results_dir` đó trên một cổng khác 8700. Bằng Chrome, xem `#/`, `#/account`, `#/control`, `#/control?section=reports`, `#/replay`, `#/office`, `#/chart/<mã đang giữ>` ở 1440, 1024, 390px, tối và sáng. Kiểm tra: không tràn ngang ngoài bảng tự cuộn (`document.documentElement.scrollWidth <= innerWidth`); menu điện thoại không che nội dung cuối; tiếng Việt hiện bằng Source Sans 3; tắt server thì sau khoảng 20 giây có băng mất kết nối, bật lại thì băng mất. Không bấm nút chạy lệnh. Hash nhật ký thật phải không đổi.
- [ ] **Step 5:** Tắt server đã bật. Báo cáo: file đã sửa, số test, ảnh, những gì chưa kiểm tra được (trong phiên thật, máy đọc màn hình).
