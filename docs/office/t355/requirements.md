# t355: Hôm nay leads to "Xếp hạng lại" in the page, not to a terminal command

UI: yes

## Goal

The page can run a ranking itself: the command "Xếp hạng lại" is in "Chạy lệnh" of `#/control` (task t354). Hôm nay
(`#/`) must stop sending a user who has no plan yet to the terminal, and link to that place instead. Afterwards no
part of Hôm nay shows the ranking's terminal command.

## Scope

### What is already done

The idea names three places. The first, `RerankSignals` (used by the plan block and by Tổng kết after the session),
was changed by t354: "Xem lý do" already opens the reasons and the link "Mở Chạy lệnh để xếp hạng lại", with no
terminal sentence and no command. It needs no change here, only to keep working (AC-7).

### Included

- The block "Chưa có kế hoạch" (`PlanBlock` in `ui/src/TodaySide.tsx`).
- Step 3, "Xếp hạng rổ VN30", of the first steps (`FirstSteps` in `ui/src/TodayScreen.tsx`).
- Removing `RANK_COMMAND`, and the imports and style left unused by that.
- The tests, the sentences on Hôm nay in `HUONG_DAN.md` (section 3m), and `CHANGELOG.md`.

### Left out

- `RerankSignals`: its words, link and list of reasons.
- `#/control` and `#/run`: the command, its cost, confirmation and lock rules.
- `CopyCommand`: it stays, as `ui/src/TasksScreen.tsx` uses it for `tradingagents login tcbs`.
- Steps 1 and 2 of the first steps, and when the first steps or the block "Chưa có kế hoạch" are shown.
- The server, the CLI, the Telegram bot, and the CLI guide to `tradingagents rank` in `HUONG_DAN.md`.

### Decisions

- **Link name: "Mở Chạy lệnh để xếp hạng"**, in both places. The idea's "Mở Tác vụ để xếp hạng" is only an example.
  This name matches the existing "Mở Chạy lệnh để xếp hạng lại" and names the section the link opens; "lại" is left
  out because there is no ranking yet.
- **The link is always shown** in these two places, also when the command cannot run now (not signed in, another
  command running). `#/control` says why its button is locked.

## Acceptance criteria

### Chưa có kế hoạch

- AC-1: When the overview has no plan (`plan: null`) but other data, so that the first steps are not shown, the block
  headed "Chưa có kế hoạch" has a link named exactly "Mở Chạy lệnh để xếp hạng" with `href` `#/control?section=run`.
- AC-2: That block still says what a ranking gives: "Xếp hạng rổ VN30 để có vùng mua, cắt lỗ và tỷ trọng." It contains
  neither "terminal" nor "tradingagents rank", and no "Chép" button.
- AC-3: AC-1 and AC-2 hold in every phase: `before`, `open`, `after` and `none`.

### First steps

- AC-4: When there is no data at all (heading "Chưa có dữ liệu"), there are still three steps in the same order, and
  step 3, "Xếp hạng rổ VN30", has a link named exactly "Mở Chạy lệnh để xếp hạng" with `href` `#/control?section=run`.
- AC-5: Step 3 still says "Để có kế hoạch, vùng mua và cắt lỗ." The first steps contain neither "terminal" nor
  "tradingagents rank", and no "Chép" button.
- AC-6: Steps 1 and 2 are unchanged: "Đăng nhập" links to `#/control?section=login` and is the only primary button;
  "Mở Tác vụ" links to `#/control?section=run`.

### Re-rank signals (unchanged)

- AC-7: With signals, in the plan block (`before`, `open`) and in Tổng kết (`after`), "Xem lý do" still opens every
  reason, in the order sent, followed by "Mở Chạy lệnh để xếp hạng lại" to `#/control?section=run`. The existing tests
  of this pass without being changed in meaning.
- AC-8: With a plan, the link "Mở Chạy lệnh để xếp hạng" of AC-1 is not shown, with or without signals.

### The links only navigate

- AC-9: Focusing or pressing either new link sends no `POST` request and shows no confirmation on Hôm nay. Starting a
  ranking still needs "Xếp hạng lại" and its confirmation on `#/control`.
- AC-10: Both new links are real links (`<a>`), reachable with the keyboard, and look like the other non-primary link
  buttons of Hôm nay (class `btn`, without `primary`).
- AC-11: At a width of 360 px neither place makes the page scroll sideways or cuts the link's text.

### Clean-up

- AC-12: `RANK_COMMAND` does not appear anywhere in `ui/src`. `TodaySide.tsx` and `TodayScreen.tsx` no longer import
  `CopyCommand`, and the style `.steps .command`, which nothing uses any more, is gone from `ui/src/styles.css`.
- AC-13: `CopyCommand` and its `.command` styles stay. Its copying tests still pass, and the sign-in of `#/control`
  without an API key still shows `tradingagents login tcbs` with "Chép".
- AC-14: `npm run build` (which checks types) and `npx vitest run`, both in `ui/`, pass.

### Tests and documents

- AC-15: The two tests of `ui/src/TodayScreen.test.tsx` that expect the command ("no plan: the command to copy" and
  "no data yet: three steps") are changed to check AC-1 to AC-6 and AC-9, and no longer expect the command.
- AC-16: In "Màn Hôm nay" of `HUONG_DAN.md`, the item "Kế hoạch" no longer says "Chưa có kế hoạch thì hiện lệnh để
  chép"; it says that without a plan there is the link "Mở Chạy lệnh để xếp hạng" to Chạy lệnh of the tasks and system
  screen, and that pressing it runs nothing. The row "Chưa có tài khoản, kế hoạch lẫn lần quét" says that the ranking
  step links there too.
- AC-17: The rest of `HUONG_DAN.md` is unchanged, including every `tradingagents rank` command in the daily table and
  in section 3b. `.venv/bin/python -m pytest -q tests/test_ui_docs.py` passes.
- AC-18: The "[Unreleased]" entry of `CHANGELOG.md` on running a re-ranking from the web UI also says that the home
  screen without a plan, and its first steps, link to the command instead of showing the terminal command.

## Notes for the team

- **Stack:** React 19 and TypeScript in `ui/`, tests with vitest and Testing Library beside the source. Run
  `npm ci` in `ui/` first if `node_modules` is missing. The Python suite does not run the interface's tests.
- **Language:** interface words and `HUONG_DAN.md` are in Vietnamese; code, comments, test names and `CHANGELOG.md`
  are in English.
- **Reuse:** `RerankSignals` in `TodaySide.tsx` already has the link's form
  (`<a className="btn" href="#/control?section=run">`). In `TodayScreen.test.tsx` the helpers `noCommand` and
  `onlyNavigates` check nearly the same things, but `onlyNavigates` is tied to the name "… xếp hạng lại" and to the
  list of reasons before the link.
- **Names in tests:** "Mở Chạy lệnh để xếp hạng" is the start of "Mở Chạy lệnh để xếp hạng lại". Use the exact string,
  not a regular expression, so that one is not taken for the other (AC-8).
- **Deep link:** `#/control?section=run` is an existing address; no new one is needed.
- **Code graph:** `CLAUDE.md` asks for `.venv/bin/python scripts/codegraph.py` after a code change; commit its output
  only if it changes.
- **Earlier decision replaced:** t354 left these two places alone on purpose. This task replaces that decision; do not
  edit the documents of t354.
