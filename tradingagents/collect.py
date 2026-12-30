"""Market data kept day by day: every listing's one-minute bars and its trade tape.

TCBS serves the tape (each trade's time, price, volume and aggressor) for the current day only and
one-minute bars for a limited past, so history must be collected as it happens. ``tradingagents
collect`` is run once after the close and keeps them in their own SQLite file (``market_db_path``):

- ``bars_1m``: one row per listing and minute, in VND. A run also fills any gap back to what it
  already holds; ``backfill`` walks back as far as TCBS serves.
- ``ticks``: the whole market's trades of the day, on the main board (no odd lots, no identities).
  TCBS's tape carries no date, so it is dated by the listing's latest minute bar and kept only when
  its volume agrees with that day's bars. Otherwise it is recorded as a mismatch and not stored.
- ``collect_runs``: what each pass got for each listing and day, so a pass stopped midway resumes
  where it stopped, and how many requests it took.
- ``flow_15m``, ``flow_ratio_1d``, ``day_summary``, ``put_through``: the day's supply and demand by
  investor group (and a month of its ratios, without volumes), foreign trading, room, totals and order
  book, and the floors' matched block deals. Prices and values in VND, volumes in shares, ratios from 0
  to 1; an unknown number is NULL. ``flow_windows``, ``flow_days``, ``day_summaries``,
  ``put_through_deals`` and ``flow_coverage`` read them up to a given day.

Unlike the warehouse, this cannot be rebuilt: a tape not collected on its day is gone.

Analysis can reuse the checks without opening the store, then save after the close in one transaction.
Its records are marked in ``collect_runs.detail`` until a collection adopts the completed parts.
Analysis only adds bars that connect to the stored history, so collection can still fill gaps.

Requests are paced (three a second by default, TCBS asks for under ten), retried with growing waits,
and a pass stops when TCBS keeps refusing rather than pressing on. A session still trading is not
collected.
"""

from __future__ import annotations

import logging
import re
import sqlite3
import time
from collections.abc import Callable, Iterable
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from tradingagents import rank

logger = logging.getLogger(__name__)

RATE = 3.0                   # requests a second
MAX_RATE = 9.0               # a pass stays under TCBS's ten, whatever rate is asked
RETRY_WAITS = (5, 15, 45)    # seconds before each retry of a refused request
BARS_PER_CALL = 250          # what TCBS serves at most
TICKS_PER_PAGE = 100
MAX_BAR_PAGES = 400          # a limit on walking back through one listing's bars
VOLUME_TOLERANCE = 0.05      # how far the tape's volume may sit from the day's bars

SCHEMA = """
CREATE TABLE IF NOT EXISTS bars_1m (
    symbol TEXT, ts TEXT, day TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL,
    PRIMARY KEY (symbol, ts));
CREATE INDEX IF NOT EXISTS bars_1m_day ON bars_1m (day, symbol);
CREATE TABLE IF NOT EXISTS ticks (
    symbol TEXT, day TEXT, seq INTEGER, time TEXT, price REAL, volume REAL, side TEXT,
    buy_total REAL, sell_total REAL,
    PRIMARY KEY (symbol, day, seq));
CREATE TABLE IF NOT EXISTS collect_runs (
    symbol TEXT, day TEXT, kind TEXT, status TEXT, rows INTEGER, requests INTEGER, detail TEXT, at TEXT,
    PRIMARY KEY (symbol, day, kind));
CREATE TABLE IF NOT EXISTS flow_15m (
    symbol TEXT, day TEXT, investor_group TEXT, time TEXT, buy_volume REAL, sell_volume REAL,
    buy_total REAL, sell_total REAL, buy_ratio REAL, sell_ratio REAL, buy_sell_ratio REAL,
    PRIMARY KEY (symbol, day, investor_group, time));
CREATE TABLE IF NOT EXISTS flow_ratio_1d (
    symbol TEXT, day TEXT, investor_group TEXT, buy_ratio REAL, sell_ratio REAL, buy_sell_ratio REAL, source TEXT,
    PRIMARY KEY (symbol, day, investor_group));
CREATE TABLE IF NOT EXISTS day_summary (
    symbol TEXT, day TEXT, reference REAL, open REAL, high REAL, low REAL, close REAL, average REAL,
    volume REAL, value REAL, foreign_buy REAL, foreign_sell REAL, foreign_room REAL,
    bid1_price REAL, bid1_volume REAL, bid2_price REAL, bid2_volume REAL, bid3_price REAL, bid3_volume REAL,
    ask1_price REAL, ask1_volume REAL, ask2_price REAL, ask2_volume REAL, ask3_price REAL, ask3_volume REAL,
    PRIMARY KEY (symbol, day));
CREATE TABLE IF NOT EXISTS put_through (
    floor TEXT, day TEXT, seq INTEGER, symbol TEXT, price REAL, volume REAL, value REAL, time TEXT,
    accumulated_value REAL,
    PRIMARY KEY (floor, day, seq));
"""

# The kinds of ``collect_runs`` beside bars and the tape.
NEW_KINDS = ("flow_15m", "day_summary", "put_through", "flow_ratio_1d")
# TCBS's investor groups of supply and demand, in the order they are asked.
INVESTOR_GROUPS = ("sheep", "wolf", "shark", "all")
# A result never replaces a better one.
STATUS_RANK = {"ok": 3, "partial": 2, "empty": 1, "undated": 0, "mismatch": 0}
ANALYSIS = "analysis"


