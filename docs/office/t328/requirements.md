# t328 — Guarded settings routes in the UI server

UI: no

## Goal

t327 added `tradingagents/settings_store.py`, an encrypted store for the `.env` keys, but nothing outside Python can
read or change it. This change adds three HTTP routes to the UI server (`tradingagents/ui/app.py`) so a later
settings page can list every setting with its source and a masked value, and store or remove a value. Because
these routes can rewrite API keys, writes are accepted only from the local machine and behind a CSRF check, and a
secret never leaves the server in plaintext.

## Scope

Included:

- `GET /api/settings`, `PUT /api/settings/{name}`, `DELETE /api/settings/{name}` in `create_app`, built on
  `settings_store.SETTINGS`, `GROUPS`, `source`, `mask`, `set_value` and `unset`.
- The write guards: loopback-only writes, a switch to allow writes on public hosts that is off by default, the
  custom-header and `Origin` CSRF check, refusal (409) of keys owned by the environment or `.env`.
- A `restart_required` flag in write responses.
- The updated module docstring of `tradingagents/ui/app.py`.
- `tests/test_ui_settings.py`.
- A short Vietnamese paragraph in `HUONG_DAN.md`, section 3m (web UI), on the routes and the loopback rule, and
  regenerated `docs/codegraph/` (CLAUDE.md asks for both with every feature).

Left out:

- Any React screen or component. The page that uses these routes is a later task.
- A CLI command that migrates `.env` values into the store, or any other CLI settings command.
- Re-reading the in-memory `config` dict that was built at start-up. A write updates `os.environ` only (see AC-23).
- Restarting the server, or applying new allowed hosts or Cloudflare Access keys to the running server.
- Any route that returns a secret's plaintext.
- Changes to `settings_store.py` beyond what the routes strictly need. Its audit log and its validation are reused
  as they are.

## Definitions used below

- **request host**: the `Host` header of the request, lower-cased, port removed (`localhost:8700` → `localhost`,
  `[::1]:8700` → `[::1]`), trailing dot removed.
- **loopback request**: a request whose request host is `127.0.0.1`, `localhost` or `[::1]`, and which carries
  neither a `Cf-Access-Jwt-Assertion` nor a `Cf-Connecting-IP` header. (Those headers are only added by
  Cloudflare; their presence means the request came through the tunnel even if the tunnel rewrote `Host`.)
- **public request**: any request that is not a loopback request. In practice its host is one of the
  `public_hosts` of `create_app` (from `TRADINGAGENTS_UI_ALLOWED_HOSTS`) and it has passed `_AccessGate`.
- **write**: a `PUT` or `DELETE` on `/api/settings/{name}`.
- **guard header**: `X-TradingAgents-Settings: 1` (exactly the value `1`).
- **remote-writes flag**: a new keyword argument of `create_app`, `settings_remote_writes: bool = False`. The CLI
  `ui` command passes `config.get("ui_settings_remote_writes")`; `default_config.py` adds the key
  `"ui_settings_remote_writes": False`, overridable by env var `TRADINGAGENTS_UI_SETTINGS_REMOTE_WRITES` only when
  its value is exactly `true` or `1` (case-insensitive). Any other value, including unset, means off.
- **restart keys**: `TRADINGAGENTS_UI_ALLOWED_HOSTS`, `TRADINGAGENTS_CF_ACCESS_TEAM`, `TRADINGAGENTS_CF_ACCESS_AUD`.
- **the submitted value**: the `value` string in a PUT body.

Error responses use FastAPI's usual body `{"detail": "<message>"}` (`HTTPException`), as the other routes do.

## Acceptance criteria

### GET /api/settings

- AC-1: `GET /api/settings` on a loopback request returns 200 with `{"groups": [...]}`. There is one group object
  per entry of `settings_store.GROUPS`, in that order, each `{"group": <label>, "settings": [...]}`. Every name in
  `settings_store.SETTINGS` appears exactly once, in the group of its `Setting.group`, in registry order.
- AC-2: Each setting object has exactly these keys: `name`, `description`, `secret` (bool), `source` (one of
  `env`, `dotenv`, `store`, `none`, equal to `settings_store.source(name)`), `is_set` (bool, `source != "none"`)
  and `value`.
- AC-3: For a secret setting, `value` is `settings_store.mask(os.environ[name])` when set, and `""` when not set.
  With `OPENAI_API_KEY=sk-test-1234567890abcd` in the environment, its `value` is `"••••abcd"`.
- AC-4: No plaintext in GET: with a known secret value (12 characters or more) set for several secret settings
  (one via env, one via the store), the full response text does not contain any of those values, nor any
  substring of them longer than 4 characters.
