# t355: Hôm nay leads to the ranking in the page, interface design

`mockup.html` beside this file shows the states, in light and dark, at desktop, tablet and phone widths. There was no
picture or Figma input: the look follows the existing screens. AC-n below are those of `../requirements.md`; where this
file is silent, that one decides.

In two places a terminal command becomes one link. No new component, screen or state. There is one new CSS rule (2.3)
and one rule removed.

## 1. Screens and flow

```
#/  Chưa có kế hoạch ───┐
#/  Bước 3 (first use) ─┴─ Mở Chạy lệnh để xếp hạng ─▶ #/control?section=run ─ Xếp hạng lại: Chạy ─▶ question ─▶ #/run
#/  Xem lý do ─ Mở Chạy lệnh để xếp hạng lại ────────▶ (the same place, unchanged)
```

- The link only navigates. The cost, the lock reasons and the confirmation are on `#/control`, as today.
- `#/control` scrolls to "Chạy lệnh", marks it and focuses it (existing `highlight`). No question is open.
- The browser's Back returns to `#/`.
- When the ranking ends, Hôm nay reads its data again by itself, and "Kế hoạch" takes the place of "Chưa có kế hoạch".

## 2. Layout and components

### 2.1 "Chưa có kế hoạch" (`PlanBlock`)

Same place as now: the second block of `.today-side`, between Tài khoản and Thị trường. Three elements, in this order:

```
Chưa có kế hoạch                                        h2
Xếp hạng rổ VN30 để có vùng mua, cắt lỗ và tỷ trọng.    p
[ Mở Chạy lệnh để xếp hạng ]                            a.btn
```

```tsx
<a className="btn" href="#/control?section=run">Mở Chạy lệnh để xếp hạng</a>
```

The link is a direct child of the section, straight after the paragraph, like "Xem lý do" after its warning line. The
paragraph's own margin gives the gap; no wrapper and no `.buttons`.

### 2.2 Step 3 of the first steps (`FirstSteps`)

The same three elements in the third `li` of `.steps`: `h2`, `p`, and the same `<a className="btn">`. `.steps li` already
aligns its content left and spaces it, so step 3 has the same shape as step 2.

| Step | Button, under the step's sentence | Class |
|---|---|---|
| Đăng nhập TCBS | "Đăng nhập" | `btn primary`, the only one |
| Thu thập dữ liệu | "Mở Tác vụ" | `btn` |
| Xếp hạng rổ VN30 | "Mở Chạy lệnh để xếp hạng" | `btn` |

### 2.3 Styles

Removed: `.steps .command`, unused from now on. `.command` stays for `#/control`.

Added, next to the other `.today-side` rules:

```css
/* a long name wraps in a narrow column: keep it off the border */
.today-side .btn { padding-block: var(--sp-1); text-align: center; }
```

Between 761 and about 900 px the side blocks stand in three columns, down to about 150 px each. The name then takes two
lines, and `.btn` has no vertical padding, so the letters would touch the border. The minimum height already covers one
line plus this padding, so a button on one line does not change. "Mở Chạy lệnh để xếp hạng lại" gets the same benefit;
its words, address and place do not change.

## 3. States and wording

### 3.1 Words

| Where | Text |
|---|---|
| Block, heading | "Chưa có kế hoạch" (existing) |
| Block, sentence | "Xếp hạng rổ VN30 để có vùng mua, cắt lỗ và tỷ trọng." |
| Block, link | "Mở Chạy lệnh để xếp hạng" |
| Step 3, heading | "Xếp hạng rổ VN30" (existing) |
| Step 3, sentence | "Để có kế hoạch, vùng mua và cắt lỗ." |
| Step 3, link | "Mở Chạy lệnh để xếp hạng" |

"Lệnh chạy trong terminal:", "Chạy trong terminal:", the command and "Chép" are gone from Hôm nay.

### 3.2 States

| State | What is shown |
|---|---|
| Loading | Grey boxes, unchanged; no link |
| First load failed | "Không đọc được dữ liệu: " and the cause, unchanged; no link |
| Empty: no data at all | "Chưa có dữ liệu", the sentence and the three steps, step 3 with the link. There is no side column, so the link is there once |
| No plan, other data, in `before`, `open`, `after`, `none` | The block of 2.1, the same in all four. In `after`, Tổng kết has no ranking part without a plan, so the link is there once |
| Plan, no signal | The plan; neither ranking link |
| Plan, signals | "Xem lý do", then the reasons and "Mở Chạy lệnh để xếp hạng lại", unchanged; never the new link as well |
| Ranking cannot run now (signed out, lost connection, another command running) | The link looks and works the same. It is never disabled; the row on `#/control` gives the reason |
| Ranking running | The link stays. The existing strip on top shows the progress |
| Ranking done | The block becomes "Kế hoạch: …". No message here; the strip says it is done |
| Ranking failed | The link stays; the strip says "Xếp hạng lại đã dừng vì lỗi" (existing) |

Hover: background `--panel-2`, as for every `.btn`. There is no success state of its own, since the link starts nothing.

Long content and many items: all the words are fixed, so only wrapping matters (2.3 and 4).

### 3.3 Guide

Suggested sentences for `HUONG_DAN.md` (AC-16):

