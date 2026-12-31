# t425: prices and alerts every 5 seconds from the websocket, apart from the 2-minute scan

UI: yes

## Goal

`tradingagents ui` already receives live prices and indices into `market.db`, but its screens and its stop-loss alerts
only change with the 2-minute scan. This change adds a fast beat of about 5 seconds that reads `market.db`, recomputes
the price and index alerts and pushes them to the open screens. The account, the fills and everything else stay on the
2-minute scan, and a price the websocket cannot give falls back to it, with its time shown honestly.

## Scope

### Included

- A fast beat beside the scan loop of `tradingagents ui`, reading `market.db` only.
- Fast prices, indices and alerts on Hôm nay (which is also the overview), on a listing's chart and in the status line,
  through the existing `/api/events`, `/api/overview`, `/api/chart/{symbol}`, `/api/account` and `/api/status`.
- Alerts shown at once and removed only after 2 minutes of calm.
- The words that say how often and when prices were read.
- Tests, `HUONG_DAN.md`, `CLAUDE.md`, the code graph.

### Left out

- `market_stream.py`'s running loop (only its reading functions may change, if really needed); another websocket.
- Pushing each websocket message to the browser; a setting for the beat; new routes, screens or tables.
- Any change to thresholds, ranking scores, the plan, order sizes; automatic orders; new Telegram messages.
- `tradingagents scan`, Telegram's `/scan` and `scan.run`'s results, including its use of `index_levels`.

### Decided by the person

- **Shown at once, removed late.** An alert appears at the first fast beat that finds it, and goes only when its
  condition has been false for 2 minutes without a break. Price and distance to the stop still change every beat, so the
  row says "Cách mức cắt lỗ…" once the price is back above. A listing may stay in "Cần xem bây giờ" up to 2 minutes longer.
- The fast beat computes only the price and index alerts. Active selling over 30 minutes (`sell_pressure`), foreign
  selling (`foreign_sell`) and dried-up buying (`bid_dry`) stay on the 2-minute scan.
- An index without the websocket, or older than 60 seconds, goes back to the 2-minute beat like a listing.
- The chart updates only the latest price and today's candle; no point is added to the journal.

### Decided here

| # | Decision | Reason |
|---|---|---|
| D1 | The fast beat starts after the day's first successful slow scan | It needs that scan's account, plan and stops. Yesterday's must not be used |
| D2 | It runs 09:00-11:30 and 13:00-15:00 Hanoi, on days with a session | The idea asks for a rest at lunch. The slow scan keeps its own hours (09:00-15:00, lunch included), as today |
| D3 | One failed read of `market.db` does not send a listing to the fallback; an age over 60 seconds does | A lock of a second must not make the words and the source flap |
| D4 | Losing the websocket does not trigger an early slow scan | The idea keeps the 2-minute rhythm. So a lost listing's price can be up to about 3 minutes old, and says so |
| D5 | Removal after 2 minutes applies to what the fast beat serves. For a listing or index on the fallback, the next slow scan decides, as today | With one reading every 2 minutes, "false without a break" cannot be seen |
| D6 | When two levels of one alert overlap (`move` watch and action, `stop` before and after 14:15), only the higher counts | Rising is immediate, falling waits 2 minutes, and one listing never shows the same alert twice |
| D7 | `no_quote` is raised by the slow scan only, and goes as soon as either beat reads a price | "Không đọc được giá" beside a price would be false |
| D8 | The headline follows the same held alerts as the group | Otherwise the headline would flicker while the group stands still |
| D9 | What is due for a listing (`todo`: sell, trim, buy, wait) uses the slow scan's prices, except a buy at or under the plan's stop, which becomes "wait" at once and returns after 2 minutes above | Otherwise the groups below, and "Cần xem bây giờ" for a buy near its stop, would flicker. Stopping a buy must not be late |
| D10 | Re-rank hints (`rerank`), the share of listings up and down and the foreign flow stay on the slow scan | They are hints for the day, not price alerts, and need the whole basket |
| D11 | A change of time alone is not pushed. The status line's time comes from `/api/status`, which the page already reads every 10 seconds | "Nothing changed, nothing pushed", while the time stays true |
| D12 | Today's high and low also keep what the fast beat saw, in memory only | Otherwise a high would appear, then vanish. After a restart it is rebuilt from the journal's points, as today |
| D13 | The account screen also shows the fast prices | It reads the same state and already reloads on each push; two prices for one listing on two screens would be a contradiction |

