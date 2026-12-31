# t420: money flow and the live board in the ranking, the daily reports and the scan

UI: yes

## Goal

`order_flow.py` (t418) and `market_stream.py` already hold money flow, supply/demand and a live price board, but the
routines that make the plan and the daily warnings do not read them. This change gives those figures to the ranking, to
the holdings review and evening report, and to the in-session scan. It adds information and warnings only: no evidence
yet shows that flow predicts price, so scores, order sizes and the plan do not change.

## Scope

### Included

- `rank.py`: a few flow lines per listing in the card prompt and in the committee/CIO brief; a flow summary of the
  basket for the Market Strategist.
- `daily.py`: flow lines per holding in the morning and evening reviews; a short flow section in the evening report.
- `scan.py`: prices from the websocket's stored state, REST as fallback; three new alerts.
- The missing-data line of a scan in the terminal, in Telegram's `/scan` and on the Hôm nay screen.
- The Hôm nay screen's words and places for the new alerts.
- `HUONG_DAN.md`, `CLAUDE.md`, the code graph, tests, one live run.

### Left out

- Any change to `screen.py`'s scores, `allocate`, `rebalance`, `guard`, the paper account or re-rank signals.
- New requests to TCBS from `rank`, `morning` or `evening` for flow, and running `collect` from them.
- Index levels from the websocket: the plan's triggers are read from daily bars, so indices stay as today.
- New commands, options, settings, tables or screens; tuning the thresholds on history.
- Flow in `evening`'s Telegram summary (the attached report has it).

### Decided by the person

- **Active selling is measured over the latest 30 minutes**, with a minimum volume. If the websocket was cut within
  that time it is not computed, and the scan says the data is missing.
- It is looked at **from about 3% above the stop downwards**, to come before the existing 1% "gần cắt lỗ".
- **Active selling near the stop and dried-up buying near the floor go to "Cần xem bây giờ". Large foreign net selling
  is only in the alert list.**
- Foreign net selling is large from **15% of the listing's matched volume and 10 billion VND**, both, since the open.
  These are estimates, kept as constants in the code.
- A stronger price alert (under the stop, near the floor, ...) stays first; a flow alert does not take its place.
- Each kind of alert is marked new once a day per listing.
- The evening report uses `collect`'s figures if it has run, otherwise the websocket's end-of-session figures, and names
  the source.
- A websocket price older than 60 seconds is old: the scan goes back to REST.

### Decided here

| # | Decision | Reason |
|---|---|---|
| D1 | Selling is dominant from **65%** of active volume, with at least **2 billion VND** of active trading in the window | The conversation left both numbers open. About two sold for one bought; the minimum ignores thin trading. Uncalibrated, constants in the code |
| D2 | "30 minutes" means trading minutes of the continuous session (09:15-11:30, 13:00-14:30); the lunch break is skipped | Auctions have no active side. Without this, every scan from 13:00 to 13:30 would be blind |
| D3 | "Near the floor" for dried-up buying is **within 2%** | The existing "sát sàn" starts at 1%; at 1% the new one would only repeat it |
| D4 | Buying is dried up when the three best bids hold at most **20%** of the volume of the three best asks, and those asks are worth at least **1 billion VND** | Measurable from both sources; the minimum ignores an empty book in a thin listing. Uncalibrated, constants |
| D5 | The new alerts cover every listing held or in the plan, a pick waiting for its tranche included | The idea says "đang giữ hoặc trong kế hoạch" |
| D6 | `rank`, `morning`, `evening` and `scan --review` use **closed sessions only** | "A live bar is not a close". A figure of half a session beside full ones would mislead |
| D7 | Stored flow whose latest session is over **10 calendar days** before the run's day counts as missing | Old flow would be read as current; 10 days leaves room for the Tết break |
| D8 | The websocket's end-of-session figures count only if its stream was alive at or after **14:45** | A stream lost at 11:00 has half a day; ranking it against full days would be wrong |
| D9 | "Strongest" in the evening report is by net value in VND, the ratio shown beside it | Net shares cannot be compared between listings of different prices |
| D10 | In the scan, a listing priced from the websocket has no day's low and high ("-") | The stored state does not hold them; deriving them from minute prices would give wrong figures |

### Terms

- **Flow lines**: the text on one listing's money flow given to a model.
- **Active buying / selling, buy ratio, net**: as in `docs/office/t418/requirements.md`. **Large institutions**: the
  `shark` group.
