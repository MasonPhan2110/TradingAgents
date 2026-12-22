# t331 — CLI settings commands, .env migration and user guide

UI: no

## Goal

Settings can already be kept in an encrypted store and edited from the web page `#/settings`. This change gives the
terminal the same abilities (`tradingagents settings list | set | unset | migrate`), moves an existing `.env` into the
store in one confirmed step, and explains in the user guide where values live and how they are protected.

## Scope

Included:

- The command group `settings` in `cli/main.py`: `list`, `set NAME`, `unset NAME`, `migrate`.
- A choice between the encrypted store and `.env` in `ensure_api_key` (`cli/prompts.py`).
- `tradingagents/services.py`: keep keys that now come from the store away from DocGraph, as `.env` keys are (AC-33).
- `.gitignore`: ignore the `.env` backups (AC-28).
- `tests/test_cli_settings.py`, and existing tests whose expectations change.
- `HUONG_DAN.md`, `.env.example`, `CHANGELOG.md`.

Left out:

- Changes to the web page, the `/api/settings` routes, the store's file format, the registry and its validators.
- Migrating `.env.enterprise`, or names that are not in the registry (`settings_store.SETTINGS`).
- A command or option that prints a secret in full, exports the store back to `.env`, or takes a value or a
  confirmation as a command-line option (no `--value`, no `--yes`).
- Changing how Docker Compose reads `.env`.

Decisions taken where the idea left room:

- **A commented-out line does not keep the value.** Leaving `# OPENAI_API_KEY=sk-...` would keep the secret in plain
  text, which defeats the move. The original line is in the backup.
- **An earlier `.env.bak` is never overwritten**, since it may be the only copy of older values (AC-21).
- **`TRADINGAGENTS_DATA_DIR` stays in `.env`**: only `docker-compose.yml` reads it, straight from `.env`.
- **The guide section is the existing `## 3n. Kho cài đặt mã hóa`, extended.** t328 and t330 already created it and
  described the page in 3m; a second section on the same subject would repeat them.

## Definitions used below

- **the store**, **registry**, **source** (`env`, `dotenv`, `store`, `none`), **mask**: as in
  `tradingagents/settings_store.py` (`stored_names`, `SETTINGS`, `source()`, `mask()`).
- **the `.env` file**: the one `find_dotenv(usecwd=True)` finds, as the package itself does at import.
- **refused**: exit code 1, a one-line message, no traceback.

## Acceptance criteria

### `settings list`

- AC-1: `settings list` prints every name of the registry in full (not cut off at an 80-column width), under its group
  label, in the order of `GROUPS` and the registry, and exits 0.
- AC-2: Each name is shown with its source, labelled as on the web page: `env` → `Biến môi trường`, `dotenv` → `.env`,
  `store` → `Đã lưu mã hóa`, `none` → `Chưa đặt`.
- AC-3: A set secret shows only `mask(value)`; a set non-secret shows its value in full, printed literally even when it
  holds rich markup such as `[red]`; a setting that is not set shows no value. No secret of 12 or more characters shows
  more than its last 4, and a shorter one shows only `••••`.
- AC-4: `settings list` changes nothing: with no store it creates no store, key file or audit log. With an unreadable
  store it still lists the settings and exits 0.

### `settings set NAME`

- AC-5: `settings set OPENAI_API_KEY` asks for the value with hidden input and stores it. The value is then in the
  store, one audit line `{name, action: "set", origin: "cli"}` is added, the exit code is 0, and the output contains the
  name but not the typed value. Input is hidden for non-secret settings too.
- AC-6: The value cannot be given on the command line: `settings set NAME VALUE` exits 2 and stores nothing, and
  `settings set --help` shows no option for a value.
- AC-7: A name outside the registry (also a wrong-case one such as `openai_api_key`) is refused before any prompt.
- AC-8: An empty or spaces-only value, or one the setting's validator rejects (`abc` for
  `TRADINGAGENTS_MAX_DEBATE_ROUNDS`), is refused: the store and audit log are unchanged. A secret's typed value is not
  in the output.
- AC-9: Cancelling the prompt (Ctrl-C or end of input) exits 1 and stores nothing.
- AC-10: When the setting's source is `env` or `dotenv`, the value is still stored, and the output says that the
  environment variable or `.env` takes precedence, so the stored value has no effect until it is removed there.
- AC-11: When the store cannot be read, or cannot be written (`RuntimeError`, `OSError`), `set`, `unset` and `migrate`
  are refused with the store's message; no value appears in the output and an unreadable store file is not replaced.

### `settings unset NAME`

- AC-12: `settings unset NAME` for a stored name removes it from the store, adds one audit line with action `unset` and
  origin `cli`, says so and exits 0. It never changes `.env`.
- AC-13: For a registry name that is not in the store it says that nothing is stored, exits 0, and leaves the store and
  audit log unchanged. A name outside the registry is refused.
- AC-14: When the name is still set by the environment or `.env` after the removal, the output says so.

