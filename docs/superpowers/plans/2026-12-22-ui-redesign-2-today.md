# Hôm nay và Chi tiết một mã (phần 2) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Thay Dashboard, Biểu đồ và Văn phòng AI bằng hai màn Hôm nay và Chi tiết một mã, mọi nơi nói cùng một điều về cùng một mã.

**Architecture:** Quy tắc "mã này có việc gì" là một hàm thuần trong `scan.py`, máy quét và `views` cùng gọi. Lần quét ghi thêm vào nhật ký: cảnh báo đang đúng, mục tiêu tỷ trọng, các đợt đã tới. `/api/overview` trả đủ số cho từng mã; `ui/src/today.ts` gồm các hàm thuần đổi số thành nhóm, tiêu đề và câu; component chỉ vẽ.

**Tech Stack:** Python 3 + FastAPI, React 19, TypeScript 7, Vitest 5, CSS thuần, lightweight-charts 5 (đã có).

**Spec:** `docs/superpowers/specs/2026-12-22-ui-redesign-2-today-design.md`. Mẫu: `docs/design/prototype-source.html` dòng 226–257 (Hôm nay), 258–292 (Chi tiết).

## Global Constraints

- Không commit. Mỗi task kết thúc bằng chạy test.
- Không thêm thư viện, không gọi CDN. Không có nút Mua, Bán, đặt lệnh.
- Nhãn trên màn bằng tiếng Việt, đúng từng chữ trong spec và kế hoạch này. Tên trong code, docstring, comment bằng tiếng Anh.
- API chỉ thêm trường. Đọc màn hình không gọi mạng, không gọi model.
- Giá đang khớp không được gọi là giá đóng cửa. Số không phải của hôm nay phải ghi ngày.
- Biến màu và lớp CSS dùng lại của phần 1; không đặt chữ `--up`/`--down` trên `--accent-bg`. Màu không phải dấu hiệu duy nhất: luôn kèm chữ hoặc dấu.
- Không đụng `tradingagents/llm_clients/`. Không chạy `tradingagents executions --capture`. Không ghi vào `~/.tradingagents`.
- Kiểm tra: `.venv/bin/python -m pytest -q`; `uvx ruff check tradingagents cli tests`; trong `ui/`: `npx vitest run`, `npm run build`.

## Review Focus

1. **Nhật ký cũ:** `scans` không có `active`, `targets`, `met`. Cảnh báo coi là còn đúng, mục tiêu lấy từ báo cáo chiều hoặc `rank.allocate`. (Task 1, 2)
2. **Thiếu giá hoặc thiếu cắt lỗ của một mã:** hàng vẫn hiện, ghi "—" hoặc "Chưa có mức cắt lỗ", không có `NaN`. (Task 2, 3, 4)
3. **Báo cáo chiều chạy không có tài khoản, hoặc chạy trước 15:00:** không được kết luận về giá đóng cửa, không làm mất danh mục. (Task 2, 3)
4. **Trang mới, máy chủ cũ:** thiếu `todo`, `phase`, `active`, `tile`; mã hiện trong một nhóm "Danh mục và kế hoạch". (Task 3, 5)
5. **Mã mới có vài phiên, hoặc giá vốn ngoài thước:** biểu đồ không vỡ, thước giữ điểm ở mép kèm mũi tên. (Task 4, 5)

## Các file

| File | Vai trò |
|---|---|
| `tradingagents/scan.py`, `daily.py`, `rank.py` | `todo`, `stop_of`, `latest_review`; lần quét ghi thêm trường |
| `tradingagents/ui/views.py` | Trường mới của overview, chart, status; bỏ phần office |
| `ui/src/today.ts` (mới) | Hàm thuần: nhóm, tiêu đề, câu vì sao, nhãn ngày |
| `ui/src/Today.tsx`, `TodaySide.tsx`, `AfterSession.tsx`, `Ruler.tsx`, `CopyCommand.tsx` (mới) | Màn Hôm nay |
| `ui/src/Chart.tsx` | Màn Chi tiết |
| `ui/src/nav.ts`, `App.tsx`, `TopbarInfo.tsx`, `SystemBanners.tsx` | Chuyển hướng, nguồn LLM, vùng báo |
| Xóa | `Dashboard`, `Office`, `RoomPanel`, `PriceBoard` và test, `office*.test.ts`, `roomPanelStyles.test.ts`, `tests/test_ui_office.py` |

---

### Task 1: Một quy tắc cho máy quét và màn hình

**Files:** Modify `tradingagents/scan.py`, `tradingagents/daily.py`, `tradingagents/rank.py` (đổi `_MIN_ORDER_PCT` thành `MIN_ORDER_PCT`). Test `tests/test_scan.py`.

