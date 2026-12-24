# t353 — The UI server can run the re-ranking (`rank`)

UI: no

## Goal

Re-ranking the basket today needs a terminal (`tradingagents rank VN30 --portfolio tcbs`). This change lets the web
UI's server run it too: `POST /api/run/rank` starts `tradingagents.rank.run` in the background, with its progress, log,
report and failures reported like the other commands. The screens that use it come later, in the task `rank-control`.

## Scope

Included:

- `rank` in `COMMANDS` and in `CommandRunner` (`tradingagents/ui/runner.py`).
- The steps of `rank` in `_STEPS` and what `StepProgress` needs for them (`tradingagents/ui/progress.py`).
- One new `progress` message in `tradingagents.rank.run`, sent just before the report is written.
- Tests of the runner, the progress and the route; existing tests that use `rank` as an unknown command.
- A short mention in `HUONG_DAN.md` and `CHANGELOG.md`.

Left out:

- `/api/tasks` (no new entry in its `tasks` list) and everything under `ui/`: task `rank-control`.
- The ranking algorithm, prompts, report content and saved JSON; the CLI's options and output; the Telegram bot.
- Request options (top, shortlist, deep, date...), cancelling a run, and any trading order.

Decisions taken where the idea left room:

- **The account is read during the first step.** There is no separate account step, as in the morning report. The first
  step's label names both jobs, so that a failed account read is not shown as something else.
- **An unreadable CIO decision leaves `report` null**, as every failed command does. The debate report is still on disk,
  so the error message gives its folder name. (With `report` set, `views._activity` would hide that report.)
- **In that case the failed step is `cio`, not `report`**, because the report was written.
- **A ranking saved without a report folder is a success with `report` null**: the plan was saved and is in use.

## Acceptance criteria

### Starting

- AC-1: With an idle runner, `POST /api/run/rank` answers 200 with `{"status": "started", "command": "rank"}` without
  waiting for the ranking to end; `GET /api/run` then shows `command` `rank` and `status` `running`.
- AC-2: `tradingagents.rank.run` is called exactly once, with the basket and the config the UI server was created with
  and a `progress` callback. Its effective options are the CLI's defaults: top 10, shortlist (`size`) 15, deep 0,
  context on, stance on, sector cap 35%, as of today.
- AC-3: While any command runs, `POST /api/run/rank` answers 409 with the existing `BUSY` text and `rank.run` is not
  called. While `rank` runs, starting any other command (`morning`, `evening`, `research`, or `collect` when its time
  gate allows it) or a second `rank` also answers 409.
- AC-4: `POST /api/run/rank` with a foreign `Origin` or `Sec-Fetch-Site: cross-site` answers 403 and starts nothing.
  Without a runner it answers 503.
- AC-5: A command that is really unknown (for example `nope`) still answers 400 on the route and raises `ValueError`
  in `CommandRunner.start`.

### Account

- AC-6: With `CommandRunner(portfolio="tcbs")` and a readable account, the book `tcbs.portfolio()` returns is the `book`
  passed to `rank.run`.
