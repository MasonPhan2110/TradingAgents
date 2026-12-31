# CLAUDE.md

TradingAgents (multi-agent LLM trading research) with a Vietnam-market layer on the `vn-market` branch:
VN30 rankings with a buying plan, daily morning and evening routines, a paper account, a risk guard, and
a SQLite warehouse. The user-facing guide is `HUONG_DAN.md` (Vietnamese); update it with every feature.

## Work in progress

The web UI is built in sub-projects with the superpowers workflow. Before continuing it, read `docs/superpowers/HANDOFF.md` (state, conventions, next sub-projects).

## Reading the code

Start from the generated code graph, not whole files:

- `docs/codegraph/MODULES.md`: each module's size, purpose, the internal modules it imports (lazy imports included), and the modules importing it.
- `docs/codegraph/SYMBOLS.md`: each class, method and function with `L<line>` and its arguments. Grep the name, then read only those lines.
- After changing code, run `.venv/bin/python scripts/codegraph.py`. `--check` says whether the graph is stale.

## Commands

```bash
.venv/bin/python -m pytest -q                  # the suite (integration tests are deselected by default)
uvx ruff check tradingagents cli tests         # lint (a few old warnings in screen.py, screen_backtest.py, test_screen.py, test_vnstock_source.py are upstream's)
.venv/bin/python scripts/codegraph.py          # regenerate the code graph
cd ui && npm install && npm run build && npx vitest run   # the web UI (React); its tests
.venv/bin/tradingagents --help                 # the CLI: up, down, status, ui, rank, rank-watch, morning, scan, evening, collect, telegram, paper, executions, db, research-ingest, housekeeping, backup, stream
```

vnstock and vnstock_quant are installed from vnstocks.com's own index (`--extra-index-url https://vnstocks.com/api/packages`) and are not dependencies of the package. PDF research needs the `research` extra (`pdfplumber`: `pypdf` splits Vietnamese words around their diacritics).

## Architecture (Vietnam layer)

1. **Plan, slow (weeks):** `rank.py`. `tradingagents rank VN30 --portfolio tcbs` runs, in order:
   - the screen;
   - macro and sector briefs;
   - the **Market Strategist** (`MarketStance`: exposure now, tranches with `PriceRule`/`BreadthRule` triggers, a cut rule);
   - a card per listing, plus one per holding outside the basket;
   - the committee;
   - the **CIO** (`Pick`: weight, `action` buy/add/hold/trim, `buy_on` tranche, entry zone, stop).

   The ranking is written as JSON in `logs/rankings/`, markdown in `final_reports/VN30_*.md` and HTML in `logs/reports/`.
2. **Days, fast (they never re-plan):** `daily.py`.
   - `morning`: world markets (`global_markets.py`), the press's market views, a review of each holding, deep-analysis suggestions, the day's orders.
   - `evening`: the screen on closes, breadth, the plan's triggers, the account against the plan, the day's executions, re-rank signals.
   - Both write the journal (`logs/journal/<BASKET>/<day>.json`) and `DAILY-<BASKET>-*` reports.
   - `scan.py`, in the session: live quotes against the plan's and the holdings' levels, alerts and re-rank hints; it never changes the plan.
   - `rank.py` reads the shared read-only `money_flow.py` summaries for cards, the committee/CIO brief and basket regime; `daily.py` reads the same closed-session figures for holding reviews and the evening report; `scan.py` reads fresh websocket state with REST fallback and adds only watch-level flow alerts. Money flow is supporting evidence only: it never changes scores, order sizes or the plan.
   - `telegram_bot.py`: the routines over a Telegram chat (`tradingagents telegram`): fixed commands for allowed users only, costly ones confirmed, no order endpoint, free text never reaches a model.
3. **Orders:**
   - `rank.watch`: the plan's triggers.
   - `rank.allocate`: a pick's share of capital, now and per tranche.
   - `rank.rebalance`: orders in round lots and odd lots against a book.
   - `guard.py`: deterministic risk limits on every order, real or paper.