- Item "Kế hoạch", last sentence: "Chưa có kế hoạch thì có liên kết "Mở Chạy lệnh để xếp hạng", cũng dẫn tới mục Chạy
  lệnh của màn Tác vụ và hệ thống; bấm liên kết chưa chạy gì."
- Row "Chưa có tài khoản, kế hoạch lẫn lần quét", its end: "… thu thập dữ liệu, xếp hạng rổ VN30 (liên kết "Mở Chạy
  lệnh để xếp hạng" dẫn tới mục Chạy lệnh)".

## 4. Narrow windows

Only the existing breakpoints:

- **1200 px and above**: side column of 304 px; the name fits on one line.
- **761 to 1199 px**: three side blocks in a row; the name wraps to two centred lines when its column is too narrow.
- **760 px and below**: blocks in one column; the link is at least 44 px high and as wide as its text, not full width.
- **360 px**: the name fits on one line in both places. With larger text it wraps; nothing is cut or scrolls sideways.

## 5. Accessibility

- **Element**: a real `<a href>`, so it opens with Enter, in a new tab, and is read as a link. No `role`, no `onClick`.
- **Name**: the visible text, with no `aria-label` or `title`. It makes sense in a list of links, and in the first steps
  it differs from "Mở Tác vụ", which opens the same section.
- **Keyboard**: page order, no new shortcut. First steps: "Đăng nhập", "Mở Tác vụ", "Mở Chạy lệnh để xếp hạng". In the
  block it is the only stop, where "Chép" used to be.
- **Focus**: the existing 2 px `--accent` ring, 2 px away. After the link, the focus is on "Chạy lệnh" (existing).
- **Announcements**: nothing new is live. There is no "Đã chép" here any more, as there is nothing to copy.
- **Contrast**: `--text` on `--bg` is far above 4.5:1, and the border `--line-strong` on `--bg` above 3:1, in both themes.
- **Motion**: none added. The mark on "Chạy lệnh" already respects reduced motion.

## 6. Decided here

| Decision | Reason |
|---|---|
| Both links outlined, not `.primary`, also in the block where no other button competes | They start nothing (AC-10); in the first steps, signing in comes first |
| No word on cost or time beside the link | Pressing it is free. The row it opens states the cost before anything runs, so it is kept in one place |
| No explanation of the lock here, and no disabled look | The requirements' decision; a dimmed link would hide the way to the reason |
| Step 2 keeps "Mở Tác vụ" | AC-6. The two names differ although they open the same section; step 3 says what to do there |
| The one new CSS rule | The link brings a long name into a column as narrow as 150 px. Without the rule nothing is cut, but the letters touch the border |
| The new rule covers every `.btn` of `.today-side`, not only the new link | "Mở Chạy lệnh để xếp hạng lại" is longer and wraps the same way; one-line buttons do not change |

## 7. Checkpoints

- UX-1 With `plan: null` and other data, the section `data-section="plan"` has exactly three children, in order: `h2` "Chưa có kế hoạch", `p` "Xếp hạng rổ VN30 để có vùng mua, cắt lỗ và tỷ trọng.", and the link "Mở Chạy lệnh để xếp hạng".
- UX-2 That section is the same in the phases `before`, `open`, `after` and `none`, and the page has exactly one link with that name in each.
- UX-3 With no data at all, step 3 is `h2` "Xếp hạng rổ VN30", `p` "Để có kế hoạch, vùng mua và cắt lỗ.", and the link "Mở Chạy lệnh để xếp hạng"; the page has that link once.
- UX-4 Both links are `<a>` with class `btn`, without `primary`, and `href="#/control?section=run"`.
- UX-5 Both links have no `onClick`, `role`, `aria-label`, `aria-disabled` or `title`; the accessible name is the visible text.
- UX-6 In both places there is no "terminal", no "tradingagents rank", no `.command` box and no "Chép".
- UX-7 In the first steps "Đăng nhập" is the only `.primary`, and Tab goes "Đăng nhập", "Mở Tác vụ", "Mở Chạy lệnh để xếp hạng".
- UX-8 The links are shown and unchanged when TCBS is signed out and when a command is running; no reason or cost is written beside them.
- UX-9 Pressing a link opens `#/control` with "Chạy lệnh" marked and focused and no question open; no `POST` is sent.
- UX-10 With a plan, the link named exactly "Mở Chạy lệnh để xếp hạng" is absent, with and without signals.
- UX-11 With signals, "Xem lý do" still shows the reasons and then "Mở Chạy lệnh để xếp hạng lại", in the plan block and in Tổng kết.
- UX-12 Keyboard focus on either link shows the 2 px `--accent` ring; hover gives the `--panel-2` background.
- UX-13 At 760 px and below both links are at least 44 px high and as wide as their text, not stretched to the column.
- UX-14 At 360 px the page does not scroll sideways and the name is whole, in both places.
- UX-15 At 800 px, where the side blocks are in three columns, the name wraps to two centred lines inside its column, with 4 px of padding above and below the text.
- UX-16 `styles.css` gains only `.today-side .btn { padding-block: var(--sp-1); text-align: center; }` (with its comment) and loses only `.steps .command`; `.command` stays.
- UX-17 On `#/control` without an API key, the box with `tradingagents login tcbs` and "Chép" looks and works as before.
