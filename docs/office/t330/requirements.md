# t330 — Settings page (Cài đặt) in the web UI

UI: yes

## Goal

t328 added guarded routes that list, store and remove the settings that used to live only in `.env`. This change
adds the screen that uses them: a "Cài đặt" page at `#/settings` where the user sees every setting, where it comes
from, and can store or remove a value. A stored secret is write-only from the browser's side: the page can replace
or delete it but never shows it.

## Scope

Included:

- `getSettings`, `putSetting`, `deleteSetting` and their types in `ui/src/api.ts`.
- The route `#/settings`, the sidebar group `HỆ THỐNG` with the item "Cài đặt", and its page-search entry.
- The screen `ui/src/Settings.tsx` and its styles in `ui/src/styles.css`.
- `ui/src/Settings.test.tsx`, and the existing tests whose expectations change with the new nav item.
- `HUONG_DAN.md` (CLAUDE.md asks for it with every feature).

Left out:

- Any change to the server: `tradingagents/ui/app.py`, `tradingagents/settings_store.py` and the CLI stay as they are.
- A `tradingagents settings migrate` command, and any mention of it on the page. The idea asked for the hint, but the
  command does not exist in this repository (t328 removed it from the guide for that reason), so the page must not
  send the user to it (see AC-16).
- Restarting the server from the page.
- A "show" button or any other way to reveal a secret.
- Client-side copies of the server's validators. The page only blocks a blank value; the server judges the rest.
- Editing several settings with one Save, searching or filtering settings, automatic refresh of the list.

## Definitions used below

- **API setting**: an object of `GET /api/settings`, `{name, description, secret, source, is_set, value}`. The
  response is `{"groups": [{"group": <label>, "settings": [...]}]}`. For a secret, `value` is already masked
  (`••••abcd`, or `••••` for a short one); when not set it is `""`.
- **write result**: the 200 body of PUT and DELETE, `{name, source, is_set, value, restart_required}`. It has no
  `description` and no `secret`.
- **source**: `env`, `dotenv`, `store` or `none`.
- **read-only row**: a row whose source is `env` or `dotenv`. **Editable row**: source `store` or `none`.
- **row message**: the text shown inside the row that the action concerned.

## Acceptance criteria

### API client (`ui/src/api.ts`)

- AC-1: `getSettings()` sends `GET /api/settings` and resolves to the response body.
- AC-2: `putSetting(name, value)` sends `PUT /api/settings/<name>` with the headers `X-TradingAgents-Settings: 1` and
  `Content-Type: application/json`, and the body `{"value": <value>}`. It resolves to the write result. The value
  appears only in the body, never in the URL.
- AC-3: `deleteSetting(name)` sends `DELETE /api/settings/<name>` with the header `X-TradingAgents-Settings: 1` and
  no body. It resolves to the write result.
- AC-4: When PUT or DELETE answers with an error status and a JSON body whose `detail` is a string, the promise
  rejects with an `Error` whose message is exactly that `detail`.