### Terms

- **Slow scan**: `ScanLoop`'s scan every 2 minutes. **Fast beat**: the new reading every 5 seconds.
- **Followed**: the listings held or in the plan of the latest slow scan, and the indices VNINDEX and VN30.
- **Served by the fast beat**: a followed listing whose latest reading from `market.db` is dated today, has a stream age
  (`board_at`) of at most 60 seconds now, a price that is not damaged, and a reference, ceiling and floor: the rule
  `scan._websocket_state` has today. For an index: dated today, age at most 60 seconds, a value above 0.
- **On the fallback**: any other followed listing or index.
- **Price alerts**: every kind `scan.evaluate` raises except `no_quote`. **Slow-only alerts**: `no_quote`,
  `sell_pressure`, `bid_dry`, `foreign_sell`.

## Acceptance criteria

### The fast beat

- AC-1: In session, with a slow scan done, a listing's price changed in `market.db` is in `/api/overview` and
  `/api/chart/{symbol}` after the next fast beat, 5 seconds later on a fake clock, with no slow scan in between. The
  same holds for the value and change of VNINDEX and VN30.
- AC-2: A price falling to the stop between two slow scans gives an active `stop` alert after the next fast beat, with
  the level and message `scan.evaluate` gives for that price. The same holds for an index crossing a level of the plan.
- AC-3: Two beats never start less than 5 seconds apart. A beat that takes longer than 5 seconds delays the next one;
  missed beats are not made up and never run at the same time.
- AC-4: A fast beat sends 0 network requests (TCBS, vnstock or any other), opens no websocket and calls no model. In 2
  minutes of fast beats, the account and the day's matches are read only by the slow scan, once each.
- AC-5: The slow scan still runs every 2 minutes from 09:00 to 15:00, with the same requests as today.
- AC-6: Before the day's first successful slow scan the fast beat raises no alert and changes no screen (D1). A `ui`
  left running overnight does not use the day before's account, plan, prices or alerts.
- AC-7: Beats run at 09:00:00, 11:29:59, 13:00:00 and 14:59:59 and not at 08:59:59, 11:30:00, 12:59:59 or 15:00:00
  (Hanoi). On a Saturday, a Sunday and a day marked as having no session there is none. When it rests, `market.db` is not
  opened by it.
- AC-8: On a holiday not yet recognised (before 09:20), rows dated an earlier day raise no alert, change no price and
  cause no push.
- AC-9: A fast beat uses the account, plan and stops of the latest successful slow scan. A new stop, holding or plan
  counts from the first beat after the slow scan that read it.
- AC-10: A beat opens `market.db` once at most, read only, and makes at most 2 queries, whatever the number of listings.
  It does not read the minute tables.
- AC-11: An index's change is measured against the previous session's close, as a fraction, as the slow scan's is. For
  the same index value the two sources give the same change to within 0.0001, including when the slow scan's latest daily
  bar is still the previous session's.

### Fallback and honest times

- AC-12: At an age of 60 seconds a listing is served by the fast beat; at 61 seconds it is on the fallback. Likewise when
  it has no row, is dated another day, or lacks a reference, ceiling or floor. The other listings stay on the fast beat.
- AC-13: A listing on the fallback keeps the newest price known, with the time it was read, until the next slow scan
  reads it by REST. Its time never moves forward without a new reading.
- AC-14: When the websocket comes back, the listing is served again at the next fast beat, without a restart.
- AC-15: With `market.db` absent, locked, damaged, or without the stream tables, the fast beat raises nothing to the
  user, ends within 2 seconds, and is tried again at the next beat. The slow scan and the screens work as today.
