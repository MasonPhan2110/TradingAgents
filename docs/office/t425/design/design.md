# t425: prices and alerts every 5 seconds, interface design

`mockup.html` beside this file shows the main states in both themes. There was no picture or Figma input: the look
follows the existing screens. AC-n and Dn are those of `../requirements.md`; where this file is silent, that one decides.

**What the person chose**

- Like an electronic price board: a price that has just changed lights up for about a second.
- Green means it went up since the previous update, red means down. It is not about the reference price, so a red flash
  can sit beside a green "+2,00%".
- Only the price and the values of VNINDEX and VN30 flash. Profit, weight and rulers change in place.
- A new alert keeps a still background of another colour for about a minute, with the word "Mới".
- No flash when a screen opens or a connection returns, nor with reduced motion.
- No bar stuck to the top of the screen, no sound, no browser notification.

## 1. Screens and flow

No new screen, route or navigation.

| Where | What changes |
|---|---|
| Status line and banners, every screen | Words for two beats and for the fallback |
| Hôm nay | Prices flash; "Mới" rows; "giá lúc HH:MM" on a fallback price; rows keep their order; sentences for a held alert |
| Hôm nay, "Thị trường" | VNINDEX and VN30 flash; the time of an index on the fallback |
| A listing's chart | Head price flashes; "Mới"; time of a fallback price; new footnote; quiet readout |
| Tài khoản | Prices flash; order and row background stay still; time of a fallback price |
| Tác vụ và hệ thống | Heading and the "Quét giá" row |
| Terminal, `tradingagents ui` | Starting line and help |

From one state to the next, for a listing on Hôm nay:

1. The price changes: its cell flashes; ruler, sentence and money change in place, without motion.
2. An alert is found: the row moves to "Cần xem bây giờ" in that same update, with "Mới" and the new background.
3. After 60 seconds: "Mới" and its background go, the usual alert background stays.
4. The price recovers: the row stays up to 2 minutes more and its sentence says where the price is now.
5. 2 minutes of calm: the row returns to its group, without a mark. If the alert comes back the same day, the row returns
   to the top group without "Mới", because it was new once already.

## 2. Layout and components

### 2.1 New style variables

Nothing existing fits: `--up` and `--down` are inks, and `--warn-bg` is already the background of every alerted row.
Add them in all four theme blocks of `styles.css`.

| Variable | Dark | Light | Use |
|---|---|---|---|
| `--up-bg` | `#1f5c40` | `#a9e3c4` | flash, price went up |
| `--down-bg` | `#7d2a3b` | `#ffb9c5` | flash, price went down |
| `--new-bg` | `#453218` | `#ffe0ba` | row of a new alert |

### 2.2 The flash

One small component wraps a number (suggested name `Live`): a `<span class="live">` holding the text, used wherever a
price flashes.

- `.live` always has `padding: 0 3px; border-radius: var(--r-1)`, lit or not, so nothing moves when it lights up and the
  colour does not touch the code or percentage beside it. In a right-aligned column `.num .live` has `margin-right: -3px`,
  so the digits stay in line.
- `.live.up` and `.live.down` run one CSS animation of 1 s: full background for 0.6 s, then fade to transparent by 1 s.
  Ink stays the ink of that number (`--text`): set `color: inherit`, because the existing `.up` and `.down` classes would
  colour it.
- **Not by colour alone**: during the flash an inset line of 2 px marks the edge the price moved to, on **top** in `--up`
  when it rose, at the **bottom** in `--down` when it fell. No arrow: it would change the width.
- A second change, in the same direction too, restarts the animation from full background.

It flashes only when all of these hold:

- there is an earlier price of the same listing or index from the **same connection**, and both are numbers;
- the new price, as shown, differs from it;
- both are prices of the running session (`kind` "live", same day). The change to a closing price does not flash.

The first data after opening a screen, switching listing or reconnecting is only the base for the next comparison. A price
from the fallback flashes by the same rule, once, when it is read.

| Place | Flashes | Does not flash |
|---|---|---|
| Hôm nay, `Row` | `vnd(t.price)` | %, day, profit, weight, ruler, sentence |
| Hôm nay, `MarketBlock` | `idx(i.last)` of VNINDEX, VN30 | the % beside it, breadth, world |
| Chart, `Head` | `.figure` price | change, "Các mức giá", readout, the drawing |
| Tài khoản, `Distances` and `Table` | the price in each | everything else; and nothing during a what-if |

