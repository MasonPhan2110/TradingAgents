# t327 — Encrypted settings store for the .env keys

UI: no

## Goal

Today every key and option lives only in `.env`, a plaintext file a person edits by hand. This change adds a backend
module, `tradingagents/settings_store.py`, that keeps the same settings encrypted at rest and loads them into the
process at import. A later web UI can then show and edit them without ever getting a secret back in plaintext.
A real environment variable and `.env` keep winning over the store, so nothing changes for anyone who doesn't use
the store.

## Scope

Included:

- A registry `SETTINGS` describing every key named in `.env.example`. Each entry has a name, a Vietnamese group
  label, a secret flag, a short Vietnamese description and an optional validator.
- Fernet encryption of the stored values in `<settings dir>/settings.enc`. The Fernet key comes from the OS keyring
  when the optional `keyring` package and a working backend exist. Otherwise it comes from `<settings dir>/settings.key`.
- Atomic writes with mode 0600 for the store and the key file.
- `load_into_environ()`, called from `tradingagents/__init__.py` right after the two `load_dotenv` calls.
- The helpers `source(name)`, `mask(value)`, `set_value(name, value, origin)` and `unset(name, origin)`.
- An append-only audit log `<settings dir>/settings-audit.log` (mode 0600) that never contains a value.
- Tolerance of a corrupt or undecryptable store: it warns and start-up goes on.
- `tests/test_settings_store.py`, and regenerated `docs/codegraph/`.
- A short section in `HUONG_DAN.md` (Vietnamese) that says the store exists, where its files are, and the
  precedence (env > `.env` > store). CLAUDE.md asks for this with every feature.

Left out:

- Any web UI screen, FastAPI route or CLI command that edits settings. Those are later tasks. `origin` only
  records `'ui'` or `'cli'` for them.
- Migrating existing `.env` values into the store.
- Rotating the Fernet key or re-encrypting the store.
- Any API that returns a secret's plaintext to a caller. The values are only in `os.environ` inside the process.
- Settings outside `.env.example`, such as `TRADINGAGENTS_WAREHOUSE_PATH` and `TRADINGAGENTS_SERVICES_DIR`. They
  may be added to the registry but no criterion requires them.
- Adding `keyring` as a required dependency. It stays optional and is imported lazily.

## Definitions used below

- **settings dir**: `_TRADINGAGENTS_HOME` from `tradingagents/default_config.py` (`~/.tradingagents`), the same
  folder as `tcbs-auth.json`. When the environment variable `TRADINGAGENTS_SETTINGS_DIR` is set and not blank, that
  folder is used instead. The module exposes the resolved paths as module-level attributes (`STORE_FILE`,
  `KEY_FILE`, `AUDIT_FILE`, or equivalent), which tests can monkeypatch the way they patch `tcbs.AUTH_FILE`.
- **blank**: a value that is empty or only whitespace. An `os.environ` entry with a blank value counts as unset.
  A `.env` copied from `.env.example` holds `OPENAI_API_KEY=` and similar lines, and those must not block the store.
- **dotenv names**: the names that `dotenv_values(find_dotenv(usecwd=True))` gives a non-blank value, together
  with the names `.env.enterprise` gives one (found the same way).

## Acceptance criteria

### Registry

- AC-1: `SETTINGS` holds one entry for each distinct key name in `.env.example`, whether the line is active or
  commented out (`#NAME=`). That includes every `*_API_KEY` LLM provider key, `SEC_EDGAR_USER_AGENT`,
  `FRED_API_KEY`, `TCBS_API_KEY`, `TCBS_TOKEN`, `TCBS_BASE_URL`, `VNSTOCK_API_KEY`, `TYPESAFE_API_KEY`,
  `TYPESAFE_DEFAULT_MODEL`, `TYPESAFE_BASE_URL`, `OPENAI_COMPATIBLE_API_KEY`, `AWS_BEARER_TOKEN_BEDROCK`,
  `AWS_DEFAULT_REGION`, `AWS_PROFILE`, `OLLAMA_BASE_URL`, every `TRADINGAGENTS_*` name, `TELEGRAM_BOT_TOKEN`,
  `TELEGRAM_ALLOWED_USERS`, `TRADINGAGENTS_UI_ALLOWED_HOSTS`, `TRADINGAGENTS_CF_ACCESS_TEAM` and
  `TRADINGAGENTS_CF_ACCESS_AUD`. A test parses `.env.example` with a regex for `^#?\s*([A-Z][A-Z0-9_]*)=` and asserts
  that every name it finds is in `SETTINGS`. A name that appears twice, like `TRADINGAGENTS_LLM_PROVIDER`, has one entry.
