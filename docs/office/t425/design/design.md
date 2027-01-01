# t425: prices and alerts every 5 seconds, interface design

`mockup.html` beside this file shows the main states in both themes. There was no picture or Figma input: the look
follows the existing screens. AC-n and Dn are those of `../requirements.md`; where this file is silent, that one decides.

**What the person chose**

- Quiet: prices, indices, profit, weight and rulers change in place. Nothing flashes. (They first chose a price board that
  flashes, then came back to this.)
- A new alert brings its row to the top group with a light, still background for about a minute and the word "Mới".
- A bar stuck to the top of the screen says what has just happened, for example "HPG vừa xuống dưới cắt lỗ lúc 10:42".
  Pressing the listing goes to its row. The bar stays until the person closes it; several alerts share one bar.
- No sound, no browser notification.

## 1. Screens and flow

No new screen, route or navigation.

| Where | What changes |
|---|---|
| Status line and banners, every screen | Words for two beats and for the fallback |
| Alert bar, every screen | New: what has just been raised, until it is closed |
| Hôm nay | "Mới" rows; "giá lúc HH:MM" on a fallback price; rows keep their order; sentences for a held alert |
| Hôm nay, "Thị trường" | The time of an index on the fallback |
| A listing's chart | "Mới"; time of a fallback price; new footnote; quiet readout |
| Tài khoản | Order and row background stay still; time of a fallback price |
| Tác vụ và hệ thống | Heading and the "Quét giá" row |
| Terminal, `tradingagents ui` | Starting line and help |

From one state to the next, for a listing on Hôm nay:

1. The price changes: price, ruler, sentence and money change in place, without motion or colour.
2. An alert is found: in that same update the row moves to "Cần xem bây giờ" with "Mới" and the new background, and the
   alert bar appears, or takes it in.
3. After 60 seconds: "Mới" and its background go, the usual alert background stays. The bar stays.
4. The price recovers: the row stays up to 2 minutes more and its sentence says where the price is now.
5. 2 minutes of calm: the row returns to its group, without a mark. If the alert comes back the same day, the row returns
   to the top group without "Mới" and without the bar, because it was new once already.
6. The person presses "Đóng": the bar goes, and comes back only for a later alert.

## 2. Layout and components

### 2.1 New style variable

`--warn-bg` is already the background of every alerted row, so a new one needs its own. Add it in all four theme blocks
of `styles.css`.

| Variable | Dark | Light | Use |
|---|---|---|---|
| `--new-bg` | `#453218` | `#ffe0ba` | row of a new alert, and the alert bar |

### 2.2 The alert bar

A new component in the shell, `.alert-bar`: `SystemBanners` cannot serve, because those report a fault of the system, are
not sticky and cannot be closed. It stands in `.main-col` after the system banners and the run strip, before `main`.

**Look.** `position: sticky; top: 0; z-index: 10`, background `--new-bg`, ink `--text`, size `--fs-3`, `--warn` bottom line
of 1 px and the same 4 px left bar as a new row, padding `--sp-2 --sp-4`. The text takes the width and wraps, never cut;
the button "Đóng" stands on the right, in the look of `.btn`. It appears and goes without motion.

**What it takes in**: every alert that 2.3 calls new for a row, but without the 2-minute limit, and the index alerts that
can take the headline (`cross_cut` and `fall` at level `action`). Not: an alert hidden behind a more serious one, an alert
returning the same day, or those outside the session.

**Known alerts are kept by the shell, not by a screen**:

- The first data after the page is loaded is only the base: no bar.
- Hôm nay, the chart and Tài khoản receive pushes, so the bar appears there at once. The other screens receive none: a bar
  already open stays on them, and what was raised meanwhile is added on the next visit to one of the three.
- After a lost connection or a sleeping computer, everything missed that day is added, each with its own time.
- A new day empties the bar. 15:00 does not. Reloading the page does, since it starts from a new base.

**Text.** Each part is the listing's code as a link, the words below, and `lúc HH:MM` (the alert's `at`).