- AC-5: For a non-secret setting, `value` is the current `os.environ` value in full (e.g.
  `TRADINGAGENTS_MAX_DEBATE_ROUNDS=3` → `"3"`), or `""` when not set.
- AC-6: A blank environment value (e.g. `OPENAI_API_KEY=` or only spaces) gives `source: "none"`, `is_set: false`
  and `value: ""`.
- AC-7: `GET /api/settings` on a public host with a valid Cloudflare Access JWT returns 200 with the same masked
  content as on loopback. Without a valid JWT it gets `_AccessGate`'s 403 (unchanged behaviour).
- AC-8: `GET` needs neither the guard header nor a matching `Origin`.

### Write guards (checked in this order, before the name, body or value is looked at)

- AC-9: A write on a public request, with the remote-writes flag off (the default), returns 403 with a Vietnamese
  message saying settings can be changed only from the machine itself (127.0.0.1/localhost). This holds even with
  a valid Access JWT, the guard header and a matching `Origin`. The store, `os.environ` and the audit log are
  unchanged.
- AC-10: A write whose request host is `127.0.0.1` or `localhost` but which carries a `Cf-Access-Jwt-Assertion` or
  `Cf-Connecting-IP` header returns 403 like AC-9.
- AC-11: With `settings_remote_writes=True`, a write on a public request that passed `_AccessGate` is not refused
  by AC-9/AC-10; it is then subject to AC-12 onwards like a loopback write.
- AC-12: A write without the guard header, or with the header set to anything other than `1` (e.g. `0`, `true`,
  empty), returns 403. Nothing is written or audited.
- AC-13: A write whose `Origin` header is present and whose host and port (scheme removed) do not equal the
  `Host` header returns 403: e.g. `Host: 127.0.0.1:8700` with `Origin: http://evil.example`, or with
  `Origin: http://127.0.0.1:9999`, or `Origin: null`. Nothing is written or audited.
- AC-14: A write with a matching `Origin` (e.g. `Host: localhost:8700`, `Origin: http://localhost:8700`) or with
  no `Origin` header at all passes this check.
- AC-15: The guards of AC-9 to AC-13 apply to any name, including an unknown one: an unknown name sent without the
  guard header gets 403, not 404.

### PUT /api/settings/{name}

- AC-16: An unknown name (not in `SETTINGS`, e.g. `FOO_BAR`, or a lower-case `openai_api_key`) returns 404 with a
  Vietnamese message. Nothing is written or audited.
- AC-17: A body that is not JSON, not an object, lacks `value`, or has a `value` that is not a string returns 400
  with a Vietnamese message.
- AC-18: When `source(name)` is `env` or `dotenv`, PUT returns 409 with a Vietnamese message that names the
  setting and tells the user to remove it from `.env` (or from the environment) first. It may also mention a
  migrate command only if such a command exists in the CLI at the time. The store, `os.environ` and the audit log
  are unchanged.
