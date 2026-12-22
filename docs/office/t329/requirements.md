# t329: Scrub secret values from logs and errors

UI: no

## Goal

A secret setting (an API key or token that is stored or set in the environment) must never reach the web UI in clear
text. Vendor libraries sometimes print or raise errors that contain the key (for example, a request URL with
`?apikey=...`). This change adds one helper, `redact(text)`, that replaces every current secret value with its masked
form. The run log, the run status and the scan loop's error strings then pass through it.

## Scope

Included:

- `redact(text: str) -> str` in `tradingagents/settings_store.py`.
- `tradingagents/ui/runner.py`: every line that reaches `CommandRunner.log()` and the `error` field of
  `CommandRunner.status()` is redacted. This covers `_LogWriter.write` and `_LogWriter.close` (stdout/stderr),
  `_DequeHandler.emit` (logging records), and the lines the runner appends itself (the TCBS account warning in
  `_load_book`, the `say` progress callback).
- `tradingagents/ui/scanloop.py`: `LoopState.error`, `LoopState.book_error` and the warning the loop logs on a failed
  scan are redacted. Secret values are scrubbed as well as the account identifiers the loop already masks.
- Tests for the above.

Left out:

- Values that are only in the encrypted store and are *not* in `os.environ` (for example, shadowed by a different
  environment value). The process does not use them, so they cannot leak through a vendor call. `redact` must not
  read or decrypt the store file.
- Secret values shorter than 8 characters (after stripping whitespace). They are too short to match safely.
- Non-secret settings (for example `TCBS_BASE_URL`, backend URLs, model names). They are never
  replaced.
- Other output paths: CLI terminal output, report files, the Telegram bot, the server's own log handlers. The scan
  warning is the only exception, and it is listed above.
- Any change to `mask()`, to the registry or to which keys count as secret.

## Acceptance criteria

The helper, `tradingagents.settings_store.redact`:

- AC-1: With `OPENAI_API_KEY` set in `os.environ` to a value `V` of length >= 12, `redact(f"error at https://x/?key={V} end")`
  returns the same text with `V` replaced by `mask(V)` (that is, `"••••"` + the last 4 characters of `V`). The result
  does not contain `V`.
- AC-2: A secret value of length 8 to 11 is replaced by `mask(value)`, which is `"••••"` alone.
- AC-3: A secret value of length 7 or less is left unchanged in the text.
- AC-4: Every occurrence of a secret value in the text is replaced, not only the first.
- AC-5: Values of several secret keys in one text are all replaced. A key counts as secret when its registry
  entry has `secret=True`: names ending in `_API_KEY`, plus `TCBS_TOKEN`, `AWS_BEARER_TOKEN_BEDROCK`,
  `TELEGRAM_BOT_TOKEN` and `TRADINGAGENTS_CF_ACCESS_AUD`.
- AC-6: The value of a non-secret registry key (for example `TCBS_BASE_URL`, `TRADINGAGENTS_LLM_PROVIDER`) is never
  replaced, even when it is 8 characters or longer and appears in the text.
- AC-7: The value of an environment variable that is not in the registry is never replaced.
- AC-8: If one secret value contains another (for example `A = "abcdefgh12345678"` and `B = "abcdefgh"`), the text
  containing `A` comes out as `mask(A)`. No fragment of `A` stays readable beyond what `mask(A)` shows. Longer values
  are replaced before shorter ones.
- AC-9: The value is the current one, read from `os.environ` when `redact` is called, not when the module is
  imported. A key set or changed after import (including by `set_value` or `load_into_environ`) is redacted at the
  next call. A key removed from `os.environ` is no longer replaced.
- AC-10: Surrounding whitespace in an environment value is ignored. With `OPENAI_API_KEY="  V  "`, an occurrence of
  `V` in the text is replaced.
- AC-11: `redact("")` returns `""`. Text with no secret values in it is returned unchanged. With no secret key set at
  all, any text is returned unchanged.
- AC-12: `redact` never raises for any `str` input. It does not open, read or decrypt `settings.enc` or the key
  file, and it writes nothing to the audit log.
- AC-13: `redact` is idempotent: `redact(redact(t)) == redact(t)`.

The runner, `tradingagents/ui/runner.py`:

- AC-14: A run (for example a monkeypatched `daily.morning`) with `OPENAI_API_KEY` set to `V` (length >= 12) prints
  a line containing `V` to stdout. When it finishes, no line in `runner.log()["lines"]` contains `V`, and the
  line that held it contains `mask(V)`.