- AC-5: When the error body has no string `detail` or is not JSON, the promise still rejects with an `Error`: for
  status 403 (for example Cloudflare Access's `{"error": "cloudflare access required"}`) the message is
  `Chỉ sửa được khi mở giao diện trên máy, 127.0.0.1`; for any other status the message contains the status code.
  It never contains the submitted value.

### Route and navigation

- AC-6: `NAV` has a third, last group with label `HỆ THỐNG`, title `Hệ thống` and one item,
  `{ href: "#/settings", label: "Cài đặt" }`. The sidebar shows it after `GIAO DỊCH`, six links in all.
- AC-7: The hash `#/settings`, also with a query (`#/settings?x=1`), shows the Settings screen, and "Cài đặt" is the
  only sidebar link with `aria-current="page"`. Unknown hashes still show the office.
- AC-8: `suggest("cai")` returns the labels `["Cài đặt", "Chart CAI"]`; the first has the hint `Hệ thống` and the href
  `#/settings`.

### The list

- AC-9: While the first GET is pending the page shows a loading text. Afterwards it shows one panel per group, in the
  order of the response, each with the group's name as a heading and its settings in response order. A group with no
  settings is not shown.
- AC-10: Each row shows the setting's `description`, its `name` in a monospace `<code>` element, and one source badge:
  `env` → `Biến môi trường`, `dotenv` → `.env`, `store` → `Đã lưu mã hóa`, `none` → `Chưa đặt`.
- AC-11: A row that is set shows `value` exactly as received: masked for a secret, in full for a non-secret. A row that
  is not set shows no value.
- AC-12: If the first GET fails (network error or error status), the page shows an error in an element with
  `role="alert"` and a "Thử lại" button. Pressing the button sends GET again, and on success the list replaces the
  error.
- AC-13: A banner at the top, visible in every state of the page, says in one or two sentences that values saved here
  are encrypted on this machine and that a secret's full value is never sent to the browser. Text: `Giá trị lưu ở đây
  được mã hóa trên máy này. Khóa bí mật không bao giờ được gửi đầy đủ về trình duyệt, chỉ hiện dạng che.`

### Read-only rows

- AC-14: A read-only row has no input, no "Lưu" button and no "Xóa" button.
- AC-15: A `dotenv` row shows a hint to remove the line from `.env` and restart `tradingagents ui` in order to edit it
  here. An `env` row shows a hint to remove the environment variable and restart `tradingagents ui`.
- AC-16: No text on the page mentions `tradingagents settings migrate`.

### Editing and saving

- AC-17: An editable secret row has an `<input type="password" autocomplete="off">` that is empty at first, also when a
  value is stored. The page has no control that reveals a secret or changes the input's type.
- AC-18: An editable non-secret row has an `<input type="text" autocomplete="off">` that starts with the current value,
  empty when not set.
- AC-19: "Lưu" is disabled while the input is blank or only spaces, and, for a non-secret, while the input equals the
  current value. Pressing Enter in the input does the same as "Lưu", and sends nothing while "Lưu" is disabled.
- AC-20: Saving sends exactly one PUT with the row's name and the typed value. Until it is answered, the row's input
  and buttons are disabled; other rows stay usable.
- AC-21: A secret's input is emptied as soon as the PUT is sent, before the answer arrives, and stays empty whether the
  save succeeds or fails.
- AC-22: After a secret's save, the submitted value is nowhere in the page: not in `document.documentElement.outerHTML`,
  not in any input's `value`. The page never writes a setting's value to `localStorage`, `sessionStorage`, the URL or
  the console.
- AC-23: On a successful save the row shows the `value` and `source` of the write result (badge `Đã lưu mã hóa`, the
  new mask) without reloading the page, and a row message in a `role="status"` element says that it was saved. A
  non-secret's input then holds the new value.

### Deleting

- AC-24: "Xóa" is shown only on rows with source `store`.
- AC-25: Pressing "Xóa" calls `window.confirm` with a text that contains the setting's name. When the user declines, no
  request is sent and the row does not change.
- AC-26: When the user accepts, one DELETE is sent, and on success the row takes `source`, `is_set` and `value` from
  the write result: with `none`, the badge is `Chưa đặt`, no value is shown, the input is empty and "Xóa" is gone. If
  the result says `env` or `dotenv`, the row becomes read-only.

### Messages

- AC-27: When a write result has `restart_required: true` (after save or delete), the row shows a note that
  `tradingagents ui` must be restarted for the change to take effect. With `false` there is no such note.
- AC-28: When PUT or DELETE fails with 400, 403, 404, 409 or 503, the error's message (AC-4, AC-5) is shown in the same
  row in an element with `role="alert"`. The row keeps its earlier badge and value, its controls are enabled again, and
  the rest of the page stays usable. The server's text is shown as it is, as text and not as HTML.
- AC-29: When the request itself fails (`fetch` rejects), the row shows an error in the same place, and it does not
  contain the submitted value.
- AC-30: After a failed save, a non-secret's input keeps what the user typed, so it can be corrected.
- AC-31: Starting a new save or delete in a row removes that row's earlier message, error and restart note. Messages in
  other rows stay.

### Accessibility and styles

- AC-32: Every input has an accessible name that contains the setting's name, and so do the "Lưu" and "Xóa" buttons
  (for example `aria-label="Lưu OPENAI_API_KEY"`), so that rows can be told apart.
- AC-33: The groups use the existing `.panel` class and the banner uses `.banner`. New rules in `ui/src/styles.css` take
  their colours only from the theme variables (`var(--…)`), with no literal colour, so they follow dark, light and
  system themes. The four badges are told apart by their text, not by colour alone.
- AC-34: Long names, values and messages wrap inside their row: the rules for them set `overflow-wrap: anywhere`. Below
  600px a row's parts stack or wrap, and the page does not scroll sideways.
- AC-35: The page's inputs and buttons have a visible `:focus-visible` outline in `var(--accent)`, like the other
  screens.

### Tests, build and documentation

- AC-36: `ui/src/Settings.test.tsx` uses a mocked `fetch` and covers at least: groups and masks (AC-9, AC-11), badges
  (AC-10), the header on PUT and DELETE (AC-2, AC-3), the submitted value absent after a successful and a failed save
  (AC-21, AC-22), read-only rows for `env` and `dotenv` (AC-14, AC-15), confirm accepted and declined (AC-25, AC-26),
  the restart note (AC-27), and the 400, 403 and 409 messages (AC-28).
- AC-37: `Shell.test.tsx` (link count 5 → 6) and `App.test.tsx` (sidebar text, list of hrefs, a `#/settings` case) are
  updated for the new item, and `PageSearch.test.tsx` covers AC-8. No existing test is removed or weakened.
- AC-38: `cd ui && npm run build && npx vitest run` succeeds.
- AC-39: `HUONG_DAN.md` names the group `HỆ THỐNG` with "Cài đặt" (`#/settings`) in the "Khung trang" sidebar item, and
  describes the page in section 3m: the four sources, read-only rows, writes only from 127.0.0.1, and the restart
  note. Section 3n no longer says that the web UI will edit the settings later.

## Notes for the team

- React 19, TypeScript, Vite, Vitest with jsdom and Testing Library; add no new dependency. This worktree may have no
  `ui/node_modules`: run `npm install` in `ui/` first. `ui/dist/` is git-ignored; do not commit it.
- `ROUTES` in `ui/src/App.tsx` and the page search are both derived from `NAV` in `ui/src/nav.ts`, so the new item
  registers itself there. Only the render switch in `App.tsx` needs a new branch; without it `#/settings` would show
  the office.
- `App.test.tsx` and `Shell.test.tsx` mock each screen with `vi.mock`; add a mock for `./Settings` in the same way.
- `postLogin` in `ui/src/api.ts` already reads `detail` from an error body, but it breaks on a body that is not JSON.
  AC-5 needs that case handled.
- The server has three different 403 messages (not loopback, missing header, foreign Origin). Show `detail`; do not
  replace it with the fixed sentence of AC-5, which is only the fallback. The page cannot know in advance whether
  writes are allowed (`TRADINGAGENTS_UI_SETTINGS_REMOTE_WRITES` can allow them on a public host), so do not disable the
  inputs by hostname.
- The write result lacks `description` and `secret`: merge it into the existing row, do not replace the row.
- React mirrors a controlled input's value into the `value` attribute, so a typed secret is in the HTML until the state
  is cleared. That is why AC-21 clears it on sending. Keep the value in a local variable for the request only.
- If a row uses a `<form>`, call `preventDefault` on submit and give the input no `name`, so that a secret can never end
  up in the URL.
- The server's messages do not repeat a submitted secret (t328 AC-21), so showing them is safe.
- `ui/vite.config.ts` proxies `/api` to 127.0.0.1:8700 without changing `Origin`, so writes from `npm run dev` can get
  the foreign-Origin 403. That is expected; check writes against `tradingagents ui` with a built UI, and with
  `TRADINGAGENTS_SETTINGS_DIR` set to a scratch directory so the user's own store is not touched.
- Follow the existing conventions: UI text in Vietnamese; code, comments, test names and commit messages in English;
  `type="button"` on buttons that do not submit. Tests that check the stylesheet read `styles.css` from disk
  (see `officeStyles.test.ts`). `docs/codegraph/` needs regenerating only if `.venv/bin/python scripts/codegraph.py
  --check` says it is stale.
