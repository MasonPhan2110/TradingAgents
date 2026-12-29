# t414 — TCBS websocket client: price board, matches, price history, supply and demand

UI: no

## Goal

Give the data layer a client for TCBS's two market-data websockets, so that later work (first the task
`stream-recorder`) can read live quotes, matches and supply/demand as typed records. The client signs in, subscribes,
keeps the connection alive, reconnects within limits, and never leaks the token. A live check settles the facts about
TCBS's server that the recorder's design depends on.

## Scope

Included:

- `tradingagents/dataflows/vendors/tcbs_stream.py`, a library covering two streams:
  - **board**: `wss://openapi.tcbs.com.vn/ws/thesis/v1/stream/normal`
  - **history**: `wss://openapi.tcbs.com.vn/ws/ouranos/v1/stream`
- `websockets` in `dependencies` of `pyproject.toml`.
- `tests/test_tcbs_stream.py`, on fake connections, and the import rule in `tests/test_layering.py`.
- A read-only live check, with its results in the module docstring and in `docs/office/t414/report.md`.

Left out:

- Running in the background, threads, storage, CLI commands, UI, and any use of the client by existing modules.
- The order-status stream `/ws/aither`, any other account or order stream, and the derivatives stream.
- Signing in or refreshing the token. The client only reads `tcbs.token()`.
- Removing duplicates that the server sends again after a reconnect.
- Changes to `HUONG_DAN.md`, `CLAUDE.md` and `docs/codegraph/` (later tasks update them).

Decisions taken where the idea left room:

- **One client object is one connection to one stream.** Using both streams means two independent objects.
- **The client is synchronous and starts no thread.** Keepalives go out while the caller reads records. A caller that
  stops reading for over 15 seconds will be disconnected by the server; the docstring says so.
- **Waits before reconnecting are 1, 2, 4, 8, 16, 30, 30, 30, 30, 30 seconds**: `min(2^n, 30)` with n from 0 to 9.
- **The attempt count returns to zero only when a data frame arrives on the new connection**, not at sign-in, so a
  server that accepts the token and then drops the connection cannot cause an endless loop.
- **Prices are kept as sent**, not rescaled. The docstring states the unit, or that it is not verified.
- **`C002S900` is opt-in** and marked unclear until the live check settles it.
- **`TCBS_BASE_URL` does not affect the streams.** The addresses are constants, and a caller may pass another one.

## Acceptance criteria

"Fake" means a connection, clock and wait function passed in by the test. "Data frame" means a frame that yields at
least one record.

### Connecting and signing in

- AC-1: On connecting, the first message sent is exactly `d|a|||` followed by the standard base64 of the token's
  UTF-8 bytes. No subscription is sent before a `d|0|` frame whose JSON has `"success": true` arrives. Subscriptions
  requested earlier are sent right after it.
- AC-2: With `tcbs.token()` returning `None` or an empty string, starting raises `VendorNotConfiguredError` with
  `tcbs.LOGIN_HINT`, and no connection is opened.
- AC-3: A `d|0|` frame with `"success": false`, on the first connection, on a reconnection or later in a session,
  raises `VendorNotConfiguredError` telling the user to run `tradingagents login tcbs`. The connection is closed and
  no further connection is attempted. An HTTP 401 or 403 answer to the websocket handshake does the same.
- AC-4: No `d|0|` answer within 10 seconds counts as a lost connection and follows the reconnect rules (AC-18 on). It
  is not reported as a refused token.
- AC-5: `tcbs.token()` is read again for every connection, so a reconnect uses a token renewed in the meantime.
- AC-6: The real connection is opened with the library's automatic ping turned off (`ping_interval=None`) and accepts
  an incoming message of at least 16 MiB. A test checks the arguments given to the library's `connect`.
- AC-7: An address that does not start with `wss://` raises `ValueError` before connecting or sending the token.

### Subscribing

- AC-8: On the board, these requests send exactly these messages:
  - stocks FPT, VCB with all seven channels: `d|s|tk|bp+bi+tm+mp+op+fe+tmh|FPT,VCB`
  - indices 1, 2: `d|s|si|rt|1,2`
  - put-through on floors 1, 2, 3: `d|s|pt|ptm+ptb+pts|1,2,3`
  - one-time snapshot of TCB, VCB: `d|r|tk||TCB,VCB`

  A subset of the stock channels sends only those channels, in the order the caller gave.
- AC-9: On the history stream, subscribing to all three channels for FPT, VCB sends
  `d|st|C001+C002S60+C002S900|FPT,VCB`, and unsubscribing sends `d|ut|` with the same channel and symbol fields.
  When the caller names no channel, only `C001+C002S60` is sent.