- AC-7: With `portfolio="tcbs"`, when `tcbs.portfolio()` raises, `rank.run` is never called. The run ends with `status`
  `error`, and `error` says in Vietnamese that the TCBS account could not be read, that the ranking was not run, and
  the cause (the exception's text). The log does not hold the "chạy tiếp không có tài khoản" warning.
- AC-8: In the case of AC-7 the first step is `error` and every other step is `not_run`.
- AC-9: With `CommandRunner()` (no portfolio), `tcbs.portfolio` is not called and `rank.run` gets `book=None`.
- AC-10: `morning`, `evening` and `research` still go on without the account when it cannot be read.

### Progress

- AC-11: The progress view of `rank` has `kind` `steps` and exactly these steps, in this order. The ids are stable; the
  labels appear in the log notes.

  | id | Label | `ai` | Starts on the message |
  |---|---|---|---|
  | `settle` | Đọc tài khoản và tổng kết xếp hạng cũ | true | (the start of the run) `Settling earlier rankings` |
  | `screen` | Lọc cổ phiếu trong rổ | false | `Screening <basket>` |
  | `context` | Phân tích vĩ mô và ngành | true | `Macro and sector analysts` |
  | `stance` | Quan điểm thị trường | true | `Market strategist` |
  | `cards` | Viết thẻ từng mã | true | `Card <symbol>`, also `Card <symbol> (held)` |
  | `recall` | Đọc lại phân tích cũ | false | `Recalling earlier analyses` |
  | `debate` | Hội đồng tranh luận | true | `Committee debate` |
  | `cio` | Quyết định của CIO | true | `CIO decision` |
  | `report` | Viết báo cáo | false | the new message of AC-13 |

  `settle` is `true` because it asks the model for a lesson whenever an earlier ranking is due.
- AC-12: As soon as the run starts, `settle` is `running` and the others are `waiting`, and the log holds a note
  `Bắt đầu xếp hạng lại`. After the messages of a whole run in the order `rank.run` sends them and a normal end, all
  nine steps are `done`.
- AC-13: `rank.run` sends one new message, `Writing the report`, after `CIO decision` and before the report is written,
  also when the CIO's decision is unreadable. Its other messages, their order and its results do not change; without
  a `progress` callback it works as before.
- AC-14: Any number of `Card ...` messages, sent at the same time from several threads and in any order of symbols,
  leave `cards` `running`, the earlier steps `done` and the later ones `waiting`; `cards` is started once and has one
  "đang chạy" note. Every such message is in the log.
- AC-15: A `Card ...` message that arrives after a later step has begun changes no step. A message that matches no step
  (for example `Deep research HPG`) changes no step either.
- AC-16: When `rank.run` raises, the step then running is `error`, the later ones are `not_run`, the run's `status` is
  `error` and `error` holds the exception's text. A new command can then be started.
- AC-17: The step ids, labels and behaviour of `morning` and `evening` do not change.

### Result

- AC-18: When `rank.run` returns a decision and a `report_path`, the run ends `done` and `report` is exactly
  `report_path`'s folder name, with no parent path. This holds even when another report in `final_reports_dir` is newer
  or was written by another process during the run.
- AC-19: `GET /api/reports/{report}` with the name from AC-18 answers 200 with that report, for a folder written the way
  `rank.write_report` writes it (with `_index.md`).
- AC-20: When `rank.run` returns a decision but `report_path` is None, the run ends `done` with `report` null; no other
  report's name is given.
- AC-21: When `rank.run` returns `decision` None, the run ends with `status` `error`, never `done`, and `report` null.
  `error` says in Vietnamese that the CIO's decision could not be read, that no new plan was saved, and that the
  earlier plan is still the one in use. When `report_path` is set, `error` also gives its folder name.
- AC-22: In the case of AC-21, once `Writing the report` was sent, `cio` is `error`, `report` is `done`, and the other
  steps are `done`; no note says that writing the report failed.

### History and log

- AC-23: Each `rank` run adds one entry to `runner.history` with `command` `rank`, `ticker` None, its `began` and
  `ended`, and the same final `status`, `error` and `report` as the status shows, both when it succeeds and when it
  fails.
- AC-24: The progress messages and anything `rank.run` prints or logs are in `GET /api/run/log`. An account number,
  custody code or key (what `redact_ids` hides) in a message, in printed text or in an exception shows as `***` in the
  log and in `error`.
- AC-25: With a `rank` run in the history, `GET /api/tasks` answers 200 and its `tasks` list holds the same seven ids as
  before. The run may appear in `activity`, which lists every run in the history.

## Notes for the team

- Python, FastAPI. Tests: `.venv/bin/python -m pytest -q` (runner, progress and route in `tests/test_ui_runner.py`,
  `tests/test_ui_progress.py`, `tests/test_ui_app.py`; `rank.run` in `tests/test_rank.py`). Lint:
  `uvx ruff check tradingagents cli tests`. Run `.venv/bin/python scripts/codegraph.py` after changing code.
- **No model or network in tests.** Runner and route tests replace `tradingagents.rank.run`, so the runner must look it
  up on the module when it runs (import inside the branch, as the other commands do). For AC-13 use `FakeLLM` and the
  existing fakes of `tests/test_rank.py`.
- **Two existing tests use `rank` as the unknown command** and must use another name:
  `test_run_invalid_command` (`tests/test_ui_runner.py`) and `test_run_invalid` (`tests/test_ui_app.py`). The second
  would otherwise start a real ranking.
- The generic route `/api/run/{command}` already has `run_guard` and the 400, 409 and 503 answers: no new route.
- `CommandRunner._load_book` swallows the account error on purpose for the other commands; `rank` must not use that
  behaviour. `_find_report` picks the newest file in the folder, so it does not satisfy AC-18.
- `StepProgress.say` matches the start of a message, case-sensitively, and only moves forward. It is not thread-safe:
  call it only through `CommandRunner._tell`, which holds the lock.
- `StepProgress.fail` marks the running step, which in AC-22 would be `report`: that case needs its own handling.
- `rank.run` writes the report first and saves the JSON plan only when there is a decision; keep that order.
- Code, identifiers and docstrings are in English; labels, notes and errors a user reads are in Vietnamese. The new
  `rank.run` message is in English, like its others.
- The Telegram bot calls `rank.run` without `progress`; the CLI shows each message in its spinner, where the new one
  will also appear. No other CLI change.
