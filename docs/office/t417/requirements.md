# t417: follow the session over TCBS's websockets and keep the board, matches, supply and demand by minute

UI: no

## Goal

One process holds TCBS's two websockets through the session and keeps, in `market.db`, the latest state of each
VN30 and held listing plus a per-minute series. Every other process (scan, rank, the analysis of one listing) can then
read live data without opening a connection of its own. Lost data stays visibly missing: nothing is interpolated.

## Scope

### Included

- `tradingagents/market_stream.py`: merging records into state, the session loop, the lock, storing and reading.
- New tables in `market.db`.
- The command `tradingagents stream`, and the same loop in the background of `tradingagents ui`, with a setting to turn
  it off there.
- The small changes `tcbs_stream.py` needs: the real snapshot shape, telling a caller the connection is alive, and the
  facts now verified.
- `HUONG_DAN.md`, `CLAUDE.md`, `.env.example`, the code graph.

### Left out

- Making scan, rank or an analysis read this data; any new screen, page element or API route.
- Storing each message, or writing to `ticks` or any other table of `collect`: `collect` stays the full source of matches.
- The REST fallback (`bsa-ext`): both streams were seen open together, so it is dropped.
- The channels `tmh`, `C002S900` and put-through; decoding the binary `s|22` frames.
- Splitting subscriptions into batches; rescaling prices.
- Starting the stream from `tradingagents up`, the Telegram bot or a Pi service of its own; pruning old minutes.

### Decided by the person

- The probe ran before the design (option A); its results below replace the idea's guesses.
- A live run over a whole session is not a condition for finishing. Whatever part of a session is available is run, and
  the report says from when to when, with the command for a full session (AC-46).

### Seen live, 2026-12-29 13:31 to 13:35 (`probe.py both`, `replay`, `many`)

| Point | Seen |
|---|---|
| Two streams, one token | open together for nearly 3 minutes, not cut |
| Listings per subscription | 10, 30, 100 and 711 accepted on both streams (`bp+bi+tm`, `C001`); 30 is enough here |
| Prices | VND on both streams, equal to REST; volumes in shares |
| `C001` | one record per match; `timeSec` is the match's epoch second; carries running totals (`totalTrading`, `buyUpAcc`, `sellDownAcc`) that include that match |
| Earlier part of the session | not sent again, on subscribing or after reconnecting |
| `C002S60` | arrives 0.1 to 0.3 s after each minute; `timeSec` is the start of the minute it describes; a side with no volume can lack its field (`totalBUVol`) |
| Band (`ceilPrice`, `floorPrice`, `refPrice`) | only in the snapshot `s\|38`; no `s\|4` came |
| Snapshot | `{"data": [{"symbol": ..}, ..], "tradingDate": "29/12/2026"}`, one frame for the listings asked (2 were asked), numbers as text; also holds match, book, day totals, foreign trading and room |
| Indices | id 1 is VNINDEX, id 2 is VN30; about every 5 s; VN30 has no ceiling or floor counts; volume and value are running totals |
| Signs of life | the board sends `d\|34\|1` about every 5 s, the history stream `d\|pi` about every 10 s |

Not seen: the opening and closing auctions, the lunch break, the time before 09:00, a holiday, a token expiring while
connected, a snapshot of over 2 listings, held listings outside HOSE.

### Terms

- **Session**: a weekday from 09:00 to 15:00, Hanoi (`rank.session_open`), that is not a holiday (AC-22).
- **Trading minute**: a minute starting from 09:00 to 11:29 or from 13:00 to 14:59, named by its start (`"13:31"`).
- **Alive**: a stream is alive when it is signed in and any frame, control frames included, came in the last 30 seconds.
- **Complete**: a minute is complete for a stream that was signed in, subscribed and alive for the whole of it.

### Contract: tables

Created with `CREATE TABLE IF NOT EXISTS`. Prices and values in VND, volumes in shares, days `YYYY-MM-DD`, minutes
`HH:MM` in Hanoi. An unknown number is NULL, never 0. Column names below are binding; more columns may be added.