### 2.3 The row of a new alert

- `<li class="today-row alerted new">`: background `--new-bg`, and a still bar of 4 px on the left
  (`box-shadow: inset 4px 0 var(--warn)`). No transition in or out.
- After the level chip, a second chip `<span class="today-new">Mới</span>`: `--bg` on `--text`, weight 600, same size and
  radius as `.today-level`. 6 px between them; they wrap if the column is narrow.

Rules:

- **New** means: the alert this row shows (`rowAlert`) is an entry (listing, kind, level) that was not in the page's
  previous data, and its time `at` is at most 2 minutes before `now`. The source does not matter: a slow-scan alert such as
  "bị bán mạnh gần cắt lỗ" is marked too.
- The mark lasts 60 seconds from its arrival, by the page's own clock, also when no push follows. A newer entry on the same
  row starts it again.
- It goes at once if the alert leaves the row (for example `no_quote`, D7).
- On first load nothing is marked: the chip's time already tells. After a reconnect, alerts missed meanwhile are marked
  under the same 2-minute limit.
- A new alert that the row does not show, because a more serious one holds it, marks nothing.
- `stop` going from "Theo dõi" to "Hành động" at 14:15 is another entry, so it is marked.

### 2.4 Order of the rows

A row must not trade places because a price ticked.

- Hôm nay: the order (in groups, in the headline's names, in the chart's code strip) is computed again only when a slow
  scan ended (`scan.last_ok` changed), when a listing changed group, or when a row's alert changed. In between, the last
  order is kept.
- Tài khoản, `Distances`: the order is computed again when a slow scan ended, when a sort button is pressed, or when the
  list of holdings changed. The distances themselves keep changing.
- If a move takes the focused link away, the focus returns to the same listing's link without scrolling. If its group is
  closed ("Chỉ giữ"), it goes to that group's button.
- The page never scrolls by itself on a push, and the browser's own scroll anchoring is not turned off.

### 2.5 The time of a fallback price

In `--muted`, never in the warning colour: this is not a fault. It says when the price was read, from the tile's `as_of`.

| Place | Text | When |
|---|---|---|
| Hôm nay, after the price | `giá lúc 10:41`, kept on one line, wraps under the price if needed | this listing is on the fallback while another followed listing or index is served |
| Chart, head | `giá lúc 10:41` **instead of** "giá đang khớp" | same |
| Hôm nay, index name | `VN30 (lúc 10:41)`, the pattern the index's date uses today | same |
| Tài khoản, `Distances`, under the % | `lúc 10:41` | same; not during a what-if |

When none is served, no row has a time: the status line says it once for all. A price of another day keeps today's
"giá quét 05/11", which wins.

### 2.6 The chart screen

- The canvas, zoom, picked session and price lines do not move on a push. Only today's candle changes.
- Under the chart, `p.muted`: `giá cập nhật mỗi 5 giây` when the listing is served; `giá quét mỗi 2 phút` when it is not.
  Shown in session whatever the candle's source; outside the session as today.
- "Mới" stands after the chip in the head, by the rules of 2.3, with no background there.

### 2.7 The account screen

- `Distances`' warning background follows the held alert: a row is `.alerted` when the price is at or under the stop
  **or** the listing has an active `stop` alert in the overview. Otherwise the row would blink around the stop. The words
  ("Dưới 0,5%", "0,2%") stay true to the price.
- A what-if is as today: real prices behind it ("thật 27.350") change in place, without a flash, and the figures, sliders
  and order stay.

## 3. States and wording

### 3.1 What the page must be told

Names are the coder's. All are optional; without them the page shows today's words.

- Whether the fast beat runs; how many followed listings, and how many indices, are served out of how many; the time of
  its latest good reading. Listings and indices apart, because the words differ.
- For each tile, account row and index: whether it is served, and when its price was read.
- For an active `floor` or `ceiling` alert: whether its condition holds at the latest reading (3.4).

### 3.2 Status line

"Served" means at least one listing or index. Separators and links are today's.

