# t416: keep each day's supply and demand, foreign trading, room and put-through deals in market.db

UI: no

## Goal

TCBS serves supply and demand by investor group, foreign trading, foreign room and put-through deals for the current day
only: what is not kept is lost. `tradingagents collect` will keep them in `market.db` beside the minute bars and the
tape, so that later tasks can give the agents a series of sessions instead of today alone.

The data cannot be fetched again, and task t415 saw no real TCBS answer (HTTP 401). So a live check comes first, and
nothing is stored on assumptions.

## Scope

### Included

- The live check of `tcbs_market.py`, with its units and docstrings corrected to what is seen (step 1, blocking).
- `tcbs_market.board` able to read given listings, not only a basket.
- New tables in `market.db`, their collection inside `collect.run`, and read-only reading functions in `collect.py`.
- A month of supply and demand ratios, fetched on each listing's first run.
- `collect --status`, the summaries of the CLI and the Telegram bot, `HUONG_DAN.md` 3i, `CLAUDE.md`, the code graph.

### Left out

- Giving the data to an agent, the router or a report; any new screen or change to the web page.
- Storing put-through adverts (only matched deals), `bsa` (the 15-minute windows contain it), or TCBS's raw answers
  (offered as option A; the person chose to check first instead).
- Changes to `bars_1m`, `ticks`, `collect_runs` columns, or to how bars and the tape are collected.
- A new command-line option, unattended sign-in, scheduled runs.

### Decided by the person

- The live check is the first step. Tables and storing code come after it.
- If TCBS refuses the sign-in, the task stops and reports; no storing code is written.
- Put-through deals are kept for every code of the three floors, not only the listings collected.
- Listings held outside VN30 get foreign trading, room and order book too.
- The month of ratios is fetched by itself on a listing's first run, without an option.

### Terms

- **Session day**: a listing's latest day of minute bars (`collect.latest_day`). The **pass's session day** is the latest
  of these among the listings of the pass.
- **Closed**: `rank.session_closed(day)` is true.

### Contract: tables

Created with `CREATE TABLE IF NOT EXISTS`. Prices and values in VND, volumes in shares, ratios from 0 to 1, days as
`YYYY-MM-DD`, times in Hanoi. An unknown number is NULL, never 0.

| Table | Key | Other columns |
|---|---|---|
| `flow_15m` | `symbol, day, investor_group, time` | `buy_volume, sell_volume, buy_total, sell_total, buy_ratio, sell_ratio, buy_sell_ratio` |
| `flow_ratio_1d` | `symbol, day, investor_group` | `buy_ratio, sell_ratio, buy_sell_ratio, source` (always `bsa-month`) |
| `day_summary` | `symbol, day` | `reference, open, high, low, close, average, volume, value, foreign_buy, foreign_sell, foreign_room`, and `bid1_price, bid1_volume` ... `ask3_price, ask3_volume` |
| `put_through` | `floor, day, seq` | `symbol, price, volume, value, time, accumulated_value` |

### Contract: `collect_runs`

| Kind | `symbol` holds | `day` holds |
|---|---|---|
| `flow_15m` | the listing | its session day |
| `flow_ratio_1d` | the listing | its session day when the month was fetched |
| `day_summary` | the listing | the pass's session day |
| `put_through` | the floor: `HOSE`, `HNX` or `UPCOM` | the pass's session day |

Statuses: `ok`; `partial` (some investor groups had no rows, the others are stored); `empty` (TCBS had nothing);
`undated` (the day could not be established); `mismatch` (dated another day, or the volumes disagree). With `undated`
and `mismatch` nothing is stored, and `detail` says why.

### Contract: reading functions in `collect.py`

Each takes a database path (`str` or `Path`) first. `until` is an ISO day and is included. `days` keeps only the latest
that many days having data.

| Function | Returns, oldest first |
|---|---|
| `flow_windows(db, symbol, until, days=None)` | rows of `flow_15m` as dicts |
| `flow_days(db, symbol, until, days=None)` | one dict per day and group: `day, investor_group, buy_volume, sell_volume, buy_ratio, sell_ratio, source` (AC-29) |
| `day_summaries(db, symbol, until, days=None)` | rows of `day_summary` as dicts |
| `put_through_deals(db, symbol, until, days=None)` | rows of `put_through` for that listing, on any floor, as dicts |
| `flow_coverage(db, until=None, days=10)` | per day, newest first: `day, flow_symbols, summary_symbols, put_through_floors, put_through_deals, ratio_symbols` |

## Acceptance criteria

