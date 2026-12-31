# t418: money flow and supply/demand for the Market Analyst

UI: no

## Goal

When one listing is analysed (`tradingagents --ticker FPT.VN`), the Market Analyst sees only candles, indicators and a
price snapshot. A new tool, `get_order_flow`, gives it TCBS's money flow and supply/demand, computed by code, so it can
confirm or contradict the trend with exact, dated figures. The same figures are returned as structured data for the later
task `flow-in-routines`.

## Scope

### Included

- `tradingagents/dataflows/order_flow.py`: the computation from `market.db`, the REST part for a run dated today, the
  structured result and its short text.
- Saving what REST returned into `market.db` once the session has closed.
- `get_order_flow` in `agents/tools.py`, through `dataflows/router.py` as an optional category with vendor `tcbs`.
- The Market Analyst's `TOOLS` and prompt.
- The web page's "last collection", so that an analysis is not mistaken for a `collect` pass (AC-29).
- `HUONG_DAN.md`, `CLAUDE.md`, the code graph, tests, one live run.

### Left out

- Using the data in `morning`, `evening`, `scan`, `rank`'s cards or the Telegram bot (task `flow-in-routines`). `rank`'s
  dossiers run the Market Analyst, so they get the tool without further work.
- New screens, new command-line options, new tables of figures, opening a websocket from an analysis.
- Turning flow into an order, a rating or a score. Put-through adverts. The order book of a past day.

### Decided by the person

- **What REST returned is saved to `market.db` when the session has closed** (option B), with `collect`'s own checks of
  day and volume. During the session nothing is saved. If the file is locked by another process the save is skipped and
  the analysis goes on.
- The 5 and 20 session buy ratios are averages of the sessions' ratios, because TCBS's month has ratios without volumes.
- Net flow by group adds only sessions with real volumes, and says how many.
- Foreign flow starts from the first day collected, so it covers few sessions at first.
- On a weekend, a holiday or before the open, figures carry the date of the latest session, never today's.

### Terms

- **Today, now**: Hanoi time, from `rank.hanoi_now`.
- **D**: the date the tool serves, `as_of(curr_date, trade_date)`.
- **Live run**: D is today (or later than today in Hanoi, on a machine in another time zone; it is then read as today).
  **Past run**: D is before today.
- **Session day**: the session the "day" figures belong to. In a live run it is the latest session proven by dated data,
  stored or served; in a past run the latest session known on or before D.
- **In session**: `rank.session_open` is true and TCBS's data is dated today. **Closed**: `rank.session_closed(day)`.
- **Known sessions**: the days up to the session day for which `market.db`, for any listing, or the answers of this call
  hold data. No holiday calendar is used.
- **Active buying / selling**: volume whose aggressor was the buyer / seller. **Buy ratio** = buying / (buying +
  selling), from 0 to 1. **Net** = buying - selling, in shares.
- **Part**: one of the kinds of data in the result (see the contract below).

### Contract: functions in `order_flow.py`

| Function | Does |
|---|---|
| `build(symbol, as_of, *, config=None, now=None, get=None, fetch=True, large_trade_value=200_000_000) -> dict` | the structured result. `config` defaults to `get_config()`, `now` to `rank.hanoi_now()`, `get` to the signed `tcbs._get`. `fetch=False` never sends a request nor writes, even today |
| `render(flow) -> str` | the text for the agent, in English, from the dict alone |
| `get_order_flow(symbol, curr_date) -> str` | what the router calls: `build` then `render` |

The dict can be passed to `json.dumps`. Its keys are `symbol` (bare code), `as_of`, `session_day`, `provisional` (true in
session), `taken_at` (ISO time of the reading in a live run, else `None`), and these parts:

| Part | Holds |
|---|---|
| `active` | `day`: `buy_volume, sell_volume, net_volume, buy_ratio`; `avg_5` and `avg_20`: `buy_ratio` |
| `intraday` | `windows`: per 15 minutes `time, buy_volume, sell_volume, net_volume, buy_ratio, unfinished` |
| `groups` | for each of `sheep`, `wolf`, `shark`: `net_volume` of the day, `net_5`, `net_20` |
| `foreign` | the day's `buy_volume, sell_volume, net_volume`; `net_5`, `net_20`; `sessions`: day and net of the latest 5; `room` |
| `large_trades` | `threshold`, `count, value, buy_value, sell_value, unsided_value, share_of_value`, `largest`: up to 5 trades |
| `price_levels` | the 3 prices with the most volume: `price, volume, share_of_volume` |
| `average_price` | `price` |
| `order_book` | `bids`, `asks` (3 levels of price and volume each), `imbalance` |
| `put_through` | `count, volume, value`, `largest`: up to 5 deals |