| Alert | Words |
|---|---|
| `stop`, "Theo dõi" | `HPG vừa xuống dưới cắt lỗ lúc 10:42` |
| `stop`, "Hành động" | `HPG dưới cắt lỗ, cần quyết định trong hôm nay, lúc 14:15` |
| `near_stop` | `VCB vừa tới gần cắt lỗ lúc …` |
| `take_profit` | `FPT vừa tới mức chốt lời lúc …` |
| `floor`, `ceiling` | `SSI vừa xuống sát sàn lúc …`, `SSI vừa lên sát trần lúc …` |
| `move` | `MWG vừa biến động mạnh lúc …` |
| `in_zone` | `ACB vừa vào vùng mua lúc …` |
| `buy_under_stop` | `ACB vừa xuống dưới cắt lỗ của kế hoạch lúc …` |
| `sell_pressure`, `bid_dry` | `HPG bị bán mạnh gần cắt lỗ lúc …`, `SSI bên mua cạn gần sàn lúc …` |
| `no_quote` | `GAS không đọc được giá lúc …` |
| `cross_cut`, `fall` | `VNINDEX vượt ngưỡng giảm tỷ trọng lúc …`, `VNINDEX vừa giảm mạnh lúc …` |

- Several: joined by "; ", "Hành động" first, then the newest. At most three, then ` và 2 cảnh báo khác`, a link:
  `HPG vừa xuống dưới cắt lỗ lúc 10:42; SSI vừa tới gần cắt lỗ lúc 10:41; ACB vừa vào vùng mua lúc 10:39 và 2 cảnh báo khác`.
- A listing appears once, with its most serious alert, the newest if equal.
- It tells what happened at that time, so it does not change or go when the price recovers. The row says how it is now.

**Pressing.**

- A listing: `#/?symbol=HPG`, the existing deep link, which opens the row's group, scrolls to it and outlines it. From any
  screen, and again when the address is already that one. An index: `#/?section=market`. "2 cảnh báo khác":
  `#/?section=alerts`. None of them closes the bar.
- "Đóng" empties the whole bar. The next new alert opens it with that alert only.

**Room.** The bar must not hide what it leads to: its height is added to `scroll-margin-top` of `[data-section]` and
`[data-symbol]`, and to the `top` of the account screen's sticky `.assume-banner`, which then stands under it. When the bar
appears or goes while the page is scrolled down, what is being read must not jump.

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
- What is on screen does not jump on a push, and the browser's own scroll anchoring is not turned off.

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
- A what-if is as today: real prices behind it ("thật 27.350") change in place, and the figures, sliders and order stay.
  The alert bar stands above the what-if's banner.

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
| Loading, load failed, no data at all | As today; no "Mới", no new alert in the bar |
| Fast beat not started (before the first scan) | As today |
| Nothing changed | Nothing moves; only the status line's time goes on |
| Websocket lost | No banner. Rows change to "giá lúc …" as they pass 60 seconds; when none is left, the status line is today's |
| Websocket back | The times leave at the next update |
| Price becomes unknown, or known again | "—" or the number |
| No new alert, or the bar was closed | No bar, and no empty space for one |
| Lunch | Prices still; "Mới" ends by its own minute; the bar stays |
| 15:00 | "Giá quét cuối phiên 14:59"; the top group closes as today; "Mới" goes with it; the bar stays until closed |
| Listing in the bar no longer held or planned | Its text stays, without a link |
| Many new alerts at once | One bar with three, then "và N cảnh báo khác"; each row has its mark; the headline as today |
| Long sentence, long code strip | Wraps, never cut |
| Older server | Today's words and times. "Mới" and the bar work, at the 2-minute rhythm |
| Hidden tab | On return the bar holds what was raised meanwhile |

There is no disabled or success state: the only new controls are the bar's links and "Đóng".

### 3.6 Terminal

Starting line:

`Giao diện TradingAgents: {url} (Ctrl+C để dừng). Trong phiên, giá và cảnh báo cập nhật khoảng 5 giây một lần khi websocket có số, nếu không thì mỗi 2 phút. Tài khoản và lệnh khớp đọc mỗi 2 phút. Không gọi model.`

Help, in English: "During the session, prices and alerts update about every 5 seconds when the websocket has them,
otherwise every 2 minutes; the account and fills are read every 2 minutes. No model is called."

### 3.7 Guide

For `HUONG_DAN.md`, "Màn Hôm nay": "Giá đổi tại chỗ, không nháy; giờ cập nhật nằm ở dòng đầu màn. Khi có cảnh báo mới, một
thanh báo bám ở đầu màn hình, ví dụ "HPG vừa xuống dưới cắt lỗ lúc 10:42": bấm vào mã để tới dòng của nó, bấm "Đóng" để
cất. Nhiều cảnh báo gộp vào một thanh. Dòng của mã được tô nền và ghi "Mới" trong một phút. Khi giá hồi, mã ở lại "Cần xem
bây giờ" thêm tối đa 2 phút; thanh báo vẫn còn tới khi bạn đóng. Ở màn Báo cáo, Kết quả, Tác vụ, Cài đặt, thanh chỉ thêm
cảnh báo mới khi bạn quay lại Hôm nay, Biểu đồ hoặc Tài khoản."

## 4. Narrow windows

Only the existing breakpoints; no new one.

- Main column of 720 px or less: price and `giá lúc 10:41` stay in the first cell, the time on its own line if needed. The
  two chips stand above the sentence, over the full width.
- 760 px and below: the status line wraps between its parts and inside the longest one. The banner's text stays within
  three lines at 360 px without an error text.
- `Distances` at 760 px or less: `lúc 10:41` stays in the price column of 84 px.
- Alert bar at 760 px and below: only the first alert, then ` và 4 cảnh báo khác`, so that it stays within about three
  lines. "Đóng" is 44 px high. The bar sticks to the top; the bottom menu is unchanged.
- 360 px: no sideways scrolling, and the left bar of a new row stays inside the row.

## 5. Accessibility

- **Keyboard**: the bar adds its links, then "Đóng", between the menu and the content; no shortcut. The bar never takes the
  focus when it appears. After "Đóng" the focus goes to `#main`. If an update removes the focused link from the bar, the
  focus goes to "Đóng". A push never takes the focus away from a row (2.4).
- **Names**: the bar is a `<section aria-label="Cảnh báo mới">`; its button is "Đóng", with the accessible name "Đóng cảnh
  báo mới". The "Mới" chip is plain text, read after the level: "Theo dõi 10:42, Mới". The ruler keeps its label.
- **Prices are not announced.** The chart's readout loses `aria-live`; a separate `.sr-only` region with
  `aria-live="polite"` gets the readout's text only when the person moves to another session.
- **A new alert is announced once**: one `.sr-only` region with `role="status"` in the shell, always mounted, empty at first.
  When alerts join the bar it gets `Cảnh báo mới: ` and the text of those that joined, by the rules of 2.2. The bar itself is
  no live region, or its links and older alerts would be read again.
- **Contrast**: every ink used in a row or the bar, `--accent` included, is at least 4.5:1 on `--new-bg` in both themes.
- **Meaning without colour**: words for the alert and the time.
- **Motion**: none is added.

## 6. Decided here