- **D**: the day a run is for. **Closed session**: `rank.session_closed` is true for it.
- **Latest state**: the listing's row of `stream_latest`. It is **fresh** when its `day` is today, `age` is at most 60
  seconds, and it has reference, ceiling and floor.
- **Window**: the latest 30 trading minutes (D2) in `stream_1m`. It ends at the latest minute whose buying and selling
  are known, which may be at most 3 minutes behind the latest finished one.
- **Stop**: `scan.stop_of`, the stop the scan already uses.

## Acceptance criteria

### Flow lines and the basket's summary

- AC-1: For a listing with stored data, the flow lines give: the latest session's buy ratio with the 5 and 20 session
  averages; large institutions' net for the latest session, 5 and 20 sessions; foreign net for the same; foreign room.
  The figures equal `order_flow.build(symbol, D, fetch=False)`'s for the same closed sessions and stored data.
- AC-2: The flow lines are at most 4 lines and 600 characters per listing. They name the latest session's date, the
  units, and for a multi-session sum how many sessions it really covers when fewer than wanted (3 of 5, for example).
- AC-3: A figure that is unknown is said to be unavailable or left out, never written as 0 or `None`. A foreign room of
  0 or a negative room is given as it is.
- AC-4: The basket's summary is at most 5 lines: how many of the basket's listings have data (28/30, for example), the
  share of them with a buy ratio over 0.5, the net foreign value in VND, and the listings with the largest
  institutional buying and selling. It counts the basket's listings only, not holdings outside it, and only listings
  whose latest session is the basket's latest.
- AC-5: With data stored for 3, 4 and 5 November and D 2026-11-04, no figure or date of the 5th appears in any prompt or
  report. With D today and the session not closed, today's data is not used and the latest closed session is.
- AC-6: Data whose latest session is 10 calendar days before D is used; 11 days before, it is treated as missing (D7).
- AC-7: The flow of the whole basket and the holdings is read once per run. The number of times `market.db` is opened
  for it is the same for 5 listings as for 35, and no HTTP request is sent for it.

### Ranking

- AC-8: `card_prompt` contains the listing's flow lines, for the basket's listings and for holdings outside the basket.
- AC-9: The brief read by the committee and the CIO contains the flow lines of each shortlisted listing and of each
  holding outside the shortlist, next to that listing's other figures.
- AC-10: The Market Strategist's prompt contains the basket's summary, which also appears in the report beside the index
  trend and breadth.
- AC-11: The card, strategist, committee brief and holdings review tell the model that flow is supporting evidence not
  proven to predict price, and that flow alone is not a reason to change a verdict or leave the plan.
- AC-12: With no flow data for one listing, its card prompt is today's plus one line saying so. With none for the whole
  basket, the committee brief is today's plus one line in total, and the report says so once: beside the index trend, or
  under "Not completed" in a run without the stance. The ranking completes.
- AC-13: For the same screen rows, model answers and book, `run_screen`'s scores, the `allocate` shares, the `rebalance`
  orders and `guard`'s decisions are identical with and without flow data.

### Holdings review and evening report

- AC-14: In `morning`, `evening` and `scan --review`, each holding's block in the review prompt contains its flow lines.
  `morning` of D uses sessions before D; `evening` after the close of D includes D.
- AC-15: With no flow data the review prompt is today's plus one line in total, and the review still runs.
- AC-16: The evening report's section "I. Phiên hôm nay" has an entry "Dòng tiền", in Vietnamese, for day D: up to 3
  listings with the largest net active buying and up to 3 with the largest net active selling, each with net value and
  buy ratio; up to 3 with the largest foreign net buying and up to 3 with the largest foreign net selling, each with net
  value. It covers the basket and the holdings. A listing with net buying is never in a selling list, nor the reverse.
- AC-17: Net value is net volume x the listing's closing price of D. A listing without either is left out, and the entry
  says for how many listings there was data.
- AC-18: For each listing, D's figures come from what `collect` stored for D when present, otherwise from the
  websocket's end-of-session running totals of D. The entry names the source: `collect`, websocket, or both with the
  number of listings from each.
- AC-19: Websocket totals are used only if the stream that sends them was alive at or after 14:45 on D: the match
  history for active buying and selling, the price board for foreign trading (D8). A state of another day is never used.
- AC-20: With neither source for D, the entry is one line: no flow data for the day, and to run `collect`. An `evening`
  run before 15:00 gives one line saying the session is not closed. Everything else in the report is as today.
- AC-21: The entry's figures and sources are kept in the day's journal with the evening's record. An older journal
  without them is still read by every screen, report and command that reads it today.

