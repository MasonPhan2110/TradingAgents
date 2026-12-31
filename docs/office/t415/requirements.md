# t415: read the rest of TCBS's cash-market REST API (supply and demand, trades, order book, put-through, foreign room)

UI: no

## Goal

TCBS publishes market data the project does not read yet: active buying and selling by investor group, the day's
trades, three levels of the order book with foreign room for a whole basket, and put-through (block) deals. This task
adds one vendor module, `tradingagents/dataflows/vendors/tcbs_market.py`, that reads them and returns clean structured
data for later tasks to store or to show to the agents.

## Scope

### Included

- `tradingagents/dataflows/vendors/tcbs_market.py` with the six functions below.
- `tests/test_tcbs_market.py`, on sample answers.
- One live, read-only run to check units, its findings written in the module's docstrings.

### Left out

- Storing anything, giving it to an agent or the router, a CLI command, any change a user sees.
- Changes to `tcbs.py`, `collect.py` (`collect.tape` stays as it is), `HUONG_DAN.md`, `CLAUDE.md` and
  `docs/codegraph/`. A separate task (`collect-daily-flow`) updates those documents, so the usual "update with every
  feature" and "regenerate the code graph" rules do not apply here.
- The websocket client, bars, futures and account endpoints.

### The functions

These names and fields are the contract for coder and tester. Every function takes a keyword `get=None`; each `ticker`
is any spelling `tcbs.vn_symbol` accepts.

| Function | Request | Returns |
|---|---|---|
| `supply_demand_windows(ticker, window=15, group="all", *, get=None)` | `/nyx/v1/intraday/{code}/bsa-ext` | list of rows: `time` (`t`), `at` (`s`), `buy_volume` (`bu`), `sell_volume` (`sd`), `buy_total` (`bms`), `sell_total` (`sms`), `buy_ratio` (`bup`), `sell_ratio` (`sdp`), `buy_sell_ratio` (`bsr`) |
| `supply_demand_day(ticker, group="all", *, get=None)` | `/nyx/v1/intraday/{code}/bsa` | list of rows: `time`, `buy_ratio`, `sell_ratio`, `buy_sell_ratio` |
| `supply_demand_month(ticker, group="all", *, today=None, get=None)` | `/nyx/v1/intraday/{code}/bsa-month` | list of rows: `date`, `buy_ratio`, `sell_ratio`, `buy_sell_ratio` |
| `trades(ticker, *, get=None)` | `/nyx/v1/intraday/{code}/his/paging` | list of rows: `time` (`t`), `price` (`p`), `volume` (`v`), `side` (`a`), `buy_total` (`ba`), `sell_total` (`sa`), `highlight` (`hl`) |
| `board(basket="VN30", *, get=None)` | `/tartarus/v1/tickerCommons` | dict: `basket`, `trading_date`, `rows` (see AC-15) |
| `put_through(floor="HOSE", *, get=None)` | `/tartarus/v1/putThroughSnaps` | dict: `floor`, `buy_adverts`, `sell_adverts`, `matches` (see AC-22) |

### Decisions

- **`tickerCommons`, not `tickerSnaps`**, for the board: its documentation lists the three levels and it also has the
  average price. The `tickerSnaps` documentation shows the levels only in its sample.
- **`get` is any callable `get(path, params) -> dict`.** The rate-limited client is used by passing
  `collect.Client(...).call`. The vendor module does not import `collect` or `rank`, which sit above the data layer.
- **Ratios are fractions from 0 to 1** (0.65 is 65%). TCBS's documentation calls `bup` a percentage but its sample is
  0.65.
- **`window` is sent as `timeWindow`; `tWindow` is always 15**, the only value TCBS documents for it. The live run
  checks this (AC-30).
- **Rows are oldest first** in every time series.

## Acceptance criteria

### Requests and `get` (all functions)

- AC-1: Without `get`, each function calls `tcbs._get`, looked up when the function is called, so a test that replaces
  `tcbs._get` sees the request. With `get`, only that callable is used and `tcbs._get` is not called.
- AC-2: `get=collect.Client(rate=..., get=fake, sleep=..., clock=...).call` works for every function, and the pages of
  `trades` are paced by it.
- AC-3: `FPT`, `fpt` and `FPT.VN` all request the path with `FPT`.
- AC-4: For a ticker that is not a listed share (`AAPL.US`, an empty string, the index `VNINDEX`, the future
  `VN30F1M`), the four ticker functions raise `NoMarketDataError` and send no request.