- AC-2: Each entry has a non-empty `name` equal to its key, a `group` from exactly this set: `'Nhà cung cấp LLM'`,
  `'Dữ liệu thị trường'`, `'Telegram'`, `'Mô hình'`, `'Đường dẫn'`, `'Truy cập web'`, a `secret` bool, a non-empty
  Vietnamese `description`, and a `validator` that is either `None` or a callable. A test checks all of these for
  every entry.
- AC-3: These entries have `secret=True`: every `*_API_KEY`, `TCBS_TOKEN`, `AWS_BEARER_TOKEN_BEDROCK`,
  `TELEGRAM_BOT_TOKEN` and `TRADINGAGENTS_CF_ACCESS_AUD`. Paths, model names, URLs, round counts, the region, the
  profile, `TELEGRAM_ALLOWED_USERS` and `TRADINGAGENTS_UI_ALLOWED_HOSTS` have `secret=False`.
- AC-4: Validators are attached at least to these settings:
  - integer: `TRADINGAGENTS_MAX_DEBATE_ROUNDS`, `TRADINGAGENTS_MAX_RISK_ROUNDS`, `TRADINGAGENTS_MAX_TOOL_ROUNDS`,
    `TRADINGAGENTS_LLM_MAX_RETRIES`, `TRADINGAGENTS_MAX_TOKENS`;
  - number: `TRADINGAGENTS_TEMPERATURE`;
  - URL (scheme `http` or `https` with a host): `TCBS_BASE_URL`, `TYPESAFE_BASE_URL`, `OLLAMA_BASE_URL`,
    `TRADINGAGENTS_DOCGRAPH_URL`, and the `*_BACKEND_URL` settings;
  - comma list of integers: `TELEGRAM_ALLOWED_USERS`;
  - comma list of host names: `TRADINGAGENTS_UI_ALLOWED_HOSTS`;
  - boolean (`true`/`false`/`1`/`0`, any case): `TRADINGAGENTS_CHECKPOINT_ENABLED`.

  For example, `set_value("TRADINGAGENTS_MAX_TOOL_ROUNDS", "abc", "cli")`,
  `set_value("TCBS_BASE_URL", "ftp://x", "cli")`, `set_value("TCBS_BASE_URL", "not a url", "cli")` and
  `set_value("TELEGRAM_ALLOWED_USERS", "12,abc", "cli")` each raise `ValueError` and leave the store unchanged.
  `"5"`, `"https://openapi.tcbs.com.vn"` and `"123, 456"` are accepted.

### Storing and refusing

- AC-5: `set_value(name, value, origin)` with a name not in `SETTINGS` (for example `"PATH"` or
  `"NOT_A_SETTING"`) raises `ValueError`. The store file, `os.environ` and the audit log are left unchanged.
- AC-6: `set_value` with a blank value, or a value containing `\n`, `\r` or `\0`, raises `ValueError`. Clearing a
  setting is `unset`'s job. Leading and trailing whitespace of an accepted value is stripped before it is stored.
- AC-7: `origin` must be `'ui'` or `'cli'`. Any other value makes `set_value` and `unset` raise `ValueError` with
  nothing changed.
- AC-8: The `ValueError` message of AC-4 to AC-7 names the setting. For a secret setting it never contains the
  value. A test checks that a rejected secret value does not appear in `str(exc)`.