### Step 1: live check (blocks everything else)

- AC-1: Before any table or storing code is written, the coder runs the functions of `tcbs_market.py` live with the main
  checkout's `.venv` Python and this worktree's code: GET only, under 10 requests a second, no sign-in, no OTP, no write
  to the user's `market.db` or sign-in files. No token or account detail is printed, written or committed.
- AC-2: If TCBS refuses the sign-in (401/403, or no sign-in is stored), the task stops there with verdict `fail`. The
  report tells the person to run `tradingagents login tcbs` and start the task again, best after 15:00 on a trading day.
  The branch then holds no new table, no change to `collect.py` and no docstring claiming a verified point.
- AC-3: Each point below is settled by a live answer, and the module and function docstrings state what was seen with
  the date. The task also stops, with verdict `requirements_issue` and the answer's shape described, if a point cannot
  be settled or if it contradicts the dating rules of AC-10, AC-16 or AC-21:
  - whether `s` gives the session's date, and the same clock time as `t`;
  - units of `bu`, `sd`, `bms`, `sms`, compared with the listing's tape or bars;
  - whether `bup` and `sdp` are fractions, for `bsa-ext` and `bsa-month`;
  - units of the board's volume, value, foreign volumes and room; whether its volume agrees with the day's minute bars
    within `VOLUME_TOLERANCE`; whether `tradingDate` is the session's date;
  - whether the board answers several `tickers` in one request, in which form and up to how many (at least 30 are tried);
  - put-through `price`, `vol` and `val` (does `price` x `vol` equal `val`?), and whether `time` carries a date.
- AC-4: What the order book holds after the close, and points of t415 this task does not use (`timeWindow=60`, the text
  of `a`, the order of the tape), are recorded as seen or "not verified" with the reason; they do not block.
- AC-5: Where a unit differs from the contract, `tcbs_market.py` converts it, with a test on a sample shaped like the
  real answer. The two tests that demand "not verified" and "HTTP 401"
  (`test_each_point_of_the_live_check_is_marked_seen_or_not`, `test_each_function_says_what_was_not_verified_and_why`)
  are changed to match the new docstrings.
- AC-6: `board(tickers=["HDB", "FPT"])` returns the same shape as for a basket, with `basket` `None`, for exactly the
  listings asked that TCBS knows. `board("VN30")` behaves as before. An empty list raises `ValueError` without a request.
  If TCBS limits the listings per request, several requests are made and the rows merged.

### Database

- AC-7: `collect.connect` on a `market.db` made before this task adds the four tables and leaves the schema and rows of
  `bars_1m`, `ticks` and `collect_runs` unchanged. Connecting twice is harmless.
- AC-8: For each listing and day, or floor and day, the rows and the `ok` or `partial` record are replaced whole: when
  a request is refused midway, no part of that item is stored, and what was stored earlier for it stays.

### Supply and demand, 15 minutes

- AC-9: For each listing with bars, a pass makes one request for each of `sheep`, `wolf`, `shark` and `all`
  (`supply_demand_windows`, window 15) and stores their rows under the session day, recording `ok`.
- AC-10: Rows are stored only when every row of the four groups has an `at` whose Hanoi date is the listing's session
  day. Any row dated otherwise gives `mismatch`; any row without `at` gives `undated`. In both cases nothing of that
  listing is stored. Example: bars up to 2026-11-04 and rows dated 2026-11-03 store nothing for either day.
- AC-11: If the `all` group's final `buy_total` + `sell_total` exceeds the session day's bar volume by more than
  `VOLUME_TOLERANCE`, the status is `mismatch` and nothing is stored. A lower total is accepted, since auction trades
  have no aggressor.
- AC-12: When some groups have no rows, the others are stored with status `partial`, and `detail` names the missing
  groups. When none has rows, the status is `empty`.
- AC-13: A pass on a Saturday, or before 09:00 on a Monday, whose rows are dated Friday stores them as Friday's.

### Day summary: foreign trading, room, totals, order book

- AC-14: The listings of a pass with bars, including those held outside the basket, are read together with
  `board(tickers=...)` (one request for 30 listings, if AC-3 finds that TCBS allows it) and stored one row each, `close`
  being the board's last matched price.
- AC-15: The three levels of bids and asks are stored as served. A missing level is NULL and does not change the status.
  `foreign_room` of 0 is stored as 0, an unreadable one as NULL.
