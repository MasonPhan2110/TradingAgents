# t420: money flow on Hôm nay, in the scan and in the evening report, interface design

`mockup.html` beside this file shows the main states, in light and dark, at desktop and phone widths. There was no
picture or Figma input: the look follows the existing screens. AC-n are those of `../requirements.md`; where this file
is silent, that one decides.

No new screen, component, colour or CSS rule. Three alert kinds get words and a place, and one muted line is added.

## 1. Screens and flow

| Where | What changes |
|---|---|
| Hôm nay, headline | Words for `sell_pressure` and `bid_dry` |
| Hôm nay, "Cần xem bây giờ" | Those two kinds bring a listing here; its row has their sentences |
| Hôm nay, "Cảnh báo" | The three kinds in the list; the missing-data line under the button |
| A listing's chart screen | The same sentences under the price; the messages in "Cảnh báo hôm nay" |
| Tác vụ và hệ thống, activity | The messages, through the existing "Cảnh báo {mã}: …". No change to its code |
| Terminal `scan`, Telegram `/scan` | The messages and the missing-data line |
| Evening report | Entry "Dòng tiền" in "I. Phiên hôm nay" |

Navigation is as today: a symbol opens its chart, the button opens the list. The numbers behind a row's sentence are in
the alert list and on the chart screen.

## 2. Layout and components

### 2.1 Which alert holds the row

Level first, as today, then the order in `FIRST` (`ui/src/today.ts`):

`stop` 0; `take_profit`, `floor`, `ceiling` 1; `near_stop` 2; `buy_under_stop` 3; **`bid_dry` 4; `sell_pressure` 5**;
`move` 6; any other kind 7. The default in `after` is 5 today and must become 7, or `no_quote` and `in_zone` would tie
with `sell_pressure`.

- The first alert gives the row its one chip (`Chip`: level and time), its place and its words in the headline.
- `foreign_sell` is not in `SAYS`: no place in the group, no chip, no sentence, no words in the headline.

New words in `SAYS`: `sell_pressure` "bị bán mạnh gần cắt lỗ", `bid_dry` "bên mua cạn gần sàn".

### 2.2 The row's sentence

The text in `.row-why > p` is built in this order. Parts are joined by one space, in one paragraph, in one colour.

1. The sentence of the alert that holds the row, as today, when it is an existing kind.
2. `bid_dry`, if active: "Bên mua đang cạn khi giá gần sàn." When the row's alert is `floor`, which has already said the
   price is at the floor: "Bên mua đang cạn."
3. `sell_pressure`, if active: "Bên bán đang áp đảo trong 30 phút qua."
4. With `sell_pressure` active, the distance to the stop by the existing `toStop`, unless the row's alert is `stop` or
   `near_stop`, which has said it.
5. The plan's sentence, as today, but without its own distance to the stop when 1 or 4 has said it.

Parts 2 to 4 are the same whether the flow alert holds the row or only follows another one. So `reason` needs all the
active alerts of the listing, not only the first; the row and the chart screen must both give it them.

A plan sentence that says not to buy ("Giá đang dưới mức cắt lỗ của kế hoạch, đừng mua theo.") stays after part 4: one
is a number, the other an instruction.

| Active alerts | Row |
|---|---|
| `sell_pressure` | "Bên bán đang áp đảo trong 30 phút qua. Cách mức cắt lỗ 550 đồng (2,0%)." |
| `near_stop`, `sell_pressure` | "Cách mức cắt lỗ 300 đồng (0,5%). Nếu đóng cửa ở mức đó, lỗ 1.200.000. Bên bán đang áp đảo trong 30 phút qua." |
| `stop` (before 14:15), `sell_pressure` | "Đang dưới mức cắt lỗ 200 đồng (0,3%). Chưa phải tín hiệu bán, vì cắt lỗ tính theo giá đóng cửa. Xem lại từ 14:15. Bên bán đang áp đảo trong 30 phút qua." |
| `bid_dry`, a pick waiting for tranche 2 | "Bên mua đang cạn khi giá gần sàn. Chờ đợt 2: VNINDEX đóng cửa từ 1.760 trở lên." |
| `floor`, `bid_dry` | "Giá sát sàn, có thể không bán được. Bên mua đang cạn." then the plan's sentence |
| `move` (action), `bid_dry`, `sell_pressure` | "Biến động −5,6% trong ngày. Cần tìm nguyên nhân. Bên mua đang cạn khi giá gần sàn. Bên bán đang áp đảo trong 30 phút qua. Cách mức cắt lỗ 1.500 đồng (1,9%)." |
| `foreign_sell` | As today, without a word on foreign trading |

