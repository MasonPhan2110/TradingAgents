# t330: Settings page (Cài đặt), interface design

`mockup.html` beside this file shows the main states in dark and light. There was no design input, so the look follows
the existing screens. Where this file is silent, `../requirements.md` decides.

## 1. Screens and flow

One screen, `#/settings`, reached from the sidebar (`HỆ THỐNG` → `Cài đặt`, last group) or the page search ("cai").

- **Page**: loading → list, or loading → load error → (`Thử lại`) → loading.
- **Editable row**, each on its own: at rest → (`Lưu` or Enter) saving → saved or failed.
- **Stored row**: at rest → (`Xóa`) browser confirm → deleting → deleted or failed.
- **Row from the environment or `.env`**: read only, no transitions.

The title and the protection banner stay in place in all page states. There is no dialog other than the browser's
`window.confirm`, no toast, and no page-level "save all".

## 2. Layout and components

### Page

`<div className="settings-screen">`: `max-width: 900px`, a flex column with `gap: 12px`. From top to bottom:

1. `<h1 className="office-title" tabIndex={-1}>Cài đặt</h1>`. `.office-title` is the product's page title (18px, 600).
2. Protection banner: `<div className="banner">`, with no role because it is static text. Its own bottom margin is 0
   here, as the column supplies the gap.
3. Loading text, load error, "nothing" text, or the group panels.

### Group

`<section className="panel settings-group">`, labelled by its `<h2>` (15px, 600, margin `0 0 4px`) through
`aria-labelledby`, then `<ul className="settings-list">` (no bullets, no padding). Rows are separated by
`1px solid var(--line)`, with no line after the last. Groups are always open: with no accordion, the browser's find
(Ctrl+F) reaches every setting.

### Row

`<li className="settings-row">`, padding `10px 0`, a grid of two equal columns (`minmax(0, 1fr)` each), column gap 16px:

```
┌ text ────────────────────────────────┬ side ─────────────────────────────────┐
│ Khóa API OpenAI.                     │ Giá trị (đã che): ••••f3Qa            │
│ OPENAI_API_KEY  [Đã lưu mã hóa]      │ [ password input       ] [Lưu] [Xóa]  │
├ message, both columns ───────────────┴───────────────────────────────────────┤
│ Đã lưu giá trị mới.                                                          │
└──────────────────────────────────────────────────────────────────────────────┘
```

- **Text**: `description` (14px, `--text`); under it a wrapping flex line with the `<code>` name (12px, `--muted`) and
  the source badge. The name is the first `<code>` of the row.
- **Side**: the current value if `is_set`, then the form or, in a read-only row, the hint. A row that is not set has no
  value line.
- **Value line**: a 12px `--muted` prefix, then the received value alone in its own element
  (`<span className="settings-value">`, monospace, 13px, `--text`). The prefix is `Giá trị (đã che):` for a secret and
  `Giá trị:` otherwise. An editable non-secret row shows both this line (what is in force) and the input (what will be
  saved), so an unsaved edit can be told from the current value.
- **Form**: a `<form>` laid out as a flex line, gap 8px: input (`flex: 1`, `min-width: 0`), `Lưu` (`type="submit"`),
  `Xóa` (`type="button"`, only for source `store`). They look like `.research-input` (13px, padding `6px 10px` for the
  input and `6px 14px` for buttons, radius 6px, `--line` border, `--panel` background, disabled opacity .5). The input's
  background is `--bg` so that it stands out on the panel. The `Xóa` text is `--down`.
- **Message**: one place under both columns, spanning the row.

There is no eye icon, "show" button or copy button for secrets.

### Source badge

New class `.source-badge`; `.alert-badge` and `.report-badge` cannot be reused because they force upper case, which
would turn `.env` into `.ENV`. 11px, padding `1px 6px`, radius 8px, `white-space: nowrap`, 1px solid border in the text
colour.

| source | text | colour | background |
|---|---|---|---|
| `store` | `Đã lưu mã hóa` | `--up` | none |
| `env` | `Biến môi trường` | `--warn` | `--warn-bg` |
| `dotenv` | `.env` | `--warn` | `--warn-bg` |
| `none` | `Chưa đặt` | `--muted` | none |

### New CSS

One block `/* Settings (t330) */` in `ui/src/styles.css`, class prefix `settings-` plus `.source-badge`. Reused as they
are: `.panel`, `.banner`, `.banner.bad`, `.muted`, `.office-title`. Every colour is a theme variable.

## 3. States and wording

### Page

| State | What is shown |
|---|---|
| Loading | `<p className="muted" role="status">Đang tải…</p>` |
| Load error | `.banner.bad` with `role="alert"`: `Không đọc được cài đặt: <message>`; below it, outside the alert, a button `Thử lại` |
| Retry | The error and the button go, `Đang tải…` is back |
| No settings (no groups, or all empty) | `<p className="muted">Không có cài đặt nào.</p>` |
| Very many (about 60 today) | The page scrolls; no paging, no inner scroll area |