- AC-19: A value that `set_value` rejects returns 400 with the `ValueError` message of `set_value` (the
  validator's Vietnamese message). Covered cases: `TRADINGAGENTS_MAX_DEBATE_ROUNDS` = `"abc"`, `OLLAMA_BASE_URL` =
  `"not a url"`, an empty or whitespace-only value, a value containing `\n`.
- AC-20: On success PUT returns 200 with `{"name", "source", "is_set", "value", "restart_required"}`, where
  `source` is `"store"`, `is_set` is true and `value` follows AC-3/AC-5 (masked for a secret).
- AC-21: No echo of the submitted value: for every PUT outcome (200, 400, 403, 404, 409, 503), the response body
  does not contain the submitted value of a secret (a test uses a distinctive value such as
  `sk-SECRET-should-not-leak-123` and checks the raw body), and no log record emitted during the request (pytest
  `caplog`, all loggers, DEBUG level) contains the submitted value.
- AC-22: Every successful PUT appends one line to `settings_store.AUDIT_FILE` with `"name": <name>`,
  `"action": "set"`, `"origin": "ui"`, and no value (calls `set_value(name, value, "ui")`).
- AC-23: After a successful PUT of a setting whose source was `none` or `store`, `os.environ[name]` equals the
  stripped value in the same process, and a following `GET /api/settings` shows `source: "store"` for it.
- AC-24: When the store cannot be read or decrypted (`set_value` raises `RuntimeError`), PUT returns 503 with the
  Vietnamese message from the store, never a 500 with a traceback.

### DELETE /api/settings/{name}

- AC-25: An unknown name returns 404, as AC-16.
- AC-26: A DELETE that passes the guards calls `unset(name, "ui")` and returns 200 with the same shape as AC-20.
  For a setting whose source was `store`, the name is gone from the store and from `os.environ`, and the response
  has `source: "none"`, `is_set: false`.
- AC-27: DELETE of a name that is not in the store returns 200 (idempotent) and still writes an audit line with
  `"action": "unset"`, `"origin": "ui"`.
- AC-28: DELETE of a setting whose source is `env` or `dotenv` returns 200, removes any stored copy, and leaves
  `os.environ` unchanged; the response reports the unchanged `source` (`env`/`dotenv`).
- AC-29: Store unreadable during DELETE returns 503 as AC-24.

### restart_required

- AC-30: A successful PUT or DELETE of one of the restart keys returns `"restart_required": true`; of any other
  setting, `"restart_required": false`.

### Documentation

- AC-31: The module docstring of `tradingagents/ui/app.py` no longer says the TCBS login is the one write. It names
  the settings routes as a write, and says writes are loopback-only by default, need the guard header, and never
  return a secret in plaintext.
- AC-32: `HUONG_DAN.md` section 3m has a Vietnamese paragraph on the settings routes: loopback-only writes, the
  `TRADINGAGENTS_UI_SETTINGS_REMOTE_WRITES` switch (off by default) and the 409 for keys held in `.env`/env.

### Tests

- AC-33: `tests/test_ui_settings.py` exists, uses `fastapi.testclient.TestClient` (with
  `pytest.importorskip("fastapi")` like the other UI tests), and covers at least: masking (AC-3), no plaintext in
  GET (AC-4), 403 without the header (AC-12), 403 on a foreign Origin (AC-13), 403 on a public host with a valid
  Access token (AC-9, reusing `AccessVerifier`, `TEAM`, `AUD`, `KEY`, `NOW`, `jwk`, `token` from
  `tests/test_ui_cf_access.py` as `tests/test_ui_cf_access_app.py` does), 409 for an env-sourced key (AC-18), 400
  on an invalid value (AC-19), the success path updating `os.environ` (AC-23), no echo (AC-21), audit (AC-22) and
  `restart_required` (AC-30).
- AC-34: `.venv/bin/python -m pytest -q` passes as a whole, and `uvx ruff check tradingagents cli tests` reports
  no new warnings.

## Notes for the team

- Python 3, FastAPI/Starlette; routes go inside `create_app` in `tradingagents/ui/app.py`, before the
  `StaticFiles` mount at `/` (a mount registered first would shadow them). Import `settings_store` lazily inside
  the routes or at module top; it has no heavy imports.
- `TrustedHostMiddleware` already rejects unknown hosts with 400, and `_AccessGate` (outermost) already gives 403
  to a public host without a valid JWT and rewrites `Host` to the normalised name. The new loopback rule sits
  inside the route (or a small dependency) and reads the `Host` header from the request.
- `create_app` is called from `cli/main.py` (`ui` command, around line 1278); pass the new flag there. Add the env
  mapping next to `TRADINGAGENTS_UI_ALLOWED_HOSTS` in `tradingagents/default_config.py`. Whether the flag also gets
  a registry entry in `settings_store` is optional; if it does, it must be in group `G_WEB` with a `bool`
  validator, and it counts as a restart key.
- `settings_store.set_value` already validates (raising `ValueError` with messages that never contain the value),
  writes the audit line, and updates `os.environ` only when the source was `store`/`none`. It does **not** refuse
  env/dotenv keys: the route must check `source(name)` before calling it (AC-18). `set_value`/`unset` raise
  `ValueError` for an unknown name; the route must answer 404 before that.
- Never log the request body; do not put the value into exception messages or `HTTPException` details.
- Tests: `tests/conftest.py` already sets `TRADINGAGENTS_SETTINGS_DIR` to a temp dir, but `settings_store` resolves
  its paths at import, so tests must monkeypatch `settings_store.STORE_FILE`, `KEY_FILE`, `AUDIT_FILE`,
  `SETTINGS_DIR`, reset `_key_cache` and `_provided`, and force the fail keyring backend, as
  `tests/test_settings_store.py` does. Use `monkeypatch.setenv`/`delenv` for env-sourced keys, and `chdir` to a
  temp dir (or patch `_dotenv_names`) so the repository's own `.env` does not decide `source`.
- Use `TestClient(app, base_url="http://127.0.0.1")` and set `Host` per request as `test_ui_cf_access_app.py` does.
  Tests never reach the network (sockets are blocked).
- Commands: `.venv/bin/python -m pytest -q`, `uvx ruff check tradingagents cli tests`. User-facing messages are in
  Vietnamese; code, comments and commit messages in English.