- AC-9 (round trip): in a temp settings dir, `set_value("FRED_API_KEY", "abcdef1234567890", "cli")` followed by a
  fresh load gives `os.environ["FRED_API_KEY"] == "abcdef1234567890"`. The fresh load clears the module's cache,
  or uses a new process or `importlib.reload`, and the name is not in env or `.env`. Several settings stored one
  after another all survive. A second `set_value` of the same name replaces the value.
- AC-10 (not plaintext): after the `set_value` of AC-9, the bytes of `settings.enc` do not contain
  `abcdef1234567890` or `FRED_API_KEY`. Key names are encrypted too, and the whole payload is one Fernet token.
- AC-11 (modes): after the first `set_value`, `settings.enc` has mode exactly `0o600`, and so does `settings.key`
  when the key-file backend is in use. Both files are written through a temp file in the same folder plus
  `os.replace`, and the temp file is created with `os.open(..., O_WRONLY|O_CREAT|O_EXCL, 0o600)` like
  `chatgpt_auth._write`. No `*.tmp` file is left behind, even when the write raises (a test can force
  `os.replace` to fail and check that the folder holds no `.tmp` file). The settings dir is created when it is missing.
- AC-12 (key source): when `keyring` cannot be imported, or its backend is a fail/null backend, or a keyring call
  raises, the key is read from `settings.key`. When that file doesn't exist yet, a new `Fernet.generate_key()` is
  written there with mode 0600. When a usable keyring exists, the key is read from and stored in the keyring under
  a fixed service name (for example `"tradingagents"`, user `"settings"`) and no `settings.key` is created. Tests
  force the key-file path (by monkeypatching the keyring lookup) and never touch the user's real keyring.
- AC-13: The same Fernet key is reused across calls and loads. A store written in one load decrypts in the next,
  and a second `set_value` does not create a new key.

### Loading and precedence

- AC-14: `tradingagents/__init__.py` calls `settings_store.load_into_environ()` immediately after the two existing
  `load_dotenv` calls. Importing `tradingagents` with no store file present raises nothing, writes nothing and
  creates no file (no key, no audit log).
- AC-15: `load_into_environ()` sets `os.environ[name]` for each stored name that is in `SETTINGS` and is currently
  unset or blank in `os.environ`. It never overwrites a non-blank value. It returns the names it set. A name in the
  store that is no longer in `SETTINGS` is skipped without error.
- AC-16 (precedence env > .env > store): with `FRED_API_KEY` stored as `"store-value"`:
  - exported as `"env-value"` in the real environment: after loading, `os.environ` holds `"env-value"`;
  - not exported, and a temp `.env` (found through `find_dotenv(usecwd=True)` with the cwd changed to its folder)
    holds `FRED_API_KEY=dotenv-value` and `load_dotenv` has run: `os.environ` holds `"dotenv-value"`;
  - in neither: `os.environ` holds `"store-value"`;
  - `.env` holds `FRED_API_KEY=` (blank): `os.environ` holds `"store-value"`.
- AC-17: `source(name)` returns exactly one of `'env'`, `'dotenv'`, `'store'`, `'none'`:
  - `'store'` when the current `os.environ` value was put there by `load_into_environ` or `set_value` in this process;
  - else `'dotenv'` when the name is a dotenv name and `os.environ` holds a non-blank value;
  - else `'env'` when `os.environ` holds a non-blank value;
  - else `'none'` (unset or blank).

  `source` of a name not in `SETTINGS` raises `ValueError`. Each case of AC-16 gives `'env'`, `'dotenv'`, `'store'`
  and `'store'` in that order. With nothing set anywhere it gives `'none'`. Reading the `.env` must use
  `dotenv_values(find_dotenv(usecwd=True))`, as `services._dotenv_names` does.
- AC-18 (set_value and the running process): after `set_value(name, value, origin)`, `os.environ[name] == value`
  when the source before the call was `'store'` or `'none'`. When the source was `'env'` or `'dotenv'`, the value
  is stored but `os.environ` is left alone, so the higher-precedence value keeps winning as it will at the next
  start, and `source(name)` still says `'env'` or `'dotenv'`.