Every part, and every figure over several sessions, also holds its day (or `first_day` and `last_day`) and its `source`.
A multi-session figure holds `sessions` (used), `wanted` (5 or 20) and `missing` (known sessions without the listing's
data). A part or figure that cannot be given is `{"missing": "<reason>"}`. Volumes are shares, prices and values VND; an
unknown number is `None`, never 0.

## Acceptance criteria

### Figures

- AC-1: The day's `active` figures are the sums of the `all` group's 15-minute windows. Example: windows of buying 100
  and 300 and selling 200 and 400 give buying 400, selling 600, net -200, buy ratio 0.4. With no volume on either side
  the ratio is `None`.
- AC-2: `avg_5` and `avg_20` are the unweighted means of the `all` group's daily buy ratios over the latest 5 and 20
  known sessions that are closed. A session whose data has volumes uses the ratio of those volumes, otherwise the
  month's ratio. A session without a ratio is left out of the mean and counted in `missing`.
- AC-3: In session, today's figures appear only as the day's. They are never part of a 5 or 20 session figure; from
  15:00 today's session is.
- AC-4: `intraday` lists the session day's 15-minute windows oldest first. A window without data has no row. In session,
  the window containing `now` has `unfinished` true.
- AC-5: `groups` gives each group's net for the day and summed over the latest 5 and 20 closed known sessions, adding
  only sessions with real volumes. With volumes on 3 of the latest 5 sessions, `net_5` has `sessions` 3 and `wanted` 5.
  With none, it is `missing` with a reason, even when ratios exist.
- AC-6: `foreign` nets are in shares, over closed known sessions with both sides known; a session lacking one side is
  not counted. `room` is the latest known up to the session day, with its own day. A room of 0 or a negative room is
  given as it is.
- AC-7: A large trade is one matched trade whose price x volume is strictly over `large_trade_value`: at the default,
  200,000,000 VND exactly is not one and 200,000,100 is. The value is computed, `hl` is not read. A trade without an
  aggressor counts in `unsided_value`, neither bought nor sold. `share_of_value` is over all the day's matched trades.
- AC-8: `price_levels` sums the day's matched volume per price and gives the 3 largest, a tie going to the lower price.
- AC-9: `average_price` is sum(price x volume) / sum(volume) of the day's trades. Without the trades it is the board's
  or the day summary's average, and `source` says which.
- AC-10: `order_book` is given only in session, and dated today. `imbalance` is (bid - ask) / (bid + ask) over the
  volumes of the three levels, from -1 to 1, `None` when both are 0. Outside the session and in every past run the part
  is missing with the reason, even if `day_summary` holds a book.
- AC-11: `put_through` holds the listing's matched deals of the session day. Count 0 is reported only when all three
  floors are known to have answered for that day; otherwise, with no deal found, the part is missing with the reason.

### Which data is read

- AC-12: A past run sends no request of any kind and writes nothing, whatever is missing. A fake `get` that raises when
  called is never called.
- AC-13: Nothing dated after D is in the dict or the text. With data stored for 3, 4 and 5 November and D 2026-11-04, no
  figure uses the 5th and no date after 2026-11-04 appears, today's date included.
- AC-14: A live run uses what `market.db` holds for the session day and asks REST only for the parts not held. After
  15:00 on a weekday, with everything for that listing and day recorded by `collect`, no request is sent. Likewise on a
  Saturday when Friday is complete. An `empty` floor counts as answered.
- AC-15: In session, the book, foreign trading and room come from `stream_latest` when its row is dated today and no
  older than 60 seconds, otherwise from the board by REST. An older row is not used while REST answers.
- AC-16: When the session day has no 15-minute data, stored or served, and `stream_1m` has minutes for it, `active` and
  `intraday` are built from those minutes with source `stream`, and say how many minutes were received. A minute with a
  `NULL` volume is not counted as 0. `groups` stays missing.
- AC-17: The month of ratios is asked again in a live run when any of the latest 20 weekdays before the session day has
  no ratio for the listing, even if a month was fetched for it before.