| State, in session | Text |
|---|---|
| All served | `Giá đang khớp, cập nhật lúc 10:42` |
| Listings on the fallback | `Giá đang khớp, cập nhật lúc 10:42, 2 mã cập nhật mỗi 2 phút` |
| An index on the fallback | `Giá đang khớp, cập nhật lúc 10:42, 1 chỉ số cập nhật mỗi 2 phút` |
| Both | `Giá đang khớp, cập nhật lúc 10:42, 2 mã và 1 chỉ số cập nhật mỗi 2 phút` |
| None served, lunch, before the first scan's end | `Giá đang khớp, quét lúc 10:41`, or `Chưa quét giá lần nào`, as today |
| Slow scan failing or stale, some served | the first four rows, not in the warning colour |
| Slow scan failing or stale, none served | `Số cũ, quét lúc 10:31`, warning colour, as today |
| Connection to the server lost | `Số cũ, quét lúc 10:42`, warning colour, as today |

Before, after and without a session: as today.

### 3.3 Banners and the tasks screen

| State | Text |
|---|---|
| Failing, some served | `Tài khoản và lệnh khớp là số lúc 10:31, giá vẫn cập nhật. Quét lỗi 4 lần liên tiếp, lần cuối lúc 10:41: {error}` (a full stop instead of ": {error}" without one) |
| Stale, some served | `Tài khoản và lệnh khớp là số lúc 10:31, giá vẫn cập nhật. Bình thường đọc mỗi 2 phút.` |
| Either, with some on the fallback | `…giá vẫn cập nhật, trừ 2 mã.` (or `trừ 1 chỉ số`, `trừ 2 mã và 1 chỉ số`) |
| Failing, none served | As today |
| Stale, none served | `Số liệu đã cũ. Lần quét gần nhất lúc 10:31, bình thường giá cập nhật mỗi 5 giây, tài khoản mỗi 2 phút.` |

- The time in the first two is `scan.last_ok`. What matters comes first, because a long error is cut after three lines.
- "Xem tác vụ" stays on all of them.

Tasks screen, "Quét giá": `Giá mỗi 5 giây, tài khoản mỗi 2 phút, gần nhất 10:42` when served, else
`Mỗi 2 phút, gần nhất 10:42`. In both, the time is the last good slow scan's, as today.

Tasks screen, heading, only while some are served:

- TCBS expired: `TCBS đã hết hạn, tài khoản đang giữ số cũ` instead of "…, đang dừng quét giá".
- The line under it, signed out: `Đọc tài khoản, báo cáo sáng, báo cáo chiều và xếp hạng lại bị chặn tới khi đăng nhập.`

### 3.4 Sentences of an alert that is held

For up to 2 minutes the alert is active although its condition is over. The chip and headline stay (D8); the sentence must
be true now.

| Alert | Condition over | Sentence |
|---|---|---|
| `stop` | price above the stop | `Cách mức cắt lỗ 50 đồng (0,2%).` (exists) |
| `near_stop` | price far above | `Cách mức cắt lỗ …` with its second sentence (exists) |
| `take_profit` | price under the level | `Cách mức chốt lời 200 đồng (0,3%).` |
| `floor` | no longer near | `Giá vừa rời vùng sát sàn.` |
| `ceiling` | no longer near | `Giá vừa rời vùng sát trần.` |
| `move` | smaller move | `Biến động −2,9% trong ngày.` with the live number (exists) |
| `in_zone` | outside | `Giá trên vùng mua …` or `Giá dưới vùng mua …` (exists) |

A buy held back by the plan's stop (`waiting_for` "stop", D9) while the price is above it again, in "Chờ điều kiện":
`Giá vừa lên lại trên mức cắt lỗ của kế hoạch, chờ đủ 2 phút mới tính là cần mua.` At or under the stop, today's
"Giá đang dưới mức cắt lỗ của kế hoạch, đừng mua theo."

### 3.5 Every other state

| State | What is shown |
|---|---|
| Loading, load failed, no data at all | As today; no flash, no "Mới" |
| Fast beat not started (before the first scan) | As today |
| Nothing changed | Nothing moves; only the status line's time goes on |
| Websocket lost | No banner. Rows change to "giá lúc …" as they pass 60 seconds; when none is left, the status line is today's |
| Websocket back | The times leave at the next update; the price flashes only if it differs |
| Price becomes unknown, or known again | "—" or the number, no flash |
| Lunch | Prices still, no flash; "Mới" ends by its own minute |
| 15:00 | "Giá quét cuối phiên 14:59"; the top group closes as today; "Mới" goes with it |
| Many listings change at once | Each flashes in the same second. No staggering, no summary |
| Many new alerts at once | Each row has its mark; the headline names three, then "và N mã khác" |
| Long sentence, long code strip | Wraps, never cut |
| Older server | Today's words and times. Flash and "Mới" work, at the 2-minute rhythm |
| Hidden tab | Nothing is stored up: on return there is no replay |