- AC-16: One failed read leaves a listing served while its last reading is at most 60 seconds old (D3).
- AC-17: The same failure repeated at each beat is logged once, and again only after a recovery or another failure.
- AC-18: An index follows AC-12 to AC-16. With one index on the fallback, the other stays on the fast beat.
- AC-19: A listing's `as_of` in `/api/overview` and `/api/chart/{symbol}` is when its price was read, in Hanoi, not when
  the account was read. A price over 60 seconds old is never given the time of the current beat.

### Alerts: no repeats, no flicker

- AC-20: An alert is active from the first beat that finds its condition true. It stays active until its condition has
  been false at every reading for 2 minutes: still active at 1 min 55 s, not active at 2 min 5 s. One true reading within
  that time starts the 2 minutes again.
- AC-21: A price going from just under to just above the stop at every beat for 10 minutes gives one `stop` entry in the
  journal, and the listing enters "Cần xem bây giờ" once and does not leave it. The same holds around the entry zone's
  edge, the floor, a day's move of 3% and 5%, and an index level.
- AC-22: Each listing, kind and level is recorded as new once a day, as today, whichever finds it first: the fast beat,
  the slow scan, `tradingagents scan` or Telegram. It is not recorded again after a removal and return, nor after `ui`
  restarts in the same day.
- AC-23: When a listing or index goes on the fallback, its alerts stay as they were until the next slow scan, which then
  decides for it as today, without the 2 minutes (D5). Time without readings does not count as calm.
- AC-24: When two levels of one kind overlap for a listing, only the higher is active: a `move` from 4.9% to 5.1% becomes
  `action` at once, and back at 4.9% stays `action` for 2 minutes, then is `watch` (D6).
- AC-25: `no_quote` is never raised by the fast beat, and is not active once a price has been read (D7).
- AC-26: `sell_pressure`, `bid_dry`, `foreign_sell` and the "Thiếu số liệu" line change only with a slow scan. A fast beat
  neither removes nor adds one.
- AC-27: After 14:15 (Hanoi) a stop still crossed becomes level `action` at the next fast beat, without a price change.
- AC-28: Price alerts from the fast beat come from `scan.py`'s own functions. For the same prices, indices, account,
  plan, stops and time, a fast beat and a slow scan raise the same price alerts, with equal levels and messages.
- AC-29: A pick due to be bought whose price reaches the plan's stop is no longer due at the next beat ("wait"), and is
  due again only after 2 minutes above it. While it crosses that level back and forth, it changes group at most once (D9).
- AC-30: Apart from AC-29, `todo` changes only with a slow scan or a change in the records.

### The journal

- AC-31: Fast beats without a new alert write nothing: the journal, the warehouse and `market.db` are unchanged after 24
  beats (2 minutes). `scans.runs`, `scans.points`, `scans.last_at` and `scans.active` change only with a scan.
- AC-32: A new alert found by the fast beat is added once to `scans.alerts`, with the time it was found and the fields a
  scan writes. No other key of the day's record changes.
- AC-33: If that write fails, the alert is still active on the screens. The write is tried again at later beats and ends
  with one entry, with the time it was first found.
- AC-34: When a fast beat and a scan (from `ui`, the CLI or Telegram) write at the same time, no alert, point or run is
  lost or doubled.

### Two beats together

- AC-35: While a slow scan is still running (a request that hangs for 10 minutes), fast beats go on every 5 seconds with
  the account and plan of the last successful scan. A slow scan that fails changes neither their prices nor their alerts.
- AC-36: An exception in a fast beat stops neither later fast beats nor the slow scan, and does not count in the slow
  scan's `failures`.
- AC-37: A slow scan that ends after newer fast beats does not bring back older prices, indices or price alerts: for each
  listing and index the newest reading stays. Its account, fills and slow-only alerts are taken.
- AC-38: A fast beat ending during or just after a slow scan does not undo the scan's account, `last_ok`, `failures` or
  `no_session`.