4. **Measuring:**
   - `paper.py`: the paper account, filled on 1-minute bars; odd lots fill behind the main board.
   - `executions.py`: real TCBS fills captured into the journal; odd-lot calibration.
   - `warehouse.py`: a SQLite file derived from the JSON records (`tradingagents db`).
   - `collect.py`: one-minute bars, the whole market's trade tape, each listing's 15-minute supply and demand by investor group (and a month of its ratios), its day summary (foreign trading, room, order book) and the three floors' matched put-through deals in `data/market.db`, a record that cannot be rebuilt (all but the bars and the month of ratios exist only on their day); paced, resumable, read by date (`flow_days`, `day_summaries`, ...).
   - `order_flow.py`: computes dated TCBS order-flow figures for the Market Analyst's `get_order_flow` tool from the stored market data and current-day REST gaps; analysis writes to `market.db` only after the close.
   - `market_stream.py`: `tradingagents stream`, also a background thread of `ui` (`market_stream` setting): one process (lock beside the TCBS sign-in) holds both websockets through the session and keeps the latest state and a per-minute series of the VN30, the holdings and the indices in the `stream_*` tables of `market.db`; a record that cannot be rebuilt, gaps stay empty. Others read it (`latest`, `minutes`, ...) without a connection.
   - `upkeep.py`: housekeeping and backup.
   - `services.py`: `up`, `down`, `status`: DocGraph and the bot apart from any terminal; `down` stops only what `up` started.
   - `ui/` (React) and `tradingagents/ui/` (FastAPI): `tradingagents ui`, read only on 127.0.0.1; `scanloop` has a fast beat of about 5 seconds that reads the latest prices and indices from `market.db`, alongside the slow `scan.run` beat of about 2 minutes for the account, fills and fallback REST prices. The fast beat reads `market.db` only and does not open a websocket; `views` builds each screen from the records, `pnl` computes the account's profit and loss, `results` measures what the AI said against later prices (`measure`: the evidence rules; its file in `<results_dir>/results/` is derived).
5. **Inputs:**
   - Vendors in `dataflows/vendors/`: `tcbs.py` (account, quotes, bars), `tcbs_market.py` (supply and demand, trades, board with foreign room, put-through), `tcbs_stream.py` (the price board's and match history's websockets), `vnstock_source.py` (statements, bars, index bars), `vnstock_quant_engine.py` (indicators and ratios), `vnnews.py` (Vietnamese press RSS and market commentary).
   - `research.py`: broker PDFs, from the inbox or by link, read into notes; cards read their calls, thesis and risks, and what sector reports say of a listing.
   - `memory/docgraph.py`: DocGraph recall.

## Rules the layer keeps

- **LLMs plan; code executes.** Any number that becomes an order is computed by code (`allocate`, `rebalance`) and passes `guard.check`. A model never places an order, and its own figures are not trusted for sizing.
- **Checkable levels.** Ask the model for triggers, stops and zones as structured numbers, alongside their text.
- **Point in time.** A run dated D reads only what was known before D: statements by their filing deadlines, reports and notes by their dates, the index before the session.
- **A live bar is not a close.** Until 15:00 today's bar is a live price (`rank.closed_bars`, `session_open`, `session_closed`): triggers and stops count closes only, and a paper order placed in the session fills only from that minute.
- **Records vs derived.**
  - Journal, paper account, rankings and research notes are the records. Write them with `dataflows/files.write_json` (atomic), keep earlier runs, and stamp `schema_version`.
  - The warehouse is derived: it must be rebuildable from the records (`warehouse.rebuild`).
  - HTML pages and the cache are disposable.
- **Naming.**
  - Daily reports are `DAILY-*`, kept apart from the `VN30_*.md` that the strategist's recall reads.
  - Rankings sort by (as_of, file mtime).
- **Language.** Code, prompts, identifiers and docstrings are in English. CLI labels and reports for the user are in Vietnamese; `daily.vi()` translates the rebalance notes.
- **External calls degrade, they don't abort.** TCBS down, DocGraph down, a missing tier, a quota spent: the routine goes on, warns, and leaves the gap visible.

## Tests

