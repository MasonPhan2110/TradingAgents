# t329: Scrub secret values from logs and errors — report

## What was built

- **Helper (AC-1 to AC-13)**: `redact(text)` in `tradingagents/settings_store.py`. It reads the current value of each registry key with `secret=True` from `os.environ` on every call. It strips whitespace and skips values shorter than 8 characters. It replaces longer values first, using `mask()`. It does not touch non-secret or unregistered variables, and it does not read the store file. Tests: `tests/test_settings_store.py`.
- **Runner (AC-14 to AC-20)**: `tradingagents/ui/runner.py` redacts whole lines, after the `\n` split, so a secret split across `write()` calls is still caught. This covers `_LogWriter.write` and `close`, `_DequeHandler.emit` (including tracebacks), the runner's own appended lines (`say`, the TCBS account warning) and the `error` field of `status()`. Tests: `tests/test_ui_runner_redact.py`.
- **Scan loop (AC-21 to AC-25)**: `_redact` in `tradingagents/ui/scanloop.py` now calls `settings_store.redact` first, then applies the account-identifier pattern. `LoopState.error`, `LoopState.book_error` and the warning log all pass through it. Tests: `tests/test_ui_scanloop.py`.

## Tests

- Command: `.venv/bin/python -m pytest -q`
- Result: 2362 passed, 2 skipped, 1 deselected, 24 warnings (150 s). The two skips are an unavailable `langchain_aws` module and a missing `flock`. The warnings are unknown-model `RuntimeWarning`s, which this change did not cause.
- I did not run the new tests on their own. I did not check each AC line by line against the tests.

## Open risks

- No QC review step is recorded for this task. I did not check whether one ran.
- Not covered, as the requirements specify: values that are only in the encrypted store, secrets shorter than 8 characters, and output paths outside the UI runner and scan loop (CLI, report files, Telegram, server logs).
- Redaction is by exact string match. A vendor that transforms the key (URL-encodes or truncates it) before printing it would not be caught.
- Please check by hand: run the UI with a fake key and confirm that `/api/run/log` shows only the masked form.

## Where it is

Integration branch: `office/t329/main`. Nothing was merged into the base branch (`office/t327/main`) and nothing was pushed.