| Table | Key | Other columns |
|---|---|---|
| `stream_latest` | `symbol` | `day, price, change, volume_total, value_total, ceiling, floor, reference, bid1_price, bid1_volume` ... `ask3_price, ask3_volume, foreign_buy, foreign_sell, foreign_room, buy_total, sell_total, record_at` |
| `stream_index_latest` | `code` | `day, value, change, change_percent, volume_total, value_total, advances, declines, unchanged, ceilings, floors, record_at` |
| `stream_1m` | `symbol, day, time` | `price, volume, volume_total, buy_volume, sell_volume, buy_total, sell_total, imbalance, foreign_buy, foreign_sell` |
| `stream_index_1m` | `code, day, time` | `value, change, volume_total, value_total, advances, declines, unchanged, ceilings, floors` |

`*_total` and `foreign_*` are the day's running totals; `volume`, `buy_volume`, `sell_volume` are the minute's own.
`record_at` is the time of the last market record of that listing or index. When each stream was last alive is stored
too; where is the planner's choice.

`imbalance` = (bid volumes - ask volumes) / (bid volumes + ask volumes) over the three levels, from -1 to 1.

### Contract: reading functions in `market_stream.py`

Each takes a database path (`str` or `Path`) first and opens the file read-only.

| Function | Returns |
|---|---|
| `latest(db, symbols=None, now=None, max_age=60)` | `{symbol: row}` with `age` and `record_age` in seconds, only rows not older than `max_age` |
| `latest_indices(db, now=None, max_age=60)` | the same for `VNINDEX` and `VN30` |
| `minutes(db, symbol, day)` | the rows of `stream_1m` as dicts, oldest first |
| `index_minutes(db, code, day)` | the rows of `stream_index_1m` as dicts, oldest first |

## Acceptance criteria

### Merging records into state

- AC-1: The real snapshot frame gives each listing in its `data` its band, last match, book, day totals, foreign trading
  and room. A listing asked for but absent from it stays unknown and stops nothing. A snapshot whose `tradingDate` is not
  today is ignored.
- AC-2: `bp`, `bi`, `fe`, `mp`, `C001` and `C002S60` records each update only their own fields of their own listing. A
  `None` field never erases a known value, except that a bid or ask record replaces its three levels as a whole.
- AC-3: Match prices, band prices and book prices are stored as sent, unscaled; one that is 0 or negative is NULL.
- AC-4: `volume_total`, `buy_total` and `sell_total` are TCBS's running totals, never sums made here. The same `C001`
  record received twice changes nothing, and an older record arriving late never lowers a total.
- AC-5: A `C001` or `C002S60` record whose `timeSec` is of another Hanoi day, or missing, is ignored. State of an earlier
  day is dropped when a new session starts.
- AC-6: Index records 1 and 2 update `VNINDEX` and `VN30`; other numbers are ignored. VN30's missing counts are NULL.

### The minute series

- AC-7: Each trading minute gets one row per listing followed and one per index, written between 5 and 15 seconds
  after the minute ends. A record of that minute arriving later updates the same row.
- AC-8: Match records belong to the minute of their `timeSec`, `C002S60` to the minute its `timeSec` starts, board
  records to the minute they were received. Example: `C002S60` with `timeSec` 1798525860, received at 13:32:00, fills
  13:31 on 2026-12-29.
- AC-9: `volume` is how much the running total rose over the minute, its first match included. Example: matches with
  (`totalTrading`, `closeVol`) of (1,000, 200) and (1,300, 300) in one minute give 500.
- AC-10: `buy_volume` and `sell_volume` come from `C002S60`. When one side's field is missing, it is 0. With no
  `C002S60` for a complete minute, both are 0 if the minute had no volume, otherwise NULL.
- AC-11: A complete minute without a match still has a row: `volume` 0 and the price of the last match known. Thus a
  quiet listing differs from lost data.