**Interfaces — Produces:**
- `daily.latest_review(days: list[tuple[str, dict]], day: str, before_evening: bool = False) -> tuple[str | None, dict[str, dict]]`: ngày và các vị thế (theo mã viết hoa) của lần xem lại mới nhất tới `day`; trong một ngày `evening` trước `morning`; `before_evening` bỏ qua `evening` của chính `day`. `scan.latest_levels` gọi hàm này và giữ kiểu trả về cũ.
- `scan.stop_of(review: dict | None, pick: dict | None, price: float | None) -> float | None`: mức của lần xem lại, không có thì mức đầu tiên của kế hoạch nằm trong nửa tới gấp đôi giá (không có giá thì mức đầu tiên).
- `scan.todo(pick, review, *, held: bool, share: float | None, target: float | None, met: set[int], planned: bool, cash: float | None = None, price: float | None = None) -> str | None`: `"sell" | "trim" | "buy" | "wait" | None`. `share`, `target` tính bằng % vốn; `planned` là có xếp hạng kèm `stance`; `cash=None` thì không xét tiền.
- Nhật ký `scans` thêm: `active: list[str]` (`Alert.key` của lần quét mới nhất), `targets: dict[str, float] | None`, `met: list[int]`, `ranked_on: str | None`. Ghi cùng chỗ với `last_at`, nên một lần quét chậm ghi muộn không đè lần mới.

- [ ] **Step 1: Viết test hỏng**

```python
HOLD, ADD, LATER = ({"symbol": "X", "action": a, "buy_on": k} for a, k in (("hold", 0), ("add", 0), ("buy", 2)))


@pytest.mark.unit
@pytest.mark.parametrize(("pick", "review", "kw", "expected"), [
    (None, {"action": "hold"}, {"share": 60.0}, "sell"),                       # held, not in the plan
    (None, None, {"share": 3.0, "planned": False}, None),                      # no plan: nothing is due
    (None, {"action": "sell"}, {"share": 3.0, "planned": False}, "sell"),
    (HOLD, {"action": "sell"}, {"share": 5.0, "target": 5.0}, "sell"),
    (HOLD, None, {"share": 9.0, "target": 5.0}, "trim"),                       # as rank.rebalance does
    (HOLD, None, {"share": 1.0, "target": 5.0}, None),                         # a hold buys no more
    (ADD, None, {"share": 1.0, "target": 5.0}, "buy"),
    (ADD, None, {"share": 4.6, "target": 5.0}, None),
    (ADD, None, {"share": 1.0, "target": 5.0, "cash": 12_000, "price": 29_750}, "wait"),
    (LATER, None, {"held": False, "share": 0.0, "target": 0.0}, "wait"),
    (LATER, None, {"held": False, "share": 0.0, "target": 6.0, "met": {2}}, "buy"),
    (LATER, None, {"share": 9.0, "target": 0.0}, "wait"),                      # its tranche has not come: left as it is
    (ADD, None, {"share": None, "target": None}, None),
])
def test_what_is_due_for_a_listing(pick, review, kw, expected):
    args = {"held": True, "share": None, "target": None, "met": set(), "planned": True, **kw}
    assert scan.todo(pick, review, **args) == expected


@pytest.mark.unit
def test_the_evening_s_review_is_newer_than_the_morning_s():
    review = lambda stop: {"holdings_review": {"positions": [{"symbol": "tcb", "stop": stop}]}}
    days = [("2026-12-01", {"morning": review(19_700), "evening": review(20_350)})]
    assert daily.latest_review(days, "2026-12-01") == ("2026-12-01", {"TCB": {"symbol": "tcb", "stop": 20_350}})
    assert daily.latest_review(days, "2026-12-01", before_evening=True)[1]["TCB"]["stop"] == 19_700
    assert daily.latest_review([], "2026-12-01") == (None, {})
```

  Thêm ba test: (a) `test_todo_agrees_with_the_morning_orders`: với `_plan` và một `Portfolio` có mã ngoài kế hoạch, mã `hold` vượt tỷ trọng, mã `add` thiếu tỷ trọng, bên của từng lệnh `rank.rebalance` khớp `todo` (`sell`/`trim` là sell, `buy` là buy, còn lại không có lệnh). (b) `test_a_scan_records_what_still_holds`: hai lần quét, lần đầu mã dưới cắt lỗ, lần sau đã lên lại; `alerts` vẫn còn cảnh báo cũ, `active` không còn khóa `stop`; `targets`, `met`, `ranked_on` có trong nhật ký. (c) `test_a_hold_over_its_share_is_due`: `evaluate` nêu `to_sell` cho mã `hold` vượt mục tiêu.