### The scan's prices

- AC-22: In session, a listing with a fresh latest state takes price, reference, ceiling, floor, volume, foreign buying
  and selling, and the order book from it. The values are in VND and shares, unscaled. When no trade has matched yet,
  the price is the reference, as with REST.
- AC-23: When all the basket's listings, the holdings and the picks are fresh, the scan sends no quote request.
- AC-24: At an age of 60 seconds the state is used; at 61 seconds, dated another day, without a reference, ceiling or
  floor, or with no row, that listing comes from REST. Other listings keep their websocket price.
- AC-25: A scan never sends more quote requests than today: one for the basket, plus one per listing outside it that
  needs REST. If any basket listing is not fresh, one basket request covers all of those.
- AC-26: With `market.db` absent, locked or unreadable, or the stream off, the scan is as today, from REST. If REST fails
  too for listings that are not fresh, the fresh ones are still evaluated and the others have the existing "không đọc
  được giá" alert. If no listing at all can be priced, the scan fails as today.
- AC-27: The share of the basket up and down and its foreign net count exactly the basket's listings, whatever the
  source, and never a holding outside it. When the basket's members are not known without a request, the scan asks REST
  for the basket as today.
- AC-28: Websocket data for all listings is read in at most 3 queries per scan, whatever their number.
- AC-29: The scan's journal points, the chart, the account and holiday detection work the same with either source. The
  terminal shows "-" for the day's low and high of a listing priced from the websocket (D10).

### The new alerts

Each has level `watch`, a message in Vietnamese with its numbers, and applies to every listing held or in the plan (D5).
They are raised only when the scan's day is today and the session is open. They call no model.

- AC-30: `sell_pressure`: raised when price <= stop x 1.03, selling / (buying + selling) over the window >= 65%, and
  (buying + selling) x price >= 2 billion VND. Just outside any one limit (3.1% above the stop, 64.9%, 1.99 billion) it
  is not raised. It is also raised under the stop. Without a stop it is never raised.
- AC-31: The window skips the lunch break: at 13:05 it holds the last minutes before 11:30 and those since 13:00. Before
  30 trading minutes have passed (09:45), nothing is raised and nothing is said to be missing. From 14:30 to 15:00 it is
  the last 30 minutes before 14:30.
- AC-32: If any minute of the window is absent, or its buying or selling is unknown, the alert is not computed for that
  listing. A quiet minute (volume 0) is known. No gap is filled in or estimated.
- AC-33: `bid_dry`: raised when price <= floor x 1.02, the three best bids hold at most 20% of the volume of the three
  best asks, and those asks are worth >= 1 billion VND. An empty bid side with enough asks raises it. It is not raised
  before 09:15, during 11:30-13:00, or from 14:30.
- AC-34: `bid_dry` works with the websocket and with REST, without another request. If a side of the book was not
  received (unknown, as opposed to empty), it is not computed.
- AC-35: `foreign_sell`: raised when, since the open, foreign selling - buying >= 15% of the listing's matched volume and
  that net x price >= 10 billion VND. At 14.9% or 9.99 billion it is not raised. It works with either source. Unknown
  foreign figures or a volume of 0 raise nothing.
- AC-36: The existing alerts, their levels, messages and conditions do not change; a listing can have both an existing
  and a new alert. The new kinds add nothing to the re-rank hints (`replan`) and change no plan.
- AC-37: An alert raised by several scans of a day is new, and in the day's list, once per listing and kind. It is no
  longer active once the latest scan does not raise it. A scan with only new `watch` alerts does not ring the bell.
- AC-38: When active selling or the book could not be computed for listings where it applies (price near enough to the
  stop or the floor), the scan gives one line in Vietnamese naming what is missing and up to 3 listings, then how many
  more. The line is in the terminal, in Telegram's `/scan`, in the journal's `scans`, and on the Hôm nay screen. With
  nothing missing there is no line. It is not an alert and is not counted as one.
- AC-39: Without any websocket or flow data, a scan's rows, prices, existing alerts and re-rank hints are the same as
  today's for the same REST quotes. Only AC-38's line, and `bid_dry` and `foreign_sell` from REST, can be added.

### The Hôm nay screen

- AC-40: In session, a listing whose only active alert is `sell_pressure` or `bid_dry` is in "Cần xem bây giờ", counts in
  the headline "Cần xem N mã", and the headline has words for it ("bị bán mạnh gần cắt lỗ", "bên mua cạn gần sàn").