### `settings migrate`

- AC-15: Before changing anything, `migrate` prints the path of the `.env` file, the names that will move (secrets
  masked as in AC-3) and the names that will stay with the reason (AC-18), then asks for confirmation with "no" as the
  default.
- AC-16: Declining (also by pressing Enter) exits 0; end of input or Ctrl-C exits 1. In each case `.env` is
  byte-for-byte unchanged and no backup, store or audit line is written.
- AC-17: On confirmation every registry name with a non-blank value in `.env` that AC-18 does not exclude is in the
  store with the value `python-dotenv` reads for it (quotes, `export ` prefix, inline comments and duplicate lines
  resolved as `python-dotenv` does, spaces around the value removed). One audit line `set`, origin `cli`, is written
  per moved name. A value exported in the shell under the same name is not the one stored.
- AC-18: These registry names stay in `.env` untouched, each listed with its reason, and do not stop the others:
  (a) the value fails the setting's validator or contains a line break; (b) `TRADINGAGENTS_DATA_DIR`; (c) another active
  line of `.env` that stays there refers to it as `${NAME}`; (d) `.env.enterprise` also sets it to a non-blank value,
  which would take over once the `.env` line is gone. The reason never contains a secret's value.
- AC-19: When a name to be moved is already in the store, the `.env` value replaces the stored one (it is the value in
  effect today), and the list before the confirmation marks it as replacing a stored value.
- AC-20: After a successful run every active line of a moved name is replaced by a comment that names the setting
  without its value and says it was moved to the encrypted store. No moved secret's value is left anywhere in `.env`.
  All other lines (comments, blank lines, blank keys, names outside the registry, their order and line endings) are
  byte-for-byte as before.
- AC-21: Before the store or `.env` is changed, the original `.env` is copied byte for byte to `.env.bak` beside it,
  with mode 0600 from its creation whatever the umask. If `.env.bak` exists it is kept, and the first free name of
  `.env.bak.1`, `.env.bak.2`, ... is used. If the backup cannot be written, the run is refused with nothing changed.
- AC-22: `.env` is rewritten whole or not at all, and only after all names are in the store; it then has mode 0600. If
  `.env` is a symbolic link, it stays a link and its target is updated.
- AC-23: If storing any name fails after the confirmation, `migrate` is refused, `.env` is byte-for-byte unchanged, and
  the output says so. Running it again later completes the move.
- AC-24: On success the output lists the moved names and gives the backup's path, says that the backup still holds the
  values in plain text and should be deleted once everything works, and that a running `tradingagents ui` or bot must
  be restarted. Exit code 0.
- AC-25: With no `.env` file, or with nothing to move (including a second run right after a successful one), it says so,
  asks nothing, writes nothing and exits 0. Names that stay for a reason in AC-18 are still listed.
- AC-26: After a migration, a new process started in the same directory without those variables exported has the same
  values in `os.environ` for every moved name, and `source()` answers `store` for them.
- AC-27: When Docker Compose would lose the keys, the user is told before confirming: if `docker-compose.yml` exists
  beside the `.env`, the output says that containers get their settings from `.env` and will not see moved ones.
- AC-28: `git check-ignore` reports `.env.bak` and `.env.bak.1` as ignored (today it does not: `.gitignore` lists only
  `.env`).

### Interactive key prompt (`ensure_api_key`)

- AC-29: When the key is missing and its name is in the registry, the user chooses where to save it: the encrypted store
  (offered first, the default) or `.env`. With the store chosen, the key is in the store with audit origin `cli`,
  `os.environ` holds it, the function returns it, no `.env` is created or changed, and the message names the store.
- AC-30: With `.env` chosen, the behaviour is today's: same file, mode 0600, other lines kept, key exported and returned.
  For a key whose name is not in the registry (`AZURE_OPENAI_API_KEY`) no choice is offered and `.env` is used.
- AC-31: Cancelling either the choice or the key prompt, or entering nothing, saves nothing and returns `None`. The key
  prompt's text no longer says `.env` when the store was chosen. The key is never printed.
- AC-32: If saving to the store fails, the error is shown without the key, `.env` is not changed, and the key is exported
  and returned for this run only, with a message that it was not saved. The cases that do not prompt today (key set,
  key-optional provider, no terminal, provider without a key) behave as before.

### Keys and child processes

- AC-33: The environment that `tradingagents up` gives DocGraph contains no name whose source is `store`, just as it
  contains none from `.env` today. Without this, migrating would hand every API key to DocGraph.

### Documentation

- AC-34: `HUONG_DAN.md` section `## 3n. Kho cài đặt mã hóa` (heading unchanged, in Vietnamese) describes: the "Cài đặt"
  page (`#/settings`, sidebar group `HỆ THỐNG`), pointing to 3m for its use; the three files and their folder; Fernet
  encryption; the key in the Keychain when the Python package `keyring` is installed and usable, otherwise in
  `settings.key` with mode 0600 (`keyring` is not a dependency of this package); that a secret is never sent back to
  the browser in full; that the page writes only from 127.0.0.1 and with the header `X-TradingAgents-Settings: 1`;
  the audit log, which holds no values; and the precedence environment > `.env` > store.