Banner: `Giá trị lưu ở đây được mã hóa trên máy này. Khóa bí mật không bao giờ được gửi đầy đủ về trình duyệt, chỉ hiện dạng che.`

### Row at rest

| Row | Input | Placeholder | Buttons |
|---|---|---|---|
| Secret, not set | password, empty | `Nhập giá trị` | `Lưu` |
| Secret, stored | password, empty | `Nhập giá trị mới để thay` | `Lưu`, `Xóa` |
| Non-secret, not set | text, empty | `Nhập giá trị` | `Lưu` |
| Non-secret, stored | text, current value | `Nhập giá trị` | `Lưu`, `Xóa` |
| `.env` or environment | none | | none |

`Lưu` is disabled for a blank input and for an unchanged non-secret. `Xóa` does not depend on the input.

Read-only hints (12px, `--muted`), where the form would be:

- `dotenv`: `Chỉ đọc. Muốn sửa ở đây, hãy xóa dòng của cài đặt này khỏi file .env rồi khởi động lại tradingagents ui.`
- `env`: `Chỉ đọc. Muốn sửa ở đây, hãy xóa biến môi trường này rồi khởi động lại tradingagents ui.`

`tradingagents ui` is in `<code>`. `.env` is plain text here, so only the badge is an element reading exactly `.env`.
The hint does not repeat the setting's name.

### Row in action

| State | Row | Message |
|---|---|---|
| Saving | Input and buttons disabled; a secret's input already empty | status: `Đang lưu…` |
| Deleting | Input and buttons disabled | status: `Đang xóa…` |
| Saved | New badge and value; `Xóa` appears; a secret's input is empty, a non-secret's holds the returned value | status: `Đã lưu giá trị mới.` in `--up` |
| Deleted | Badge `Chưa đặt`, no value line, input empty, `Xóa` gone | status: `Đã xóa giá trị đã lưu.` in `--up` |
| Deleted, result is `env` or `dotenv` | Turns into the read-only row | the same text |
| Restart needed | As saved or deleted | in the same status element, a second line in `.banner`: `Khởi động lại tradingagents ui để thay đổi có hiệu lực.` |
| Refused (400, 403, 404, 409, 503) | Earlier badge and value, controls enabled; after a save, a secret's input is empty and a non-secret's keeps the typed text | `.banner.bad` with `role="alert"`: the server's `detail`, unchanged, no prefix |

Messages stay until the next save or delete in the same row. They do not time out, and typing does not remove them.
Declining the confirm leaves an earlier message in place.

Confirm text: `Xóa giá trị đã lưu của <NAME>? Không thể hoàn tác.`

Texts made by the client:

| Case | Text |
|---|---|
| 403 without a string `detail` | `Chỉ sửa được khi mở giao diện trên máy, 127.0.0.1` |
| Other error status without a string `detail` | `Máy chủ báo lỗi <status>.` |
| `fetch` rejects (save, delete) | `Không gửi được yêu cầu. Kiểm tra tradingagents ui còn chạy không.` |
| 200 whose body is not JSON | `Không đọc được trả lời của máy chủ. Tải lại trang để xem giá trị hiện tại.` |

The last two are fixed sentences: the browser's own exception text is English and may quote the response.

### Long content

Description, name, value, hint and messages wrap inside their column with `overflow-wrap: anywhere`; nothing is cut or
ellipsised. The badge never breaks inside, and moves to the next line when the name leaves no room.

## 4. Narrow windows

- Below 900px: the sidebar becomes the existing drawer. The page itself does not change.
- Below 600px (`max-width: 599.98px`): the row is one column in the order text, side, message. The input takes a full
  line; `Lưu` and `Xóa` go on the next line, left-aligned. No sideways page scroll at 320px.

## 5. Accessibility

- **Structure**: `h1` for the page, `h2` per group, each group a labelled region, rows are list items.
- **Keyboard**: Tab goes input → `Lưu` → `Xóa`, then the next row, in page order; read-only rows have no stop. Enter in
  the input saves. No new shortcuts.
- **Names**: input `aria-label` `Giá trị mới cho <NAME>` (secret) or `Giá trị của <NAME>` (non-secret); buttons
  `aria-label` `Lưu <NAME>` and `Xóa <NAME>`. The input's `aria-describedby` points at the row's description and, while
  there is one, the row's error.
- **Announcements**: each row has one `role="status"` element that is always mounted (empty at rest, taking no space),
  because a live region added together with its text is often not read. It must not be `display: none` when empty.
  Errors use a separate `role="alert"` element, mounted only when there is an error.
