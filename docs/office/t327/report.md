# Report t327: encrypted settings store for the .env keys

## What was built

Everything is in `tradingagents/settings_store.py` (new, not `secrets.py`), wired into `tradingagents/__init__.py`.

- **Registry (AC-1 to AC-3, AC-23)**: `SETTINGS` has one entry per key in `.env.example`. Each entry has a name, a Vietnamese group (the six groups requested), a `secret` flag and a Vietnamese description. Keys are secret if they are API keys or tokens (e.g. `TCBS_TOKEN`, `TELEGRAM_BOT_TOKEN`, `TRADINGAGENTS_CF_ACCESS_AUD`).
- **Validators (AC-4)**: integer, number, URL, integer list, host list and boolean. They raise `ValueError` with a Vietnamese message that never contains a secret value.
- **Encrypted store (AC-5 to AC-8, AC-10 to AC-13)**:
  - Values are Fernet-encrypted in `settings.enc`.
  - The key comes from the OS keyring when a usable backend exists. Otherwise it comes from `settings.key` at mode 0600.
  - Both files are written atomically at 0600, and the temp file is removed on failure.
  - Writes are serialised with a cross-process lock.
  - The directory is `~/.tradingagents`, or `TRADINGAGENTS_SETTINGS_DIR` if set.
- **`set_value` and `unset` (AC-4, AC-19, AC-20)**: both require origin `ui` or `cli`. They refuse unknown names, blank values and control characters, and a refusal changes nothing.
- **Loading and precedence (AC-9, AC-14 to AC-18, AC-26 to AC-28, AC-30)**:
  - `load_into_environ()` runs right after the two `load_dotenv` calls in `__init__`. It only sets keys that are unset or blank.
  - `source(name)` returns `env`, `dotenv`, `store` or `none`.
  - A corrupt or undecryptable store gives one Vietnamese warning and is ignored. `set_value` and `unset` raise `RuntimeError` on it and leave the file unchanged.
- **`mask` (AC-21, AC-22)**: it shows nothing for values under 12 characters and never more than the last 4 characters otherwise. No public function returns a stored plaintext value.
- **Audit log (AC-24, AC-25)**: `settings-audit.log` at 0600, append-only, one JSON line per successful `set_value` or `unset` with time, name, action and origin, and no value.
- **Docs (AC-29, AC-31)**: a Vietnamese section was added to `HUONG_DAN.md`, and `docs/codegraph/` was regenerated. I didn't re-run `scripts/codegraph.py --check` or the ruff check myself.

## Tests

- New tests are in `tests/test_settings_store.py` (635 lines) and `tests/test_settings_store_load.py` (167 lines).
  - They use a temp home and a forced key-file backend, with no network.
  - They cover: the registry, validators, mask leak property, round trip, files not plaintext, 0600 modes, precedence, unknown key refused, audit line without the value, and a corrupt store being tolerated.
- `tests/conftest.py` points `TRADINGAGENTS_SETTINGS_DIR` at a temp folder so the suite never touches the real home.
- Command: `.venv/bin/python -m pytest -q`
- Result: **2334 passed, 2 skipped, 1 deselected, 24 warnings** in 156.53s.
- The skips are `langchain_aws` not installed and `flock` not installed. The warnings are unknown-model `RuntimeWarning`s from existing LLM client tests.

## Open risks

- The real macOS Keychain path was not exercised. The tests force the key-file backend, and only the fail-backend fallback is covered.
- No Tester or QC review output was available to me. I based this report on the git log, the code and the test output given in the Task section.
- A different key in the keyring and in `settings.key` is not reconciled. Whichever source is usable first wins.
- Rotating the key, or losing it, makes the store undecryptable. It is then ignored with a warning, and the file has to be removed by hand.
- `settings.key` must not be backed up next to `settings.enc`. This is stated in `HUONG_DAN.md`, but nothing enforces it.
- No UI or CLI uses the store yet. Only the backend module exists.

## Where it is

Integration branch: `office/t327/main`. Nothing was merged into the base branch (`vn-market`) and nothing was pushed.