- [ ] **Step 2:** `.venv/bin/python -m pytest tests/test_scan.py -q`. Expected: FAIL, `module 'tradingagents.scan' has no attribute 'todo'`.
- [ ] **Step 3: Viết mã.** `evaluate` dùng `stop_of` và `todo` (không truyền `cash`) cho `to_sell`; lời cảnh báo và mọi quy tắc khác giữ nguyên. Ngưỡng là `rank.MIN_ORDER_PCT`, so bằng `>=` như `rebalance`. Mã `trim` thiếu tỷ trọng không thành `buy`.
- [ ] **Step 4:** `.venv/bin/python -m pytest tests/test_scan.py tests/test_daily.py tests/test_rank.py tests/test_telegram_bot.py -q` (bỏ tên file không có). Expected: PASS. Test cũ nào đổi vì quy tắc mới thì ghi rõ lý do trong báo cáo.

### Task 2: Số liệu cho hai màn

**Files:** Modify `tradingagents/ui/views.py` (`account`, `_stops`, `_tiles`, `overview`, `chart`, `status`). Test `tests/test_ui_views.py`, `tests/test_ui_app.py`.

**Interfaces — Consumes:** `daily.latest_review`, `scan.stop_of`, `scan.todo`, trường mới của `scans`.

**Interfaces — Produces** (chỉ thêm):
- `overview`: `phase` (như `status`), `price` (`_price_stamp`), `fills_today: int`, `alerts[].active: bool`, và mỗi tile:

```python
{"todo": str | None, "target": float | None,          # target: a fraction of the capital, as weight is
 "review": {"action": str, "day": str} | None,
 "order": {"side": "buy" | "sell", "shares": int} | None,
 "waiting_for": {"kind": "cash"} | {"kind": "tranche", "tranche": int, "price": dict | None,
                                    "breadth": list[dict], "text": str} | None,
 "shares": float | None, "available": float | None, "settling": float | None, "value": float | None,
 "unrealized": float | None, "unrealized_pct": float | None, "day": float | None, "at_stop": float | None,
 "session_stop": float | None, "take_profit": float | None}
```

- `chart`: `day`, `tile` (đúng tile của overview cho mã đó, không có `points`), `plan_reason: str | None`, `alerts[].active`.
- `status`: `llm: {"provider", "deep", "quick"}`, `host: str`.

Quy tắc:
- `targets`/`met`: từ `scans` hôm nay khi `ranked_on` khớp bản xếp hạng; không có thì từ báo cáo chiều gần nhất có `plan.ranked_on` khớp (`plan.holdings`, nhãn trong `plan.triggers` có ngày); không có thì `rank.allocate(picks, stance, set())`. Xếp hạng không đọc được theo mẫu thì không có mục tiêu, không báo lỗi.
- `price` trong `waiting_for` là `PriceRule` dạng dict, `breadth` là các `BreadthRule` dạng dict, `text` là `trigger`.
- `order`: từ `morning.guard` của **hôm nay**, `shares > 0`, bên khớp `todo`.
- `active`: chỉ khi `phase == "open"`; khóa `symbol:kind:level` có trong `scans.active`; `scans` không có trường `active` thì `True`.
- `session_stop`: `stop_of` với `latest_review(..., before_evening=True)`. `stop` ở tile, dòng tài khoản và `chart.levels` đều qua `stop_of`.
- Tài khoản chỉ đọc báo cáo chiều **có** `account`; báo cáo của hôm nay chạy trước 15:00 không được dùng; báo cáo hôm nay không có tài khoản không thắng sổ TCBS đọc trong ngày. `as_of` là ngày của báo cáo thật sự được đọc.
- `kind` của tile và chỉ số đi theo `_price_stamp`, bỏ `has_evening`. Giá lấy từ sổ TCBS trong ngày (`source == "last"`) thì `kind` là `last`.

- [ ] **Step 1: Viết test hỏng**, mỗi test một quy tắc trên, dùng `_records`, `_live`, `config`:

| Test | Khẳng định |
|---|---|
| `test_a_holding_outside_the_plan_is_due_for_sale` | TCB: `todo == "sell"`, `review == {"action": "hold", "day": "2026-11-06"}` khi lần xem lại ghi hold |
| `test_an_unheld_pick_shows_the_plan_s_stop` | GAS: `stop == 73_000`, `shares is None` |
| `test_the_day_s_targets_come_from_the_scan_then_the_evening_then_the_plan` | cùng một mã `add`, ba nguồn cho ba mục tiêu khác nhau; nguồn có `ranked_on` khác bị bỏ qua |
| `test_a_buy_without_cash_waits` | tiền 12.000, giá 29.750: `todo == "wait"`, `waiting_for == {"kind": "cash"}` |
| `test_a_waiting_pick_carries_its_breadth_rules` | `waiting_for["breadth"][0]` có `measure "above_ma50"`, `level 40.0`, `sessions 3`; `price is None` |
| `test_the_order_is_this_morning_s_and_on_the_same_side` | có khi cùng bên và hôm nay; `None` khi là hôm qua, khác bên, hoặc `shares 0` |
| `test_an_alert_that_no_longer_holds_is_not_active` | `active` theo `scans.active`; nhật ký cũ là `True`; 16:00 là `False` |
| `test_an_evening_without_the_account_keeps_the_holdings` | danh mục từ báo cáo trước, `as_of` là ngày cũ; `price == {"kind": "close", "at": DAY}` |
| `test_an_early_evening_run_is_no_close` | `written_at` 14:40, xem lúc 16:00: `price["kind"] != "close"`, tile không ghi `close` cho hôm nay |
| `test_the_close_is_judged_by_the_session_s_stop` | báo cáo chiều đổi mức: `session_stop` là mức sáng, `stop` là mức chiều |
| `test_the_chart_carries_the_same_tile` | `chart(...)["tile"]` bằng tile của `overview` sau khi bỏ `points`; có `plan_reason`, `day` |
| `test_status_names_the_model_and_the_host` | `llm`, `host` |

  Trong `tests/test_ui_app.py`: sự kiện SSE `chart` có `tile`; `/api/overview` không gọi `rank._index_bars` (monkeypatch ném lỗi).
- [ ] **Step 2:** `.venv/bin/python -m pytest tests/test_ui_views.py tests/test_ui_app.py -q`. Expected: FAIL ở các test mới (`KeyError: 'todo'`…).
- [ ] **Step 3: Viết mã.** Tile của `chart` lấy từ cùng `_tiles`, không tính lại.
- [ ] **Step 4:** Chạy lại lệnh trên cùng `tests/test_ui_office.py`. Expected: PASS.

### Task 3: Hàm thuần ra chữ

**Files:** Create `ui/src/today.ts`, `ui/src/today.test.ts`. Modify `ui/src/api.ts` (kiểu của Task 2, mọi trường mới là tùy chọn), `ui/src/fixtures.ts` (`overview`, `tile(overrides)`), `ui/src/format.ts` nếu thiếu hàm định dạng.

**Interfaces — Produces:**

```ts
export type GroupId = "urgent" | "open" | "wait" | "hold" | "watch" | "all";
export type Group = { id: GroupId; title: string; note: string; tiles: Tile[] };
export const actionVi: Record<string, string>;                      // buy mua, add mua thêm, hold giữ, trim giảm bớt, sell bán
export function rowAlert(t: Tile, alerts: Alert[]): Alert | null;   // the worst active price alert, the latest among equals
export function groups(o: Overview): Group[];
export function headline(o: Overview): { title: string; sub: string };
export function reason(t: Tile, alert: Alert | null, kill: boolean): string;
export function dayLabel(o: Overview): string;                      // "Hôm nay" | "Phiên 01/12" | "Từ 27/11 tới 30/11"
export function isEmpty(o: Overview): boolean;
```

**`rowAlert`** bỏ `to_sell`. Bỏ cả `in_zone` và `buy_under_stop` khi `todo` không phải `buy`: mã thiếu tiền thuộc "Chờ điều kiện", không thuộc "Cần xem bây giờ".

**Nhóm** theo bảng "Các nhóm mã" của spec:

| id | Tiêu đề | Dòng phụ | Mã |
|---|---|---|---|
| urgent | Cần xem bây giờ | Xếp theo mức cảnh báo, rồi theo tỷ trọng | trong phiên, `rowAlert` khác null |
| open | Kế hoạch còn mở; trước phiên và ngày nghỉ: Việc theo kế hoạch | Có việc cần làm theo kế hoạch | `sell`, `trim`, `buy` |
| wait | Chờ điều kiện | Mua khi đủ điều kiện hoặc đủ tiền | `wait` |
| hold | Chỉ giữ; chưa có kế hoạch: Đang giữ | Không có việc theo kế hoạch; chưa có kế hoạch: Chưa có việc vì chưa có kế hoạch | đang giữ |
| watch | Theo dõi | Có trong kế hoạch, chưa nắm giữ | còn lại |
| all | Danh mục và kế hoạch | (rỗng) | mọi mã, khi tile không có khóa `todo` |

**Câu vì sao.** Phần cảnh báo (nếu có) rồi phần kế hoạch, cách nhau một dấu cách:

| Khi | Câu |
|---|---|
| `stop`, watch | Đang dưới mức cắt lỗ 300 đồng (0,5%). Chưa phải tín hiệu bán, vì cắt lỗ tính theo giá đóng cửa. Xem lại từ 14:15. |
| `stop`, action | Đang dưới mức cắt lỗ 300 đồng (0,5%). Quyết định trước phiên ATC 14:30. |
| `near_stop` | Cách mức cắt lỗ 300 đồng (0,5%). Nếu đóng cửa ở mức đó, lỗ 870.000. (hoặc "lãi"; bỏ câu sau khi thiếu `at_stop`) |
| `take_profit` | Đã tới mức chốt lời 70.000. |
| `floor` / `ceiling` | Giá sát sàn, có thể không bán được. / Giá sát trần. |
| `move` | Biến động +5,2% trong ngày. (mức action thêm: Cần tìm nguyên nhân.) |
| `in_zone` | Trong vùng mua 29.000–29.800. |
| `buy_under_stop` | Giá đang dưới mức cắt lỗ của kế hoạch, đừng mua theo. |
| `no_quote` | Không đọc được giá. |
| `sell`, ngoài kế hoạch | Không có trong kế hoạch, cần bán. Lần xem lại 02/12 ghi giữ. (câu sau chỉ khi khác "bán") |
| `sell`, trong kế hoạch | Lần xem lại 02/12 ghi bán. Kế hoạch ghi giữ. |
| `trim` | Tỷ trọng 12,0%, mục tiêu 9,0%: cần bán bớt. |
| `buy` | Tỷ trọng 1,0%, mục tiêu 6,3%: cần mua thêm. (chưa giữ: "Mục tiêu 4,6%: cần mua.") rồi một trong: Giá trên vùng mua 29.000–29.800. / Giá dưới vùng mua … / Trong vùng mua … (không lặp khi cảnh báo đã nói) |
| `buy` hoặc `wait`, giá không cao hơn cắt lỗ | Giá đang dưới mức cắt lỗ của kế hoạch, đừng mua theo. |
| `buy`, KILL bật | KILL đang bật, không mua mới. (thay phần kế hoạch) |
| có `order` | thêm: Theo báo cáo sáng: bán 300 cổ phiếu. |
| `wait`, tiền | Chưa đủ tiền mặt để mua. |
| `wait`, đợt | Chờ đợt 3: VNINDEX đóng cửa từ 1.745 trở lên, 2 phiên liên tiếp. |
| `wait`, độ rộng | Chờ đợt 2: từ 40% số mã trên MA50 và khối ngoại mua ròng, 3 phiên liên tiếp. (các điều kiện khác số phiên thì ghi số phiên sau từng điều kiện; không có quy tắc thì dùng `text`) |
| đang giữ, không có việc | Cách mức cắt lỗ 2.000 đồng (3,0%). / Đang dưới mức cắt lỗ … / Chưa có mức cắt lỗ. |
| chưa giữ, không có việc | Trong kế hoạch, chưa có việc. |

Chiều "below" ghi "trở xuống". `foreign_net` mức 0 ghi "khối ngoại mua ròng"/"bán ròng", mức khác ghi "khối ngoại từ 2% khối lượng"; `above_ma200` là "số mã trên MA200"; `up_20d` là "số mã tăng trong 20 phiên".

**Tiêu đề** theo bảng của spec, đúng thứ tự. Chỉ số: cảnh báo `active`, mức action, mã `VNINDEX`/`VN30`, loại `cross_cut` ("VNINDEX đang vượt ngưỡng giảm tỷ trọng, chỉ tính khi đóng cửa") hoặc `fall` ("VNINDEX giảm 3,2% trong ngày"). Cụm sau tên mã: `stop` dưới cắt lỗ, `near_stop` gần cắt lỗ, `take_profit` tới mức chốt lời, `floor` sát sàn, `ceiling` sát trần, `move` biến động mạnh, `in_zone` trong vùng mua, `buy_under_stop` dưới cắt lỗ của kế hoạch, `no_quote` không đọc được giá. Trước phiên: `sell` bán, `trim` giảm bớt, `buy` mua. Chỉ kết luận "đóng cửa dưới cắt lỗ" khi `account.source === "close"` và `as_of === day`, so giá với `session_stop`, bằng cũng tính là dưới. Lỗ ghi "Hôm nay lỗ 265.000"; 0 ghi "Hôm nay không đổi".

**Dòng phụ:** trong phiên "Kế hoạch còn 4 việc. Hôm nay khớp 2 lần." (bỏ phần bằng 0; có cắt lỗ mức action thì đứng đầu là "Phiên ATC bắt đầu lúc 14:30."); trước phiên "Phiên mở lúc 9:00."; không có phiên "Số dưới đây là của phiên gần nhất."; sau phiên chưa có giá đóng cửa "Chạy báo cáo chiều để có giá đóng cửa."; đã có giá mà không có tài khoản "Báo cáo chiều chạy không có tài khoản TCBS."

- [ ] **Step 1: Viết test hỏng**: `test.each` cho từng dòng của ba bảng trên và bảng tiêu đề của spec, so nguyên văn. Thêm:

```ts
test("every listing is in exactly one group", () => {
  for (const phase of ["none", "before", "open", "after"] as const) {
    const ids = groups({ ...overview, phase }).flatMap((g) => g.tiles.map((t) => t.symbol));
    expect([...ids].sort()).toEqual(overview.tiles.map((t) => t.symbol).sort());
  }
});
test("a server without todo gives one plain group", () => {
  const { todo: _t, ...old } = tile({ symbol: "TCB" });
  expect(groups({ ...overview, tiles: [old as Tile] }).map((g) => g.title)).toEqual(["Danh mục và kế hoạch"]);
});
test("missing numbers never reach the text", () => {
  for (const todo of ["sell", "trim", "buy", "wait", null] as const)
    expect(reason(tile({ todo, price: null, stop: null, weight: null, target: null }), null, false)).not.toMatch(/NaN|null|undefined/);
});
test("a result over two sessions is not called today's", () => {
  const account = { ...overview.account, source: "close" as const, as_of: "2026-11-30", ref_as_of: "2026-11-26" };
  expect(dayLabel({ ...overview, day: "2026-11-30", account })).toBe("Từ 26/11 tới 30/11");
});
```

- [ ] **Step 2:** `cd ui && npx vitest run src/today.test.ts`. Expected: FAIL, không tìm thấy `./today`.
- [ ] **Step 3: Viết `today.ts`.** `dayLabel`: `source` live/last là "Hôm nay"; close thì so `as_of` với `day` và `ref_as_of` với ngày làm việc liền trước.
- [ ] **Step 4:** Chạy lại. Expected: PASS; `npx tsc --noEmit` sạch.

### Task 4: Màn Hôm nay

**Files:** Create `ui/src/Today.tsx`, `TodaySide.tsx`, `AfterSession.tsx`, `Ruler.tsx`, `CopyCommand.tsx`, `Today.test.tsx`, `Ruler.test.tsx`. Modify `App.tsx`, `hashParams.ts` (`DASHBOARD_SECTIONS` thêm `"plan"`), `SystemBanners.tsx`, `styles.css` và test. Delete `Dashboard.tsx`, `Dashboard.test.tsx`.

**Interfaces — Consumes:** Task 3; `useOverview`, `useStatus`, `postRun`. **Produces:**
- `Today` (default), `TodayView({ overview, status }: { overview: Overview; status: Status | null })`.
- `rulerX(v: number, stop: number): number`: `((v - stop) / stop * 100 + 1.5) / 14.5 * 100`. `Ruler({ tile }: { tile: Tile })`.
- `CopyCommand({ command }: { command: string })`: nút "Chép", bấm xong ghi "Đã chép" 2 giây; không có clipboard thì chọn sẵn chữ.

Yêu cầu:
- Bố cục, cỡ chữ theo prototype 226–257 bằng biến CSS có sẵn; hai cột từ 1200px. Phần tử mang `data-section`: `holdings` (các nhóm), `alerts`, `market`, `plan`; mỗi hàng mang `data-symbol`. Mã là liên kết thật `#/chart/<MÃ>`.
- Danh sách cảnh báo thu gọn: nút "Xem 12 cảnh báo hôm nay"/"Ẩn cảnh báo", lọc Tất cả, Hành động, Theo dõi, Thông tin kèm số lượng; dòng không `active` trong phiên thêm "đã qua".
- Thước: điểm ngoài 0–100 đứng ở mép kèm mũi tên; `role="img"`, `aria-label` "Giá 66.000, cắt lỗ 67.000, vùng mua 67.500–68.500, giá vốn 70.100". Dưới nhóm cuối: "Mọi thước cùng tỷ lệ. Cắt lỗ tính theo giá đóng cửa."
- Thanh kết quả từng mã chia theo trị tuyệt đối lớn nhất trong danh sách.
- "Chỉ giữ" thu gọn được (`aria-expanded`), mặc định mở.
- Ô Báo cáo chiều, xét theo thứ tự: mất kết nối "Mất kết nối, chưa chạy được."; evening đang chạy "Đang chạy báo cáo chiều."; lệnh khác đang chạy "Đang có lệnh khác chạy. Chờ xong rồi chạy báo cáo chiều."; đã có giá đóng cửa hôm nay thì liên kết "Đọc báo cáo" (`run.report` nếu có, không thì `#/control?filter=evening`); TCBS chưa đăng nhập hoặc hết hạn "Cần đăng nhập TCBS trước." kèm liên kết; còn lại là nút "Chạy báo cáo chiều". Bấm nút thì hiện "Báo cáo gọi model AI nên tốn tiền. Đã chạy thì không hủy được." cùng "Xác nhận chạy" và "Để sau". Bấm xác nhận gọi `postRun("evening")` đúng một lần, rồi `refresh()`; 409 ghi "Đang có lệnh khác chạy."; lỗi khác ghi "Không chạy được: …".
- Cột phải theo spec. Quan điểm: defensive phòng thủ, neutral trung lập, aggressive tích cực, cash giữ tiền mặt, giá trị khác ghi nguyên. Tỷ trọng thực tế là `stocks / capital`. `book_error` ghi "Không đọc được tài khoản (…)." kèm "Đăng nhập lại".
- Đang tải thì hiện khung xám, `aria-busy`; chưa có dữ liệu thì ba bước (chữ ở prototype 226); lỗi lần đầu ghi "Không đọc được dữ liệu: …".
- `SystemBanners`: một `<div role="status">` luôn có trong trang, băng nằm trong đó. Khi `overview` đổi, `Today` gọi `status.refresh()`.
- Liên kết sâu theo spec: `section=alerts` mở danh sách; `symbol=` mở "Chỉ giữ" nếu mã nằm trong đó.

