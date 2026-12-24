# t354 — "Xếp hạng lại" in the page: run it, follow it, see its state

UI: yes

## Goal

The UI's server can already re-rank the basket (`POST /api/run/rank`, task t353), but the page has no button for it and
does not know the command's name or steps. This change lets the user start a re-ranking from `#/control`, knowing its
cost first, follow it on `#/run`, and see its state and history like the other commands.

## Scope

Included:

- `#/control`: the "Xếp hạng lại" command, its lock rules, the heading, the "Xếp hạng" row of the status table, the
  day's activity.
- `/api/tasks` (`views.tasks`): the task `rank`, and the activity of a ranking run from the page.
- `#/run` and the run strip: the command's name, its steps, its rerun question, what a failure means for the plan.
- `#/` (Hôm nay): behind "Xem lý do", the terminal command is replaced by a link to the commands of `#/control`.
- Tests, `HUONG_DAN.md`, `CHANGELOG.md`.

Left out:

- `tradingagents/rank.py`, the runner, its steps and the route: t353 did them.
- Options of the ranking (top, deep, date...), cancelling a run, placing orders, the CLI and the Telegram bot.
- The two other places of Hôm nay that show the terminal command, for a user with **no plan yet** ("Chưa có kế hoạch"
  and step 3 of "Chưa có dữ liệu"). They stay as they are; see the decisions.

### Decided with the person

- Hôm nay gets a link instead of the sentence and the command (option A). Running and confirming happen on `#/control`.
- "Xếp hạng lại" is the last command of the list: it is used rarely and costs the most.
- It can run during the trading session: there is no lock by time.
- When a run fails, the page says that the earlier plan is still the one in use.

### Decided here

- **The no-plan texts of Hôm nay stay.** The person was asked about, and chose, only the "Xem lý do" block, as a small
  change. The terminal command they show still works. Changing them too would be a natural follow-up.
- **"Kế hoạch cũ, nếu có"** in the failure line: the page does not know on `#/run` whether a plan existed before.
- **The debate report of a run whose CIO decision was unreadable is not listed in the activity.** The idea says a run
  from the page is not shown again as a saved report, and "Đã lưu bản xếp hạng" beside a failed run would read as a new
  plan. The report stays in `#/reports`, and the run's error names its folder.
- **The task `rank` comes right after `research`** in `/api/tasks`, so the commands stay together.
- **The page always asks for a TCBS sign-in**, as for the morning and evening reports, also when the server was started
  without an account. This is the existing `commandRow` rule.

## Acceptance criteria

Texts in quotes are the exact words on the page.

### Chạy lệnh (`#/control`)

- AC-1: "Chạy lệnh" lists five commands, in this order: Phân tích một mã, Báo cáo sáng, Báo cáo chiều, Thu thập dữ
  liệu, Xếp hạng lại. The last has the description "Lập lại kế hoạch của rổ." and a button "Chạy".
- AC-2: When nothing locks it, the line under the description is "Gọi model AI, tốn tiền, là lệnh tốn nhất, thường
  20–40 phút. Cần TCBS còn đăng nhập."
- AC-3: Pressing "Chạy" sends nothing and shows, in the page, the question "Chạy bây giờ? Xếp hạng lại gọi model AI nên
  tốn tiền. Đã chạy thì không hủy được. Kế hoạch hiện tại sẽ được thay khi chạy xong." with "Xác nhận chạy" and
  "Để sau". The questions of the other commands keep their words.
- AC-4: "Xác nhận chạy" sends exactly one `POST /api/run/rank`, also on a double click, and once accepted opens `#/run`.
- AC-5: "Để sau" sends nothing, closes the question and gives the focus back to the "Chạy" button of Xếp hạng lại.
- AC-6: A 400 or 409 answer shows the server's own words under this command; any other failure shows
  "Không chạy được: " and the cause. In both cases the page stays on `#/control`.

### Locks and heading (`tasksModel`)

- AC-7: The button is locked, with this line under it, in the first of these cases that holds:

  | Case | Line | Warning colour |
  |---|---|---|
  | the connection is lost | "Mất kết nối, chưa chạy được lệnh" | no |
  | TCBS not signed in, or expired | "Bị chặn, cần đăng nhập TCBS" | yes |
  | any command is running, `rank` included | "Chờ lệnh đang chạy xong. Mỗi lúc chỉ chạy một lệnh." | no |

- AC-8: `collect_allowed: false` (the session is open) does not lock Xếp hạng lại.
- AC-9: A question open when a lock appears is dropped, and does not come back when the lock goes.
- AC-10: While a ranking runs, the other four commands are locked with the "Chờ lệnh đang chạy xong…" line, unless an
  earlier rule already locks them with its own line.