There is no disabled or success state: nothing new can be pressed.

### 3.6 Terminal

Starting line:

`Giao diện TradingAgents: {url} (Ctrl+C để dừng). Trong phiên, giá và cảnh báo cập nhật khoảng 5 giây một lần khi websocket có số, nếu không thì mỗi 2 phút. Tài khoản và lệnh khớp đọc mỗi 2 phút. Không gọi model.`

Help, in English: "During the session, prices and alerts update about every 5 seconds when the websocket has them,
otherwise every 2 minutes; the account and fills are read every 2 minutes. No model is called."

### 3.7 Guide

For `HUONG_DAN.md`, "Màn Hôm nay": "Giá vừa đổi thì sáng lên khoảng một giây: nền xanh là vừa lên, nền đỏ là vừa xuống so
với lần cập nhật trước, không phải so với tham chiếu. Mã có cảnh báo mới được tô nền và ghi "Mới" trong một phút. Khi giá
hồi, mã ở lại "Cần xem bây giờ" thêm tối đa 2 phút. Máy bật chế độ giảm chuyển động thì giá không nháy."

## 4. Narrow windows

Only the existing breakpoints; no new one.

- Main column of 720 px or less: price and `giá lúc 10:41` stay in the first cell, the time on its own line if needed. The
  two chips stand above the sentence, over the full width.
- 760 px and below: the status line wraps between its parts and inside the longest one. The banner's text stays within
  three lines at 360 px without an error text.
- `Distances` at 760 px or less: `lúc 10:41` stays in the price column of 84 px.
- 360 px: no sideways scrolling, and the left bar of a new row stays inside the row.

## 5. Accessibility

- **Keyboard**: no new stop, no shortcut. A push never takes the focus away (2.4).
- **Names**: the "Mới" chip is plain text, read after the level: "Theo dõi 10:42, Mới". The ruler keeps its label.
- **Prices are not announced.** `.live` is in no live region. The chart's readout loses `aria-live`; a separate `.sr-only`
  region with `aria-live="polite"` gets the readout's text only when the person moves to another session.
- **A new alert is announced once**: one `.sr-only` region with `role="status"` on Hôm nay, always mounted, empty at first.
  When rows are marked "Mới": `Cảnh báo mới: HPG dưới cắt lỗ, SSI gần cắt lỗ.`, with the headline's words and at most three
  names, then "và N mã khác". It is not repeated and says nothing on first load. An alert recorded once a day cannot chatter.
- **Contrast**: `--text` on `--up-bg` and `--down-bg` is at least 6.6:1 in both themes. Every ink of `contrast.test.ts`
  used in a row is at least 4.5:1 on `--new-bg`. The inset line is at least 3:1 on its flash.
- **Meaning without colour**: line above or below for the direction; words for the alert and the time.
- **Motion**: the animation exists only inside `@media (prefers-reduced-motion: no-preference)`. With reduced motion there
  is no flash and no line; "Mới" and its background remain, being still. One flash per 5 seconds is far under three a second.

## 6. Decided here

| Decision | Reason |
|---|---|
| A line on the flash's top or bottom edge | Red and green look alike to some people; the direction is the whole message |
| Amber for a new row, with a bar and a word | It stays in the alert family and cannot be taken for a price going up or down. Two ambers alone are too close |
| The person's minor points offered beside the option not chosen (row order, muted fallback time, no sound) are kept | They fit the chosen one as well and were not objected to |
| Both price cells of the account screen flash | They show one price; one lit and one still would look like two prices |
| "Mới" compares with the previous data, with a limit of 2 minutes | A laptop waking up must not mark a morning's alerts |
| A returning alert is not "Mới" | New once a day (AC-22) |
| New alerts are announced, against t420's choice | They now come at any moment, and each comes once a day |
| The headline keeps "dưới cắt lỗ" while the alert is held | D8: it must not flicker. The row says the true distance |
| "Quét giá" keeps the slow scan's time | The task is the scan; the status line above already says the prices' time |
| The stale banner with both beats old names both rhythms | AC-51 says "as today" and AC-54 says it names both. Its opening stays, its end follows AC-54 |
| `lúc 10:41` on the account screen and on an index | Not asked by AC-50, but an old price beside fresh ones must say so there too |

