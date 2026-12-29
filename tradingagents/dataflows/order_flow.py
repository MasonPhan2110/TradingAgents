"""Point-in-time TCBS order flow, computed from dated market data."""

from __future__ import annotations

import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from pathlib import Path
from statistics import mean

from tradingagents.dataflows.config import get_config
from tradingagents.dataflows.date_window import as_of as limit_date
from tradingagents.dataflows.errors import NoMarketDataError, VendorUnavailableError

_GROUPS = ("sheep", "wolf", "shark")
_RANGES = (5, 20)
_HISTORY = max(_RANGES) + 1  # Leave room for the session day while it is open.
_UNIMPLEMENTED = ("large_trades", "price_levels", "average_price", "order_book", "put_through")


@dataclass
class _Data:
    """Dated source rows for one reading, with reasons for unavailable parts."""

    sessions: list[str] = field(default_factory=list)  # Newest first.
    windows: list[dict] = field(default_factory=list)
    ratios: list[dict] = field(default_factory=list)
    summaries: list[dict] = field(default_factory=list)
    minutes: list[dict] = field(default_factory=list)
    trades: list[dict] = field(default_factory=list)
    put_through: list[dict] = field(default_factory=list)
    floor_statuses: dict[str, str] = field(default_factory=dict)
    missing: dict[str, str] = field(default_factory=dict)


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
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1.0)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN")
            tables = {row["name"] for row in _read(conn, "SELECT name FROM sqlite_master WHERE type = 'table'")}
            sessions = _sessions(conn, tables, until)
            if not sessions:
                return _Data()

            day, oldest = sessions[0], sessions[-1]
            data = _Data(sessions=sessions)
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
    for (group, date), rows in grouped.items():
        daily[group][date] = dict(day=date, source=rows[0]["source"], **_sum_volumes(rows))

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

    for date in closed:
        if date == day or date in daily["all"]:
            continue
        stream_windows, stream_metadata = _window_rows(data, date)
        if stream_windows:
            daily["all"][date] = dict(**stream_metadata, **_sum_volumes(stream_windows))

    ratios = {row["day"]: row for row in data.ratios if row["investor_group"] == "all"}
    for date, row in daily["all"].items():
        if row["net_volume"] is not None or date not in ratios:
            ratios[date] = row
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
            daily[row["day"]] = dict(day=row["day"], source=row["source"], buy_volume=buy,
                                     sell_volume=sell, net_volume=_net(buy, sell))

    room = max((row for row in data.summaries if row.get("foreign_room") is not None),
               key=lambda row: row["day"], default=None)
    if not daily and room is None:
        return _missing("No foreign trading or foreign room stored")
    result = daily.get(day, dict(day=day, source="day_summary", buy_volume=None, sell_volume=None, net_volume=None)).copy()
    result["room"] = (dict(day=room["day"], source=room["source"], volume=room["foreign_room"]) if room is not None
                      else _missing("No foreign room stored"))
    result["sessions"] = [dict(day=date, source=daily[date]["source"], net_volume=daily[date]["net_volume"])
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
            large.append(dict(day=day, time=row.get("time"), price=row["price"], volume=row["volume"],
                              value=value, side=side, source=row.get("source", "ticks")))
    large.sort(key=lambda row: (-row["value"], row.get("time") or ""))
    buy_value = sum(row["value"] for row in large if row["side"] == "buy")
    sell_value = sum(row["value"] for row in large if row["side"] == "sell")
    unsided_value = sum(row["value"] for row in large if row["side"] == "unsided")
    value = sum(row["value"] for row in large)
    source = trades[0].get("source", "ticks") if trades else "ticks"
    return dict(day=day, source=source, threshold=threshold, count=len(large), value=value,
                buy_value=buy_value, sell_value=sell_value, unsided_value=unsided_value,
                share_of_value=value / all_value if all_value else None, largest=large[:5])


def _price_levels(data: _Data, day: str) -> list[dict]:
    totals = defaultdict(float)
    trades = _day_trades(data, day)
    for row in trades:
        totals[row["price"]] += row["volume"]
    overall = sum(totals.values())
    source = trades[0].get("source", "ticks") if trades else "ticks"
    return [dict(day=day, source=source, price=price, volume=volume,
                 share_of_volume=volume / overall if overall else None)
            for price, volume in sorted(totals.items(), key=lambda item: (-item[1], item[0]))[:3]]


def _average_price(data: _Data, day: str) -> dict:
    trades = _day_trades(data, day)
    volume = sum(row["volume"] for row in trades)
    if volume:
        return dict(day=day, price=sum(row["price"] * row["volume"] for row in trades) / volume,
                    source=trades[0].get("source", "ticks"))
    summary = next((row for row in data.summaries if row.get("day") == day and row.get("average") is not None), None)
    if summary:
        return dict(day=day, price=summary["average"], source=summary.get("source", "day_summary"))
    return _missing("No matched trades or stored average price for the session")


def _order_book(data: _Data, day: str, provisional: bool, today: bool) -> dict:
    if not provisional or not today:
        return _missing("Order book is available only from today's in-session data")
    row = next((row for row in reversed(data.summaries) if row.get("day") == day
                and row.get("source") not in (None, "day_summary")), None)
    if row is None:
        return _missing("No current-session order book was served")
    bids = [dict(price=row.get(f"bid{i}_price"), volume=row.get(f"bid{i}_volume")) for i in range(1, 4)]
    asks = [dict(price=row.get(f"ask{i}_price"), volume=row.get(f"ask{i}_volume")) for i in range(1, 4)]
    # Empty levels add nothing. A quoted level with no quantity leaves its side unknown.
    unknown_volume = any(level["volume"] is None and level["price"] not in (None, 0)
                         for level in bids + asks)
    bid = sum(level["volume"] or 0 for level in bids)
    ask = sum(level["volume"] or 0 for level in asks)
    imbalance = (bid - ask) / (bid + ask) if not unknown_volume and bid + ask else None
    return dict(day=day, source=row.get("source"), bids=bids, asks=asks,
                imbalance=imbalance)


def _put_through(data: _Data, day: str) -> dict:
    deals = [row for row in data.put_through if row.get("day") == day]
    if not deals:
        from tradingagents.dataflows.vendors.tcbs_market import FLOORS
        missing = [floor for floor in FLOORS if data.floor_statuses.get(floor) not in ("ok", "empty")]
        if missing:
            return _missing("No put-through deals; missing floor responses: " + ", ".join(missing))
    values = [row.get("value") for row in deals]
    source = deals[0].get("source", "put_through") if deals else "put_through"
    return dict(day=day, source=source, count=len(deals), volume=(sum(row["volume"] for row in deals)
                if all(row.get("volume") is not None for row in deals) else None),
                value=(sum(values) if all(value is not None for value in values) else None),
                largest=sorted((dict(row) for row in deals), key=lambda row: -(row.get("value") or 0))[:5])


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
        until = (now.date() - timedelta(days=1 if now.weekday() < 5 else now.weekday() - 4)).isoformat()
    config = get_config() if config is None else config
    data = _stored(collect.db_path(config), code, until)
    day = data.sessions[0] if data.sessions else None
    provisional = live and day is not None and rank.session_open(day, now)
    result = dict(symbol=code, as_of=as_of, session_day=day, provisional=provisional,
                  taken_at=now.isoformat() if live else None)
    if day is None:
        reason = data.missing.get("store", "No data stored on or before the requested day")
        result.update((part, _missing(reason)) for part in ("active", "intraday", "groups", "foreign", *_UNIMPLEMENTED))
    else:
        closed = [date for date in data.sessions if rank.session_closed(date, now)]
        active, intraday, groups = _active_and_groups(data, day, closed, now, provisional)
        result.update(active=active, intraday=intraday, groups=groups, foreign=_foreign(data, day, closed))
        result["large_trades"] = _large_trades(data, day, large_trade_value) if _day_trades(data, day) else _missing("No matched trades stored for the session")
        levels = _price_levels(data, day)
        result["price_levels"] = dict(day=day, source=levels[0]["source"], levels=levels) if levels else _missing("No matched trades stored for the session")
        result["average_price"] = _average_price(data, day)
        result["order_book"] = _order_book(data, day, provisional, live and day == today)
        result["put_through"] = _put_through(data, day)
    if any("missing" not in result[part] for part in
           ("active", "intraday", "groups", "foreign", "large_trades", "price_levels", "average_price",
            "order_book", "put_through")):
        return result, None

    reason = data.missing.get("store", "No order flow figures were stored for this listing on or before the requested day")
    if not live:
        reason += ". TCBS serves only the current day"
    return result, VendorUnavailableError(reason)


def build(symbol, as_of, *, config=None, now=None, get=None, fetch=True, large_trade_value=200_000_000) -> dict:
    """Compute the structured order flow for a listing on or before its as-of date."""
    return _build(symbol, as_of, config=config, now=now, get=get, fetch=fetch, large_trade_value=large_trade_value)[0]
