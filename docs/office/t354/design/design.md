# t354: "Xếp hạng lại" in the page, interface design

`mockup.html` beside this file shows the main states, in dark and light, at desktop width and at 360 px. There was no
picture or Figma input: the look follows the existing screens. The words are those of `../requirements.md` (AC-n
below); where this file is silent, that one decides.

The change adds one row, one table line, new words and one link to screens that exist. It needs **two new CSS rules**
(2.1 and 2.4) and no new component.

## 1. Screens and flow

```
#/  "Xem lý do" ─ link ─▶ #/control?section=run ─ Chạy ─▶ question ─ Xác nhận chạy ─▶ #/run
                              ▲                            │ Để sau                    │ running
                              └────────────────────────────┘                           ├─▶ done  ─ Đọc báo cáo ─▶ #/reports?report=…
     any other screen: run strip ───────────────────────────────────────────▶ #/run    └─▶ error ─ Chạy lại từ đầu ─▶ question ─▶ #/run
```

- `#/control`, row Xếp hạng lại: ready → question → sending → `#/run`; or locked; or refused (stays on the screen).
- `#/run`: running → done or failed; failed → question → running again.
- `#/`: the link only navigates. Nothing on that screen starts a run.

## 2. Layout and components

### 2.1 Chạy lệnh (`TasksScreen`, `Commands`)

A fifth row, last, in the same markup as the others: `.cl` > `.cl-top` > name, description and note on the left,
`.cl-do` with one `.btn` "Chạy" on the right. No heading, gap, icon, badge or tinted background sets it apart.

```
│ Thu thập dữ liệu                                                                    │
│ Tải dữ liệu thị trường mới nhất.                                                    │
│ Không gọi model AI                                                         [ Chạy ] │
├─────────────────────────────────────────────────────────────────────────────────────┤
│ Xếp hạng lại                                                                        │
│ Lập lại kế hoạch của rổ.                                                            │
│ **Gọi model AI, tốn tiền, là lệnh tốn nhất, thường 20–40 phút.** Cần TCBS còn …     │
│                                                                            [ Chạy ] │
```

What differs is the cost (option B, chosen by the person). The note stays **one** `<p className="muted">`, and its first
sentence is in a `<span className="cl-cost">`:

| Part | Look |
|---|---|
| "Gọi model AI, tốn tiền, là lệnh tốn nhất, thường 20–40 phút." | `--text`, weight 600, the note's own size (`--fs-2`) |
| " Cần TCBS còn đăng nhập." | `--muted`, normal weight, as in Báo cáo sáng |

```css
.cl-cost { color: var(--text); font-weight: 600; }
```

It is not `--warn`: that colour says "blocked" in this list. The span appears only when the row is ready. A lock line
replaces the whole note and has no emphasised part. The paragraph's text, read as a whole, is exactly that of AC-2; a
test should read it with `toHaveTextContent`, since `getByText` does not join text across elements.

The question is the existing `Confirm`, under the row, with "Chạy bây giờ?" in `<b>` like the others.

### 2.2 Trạng thái tác vụ

A row "Xếp hạng" after "Phân tích mã", with the existing cells and classes (`task-running`, `task-blocked`, `task-off`)
and the existing icons for running and blocked. No new column and no emphasis.

### 2.3 Hoạt động hôm nay

Existing `.nk` rows (time, text), with the words of AC-19. Errors are not coloured here, as for the other commands.

### 2.4 Màn chạy (`RunScreen`)

- **Running**: `h1`, line under it, "Các bước" with nine `.buoc` rows, "Log chạy" beside it. Existing `Steps`.
- **Done**: `.btn.primary` "Đọc báo cáo" in the heading, only when `report` is there.
- **Failed**: in the existing `.loi-o` frame, the server's text in `<code>`, and right under it, inside the same frame,
  a `<p>` "Không có kế hoạch mới. Kế hoạch cũ, nếu có, vẫn đang được dùng." It uses the body font, `--text`, normal
  weight: it reassures, so it is not in the warning colour. New rule for the gap:

```css
.loi-o code + p { margin-top: var(--sp-2); }
```

- "Chạy lại từ đầu", its lock line and its question stay in `.run-head` / `.run-ask`, above the frame.