@dataclass
class Item:
    """One checked response, with rows in the order of the columns of its table."""

    name: str
    day: str
    kind: str
    status: str
    detail: str
    rows: list[tuple]
    requests: int


class Refused(Exception):
    """TCBS keeps refusing, or the sign-in is gone: the pass stops."""


def db_path(config: dict) -> Path:
    """``market_db_path`` (the default config puts it at ~/.tradingagents/data/market.db), else a file in ``results_dir``."""
    given = config.get("market_db_path")
    return Path(given).expanduser() if given else Path(config["results_dir"]).expanduser() / "market.db"


def connect(config: dict) -> sqlite3.Connection:
    path = db_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


class Client:
    """TCBS's market-data calls, paced and retried, counting its requests."""

    def __init__(self, rate: float = RATE, get: Callable | None = None, sleep: Callable = time.sleep,
                 clock: Callable = time.monotonic):
        from tradingagents.dataflows.vendors import tcbs

        self.get, self.interval, self.sleep, self.clock = get or tcbs._get, 1.0 / rate, sleep, clock
        self.requests, self.retries, self._last = 0, 0, None

    def call(self, path: str, params: dict) -> dict:
        from tradingagents.dataflows.errors import VendorError, VendorNotConfiguredError

        for wait in (*RETRY_WAITS, None):
            if self._last is not None:
                gap = self.interval - (self.clock() - self._last)
                if gap > 0:
                    self.sleep(gap)
            self._last = self.clock()
            self.requests += 1
            try:
                return self.get(path, params)
            except VendorNotConfiguredError as exc:
                raise Refused(str(exc)) from None
            except VendorError as exc:
                if wait is None:
                    raise Refused(f"{path}: {exc}") from None
                logger.warning("TCBS refused %s (%s); waiting %ss", path, exc, wait)
                self.retries += 1
                self.sleep(wait)
        raise Refused(path)


def _hanoi(stamp: str) -> datetime:
    return datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).astimezone(rank.HANOI)


def bars_page(client: Client, symbol: str, to: int) -> list[tuple]:
    """One call's minute bars ending at ``to`` (epoch seconds), oldest first:
    ``(symbol, ts, day, open, high, low, close, volume)``, in VND and Hanoi time."""
    body = client.call("/nyx/v2/stock/bars", {"ticker": symbol, "type": "stock", "resolution": 1, "to": to,
                                              "countBack": BARS_PER_CALL})
    out = []
    for r in body.get("data") or []:
        at = _hanoi(r["tradingDate"])
        out.append((symbol, at.strftime("%Y-%m-%d %H:%M"), at.strftime("%Y-%m-%d"), r.get("open"), r.get("high"),
                    r.get("low"), r.get("close"), r.get("volume")))
    return sorted(out, key=lambda row: row[1])


