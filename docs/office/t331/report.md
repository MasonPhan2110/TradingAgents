# t331: CLI settings commands, .env migration and user guide

## What was built

### `tradingagents settings` (`cli/main.py`)

- **`list` (AC-1 to AC-4):** every registry name by group, with its source and value. Secrets are masked. It changes nothing.
- **`set NAME` (AC-5 to AC-11):** asks for the value with hidden input. There is no value argument or option. It refuses unknown names and empty or invalid values, and warns when the environment or `.env` takes precedence.
- **`unset NAME` (AC-11 to AC-14):** removes the value from the store only. It never edits `.env`.

### `settings migrate` (`cli/env_migration.py`, `cli/main.py`)

- **Before confirming (AC-15, AC-16, AC-25, AC-27):** shows what will move and what will stay, with reasons. The default answer is "no". It warns if `docker-compose.yml` is beside `.env`.
- **What moves (AC-17 to AC-20):** registry names with a value in `.env`. Their lines become comments that hold no value. Invalid values, `TRADINGAGENTS_DATA_DIR`, referenced names and names also set in `.env.enterprise` stay.
- **Safety (AC-21 to AC-23, AC-28):** `.env` is backed up first with mode 0600, and an earlier backup is never overwritten. `.env` is rewritten only after every value is stored. `.gitignore` now covers the backups.
- **After (AC-24, AC-26):** lists the moved names and the backup path, and asks you to restart a running UI or bot. A new process reads the moved values from the store.

### Key prompt and DocGraph

- **`ensure_api_key` (AC-29 to AC-32):** offers the encrypted store (default) or `.env`. If the store cannot be written, the key is used for that run only.
- **DocGraph (AC-33):** `tradingagents up` no longer passes keys that come from the store to DocGraph.

### Documentation

- **`HUONG_DAN.md` (AC-34 to AC-38):** section 3n is extended, and section 1 and the read-only rows text in 3m are updated.
- **`.env.example` and `CHANGELOG.md` (AC-39, AC-40):** a comment at the top, and an `[Unreleased]` entry.

### One change outside the listed scope

`tradingagents/settings_store.py` was edited, although the file format is unchanged:

- Its atomic write now forces mode 0600 whatever the umask, and writes in binary mode so Windows keeps line endings.
- The "store cannot be read" message moved into a function the CLI can reuse.

## Tests

- **New:** `tests/test_cli_settings.py`, `tests/test_env_migration.py` and `tests/test_settings_docs.py`.
- **Extended:** `tests/test_api_key_env.py` and `tests/test_services.py`.

| Check | Command | Result |
|---|---|---|
| Python suite | `.venv/bin/python -m pytest -q` | **2534 passed, 2 skipped, 1 deselected, 24 warnings** (latest output given for this report) |
| UI tests | `npx vitest run` in `ui/` | **28 files, 419 tests passed** (run for this report); no file under `ui/` was changed |
| Lint | `uvx ruff check cli tests tradingagents` | **Not run for this report** |

The two skips are `langchain_aws` not installed and `flock` not installed.

## Open risks

- **Lint is unverified, so AC-42 is only partly confirmed.** The `uvx` command needed an approval this run did not have, and ruff is not installed in `.venv`. Run it before merging.
- **No QC review result was available to this report.** Treat the branch as not independently reviewed.
- **Docker:** containers do not see migrated values. The command warns only when `docker-compose.yml` is in the same folder as `.env`. Keep the keys containers need in `.env`.
- **Other readers of `.env`:** any script or service of yours that reads the file directly will no longer find moved values. I did not search the deploy scripts for this.
- **Plain-text backup:** `.env.bak` holds every value until you delete it.
- **Key backup:** `tradingagents backup` includes neither the key nor `settings.enc`. Losing the key means losing the stored values.
- **Check by hand:** I did not try the commands against your real `.env` or Keychain, or on Windows. For a first try, copy your `.env` into an empty folder, set `TRADINGAGENTS_SETTINGS_DIR` to a temporary folder, and run `settings migrate` there. The Keychain may still be used if `keyring` is installed, and it may be shared with your real store.

## Where it is

The work is on the integration branch **`office/t331/main`**. Nothing was merged into the base branch (`office/t331/base`) and nothing was pushed.