## 7. Checkpoints

Flash

- UX-1 When a listing's live price changes between two updates, its price on Hôm nay gets `--up-bg` if it rose, `--down-bg` if it fell since the previous update, whatever its change against the reference.
- UX-2 The flash lasts 1 second in all and leaves no background; two rises in a row give two flashes.
- UX-3 During a flash a 2 px line is on the top edge for a rise and on the bottom edge for a fall.
- UX-4 On Hôm nay only listing prices and the values of VNINDEX and VN30 flash; percentages, money, weights, rulers and world rows never do.
- UX-5 The chart's head price, and the prices in both blocks of the account screen, flash by the same rule.
- UX-6 Nothing flashes on first load, on switching listing, on the first data after a reconnect, when a price was or becomes unknown, or on a change to a closing price.
- UX-7 With `prefers-reduced-motion: reduce` there is no flash and no line; numbers still change.
- UX-8 A flash does not change the size or place of anything.
- UX-9 During a what-if on the account screen nothing flashes.

New alerts

- UX-10 A row whose shown alert is new has `--new-bg`, a 4 px `--warn` bar on the left and the chip "Mới" after the level chip.
- UX-11 The mark goes 60 seconds after it came, without a push, and the row keeps `--warn-bg` while its alert is active.
- UX-12 Nothing is "Mới" on first load; after a reconnect only alerts at most 2 minutes old are.
- UX-13 An alert that goes and returns the same day brings the row back without "Mới".
- UX-14 A new alert hidden behind a more serious one does not mark the row.
- UX-15 The chart's head shows "Mới" after its chip by the same rules.
- UX-16 The page adds no sticky alert bar, sound or browser notification.

Stillness

- UX-17 A price change alone never changes the order of rows on Hôm nay, of names in the headline, of codes on the chart's strip, or of rows in "Khoảng cách tới các mức giá".
- UX-18 The order is computed again after a slow scan and when a row's group or alert changes; on the account screen also when a sort button is pressed.
- UX-19 A focused listing link keeps the focus when its row moves; the page does not scroll by itself.
- UX-20 On the account screen, a price crossing the stop back and forth does not switch the row's background while its `stop` alert is active.

Times and words

- UX-21 With some served and some not, each fallback listing shows `giá lúc HH:MM` in `--muted` beside its price; served ones do not; when none is served, no row does.
- UX-22 The chart's head of a fallback listing shows `giá lúc HH:MM` in place of "giá đang khớp".
- UX-23 A fallback index shows `(lúc HH:MM)` after its name, and a fallback row of `Distances` shows `lúc HH:MM`, under the same condition.
- UX-24 The status line uses the exact words of 3.2 for each state, with "mã" and "chỉ số" counted apart.
- UX-25 With the slow scan failing or stale and some prices served, "Số cũ" appears nowhere, the status line has no warning colour, and the banner uses 3.3's words with "trừ …" when some are on the fallback.
- UX-26 With both old, the banner is the last row of 3.3; with an older server, all words are today's.
- UX-27 The tasks screen's "Quét giá" note and heading follow 3.3.
- UX-28 Under the chart, the line is `giá cập nhật mỗi 5 giây` or `giá quét mỗi 2 phút` according to that listing.
- UX-29 Each held alert's sentence follows 3.4: none says the price is under, at or near a level it has left.
- UX-30 A pick just back above the plan's stop is in "Chờ điều kiện" with the "chờ đủ 2 phút" sentence.
- UX-31 The terminal's starting line and help are those of 3.6.

Accessibility and layout

- UX-32 No price sits in a live region; the chart's readout is announced only when the person moves to another session.
- UX-33 New alerts are announced once through one `role="status"` region on Hôm nay, in 5's words; it is empty on first load.
- UX-34 `--up-bg`, `--down-bg` and `--new-bg` are in all four theme blocks with 2.1's values, and `contrast.test.ts` checks `--text` on both flashes and its row inks on `--new-bg`.
- UX-35 At 360 px, with a new row, a fallback time and the longest status line, nothing is cut and the page does not scroll sideways.
- UX-36 A push leaves the open alert list, its filter, the chart's zoom and picked session as they were.