- **Focus**: disabling a focused control drops the focus to `<body>`. When the answer arrives, and only if the focus is
  still on `<body>`, put it back:
  - after a save (success or failure) or a successful delete: the row's input;
  - after a failed delete: the row's `Xóa`;
  - when the row became read-only: the row itself (`tabIndex={-1}` on the `<li>`).

  Pressing `Thử lại` moves the focus to the `h1`, since the button disappears.
- **Focus ring**: `outline: 2px solid var(--accent); outline-offset: 2px` on `:focus-visible` for inputs and buttons.
- **Contrast**: error text is `--text` on `--bad-bg`; `--down` on `--bad-bg` is only about 4.3:1 in the light theme.
  The placeholder is `--muted` with `opacity: 1`.
- **Motion**: none.

## 6. Checkpoints

- UX-1 The sidebar's last group is `HỆ THỐNG` with the single item `Cài đặt`, marked as current on `#/settings`.
- UX-2 The page starts with an `h1` `Cài đặt` and then the `.banner` with the exact text of section 3; both are there while loading, on a load error and with the list.
- UX-3 While the first GET is pending, the page shows `Đang tải…` in a `role="status"` element.
- UX-4 A failed first GET shows `Không đọc được cài đặt: …` in a `.banner.bad` with `role="alert"`, and a `Thử lại` button outside the alert. Pressing it brings back `Đang tải…` and moves the focus to the `h1`.
- UX-5 When no group has a setting, the page shows `Không có cài đặt nào.`
- UX-6 Each non-empty group is a `.panel` `section` labelled by its `h2`, always expanded, with its rows as list items.
- UX-7 Each row shows the description, then the name in `<code>` with one source badge beside it, using the four texts of the badge table in section 2; `.env` is not upper-cased.
- UX-8 A set row shows the received value alone in one element, after the prefix `Giá trị (đã che):` for a secret or `Giá trị:` for a non-secret; a row that is not set has no value line.
- UX-9 Inputs have the placeholders of section 3, and a stored secret's input is empty with `Nhập giá trị mới để thay`.
- UX-10 The page has no control that reveals or copies a secret.
- UX-11 `Lưu` is disabled for a blank input and for an unchanged non-secret; Enter then sends nothing.
- UX-12 `Xóa` is present only in rows with source `store`, and stays enabled when the input is blank.
- UX-13 A read-only row has no form and shows the hint of section 3 for its source; no text mentions `tradingagents settings migrate`.
- UX-14 While a request runs, only that row's input and buttons are disabled and its status reads `Đang lưu…` or `Đang xóa…`; while saving, a secret's input is already empty.
- UX-15 A successful save shows `Đã lưu giá trị mới.`, the new badge and the returned value in the same row, without reloading the list.
- UX-16 `Xóa` asks `Xóa giá trị đã lưu của <NAME>? Không thể hoàn tác.`; declining changes nothing, including an earlier message.
- UX-17 A successful delete shows `Đã xóa giá trị đã lưu.`, also when the row becomes read-only.
- UX-18 With `restart_required: true`, the row's status element also holds a `.banner` line `Khởi động lại tradingagents ui để thay đổi có hiệu lực.`; with `false` it does not.
- UX-19 A refused save or delete shows the server's `detail` unchanged, with no prefix, in a `.banner.bad` with `role="alert"` inside that row; the badge and value stay and the controls are enabled again.
- UX-20 The client-made error texts are those of the last table in section 3; a rejected `fetch` on save or delete never shows the browser's own exception text.
- UX-21 Row messages have no timeout, stay while the user types, and are removed only by the next save or delete in that row.
- UX-22 Every row has one `role="status"` element mounted from the start, empty at rest and not hidden with `display: none`.
- UX-23 Inputs are named `Giá trị mới cho <NAME>` (secret) or `Giá trị của <NAME>` (non-secret), buttons `Lưu <NAME>` and `Xóa <NAME>`; the input's `aria-describedby` names the description and, when present, the error.
- UX-24 When the answer arrives and the focus is on `<body>`, it goes to the input, to `Xóa` after a failed delete, or to the row when it became read-only; if the user has moved on, the focus is not touched.
- UX-25 Tab order in a row is input, `Lưu`, `Xóa`; inputs and buttons show a 2px `var(--accent)` outline on `:focus-visible`.
- UX-26 Error text uses `--text`, not `--down`, on `--bad-bg`; all new rules take their colours from theme variables only, so the page follows dark and light.
- UX-27 Description, name, value, hint and messages have `overflow-wrap: anywhere` (set or inherited), and none is truncated.
- UX-28 Below 600px a row is one column, with the input on a full line and the buttons under it; at 320px the page does not scroll sideways.