### Right day, provisional figures

- AC-18: On a Saturday, a Sunday, a weekday holiday (TCBS's rows are dated an earlier day) or a weekday before 09:00,
  `session_day` is the latest session's date, `provisional` is false, and the text says that D had, or has not yet had,
  a session. No figure is dated D.
- AC-19: In session, `provisional` is true and the text states, before the first figure, the time of the reading and
  that these are not the day's final figures. From 15:00 on this notice is absent.
- AC-20: Served data is used only when its day is proven, by the checks `collect` applies (row timestamps, the board's
  trading date, the trades' volume within `VOLUME_TOLERANCE` of that day's minute bars). Data that fails is not used, and
  its part is missing with the reason. One part failing does not affect the others.
- AC-21: Put-through deals served in session are used as today's only if none has a time later than `now` and the list
  is not identical to the floor's latest stored list. On a day without a session, or before the open, they are not used.
  The comparison applies only to a served list with at least one deal. In session, a floor that answers with no deals
  is always `empty`, never `mismatch`, whatever is or is not stored for it, and counts as answered (AC-11, AC-14).
- AC-22: In a past run where nothing is stored for D, the text says so and names the latest session it uses instead.

### Saving

- AC-23: In a live run whose session day is closed when the call starts, what REST returned and passed `collect`'s checks
  is saved in `collect`'s tables and in the form `collect` writes. The same call made the next day as a past run for that
  D gives the same day figures, apart from parts that could not be saved.
- AC-24: A later `collect` pass on that day downloads neither the trades nor the other data already saved as `ok` for
  that listing. An analysis never replaces a better stored result with a worse one, nor removes stored rows.
- AC-25: In session nothing is written: no row, no `collect_runs` record, no file or table created.
- AC-26: Data that fails a check, and put-through deals that cannot be dated, are not saved as data.
- AC-27: If `market.db` is locked, read-only or on a full disk when saving, the result still holds every figure computed
  from REST, no error leaves the tool, nothing is asked of TCBS twice because of it, and a warning is logged. The wait
  for the lock is at most 5 seconds for the whole call.
- AC-28: If `market.db` cannot be read or does not exist, a live run still gives what REST serves.
- AC-29: After an analysis has saved a listing, the web page's last collection (`status` and `tasks`) and its `collect`
  activity still show the last real `collect` pass, or none if there was none. A `collect` pass afterwards shows as
  usual, even if everything it covers was already saved.

### Requests and failures

- AC-30: All requests are GETs. However many calls run at the same time in one process (`rank` analyses several listings
  in parallel), they send together at most 9 requests a second.
- AC-31: A request TCBS throttles or fails is tried at most once more. After a second failure this call sends no further
  request, and it spends at most 5 seconds in all waiting to retry. A refused or missing sign-in is not retried.
- AC-32: When REST fails or the sign-in is missing but stored data exists, the text gives the stored figures and, for each
  missing part, a line with `DATA_UNAVAILABLE` and the reason; for the sign-in it names `tradingagents login tcbs`.
- AC-33: When a Vietnamese listing has nothing at all to give (REST failed or signed out and nothing stored; or a past run
  with nothing stored up to D), the tool returns a text starting with `DATA_UNAVAILABLE`. In the past run the reason is
  that nothing was stored and TCBS serves only the current day; it does not suggest the symbol is invalid.
- AC-34: For a symbol that is not a Vietnamese share, the tool returns `NO_DATA_AVAILABLE` with no request and no read or
  write of `market.db`: another market's suffix (`0700.HK`), a bare code that is not a Vietnamese one (`AAPL`, `NVDA`),
  an index (`VNINDEX`, `^VN30`), a future (`VN30F1M`, `41I1GB000`), crypto (`BTC-USD`).
- AC-35: A share is Vietnamese with a suffix `.VN`, `.HM`, `.HN` or `.UPCOM`, or as a bare code of 3 letters or digits, or
  a bare fund code (`E1VFVN30`, or starting with `FUE`). A bare 3-character code TCBS does not know (`IBM`) gives
  `NO_DATA_AVAILABLE` after at most 2 requests, and nothing is saved.
- AC-36: No exception leaves `get_order_flow`, `collect.Refused`, `sqlite3.Error` and an unexpected answer included, so an
  analysis always goes on. No token or account number appears in a text or log.

### Text for the agent

- AC-37: Every figure in the text has its unit, its day or range of days, and its source, on its line or in its section's
  heading. A multi-session figure says how many sessions it covers, such as "3 of 5 sessions, 2026-12-24 to 2026-12-28".
- AC-38: A missing part is named with its reason. No missing figure is written as 0, blank or `None`.
- AC-39: The text names the groups individuals (`sheep`), mid-sized institutions (`wolf`) and large institutions
  (`shark`), says that TCBS does not publish the thresholds, and that a large order can be split into several matches.
- AC-40: With every part present and a full day of windows, the text is at most 6,000 characters.

### Tool, router, analyst

- AC-41: `router.TOOLS_CATEGORIES` has the category `order_flow` with the tool `get_order_flow`; it is in
  `OPTIONAL_CATEGORIES`; `VENDOR_METHODS` serves it by `tcbs` alone; the default config sets `order_flow` to `tcbs`; the
  HTML report's run details name it "Order flow". A config saved without that category still works.
- AC-42: The model sees neither the symbol nor `trade_date` in the tool's schema. A `curr_date` later than the run's date,
  missing or unreadable is served as the run's date. The tool is added to `DATED_TOOLS` and `INSTRUMENT_TOOLS` in
  `tests/test_tool_date_enforcement.py`.
- AC-43: `get_order_flow` is in the Market Analyst's `TOOLS`, and so in its tool node and its prompt's tool names. No other
  analyst gets it.
- AC-44: The prompt tells the analyst, for a Vietnamese listing: to call the tool once; to use it to confirm or contradict
  the trend; to quote specific figures with their dates; not to treat one session's flow as a trend; to call in-session
  figures provisional; and, when data is unavailable, to say so and carry on without estimating.
- AC-45: The rest of the prompt keeps its meaning: indicators, `get_verified_market_snapshot` as the source of truth for
  prices, the order of the report, `ANALYST_STYLE`, `get_language_instruction()`. The existing tests of prompts, dates and
  i18n pass; lists in them may be extended, assertions are not loosened.
- AC-46: An end-to-end run with fake models on a US listing, and one on a Vietnamese listing with TCBS signed out, both
  complete and produce the market report.

### Documents and checks

- AC-47: `HUONG_DAN.md` says, in Vietnamese: in section 4, what the analyst now reads, that a past date uses only what was
  stored, that in-session figures are provisional, and the extra requests and time (as measured in AC-50, or marked as an
  estimate); in 3i, that an analysis after the close saves its listing, that it does not replace `collect`, and that
  put-through deals cannot be saved on a later day; in section 6, the new data in the table of sources.
- AC-48: `CLAUDE.md` names `order_flow.py`, the tool, and the rule that an analysis writes to `market.db` only after the
  close. `scripts/codegraph.py` has been run and `--check` reports nothing stale.
- AC-49: Tests use fakes and scratch files, never the network, and cover AC-1 to AC-46. The whole suite passes, and
  `uvx ruff check tradingagents cli tests` reports nothing new. If ruff cannot be run, the report says so.
- AC-50: The finished tool is run live, read-only towards TCBS, for one listing with a scratch `market_db_path` and
  `results_dir`, followed by one real analysis of it with the Market Analyst if a model is configured. The report gives
  the text returned, the statuses saved, the number of requests, the time taken, and whether the market report quotes flow
  figures. The day figures are compared with TCBS's own (`supply_demand_day`, the board). What could not be done (signed
  out, wrong hour, no model) is reported as not done, never as passed.