| Decision | Reason |
|---|---|
| Amber for a new row, with a bar and a word | It stays in the alert family. Two ambers alone are too close |
| The alert bar has a new row's look, not a system banner's | It reports the market, not a fault, and leads to a row that looks the same |
| Every alert a row can show joins the bar, not only the stop | The person said "a new alert". Each comes once a day, so the number is limited |
| The two index alerts join too | They take the headline, and have no row to be noticed by |
| The bar does not change when the price recovers | It must not flicker, and a touch of the stop is what the person wants not to miss |
| Pressing a listing does not close the bar | The person wants it there until they close it; the others in it are still unread |
| New alerts wait while a screen without pushes is open | A connection on every screen would be more load on a Raspberry Pi; nothing is lost, only later |
| One alert in the bar on a phone | Three would cover too much of a small screen at all times |
| "Mới" compares with the previous data, with a limit of 2 minutes; the bar has none | A laptop waking up must not mark a morning's rows, but the bar is there so that nothing is missed |
| A returning alert is not "Mới" | New once a day (AC-22) |
| New alerts are announced, against t420's choice | They now come at any moment, and each comes once a day |
| The headline keeps "dưới cắt lỗ" while the alert is held | D8: it must not flicker. The row says the true distance |
| "Quét giá" keeps the slow scan's time | The task is the scan; the status line above already says the prices' time |
| The stale banner with both beats old names both rhythms | AC-51 says "as today" and AC-54 says it names both. Its opening stays, its end follows AC-54 |
| `lúc 10:41` on the account screen and on an index | Not asked by AC-50, but an old price beside fresh ones must say so there too |

## 7. Checkpoints

Alert bar

- UX-1 A changed price, index, profit, weight or ruler changes in place on every screen: no flash, animation or background follows from a price change alone.
- UX-2 When an alert becomes new while Hôm nay, a chart or Tài khoản is open, the bar appears in the same update with the words and time of 2.2, and stays at the top edge while the page scrolls.
- UX-3 The bar stays until "Đóng" is pressed: not on recovery of the price, after a minute, on changing screen, at 15:00, or when one of its links is pressed. Only a new day or a page reload also empties it.
- UX-4 Several alerts share one bar: "Hành động" first, then the newest, each listing once, at most three and then a link "N cảnh báo khác"; at 760 px and below at most one.
- UX-5 Pressing a listing in the bar, from any screen and more than once, opens Hôm nay with its row in view, outlined and not covered by the bar; an index leads to "Thị trường", "N cảnh báo khác" to the alert list.
- UX-6 No bar appears for the page's first data, for an alert returning the same day, or for one hidden behind a more serious one; after "Đóng" the next new alert appears alone.
- UX-7 Alerts raised while the connection was lost, the computer slept, or a screen without pushes was open join the bar at the next data, each with its own time.
- UX-8 The bar appears and goes without motion, never takes the focus, and does not make the content jump when the page is scrolled down.
- UX-9 During a what-if, the "Đang giả định giá" banner sticks directly under the bar and neither covers the other.

New alerts in the rows

- UX-10 A row whose shown alert is new has `--new-bg`, a 4 px `--warn` bar on the left and the chip "Mới" after the level chip.
- UX-11 The mark goes 60 seconds after it came, without a push, and the row keeps `--warn-bg` while its alert is active.
- UX-12 Nothing is "Mới" on first load; after a reconnect only alerts at most 2 minutes old are.
- UX-13 An alert that goes and returns the same day brings the row back without "Mới".
- UX-14 A new alert hidden behind a more serious one does not mark the row.
- UX-15 The chart's head shows "Mới" after its chip by the same rules.
- UX-16 The page adds no sound and no browser notification.

Stillness

- UX-17 A price change alone never changes the order of rows on Hôm nay, of names in the headline, of codes on the chart's strip, or of rows in "Khoảng cách tới các mức giá".
- UX-18 The order is computed again after a slow scan and when a row's group or alert changes; on the account screen also when a sort button is pressed.
- UX-19 A focused listing link keeps the focus when its row moves, without scrolling to it.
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
- UX-33 Alerts joining the bar are announced once through one `role="status"` region in the shell, in 5's words; it is empty on first load, and the bar itself is no live region.
- UX-34 `--new-bg` is in all four theme blocks with 2.1's values, and `contrast.test.ts` checks its row inks and `--accent` on it.
- UX-35 At 360 px, with the alert bar, a new row, a fallback time and the longest status line, nothing is cut and the page does not scroll sideways; "Đóng" is at least 44 px high.
- UX-36 A push leaves the open alert list, its filter, the chart's zoom and picked session as they were.