- AC-41: A listing whose only active alert is `foreign_sell` stays in its usual group and is not counted in the headline.
  The alert is in "Xem N cảnh báo hôm nay" and under the filter "Theo dõi", with its message.
- AC-42: When a listing also has an active `stop`, `near_stop`, `floor`, `take_profit`, `ceiling` or `buy_under_stop`
  alert, or any alert of level `action`, that alert is the one on the row and in the headline. `sell_pressure` and
  `bid_dry` come before a `watch` level `move`.
- AC-43: The row has one sentence for each of the two kinds. For `sell_pressure` it says selling dominates over 30
  minutes and gives the distance to the stop from the current price, once in the row.
- AC-44: The line of AC-38 is shown in muted text in the "Cảnh báo" section, in session only, without opening the list.
  An older server or journal without it shows nothing and breaks nothing.
- AC-45: The new alerts show their message, never a raw kind name, in the alert list, on the listing's chart screen and
  in the system screen's activity. The screen is checked at desktop and phone width, in light and dark.

### Quality and documents

- AC-46: Any failure while reading or computing flow (file locked, damaged, a table absent, an unexpected value) leaves
  `rank`, `morning`, `evening` and `scan` to finish as in the missing-data case. No order or routine is stopped by it.
- AC-47: Tests cover each criterion that applies with and without flow data, using fakes and scratch files, never the
  network. The Python suite, `ruff` on changed files, the UI build and `vitest` pass.
- AC-48: A live check is recorded in `docs/office/t420/live-check.md`, with a scratch `results_dir` and read-only towards
  TCBS and the user's `market.db`: a scan priced from the websocket, one priced from REST, an evening flow entry, and one
  card's flow lines. It says how often each new alert was raised. If the market is closed or data is absent, it says
  what could not be checked live and what replaced it; account details are not written.
- AC-49: `HUONG_DAN.md` explains in Vietnamese: the flow figures in the ranking and reports (3b, 3c, 3e); the scan's price
  source, the three alerts with their thresholds and that these are first estimates (3d); where they appear on Hôm nay
  (3m); that `collect` before `evening` gives fuller figures; and what the missing-data line means.
- AC-50: `CLAUDE.md` describes the new inputs of `rank`, `daily` and `scan` and that flow never changes scores, sizes or
  the plan. `scripts/codegraph.py --check` reports the graph up to date.

## Notes for the team

- Python in `.venv`; tests `.venv/bin/python -m pytest -q`; lint `uvx ruff check tradingagents cli tests`; UI in `ui/`
  (React, TypeScript): `npm run build` and `npx vitest run`. Code, prompts and docstrings are in English; CLI, reports,
  alerts and screens in Vietnamese.
- `order_flow.build` reads one listing and opens the file on each call, so looping over it breaks AC-7. Its computing
  functions work on a `_Data` of rows and can be reused. `market_stream.latest` reads all listings in one query;
  `market_stream.minutes` reads one listing, so AC-28 needs a read over several.
- `order_flow.build` treats today in session as provisional and can add `stream_latest`; D6 excludes that here.
- `stream_latest` has no high, low or basket membership. The ranking's JSON has `basket`. `age` is the time since the
  board's stream was last alive, not since the listing last traded; use `age`.
- `stream_latest` keeps only the last state, so for an earlier D it belongs to another day; `stream_1m` has running
  totals by minute. `buy_total` and `sell_total` are None from `latest` when the match history is old, unless
  `max_age=None`.
- `tcbs._get(QUOTES_PATH)` already returns three levels of book with each quote (`tcbs_market._levels` reads them);
  `scan._quote` drops them today.
- Existing tests give `scan.run` a `table=` callable and replace `scan.quotes`; both must keep working, and quotes
  without a book or foreign figures must be accepted.
- `Alert.key` is `symbol:kind:level`, which gives "new once a day" while the level stays `watch`.
- `ui/src/today.ts`: `SAYS` decides what reaches "Cần xem bây giờ", `FIRST` the order within a level, `alertText` the
  sentence, and `planText` leaves out the stop's distance when the alert has said it.
- `holding_inputs` serves `morning`, `evening` and `scan --review`. `scan --review` is the only scan that calls a model;
  the UI's scan loop never does.
- Tests must not reach the network or the user's files: `tests/conftest.py` blocks sockets and sets `hanoi_now` to an
  evening, so session tests set their own clock.
- The CodeGraph index does not hold `market_stream.py` and `order_flow.py`; read those files directly.