- Unit tests use fakes passed as parameters (`price=`, `minutes=`, `index_bars=`, `llm=`, `rows=`, `fetch_news=`) and never reach the network.
- `tests/conftest.py` blocks sockets and sets `rank.hanoi_now` to a far-off evening (a test of the session sets its own clock). It also isolates `results_dir`, cache, memory log, final reports, research and warehouse in a temp home, and disables vnstock_quant.
- `tests/conftest.py` also points `tcbs.AUTH_FILE` at a temp file and unsets `TCBS_TOKEN`, so no test reads the user's TCBS sign-in.
- Configs built in tests pass their own paths. Code that falls back to a default path must fall back under `results_dir`, never `~/.tradingagents`.
- After a feature, run it once live on real data, read-only, or against a scratch `results_dir` when it would write records.

## External constraints (verified Nov 2026)

- **TCBS Open API:**
  - Tokens last 24 h from sign-in (read from a real token; the developer portal says 8 h), and each login needs a Smart OTP, so there is no unattended login.
  - Every sub-account answers `806003` around midnight (overnight processing).
  - `matching-details` keeps only the current day's trades: capture them during the session (`executions --capture`).
  - No research, no recommendations, no odd-lot board data.
  - The website's report list (`research.LISTING_URL`) answers scripts with Cloudflare's 403 and opens in a real browser; its PDFs download with a plain request. So `evening` skips the list unless given `--reports` (`research.scan_listing`, one try, shows the gap), and a "quét báo cáo" request goes through the user's Chrome and `research-ingest --url`; do not work around the challenge.
  - Market data: 250 bars a call, walked back with `to`; one-minute bars reach about 27 sessions. The tape (`his/paging`, 100 a page) is the current day's only, main board only, undated. The portal asks for under 10 requests a second.
  - `tcbs_market.py`, seen live 2026-12-29 at the lunch break (its docstring has the rest):
    - Units: volumes and room in shares, prices and values in VND, `bup`/`sdp` fractions adding to 1 (both 0: nothing to divide, read as unknown).
    - Dating: `bsa-ext` rows are single minutes with a timestamp `s` carrying the date; their `bms`/`sms` are rolling sums, so windows are built from `bu`/`sd`. The board's `tradingDate` is the session's date. A put-through match has a clock time and no date.
    - The board takes `tickers` joined by commas: 600 answered in one request, 711 refused (HTTP 414). Room can be negative; a row can lack the foreign quantities.
    - Not verified: what the order book holds after the close, and the board's date before 09:00.
  - `tcbs_stream.py` websockets, seen live 2026-12-29 13:31 to 13:35 (its docstring has the rest):
    - Board and history streams open together with one token; TCBS advises one connection per token. One subscription took 10, 30, 100 and 711 symbols.
    - Prices in VND, equal to REST, volumes in shares; never rescale. The earlier part of the session is not sent again, on subscribing or after a reconnect.
    - `C001` is one record per match with `timeSec` and running totals (`totalTrading`, `buyUpAcc`, `sellDownAcc`); `C002S60` arrives just after each minute, `timeSec` its start, and can lack a side with no volume.
    - The band comes only in the snapshot (`s|38`, numbers as text, with `tradingDate`), never as `s|4`. Index 1 is VNINDEX, 2 is VN30; VN30 has no ceiling or floor counts. `tmh` frames are binary.
    - Signs of life: the board about every 5 s, the history stream about every 10 s; 30 s of silence is treated as lost.
    - Not verified: what `C002S900` means (no message came), the auctions, the lunch break, before 09:00, a holiday, a token expiring while connected, a snapshot of over 2 listings, held listings outside HOSE.
- **vnstock Community tier:**
  - Works: 1-minute bars (past days too, prices in thousand VND), index bars, 8 quarters of statements.
  - Paid: `odd_lot()`, `events()`.
  - Removed in 5.0: `company().news()` and `reports()`.
- **vnstock_quant Community tier:** 10 indicators and 10 ratios, 30 computations a day shared.
- **HOSE:**
  - Lots of 100. Odd lots (1–99) trade on their own board in the continuous session only.
  - Price steps: 10 / 50 / 100 VND (under 10,000 / under 50,000 / above).
  - ±7% band, T+2 settlement.

## Git

- Commit only when asked. Split commits by topic, and check that each staged snapshot passes the suite on its own.
- Leave out unrelated local edits, such as the user's own changes under `tradingagents/llm_clients/`.
- End commit messages with the attribution line the session provides.