- AC-11: When TCBS is not signed in or has expired, the line under the screen's title is "Quét giá, báo cáo sáng, báo
  cáo chiều và xếp hạng lại bị chặn tới khi đăng nhập."
- AC-12: While a ranking runs, and nothing more urgent takes the title, the title is "Đang chạy xếp hạng lại".

### Trạng thái tác vụ and `/api/tasks`

- AC-13: `tasks` of `GET /api/tasks` holds eight tasks, in this order: `scan`, `morning`, `evening`, `collect`,
  `research`, `rank`, `tcbs`, `docgraph`. `rank` has the fields `id`, `state`, `at` and `error`.
- AC-14: The `state` of `rank` is the first that holds: `off` without a runner; `running` while a ranking runs; `blocked`
  when TCBS is not signed in or has expired; else `ready`. It is never `waiting`, also in the session.
- AC-15: `at` is when the current ranking began, or when the last one ended; `null` when this server ran none.
- AC-16: `error` is the error text of the latest ranking of this server when it failed; `null` when it succeeded, when a
  new one is running, or when there was none. A failure of another command does not appear in `rank`.
- AC-17: The status table shows the row "Xếp hạng" among its eight rows, with:

  | State | Trạng thái | Ghi chú |
  |---|---|---|
  | `ready`, no error | "Sẵn sàng" | "Cần TCBS còn đăng nhập" |
  | `ready`, with an error | "Sẵn sàng" | "Lần chạy gần nhất lỗi: " and the error |
  | `running` | "Đang chạy" | "Từ " and the time it began |
  | `blocked` | "Bị chặn" | "Cần đăng nhập TCBS" |
  | `off` | "Tắt" | "—" |

- AC-18: The states, notes and order of the other seven tasks do not change.

### Hoạt động hôm nay

- AC-19: A ranking run from the page shows "Bắt đầu xếp hạng lại" at its start, then "Xếp hạng lại xong" or "Xếp hạng lại
  dừng vì lỗi" at its end, each with its time.
- AC-20: A ranking from the page that succeeded with a report is not shown a second time as "Đã lưu bản xếp hạng".
- AC-21: The same holds for a ranking from the page that failed because the CIO's decision could not be read, although
  its debate report is on disk. That report is still listed by `GET /api/reports`.
- AC-22: A ranking report of today written elsewhere (terminal, Telegram) still shows as "Đã lưu bản xếp hạng", also when
  it was written while a ranking from the page was running.

### Màn chạy (`#/run`) and the run strip

- AC-23: The title of `#/run`, and the strip on the other screens, say "Đang xếp hạng lại", "Xếp hạng lại đã xong" or
  "Xếp hạng lại đã dừng vì lỗi". While running, the strip adds the step, for example "Đang xếp hạng lại, bước 5/9: Viết
  thẻ từng mã", and leads to `#/run`.
- AC-24: "Các bước" lists the nine steps in the server's order with these names, never a raw id, and marks those that
  call a model with "(gọi model AI)":

  | id | Name |
  |---|---|
  | `settle` | Đọc tài khoản và tổng kết xếp hạng cũ |
  | `screen` | Lọc cổ phiếu trong rổ |
  | `context` | Phân tích vĩ mô và ngành |
  | `stance` | Quan điểm thị trường |
  | `cards` | Viết thẻ từng mã |
  | `recall` | Đọc lại phân tích cũ |
  | `debate` | Hội đồng tranh luận |
  | `cio` | Quyết định của CIO |
  | `report` | Viết báo cáo |

  The names of the steps of the morning and evening reports do not change.
- AC-25: A finished ranking with a `report` shows "Đọc báo cáo", which opens `#/reports?report=<that name>`. One that is
  done with `report` null shows no such button.
- AC-26: A failed ranking shows the server's error text, the failed step as "Lỗi lúc …", and the line "Không có kế hoạch
  mới. Kế hoạch cũ, nếu có, vẫn đang được dùng." No other command, and no running or finished ranking, shows this line.
- AC-27: After a failed ranking, "Chạy lại từ đầu" asks "Chạy bây giờ? Xếp hạng lại gọi model AI nên tốn tiền. Chạy lại là
  gọi lại từ đầu. Đã chạy thì không hủy được. Kế hoạch hiện tại sẽ được thay khi chạy xong." The word "Báo cáo" is not in
  it. "Xác nhận chạy" sends exactly one `POST /api/run/rank`; "Để sau" sends nothing and gives the focus back to the
  button. The questions of the other commands keep their words.
