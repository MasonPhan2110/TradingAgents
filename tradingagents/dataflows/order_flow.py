"""Point-in-time TCBS order flow, computed from dated market data."""

from __future__ import annotations

import logging
import re
import sqlite3
import threading
import time as _time
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from statistics import mean

from tradingagents.dataflows.config import get_config
from tradingagents.dataflows.date_window import as_of as limit_date
from tradingagents.dataflows.errors import (
    NoMarketDataError,
    VendorError,
    VendorNotConfiguredError,
    VendorUnavailableError,
)

_GROUPS = ("sheep", "wolf", "shark")
_RANGES = (5, 20)
_HISTORY = max(_RANGES) + 1  # Leave room for the session day while it is open.
_UNIMPLEMENTED = ("large_trades", "price_levels", "average_price", "order_book", "put_through")
_NO_STORED_FIGURES = "No order flow figures were stored for this listing on or before the requested day"
logger = logging.getLogger(__name__)
_PACE_LOCK = threading.Lock()
_PACE_LAST = None


class _Client:
    """Process-paced TCBS GET client with one short retry."""

    def __init__(self, get=None, *, sleep=None, clock=None):
        from tradingagents.dataflows.vendors import tcbs

        self.get = get or tcbs._get
        self.sleep = sleep or _time.sleep
        self.clock = clock or _time.monotonic
        self.requests = 0
        self.failed = False
        self.retry_wait = 0.0

    def call(self, path, params):
        global _PACE_LAST
        from tradingagents import collect

        if self.failed:
            raise VendorUnavailableError("TCBS request failed")

        for attempt in range(2):
            with _PACE_LOCK:
                now = self.clock()
                delay = max(0.0, 0.125 - (now - _PACE_LAST)) if _PACE_LAST is not None else 0.0
                if delay:
                    self.sleep(delay)
                _PACE_LAST = self.clock()
                self.requests += 1
                try:
                    return self.get(path, params)
                except VendorNotConfiguredError:
                    self.failed = True
                    raise VendorNotConfiguredError(
                        "TCBS sign-in unavailable; run tradingagents login tcbs") from None
                except collect.Refused:
                    self.failed = True
                    raise VendorUnavailableError("TCBS request failed") from None
                except VendorError:
                    error = VendorUnavailableError("TCBS request failed")
            if attempt:
                self.failed = True
                raise error
            logger.warning("TCBS order-flow request failed (%s); retrying once", type(error).__name__)
            delay = min(1.0, max(0.0, 5.0 - self.retry_wait))
            self.retry_wait += delay
            self.sleep(delay)
        raise VendorUnavailableError("TCBS request failed")


@dataclass
class _Data:
    """Dated source rows for one reading, with reasons for unavailable parts."""

    sessions: list[str] = field(default_factory=list)  # Newest first.
    windows: list[dict] = field(default_factory=list)
    ratios: list[dict] = field(default_factory=list)
    summaries: list[dict] = field(default_factory=list)
    minutes: list[dict] = field(default_factory=list)
    bars: list = field(default_factory=list)
    trades: list[dict] = field(default_factory=list)
    put_through: list[dict] = field(default_factory=list)
    floor_statuses: dict[str, str] = field(default_factory=dict)
    floor_status_day: str | None = None
    missing: dict[str, str] = field(default_factory=dict)
    session_status: str | None = None
    items: list = field(default_factory=list)
    store_locked: bool = False
    stored_statuses: dict[tuple[str, str], str] = field(default_factory=dict)
    stored_bar_count: int = 0
    stored_bar_volume: float = 0.0
    previous_deals: dict[str, list] = field(default_factory=dict)
    latest_deals: dict[str, list] = field(default_factory=dict)
    snapshot_day: str | None = None
    snapshot_loaded: bool = False


def _code(symbol: str) -> str:
    from tradingagents.dataflows.vendors import tcbs

    code, kind = tcbs.vn_symbol(symbol)
    qualified = "." in symbol
    bare_share = re.fullmatch(r"[A-Z0-9]{3}", code) or code == "E1VFVN30" or code.startswith("FUE")
    if kind != "stock" or tcbs.contract_from_hnx(code) or not (qualified or bare_share):
        raise NoMarketDataError(symbol, code, "not a Vietnamese share")
    return code


def _read(conn: sqlite3.Connection, query: str, params=()) -> list[dict]:
    # The collect and stream readers open a new connection per query. Hold a
    # single snapshot here so the first failed read ends all storage access.
    return [dict(row) for row in conn.execute(query, params)]


def _stored_tables(conn: sqlite3.Connection) -> set[str]:
    return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def _sessions(conn: sqlite3.Connection, tables: set[str], until: str) -> list[str]:
    days = set()
    if "bars_1m" in tables:
        before = until + "T"
        for _ in range(_HISTORY):
            row = _read(conn, "SELECT MAX(day) AS day FROM bars_1m WHERE day < ?", (before,))[0]
            if row["day"] is None:
                break
            before = row["day"]
            days.add(before)

    for table in ("flow_15m", "flow_ratio_1d", "day_summary", "put_through", "stream_1m", "collect_runs"):
        if table not in tables:
            continue
        ticks = "AND kind = 'ticks' AND status = 'ok'" if table == "collect_runs" else ""
        rows = _read(conn, f"SELECT DISTINCT day FROM {table} WHERE day <= ? {ticks} ORDER BY day DESC LIMIT ?",
                     (until, _HISTORY))
        days.update(row["day"] for row in rows)
    return sorted(days, reverse=True)[:_HISTORY]


def _stored(path: Path, symbol: str, until: str) -> _Data:
    if not path.exists():
        return _Data(missing={"store": _NO_STORED_FIGURES})
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1.0)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN")
            tables = _stored_tables(conn)
            sessions = _sessions(conn, tables, until)
            if not sessions:
                return _Data()

            day, oldest = sessions[0], sessions[-1]
            data = _Data(sessions=sessions, snapshot_day=day, snapshot_loaded=True)
            if "collect_runs" in tables:
                try:
                    rows = _read(conn, "SELECT symbol, kind, status FROM collect_runs WHERE day = ?", (day,))
                    data.stored_statuses = {(row["symbol"], row["kind"]): row["status"] for row in rows}
                except sqlite3.Error:
                    pass
            if "bars_1m" in tables:
                try:
                    row = _read(conn, "SELECT COUNT(*) AS count, COALESCE(TOTAL(volume), 0) AS volume "
                                      "FROM bars_1m WHERE symbol = ? AND day = ?", (symbol, day))[0]
                    data.stored_bar_count, data.stored_bar_volume = row["count"], row["volume"]
                except sqlite3.Error:
                    pass
            if "put_through" in tables:
                for floor in ("HOSE", "HNX", "UPCOM"):
                    try:
                        rows = _read(conn, "SELECT symbol, price, volume, value, time, accumulated_value FROM put_through "
                                      "WHERE floor = ? AND day = (SELECT MAX(day) FROM put_through "
                                      "WHERE floor = ? AND day <= ?) ORDER BY seq", (floor, floor, day))
                        data.latest_deals[floor] = [tuple(row[key] for key in
                            ("symbol", "price", "volume", "value", "time", "accumulated_value")) for row in rows]
                        rows = _read(conn, "SELECT symbol, price, volume, value, time, accumulated_value FROM put_through "
                                      "WHERE floor = ? AND day = (SELECT MAX(day) FROM put_through "
                                      "WHERE floor = ? AND day < ?) ORDER BY seq", (floor, floor, day))
                        data.previous_deals[floor] = [tuple(row[key] for key in
                            ("symbol", "price", "volume", "value", "time", "accumulated_value")) for row in rows]
                    except sqlite3.Error:
                        pass
            for field_name, table, source in (
                ("windows", "flow_15m", "bsa-ext"),
                ("ratios", "flow_ratio_1d", "bsa-month"),
                ("summaries", "day_summary", "day_summary"),
            ):
                if table in tables:
                    rows = _read(conn, f"SELECT * FROM {table} WHERE symbol = ? AND day BETWEEN ? AND ?",
                                 (symbol, oldest, day))
                    setattr(data, field_name, [dict(row, source=source) for row in rows])
            if "day_summary" in tables:
                room = _read(conn, """SELECT day, foreign_room FROM day_summary
                             WHERE symbol = ? AND day < ? AND foreign_room IS NOT NULL ORDER BY day DESC LIMIT 1""",
                             (symbol, oldest))
                data.summaries.extend(dict(row, source="day_summary") for row in room)
            if "ticks" in tables:
                rows = _read(conn, "SELECT day, time, price, volume, side FROM ticks WHERE symbol = ? AND day = ? ORDER BY seq",
                             (symbol, day))
                data.trades = [dict(row, source="ticks") for row in rows]
            if "put_through" in tables:
                rows = _read(conn, "SELECT day, floor, seq, price, volume, value, time FROM put_through WHERE symbol = ? AND day = ? ORDER BY floor, seq",
                             (symbol, day))
                data.put_through = [dict(row, source="put_through") for row in rows]
            if "collect_runs" in tables:
                rows = _read(conn, "SELECT symbol, status FROM collect_runs WHERE kind = 'put_through' AND day = ?",
                             (day,))
                data.floor_statuses = {row["symbol"]: row["status"] for row in rows}
                data.floor_status_day = day
            days_with_windows = {row["day"] for row in data.windows if row["investor_group"] == "all"}
            stream_days = [date for date in sessions if date not in days_with_windows]
            if "stream_1m" in tables and stream_days:
                placeholders = ", ".join("?" for _ in stream_days)
                rows = _read(conn, f"SELECT * FROM stream_1m WHERE symbol = ? AND day IN ({placeholders})",
                             (symbol, *stream_days))
                data.minutes = [dict(row, source="stream") for row in rows]
            return data
    except (sqlite3.Error, OSError):
        return _Data(missing={"store": "Could not read market.db"})