- [ ] **Step 1: Viết test hỏng**: mỗi gạch đầu dòng ở trên ít nhất một test trong `Today.test.tsx` hoặc `Ruler.test.tsx`; chuyển các test liên kết sâu từ `Dashboard.test.tsx` sang. Các khẳng định bắt buộc:

```ts
expect(rulerX(100, 100)).toBeCloseTo(10.34, 1);
expect(rulerX(98.5, 100)).toBeCloseTo(0);
expect(rulerX(113, 100)).toBeCloseTo(100);
// the evening report: nothing is posted before the confirmation, and a double click posts once
fireEvent.click(screen.getByRole("button", { name: "Chạy báo cáo chiều" }));
expect(posts()).toHaveLength(0);
const yes = screen.getByRole("button", { name: "Xác nhận chạy" });
fireEvent.click(yes); fireEvent.click(yes);
expect(posts()).toEqual(["/api/run/evening"]);
```

- [ ] **Step 2:** `npx vitest run src/Today.test.tsx src/Ruler.test.tsx`. Expected: FAIL, thiếu module.
- [ ] **Step 3: Viết component và CSS**, nối vào `App.tsx`, xóa Dashboard và CSS `.dashboard-*` không còn ai dùng.
- [ ] **Step 4:** `npx vitest run && npm run build`. Expected: PASS.

### Task 5: Màn Chi tiết một mã

**Files:** Modify `ui/src/Chart.tsx`, `Chart.test.tsx`, `App.tsx`, `nav.ts`, `styles.css`, `fixtures.ts` (`chart`).

**Interfaces — Consumes:** `reason`, `rowAlert`, `actionVi` (Task 3); `chart.tile`, `plan_reason`, `day` (Task 2). **Produces:**
- `Chart({ symbol, back }: { symbol: string; back: { href: string; label: string } })`; `App` nhớ trong bộ nhớ màn gần nhất trong hai màn `#/` ("Hôm nay") và `#/account` ("Tài khoản"), mặc định Hôm nay.
- `gapNote(candles: Candle[], day: string): string | null`: "Dữ liệu đến 02/12." khi nến cuối cũ hơn ngày làm việc liền trước `day`; "Chỉ có 9 phiên dữ liệu." khi dưới 20 nến; cả hai thì nối bằng dấu cách; không có nến thì null (đã có "Chưa có dữ liệu giá.").
- `levelRows(data: ChartData): { label: string; price: number; gap: number | null }[]`: cao tới thấp, gồm Giá; vùng mua là hai dòng "Vùng mua, cao" và "Vùng mua, thấp".

Yêu cầu:
- Bỏ khung 1 phút và mọi mã theo `tf` ở trang; API giữ nguyên.
- Nút 1 tháng (22 phiên), 3 tháng (60 phiên, mặc định) chỉ đổi khoảng nhìn; giá cập nhật không đổi khoảng nhìn hay zoom. Khối lượng là `HistogramSeries` ở 20% dưới cùng.
- "Phiên trước"/"Phiên sau" dời phiên đang đọc; di chuột trên biểu đồ cũng đổi. Dòng đọc số có `aria-live="polite"`: ngày, Mở, Cao, Thấp, Đóng (hôm nay chưa đóng cửa: "Giá"), %, KL (hôm nay chưa có: "—"). Nút tắt ở hai đầu.
- Dãy mã lấy từ `/api/overview` một lần; lỗi thì ẩn dãy.
- Cột phải và bảng Lệnh theo spec. "Nếu đóng cửa ở cắt lỗ" là `at_stop`. Bảng lọc Tất cả, Khớp thật, Giả lập; ghi chú "Lệnh thật chỉ gồm lệnh hệ thống đã ghi lại." Chú thích: "Mũi tên màu: khớp thật. Mũi tên xám: giả lập."
- Sự kiện SSE `chart` cập nhật `today`, `alerts`, `tile`; thiếu `tile` (máy chủ cũ) thì ẩn câu vì sao, ô Đang giữ và Kế hoạch, giá lấy từ nến cuối.
- 404 giữ câu của phần 1. Gỡ `chart` khi đổi mã, không rò rỉ sự kiện.