- AC-16: A listing's row is stored only when the board's `trading_date` equals the pass's session day, that day is
  closed, and the board's volume agrees with that day's bars within `VOLUME_TOLERANCE`. A listing with no bars on that
  day is stored only when its board volume is 0 or missing. No `trading_date` gives `undated`; any other disagreement
  gives `mismatch`. One listing's disagreement does not affect the others.
- AC-17: Before 09:00 on a Monday, a board stamped Monday with zero volumes stores nothing, for Monday or for Friday.
- AC-18: A listing missing from the board's answer is recorded `empty`.

### Put-through deals

- AC-19: A pass in which at least one listing has bars requests each of the three floors once and stores every matched
  deal, whatever its code, in TCBS's order (`seq` from 0). Adverts are not stored.
- AC-20: A floor that answers with no deals is recorded `empty`; the other floors are stored as usual.
- AC-21: If `time` carries a date, the deals are stored only when all are dated the pass's session day. If it does not,
  they are stored only when that session day is today in Hanoi and closed, and the list differs from the floor's latest
  stored list of an earlier day; an identical non-empty list is `mismatch`. On any other day an undated answer, empty or
  not, is `undated`.

### A month of ratios

- AC-22: On the first pass that has bars for a listing, `supply_demand_month` is requested for the four groups and the
  ratios go to `flow_ratio_1d` with source `bsa-month`. No volume is made up for them. Later passes send no such
  request once it is recorded `ok` for the listing on any day; any other status is tried again.
- AC-23: Only closed days are stored: before 09:00, or with `no_session`, a row dated today is left out unless today is
  closed. Statuses follow AC-12.

### The pass as a whole

- AC-24: Running again on the same day sends no request for items already `ok` and changes none of their rows; items
  with any other status are tried again. A second pass where everything is `ok` requests only bars.
- AC-25: All new requests go through the pass's one `Client`: paced, retried after 5, 15 and 45 seconds, and counted in
  `Result.requests`. When TCBS keeps refusing or the sign-in is lost, the pass stops, `Result.stopped` starts with the
  listing or floor followed by `:`, earlier items stay stored, and the next pass carries on from there.
- AC-26: Whatever `rate` is given (such as `--rate 1000`), `collect.run` sends at most 9 requests a second. The default
  stays 3.
- AC-27: An `empty`, `partial`, `undated` or `mismatch` in the new data never stops the pass nor changes what is stored
  for bars and the tape, and it is logged as a warning (`empty` excepted).
- AC-28: With 30 listings already having their month of ratios, the new data adds 124 requests (120 + 1 + 3), and 244
  on a first pass, if one board request is enough. A test counts them with a fake `get`. The sum of
  `collect_runs.requests` over the new kinds equals the requests made for completed items: a shared board request is
  counted once.

### Reading

- AC-29: `flow_days` returns, for a day with 15-minute rows, the day's volumes (the sums of the windows), ratios computed
  from them, and source `bsa-ext`; for a day with only the month's ratios, those ratios, volumes `None` and source
  `bsa-month`. A day and group present in both appears once, from `bsa-ext`. With no volume at all the ratios are `None`.
- AC-30: No reading function returns anything dated after `until`: with data for 3, 4 and 5 November and `until`
  `2026-11-04`, only the 3rd and 4th come back, and `days=1` gives the 4th alone. The docstrings say that `until`'s own
  data is known only after its close, so a run before that close passes the day before.
- AC-31: The functions open the file read-only. A missing file, a `market.db` without the new tables, or an unknown
  symbol gives an empty list, and neither creates nor changes a file. An `until` that is not an ISO day raises
  `ValueError`.
- AC-32: `flow_coverage` counts a floor in `put_through_floors` when it is `ok` or `empty`, so that "no deals that day"
  (floors 3, deals 0) differs from "not collected" (floors 0). It includes days that have only the month's ratios.

### Callers: CLI, web button, Telegram bot

- AC-33: `collect.run` keeps its parameters, their defaults and its `ValueError` during a session. `Result` keeps its
  fields and their meaning; `statuses`, `tick_rows` and `bars_added` still speak only of the tape and bars. What
  the new data got is in new fields with defaults, including the requests it took.
- AC-34: `run(config, [])` sends no request. In every pass, `progress` gets one `SYMBOL (i/n)` message per listing, in
  increasing `i` with `n` the number of listings; any other message does not have that form (the web page counts them).
- AC-35: The assertions in `tests/test_collect.py`, `tests/test_ui_runner.py`, `tests/test_ui_progress.py`,
  `tests/test_ui_app.py` and `tests/test_ui_views.py` pass unchanged; fakes may be extended to answer the new paths.