def collect_bars(conn: sqlite3.Connection, client: Client, symbol: str, now: datetime, backfill: bool = False) -> int:
    """Keep the listing's minute bars: the latest call, then back through any gap to what is already
    held, or as far as TCBS serves with ``backfill``. Returns the bars added."""
    held = conn.execute("SELECT MAX(ts) FROM bars_1m WHERE symbol = ?", (symbol,)).fetchone()[0]
    oldest_held = conn.execute("SELECT MIN(ts) FROM bars_1m WHERE symbol = ?", (symbol,)).fetchone()[0]
    before = conn.execute("SELECT COUNT(*) FROM bars_1m WHERE symbol = ?", (symbol,)).fetchone()[0]
    to = int(now.timestamp())
    for _page in range(MAX_BAR_PAGES):
        rows = bars_page(client, symbol, to)
        if not rows:
            break
        with conn:
            conn.executemany("INSERT OR REPLACE INTO bars_1m VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
        first = rows[0][1]
        if backfill:
            # What is held already need not be walked again: jump past it.
            if oldest_held and first <= held and first >= oldest_held:
                first = oldest_held
        elif held is None or first <= held:
            break
        to = int(datetime.strptime(first, "%Y-%m-%d %H:%M").replace(tzinfo=rank.HANOI).timestamp()) - 60
    return conn.execute("SELECT COUNT(*) FROM bars_1m WHERE symbol = ?", (symbol,)).fetchone()[0] - before


def tape(client: Client, symbol: str) -> list[dict]:
    """The listing's whole trade tape as TCBS holds it, oldest first."""
    rows, page = [], 0
    while True:
        body = client.call(f"/nyx/v1/intraday/{symbol}/his/paging", {"page": page, "size": TICKS_PER_PAGE})
        got = body.get("data") or []
        rows += got
        page += 1
        if not got or len(rows) >= (body.get("total") or 0):
            return list(reversed(rows))


def latest_day(conn: sqlite3.Connection, symbol: str) -> tuple[str | None, float]:
    """The listing's latest day of minute bars, and that day's volume."""
    day = conn.execute("SELECT MAX(day) FROM bars_1m WHERE symbol = ?", (symbol,)).fetchone()[0]
    if day is None:
        return None, 0.0
    volume = conn.execute("SELECT SUM(volume) FROM bars_1m WHERE symbol = ? AND day = ?", (symbol, day)).fetchone()[0]
    return day, float(volume or 0)


def _record(conn: sqlite3.Connection, symbol: str, day: str, kind: str, status: str, rows: int, requests: int, detail: str = "") -> None:
    with conn:
        _write_record(conn, symbol, day, kind, status, rows, requests, detail)


def _write_record(conn: sqlite3.Connection, symbol: str, day: str, kind: str, status: str, rows: int,
                  requests: int, detail: str) -> None:
    conn.execute("INSERT OR REPLACE INTO collect_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (symbol, day, kind, status, rows, requests, detail, datetime.now().isoformat(timespec="seconds")))


def _store(conn: sqlite3.Connection, symbol: str, day: str, kind: str, status: str, requests: int,
           detail: str = "", write: Callable[[sqlite3.Connection], None] | None = None, rows: int = 0) -> bool:
    """Replace an item's rows (``write`` deletes and inserts them) and its record in one transaction,
    unless what is recorded is better than ``status``. Returns whether it was stored."""
    held = conn.execute("SELECT status FROM collect_runs WHERE symbol = ? AND day = ? AND kind = ?",
                        (symbol, day, kind)).fetchone()
    if held and STATUS_RANK[status] < STATUS_RANK[held[0]]:
        return False
    with conn:
        if write:
            write(conn)
        _write_record(conn, symbol, day, kind, status, rows, requests, detail)
    return True


def _already(conn: sqlite3.Connection, name: str, day: str, kind: str) -> bool:
    row = conn.execute("SELECT detail FROM collect_runs WHERE symbol = ? AND day = ? AND kind = ? AND status = 'ok'",
                       (name, day, kind)).fetchone()
    if row is None:
        return False
    detail = row[0]
    if detail and detail.startswith(ANALYSIS):
        with conn:
            conn.execute("UPDATE collect_runs SET detail = ?, at = ? "
                         "WHERE symbol = ? AND day = ? AND kind = ? AND status = 'ok' AND detail = ?",
                         (detail.removeprefix(ANALYSIS).removeprefix(": "), datetime.now().isoformat(timespec="seconds"),
                          name, day, kind, detail))
    return True


_ITEM_KEYS = {"ticks": "symbol", "flow_15m": "symbol", "flow_ratio_1d": "symbol",
              "day_summary": "symbol", "put_through": "floor"}


def _insert_rows(conn: sqlite3.Connection, item: Item, *, ignore_existing: bool = False) -> None:
    if item.kind not in _ITEM_KEYS:
        raise ValueError(f"Unknown collection kind: {item.kind}")
    conflict = "IGNORE" if ignore_existing else "REPLACE"
    marks = ", ".join("?" for _ in item.rows[0])
    conn.executemany(f"INSERT OR {conflict} INTO {item.kind} VALUES ({marks})", item.rows)


def _replace_rows(conn: sqlite3.Connection, item: Item) -> None:
    if item.kind in ("ticks", "flow_15m", "put_through"):
        key = _ITEM_KEYS[item.kind]
        conn.execute(f"DELETE FROM {item.kind} WHERE {key} = ? AND day = ?", (item.name, item.day))
    _insert_rows(conn, item)


def _store_item(conn: sqlite3.Connection, item: Item, what: str) -> tuple[str, int]:
    def write(c):
        _replace_rows(c, item)

    stored = _store(conn, item.name, item.day, item.kind, item.status, item.requests, item.detail,
                    write if item.rows else None, len(item.rows))
    _warn(item.name, item.day, what, item.status, item.detail, stored)
    return item.status, len(item.rows) if stored else 0


def _keep_bars(conn: sqlite3.Connection, bars: Iterable[tuple]) -> None:
    by_symbol: dict[str, list[tuple]] = {}
    for row in bars:
        by_symbol.setdefault(row[0], []).append(row)
    for symbol, rows in by_symbol.items():
        held = conn.execute("SELECT MAX(ts) FROM bars_1m WHERE symbol = ?", (symbol,)).fetchone()[0]
        if held is not None:
            next_minute = (datetime.fromisoformat(held) + timedelta(minutes=1)).isoformat(" ", timespec="minutes")
            stamps = {row[1] for row in rows}
            if held not in stamps and next_minute not in stamps:
                continue
        conn.executemany("INSERT OR IGNORE INTO bars_1m VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)


def keep(config: dict, items: Iterable[Item], bars: Iterable[tuple] = (),
         wait: float = 4.0) -> dict[tuple[str, str], str]:
    """Save checked analysis data in one transaction and return the resulting status of each item."""
    path = db_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    statuses = {}
    with closing(sqlite3.connect(path, timeout=wait)) as conn, conn:
        # Acquire the lock before reading the held statuses and keep it through commit.
        conn.executescript("BEGIN EXCLUSIVE;\n" + SCHEMA)
        _keep_bars(conn, bars)
        for item in items:
            key = item.name, item.kind
            held = conn.execute("SELECT status FROM collect_runs WHERE symbol = ? AND day = ? AND kind = ?",
                                (item.name, item.day, item.kind)).fetchone()
            improved = held is None or STATUS_RANK[item.status] > STATUS_RANK[held[0]]
            accepted = item.status in ("ok", "partial")
            month = item.kind == "flow_ratio_1d"
            if item.rows and accepted and (improved or month):
                _insert_rows(conn, item, ignore_existing=month)
            if improved:
                detail = f"{ANALYSIS}: {item.detail}" if item.detail else ANALYSIS
                _write_record(conn, item.name, item.day, item.kind, item.status,
                              len(item.rows) if accepted else 0, item.requests, detail)
            statuses[key] = item.status if improved else held[0]
    return statuses


def fetch_ticks(client: Client, symbol: str, day: str, bar_volume: float) -> Item:
    """Read the tape and check its volume against the day's minute bars."""
    start = client.requests
    trades = tape(client, symbol)
    requests = client.requests - start
    if not trades:
        return Item(symbol, day, "ticks", "empty", "", [], requests)
    volume = sum(float(r.get("v") or 0) for r in trades)
    detail = f"tape {volume:,.0f}, bars {bar_volume:,.0f}"
    if not bar_volume or abs(volume / bar_volume - 1) > VOLUME_TOLERANCE:
        return Item(symbol, day, "ticks", "mismatch", detail, [], requests)
    rows = [(symbol, day, i, r.get("t"), r.get("p"), r.get("v"), r.get("a") or "", r.get("ba"), r.get("sa"))
            for i, r in enumerate(trades)]
    return Item(symbol, day, "ticks", "ok", detail, rows, requests)


def collect_ticks(conn: sqlite3.Connection, client: Client, symbol: str, day: str, bar_volume: float) -> tuple[str, int]:
    """Keep the listing's tape as ``day``'s when its volume agrees with that day's bars. Returns
    ``(status, rows)``: ok, already (kept before), empty or mismatch."""
    if _already(conn, symbol, day, "ticks"):
        return "already", 0
    item = fetch_ticks(client, symbol, day, bar_volume)
    if item.status == "mismatch":
        logger.warning("%s: the tape does not agree with %s's bars (%s): not stored", symbol, day, item.detail)
    if item.rows:
        with conn:
            _replace_rows(conn, item)
    _record(conn, symbol, day, item.kind, item.status, len(item.rows), item.requests, item.detail)
    return item.status, len(item.rows)

def _check_flow(got: dict[str, list[dict]], day: str, bar_volume: float) -> tuple[str, str]:
    """``(status, detail)`` of the groups' windows as ``day``'s."""
    rows = [r for windows in got.values() for r in windows]
    if not rows:
        return "empty", ""
    if any(not r["at"] for r in rows):
        return "undated", "a row without a timestamp"
    others = sorted({r["at"][:10] for r in rows} - {day})
    if others:
        return "mismatch", f"rows dated {', '.join(others)}, bars {day}"
    notes = []
    missing = [group for group, windows in got.items() if not windows]
    if missing:
        notes.append(f"no rows for {', '.join(missing)}")
    total, windows = None, got["all"]
    if windows:
        last = windows[-1]
        parts = [last["buy_total"], last["sell_total"]]
        if None in parts:
            parts = [w[side] for w in windows for side in ("buy_volume", "sell_volume")]
        total = None if None in parts else sum(parts)
    if total is None:
        notes.append("volume not compared with the bars")
    elif total > bar_volume * (1 + VOLUME_TOLERANCE):
        # A lower total is normal: auction trades have no aggressor.
        return "mismatch", f"flow {total:,.0f}, bars {bar_volume:,.0f}"
    return ("partial" if missing else "ok"), "; ".join(notes)


def fetch_flow(client: Client, symbol: str, day: str, bar_volume: float) -> Item:
    """Read the investor groups' windows and check their dates and volume."""
    from tradingagents.dataflows.errors import NoMarketDataError
    from tradingagents.dataflows.vendors import tcbs_market

    start = client.requests
    got = {}
    for group in INVESTOR_GROUPS:
        try:
            got[group] = tcbs_market.supply_demand_windows(symbol, 15, group, get=client.call)
        except NoMarketDataError:
            got[group] = []
    status, detail = _check_flow(got, day, bar_volume)
    rows = []
    if status in ("ok", "partial"):
        rows = [(symbol, day, group, w["time"] or w["at"][11:19], w["buy_volume"], w["sell_volume"], w["buy_total"],
                 w["sell_total"], w["buy_ratio"], w["sell_ratio"], w["buy_sell_ratio"])
                for group, windows in got.items() for w in windows]

    return Item(symbol, day, "flow_15m", status, detail, rows, client.requests - start)


def collect_flow(conn: sqlite3.Connection, client: Client, symbol: str, day: str, bar_volume: float) -> tuple[str, int]:
    """Keep the listing's supply and demand by investor group, in 15-minute windows, as ``day``'s when
    every row is dated that day. Returns ``(status, rows stored)``: ok, partial, already (kept
    before), empty, undated or mismatch."""
    if _already(conn, symbol, day, "flow_15m"):
        return "already", 0
    return _store_item(conn, fetch_flow(client, symbol, day, bar_volume), "supply and demand")


def _warn(name: str, day: str, what: str, status: str, detail: str, stored: bool) -> None:
    """Log what a listing or floor got when it is neither ``ok`` nor ``empty``, or was not kept."""
    if not stored:
        logger.warning("%s: %s's %s came back %s: what was stored before is kept", name, day, what, status)
    elif status not in ("ok", "empty"):
        logger.warning("%s: %s's %s is %s (%s)", name, day, what, status, detail)


def fetch_month(client: Client, symbol: str, day: str, now: datetime) -> Item:
    """Read the listing's month of ratios and keep only closed days."""
    from tradingagents.dataflows.errors import NoMarketDataError
    from tradingagents.dataflows.vendors import tcbs_market

    start = client.requests
    got = {}
    for group in INVESTOR_GROUPS:
        try:
            ratios = tcbs_market.supply_demand_month(symbol, group, today=now.date(), get=client.call)
        except NoMarketDataError:
            ratios = []
        got[group] = [r for r in ratios if rank.session_closed(r["date"], now)]
    rows = [(symbol, r["date"], group, r["buy_ratio"], r["sell_ratio"], r["buy_sell_ratio"], "bsa-month")
            for group, ratios in got.items() for r in ratios]
    missing = [group for group, ratios in got.items() if not ratios]
    status = "empty" if not rows else "partial" if missing else "ok"
    detail = f"no rows for {', '.join(missing)}" if status == "partial" else ""

    return Item(symbol, day, "flow_ratio_1d", status, detail, rows, client.requests - start)


def collect_month(conn: sqlite3.Connection, client: Client, symbol: str, day: str, now: datetime) -> tuple[str, int]:
    """Keep a month of the listing's supply and demand ratios, closed days only and without volumes,
    recorded under the session day ``day``. Asked until it is once ``ok``; days held already stay.
    Returns ``(status, rows stored)``: ok, partial, already or empty."""
    if _already(conn, symbol, day, "flow_ratio_1d") or conn.execute(
        "SELECT 1 FROM collect_runs WHERE symbol = ? AND kind = 'flow_ratio_1d' AND status = 'ok'", (symbol,)
    ).fetchone():
        return "already", 0
    return _store_item(conn, fetch_month(client, symbol, day, now), "month of ratios")


def _check_board(day: str, row: dict | None, trading_date: str | None, bars: int, bar_volume: float,
                 now: datetime) -> tuple[str, str]:
    """``(status, detail)`` of the listing's row of the board as ``day``'s."""
    if row is None:
        return "empty", ""
    if not trading_date:
        return "undated", "the board has no trading date"
    if trading_date != day:
        return "mismatch", f"board dated {trading_date}, bars {day}"
    if not rank.session_closed(day, now):
        return "mismatch", f"{day} is not closed"
    volume = row["volume"]
    # Without bars that day, only a listing that did not trade agrees.
    agrees = (volume is not None and abs(volume - bar_volume) <= bar_volume * VOLUME_TOLERANCE) if bars else not volume
    if not agrees:
        shown = "unknown" if volume is None else f"{volume:,.0f}"
        return "mismatch", f"board {shown}, bars {bar_volume:,.0f}"
    return "ok", ""


def summary_item(symbol: str, day: str, row: dict | None, trading_date: str | None, bars: int, bar_volume: float,
                 now: datetime) -> Item:
    """Check one row of a shared board response against the session day and bar totals."""
    status, detail = _check_board(day, row, trading_date, bars, bar_volume, now)
    rows = []
    if status == "ok":
        rows.append((symbol, day, row["reference"], row["open"], row["high"], row["low"], row["price"],
                     row["average"], row["volume"], row["value"], row["foreign_buy"], row["foreign_sell"],
                     row["foreign_room"], *(level[key] for side in ("bids", "asks") for level in row[side]
                                            for key in ("price", "volume"))))
    return Item(symbol, day, "day_summary", status, detail, rows, 0)


def collect_summaries(conn: sqlite3.Connection, client: Client, symbols: list[str],
                      day: str) -> dict[str, tuple[str, int]]:
    """Keep each listing's foreign trading, room, totals and order book as ``day``'s, all read from one
    board, when the board is dated that day and agrees with the bars. Returns each listing's
    ``(status, rows stored)``: ok, already (kept before), empty, undated or mismatch. A refusal is
    raised under the first listing asked."""
    from tradingagents.dataflows.errors import NoMarketDataError
    from tradingagents.dataflows.vendors import tcbs_market

    out = {symbol: ("already", 0) for symbol in dict.fromkeys(symbols)
           if _already(conn, symbol, day, "day_summary")}
    asked = [symbol for symbol in dict.fromkeys(symbols) if symbol not in out]
    if not asked:
        return out
    start = client.requests
    try:
        got = tcbs_market.board(tickers=asked, get=client.call)
    except NoMarketDataError:
        got = {"trading_date": None, "rows": []}
    except Refused as exc:
        raise Refused(f"{asked[0]}: {exc}") from None
    requests = client.requests - start
    quotes = {r["symbol"]: r for r in got["rows"]}
    for i, symbol in enumerate(asked):
        bars, volume = conn.execute("SELECT COUNT(*), TOTAL(volume) FROM bars_1m WHERE symbol = ? AND day = ?",
                                    (symbol, day)).fetchone()
        item = summary_item(symbol, day, quotes.get(symbol.upper()), got["trading_date"], bars, volume, rank.hanoi_now())
        # The shared request is counted once, on the first listing.
        item.requests = requests if i == 0 else 0
        out[symbol] = _store_item(conn, item, "day summary")
    return out


def _deal_day(stamp) -> str | None:
    """The day a put-through ``time`` names, written first as ``YYYYMMDD`` or ``YYYY-MM-DD``; None for a
    clock time alone, which is all a match carried when seen live (``tcbs_market.put_through``)."""
    found = re.match(r"(\d{4})(-?)(\d{2})\2(\d{2})(?!\d)", str(stamp or "").strip())
    if not found:
        return None
    try:
        return date(int(found[1]), int(found[3]), int(found[4])).isoformat()
    except ValueError:
        return None


def _check_deals(day: str, rows: list[tuple], dates: list[str | None], now: datetime,
                 before: list[tuple]) -> tuple[str, str]:
    """``(status, detail)`` of a floor's matched deals (symbol, price, volume, value, time,
    accumulated_value), dated ``dates``, as ``day``'s."""
    others = sorted({d for d in dates if d} - {day})
    if others:
        return "mismatch", f"deals dated {', '.join(others)}, bars {day}"
    if rows and all(dates):
        return "ok", ""
    # Nothing in the answer dates it: only today's, once closed, can be taken for the session's.
    if day != now.date().isoformat() or not rank.session_closed(day, now):
        return "undated", f"no date in the answer, and {day} is not today after its close"
    if not rows:
        return "empty", ""
    if rows == before:
        return "mismatch", "the same list as an earlier day's"
    return "ok", ""


def fetch_deals(client: Client, floor: str, day: str, now: datetime, before: list[tuple]) -> Item:
    """Read and date the floor's matches. ``before`` holds the latest older list, without floor, day or seq."""
    from tradingagents.dataflows.errors import NoMarketDataError
    from tradingagents.dataflows.vendors import tcbs_market

    start = client.requests
    try:
        matches = tcbs_market.put_through(floor, get=client.call)["matches"]
    except NoMarketDataError:
        matches = []
    deals = [(r["symbol"], r["price"], r["volume"], r["value"], r["time"], r["accumulated_value"]) for r in matches]
    status, detail = _check_deals(day, deals, [_deal_day(r["time"]) for r in matches], now, before)
    rows = [(floor, day, seq, *deal) for seq, deal in enumerate(deals)] if status == "ok" else []
    return Item(floor, day, "put_through", status, detail, rows, client.requests - start)


def collect_deals(conn: sqlite3.Connection, client: Client, floor: str, day: str, now: datetime) -> tuple[str, int]:
    """Keep every matched put-through deal of the floor, in TCBS's order, as ``day``'s when the deals
    are that day's. Returns ``(status, rows stored)``: ok, already (kept before), empty, undated or
    mismatch."""
    if _already(conn, floor, day, "put_through"):
        return "already", 0
    before = conn.execute(
        "SELECT symbol, price, volume, value, time, accumulated_value FROM put_through WHERE floor = ? AND day = "
        "(SELECT MAX(day) FROM put_through WHERE floor = ? AND day < ?) ORDER BY seq", (floor, floor, day)).fetchall()
    return _store_item(conn, fetch_deals(client, floor, day, now, before), "put-through deals")


def daily_bars(db_path_or_conn: str | Path | sqlite3.Connection, symbols: list[str]) -> list[dict]:
    """Aggregate 1-minute bars into daily OHLCV candles, sorted by (symbol, day).

    Accepts either a file path (str/Path, opened read-only) or a sqlite3.Connection.
    Returns list of dicts with keys: symbol, day, open, high, low, close, volume.
    Returns [] if file does not exist or symbols is empty.
    """
    if not symbols:
        return []

    close_after = False
    if isinstance(db_path_or_conn, (str, Path)):
        db_path_or_conn = Path(db_path_or_conn)
        if not db_path_or_conn.exists():
            return []
        # Open read-only with URI
        conn = sqlite3.connect(f"file:{db_path_or_conn}?mode=ro", uri=True)
        close_after = True
    else:
        conn = db_path_or_conn

    try:
        # Build parameterized IN clause
        placeholders = ",".join("?" * len(symbols))

        query = f"""
            SELECT
                symbol,
                day,
                (SELECT open FROM bars_1m b2 WHERE b2.symbol = b1.symbol AND b2.day = b1.day ORDER BY ts ASC LIMIT 1) as open,
                MAX(high) as high,
                MIN(low) as low,
                (SELECT close FROM bars_1m b2 WHERE b2.symbol = b1.symbol AND b2.day = b1.day ORDER BY ts DESC LIMIT 1) as close,
                SUM(volume) as volume
            FROM bars_1m b1
            WHERE symbol IN ({placeholders})
            GROUP BY symbol, day
            ORDER BY symbol, day
        """

        rows = conn.execute(query, symbols).fetchall()
        return [
            {
                "symbol": r[0],
                "day": r[1],
                "open": r[2],
                "high": r[3],
                "low": r[4],
                "close": r[5],
                "volume": r[6],
            }
            for r in rows
        ]
    finally:
        if close_after:
            conn.close()


def _iso_day(until: str) -> str:
    try:
        if date.fromisoformat(until).isoformat() == until:
            return until
    except (TypeError, ValueError):
        pass
    raise ValueError(f"until must be a day as YYYY-MM-DD, not {until!r}")


def _read(db: str | Path, query: str, params: dict) -> list[dict]:
    """``query``'s rows from the file opened read-only; none without the file or its tables."""
    path = Path(db)
    if not path.exists():
        return []
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute(query, params)]
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc):
            raise
        return []
    finally:
        conn.close()


def _listing_rows(db: str | Path, table: str, symbol: str, until: str, days: int | None, order: str) -> list[dict]:
    """The listing's rows of ``table`` on its latest ``days`` days having data, none after ``until``."""
    params = {"symbol": symbol.upper(), "until": _iso_day(until),
              "days": -1 if days is None else max(days, 0)}  # to SQLite a negative limit is none
    return _read(db, f"""
        SELECT * FROM {table} WHERE symbol = :symbol AND day IN (
            SELECT DISTINCT day FROM {table} WHERE symbol = :symbol AND day <= :until ORDER BY day DESC LIMIT :days)
        ORDER BY {order}""", params)


# In the reading functions ``until`` is included. A day's data is known only after its session closes, so
# a run before that close passes the day before.

def flow_windows(db: str | Path, symbol: str, until: str, days: int | None = None) -> list[dict]:
    """The listing's rows of ``flow_15m``, oldest first, on its latest ``days`` days up to ``until``.
    ``until``'s own data is known only after its close: a run before that close passes the day before."""
    return _listing_rows(db, "flow_15m", symbol, until, days, "day, time, investor_group")


def flow_days(db: str | Path, symbol: str, until: str, days: int | None = None) -> list[dict]:
    """One dict per day and investor group, oldest first: ``day``, ``investor_group``, ``buy_volume``,
    ``sell_volume``, ``buy_ratio``, ``sell_ratio``, ``source``. A day with 15-minute windows gives their
    sums and the ratios of those (``bsa-ext``); one with only the month's ratios gives them without
    volumes (``bsa-month``). ``days`` keeps the latest that many days up to ``until``.
    ``until``'s own data is known only after its close: a run before that close passes the day before."""
    until = _iso_day(until)
    held: dict[tuple[str, str], dict] = {}
    # The month first, so that a day's windows replace its ratios.
    for r in _listing_rows(db, "flow_ratio_1d", symbol, until, days, "day"):
        held[r["day"], r["investor_group"]] = {
            "day": r["day"], "investor_group": r["investor_group"], "buy_volume": None, "sell_volume": None,
            "buy_ratio": r["buy_ratio"], "sell_ratio": r["sell_ratio"], "source": "bsa-month"}
    volumes: dict[tuple[str, str], tuple] = {}
    for r in _listing_rows(db, "flow_15m", symbol, until, days, "day"):
        key = r["day"], r["investor_group"]
        buy, sell = volumes.get(key, (0.0, 0.0))
        # A sum with an unknown window in it is unknown.
        volumes[key] = (None if buy is None or r["buy_volume"] is None else buy + r["buy_volume"],
                        None if sell is None or r["sell_volume"] is None else sell + r["sell_volume"])
    for (day, group), (buy, sell) in volumes.items():
        total = None if buy is None or sell is None else buy + sell
        held[day, group] = {"day": day, "investor_group": group, "buy_volume": buy, "sell_volume": sell,
                            "buy_ratio": buy / total if total else None,
                            "sell_ratio": sell / total if total else None, "source": "bsa-ext"}
    # Each table gave its own latest days: keep the latest of both together.
    latest = sorted({day for day, _ in held}, reverse=True)
    latest = set(latest if days is None else latest[:max(days, 0)])
    return [held[key] for key in sorted(held) if key[0] in latest]


def day_summaries(db: str | Path, symbol: str, until: str, days: int | None = None) -> list[dict]:
    """The listing's rows of ``day_summary``, oldest first, on its latest ``days`` days up to ``until``.
    ``until``'s own data is known only after its close: a run before that close passes the day before."""
    return _listing_rows(db, "day_summary", symbol, until, days, "day")


def put_through_deals(db: str | Path, symbol: str, until: str, days: int | None = None) -> list[dict]:
    """The listing's rows of ``put_through`` on any floor, oldest day first and in TCBS's order within a
    floor, on its latest ``days`` days with a deal up to ``until``.
    ``until``'s own data is known only after its close: a run before that close passes the day before."""
    return _listing_rows(db, "put_through", symbol, until, days, "day, floor, seq")


def flow_coverage(db: str | Path, until: str | None = None, days: int | None = 10) -> list[dict]:
    """What is held per day, newest first: ``day``, ``flow_symbols``, ``summary_symbols``,
    ``put_through_floors`` (floors answered, with or without deals), ``put_through_deals``,
    ``ratio_symbols``. ``until``'s own data is known only after its close: a run before that close
    passes the day before."""
    params = {"until": None if until is None else _iso_day(until), "days": -1 if days is None else max(days, 0)}
    return _read(db, """
        WITH held AS (
            SELECT day FROM flow_15m UNION SELECT day FROM day_summary UNION SELECT day FROM flow_ratio_1d
            UNION SELECT day FROM collect_runs WHERE kind = 'put_through')
        SELECT h.day AS day,
               (SELECT COUNT(DISTINCT symbol) FROM flow_15m f WHERE f.day = h.day) AS flow_symbols,
               (SELECT COUNT(*) FROM day_summary s WHERE s.day = h.day) AS summary_symbols,
               (SELECT COUNT(*) FROM collect_runs r WHERE r.day = h.day AND r.kind = 'put_through'
                AND r.status IN ('ok', 'empty')) AS put_through_floors,
               (SELECT COUNT(*) FROM put_through p WHERE p.day = h.day) AS put_through_deals,
               (SELECT COUNT(DISTINCT symbol) FROM flow_ratio_1d m WHERE m.day = h.day) AS ratio_symbols
        FROM held h WHERE :until IS NULL OR h.day <= :until ORDER BY h.day DESC LIMIT :days""", params)


@dataclass
class Result:
    symbols: int = 0
    bars_added: int = 0
    tick_rows: int = 0
    statuses: dict[str, list[str]] = field(default_factory=dict)
    requests: int = 0
    retries: int = 0
    seconds: float = 0.0
    stopped: str | None = None
    days: set[str] = field(default_factory=set)
    # The other data (``NEW_KINDS``): kind, then status, then listings or floors; kind, then rows stored.
    new_statuses: dict[str, dict[str, list[str]]] = field(default_factory=dict)
    new_rows: dict[str, int] = field(default_factory=dict)
    new_requests: int = 0


def _tally(result: Result, kind: str, name: str, status: str, rows: int = 0) -> None:
    """Count what a listing or floor got of one of ``NEW_KINDS``."""
    result.new_statuses.setdefault(kind, {}).setdefault(status, []).append(name)
    result.new_rows[kind] = result.new_rows.get(kind, 0) + rows


def _counted(result: Result, client: Client, step: Callable, *args):
    """``step``'s answer, its requests counted as the new data's, a refused one included."""
    before = client.requests
    try:
        return step(*args)
    finally:
        result.new_requests += client.requests - before


def run(config: dict, symbols: list[str], backfill: bool = False, rate: float = RATE, get: Callable | None = None,
        sleep: Callable = time.sleep, progress: Callable[[str], None] | None = None,
        no_session: bool = False) -> Result:
    """One pass over ``symbols``: bars first, since they date the tape and the rest. Stops when TCBS keeps
    refusing; run it again to carry on. Sends at most ``MAX_RATE`` requests a second. Raises ValueError
    while a session is trading, unless the caller knows that today has none (``no_session``)."""
    now = rank.hanoi_now()
    if not no_session and rank.session_open(now.date().isoformat(), now):
        raise ValueError("the session is still trading: collect after 15:00, when the day's tape and bars are whole")
    say = progress or (lambda _msg: None)
    client = Client(min(rate, MAX_RATE), get, sleep)
    result = Result(symbols=len(symbols))
    started = time.monotonic()
    conn = connect(config)
    session_days: dict[str, str] = {}    # the listings with bars
    try:
        for i, symbol in enumerate(symbols, 1):
            say(f"{symbol} ({i}/{len(symbols)})")
            try:
                result.bars_added += collect_bars(conn, client, symbol, now, backfill)
                day, volume = latest_day(conn, symbol)
                if day is None:
                    result.statuses.setdefault("no_bars", []).append(symbol)
                    continue
                result.days.add(day)
                session_days[symbol] = day
                status, rows = collect_ticks(conn, client, symbol, day, volume)
                # Counted now, so that a refusal further on does not lose what is stored.
                result.tick_rows += rows
                result.statuses.setdefault(status, []).append(symbol)
                _tally(result, "flow_15m", symbol,
                       *_counted(result, client, collect_flow, conn, client, symbol, day, volume))
                _tally(result, "flow_ratio_1d", symbol,
                       *_counted(result, client, collect_month, conn, client, symbol, day, now))
            except Refused as exc:
                result.stopped = f"{symbol}: {exc}"
                break
        if result.stopped is None and session_days:
            say("bảng giá cuối ngày")
            try:
                got = _counted(result, client, collect_summaries, conn, client, list(session_days),
                               max(session_days.values()))
                for symbol, summary in got.items():
                    _tally(result, "day_summary", symbol, *summary)
            except Refused as exc:
                result.stopped = str(exc)    # it names the listing already
        if result.stopped is None and session_days:
            from tradingagents.dataflows.vendors import tcbs_market

            for floor in tcbs_market.FLOORS:
                say(f"thỏa thuận {floor}")
                try:
                    _tally(result, "put_through", floor, *_counted(
                        result, client, collect_deals, conn, client, floor, max(session_days.values()), now))
                except Refused as exc:
                    result.stopped = f"{floor}: {exc}"
                    break
    finally:
        conn.close()
    result.requests, result.retries, result.seconds = client.requests, client.retries, time.monotonic() - started
    return result


def status(config: dict, days: int = 10) -> list[tuple]:
    """Per recent day: listings with minute bars, bars, listings with a tape, trades, and tapes refused."""
    conn = connect(config)
    try:
        return conn.execute("""
            SELECT b.day, COUNT(DISTINCT b.symbol), COUNT(*),
                   (SELECT COUNT(*) FROM collect_runs r WHERE r.day = b.day AND r.kind = 'ticks' AND r.status = 'ok'),
                   (SELECT COUNT(*) FROM ticks t WHERE t.day = b.day),
                   (SELECT COUNT(*) FROM collect_runs r WHERE r.day = b.day AND r.kind = 'ticks' AND r.status = 'mismatch')
            FROM bars_1m b GROUP BY b.day ORDER BY b.day DESC LIMIT ?""", (days,)).fetchall()
    finally:
        conn.close()