### 2.5 Dải trạng thái (`RunStrip`)

No layout change; only the words of AC-23. A long sentence wraps, as `.run-strip` already does.

### 2.6 Hôm nay (`RerankSignals`)

Opened, the block reads: warning line, "Ẩn lý do", the `.reasons` list, then
`<a className="btn" href="#/control?section=run">Mở Chạy lệnh để xếp hạng lại</a>`. It is an outlined button like
"Ẩn lý do" above it and the links beside it, not `.primary`, because it only navigates. The spacing above it comes from
the list's own margin. The sentence and the `CopyCommand` box go. Both users of the component (plan block and "Tổng
kết") get this from the one change.

## 3. States and wording

### 3.1 The row Xếp hạng lại

First match wins.

| State | Note under the description | Button |
|---|---|---|
| Status not read yet | The whole screen says "Đang tải…" or "Không đọc được dữ liệu." (existing) | none |
| Connection lost | "Mất kết nối, chưa chạy được lệnh", `.muted` | disabled |
| TCBS signed out or expired | "Bị chặn, cần đăng nhập TCBS", `.warn-text` | disabled |
| Any command running | "Chờ lệnh đang chạy xong. Mỗi lúc chỉ chạy một lệnh.", `.muted` | disabled |
| Ready, also in the session | the note of 2.1 | enabled |
| Asking | the note of 2.1, and the question under the row | enabled |
| Sending | the question is gone; no spinner; a second press sends nothing (existing behaviour) | enabled |
| Refused, 400 or 409 | the server's words in `<p className="warn-text" role="alert">` under the row | by the rules above |
| Other failure | the same place: "Không chạy được: " and the cause | enabled |

Question here: "**Chạy bây giờ?** Xếp hạng lại gọi model AI nên tốn tiền. Đã chạy thì không hủy được. Kế hoạch hiện tại
sẽ được thay khi chạy xong." Buttons "Xác nhận chạy" (`.primary`) and "Để sau".

Question on `#/run`: "**Chạy bây giờ?** Xếp hạng lại gọi model AI nên tốn tiền. Chạy lại là gọi lại từ đầu. Đã chạy thì
không hủy được. Kế hoạch hiện tại sẽ được thay khi chạy xong." Same buttons.

### 3.2 Heading of `#/control`

| Case | Title | Line under it |
|---|---|---|
| Ranking running, nothing more urgent | "Đang chạy xếp hạng lại" | "Các lệnh khác chờ tới khi lệnh này xong." (existing) |
| Signed out or expired | existing titles | "Quét giá, báo cáo sáng, báo cáo chiều và xếp hạng lại bị chặn tới khi đăng nhập." |

### 3.3 Status table, row "Xếp hạng"

| `state` | Trạng thái | Ghi chú |
|---|---|---|
| `ready` | "Sẵn sàng" | "Cần TCBS còn đăng nhập" |
| `ready`, with `error` | "Sẵn sàng" | "Lần chạy gần nhất lỗi: " and the error |
| `running` | "Đang chạy" with its icon | "Từ 09:12" |
| `blocked` | "Bị chặn" with its icon | "Cần đăng nhập TCBS" |
| `off` | "Tắt" | "—" |

A server without the task sends seven tasks: the table then shows seven rows and nothing breaks.

### 3.4 `#/run`

| State | `h1` | Below it |
|---|---|---|
| Running | "Đang xếp hạng lại" | "Bắt đầu 09:12, đã chạy 14 phút. Không hủy được. Rời màn này thì lệnh vẫn chạy." (existing) |
| Done | "Xếp hạng lại đã xong" | "Chạy từ 09:12 đến 09:41." and "Đọc báo cáo" |
| Done, no `report` | "Xếp hạng lại đã xong" | the same line, no button |
| Failed | "Xếp hạng lại đã dừng vì lỗi" | "Bắt đầu 09:12, dừng lúc 09:33.", "Chạy lại từ đầu", the frame of 2.4 |

Step rows, in order: name, "(gọi model AI)" in `.muted` where the server's `ai` is true, then the existing label at the
right ("Chờ", "Từ …", "Xong lúc …", "Lỗi lúc …", "Bỏ qua", "Chưa chạy"). The names are those of AC-24.