- AC-39: One answer of `/api/overview`, `/api/account` or `/api/chart/{symbol}` uses one state: price, value, weight,
  day's result, alerts and their times all belong together. The `overview` and `chart` events of one push give the same
  price for the listing.
- AC-40: Stopping `ui` stops both beats, within the time it takes today.

### Pushing to the screens

- AC-41: A fast beat that changes no followed price, index value, active alert or source (fast or fallback) causes no
  SSE event; the existing keepalive goes on. A beat that changes one causes one `overview` event, and one `chart` event
  when the page follows a listing.
- AC-42: A push caused by a fast beat alone does not read again any journal or ranking file that has not changed since
  the last push, with 250 days in the journal.
- AC-43: Today's candle closes at the listing's current price, and its high and low include every price of the day read
  by either beat. They never shrink during the day while `ui` runs. This holds when the candle comes from collected
  minutes as well (source `bars`). The candles of earlier days do not change.
- AC-44: The listing's price line (`points`) stays the journal's, one point per scan.
- AC-45: After 15:00 the screens keep the last price read before 15:00, labelled "giá quét cuối phiên" with its time,
  until the evening record holds the close, as today.
- AC-46: On Hôm nay and the chart, a push leaves in place the open alert list, its filter, the keyboard focus, the scroll,
  and the chart's zoom and picked session. The account screen's what-if figures stay in what-if.
- AC-47: A push that only changes the live price is not announced by a screen reader. Moving to another session on the
  chart still is.

### The words

- AC-48: `/api/status` and `/api/overview` say, in session, whether the fast beat runs, how many followed listings and
  indices it serves out of how many, and the time of its latest good reading. No field sent today is removed or changes
  meaning. A page newer than its server, without these fields, shows today's words.
- AC-49: The status line in session, `HH:MM` being when the prices were read:
  - all served: `Giá đang khớp, cập nhật lúc HH:MM`;
  - some on the fallback: the same, then `, N mã cập nhật mỗi 2 phút` (an index counts as `chỉ số`);
  - none served, lunch included: `Giá đang khớp, quét lúc HH:MM`, as today.
- AC-50: When some followed listings are served and others are not, the row of each listing on the fallback on Hôm nay,
  and its chart's head, show `giá lúc HH:MM`. Listings served do not.
- AC-51: When the slow scan is failing or stale but fast prices are fresh, nothing says the prices are old ("Số cũ" is
  not shown). The banner says the account and fills are old, since when, and that prices still update. When both are old,
  the words are as today.
- AC-52: "Quét giá" on the tasks screen, in session: `Giá mỗi 5 giây, tài khoản mỗi 2 phút, gần nhất HH:MM` when
  listings are served, and `Mỗi 2 phút, gần nhất HH:MM` when none is. Its other states are as today.
- AC-53: Under the chart: `giá cập nhật mỗi 5 giây` when the listing is served, `giá quét mỗi 2 phút` when it is not.
- AC-54: The stale banner and the starting line of `ui` name both beats: the starting line says that prices and alerts
  update about every 5 seconds when the websocket has them, otherwise every 2 minutes, that the account and fills are
  read every 2 minutes, and that no model is called. The command's help text says the same in English.
- AC-55: No text of the interface, `HUONG_DAN.md` or `CLAUDE.md` still says that all prices update only every 2 minutes.
  The new words fit at desktop and phone width (360px), in light and dark.

### Quality and documents

- AC-56: For the same inputs, `tradingagents scan`, Telegram's `/scan` and `scan.run` return, print and record the same as
  before this change. Their existing tests pass unchanged.
- AC-57: Tests with a fake clock cover: the websocket lost then back, some listings without a price, `market.db` locked
  or without tables, a price moving around the stop, both beats overlapping, the number of journal points, lunch, outside
  the session and a holiday. They use fakes and scratch files, no network and no real waiting of 5 seconds or more.