- AC-12: `price`, `imbalance`, the totals and foreign trading are the state at the end of the minute. `imbalance` is NULL
  when the book is unknown or empty on both sides, and 1 or -1 when only one side is empty.
- AC-13: No rows are written for the lunch break, outside the session, or before anything dated today has arrived.

### Lost connections

- AC-14: A minute that is not complete for the history stream has NULL `volume`, `buy_volume` and `sell_volume`.
  Columns fed by a stream that is not alive at the end of a minute are NULL; when neither is alive, there is no row.
- AC-15: After a reconnect the running totals continue from what TCBS sends, and what was traded while disconnected is in
  no minute's `volume`. Example: total 1,000 at the loss in 10:05, first match after it 5,100 with volume 100 in 10:09
  (reconnected 10:08:30): 10:05 and 10:08 have NULL `volume`, 10:06 and 10:07 have no history values, 10:09 has 100.
- AC-16: Values from before a loss are not presented as current after it. The snapshot is asked for again after every
  sign-in of the board stream, the first included; a listing's fields from a stream are NULL until that stream has sent
  them again.
- AC-17: A stream silent for over 30 seconds, control frames included, is treated as lost and reconnected.
- AC-18: The streams fail separately: with the history stream down, prices, book and indices are still stored, and the
  reverse.
- AC-19: When the client gives up (`VendorUnavailableError` after ten tries), the loop starts it again a minute later, for
  as long as the session lasts. Loss and recovery are each announced once, with the time, not at every try.

### The session

- AC-20: No connection is opened outside the session. Started at 08:00 or on a Saturday, the loop sleeps without any
  websocket and connects at the next session's 09:00; at 15:00 it writes the 14:59 minute, disconnects within 30 seconds
  and sleeps until the next session, without a restart.
- AC-21: Over lunch the connection is kept; if lost, it is reconnected as in the session, so both streams are signed in
  for 13:00 when TCBS answers.
- AC-22: A weekday is taken for a holiday when it is 09:20 or later, the streams have been alive for 5 minutes, and
  nothing dated today has come. The loop then disconnects and sleeps until the next weekday. A lost connection or a
  refused token never makes a day a holiday.
- AC-23: The listings followed are the basket and, when an account is given, the stocks held (`rank.held_codes`), without
  repeats. Both are read again at the start of each session.
- AC-24: If the account cannot be read, the basket is followed, a warning is given, and the account is tried again every 10
  minutes until read. If the basket cannot be read, the last one known to this process (or the held stocks alone) is
  followed and the basket is tried again every minute. Listings found by a later try are added without reconnecting.

### The token

- AC-25: With no token, or one TCBS refuses on either stream, the loop closes both streams, says once that
  `tradingagents login tcbs` is needed, and does not send that token again in the same session.
- AC-26: After the user signs in again, the loop connects with the new token within 30 seconds, without a restart, if
  the session is still open. Waiting for it sends no request to TCBS.
- AC-27: No token, custody code or account number appears in the terminal, the log, the database or the lock file,
  including when an error's text contains one.

### One process at a time

- AC-28: The connection is held under a lock file next to the TCBS sign-in file. A second `tradingagents stream` says in
  Vietnamese that another process already holds the connection, opens none, and exits with code 1.
- AC-29: `tradingagents ui` started while another process holds the lock opens as usual, says so in one line, and tries
  the lock again every 30 seconds; when the other process ends, it connects by itself.
- AC-30: The lock of a process that was killed (`SIGKILL`) can be taken at once, with no file to delete by hand. A test
  shows it with a real child process.
- AC-31: The process keeps the lock while it sleeps outside the session or waits for a sign-in.

### The command and the web server

- AC-32: `tradingagents stream [BASKET] [--portfolio tcbs|FILE]` runs until stopped. The basket is `VN30` by default;
  without `--portfolio` only the basket is followed. It prints in Vietnamese: what it follows, connected, lost,
  recovered, sleeping until when, sign-in needed; never one line per record. An unknown basket exits with code 1.