- AC-28: "Chạy lại từ đầu" of a ranking is locked, with the lines of AC-7, in the cases of AC-7.
- AC-29: A command the page does not know still shows no strip and does not break the page.

### Màn Hôm nay (`#/`)

- AC-30: When there are re-rank signals, "Xem lý do" opens the reasons followed by a link "Mở Chạy lệnh để xếp hạng lại"
  to `#/control?section=run`. The sentence "Xếp hạng lại chạy trong terminal:", the terminal command and its copy button
  are no longer there. This holds in both places: the plan block (before and in the session) and "Tổng kết" (after it).
- AC-31: The link starts nothing: it opens `#/control` with "Chạy lệnh" scrolled to and marked. Running still needs
  "Chạy" and "Xác nhận chạy".
- AC-32: Without signals the screen does not change. The no-plan block and the first steps still show the terminal
  command.

### Phone and keyboard

- AC-33: The new command, its question, the new table row, the nine steps and the link follow the layout of their
  neighbours; at 360 px wide none of them makes the page scroll sideways or is cut off.
- AC-34: With the keyboard alone one can reach "Chạy" of Xếp hạng lại, open the question (the focus goes to "Để sau"),
  and confirm or dismiss it; and open the link of AC-30.

### Documents

- AC-35: In `HUONG_DAN.md`: "Màn Tác vụ và hệ thống" lists Xếp hạng lại, its cost and usual time, says which commands ask
  for confirmation (all except Thu thập dữ liệu), and says 8 tasks; "Màn chạy" lists the nine steps and says that
  a failure leaves the earlier plan in use; "Màn Hôm nay" says that the re-rank signals lead to Chạy lệnh.
- AC-36: `HUONG_DAN.md` (section 3b) and `CHANGELOG.md` no longer say that the page has no button for the ranking. The
  terminal command stays documented in section 3b.

## Notes for the team

- Read `CLAUDE.md` first. Python with FastAPI in `tradingagents/ui/`; React with TypeScript in `ui/src`. Tests:
  `.venv/bin/python -m pytest -q`; in `ui`, `npx vitest run` and `npm run build` (it also type-checks). Lint:
  `uvx ruff check tradingagents cli tests`. Run `.venv/bin/python scripts/codegraph.py` after changing code.
- **No test may start a real ranking.** Replace `tradingagents.rank.run`, as `tests/test_ui_rank_command.py` and
  `tests/test_ui_rank_result.py` do; UI tests fake `fetch`.
- Where things are:
  - `ui/src/tasksModel.ts`: `CommandId`, `COMMANDS`, `NOTES`, `commandRow`, `heading`, `taskRow`, `activityText`.
  - `ui/src/TasksScreen.tsx`: the command list, `NAMES`, the question. `ui/src/api.ts`: `TaskId`.
  - `ui/src/statusText.ts`: `STEP_NAMES`, `RUNS`. `ui/src/runModel.ts`: `runHeading`, `errorName`.
  - `ui/src/RunScreen.tsx`: `Rerun`. `ui/src/TodaySide.tsx`: `RerankSignals`, also used by `AfterSession.tsx`.
  - `tradingagents/ui/views.py`: `tasks`, `_activity`.
- The question is worded in both `TasksScreen` and `RunScreen`, each treating everything but `research` as "Báo cáo". The
  words for the ranking should come from one place, so that the two cannot drift apart.
- `RANK_COMMAND` is still used by the no-plan block and `TodayScreen`: do not remove it.
- `_activity` hides a report only when a run of the history names it in `report`. In the case of AC-21 `report` is null
  (t353, AC-18 to AC-21, which must keep holding) and the folder's name is only in the error text. Hiding every ranking
  report written during the run would break AC-22.
- `rank.run` saves the plan last, after the report, and only with a readable decision: that is why AC-26 is true for every
  failure.
- These existing tests state the old behaviour and must change: `ui/src/statusText.test.ts` (`rank` as the unknown
  command), `ui/src/tasksModel.test.ts` (the blocked line), `ui/src/TasksScreen.test.tsx` (8 table rows with the header, 4
  locked commands), `ui/src/TodayScreen.test.tsx` (the terminal command among the signals),
  `tests/test_ui_views.py` (`test_tasks_ready` and the slice of five in the test of tasks that are off) and
  `tests/test_ui_rank_result.py` (seven tasks).
- Code, identifiers and docstrings are in English; every text the user reads is in Vietnamese.