- AC-5: `VendorNotConfiguredError`, `VendorUnavailableError` and `collect.Refused` raised by `get` reach the caller
  unchanged. In `trades` this also holds when a later page fails: no partial list is returned.

### Supply and demand

- AC-6: `supply_demand_windows("TCB", 60, "shark")` sends one request with `timeWindow=60`, `tWindow=15` and
  `type=shark`. The defaults send `timeWindow=15`, `tWindow=15`, `type=all`.
- AC-7: `supply_demand_day` sends one request with only `type`; `supply_demand_month` sends one with `timeWindow=1M`
  and `type`.
- AC-8: `group` is one of `sheep`, `wolf`, `shark`, `all`, in any letter case. Any other group, or a `window` other than
  15 or 60, raises `ValueError` naming the allowed values, and no request is sent.
- AC-9: The sample row `{"bu":1000000,"bms":5000000,"bup":0.65,"sd":800000,"sms":3000000,"sdp":0.35,"bsr":1.25,
  "t":"09:15:00","s":1640995200000}` gives the fields of the table with those numbers as floats, `time` `"09:15:00"`,
  and `at` as an ISO 8601 string in Hanoi time from `s` (`"2022-01-01T07:00:00+07:00"`). `s` is read both as
  milliseconds (13 digits) and as seconds (10 digits); missing or unreadable gives `at: None`.
- AC-10: `time` is always `HH:MM:SS` in the supply and demand rows: `"09:15"` from `bsa` becomes `"09:15:00"`.
- AC-11: In `supply_demand_month`, `date` is an ISO date (`YYYY-MM-DD`) in the latest year, this one or the one before,
  that does not put it after `today` (a `date`; by default today's date in Hanoi, whatever the machine's time zone).
  With `today` 2027-01-05: `"29/12"` is 2026-12-29, `"05/01"` is 2027-01-05, and rows sort across New Year with December
  first.
- AC-12: A month row whose `t` is not a real date in either year (`"32/01"`, `"abc"`, missing, `"29/02"` with `today`
  2027-03-10) is dropped with a logged warning; the other rows are returned.

### Trades

- AC-13: `trades` requests `page=0`, `1`, ... with `size=100` until it holds `total` rows or a page is empty, and
  returns them all, oldest first (TCBS serves the newest first). 250 trades take 3 requests; exactly 100 take 1. If
  `total` is missing, a page with fewer than 100 rows is the last.
- AC-14: `side` is `"buy"` for `BU` or `Buy up`, `"sell"` for `SD` or `Sell down` (any letter case), and `None` for
  an empty or unknown value, such as an auction trade. `highlight` is a boolean. If an empty page comes before `total`
  is reached, the rows so far are returned and a warning is logged with both counts.

### Board

- AC-15: `board("VN30")` sends exactly one request, with `index=2` and no `tickers`. Each row has `symbol`, `price`
  (`matchPrice`), `match_volume` (`matchQtty`), `change`, `change_percent`, `reference`, `ceiling`, `floor`, `open`,
  `high`, `low`, `average` (`avg`), `volume` (`totalVol`), `value` (`totalVal`), `foreign_buy`, `foreign_sell`,
  `foreign_room` (`room`), `bids` and `asks`. Rows are sorted by symbol.
- AC-16: `bids` and `asks` (`offerPrice`, `offerQtty`) each hold exactly three `{"price", "volume"}` entries, best level
  first. A missing level is `{"price": None, "volume": None}`. A level with a quantity but a price of 0 or a text such as
  `"ATO"` keeps its volume with `price: None`; one with both 0 is a missing level.
- AC-17: `foreign_room` is a number although TCBS sends text (`"84"` gives `84.0`). `"0"` gives `0.0`, not `None`;
  empty, missing or unreadable gives `None`.
- AC-18: `trading_date` is ISO (`"29/10/2024"` gives `"2024-10-29"`), or `None` when missing or unreadable.
- AC-19: `price`, `open`, `high`, `low` and `average` of 0 (nothing matched yet) are `None`; volumes and values of 0
  stay `0.0`.
- AC-20: Basket names are those of `tcbs.BASKETS`, in any letter case and with or without `-` or `_`, as in
  `tcbs.list_symbols`. An unknown basket raises `ValueError` naming the known ones, without a request.

### Put-through