- AC-36: The web page's activity counts listings only: after a pass over 2 listings and 3 floors run elsewhere, the
  `collect` item says 2 symbols, not 5. The latest collection still shows the session day.
- AC-37: After a pass, the CLI prints in Vietnamese, for each new kind, how many listings or floors were stored and how
  many were not and why, and how many requests the new data added. The bot's reply has one further line with the same
  counts. The existing lines stay.
- AC-38: `collect --status` sends no request. It keeps its present table and adds a second one from `flow_coverage`: per
  day, listings with supply and demand, listings with foreign trading and room, floors and number of put-through deals,
  and listings with a ratio from the month. On a `market.db` without new data it says so instead of failing.

### Documents and checks

- AC-39: `HUONG_DAN.md` 3i says, in Vietnamese: what is kept, that it must be run on the day, the extra requests and
  time (about 125, some 40 seconds; about 120 more on the first run, corrected to what was measured), the month of
  ratios having no volume, what the new statuses mean, the new table of `--status`, and the new table names.
- AC-40: `CLAUDE.md` names the new data in the `collect.py` line, `tcbs_market.py` among the vendors, and, under TCBS Open
  API, the facts seen live. `scripts/codegraph.py` has been run, `--check` reports nothing stale, and `tcbs_market`
  appears in `docs/codegraph/`.
- AC-41: The tests use fakes, never reach the network and cover AC-5 to AC-38. The whole suite passes, and
  `uvx ruff check tradingagents cli tests` reports nothing new.
- AC-42: After the code is finished, one live pass over 2 or 3 listings writes to a scratch `market_db_path`, never the
  user's, and the report gives its statuses, requests and duration. If the sign-in has expired by then, the report says
  that this pass was not done.

## Decisions made here, with reasons

- **The day must be proven for each kind of data** (AC-10, AC-16, AC-21), since each answer offers different evidence: a
  timestamp, a trading date with a volume, or for put-through perhaps nothing. The put-through rule is the weakest, hence
  the comparison with the last stored list.
- **A point that cannot be settled live also stops the task** (AC-3). The person chose to check before storing; going
  on with an unseen unit would be the assumption they refused.
- **Supply and demand is stored for a listing as a whole**, so a later reader never sees groups of different days.
- **The month of ratios has its own table**, so a ratio is never mistaken for a day with volumes; `flow_days` joins them
  for readers who want one series.
- **`board` by listing, not by basket**: `collect.run` receives listings, not a basket, and those held outside VN30 need
  the same data.
- **The rate is capped at 9** (AC-26): `--rate` accepts anything today, and the request says always under 10.
- **A second status table**: `collect.status()` and its table stay as they are, and one table with every column would
  not fit a terminal.
- **`UI: no`**: the change shows only in terminal text and one line of the bot's reply.

## Notes for the team

- Python 3.11 or later. Code, docstrings and identifiers in English; text for the user in Vietnamese. Follow the style of
  `collect.py`: plain functions, a `get` parameter for fakes, short docstrings.
- Tests: `.venv/bin/python -m pytest -q`. This worktree may have no `.venv`: use the main checkout's
  (`/Users/nhatminhphan/Desktop/Code/TradingAgents/.venv/bin/python`) and make sure the worktree's code is imported. The
  system Python cannot read vnstock's sign-in, which is why t415's check may have failed.
- `collect` must import `tcbs_market` lazily, as it does `tcbs`; `tcbs_market` must not import `collect`.
- `tcbs_market` raises `NoMarketDataError` for an empty answer: that is `empty`, not a refusal. `collect.Refused` passes
  through its functions unchanged.
- `views._last_collect` and `views._collected` read `collect_runs` for every kind with status `ok`; floors would be
  counted as listings there (AC-36).
- `ui/runner.py` shows the text of `Result.stopped` before the first `:`, and `CollectProgress` lists every name in
  `Result.statuses` that is not `ok` or `already` as missing: keep the new kinds out of `statuses`.
- The fake `Tcbs` in `tests/test_collect.py` takes the symbol from `path.split("/")[4]`, which fails on the
  `/tartarus/...` paths: extend it.
- `rank.session_open` is false before 09:00, so a pass may run in the early morning, when TCBS may already have reset
  its day.
- `tests/conftest.py` blocks sockets, sets `rank.hanoi_now` to a far-off evening and hides the sign-in. Take the time
  from `rank.hanoi_now`, never the machine's clock, when deciding a day.
- `upkeep.backup` already includes the whole `market.db`.