- AC-19 (unset): `unset(name, origin)` removes the name from the store (the file is rewritten, atomic and 0600).
  When `source(name)` was `'store'`, it also removes the name from `os.environ`. When the source was `'env'` or
  `'dotenv'`, `os.environ` is untouched. Unsetting a registry name that is not stored is not an error: nothing in
  the store changes, and it still writes an audit line. Unsetting a name not in `SETTINGS` raises `ValueError`.
- AC-20: A test helper or the module offers a way to list the stored names, for example `stored_names()` returning
  a set of names but no values, so tests and the later UI can check what is stored without reading a plaintext value.

### Masking

- AC-21: `mask(value)` returns `""` for `None` or `""`. For a value shorter than 12 characters it returns a fixed
  placeholder (for example `"••••"`), the same for every such value, so neither characters nor length leak. For a
  value of 12 characters or more it returns the placeholder followed by the value's last 4 characters (for example
  `mask("sk-abcdefgh1234") == "••••1234"`). The output never depends on the value's length, apart from the
  12-character threshold.
- AC-22 (mask never leaks): for many values, including lengths 1, 4, 11, 12, 13 and 64, values made of the
  placeholder's own characters, and non-ASCII values, a test asserts these two things. For values shorter than 12,
  no character of the value appears in `mask(value)` beyond what the placeholder itself contains. For longer values
  the only part of the value in the output is its last 4 characters, and no substring of 5 or more of the value's
  characters appears.
- AC-23: The module has no public function that returns a stored value in plaintext (only `mask`ed forms, the
  source, and names). The module's `__repr__`/logging and every warning it emits contain no value.

### Audit log

- AC-24: Each successful `set_value` and `unset` appends exactly one line to `settings-audit.log`. The line holds
  an ISO 8601 timestamp, the key name, the action (`set` or `unset`) and the origin (`ui` or `cli`), for example
  tab-separated or as one JSON object per line. The file is opened for append and created with mode 0600 (exactly
  `0o600` after the first write). Earlier lines are never rewritten. A refused call (AC-4 to AC-8) writes no line.
- AC-25 (no value in the audit): after `set_value("TELEGRAM_BOT_TOKEN", "123456:SECRET-token-xyz", "ui")`, the
  audit file does not contain `123456:SECRET-token-xyz` or any 5-character substring of it. It contains
  `TELEGRAM_BOT_TOKEN`, `set` and `ui`.

### Failures degrade

- AC-26 (corrupt store): when `settings.enc` holds random bytes, a truncated token, valid Fernet data that isn't the
  expected JSON object, or a token made with a different key, `load_into_environ()` raises nothing. It emits one
  warning (Python `warnings.warn` or the `logging` warning level) that names the file and says the store was
  ignored, without any value. It sets nothing in `os.environ` and returns an empty result, and
  `import tradingagents` succeeds.
- AC-27: In the corrupt or undecryptable case, `set_value` and `unset` raise a clear error (for example
  `RuntimeError`) saying the store cannot be read and naming the file to remove, rather than overwriting it. The
  store might only be unreadable for a while, for example while the keyring is locked. The file is left unchanged.
- AC-28: When the settings dir can't be read (permission error or similar) at import, `load_into_environ()` warns
  and returns. It never raises out of `tradingagents/__init__.py`.

### Tests and code graph

- AC-29: `tests/test_settings_store.py` covers AC-1, AC-5, AC-9 to AC-11, AC-16, AC-17, AC-19, AC-21, AC-22, AC-24
  to AC-26 at least. It uses a `tmp_path` settings dir, forces the key-file backend and needs no network. It passes
  under `.venv/bin/python -m pytest -q`, and the whole suite still passes.