- AC-21: `put_through` accepts `HOSE`, `HNX` and `UPCOM` in any letter case and sends one request with `floor` 1, 2 or 3.
  These are not the numbers of `tcbs.BASKETS` (HNX is 3 there). Any other name raises `ValueError` without a request.
- AC-22: Rows of `buy_adverts` (`buyAdv`) and `sell_adverts` (`sellAdv`) have `symbol`, `price`, `volume`, `time` and
  `status`; rows of `matches` (`match`) have `symbol`, `price`, `volume`, `value`, `time` and `accumulated_value`. `time`
  and `status` are passed on as TCBS sends them, `None` when missing: the documentation shows two time formats and
  explains neither them nor `status`. Rows keep TCBS's order.
- AC-23: When the answer has the three lists and all are empty (no deals yet), the result has three empty lists and no
  error. One missing list, when another is present, is an empty list.

### Empty and malformed answers

- AC-24: `NoMarketDataError`, naming the ticker, basket or floor asked for, is raised when no usable row is left: an
  answer of `{}` (TCBS's 404), or `data` missing, empty or not a list. For `put_through` it is raised only when none of
  the three lists is present.
- AC-25: A row that is not an object is skipped, and so is a board or put-through row without a symbol; the others are
  returned. A missing or unreadable number is `None`, never 0 and never an exception. Numbers are read with
  `tcbs._number`.
- AC-26: Prices and values are returned in VND and volumes in shares. If the live run shows that a field comes in
  another unit, the module converts it, and the docstring and tests say so.

### Tests and boundaries

- AC-27: `tests/test_tcbs_market.py` covers AC-1 to AC-25 with sample answers, never reaches the network, and marks its
  tests `unit`. The whole suite passes, and `uvx ruff check tradingagents cli tests` reports nothing in the new files.
- AC-28: Compared with the start of the task, only the module, its test and files under `docs/office/t415/` have
  changed.

### Live check

- AC-29: The coder tries the live run once, with GET requests only, paced under 10 a second and with the existing
  sign-in: no login, no OTP. No token or account detail is printed, written or committed. It writes no records.
- AC-30: The docstrings state, for each point below, either what was seen with the date of the run, or "not verified"
  with the reason (such as not signed in, or no deals that day). Nothing is presented as verified without a live answer
  that shows it.
  - `bup` and `sdp`: fraction or percentage, and whether they add up to 1; what `bsr` divides.
  - Whether `timeWindow=60` with `tWindow=15` gives 60-minute rows. If not, the parameters are changed to those that
    do, and AC-6's test follows.
  - Whether `s` is in milliseconds, and `at` shows the same clock time as `t`.
  - Units of `bu`, `sd`, the board's quantities and total value, `room`, and put-through `vol` (does `price` x `vol`
    equal `val`?).
  - Text of `a`, the order of the rows, and the time format and zone of put-through `time`.
- AC-31: The module docstring says that TCBS does not publish the thresholds between `sheep`, `wolf` and `shark`.
- AC-32: The docstring of `trades` says that it covers the current day only, undated; that during the session new
  trades shift the pages, so rows can repeat or be missed; and that a busy listing takes many requests, so callers
  should pass a paced client.

## Notes for the team

- Python 3.11 or later, line length 100. Code and docstrings are in English. Follow the style of `tcbs.py` and
  `tcbs.list_symbols`: plain functions returning dicts.
- Tests: `python -m pytest -q`. This worktree has no `.venv`; if you use the main checkout's, make sure the worktree's
  code is the one imported.
- `tcbs._get` already types failures: no sign-in or 401/403 is `VendorNotConfiguredError`; 429, 5xx and network
  failures are `VendorUnavailableError`; 404 returns `{}`. Do not wrap it again.
- `VendorNotConfiguredError` is also a `ValueError`: a test for bad arguments should check that no request was sent.
- `collect.Client.call` retries, then raises `collect.Refused`, which is not a `VendorError`.
- `rank.hanoi_now` is the project's clock, but vendors define their own `HANOI = timezone(timedelta(hours=7))`
  (`vnnews.py`, `f319.py`). Do the same.
- `tests/conftest.py` blocks sockets and hides the user's TCBS sign-in.
- Documentation: https://developers.tcbs.com.vn, sections 5.1 to 5.8. Fields that only its samples show (`rcp`, `pcp`,
  `color`, `orderId`) are not returned.
