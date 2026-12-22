# t330: Settings page (Cài đặt), report

The page is built, and the UI build, UI tests and Python tests pass. Nobody has yet tried it in a real browser against
a running `tradingagents ui`: the UI tests run in jsdom with a mocked `fetch`.

## What was built

A screen at `#/settings` for seeing, saving and deleting settings, on top of the routes added by t328. No server code
changed.

| Criteria | Change | Where |
|---|---|---|
| AC-1 to AC-5 | `getSettings`, `putSetting`, `deleteSetting`. PUT and DELETE send `X-TradingAgents-Settings: 1`. The server's error text is passed on; otherwise the client uses a fixed Vietnamese sentence. | `ui/src/api.ts` |
| AC-6 to AC-8 | Sidebar group `HỆ THỐNG` with "Cài đặt", the route, and the page-search entry. | `ui/src/nav.ts`, `ui/src/App.tsx` |
| AC-9 to AC-13 | Settings listed by group with description, name, source badge and value; loading, error with "Thử lại", empty text; protection banner. | `ui/src/Settings.tsx` |
| AC-14 to AC-16 | Rows from the environment or `.env` are read only and say how to make them editable. | `ui/src/Settings.tsx` |
| AC-17 to AC-23, AC-30 | Secret inputs start empty and are cleared as soon as a save is sent. Saving updates only that row. | `ui/src/Settings.tsx` |
| AC-24 to AC-26 | "Xóa" on stored rows only, after a confirm. | `ui/src/Settings.tsx` |
| AC-27 to AC-29, AC-31 | Restart note and errors shown in the row concerned. | `ui/src/Settings.tsx` |
| AC-32 to AC-35 | Names for each input and button, theme colours only, wrapping, a one-column row below 600px, focus outline. | `ui/src/Settings.tsx`, `ui/src/styles.css` |
| AC-36 to AC-38 | Tests and build (below). | `ui/src/*.test.*` |
| AC-39 | The page is described in the user guide. | `HUONG_DAN.md` |

**One difference from the idea:** the page does not suggest `tradingagents settings migrate`. The requirements left it
out because the command does not exist in this repository.

## Tests

New tests are in `ui/src/Settings.test.tsx` and `ui/src/settingsRoute.test.ts`. `api.test.tsx`, `App.test.tsx`,
`Shell.test.tsx` and `PageSearch.test.tsx` were extended.

| Command | Result |
|---|---|
| `cd ui && npm run build` (run for this report) | succeeded, with Vite's warning that the JS chunk is over 500 kB |
| `cd ui && npx vitest run` (run for this report, as `npm run test`) | 28 files, 419 tests passed |
| `.venv/bin/python -m pytest -q` (latest output given to this run) | 2394 passed, 2 skipped, 1 deselected |

The two skips are a missing `langchain_aws` package and `flock` not being installed. The vitest run also prints jsdom
"getContext() not implemented" messages; no test fails because of them.

## Open risks

**Not verified. Please check by hand.** Build the UI, then run `tradingagents ui` with `TRADINGAGENTS_SETTINGS_DIR`
set to a scratch directory, so your real store is not touched.

- **Real server:** save and delete one secret and one non-secret. I compared the client's types with the response
  shapes in `tradingagents/ui/app.py`, but no test joins the two.
- **Refused writes:** open the page through the public domain and confirm the 403 text appears in the row.
- **Appearance:** dark and light themes, a 320px-wide window, keyboard focus. The style tests only read `styles.css`.
- **Password managers:** browsers may ignore `autocomplete="off"` on password fields and offer to save or fill a key.

**Limits of the page**

- The restart note lives only in the row. It is gone after a reload, after leaving the page, or after the next save or
  delete in that row.
- This run was given no record of a QC review, so this report does not claim one.

**Housekeeping**

- Three temporary design files are committed and can be deleted before merging: `check_tmp.py`, `gen_tmp.py` and
  `light_tmp.html` in `docs/office/t330/design/`.
- This work is based on `office/t328/main`. The page needs t328's routes, so t328 has to be merged first or together
  with it.

## Where it is

On the integration branch `office/t330/main`. Nothing was merged into the base branch (`office/t328/main`) and nothing
was pushed.