- AC-30: `tests/conftest.py` sets `TRADINGAGENTS_SETTINGS_DIR` to a temp folder before the package is imported (in
  `_own_file_locations`). This keeps the user's real store from filling the `TRADINGAGENTS_*` values the suite
  blanks, or any key, into the test process.
- AC-31: `.venv/bin/python scripts/codegraph.py --check` reports the graph current after the change (that is,
  `docs/codegraph/` was regenerated), and `uvx ruff check tradingagents cli tests` reports no new errors.

## Notes for the team

- **Language and stack:** Python 3, `cryptography>=42` (already in `pyproject.toml`, use
  `cryptography.fernet.Fernet`), `python-dotenv`. `keyring` is optional: import it lazily inside a function,
  catch `ImportError` and any `Exception` from it, and don't add it to the dependencies. The Raspberry Pi has no
  keyring, so the key-file path is a first-class path, not a fallback for tests only.
- **Do not name the module `secrets.py`:** it would shadow the stdlib. It is `tradingagents/settings_store.py`.
- **Import cost and cycles:** `tradingagents/__init__.py` runs on every entry point. `settings_store` must import
  only stdlib, `dotenv`, `cryptography` and `tradingagents.default_config._TRADINGAGENTS_HOME` (or compute the same
  path itself, to avoid importing `default_config` before the env is filled, because `DEFAULT_CONFIG` reads
  `TRADINGAGENTS_*` at import time). Check that the store's values are in `os.environ` before `default_config` is
  first imported, or the overlay misses `TRADINGAGENTS_*` values from the store. Computing the home path locally
  (`os.path.join(os.path.expanduser("~"), ".tradingagents")`) is the safe choice.
- **Atomic writes:** follow `tradingagents/llm_clients/chatgpt_auth.py::_write` (temp file with `uuid` suffix, `os.open`
  with `O_EXCL` and `0o600`, `os.replace`, unlink the temp file on failure). `tradingagents/dataflows/vendors/tcbs.py`
  keeps its auth file at `Path(_TRADINGAGENTS_HOME) / "tcbs-auth.json"`. `dataflows/files.locked(path)` exists for a
  cross-process lock around read-modify-write. Use it for `set_value`/`unset` so the UI and the CLI cannot lose
  each other's write.
- **Store payload:** one Fernet token whose plaintext is a JSON object `{name: value}`, optionally with a
  `schema_version` field, as the records rule in CLAUDE.md asks.
- **Precedence reading of `.env`:** reuse the pattern of `tradingagents/services.py::_dotenv_names`
  (`dotenv_values(find_dotenv(usecwd=True))`). Resolve it at call time, not at import, so tests can change the cwd.
- **Tests:** `tests/conftest.py` blanks every `TRADINGAGENTS_*` variable and points file locations at a temp home
  *before* importing the package (`_blank_settings_overlay`, `_own_file_locations`). Add the settings dir there
  (AC-30). Unit tests use `tmp_path` and `monkeypatch` (`monkeypatch.setenv`/`delenv`, `monkeypatch.chdir`,
  `monkeypatch.setattr` on the module's path attributes and keyring lookup). Sockets are blocked. Run
  `.venv/bin/python -m pytest -q`.
- **Lint:** `uvx ruff check tradingagents cli tests` (CI runs a strict full-repo lint, see commit 252974a).
- **Language rule:** identifiers, docstrings and code comments are in English. The registry's group labels and
  descriptions, and any message a user reads (error and warning texts), are in Vietnamese.
- **External failures degrade:** a store, key or keyring problem warns and start-up continues (CLAUDE.md, "External
  calls degrade, they don't abort").
- **Backups:** `upkeep.backup` doesn't archive the root of `~/.tradingagents`. Keep it that way, and never add
  `settings.key` to a backup next to `settings.enc` (`upkeep._SKIP_NAMES` already skips `tcbs-auth.json` for the
  same reason).
- **Code graph:** after the code change run `.venv/bin/python scripts/codegraph.py` and commit `docs/codegraph/`.
- **User guide:** add the short Vietnamese section to `HUONG_DAN.md` (see Scope).