- AC-35: The same section shows the four commands `tradingagents settings list`, `set`, `unset` and `migrate`, says that
  `set` asks for the value so that it stays out of the shell history, and describes the migration: confirmation,
  `.env.bak` (mode 0600, plain text, delete it when done), what stays in `.env`, and that Docker still needs `.env`.
- AC-36: The same section says to back up the key (`settings.key`, or the Keychain item) separately from `settings.enc`:
  without the key the store cannot be read, and whoever has both can read every value. It says that
  `tradingagents backup` includes neither.
- AC-37: Section `## 1. Cấu hình một lần` says that settings can be given on the "Cài đặt" page, with
  `tradingagents settings set`, or in `.env`; that `.env` wins; and links to section 3n and `settings migrate`.
- AC-38: In 3m, the sidebar line still names `HỆ THỐNG` with "Cài đặt" (`#/settings`) (t330 already added it), and the
  text on read-only rows mentions `tradingagents settings migrate` as a way to make `.env` rows editable.
- AC-39: `.env.example` starts with a short comment, in English like the rest of the file, that values can be kept in
  the encrypted store instead (`tradingagents settings set NAME`, `tradingagents settings migrate`, or the settings
  page) and that `.env` takes precedence. Its lines are all comments, and the file's keys are unchanged.
- AC-40: `CHANGELOG.md` has a section `## [Unreleased]` above `## [0.7.1]` whose `### Added` part names the settings
  commands, the migration and the store option in the key prompt. The 0.7.1 section is unchanged.

### Tests and checks

- AC-41: `tests/test_cli_settings.py` uses typer's `CliRunner` with a temporary store folder and a temporary working
  directory with its own `.env`, reads neither the user's Keychain, store nor `.env`, and covers `list`, `set`, `unset`,
  `migrate` (move, decline, backup and its mode, existing backup, skipped names, failure while storing, second run) and
  the store option of `ensure_api_key`.
- AC-42: The full Python suite passes, `uvx ruff check cli tests tradingagents` has no new warnings, and in `ui/`
  `npx vitest run` passes with `deepLinkDocs.test.ts`, `officeDocs.test.ts` and `settingsRoute.test.ts` unmodified.

## Notes for the team

- Python with typer, rich and questionary. Tests: `.venv/bin/python -m pytest -q`. After code changes run
  `.venv/bin/python scripts/codegraph.py` (CLAUDE.md).
- Command groups follow `db_app` and `paper_app` in `cli/main.py`: `typer.Typer(help=...)` plus `app.add_typer`. Errors are
  printed with `escape(...)` in red, then `typer.Exit(code=1)`. Hidden prompts: `typer.prompt(..., hide_input=True)` as in
  `_login_tcbs`; by default it asks again on empty input, while AC-8 wants a refusal.
- CLAUDE.md: CLI labels for the user are in Vietnamese, code and docstrings in English. The store's error messages are
  already Vietnamese. `cli/prompts.py` speaks English; keep its new texts in English.
- Write through `settings_store.set_value(name, value, "cli")` and `unset(name, "cli")`; they validate, lock, write
  atomically and audit. `set_value` rejects line breaks, so a line-break check comes for free, but `migrate` must know
  what stays before it asks (AC-15). `unset` writes an audit line even for a name that is not stored, so check
  `stored_names()` first (AC-13). There is deliberately no function that returns a stored plaintext value
  (`test_no_public_plaintext_getter`).
- `source()` compares `os.environ` with what this process loaded and with the current `.env`. In `migrate`, read values
  from the file (`dotenv_values`), not from `os.environ`, which may hold a shell export. Test AC-26 in a fresh
  process: `.env` is loaded once, at package import.
- `test_registry_covers_env_example` reads every `NAME=` or `# NAME=` line of `.env.example`; do not write the note's
  lines in that form.
- Existing tests of `ensure_api_key` in `tests/test_api_key_env.py` patch only `questionary.password` or the whole
  `questionary` module and expect `.env`; make them choose `.env` explicitly instead of weakening them.
- `tests/test_settings_store.py` has a `home` fixture (patched store paths, `_keyring` returning None, `_key_cache` reset,
  registry names removed from the environment) to follow. `set_value` writes to `os.environ` and `_provided`; restore both.
- `ui/src/settingsRoute.test.ts` pins texts of 3m and 3n: 3n must contain `màn Cài đặt` and must not contain `sau này`; the
  3m table rows, `**Dòng chỉ đọc**` and the 127.0.0.1 sentence must stay. `tests/test_ui_docs.py` pins more of 3m.
- File modes are checked on POSIX only; follow the `skipif(os.name == "nt")` pattern.