- AC-58: The Python suite passes with `TZ` set to `UTC`, `America/New_York` and `Asia/Ho_Chi_Minh`.
- AC-59: The whole pytest suite, `ruff check .`, and `npm run build` and `npx vitest run` in `ui/` pass.
- AC-60: `HUONG_DAN.md` explains in Vietnamese both beats, the fallback and what the times mean, that an alert stays up to
  2 minutes after the price recovers, and which alerts stay on the 2-minute scan. `CLAUDE.md` describes both beats.
  `scripts/codegraph.py --check` reports the graph up to date.
- AC-61: `docs/office/t425/live-check.md` records a run of the interface on another port than 8700 with fake data in a
  scratch folder: the words of AC-49 to AC-53 seen on the screens, and the measured time of one fast beat and of one push
  with 30 listings and 250 journal days, naming the machine. It says what was not tried on real data or a Raspberry Pi.

## Notes for the team

**While working and testing.** The person's real `ui` runs on port 8700 with a real account. Do not stop it, use that
port, connect to TCBS, or write under `~/.tradingagents`. Running `tradingagents ui` itself would read the real account
and start the websocket: serve `create_app` with fakes and a scratch `results_dir` instead.

**Commands.** `python -m pytest -q`; `ruff check .` (CI lints the whole repository); in `ui/`: `npm ci`, `npm run build`,
`npx vitest run`; `python scripts/codegraph.py`. This worktree has neither `.venv` nor `ui/node_modules`. Code,
docstrings and tests are in English; screens, alerts and `HUONG_DAN.md` in Vietnamese. Python 3.11 to 3.14.

**What the code does today, and where it can trip this change:**

- `rank.watch` and `scan.index_levels` fetch index bars from the network, so the fast beat cannot call them. The scan's
  result does not carry the `Watch`, the held positions or the stops it used: the fast beat needs them handed over, without
  changing what `scan.run` returns to its other callers.
- `ScanLoop.scan_once` holds `_lock` through the whole scan, network included, and copies `state` at its start to replace
  it at its end. A fast beat that waits for that lock, or writes the same object, breaks AC-35, AC-37 or AC-38.
- `LoopState` is replaced whole and read once per request; `/api/events` builds the overview and the chart separately
  (AC-39).
- `market_stream.latest_indices` gives `value`, `change` in points and `change_percent` in percent (1.96 means 1.96%),
  while `scan.evaluate` expects `last` and `change` as a fraction. `prev` in `index_levels` is the bar before the last one,
  which is not the previous session when today's bar is missing (AC-11).
- `latest` and `latest_indices` each open the file, and `scan_state` can read the listings without the minutes (`since`
  left out). `age` is the age of the board's stream, not of the listing's last match.
- The stream writes about every 3 seconds, so a price can reach the screen about 10 seconds after its match. Do not
  promise "5 giây" as a total delay.
- `views.signature` watches `loop.version` and the journal's modification times: a recorded alert also triggers a push.
- `views` takes alerts from the journal and `active` from `scans.active`, prices from `state.result.quotes` and
  `scans.points`, the price stamp from `scans.points`, and a tile's `as_of` from `book_at`. Each needs the fast state.
- `views._recent` reads every journal day at each build. At one build per 5 seconds and open page that is heavy on a
  Raspberry Pi (AC-42).
- `today.ts` (`rowAlert`) hides `buy_under_stop` and `in_zone` unless `todo` is `buy`: AC-29 depends on it.
- `Chart.tsx` keeps its candles on a push and only updates `today`. Its readout is `aria-live="polite"` (AC-47).
- `daily.update_top` reads and writes the day's record under a lock: use it for AC-32 to AC-34.
- Texts to change: `cli/main.py` (`ui`), `ui/src/statusText.ts`, `ui/src/tasksModel.ts`, `ui/src/Chart.tsx`, the docstrings
  of `scanloop.py` and `tradingagents/ui/__init__.py`, and `HUONG_DAN.md` (3d, 3m, "Dòng đầu màn", "Dữ liệu và vận hành").
- `tests/conftest.py` blocks sockets and sets `rank.hanoi_now` to an evening: a test of the session passes its own clock.
  `ScanLoop` already takes `now`, `run`, `read_book` and `matches` as parameters.