- [ ] **Step 1: Viết test hỏng**: `gapNote` (02/12 xem ngày 22/12; thứ Hai với nến thứ Sáu là null; 9 nến), `levelRows` (thứ tự, thiếu mức), mỗi yêu cầu trên một test; giữ các test `toCandles`, `toMarkers` cho nến ngày.
- [ ] **Step 2:** `npx vitest run src/Chart.test.tsx`. Expected: FAIL ở test mới.
- [ ] **Step 3: Viết mã.**
- [ ] **Step 4:** `npx vitest run && npm run build`. Expected: PASS.

### Task 6: Bỏ Văn phòng AI và cập nhật tài liệu

**Files:** Modify `nav.ts`, `App.tsx`, `TopbarInfo.tsx`, `api.ts`, `fixtures.ts`, `styles.css`, `tradingagents/ui/views.py`, `app.py`, `HUONG_DAN.md`, `docs/superpowers/HANDOFF.md`, `tests/test_ui_docs.py`, `ui/src/deepLinkDocs.test.ts` và các test đang dùng `office`. Delete: danh sách ở bảng "Các file".

**Interfaces — Produces:** `redirectOf(hash: string): string | null` trong `nav.ts`, gồm ba chuyển hướng cũ (`#/status`, `#/alerts`, `#/reports`) và bảng `#/office` của spec; `room` lạ về `#/`. `App` dùng `window.location.replace`, để nút Back không quay lại địa chỉ cũ.

- [ ] **Step 1: Viết test hỏng**: `test.each` đủ các dòng chuyển hướng cộng `#/office?room=x`; `TopbarInfo` đọc `useStatus()` và không gọi `/api/office`; menu và ô tìm không còn Văn phòng AI; `GET /api/office` trả 404.
- [ ] **Step 2:** Chạy các test đó. Expected: FAIL.
- [ ] **Step 3: Gỡ mã.** Trước khi xóa `tests/test_ui_office.py` và các test Room/Office, liệt kê test nào kiểm tra quy tắc còn dùng (khối ngoại lấy từ lần quét rồi tới báo cáo chiều; số mã tăng/giảm; mã chỉ số không mở biểu đồ; tên lạ không làm hỏng liên kết) và chuyển sang `test_ui_views.py` hoặc `Today.test.tsx`. Báo cáo ghi danh sách này.
- [ ] **Step 4:** `grep -rniE "office|Văn phòng" ui/src tradingagents/ui tests HUONG_DAN.md`. Expected: chỉ còn bảng chuyển hướng và test của nó.
- [ ] **Step 5: Tài liệu.** Viết lại mục 3m của `HUONG_DAN.md` cho hai màn (nhóm, thước, tiêu đề, xác nhận chạy báo cáo chiều, thiếu tiền, mã ngoài kế hoạch, liên kết cũ); thêm ở phần `scan` rằng mã vượt mục tiêu cũng báo cần bán và mức cắt lỗ lấy bản mới nhất. `HANDOFF.md`: phần 2 xong, việc còn cho phần 3–5. `.venv/bin/python scripts/codegraph.py`.
- [ ] **Step 6:** Chạy đủ bốn lệnh kiểm tra và `scripts/codegraph.py --check`. Expected: tất cả sạch.

### Task 7: Chạy thật, chỉ đọc

- [ ] **Step 1:** Máy chủ thử trên bản sao nhật ký, `TRADINGAGENTS_RESULTS_DIR` riêng, cổng 8711. So mã băm nhật ký, xếp hạng, tài khoản giả lập thật trước và sau: không đổi.
- [ ] **Step 2:** Dựng lại lúc 14:33 và 14:35 ngày 02/12 (cắt `scans` tới giờ đó, chạy `views` với giờ tương ứng), cùng 01/12 sau phiên. Đối chiếu: 14:33 MSN đứng đầu, 14:35 cảnh báo dưới cắt lỗ đã qua; bốn mã ngoài kế hoạch ghi cần bán; các mã mua ghi chưa đủ tiền mặt.
- [ ] **Step 3:** Chrome ở 1440, 1024, 390, 360px, sáng và tối, cả hai màn: không tràn ngang, không lỗi console. Xem các trạng thái trước, trong, sau phiên, ngày nghỉ, chưa có dữ liệu, chưa có kế hoạch, máy chủ cũ bằng dữ liệu giả lập ở trình duyệt.
- [ ] **Step 4:** Tắt đúng máy chủ đã mở. Báo rõ phần không kiểm tra được (phiên thật, Safari, điện thoại thật, trình đọc màn hình).