**`bid_dry` alone is rare for a holding.** On HOSE the floor is 7% under the reference, so a price within 2% of it is
already down about 5% and has an `action` level `move`. The usual rows are the sixth, and the fourth for a pick still
waiting. Tests should include both.

### 2.3 The missing-data line

In `Alerts` (`TodayScreen.tsx`), a `<p className="muted">` straight after the button "Xem N cảnh báo hôm nay", or after
"Chưa có cảnh báo hôm nay." when there is none. It stays there when the list is open, above the filters. No chip, icon,
warning colour, link or count. The margin is the existing `.today p`.

The server sends the finished sentence in one optional text field of the overview, the same words as in the terminal,
Telegram and the journal. The page does not build or change it.

### 2.4 Alert messages

Written by `scan.py`, so numbers keep the format of the existing messages ("59,200", "71.2%"). Billions have one decimal.

| Kind | Message |
|---|---|
| `sell_pressure` | "bán chủ động chiếm 71.2% trong 30 phút giao dịch gần nhất (khớp 8.4 tỷ đồng); giá 59,900, mức cắt lỗ 58,900." |
| `bid_dry` | "ba giá mua tốt nhất còn 12,300 cổ phiếu, bằng 8.9% ba giá bán tốt nhất (11.0 tỷ đồng); giá 79,500, giá sàn 78,400." |
| `bid_dry`, no bids | "không còn lệnh mua ở ba giá tốt nhất, bên bán đang chờ 11.0 tỷ đồng; giá 79,500, giá sàn 78,400." |
| `foreign_sell` | "khối ngoại bán ròng 42.5 tỷ đồng từ đầu phiên, bằng 18.3% khối lượng khớp." |

The first letter is lower case, as in the existing ones. The list keeps the numbers of the first scan of the day that
raised the alert, with its time, as today.

### 2.5 Terminal and Telegram

- Terminal: alerts as today ("theo dõi", yellow). The missing-data line comes after them, or after "Không có gì cần chú
  ý.", in `dim`, indented by two spaces, before "Có thể cần xếp hạng lại".
- Telegram: the line comes after the alerts and before "Có thể cần xếp hạng lại", as plain text.
- "Thấp-Cao" of a listing priced from the websocket is one "-", not "---".

### 2.6 "Dòng tiền" in the evening report

The second entry of "I. Phiên hôm nay", after "Tổng kết". Numbers in the report's own format.

```
Nguồn: `collect` 29 mã, websocket 2 mã. Có số liệu cho 31/33 mã.

- **Mua chủ động ròng**: TCB +84.2 tỷ (mua 61%); FPT +37.5 tỷ (mua 57%); MBB +12.9 tỷ (mua 54%)
- **Bán chủ động ròng**: MWG -96.4 tỷ (mua 34%); HPG -58.1 tỷ (mua 41%); VCB -22.6 tỷ (mua 43%)
- **Khối ngoại mua ròng**: TCB +31.8 tỷ; ACB +9.4 tỷ; GAS +4.0 tỷ
- **Khối ngoại bán ròng**: FPT -142.5 tỷ; HPG -61.3 tỷ; SSI -18.7 tỷ
```

## 3. States and wording

### 3.1 The missing-data line

| Missing | Text |
|---|---|
| Active selling | "Thiếu số liệu: chưa xét được lực bán 30 phút qua của ACB." |
| The book | "Thiếu số liệu: chưa xét được bên mua gần sàn của SSI." |
| Both | "Thiếu số liệu: chưa xét được lực bán 30 phút qua của ACB, HPG, VCB và 2 mã khác; chưa xét được bên mua gần sàn của SSI." |