- AC-33: Ctrl+C ends it within 5 seconds with code 0 and no traceback, also while it sleeps, waits to reconnect or waits
  for a sign-in. Finished minutes are stored, both streams closed and the lock released.
- AC-34: `tradingagents ui` runs the same loop in a daemon thread beside `ScanLoop`, following the basket and the TCBS
  account's holdings, and stops it when the server stops, also when the server fails.
- AC-35: The config key `market_stream` (`TRADINGAGENTS_MARKET_STREAM`, default true) turns it off in `ui`: then no thread
  starts and the lock is not touched. A config without the key counts as off. The command `stream` ignores the setting.
  The variable is in `.env.example` and in the settings registry, checked as a boolean.
- AC-36: Any failure of the stream (at import or start, in the loop, a full disk) leaves the server, `ScanLoop` and the
  other commands working. An unexpected error in the loop is logged and the loop goes on a minute later.

### The database

- AC-37: `collect.connect` and this module both work on a `market.db` made before this task, and leave the schema and rows
  of the existing tables unchanged. Following a session adds no row to `ticks`, `bars_1m` or `collect_runs`.
- AC-38: During the session the latest state is written at least every 5 seconds, in short transactions; none is
  open while waiting for the network.
- AC-39: If the database is locked by another process for 30 seconds, the loop goes on, and every minute that ended
  meanwhile is stored once the lock is gone.
- AC-40: With the stream writing continuously from another connection, a `collect.run` pass on fakes finishes with the
  same rows as without it, `upkeep.backup` gives a copy passing `PRAGMA integrity_check` that contains the new tables,
  and the existing read-only functions of `collect` answer.

### Reading

- AC-41: `age` is the time since the streams feeding the row were last alive, not since the listing last traded: a
  listing whose last record is 10 minutes old, on live streams, is returned with `age` under 60 and `record_age` 600.
- AC-42: A row is left out of `latest` when its board stream's `age` is over `max_age`. When only the history stream is
  too old, the row is returned with `buy_total` and `sell_total` `None`. `max_age=None` returns the last state whatever its
  age, with `age`. After the process dies, `latest` is empty within 60 seconds.
- AC-43: `minutes` returns only the rows of that listing and day; a lost minute is absent or has `None`, never filled in,
  and the docstring says how to tell it from a quiet one. A missing file, a `market.db` without the new tables, or an
  unknown listing gives an empty result and creates no database. A `day` that is not an ISO day raises `ValueError`.

### Documents and checks

- AC-44: The tests use fake clients and clocks, never reach the network and never wait in real time beyond a few seconds.
  They cover AC-1 to AC-43, including lost connections, the lock, lunch, both auctions and an expired token. No test of
  the web UI starts the stream's thread. Sample frames come from the probe's output.
- AC-45: The whole suite passes; `uvx ruff check tradingagents cli tests` reports nothing new; `scripts/codegraph.py
  --check` reports nothing stale.
- AC-46: The stream is run live, read-only for TCBS, against a scratch `market_db_path`, for as much of a session as the
  token and the hour allow. The report states the start and end times, listings followed, minutes stored, gaps, unknown
  and malformed frames, the comparison of a few prices with REST, what stays unverified, and the exact command for a full
  session. If nothing could be run, it says so and why; that does not fail the task.
- AC-47: `HUONG_DAN.md` explains, in Vietnamese: what `stream` keeps, running it alone or with `ui`, turning it off, one
  connection per token (and that the lock does not reach another machine, such as the Pi), signing in again, how gaps
  look, the table names, that this data cannot be rebuilt, and the usual errors.
- AC-48: `CLAUDE.md` lists the command, the module and the verified websocket facts above, with what is still
  unverified. The docstring of `tcbs_stream.py` and the "Live check" section of `docs/office/t414/report.md` say the same:
  `C002S900` stays "not verified" (no message came).

## Decisions made here, with reasons

- **30 seconds of silence means lost** (AC-17): the slowest sign of life seen comes every 10 seconds. The client alone
  would wait forever on a connection that died without closing.