When the CIO's decision was unreadable, the server's own text already says that the old plan stays. The line of 2.4 is
still shown: the rule is the same for every failure and does not depend on what an error text contains. In that case the
server marks "Quyết định của CIO" as failed and "Viết báo cáo" as done; the list shows it as sent (mockup, frame 12).

### 3.5 Hôm nay

| State | What is shown |
|---|---|
| No signal | unchanged |
| Signals, closed | "Có một tín hiệu nên xếp hạng lại" or "Có 3 tín hiệu nên xếp hạng lại", and "Xem lý do" |
| Signals, open | "Ẩn lý do", the reasons, "Mở Chạy lệnh để xếp hạng lại" |
| No plan yet | unchanged, still with the terminal command |

The link is there also when the ranking is locked at the moment: the row it leads to says why.

### 3.6 Long content and many items

- A long server error wraps in the `.loi-o` frame, in the table's note cell and under the command row. It is never cut.
- Many reasons lengthen the list and push the link down; there is no inner scroll.
- Many activity lines lengthen the page, as today.

## 4. Narrow windows

Only the existing breakpoints:

- **1200 px and below**: the side column of `#/control` and `#/` goes under the main one.
- **Run screen container 1120 px and below**: "Log chạy" goes under "Các bước".
- **760 px and below**: in `.cl-top` the button goes under the text, left-aligned; buttons are 44 px high, the new link
  included. The cost sentence wraps over two or three lines; it is not shortened.
- **360 px**: the two buttons of the question fit on one line or wrap, long step names wrap in their column with the time
  at the right, table cells wrap. Nothing makes the page scroll sideways.

## 5. Accessibility

- **Order**: Tab goes through the rows from top to bottom, so "Chạy" of Xếp hạng lại is the last control of "Chạy lệnh".
  When its question is open, "Xác nhận chạy" and "Để sau" follow it. No new shortcut.
- **Focus**: opening the question puts the focus on "Để sau", the choice that spends nothing. "Để sau" gives it back to
  the button that opened the question, on both screens. The link of Hôm nay puts it on the section "Chạy lệnh"
  (existing `highlight`), and the next Tab enters the list.
- **Names**: five buttons in a list, four of them called "Chạy", one of them free and one the most expensive. The visible
  name stays, and each button of the list gets `aria-describedby` pointing at its row's `h3` and note. A screen reader
  then says "Chạy, nút, Xếp hạng lại, Gọi model AI, tốn tiền, …". It is written once in the shared row, so all five have it.
- **Question**: the group keeps the name "Xác nhận chạy lệnh" and gets `aria-describedby` pointing at its paragraph,
  because the focus lands on a button after the text and the cost would otherwise go unheard. It is one change in
  `Confirm` (ids from `useId`), and it adds no visible word.
- **Announcements**: refusals are `role="alert"`; the strip is in its `role="status"` region; the `h1` of `#/run` is
  `aria-live="polite"` and says when the ranking ended or failed. Locks and the failure line are plain text, not
  announced on their own. Nothing new is live.
- **Meaning without colour**: the cost is said in words and by weight; blocked and running have words and an icon.
- **Contrast**: `--text` and `--muted` on `--bg`, and `--text` on `--warn-bg`, all above 4.5:1 in both themes.
- **Motion**: none added. The deep-link pulse already respects reduced motion.

## 6. Decided here

| Decision | Reason |
|---|---|
| The emphasis covers only the cost sentence, at the note's size, and only when the row is ready | Option B; larger type would compete with the names, and a lock line has no price in it |
| The failure line is normal text in the body font | It is the page's voice, apart from the server's monospaced text, and good news inside a warning |
| The failure line is shown also when the error text says nearly the same | One rule for every failure (AC-26); reading the error's words to hide it would be fragile |
| The link is outlined, not primary | It starts nothing |
| The link leads to the section, not to the row | AC-31. On a phone the row may need a short scroll; a new link target for one row is not worth it now |
| Descriptions for the buttons and the question | Without them, a person using a screen reader could pay without hearing the price. Visible words and names stay |

## 7. Checkpoints