def _missing(reason: str) -> dict:
    return {"missing": reason}


def _net(buy: float | None, sell: float | None) -> float | None:
    return buy - sell if buy is not None and sell is not None else None


def _volumes(buy: float | None, sell: float | None) -> dict:
    total = buy + sell if buy is not None and sell is not None else None
    return {"buy_volume": buy, "sell_volume": sell, "net_volume": _net(buy, sell),
            "buy_ratio": buy / total if total else None}


def _sum_volumes(rows: list[dict]) -> dict:
    buy, sell = ([row[side] for row in rows] for side in ("buy_volume", "sell_volume"))
    return _volumes(None if None in buy else sum(buy), None if None in sell else sum(sell))


def _window_start(clock: time) -> str:
    return clock.replace(minute=clock.minute // 15 * 15, second=0, microsecond=0).isoformat()


def _window_rows(data: _Data, day: str) -> tuple[list[dict], dict]:
    stored = [row for row in data.windows if row["day"] == day and row["investor_group"] == "all"]
    if stored:
        return stored, {"day": day, "source": stored[0]["source"]}

    buckets = defaultdict(list)
    for row in data.minutes:
        if row["day"] == day and row["volume"] is not None:
            buckets[_window_start(time.fromisoformat(row["time"]))].append(row)
    windows = [dict(time=start, **_sum_volumes(rows)) for start, rows in buckets.items()]
    source = next(iter(buckets.values()))[0]["source"] if buckets else "stream"
    return windows, {"day": day, "source": source, "minutes": sum(map(len, buckets.values()))}


def _over_sessions(closed: list[str], wanted: int, rows: dict, key: str, aggregate, reason: str) -> dict:
    days = closed[:wanted]
    used = [rows[day] for day in days if day in rows and rows[day].get(key) is not None]
    if not used:
        return _missing(reason)
    return {key: aggregate(row[key] for row in used), "sessions": len(used), "wanted": wanted,
            "missing": len(days) - len(used), "first_day": used[-1]["day"], "last_day": used[0]["day"],
            "source": " + ".join(sorted({row["source"] for row in used}))}


def _active_and_groups(data: _Data, day: str, closed: list[str], now: datetime, provisional: bool) -> tuple[dict, ...]:
    grouped = defaultdict(list)
    for row in data.windows:
        grouped[row["investor_group"], row["day"]].append(row)
    daily = defaultdict(dict)
    for (group, session), rows in grouped.items():
        daily[group][session] = dict(day=session, source=rows[0]["source"], **_sum_volumes(rows))

    windows, metadata = _window_rows(data, day)
    missing = _missing("No active buying or selling windows for the session")
    today = dict(**metadata, **_sum_volumes(windows)) if windows else missing
    intraday = missing
    if windows:
        current = _window_start(now.time()) if provisional else None
        intraday = dict(**metadata, windows=[
            dict(time=row["time"], unfinished=row["time"] == current, **_volumes(row["buy_volume"], row["sell_volume"]))
            for row in sorted(windows, key=lambda row: row["time"])
        ])
        daily["all"][day] = today

    for session in closed:
        if session == day or session in daily["all"]:
            continue
        stream_windows, stream_metadata = _window_rows(data, session)
        if stream_windows:
            daily["all"][session] = dict(**stream_metadata, **_sum_volumes(stream_windows))

    ratios = {row["day"]: row for row in data.ratios if row["investor_group"] == "all"}
    for session, row in daily["all"].items():
        if row["net_volume"] is not None or session not in ratios:
            ratios[session] = row
    active = {"day": today}
    if windows:
        active.update((key, value) for key, value in metadata.items() if key != "day")
    for wanted in _RANGES:
        active[f"avg_{wanted}"] = _over_sessions(closed, wanted, ratios, "buy_ratio", mean,
                                                  "No buy ratios in the closed sessions")
    if not windows:
        sources = {row["source"] for key, row in active.items() if key != "day" and "source" in row}
        if sources:
            active["source"] = " + ".join(sorted(sources))
    if "source" not in active:
        active = missing

    groups = {}
    for group in _GROUPS:
        entries = daily[group]
        current = entries.get(day, {})
        groups[group] = {"day": day, "source": "bsa-ext", "net_volume": current.get("net_volume")}
        for wanted in _RANGES:
            groups[group][f"net_{wanted}"] = _over_sessions(closed, wanted, entries, "net_volume", sum,
                                                          "No matched volumes for this group in the closed sessions")
    if daily.get("all", {}).get(day, {}).get("source") == "stream" or not any(daily[group] for group in _GROUPS):
        return active, intraday, _missing("No matched volumes by investor group")
    return active, intraday, dict(day=day, source="bsa-ext", **groups)


def _foreign(data: _Data, day: str, closed: list[str]) -> dict:
    daily = {}
    for row in data.summaries:
        buy, sell = row.get("foreign_buy"), row.get("foreign_sell")
        if buy is not None or sell is not None:
            daily[row["day"]] = {"day": row["day"], "source": row["source"], "buy_volume": buy,
                                     "sell_volume": sell, "net_volume": _net(buy, sell)}

    room = max((row for row in data.summaries if row.get("foreign_room") is not None),
               key=lambda row: row["day"], default=None)
    if not daily and room is None:
        return _missing("No foreign trading or foreign room stored")
    result = daily.get(day, {"day": day, "source": "day_summary", "buy_volume": None, "sell_volume": None, "net_volume": None}).copy()
    result["room"] = ({"day": room["day"], "source": room["source"], "volume": room["foreign_room"]} if room is not None
                      else _missing("No foreign room stored"))
    result["sessions"] = [{"day": date, "source": daily[date]["source"], "net_volume": daily[date]["net_volume"]}
                          for date in reversed(closed[:5]) if date in daily and daily[date]["net_volume"] is not None]
    for wanted in _RANGES:
        result[f"net_{wanted}"] = _over_sessions(closed, wanted, daily, "net_volume", sum,
                                                "No closed sessions with both foreign volumes")
    return result


def _day_trades(data: _Data, day: str) -> list[dict]:
    return [row for row in data.trades if row.get("day") == day and row.get("price") is not None
            and row.get("volume") is not None]


def _large_trades(data: _Data, day: str, threshold: float) -> dict:
    trades = _day_trades(data, day)
    large = []
    all_value = 0
    for row in trades:
        value = row["price"] * row["volume"]
        all_value += value
        if value > threshold:
            side = {"BU": "buy", "SD": "sell", "buy": "buy", "sell": "sell"}.get(row.get("side"), "unsided")
            large.append({"day": day, "time": row.get("time"), "price": row["price"], "volume": row["volume"],
                              "value": value, "side": side, "source": row.get("source", "ticks")})
    large.sort(key=lambda row: (-row["value"], row.get("time") or ""))
    buy_value = sum(row["value"] for row in large if row["side"] == "buy")
    sell_value = sum(row["value"] for row in large if row["side"] == "sell")
    unsided_value = sum(row["value"] for row in large if row["side"] == "unsided")
    value = sum(row["value"] for row in large)
    source = trades[0].get("source", "ticks") if trades else "ticks"
    return {"day": day, "source": source, "threshold": threshold, "count": len(large), "value": value,
                "buy_value": buy_value, "sell_value": sell_value, "unsided_value": unsided_value,
                "share_of_value": value / all_value if all_value else None, "largest": large[:5]}


def _price_levels(data: _Data, day: str) -> list[dict]:
    totals = defaultdict(float)
    trades = _day_trades(data, day)
    for row in trades:
        totals[row["price"]] += row["volume"]
    overall = sum(totals.values())
    source = trades[0].get("source", "ticks") if trades else "ticks"
    return [{"day": day, "source": source, "price": price, "volume": volume,
                 "share_of_volume": volume / overall if overall else None}
            for price, volume in sorted(totals.items(), key=lambda item: (-item[1], item[0]))[:3]]


def _average_price(data: _Data, day: str) -> dict:
    trades = _day_trades(data, day)
    volume = sum(row["volume"] for row in trades)
    if volume:
        return {"day": day, "price": sum(row["price"] * row["volume"] for row in trades) / volume,
                    "source": trades[0].get("source", "ticks")}
    summary = next((row for row in data.summaries if row.get("day") == day and row.get("average") is not None), None)
    if summary:
        return {"day": day, "price": summary["average"], "source": summary.get("source", "day_summary")}
    return _missing("No matched trades or stored average price for the session")


def _order_book(data: _Data, day: str, provisional: bool, today: bool) -> dict:
    if not provisional or not today:
        return _missing("Order book is available only from today's in-session data")
    row = next((row for row in reversed(data.summaries) if row.get("day") == day
                and row.get("source") not in (None, "day_summary")), None)
    if row is None:
        return _missing("No current-session order book was served")
    bids = [{"price": row.get(f"bid{i}_price"), "volume": row.get(f"bid{i}_volume")} for i in range(1, 4)]
    asks = [{"price": row.get(f"ask{i}_price"), "volume": row.get(f"ask{i}_volume")} for i in range(1, 4)]
    # Empty levels add nothing. A quoted level with no quantity leaves its side unknown.
    unknown_volume = any(level["volume"] is None and level["price"] not in (None, 0)
                         for level in bids + asks)
    bid = sum(level["volume"] or 0 for level in bids)
    ask = sum(level["volume"] or 0 for level in asks)
    imbalance = (bid - ask) / (bid + ask) if not unknown_volume and bid + ask else None
    return {"day": day, "source": row.get("source"), "bids": bids, "asks": asks,
                "imbalance": imbalance}


def _fetch_session_bars(collect, client: _Client, code: str, now: datetime, today: str) -> list[tuple]:
    """Fetch preceding minute pages while the oldest row remains on the latest session."""
    from tradingagents import rank

    rows = []
    to = int(now.timestamp())
    latest_session_day = None
    for _ in range(collect.MAX_BAR_PAGES):
        page = collect.bars_page(client, code, to)
        if not page:
            break
        rows.extend(page)
        oldest = page[0]
        if latest_session_day is None:
            session_days = [row[2] for row in page if len(row) > 2 and isinstance(row[2], str)
                            and row[2] <= today]
            latest_session_day = max(session_days, default=None)
        if len(page) < collect.BARS_PER_CALL or len(oldest) <= 2 or oldest[2] != latest_session_day:
            break
        try:
            to = int(datetime.strptime(oldest[1], "%Y-%m-%d %H:%M").replace(
                tzinfo=rank.HANOI).timestamp()) - 60
        except (TypeError, ValueError):
            break
    return sorted(rows, key=lambda row: row[1])


def _put_through(data: _Data, day: str) -> dict:
    deals = [row for row in data.put_through if row.get("day") == day]
    if not deals:
        from tradingagents.dataflows.vendors.tcbs_market import FLOORS
        statuses = data.floor_statuses if data.floor_status_day in (None, day) else {}
        missing = [floor for floor in FLOORS if statuses.get(floor) not in ("ok", "empty")]
        if missing:
            return _missing("No put-through deals; missing floor responses: " + ", ".join(missing))
    values = [row.get("value") for row in deals]
    source = deals[0].get("source", "put_through") if deals else "put_through"
    return {"day": day, "source": source, "count": len(deals), "volume": (sum(row["volume"] for row in deals)
                if all(row.get("volume") is not None for row in deals) else None),
                "value": (sum(values) if all(value is not None for value in values) else None),
                "largest": sorted((dict(row) for row in deals), key=lambda row: -(row.get("value") or 0))[:5]}


def _populate_rest(data: _Data, code: str, client: _Client, config: dict, now: datetime, today: str,
                   bare_symbol: bool = False):
    """Resolve today's proven session and attach current-session quote data when needed."""
    from tradingagents import collect, rank
    from tradingagents.dataflows.vendors import tcbs_market

    stored_today = today in data.sessions
    has_listing_data = any(row.get("symbol") == code for rows in
                           (data.windows, data.ratios, data.summaries, data.trades) for row in rows)
    probe_unknown_bare = bare_symbol and re.fullmatch(r"[A-Z0-9]{3}", code) is not None and not has_listing_data
    pre_open_or_weekend = now.hour < 9 or now.weekday() >= 5
    in_session = now.weekday() < 5 and rank.session_open(today, now)
    live_session = stored_today and in_session
    preceding_weekday = _preceding_weekday(now)
    if pre_open_or_weekend:
        data.session_status = "not_yet" if now.weekday() < 5 else "no_session"
    complete_session = (data.sessions[0] if data.sessions else None)
    complete = (complete_session and "store" not in data.missing
                and _collection_complete(config, code, complete_session, data))
    complete_is_current = (complete_session == today and rank.session_closed(today, now))
    complete_is_nearest = pre_open_or_weekend and complete_session == preceding_weekday
    stored_session = complete_session if complete_is_nearest else today
    stored_session_known = stored_session in data.sessions
    if (not live_session and complete and (complete_is_current or complete_is_nearest)
            and not probe_unknown_bare):
        return
    if (not live_session and complete_session and "store" not in data.missing
            and not data.store_locked
            and _collection_day_parts_complete(config, code, complete_session, data)
            and (complete_is_current or complete_is_nearest) and not probe_unknown_bare):
        _fetch_missing(data, code, complete_session, client, config, now)
        return

    # A fresh stream row is local evidence and remains useful even when REST is
    # disabled or TCBS cannot be reached.
    latest = None
    if in_session and "store" not in data.missing:
        try:
            from tradingagents import market_stream

            latest = market_stream.latest(collect.db_path(config), [code], now=now, max_age=60).get(code)
        except (sqlite3.Error, OSError, ValueError):
            latest = None
        if latest and latest.get("day") == today:
            if not any(row.get("source") == "stream_latest" and row.get("day") == today for row in data.summaries):
                data.summaries.append(dict(latest, day=today, source="stream_latest"))
            data.sessions = sorted(set(data.sessions + [today]), reverse=True)
            data.session_status = "today"
            stored_today = True
            live_session = True
            stored_session_known = stored_session in data.sessions

    if pre_open_or_weekend:
        data.session_status = "not_yet" if now.weekday() < 5 else "no_session"
    stored_count, _, latest_bar = ((0, 0.0, None) if "store" in data.missing or data.store_locked
                                   else _stored_bar_stats(config, code, stored_session, data))
    bars_are_current = stored_count > 0 and (not live_session or
        (latest_bar is not None and latest_bar >= (now - timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M")))
    try:
        # Session evidence from another listing or stream does not prove that
        # this listing's own minute bars are present or current.
        bars = [] if bars_are_current else _fetch_session_bars(collect, client, code, now, today)
    except VendorError:
        raise
    except Exception as exc:
        # A malformed bars payload should not prevent the independently dated
        # board quote from proving today's session.
        logger.warning("TCBS minute bars unavailable (%s)", type(exc).__name__)
        bars = []
    if not isinstance(bars, list):
        bars = []
    bars = [row for row in bars if isinstance(row, (tuple, list)) and len(row) > 7]
    data.bars.extend(bars)
    bar_days = []
    for row in bars:
        if len(row) <= 7 or not isinstance(row[2], str):
            continue
        try:
            date.fromisoformat(row[2])
        except ValueError:
            continue
        if row[2] < today if pre_open_or_weekend else row[2] <= today:
            bar_days.append(row[2])
    bar_days = sorted(set(bar_days), reverse=True)
    # Minute bars prove every dated session they contain. Keep all of them in
    # the known-session set before any optional board request can fail.
    data.sessions = sorted(set(data.sessions + bar_days), reverse=True)
    if today in bar_days:
        data.session_status = "today"
    session = max(data.sessions + bar_days, default=None)
    quote = None
    asked_board = False
    # A thinly traded listing can have no minute bars on the latest market session.
    # Use a dated board for that listing as independent evidence, even outside trading hours.
    fresh_stream_proves_session = bool(latest and latest.get("day") == today)
    if not stored_session_known and stored_session not in bar_days and not fresh_stream_proves_session:
        asked_board = True
        try:
            quote = tcbs_market.board(tickers=[code], get=client.call)
        except NoMarketDataError:
            if not bar_days and not has_listing_data and (probe_unknown_bare or not pre_open_or_weekend):
                raise
        except VendorError:
            raise
        except Exception as exc:
            logger.warning("TCBS board data unavailable (%s)", type(exc).__name__)
            data.missing["day_summary"] = "TCBS returned an unexpected answer"
            if in_session:
                data.missing["order_book"] = data.missing["day_summary"]
        if quote:
            quote_day = quote.get("trading_date")
            try:
                valid_day = date.fromisoformat(quote_day).isoformat() == quote_day
            except (TypeError, ValueError):
                valid_day = False
            last_possible_day = preceding_weekday if pre_open_or_weekend else today
            if (valid_day and quote_day <= last_possible_day
                    and any(row.get("symbol") == code for row in quote.get("rows", []))):
                session = max(session or quote_day, quote_day)
                if session < today and not pre_open_or_weekend:
                    data.session_status = "no_session"
            elif valid_day and any(row.get("symbol") == code for row in quote.get("rows", [])):
                data.missing["day_summary"] = f"board dated {quote_day}, expected no later than {last_possible_day}"
                if in_session:
                    data.missing["order_book"] = data.missing["day_summary"]
    if session == today:
        data.session_status = "today"
    if session is None:
        return
    data.sessions = sorted(set(data.sessions + [session]), reverse=True)
    if data.floor_status_day != session:
        data.floor_statuses = {}
        data.floor_status_day = None
    if session == today and in_session:
        if latest and latest.get("day") == today:
            if not any(row.get("source") == "stream_latest" and row.get("day") == today for row in data.summaries):
                data.summaries.append(dict(latest, day=today, source="stream_latest"))
        else:
            try:
                quote = quote or tcbs_market.board(tickers=[code], get=client.call)
            except NoMarketDataError:
                if not bar_days and probe_unknown_bare and not has_listing_data:
                    raise
                quote = None
            except VendorError:
                raise
            except Exception as exc:
                logger.warning("TCBS board data unavailable (%s)", type(exc).__name__)
                data.missing["day_summary"] = "TCBS returned an unexpected answer"
                data.missing["order_book"] = data.missing["day_summary"]
                quote = None
            if quote:
                row = next((row for row in quote.get("rows", []) if row.get("symbol") == code), None)
                if row and quote.get("trading_date") == today:
                    data.summaries.append(_board_summary(row, today))
                elif row:
                    data.missing["day_summary"] = f"board dated {quote.get('trading_date')}, expected {today}"
                    data.missing["order_book"] = data.missing["day_summary"]
    elif rank.session_closed(session, now):
        has_stored_summary = (any(row.get("symbol") == code and row.get("day") == session
                                  for row in data.summaries) or
                              ("store" not in data.missing and not data.store_locked
                               and _part_held(config, code, session, "day_summary", data)))
        if not has_stored_summary and not (asked_board and not quote):
            try:
                quote = quote or tcbs_market.board(tickers=[code], get=client.call)
            except NoMarketDataError:
                if not has_listing_data and not bar_days:
                    raise
                quote = None
            except VendorError:
                raise
            except Exception as exc:
                logger.warning("TCBS board data unavailable (%s)", type(exc).__name__)
                data.missing["day_summary"] = "TCBS returned an unexpected answer"
                quote = None
        row = next((row for row in quote.get("rows", []) if row.get("symbol") == code), None) if quote else None
        if row and quote.get("trading_date") == session:
            session_bars = [r for r in bars if len(r) > 7 and r[2] == session]
            if not session_bars and data.snapshot_day == session:
                bar_count, bar_volume = data.stored_bar_count, data.stored_bar_volume
            elif not session_bars and "store" not in data.missing and not data.store_locked:
                bar_count, bar_volume, _ = _stored_bar_stats(config, code, session, data)
            else:
                bar_count, bar_volume = len(session_bars), sum((r[7] or 0) for r in session_bars)
            try:
                item = collect.summary_item(code, session, row, quote["trading_date"], bar_count, bar_volume, now)
                data.items.append(item)
                if item.status == "ok" and item.rows:
                    values = item.rows[0]
                    keys = ["symbol", "day", "reference", "open", "high", "low", "close", "average", "volume", "value", "foreign_buy", "foreign_sell", "foreign_room", "bid1_price", "bid1_volume", "bid2_price", "bid2_volume", "bid3_price", "bid3_volume", "ask1_price", "ask1_volume", "ask2_price", "ask2_volume", "ask3_price", "ask3_volume"]
                    data.summaries.append(dict(zip(keys, values, strict=False), source="board"))
                else:
                    data.missing["day_summary"] = item.detail or item.status
            except VendorError:
                raise
            except Exception as exc:
                logger.warning("TCBS board summary unavailable (%s)", type(exc).__name__)
                data.missing["day_summary"] = "TCBS returned an unexpected answer"
        elif row:
            data.missing["day_summary"] = f"board dated {quote.get('trading_date')}, expected {session}"
    _fetch_missing(data, code, session, client, config, now, bars)


def _fetch_missing(data: _Data, code: str, day: str, client: _Client, config: dict, now: datetime,
                   bars: list[tuple] = ()) -> None:
    """Fetch today's unstored parts through collect's shared checks, without writing them."""
    from contextlib import closing

    from tradingagents import collect, rank
    from tradingagents.dataflows.vendors import tcbs_market

    store_readable = "store" not in data.missing and not data.store_locked
    if day > now.date().isoformat():
        return
    if store_readable and day != now.date().isoformat() and _collection_complete(config, code, day, data):
        return
    if day == now.date().isoformat() and (now.hour < 9 or now.weekday() >= 5):
        return
    snapshot_matches_day = data.snapshot_day == day
    statuses = data.stored_statuses if snapshot_matches_day else {}
    before = data.previous_deals if snapshot_matches_day else data.latest_deals
    bar_count, bar_volume = ((data.stored_bar_count, data.stored_bar_volume)
                             if snapshot_matches_day else (0, 0.0))
    if store_readable and not snapshot_matches_day:
        path = collect.db_path(config)
        try:
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1.0)) as conn:
                conn.execute("BEGIN")
                tables = _stored_tables(conn)
                if "collect_runs" in tables:
                    statuses = {(row[0], row[1]): row[2] for row in conn.execute(
                        "SELECT symbol, kind, status FROM collect_runs WHERE day = ?", (day,))}
                if "bars_1m" in tables:
                    bar_count, bar_volume = conn.execute(
                        "SELECT COUNT(*), COALESCE(TOTAL(volume), 0) FROM bars_1m WHERE symbol = ? AND day = ?",
                        (code, day)).fetchone()
                if "put_through" in tables:
                    for floor in tcbs_market.FLOORS:
                        prior = conn.execute("SELECT symbol, price, volume, value, time, accumulated_value FROM put_through "
                                             "WHERE floor = ? AND day = (SELECT MAX(day) FROM put_through "
                                             "WHERE floor = ? AND day < ?) ORDER BY seq", (floor, floor, day)).fetchall()
                        before[floor] = prior
        except (sqlite3.Error, OSError):
            if path.exists():
                data.store_locked = True
    session_bars = [row for row in bars if len(row) > 7 and row[2] == day]
    if session_bars:
        bar_count = len(session_bars)
        bar_volume = sum((row[7] or 0) for row in session_bars)

    if statuses.get((code, "flow_15m")) not in ("ok", "empty"):
        try:
            item = collect.fetch_flow(client, code, day, bar_volume)
            data.items.append(item)
            if item.status in ("ok", "partial"):
                data.windows = [row for row in data.windows
                                if not (row.get("symbol") == code and row.get("day") == day)]
                data.windows.extend([dict(zip(("symbol", "day", "investor_group", "time", "buy_volume", "sell_volume",
                                               "buy_total", "sell_total", "buy_ratio", "sell_ratio", "buy_sell_ratio"), row, strict=False),
                                       source="bsa-ext") for row in item.rows])
            else:
                data.missing["flow_15m"] = item.detail or item.status
        except VendorError:
            raise
        except Exception as exc:
            logger.warning("TCBS flow data unavailable (%s)", type(exc).__name__)
            data.missing["flow_15m"] = "TCBS returned an unexpected answer"

    recent = {row.get("day") if isinstance(row, dict) else row[0]
              for row in data.ratios
              if (row.get("investor_group") if isinstance(row, dict) else row[2]) == "all"}
    recent.update(row.get("day") for row in data.windows if row.get("investor_group") == "all")
    weekdays = []
    cursor = date.fromisoformat(day) - timedelta(days=1)
    while len(weekdays) < 20:
        if cursor.weekday() < 5:
            weekdays.append(cursor.isoformat())
        cursor -= timedelta(days=1)
    needs_month = not weekdays or not set(weekdays).issubset(recent)
    if needs_month:
        try:
            item = collect.fetch_month(client, code, day, now)
            data.items.append(item)
            if item.rows:
                fetched_ratios = [dict(zip(("symbol", "day", "investor_group", "buy_ratio", "sell_ratio",
                                            "buy_sell_ratio", "source"), row, strict=False)) for row in item.rows]
                data.ratios.extend(fetched_ratios)
                data.sessions = sorted(set(data.sessions + [row["day"] for row in fetched_ratios
                                                            if row.get("day") <= day]), reverse=True)
            if item.status not in ("ok", "partial"):
                data.missing["flow_ratio_1d"] = item.detail or item.status
        except VendorError:
            raise
        except Exception as exc:
            logger.warning("TCBS ratio data unavailable (%s)", type(exc).__name__)
            data.missing["flow_ratio_1d"] = "TCBS returned an unexpected answer"

    for floor in tcbs_market.FLOORS:
        if statuses.get((floor, "put_through")) in ("ok", "empty"):
            data.floor_statuses[floor] = statuses[(floor, "put_through")]
            data.floor_status_day = day
            continue
        try:
            if day == now.date().isoformat() and rank.session_open(day, now):
                item = _fetch_live_deals(client, floor, day, now, before.get(floor, []))
            else:
                item = collect.fetch_deals(client, floor, day, now, before.get(floor, []))
            data.items.append(item)
            data.floor_statuses[floor] = item.status
            data.floor_status_day = day
            if item.rows:
                data.put_through = [row for row in data.put_through
                                    if not (row.get("floor") == floor and row.get("day") == day
                                            and row.get("symbol") == code)]
                data.put_through.extend([dict(zip(("floor", "day", "seq", "symbol", "price", "volume", "value",
                                                   "time", "accumulated_value"), row, strict=False), source="put_through")
                                         for row in item.rows if len(row) > 3 and row[3] == code])
            elif item.status not in ("empty", "ok"):
                data.missing["put_through"] = item.detail or item.status
        except NoMarketDataError:
            data.floor_statuses[floor] = "empty"
            data.floor_status_day = day
        except VendorError:
            raise
        except Exception as exc:
            logger.warning("TCBS put-through data unavailable (%s)", type(exc).__name__)
            data.missing["put_through"] = "TCBS returned an unexpected answer"

    if statuses.get((code, "ticks")) not in ("ok", "empty") and bar_count:
        try:
            item = collect.fetch_ticks(client, code, day, bar_volume)
            data.items.append(item)
            if item.rows:
                data.trades = [row for row in data.trades
                               if not (row.get("symbol") == code and row.get("day") == day)]
                data.trades.extend([dict(zip(("symbol", "day", "seq", "time", "price", "volume", "side", "buy_total",
                                              "sell_total"), row, strict=False), source="ticks") for row in item.rows])
            elif item.status != "empty":
                data.missing["ticks"] = item.detail or item.status
        except VendorError:
            raise
        except Exception as exc:
            logger.warning("TCBS tick data unavailable (%s)", type(exc).__name__)
            data.missing["ticks"] = "TCBS returned an unexpected answer"
    elif statuses.get((code, "ticks")) not in ("ok", "empty"):
        data.missing["ticks"] = "No minute bars available to prove the session's matched trades"


def _fetch_live_deals(client: _Client, floor: str, day: str, now: datetime, before: list[tuple]):
    """Accept a live floor list only when its clock times are current and it changed."""
    from tradingagents.collect import Item
    from tradingagents.dataflows.errors import NoMarketDataError
    from tradingagents.dataflows.vendors import tcbs_market

    start = client.requests
    try:
        matches = tcbs_market.put_through(floor, get=client.call)["matches"]
    except NoMarketDataError:
        matches = []
    rows = [(row["symbol"], row["price"], row["volume"], row["value"], row["time"], row["accumulated_value"])
            for row in matches]
    future = False
    for row in matches:
        try:
            stamp = datetime.strptime(row["time"], "%H:%M:%S").time()
        except (TypeError, ValueError):
            future = True
            break
        if stamp > now.time().replace(tzinfo=None):
            future = True
            break
    if future or (rows and rows == before):
        return Item(floor, day, "put_through", "mismatch", "live floor list is future-dated or unchanged", [],
                    client.requests - start)
    kept = [(floor, day, seq, *row) for seq, row in enumerate(rows)]
    status = "ok" if kept else "empty"
    return Item(floor, day, "put_through", status, "", kept, client.requests - start)


def _collection_complete(config: dict, code: str, day: str, data: _Data | None = None) -> bool:
    """Whether collect already answered every day-scoped part for this listing and its floors."""
    from contextlib import closing

    from tradingagents import collect
    from tradingagents.dataflows.vendors.tcbs_market import FLOORS

    try:
        with closing(sqlite3.connect(collect.db_path(config).resolve().as_uri() + "?mode=ro", uri=True,
                                     timeout=1.0)) as conn:
            tables = _stored_tables(conn)
            if "collect_runs" not in tables or "flow_ratio_1d" not in tables:
                return False
            statuses = {(symbol, kind): status for symbol, kind, status in conn.execute(
                "SELECT symbol, kind, status FROM collect_runs WHERE day = ?", (day,))}
            ratios = {row[0] for row in conn.execute(
                "SELECT DISTINCT day FROM flow_ratio_1d WHERE symbol = ? AND investor_group = 'all' AND day < ?",
                (code, day))}
        required = ((code, "ticks"), (code, "flow_15m"), (code, "day_summary"),
                    *((floor, "put_through") for floor in FLOORS))
        ratio_status = statuses.get((code, "flow_ratio_1d"))
        return (all(statuses.get(key) in ("ok", "empty") for key in required)
                and (ratio_status == "ok" or _ratio_window_complete(ratios, day)))
    except (sqlite3.Error, OSError) as exc:
        _mark_store_read_failure(data, exc, collect.db_path(config))
        return False


def _collection_day_parts_complete(config: dict, code: str, day: str, data: _Data | None = None) -> bool:
    """Whether collection answered the day's tape, flow, summary and all floors."""
    from contextlib import closing

    from tradingagents import collect
    from tradingagents.dataflows.vendors.tcbs_market import FLOORS

    try:
        with closing(sqlite3.connect(collect.db_path(config).resolve().as_uri() + "?mode=ro", uri=True,
                                     timeout=1.0)) as conn:
            if "collect_runs" not in _stored_tables(conn):
                return False
            statuses = {(symbol, kind): status for symbol, kind, status in conn.execute(
                "SELECT symbol, kind, status FROM collect_runs WHERE day = ?", (day,))}
        required = ((code, "ticks"), (code, "flow_15m"), (code, "day_summary"),
                    *((floor, "put_through") for floor in FLOORS))
        return all(statuses.get(key) in ("ok", "empty") for key in required)
    except (sqlite3.Error, OSError) as exc:
        _mark_store_read_failure(data, exc, collect.db_path(config))
        return False


def _ratio_window_complete(ratio_days: set[str], day: str) -> bool:
    weekdays = []
    cursor = date.fromisoformat(day) - timedelta(days=1)
    while len(weekdays) < 20:
        if cursor.weekday() < 5:
            weekdays.append(cursor.isoformat())
        cursor -= timedelta(days=1)
    return set(weekdays).issubset(ratio_days)


def _part_held(config: dict, symbol: str, day: str, kind: str, data: _Data | None = None) -> bool:
    from contextlib import closing

    from tradingagents import collect

    try:
        with closing(sqlite3.connect(collect.db_path(config).resolve().as_uri() + "?mode=ro", uri=True,
                                     timeout=1.0)) as conn:
            if "collect_runs" not in _stored_tables(conn):
                return False
            row = conn.execute("SELECT status FROM collect_runs WHERE symbol = ? AND day = ? AND kind = ?",
                               (symbol, day, kind)).fetchone()
        return bool(row and row[0] in ("ok", "empty"))
    except (sqlite3.Error, OSError) as exc:
        _mark_store_read_failure(data, exc, collect.db_path(config))
        return False


def _mark_store_read_failure(data: _Data | None, error: Exception, path: Path) -> None:
    if data is not None and path.exists() and "no such table" not in str(error).lower():
        data.store_locked = True


def _stored_bar_stats(config: dict, symbol: str, day: str, data: _Data | None = None) -> tuple[int, float, str | None]:
    from contextlib import closing

    from tradingagents import collect

    try:
        with closing(sqlite3.connect(collect.db_path(config).resolve().as_uri() + "?mode=ro", uri=True,
                                     timeout=1.0)) as conn:
            conn.execute("BEGIN")
            if "bars_1m" not in _stored_tables(conn):
                return 0, 0.0, None
            count, volume, latest = conn.execute(
                "SELECT COUNT(*), COALESCE(TOTAL(volume), 0), MAX(ts) FROM bars_1m WHERE symbol = ? AND day = ?",
                (symbol, day)).fetchone()
        return count, volume, latest
    except (sqlite3.Error, OSError):
        if data is not None:
            data.store_locked = True
        return 0, 0.0, None


def _board_summary(row: dict, day: str) -> dict:
    """Normalize the vendor board's nested book to stored summary fields."""
    result = dict(row, day=day, source="board")
    for side in ("bid", "ask"):
        levels = row.get("bids" if side == "bid" else "asks", [])
        if isinstance(levels, list):
            for index, level in enumerate(levels[:3], 1):
                if isinstance(level, dict):
                    result[f"{side}{index}_price"] = level.get("price")
                    result[f"{side}{index}_volume"] = level.get("volume")
    return result


def _preceding_weekday(now: datetime) -> str:
    days = 3 if now.weekday() == 0 else (now.weekday() - 4 if now.weekday() >= 5 else 1)
    return (now.date() - timedelta(days=days)).isoformat()


def _build(symbol, as_of, *, config=None, now=None, get=None, fetch=True, large_trade_value=200_000_000):
    code = _code(symbol)

    from tradingagents import collect, rank

    now = now if now is not None else rank.hanoi_now()
    if now.tzinfo is not None:
        now = now.astimezone(rank.HANOI)
    today = now.date().isoformat()
    as_of = limit_date(as_of, today)
    live = as_of == today
    until = as_of
    if live and (now.hour < 9 or now.weekday() >= 5):
        until = _preceding_weekday(now)
    config = get_config() if config is None else config
    data = _stored(collect.db_path(config), code, until)
    if "store" in data.missing and collect.db_path(config).exists():
        logger.warning("Could not read market.db for TCBS order-flow data")
    if live and (now.hour < 9 or now.weekday() >= 5):
        data.session_status = "not_yet" if now.weekday() < 5 else "no_session"
    if live and not fetch and now.weekday() < 5 and rank.session_open(today, now) and "store" not in data.missing:
        try:
            from tradingagents import market_stream

            latest = market_stream.latest(collect.db_path(config), [code], now=now, max_age=60).get(code)
            if latest and latest.get("day") == today:
                data.summaries.append(dict(latest, day=today, source="stream_latest"))
                data.sessions = sorted(set(data.sessions + [today]), reverse=True)
                data.session_status = "today"
        except (sqlite3.Error, OSError, ValueError):
            pass
    if live and fetch:
        client = _Client(get=get)
        try:
            _populate_rest(data, code, client, config, now, today, bare_symbol="." not in symbol)
        except NoMarketDataError:
            raise
        except VendorError as exc:
            if isinstance(exc, VendorNotConfiguredError):
                reason = "TCBS sign-in unavailable; run tradingagents login tcbs"
            else:
                reason = str(exc) or "TCBS request failed"
            data.missing["rest"] = reason
        except Exception as exc:
            # Bad vendor payloads and optional local stream failures affect only this source.
            logger.warning("TCBS order-flow data unavailable (%s)", type(exc).__name__)
            data.missing["rest"] = "TCBS returned an unexpected answer"
    day = data.sessions[0] if data.sessions else None
    if live and day and day != today and data.session_status is None:
        if now.weekday() >= 5:
            data.session_status = "no_session"
        elif now.hour < 9:
            data.session_status = "not_yet"
    provisional = live and day is not None and rank.session_open(day, now)
    result = {"symbol": code, "as_of": as_of, "session_day": day, "provisional": provisional,
                  "taken_at": now.isoformat() if live else None, "session_status": data.session_status}
    if day is None:
        reason = data.missing.get("store", _NO_STORED_FIGURES)
        result.update((part, _missing(reason)) for part in ("active", "intraday", "groups", "foreign", *_UNIMPLEMENTED))
    else:
        closed = [date for date in data.sessions if rank.session_closed(date, now)]
        active, intraday, groups = _active_and_groups(data, day, closed, now, provisional)
        result.update(active=active, intraday=intraday, groups=groups, foreign=_foreign(data, day, closed))
        result["large_trades"] = _large_trades(data, day, large_trade_value) if _day_trades(data, day) else _missing("No matched trades stored for the session")
        levels = _price_levels(data, day)
        result["price_levels"] = {"day": day, "source": levels[0]["source"], "levels": levels} if levels else _missing("No matched trades stored for the session")
        result["average_price"] = _average_price(data, day)
        result["order_book"] = _order_book(data, day, provisional, live and day == today)
        result["put_through"] = _put_through(data, day)
    missing_reason = data.missing.get("rest")
    part_reasons = {
        "active": data.missing.get("flow_15m", missing_reason),
        "intraday": data.missing.get("flow_15m", missing_reason),
        "groups": data.missing.get("flow_15m", missing_reason),
        "foreign": data.missing.get("day_summary", missing_reason),
        "large_trades": data.missing.get("ticks", missing_reason),
        "price_levels": data.missing.get("ticks", missing_reason),
        "average_price": data.missing.get("ticks", missing_reason),
        "order_book": data.missing.get("order_book", missing_reason),
        "put_through": data.missing.get("put_through", missing_reason),
    }
    ratio_reason = data.missing.get("flow_ratio_1d", data.missing.get("rest"))
    if ratio_reason and isinstance(result.get("active"), dict):
        for name in ("avg_5", "avg_20"):
            if _is_missing(result["active"].get(name, {})) or _is_missing(result["active"]):
                result["active"].setdefault(name, {})["missing"] = f"DATA_UNAVAILABLE: {ratio_reason}"
    for name, reason in part_reasons.items():
        if reason and isinstance(result.get(name), dict) and _is_missing(result[name]):
            result[name]["missing"] = f"DATA_UNAVAILABLE: {reason}"
    flow_reason = data.missing.get("flow_15m") or missing_reason
    if flow_reason:
        if not _is_missing(result.get("active", {}).get("day", {})) and result["active"].get("day", {}).get("buy_volume") is None:
            result["active"]["day"] = _missing(f"DATA_UNAVAILABLE: {flow_reason}")
        if _is_missing(result.get("intraday", {})):
            result["intraday"]["missing"] = f"DATA_UNAVAILABLE: {flow_reason}"
        groups = result.get("groups", {})
        if not _is_missing(groups):
            for group in _GROUPS:
                if groups[group].get("net_volume") is None:
                    groups[group]["day_missing"] = f"DATA_UNAVAILABLE: {flow_reason}"
    summary_reason = data.missing.get("day_summary") or missing_reason
    if summary_reason and isinstance(result.get("foreign"), dict) and result["foreign"].get("buy_volume") is None:
        result["foreign"]["day_missing"] = f"DATA_UNAVAILABLE: {summary_reason}"
    save_eligible = (live and fetch and day and rank.session_closed(day, now)
                     and data.items and ("store" not in data.missing or not collect.db_path(config).exists()))
    if save_eligible and data.store_locked:
        logger.warning("Could not save TCBS order-flow data because market.db became locked during analysis")
    elif save_eligible:
        try:
            collect.keep(config, data.items, bars=data.bars, wait=4)
        except (sqlite3.Error, OSError) as exc:
            logger.warning("Could not save TCBS order-flow data (%s)", type(exc).__name__)
    if any("missing" not in result[part] for part in
           ("active", "intraday", "groups", "foreign", "large_trades", "price_levels", "average_price",
            "order_book", "put_through")):
        return result, None

    reason = data.missing.get("rest") or data.missing.get("store") or _NO_STORED_FIGURES
    if not live:
        reason += ". TCBS serves only the current day"
    error_type = VendorNotConfiguredError if "login tcbs" in reason else VendorUnavailableError
    return result, error_type(reason)


def build(symbol, as_of, *, config=None, now=None, get=None, fetch=True, large_trade_value=200_000_000) -> dict:
    """Compute the structured order flow for a listing on or before its as-of date."""
    return _build(symbol, as_of, config=config, now=now, get=get, fetch=fetch, large_trade_value=large_trade_value)[0]


def _number(value, unit: str, digits: int = 2) -> str | None:
    if value is None:
        return None
    if unit == "share":
        return f"{value:,.0f} shares"
    if unit == "VND":
        return f"{value:,.0f} VND"
    if unit == "ratio":
        return f"{value:.{digits}%}"
    return f"{value:.{digits}f} {unit}"


def _period(part: dict) -> str:
    if part.get("first_day") and part.get("last_day"):
        return (f"{part.get('sessions', 0)} of {part.get('wanted', part.get('sessions', 0))} sessions, "
                f"{part['first_day']} to {part['last_day']}")
    return part.get("day") or "date unavailable"


def _source(part: dict) -> str:
    return str(part.get("source") or "source unavailable")


def _missing_line(name: str, part: dict) -> str:
    return f"{name}: unavailable — {part.get('missing', 'No data available')}"


def _is_missing(part: dict) -> bool:
    return isinstance(part.get("missing"), str)


def _figure(name: str, value, unit: str, reason: str = "the source did not provide this figure") -> str:
    rendered = _number(value, unit)
    return f"{name} {rendered}" if rendered is not None else f"{name} unavailable — {reason}"


def render(flow: dict) -> str:
    """Render compact, dated figures for an analyst using only the result dict."""
    lines = [f"Order flow for {flow.get('symbol', 'listing')} (as of {flow.get('as_of', 'unknown date')})."]
    day = flow.get("session_day")
    if not day:
        lines.append("No session data is stored on or before the requested date.")
        lines.append("TCBS serves only the current day; no past data was requested.")
        for name in ("active", "intraday", "groups", "foreign", "large_trades", "price_levels",
                     "average_price", "order_book", "put_through"):
            part = flow.get(name, {})
            if isinstance(part, dict) and _is_missing(part):
                lines.append(_missing_line(name, part))
        return "\n".join(lines)

    if day < flow.get("as_of", day) and flow.get("taken_at") is None:
        lines.append(f"The requested date {flow.get('as_of')} had no stored session data; latest stored session used: {day}.")
    if flow.get("provisional"):
        lines.append(f"Reading taken at {flow.get('taken_at')}; these in-session figures are provisional, not final.")
    elif flow.get("taken_at") and flow.get("as_of") != day:
        status = flow.get("session_status")
        if status == "not_yet":
            lines.append(f"{flow.get('as_of')} had not yet had a session; figures below use {day}.")
        elif status == "no_session":
            lines.append(f"{flow.get('as_of')} had no session; figures below use {day}.")
        else:
            lines.append(f"Today's session could not be read; figures below use the latest available session, {day}.")

    active = flow.get("active", {})
    if _is_missing(active):
        lines.append(_missing_line("Active flow", active))
        for key in ("avg_5", "avg_20"):
            if key in active:
                lines.append(_missing_line(f"{key} active buy ratio", active[key]))
    else:
        item = active.get("day", {})
        if _is_missing(item):
            lines.append(_missing_line("Active flow", item))
        else:
            vals = [_figure("buy volume", item.get("buy_volume"), "share"), _figure("sell volume", item.get("sell_volume"), "share"),
                    _figure("net volume", item.get("net_volume"), "share"), _figure("buy ratio", item.get("buy_ratio"), "ratio")]
            minutes = f"; {item['minutes']} minutes received" if item.get("minutes") is not None else ""
            lines.append(f"Active flow ({_period(item)}; {_source(item)}{minutes}): " + ", ".join(vals) + ".")
        for key in ("avg_5", "avg_20"):
            part = active.get(key, {})
            if _is_missing(part):
                lines.append(_missing_line(f"{key} active buy ratio", part))
            else:
                lines.append(f"{key} active buy ratio ({_period(part)}; {_source(part)}): "
                             f"{_figure('buy ratio', part.get('buy_ratio'), 'ratio') }.")

    intraday = flow.get("intraday", {})
    if _is_missing(intraday):
        lines.append(_missing_line("15-minute active flow", intraday))
    else:
        rendered = []
        for window in intraday.get("windows", []):
            fields = [_figure("B", window.get("buy_volume"), "share"),
                      _figure("S", window.get("sell_volume"), "share"),
                      _figure("N", window.get("net_volume"), "share"),
                      _figure("buy ratio", window.get("buy_ratio"), "ratio")]
            rendered.append(f"{window['time']}" + (" (unfinished)" if window.get("unfinished") else "") +
                            " " + ", ".join(fields))
        minutes = f"; {intraday['minutes']} minutes received" if intraday.get("minutes") is not None else ""
        window_text = "; ".join(rendered) if rendered else "unavailable — no 15-minute windows were stored or served"
        lines.append(f"15-minute active flow ({_period(intraday)}; {_source(intraday)}{minutes}; B/S/N in shares): " + window_text + ".")

    groups = flow.get("groups", {})
    descriptions = (("sheep", "individuals"), ("wolf", "mid-sized institutions"), ("shark", "large institutions"))
    if _is_missing(groups):
        lines.append(_missing_line("Investor groups", groups))
    else:
        for key, description in descriptions:
            group = groups.get(key, {})
            if group.get("net_volume") is None:
                lines.append(f"{description} ({key}) net flow: unavailable — "
                             f"{group.get('day_missing') or 'no matched volumes for ' + str(group.get('day', day))}.")
            else:
                lines.append(f"{description} ({key}) net flow ({group.get('day', day)}; {_source(groups)}): "
                             f"{_number(group['net_volume'], 'share')}.")
            for horizon in (5, 20):
                part = group.get(f"net_{horizon}", {})
                if _is_missing(part) or part.get("net_volume") is None:
                    reason = part.get("missing") or "No matched volumes available for the reported sessions"
                    unavailable = {"missing": reason}
                    lines.append(_missing_line(f"{key} net flow over {horizon} sessions", unavailable))
                else:
                    lines.append(f"{key} net flow ({_period(part)}; {_source(part)}): "
                                 f"{_number(part.get('net_volume'), 'share')}.")

    for name, part in (("Foreign flow", flow.get("foreign", {})), ("Large trades", flow.get("large_trades", {})),
                       ("Price levels", flow.get("price_levels", {})), ("Average price", flow.get("average_price", {})),
                       ("Order book", flow.get("order_book", {})), ("Put-through", flow.get("put_through", {}))):
        if not isinstance(part, dict) or _is_missing(part):
            lines.append(_missing_line(name, part if isinstance(part, dict) else {}))
            continue
        if name == "Foreign flow":
            values = [_figure("foreign net volume", part.get("net_volume"), "share",
                              part.get("day_missing", "the source did not provide this figure")),
                      _figure("foreign buy volume", part.get("buy_volume"), "share",
                              part.get("day_missing", "the source did not provide this figure")),
                      _figure("foreign sell volume", part.get("sell_volume"), "share",
                              part.get("day_missing", "the source did not provide this figure"))]
            lines.append(f"Foreign flow ({_period(part)}; {_source(part)}): " + ", ".join(values) + ".")
            for horizon in (5, 20):
                sub = part.get(f"net_{horizon}", {})
                if _is_missing(sub):
                    lines.append(_missing_line(f"Foreign net flow over {horizon} sessions", sub))
                else:
                    lines.append(f"Foreign net flow ({_period(sub)}; {_source(sub)}): "
                                 f"{_figure('net', sub.get('net_volume'), 'share')}.")
            room = part.get("room", {})
            if _is_missing(room):
                lines.append(_missing_line("Foreign room", room))
            else:
                lines.append(f"Foreign room ({_period(room)}; {_source(room)}): "
                             f"{_figure('remaining room', room.get('volume'), 'share')}.")
        elif name == "Average price":
            lines.append(f"Average price ({_period(part)}; {_source(part)}): "
                         f"{_figure('price', part.get('price'), 'VND')}.")
        elif name == "Large trades":
            lines.append(f"Large trades ({_period(part)}; {_source(part)}; "
                         f"threshold {_figure('threshold', part.get('threshold'), 'VND')}): "
                         f"{part.get('count', 0)} trades, total {_figure('value', part.get('value'), 'VND')}, "
                         f"{_figure('buy value', part.get('buy_value'), 'VND')}, "
                         f"{_figure('sell value', part.get('sell_value'), 'VND')}, "
                         f"{_figure('unsided value', part.get('unsided_value'), 'VND')}, "
                         f"{_figure('share of traded value', part.get('share_of_value'), 'ratio')}; largest: " +
                         ("; ".join(f"{trade.get('time') or 'time unavailable'} "
                                    f"{_figure('price', trade.get('price'), 'VND')}, "
                                    f"{_figure('volume', trade.get('volume'), 'share')}, "
                                    f"{_figure('value', trade.get('value'), 'VND')}" for trade in part.get("largest", []))
                          or "none recorded") + ".")
        elif name == "Price levels":
            levels = part.get("levels", [])
            level_text = "; ".join(
                f"{_figure('price', row.get('price'), 'VND')}, {_figure('volume', row.get('volume'), 'share')}, "
                f"{_figure('share of volume', row.get('share_of_volume'), 'ratio')}" for row in levels)
            lines.append(f"Price levels ({_period(part)}; {_source(part)}): " +
                         (level_text or "unavailable — no matched trades") + ".")
        elif name == "Order book":
            imbalance = _number(part.get("imbalance"), "ratio")
            bids = "; ".join(f"{_figure('bid price', row.get('price'), 'VND')}, "
                              f"{_figure('bid volume', row.get('volume'), 'share')}" for row in part.get("bids", [])) or "no bid levels"
            asks = "; ".join(f"{_figure('ask price', row.get('price'), 'VND')}, "
                              f"{_figure('ask volume', row.get('volume'), 'share')}" for row in part.get("asks", [])) or "no ask levels"
            if imbalance is None:
                lines.append(f"Order book ({_period(part)}; {_source(part)}): bids {bids}; asks {asks}; "
                             "imbalance unavailable — bid and ask volumes are both zero or incomplete.")
            else:
                lines.append(f"Order book ({_period(part)}; {_source(part)}): bids {bids}; asks {asks}; imbalance {imbalance}.")
        elif name == "Put-through":
            lines.append(f"Put-through deals ({_period(part)}; {_source(part)}): {part.get('count', 0)} deals, "
                         f"{_figure('volume', part.get('volume'), 'share')}, "
                         f"{_figure('value', part.get('value'), 'VND')}; largest: " +
                         ("; ".join(f"{deal.get('time') or 'time unavailable'} "
                                    f"{_figure('price', deal.get('price'), 'VND')}, "
                                    f"{_figure('volume', deal.get('volume'), 'share')}, "
                                    f"{_figure('value', deal.get('value'), 'VND')}" for deal in part.get("largest", []))
                          or "none recorded") + ".")

    lines.append("TCBS does not publish the thresholds for sheep (individuals), wolf (mid-sized institutions), or shark (large institutions); a large order can be split into several matches.")
    return "\n".join(lines)


def get_order_flow(symbol, curr_date) -> str:
    """Router entry point; typed vendor failures are handled by the router."""
    try:
        result, error = _build(symbol, curr_date)
        if error is not None:
            raise error
        return render(result)
    except (NoMarketDataError, VendorError):
        raise
    except Exception as exc:
        logger.warning("Order-flow computation unavailable (%s)", type(exc).__name__)
        raise VendorUnavailableError("TCBS order-flow data is unavailable") from None