- AC-10: Unsubscribing on the board sends the message TCBS's section 5.2 documents, and a test holds its exact text.
  If that section documents none, the call raises an error saying it is not supported, sends nothing, and the
  docstring says so.
- AC-11: `fpt` and `FPT.VN` are sent as `FPT`, and a symbol repeated in one request is sent once. A symbol that is not
  a stock code (`AAPL.US`, `VNINDEX`, `VN30F1M`, `FP|T`) raises `NoMarketDataError` and nothing is sent.
- AC-12: An empty list of symbols or channels, an unknown channel, or a channel of the other stream raises
  `ValueError` and nothing is sent.

### Keeping the connection alive

- AC-13: Once signed in, the board stream sends `d|p|||` and the history stream sends `d|po`, with never more than
  2 seconds of fake time between two of them while the caller is reading. This holds over 20 seconds without any
  incoming frame, and over 20 seconds with a frame every 0.1 second.
- AC-14: A `d|33|15` frame yields no record, is not counted as a bad frame, and logs a warning.
- AC-15: Silence is not a lost connection: 10 fake minutes without a data frame on an open connection cause no
  reconnect.
- AC-16: Closing the client closes the connection and ends the reading loop without an error or a reconnect. Closing
  twice, or before connecting, is harmless. The connection is also closed when the client is used in a `with` block
  that raises.

### Reconnecting

- AC-17: After a reconnect and a successful sign-in, every subscription still active is sent again. Those
  unsubscribed, and one-time snapshots, are not. Reading continues in the same loop, without an error to the caller.
- AC-18: A connection that cannot be opened, is closed by the server or breaks while reading or sending is retried
  after waits of 1, 2, 4, 8, 16, 30, 30, 30, 30, 30 seconds. After the tenth failed attempt the client raises
  `VendorUnavailableError` and makes no eleventh. The first connection follows the same rule.
- AC-19: A server that accepts the sign-in and then closes before any data frame, every time, also ends in
  `VendorUnavailableError` after ten reconnects.
- AC-20: After a data frame arrives on a new connection, the next loss waits 1 second again and has ten attempts.
- AC-21: The caller can read how many times the client has reconnected, so a recorder can notice a gap.

### Records

- AC-22: Board frames `s|<id>|<JSON>` give a typed record of a kind chosen by the id:

  | Id | Channel | Content |
  |---|---|---|
  | 1 | `bi` | three bid prices and volumes |
  | 2 | `op` | three ask prices and volumes |
  | 3 | `fe` | foreign buying, selling and room |
  | 4 | `bp` | ceiling, floor and reference price |
  | 5 | `mp` | high, low, average and open |
  | 6 | `tm` | match |
  | 22 | `tmh` | a match in the day's history |
  | 8 | `rt` | index |
  | 16, 17 | `ptm`, `ptb`, `pts` | put-through |
  | 38 | snapshot | the one-time snapshot |

  One test per id uses a frame copied from TCBS's documentation or captured live. The test file says which.
- AC-23: History frames `CODE|SYMBOL|{JSON}` give a typed record with the symbol from the frame:
  - `C001`: at least `closePrice`, `closeVol`, `buyUpAcc`, `sellDownAcc`, `bidPrice`, `askPrice` and `action`
  - `C002S60`: at least `totalBUVol`, `totalSDVol`, their cumulative versions and `bsAccRatio`
  - `C002S900`: the same fields, on a record whose meaning is marked unclear unless AC-34 settled it
- AC-24: Every record also carries its stream, its channel id, the time it was received (timezone-aware, from the
  clock passed in) and the decoded JSON as sent, so a field the client does not know is not lost.
- AC-25: `25.5` and `"25.5"` both give the number 25.5. A numeric field that is missing, `null`, `""`, not a number,
  or not finite (`"NaN"`, `"Infinity"`) gives `None`, never 0, and the rest of the record is kept.
- AC-26: A record's symbol is never guessed. When a `tmh` frame names no symbol, the record has the subscribed symbol
  if `tmh` was subscribed for exactly one symbol since that connection opened; otherwise its symbol is `None`.
- AC-27: An `action` other than `BU` or `SD` is kept as sent and does not make the frame bad.
- AC-28: Each of these is skipped and counted, and the next valid frame still gives its record on the same connection:
  an empty message, text without the expected `|` parts, invalid or truncated JSON, JSON of an unexpected type, bytes
  that are not UTF-8, an unknown id or code. The caller can read the counts, with unknown and malformed frames counted
  separately. A `|` inside the JSON does not break a frame, and a frame sent as UTF-8 bytes reads like text.