At most three symbols in each part, then "và N mã khác", as in the headline. The order is the scan's: holdings, then picks.

### 3.2 Hôm nay

| State | What is shown |
|---|---|
| Loading, load failed, no data at all | Unchanged |
| In session, nothing raised or missing | Unchanged |
| Only `foreign_sell` | The listing stays in its usual group, without the warning background. "Chưa có gì cần xem ngay". The alert is in the list, under "Theo dõi" |
| Alert no longer raised | The row leaves the group or loses the sentence at the next read; the list says " · đã qua" (existing) |
| No alert, data missing | "Chưa có cảnh báo hôm nay.", then the line |
| Before, after or without a session | No line and no "Cần xem bây giờ"; the list keeps the day's alerts |
| KILL on | The two flow alerts still show. KILL only holds back buying, and the plan's sentence says so |
| Older server or journal | Without the field: no line, no empty paragraph |
| Price or stop unknown | Part 4 is left out; "Bên bán đang áp đảo trong 30 phút qua." stands alone |
| Very long | Sentences and messages wrap, never cut. Row and list item grow |
| Very many | Headline: three names, then "và N mã khác". The list has no limit, as today |

There is no disabled or success state: nothing new can be pressed.

### 3.3 "Dòng tiền"

| State | Text |
|---|---|
| One source | "Nguồn: `collect`. Có số liệu cho 33/33 mã." or "Nguồn: websocket (số cuối phiên). Có số liệu cho 30/33 mã." |
| Nobody in one list | "không có mã nào" after the colon |
| One kind of figure unknown for every listing | "không có số liệu" after the colon, on its two lines |
| Neither source | "Không có số liệu dòng tiền của ngày 2026-11-06. Chạy `tradingagents collect` để có." |
| Before 15:00 | "Phiên chưa đóng cửa nên chưa có số liệu dòng tiền cả ngày." |

### 3.4 Guide

Suggested for `HUONG_DAN.md` 3m:

- Row "Cần xem bây giờ", added to the list: "bị bán mạnh khi gần cắt lỗ, bên mua cạn khi gần sàn". Then: "Khối ngoại bán
  ròng lớn không lên đây, chỉ nằm trong danh sách cảnh báo."
- After "Cảnh báo": "Dòng chữ mờ "Thiếu số liệu: …" dưới nút cho biết lần quét gần nhất chưa xét được lực bán hoặc bên
  mua của những mã nào. Đó không phải cảnh báo; các cảnh báo giá vẫn chạy bình thường."

## 4. Narrow windows

Only the existing breakpoints, with no new rule.

- Column of 720 px or less: the sentence takes the full width of the row, above the ruler.
- 760 px and below: headline 25 px, buttons 44 px high. The added sentence is one or two more lines. The missing-data line
  wraps under the button.
- 360 px: no sideways scrolling. The alert list keeps its three columns and the message wraps in the third.

## 5. Accessibility

- **Keyboard**: no new stop. Order: the alerts button, filters, symbols in the list, then rows.
- **Names**: the button keeps "Xem N cảnh báo hôm nay" / "Ẩn cảnh báo" and `aria-expanded`. N does not count the line.
- **Screen reader**: the row reads symbol, price, holding, level and time, sentence, ruler. The line is a plain paragraph in
  the region "Cảnh báo", read after the button.
- **Changes are not announced**, as for today's alerts: the page reads again after each scan, and a live region would
  interrupt each time. The headline, first on the page, has the news.
- **Meaning without colour**: level and reason are words. The line uses `--muted` on `--bg`, over 4.5:1 in both themes;
  row text on `--warn-bg` keeps `--text`.
- **Motion**: none.

## 6. Decided here

