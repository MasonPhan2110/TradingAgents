# t328 — Guarded settings routes in the UI server

## What was built

All changes are in `tradingagents/ui/app.py`, `tradingagents/default_config.py`, `cli/main.py`, `HUONG_DAN.md` (section 3m), `docs/codegraph/` and `tests/test_ui_settings.py`.

- **GET /api/settings (AC-1..AC-8)**: returns groups of every registry entry with `name`, `description`, `secret`, `source` (env/dotenv/store/none) and `is_set`. Secrets show only `settings_store.mask(...)`. Non-secrets show the full value. A blank value gives source `none`. GET is allowed through Cloudflare Access, still masked, and needs neither the guard header nor an `Origin` match.
- **Write guards (AC-9..AC-15)**: PUT and DELETE are refused with 403 on public requests. This includes requests that carry `Cf-Access-Jwt-Assertion` or `Cf-Connecting-IP`, even when `Host` is loopback. The switch is `create_app(settings_remote_writes=False)`. The CLI passes `ui_settings_remote_writes` from `default_config.py`, and the env var `TRADINGAGENTS_UI_SETTINGS_REMOTE_WRITES` turns it on only for `true` or `1`. Writes also need the `X-TradingAgents-Settings: 1` header, and a present `Origin` must match the request host. The guards apply before the name is checked.
- **PUT (AC-16..AC-24)**:
  - Unknown name returns 404, and a bad body returns 400.
  - A key whose source is env or dotenv returns 409 with a Vietnamese message.
  - A value the validator rejects returns 400 with its Vietnamese message.
  - Success returns 200 with `name`, `source`, `is_set`, `value` (masked for secrets) and `restart_required`.
  - The submitted value is never echoed, and the store write goes to the audit log with origin `ui`.
  - `os.environ` is updated on success.
  - An unreadable store returns 503.
- **DELETE (AC-25..AC-29)**: returns 404 for an unknown name. It is idempotent, audited, and removes a stored copy even when the key is env-sourced. It returns 503 if the store is unreadable.
- **restart_required (AC-30)**: true for `TRADINGAGENTS_UI_ALLOWED_HOSTS`, `TRADINGAGENTS_CF_ACCESS_TEAM` and `TRADINGAGENTS_CF_ACCESS_AUD`, false otherwise.
- **Docs (AC-31, AC-32)**: the module docstring no longer says the TCBS login is the one write. `HUONG_DAN.md` section 3m has a Vietnamese paragraph on the routes and the loopback rule. The migrate command mention was removed from the guide because that command does not exist.
- **Tests (AC-33)**: see below.

## Tests

`tests/test_ui_settings.py` has 34 test functions, using FastAPI `TestClient` and the fakes of `tests/test_ui_cf_access_app.py`. They cover masking, no plaintext in GET, 403 without the header, 403 on a foreign Origin, 403 on a public host with a valid Access token, 409 for an env-sourced key, 400 on an invalid value, `os.environ` updated on success, DELETE of an env-sourced key, and the other ACs.

Command: `.venv/bin/python -m pytest -q`
Result: **2394 passed, 2 skipped, 1 deselected**, 24 warnings, in 156.52s. The skips are `langchain_aws` missing and `flock` not installed, and both are unrelated to this change. The warnings are unknown-model warnings from the LLM client tests.

## Open risks

- No separate QC review or Tester step is claimed here. This report is based on the git log, the code and the test output.
- The routes were tested only with `TestClient`. They were not tried against a real Cloudflare tunnel or a browser.
- A write updates `os.environ` only. The `config` dict built at start-up is not re-read, so some settings may need a restart to take effect. Changes to allowed hosts or Cloudflare Access keys are never applied to the running server, and the response says `restart_required: true`.
- There is no UI screen and no CLI migrate command (out of scope). An env or `.env` key must be removed from `.env` by hand before the UI can set it.
- Setting `ui_settings_remote_writes` or the env var to true opens writes to anyone who passes Cloudflare Access. Check that this stays off in production.

## Where it is

Integration branch: `office/t328/main` (based on `office/t327/main`). Nothing was merged into the base branch and nothing was pushed.