- AC-29: Other control frames (starting `d|`) give no record and are not counted as bad. One that reports
  `"success": false` for a subscription logs a warning, and reading continues.

### Token safety

- AC-30: With every logger at `DEBUG`, including the `websockets` library's own, neither the token nor its base64 form
  appears in any log record, exception message, formatted traceback (chained exceptions included) or `repr` of the
  client. Tests cover a refused token, a refusal message that repeats the token, a failed connection and a connection
  lost while sending the sign-in.

### Dependency and layering

- AC-31: `pyproject.toml` lists `websockets` in `dependencies` with a minimum version whose synchronous client accepts
  `ping_interval=None`. After `pip install .` without extras, importing
  `tradingagents.dataflows.vendors.tcbs_stream` works and opens no connection.
- AC-32: `tests/test_layering.py` fails if a module of `tradingagents` or `cli` outside `tradingagents/dataflows`
  imports `websockets`.
- AC-33: The whole suite (`python -m pytest -q`) and `ruff check .` pass. No new test needs the network, a token or
  real waiting. `HUONG_DAN.md`, `CLAUDE.md` and `docs/codegraph/` are unchanged.

### Live check

- AC-34: `docs/office/t414/report.md` answers each question below with the date, time, symbols and evidence, or says
  "not verified" and why (no token, outside the session). The module docstring carries the same conclusions.
  1. Is either stream refused or dropped when both are open at once with the same token?
  2. Is `C002S900` foreign trading or 15-minute supply and demand? Compare it with `fe` and with `C002S60`.
  3. How many symbols does one subscription accept? State the largest number tried and whether it worked.
  4. What is the price unit on each stream? Compare with `tcbs.fetch_quote` for the same symbol (VND).
  5. Do `tmh` and `C001` send the earlier part of the session on subscribing, and again after a reconnect?
  6. Do `tmh` frames name their symbol? Is `C001` one record per match or one per minute?
- AC-35: The live check only reads market data, during the session, for a few minutes. It does not sign in again, sends
  no order, and leaves no token, custody code or account number in the report, the tests or the repository.
- AC-36: Each stream works without the other: reading one needs no connection to the other, and a failure of one
  leaves the other's client reading.

## Notes for the team

**Not checked by the analyst**

- The TCBS documentation pages could not be opened while writing this. The protocol above comes from the idea, which
  cites sections 5.2 (`https://developers.tcbs.com.vn/docs/v1.0.0/stock/ws-price-board/`) and 5.10
  (`.../stock/ws-history/`). The board's JSON field names are not in the idea: take them from section 5.2 or from
  frames captured live, never from a guess. A field that neither source explains stays in the decoded JSON only.
- The installed package `vnstock_oapi` describes the same streams (`spec/sources/tcbs/streams.toml`, dated
  2026-10-29). It is a lead for the live check, not proof, and must not become a dependency. It says:
  - `tmh` frames carry no symbol, so it allows one symbol per connection. The idea's example subscribes several;
    hence AC-26.
  - `C001` is one record per match, despite the documented name "1 minute".
  - `C002S900` is supply and demand over 15 minutes, not foreign trading.

**Code to reuse**

- `tradingagents/dataflows/vendors/tcbs.py`: `token()`, `vn_symbol()` (returns code and kind; accept only `stock`),
  `LOGIN_HINT`. Its `_number()` accepts `"nan"` and `"inf"`, so alone it does not meet AC-25.
- `tradingagents/dataflows/errors.py`: use the existing classes; add none. `tcbs._get` shows the convention: raise
  `from None`, naming only the type of the underlying exception.
- `dataflows` must not import from `rank` (`hanoi_now`); take the clock as a parameter.

**`websockets`**

- Version 17.3 is installed in the project's environment; `google-genai` requires `<18`, so avoid a pin that conflicts.
- At `DEBUG` the library logs every frame it sends, the sign-in included (`websockets/protocol.py`), which breaks
  AC-30 unless it is given a logger that does not.
- Its default limit of 1 MiB per message could cut off a long `tmh` replay on every reconnect; hence AC-6.

**Conventions**

- Python 3.11 or later. CI runs 3.11 to 3.14, in UTC and New York time, so tests must not depend on the local zone.
- Code, docstrings and errors in English. Tests: `.venv/bin/python -m pytest -q`; lint: `ruff check .`.
- `tests/conftest.py` blocks sockets, points `tcbs.AUTH_FILE` at a temp file and unsets `TCBS_TOKEN`; tests set
  their own fake token.
- TCBS allows one session per API key and tokens last 24 hours, so a new sign-in would end the user's current one.
- HOSE's continuous sessions run about 09:15–11:30 and 13:00–14:30, Hanoi time, on working days.