- **The minute's volume includes only what was seen** (AC-9, AC-15): the first match's total less its own volume gives the
  start of the minute, so nothing traded during a gap leaks into it.
- **A quiet minute has a row with volume 0, a lost one does not** (AC-11, AC-14): this is how a gap is visible.
- **Lunch has no rows** (AC-13): nothing trades, and 90 empty rows would look like data.
- **Fields are cleared after a reconnect** (AC-16): an old book shown as fresh is worse than an unknown one.
- **Connecting at 09:00, not before**: `rank.session_open` already defines the session, and what TCBS sends earlier is
  unknown. The first minute is incomplete, which costs little: HOSE matches nothing before 09:15.
- **The lock sits beside the sign-in, not beside `market.db`** (AC-28): the limit is per token, and a run with a scratch
  database must not open a second connection. It is an operating-system lock, so it dies with its process.
- **A refused token is not retried** (AC-25): only a new sign-in, needing an OTP, can help.
- **A missing `market_stream` key counts as off** (AC-35): tests build small configs of their own, and must not start a
  real loop. Real runs always have the key from the default config.
- **`latest` has a default limit of 60 seconds**: room for a 30-second silence and the write interval.
- **Only VNINDEX and VN30**: the two the repository uses (`rank.INDICES`) and the only ids seen.
- **`UI: no`**: the change shows only in terminal text and one more row in the existing settings list.

## Notes for the team

- Python 3.11 or later. Code, docstrings and identifiers in English; text for the user in Vietnamese. Clocks, clients and
  sleeps are passed as parameters, as in `ScanLoop` and `collect.run`.
- Tests: `.venv/bin/python -m pytest -q`. This worktree has no `.venv` of its own: use
  `/Users/nhatminhphan/Desktop/Code/TradingAgents/.venv/bin/python` and make sure the worktree's code is imported.
- The probe's output is in `.office-scratch/live/*.jsonl`, ignored by git: do not commit it. Copy only the few frames
  the tests need.
- `tcbs_stream.decode_board` turns the real snapshot into one `Snapshot` with `symbol=None` and everything in `raw`;
  `request_snapshot` is not repeated after a reconnect, though subscriptions are.
- The client swallows control frames, so a caller cannot yet see that a silent stream is alive, nor when it signed in
  (only `reconnects`). `records()` blocks and must be read all the time, one thread per stream; minutes must be closed by
  the clock, not by the next record.
- The client waits up to 30 seconds between tries in `sleep`, and `close()` does not interrupt it: pass a `sleep` that
  wakes when the loop stops (AC-33).
- `websockets` may be imported only inside `dataflows` (`tests/test_layering.py`).
- `files.locked(path, wait=False)` already gives a non-blocking lock released on the process's death (`flock`, or
  `msvcrt` on Windows). `tests/conftest.py` moves `tcbs.AUTH_FILE` to a temp folder: derive the lock's path from it when it
  is needed, not at import.
- `tcbs.token()` reads the sign-in files at each call and sends no request, but a `TCBS_TOKEN` in the environment wins over
  a new sign-in: the message should say so in that case.
- WAL or the present journal mode is the planner's choice. WAL stays set in the file and affects every reader opening
  with `mode=ro` when the `-shm` file is absent (`collect._read`, `collect.daily_bars`): test that before choosing it.
- `collect` holds no transaction across requests, but `upkeep.backup` reads the whole file at once and can block a writer
  for longer than SQLite's default 5 seconds.
- `cli.ui` is tested with a fake `ScanLoop` and a config holding only `results_dir` (`tests/test_ui_app.py`,
  `tests/test_ui_cf_access_app.py`).
- `tests/conftest.py` sets `rank.hanoi_now` to 2099-01-01 20:00: take the time from it by default. Its `HANOI` is a fixed
  UTC+7; the streams stamp records in UTC.
- `tests/test_tcbs_stream.py` compares the module's numbered docstring with t414's "Live check" section: change both
  together (AC-48). It also scans task files for tokens and account numbers.
- `redact_ids` (`settings_store`) masks identifiers in error text.