| Decision | Reason |
|---|---|
| `bid_dry` before `sell_pressure` | Same order as the existing `floor` before `near_stop`: not being able to sell limits what can be done about the stop |
| With both active, both sentences | The person chose to see every reason at once; each is short |
| The distance to the stop also when `sell_pressure` only follows `move`, `floor` or another alert | "Selling dominates" matters because of the stop, and AC-43 asks for it. The person's example already has it |
| The row says "30 phút qua", the message "30 phút giao dịch gần nhất" | The first is the sentence the person chose. The second is exact at 13:05 and at 14:45, when the window is not the last 30 minutes of the clock |
| The message gives price and stop, no percentage between them | The scan measures from the stop, the page from the price; two slightly different percentages would look like an error |
| Up to three symbols for each of the two missing things | They can be different listings, and one shared limit could hide a whole part |
| The line starts with "Thiếu số liệu:" | Terminal and Telegram have no muted text of their own kind to set it apart from an alert |
| "Dòng tiền" is a list, not a table | Four short rankings with different figures; a list also reads well on a phone |

## 7. Checkpoints

- UX-1 In session, a listing whose only active alert is `sell_pressure` is in "Cần xem bây giờ" with the chip "Theo dõi {giờ}", and the headline has "{mã} bị bán mạnh gần cắt lỗ".
- UX-2 The same for `bid_dry`, with "{mã} bên mua cạn gần sàn"; also for a pick not held and waiting for its tranche.
- UX-3 With only `foreign_sell` active, the listing is in its usual group without `.alerted` or chip, is not in the headline's number or names, and its row does not mention foreign trading.
- UX-4 Among `watch` alerts the row's alert follows the order of 2.1: `near_stop` and `buy_under_stop` before `bid_dry`, `bid_dry` before `sell_pressure`, `sell_pressure` before `move`. Any `action` alert of a kind in `SAYS` comes before both new kinds.
- UX-5 A row never has more than one chip.
- UX-6 Only `sell_pressure`, held, nothing due, price above the stop: the row reads exactly "Bên bán đang áp đảo trong 30 phút qua. Cách mức cắt lỗ {n} đồng ({p}%)."
- UX-7 `near_stop` and `sell_pressure`: the near-stop sentences first, then "Bên bán đang áp đảo trong 30 phút qua."; the distance appears once.
- UX-8 `move` or `floor` holding the row with `sell_pressure` active: the row has the selling sentence and the distance to the stop, once, whatever the plan's work is.
- UX-9 `bid_dry` reads "Bên mua đang cạn khi giá gần sàn.", and "Bên mua đang cạn." when the row's alert is `floor`.
- UX-10 With `bid_dry` and `sell_pressure` both active, both sentences are there, `bid_dry` first.
- UX-11 The row's flow sentences give no percentage of selling and no billions.
- UX-12 The chart screen shows the same sentence and chip as the row, and its "Cảnh báo hôm nay" shows the messages of all three kinds.
- UX-13 The messages of the three kinds follow 2.4 and are shown whole in the list, on the chart screen and in the system activity; no raw kind name appears anywhere.
- UX-14 All three kinds are counted and shown under the filter "Theo dõi".
- UX-15 The missing-data line is a `p.muted` directly after the alerts button, or after "Chưa có cảnh báo hôm nay."; it is visible with the list closed and does not move when it opens.
- UX-16 The line has no chip, icon, link or warning colour, and changes neither N on the button nor the filters' numbers.
- UX-17 The line is absent outside the session, when nothing is missing, and when the server does not send it; no empty paragraph is left.
- UX-18 The line's text follows 3.1, with at most three symbols in each part, then "và N mã khác".
- UX-19 The page shows the line exactly as sent, and terminal, Telegram and Hôm nay have the same words.
- UX-20 In the terminal the line is `dim` and after the alerts; in Telegram it is after the alerts and before "Có thể cần xếp hạng lại".
- UX-21 In the terminal "Thấp-Cao" is a single "-" when the day's low and high are unknown.
- UX-22 At 360 px, with the list open and a row of five sentences, the page does not scroll sideways and no text is cut.
- UX-23 `ui/src/styles.css` does not change; light and dark both use the existing variables.
- UX-24 No new focusable element, live region or motion is added.
- UX-25 "Dòng tiền" is the second entry of "I. Phiên hôm nay": the source line, then the four lists in the order and form of 2.6.
- UX-26 "Dòng tiền" uses the exact words of 3.3 for an empty list, unknown figures, no source and an open session.