- UX-1 "Chạy lệnh" has five `.cl` rows; the last is "Xếp hạng lại" with "Lập lại kế hoạch của rổ." and a `.btn` "Chạy", with no heading, extra gap, icon or background of its own.
- UX-2 When the row is ready, its note is one `.muted` paragraph whose text is exactly "Gọi model AI, tốn tiền, là lệnh tốn nhất, thường 20–40 phút. Cần TCBS còn đăng nhập."
- UX-3 In that note, only the first sentence (to "phút.") is in `.cl-cost`: `--text`, weight 600, same font size as the rest; the second sentence stays `--muted`. Neither uses `--warn`.
- UX-4 A locked row shows only its lock line, without `.cl-cost`; the line is `.warn-text` for the TCBS lock and `.muted` for the lost connection and the running command. The notes of the other four commands have no `.cl-cost`.
- UX-5 The question on `#/control` appears under the row with the exact words of 3.1, "Chạy bây giờ?" in bold, "Xác nhận chạy" as `.primary` and "Để sau" focused.
- UX-6 "Để sau" closes the question and puts the focus on the button that opened it, on `#/control` and on `#/run`.
- UX-7 A refused run shows its text under the row Xếp hạng lại in a `.warn-text` with `role="alert"`, and the page stays on `#/control`.
- UX-8 The heading of `#/control` has the words of 3.2 while a ranking runs, and when TCBS is signed out or expired.
- UX-9 The status table has the row "Xếp hạng" right after "Phân tích mã", with the words of 3.3 and the existing icons and classes for running and blocked.
- UX-10 The activity shows "Bắt đầu xếp hạng lại", "Xếp hạng lại xong" and "Xếp hạng lại dừng vì lỗi" as ordinary `.nk` rows.
- UX-11 `#/run` shows the titles of 3.4 for a ranking, and nine steps with the Vietnamese names of AC-24, "(gọi model AI)" in `.muted` on those the server marks.
- UX-12 The strip says "Đang xếp hạng lại, bước 5/9: Viết thẻ từng mã" while running, and the done and error words of AC-23 afterwards; it links to `#/run`.
- UX-13 "Đọc báo cáo" is `.btn.primary` in the heading of a finished ranking with a report, and absent without one.
- UX-14 A failed ranking shows "Không có kế hoạch mới. Kế hoạch cũ, nếu có, vẫn đang được dùng." as a `<p>` inside `.loi-o`, right after the `<code>` of the error, in `--text`, normal weight, body font, 8 px below it.
- UX-15 That line is there for every failed ranking, and for no other command and no other state.
- UX-16 "Chạy lại từ đầu" of a ranking asks with the exact words of 3.1, without "Báo cáo"; when locked, it shows the same lock lines as `#/control`.
- UX-17 On Hôm nay, the opened reasons are followed by an `<a className="btn">` "Mở Chạy lệnh để xếp hạng lại" to `#/control?section=run`, not `.primary`, in the plan block and in "Tổng kết"; the sentence, the terminal command and its copy button are gone from this block.
- UX-18 The link opens `#/control` with the section "Chạy lệnh" scrolled to, marked and focused, and no question open.
- UX-19 The no-plan block and the first steps of Hôm nay still show the terminal command with its copy button.
- UX-20 Each button of "Chạy lệnh" keeps its visible name and has `aria-describedby` naming its row's `h3` and note.
- UX-21 The question's group is named "Xác nhận chạy lệnh" and its `aria-describedby` points at the paragraph with the question.
- UX-22 With the keyboard alone: Tab reaches "Chạy" of Xếp hạng lại as the last control of the list, Enter opens the question, Shift+Tab from "Để sau" reaches "Xác nhận chạy"; each shows the 2 px `--accent` focus ring.
- UX-23 At 760 px and below, "Chạy", both buttons of the question, "Chạy lại từ đầu", "Đọc báo cáo" and the new link are at least 44 px high, and "Chạy" is under the text.
- UX-24 At 360 px, the row, its question, the table with a long error, the nine steps, the failure frame and the link wrap: the page does not scroll sideways and no text is cut.
- UX-25 The only new CSS is `.cl-cost` and the gap in `.loi-o`; every colour is a theme variable, so both themes work.