- AC-15: The same holds for output written to stderr, and for output written in pieces: when `V` is split across
  two or more `write()` calls on one line, the line in the log still shows only `mask(V)`.
- AC-16: The same holds for a trailing line without a final newline, which `_LogWriter.close()` flushes.
- AC-17: A log record emitted through the `logging` module during the run whose message contains `V` (for example
  `logging.getLogger("vendor").warning("GET https://x/?k=%s", V)`) shows only `mask(V)` in `runner.log()`.
- AC-18: A run whose command raises an exception with `V` in its message ends with `status()["status"] == "error"`.
  `status()["error"]` does not contain `V` and contains `mask(V)`. No line in `runner.log()` contains `V`. That
  includes the traceback that `logger.exception` sends through the handler.
- AC-19: With `portfolio="tcbs"` and `tcbs.portfolio()` raising an error that contains a `TCBS_TOKEN` value `T`
  (length >= 8), the "Không đọc được tài khoản TCBS" line in the log shows `mask(T)`, not `T`.
- AC-20: Lines without secret values come through unchanged, apart from the existing ANSI stripping and
  trailing-space trimming. Existing runner tests keep passing.

The scan loop, `tradingagents/ui/scanloop.py`:

- AC-21: With `TCBS_TOKEN` set to `T` (length >= 8) and the scan `run` raising `RuntimeError(f"401 token={T}")`,
  `loop.state.error` after `scan_once` does not contain `T` and contains `mask(T)`. `loop.state.failures` goes up by
  1 as before.
- AC-22: With `read_book` raising an error that contains `T`, `loop.state.book_error` does not contain `T`.
- AC-23: Account identifiers keep being masked as they are today. An error with a custody code such as `058C123456`
  or a run of 8+ digits still shows `***` in their place. An error with both a secret value and an account number
  hides both. The secret is replaced before the identifier pattern is applied, so an all-digit secret of 8+
  characters still comes out without its value.
- AC-24: The warning logged on a failed scan ("The UI's scan failed ...") does not contain `T`. A `caplog` check
  finds no record whose message contains `T`.
- AC-25: Errors with no secret values and no identifiers are stored unchanged. Existing scan loop tests keep
  passing.

## Notes for the team

- Python 3, `from __future__ import annotations`, standard library only for `redact` (no new dependencies). Run the
  tests with `pytest` (`testpaths = ["tests"]`). The relevant files are `tests/test_settings_store.py`,
  `tests/test_ui_runner.py` and `tests/test_ui_scanloop.py`. Set environment values in tests with
  `monkeypatch.setenv` / `delenv` and use fake values. Never use real keys.
- `settings_store.py` defines `SETTINGS` (the registry, `Setting.secret`), `mask(value)` (`PLACEHOLDER = "••••"`,
  last 4 characters shown only for values of 12 or more characters) and `_provided`. `redact` should reuse `mask`
  and `SETTINGS` rather than repeat them. The module docstring promises "Nothing here returns a stored plaintext
  value", and `redact` must keep that promise.
- `settings_store.py` keeps its heavy imports (`cryptography`, `dotenv`, `tradingagents.dataflows.files`) inside
  functions. `redact` must not import them. It runs on every log line, so it must be cheap: about 25 secret keys
  read from `os.environ` per call is fine, and decrypting the store is not.
- In `runner.py`, redact whole lines after `_partial` has been split on `\n`, not each raw `write()` chunk. A secret
  split across chunks must still be caught (AC-15). `_DequeHandler.emit` already suppresses exceptions and must keep
  doing so. The runner appends to `self._log_lines` directly in several places (`say`, `_load_book`, `_heartbeat`,
  the start line). Each appended line that can carry external text must be redacted. The simplest way to meet
  AC-14 to AC-19 is to redact at every place text enters the deque and at `_error`.
- In `scanloop.py`, extend the existing `_redact` so it calls `settings_store.redact` first and then the
  `_IDENTIFIERS` substitution (AC-23). Keep the name `_redact`, because existing code and tests use it. Pass the
  redacted text to `logger.warning`.
- User-facing strings in this codebase are Vietnamese, and log and error messages keep their current wording.
- `settings_store` was added in t327 and is not yet in the CodeGraph index. Read the file directly.