## Decisions made here, with reasons

- **A past run sends no request at all**, not even for the month of ratios, which does cover past days. The rule stays
  simple to check, and the saving chosen by the person fills the store.
- **Stored data first, REST for the gaps** (AC-14). After `collect` has run, an analysis costs no request.
- **Multi-session figures count closed sessions only** (AC-3), because half a session would distort them.
- **Sessions are those known from data, not from a calendar** (AC-2): the project has no holiday calendar, and counting
  weekdays would report holidays as missing. The dates are always printed, so a gap is visible.
- **The buy ratio rather than buying / selling**: it has no division by zero, and it is what the month provides.
- **Foreign flow is in shares**: the board gives quantities, not values, and an estimated value could pass for a real one.
- **"Over 200 million" is strict, and a parameter of `build`**, not a setting or something the model can change.
- **The most traded zone is the 3 busiest prices**, which needs no arbitrary band width.
- **No order book after the close**: the request asks for it in session only, and what TCBS holds after the close was
  never verified.
- **`DATA_UNAVAILABLE`, not `NO_DATA_AVAILABLE`, for a Vietnamese listing with nothing stored** (AC-33): the second tells
  the model that the symbol may be invalid or delisted.
- **Bare codes are narrowed** (AC-35). `tcbs.vn_symbol` accepts `AAPL` as a share, so relying on it would send requests for
  American listings. A bare 3-letter code stays ambiguous, as for the price tools; `FPT` must keep working.
- **An analysis is kept apart from `collect` on the web page** (AC-29). The page takes the newest `ok` record for the last
  collection. One saved listing would make the day look collected, and a day not collected is lost.
- **An empty live floor list is an answer, not an unchanged list** (AC-21). The comparison is there to keep an earlier
  day's deals from passing for today's, and an empty list holds none. `collect._check_deals` also returns `empty` before
  it compares. So "nothing stored" and "a stored empty list" need no telling apart, and `_fetch_live_deals` needs no
  further argument. A test that expects `mismatch` for an empty served list contradicts AC-21 and is to be removed or
  corrected. The figure stays provisional, as every in-session figure (AC-19).
- **One retry instead of `collect`'s 5, 15 and 45 seconds** (AC-31): the analysts wait for this tool.
- **`fetch=False`** is there for `flow-in-routines`, which goes through many listings and may want the store alone.
- **The text is in English**, like all tool output; the report's language is set by `get_language_instruction()`.
- **`UI: no`**: AC-29 keeps what the page shows today and adds nothing to it.

## Notes for the team

- Python 3.11 or later. Code, prompts and docstrings in English, `HUONG_DAN.md` in Vietnamese. Follow the style of
  `collect.py`: plain functions, `get` and `now` as parameters for fakes, short docstrings.
- Tests: `.venv/bin/python -m pytest -q`. This worktree may have no `.venv`: use the main checkout's
  (`/Users/nhatminhphan/Desktop/Code/TradingAgents/.venv/bin/python`) and make sure the worktree's code is imported.
- Reading functions exist: `collect.flow_windows`, `flow_days`, `day_summaries`, `put_through_deals`;
  `market_stream.latest`, `minutes`. They open the file read-only and return nothing when it is absent. `ticks` and
  `bars_1m` have no such function yet. `ticks` has `side` as TCBS sends it (`BU`, `SD` or empty), `tcbs_market.trades` as
  `buy`, `sell` or `None`.
- `collect.connect` creates the file and its tables: do not call it in session or in a past run (AC-12, AC-25).
- The `collect_*` steps download and store together, and commit item by item. AC-27 needs the downloaded data to survive
  a failed write.
- `collect.collect_month` skips a listing once a month is recorded `ok` for it on any day; AC-17 needs more than that.
- `collect.Client` paces one instance, not the process, and its retry waits are a module constant.
- `collect.Refused` is not a `VendorError`: convert it, or the router will not see what kind of failure it was.
- `collect` imports `rank`, which imports the agents; `router.py` is imported by `agents/tools.py`. Import `collect`,
  `rank` and `market_stream` lazily in `order_flow.py`.
- `VendorNotConfiguredError` in an optional category already becomes `DATA_UNAVAILABLE: optional ...` in the router.
- `date_window.is_historical` uses the machine's date, not Hanoi's: decide past or live with `rank.hanoi_now`.
- `tests/conftest.py` sets `rank.hanoi_now` to 2099-01-01 20:00, so every dated test is a past run unless it sets its own
  clock, and it hides the TCBS sign-in.
- `test_a_us_symbol_passes_tcbs_to_yahoo_without_a_request` does not prove its name: the router swallows the fake's
  `AssertionError`. For AC-12 and AC-34, count the calls instead.
- `views._last_collect` and `views._collected` read `collect_runs`; `tests/test_ui_views.py` pins their present results.
- TCBS facts, units and what was never verified (the book after the close, the board's date before 09:00) are in the
  docstring of `tcbs_market.py`. The storing part of `collect` (t416) had not been run live when its report was written,
  so AC-50 may be its first real test: report any `mismatch` or `undated`.
- `market.db` cannot be rebuilt. Never write to the user's file while developing or testing.
