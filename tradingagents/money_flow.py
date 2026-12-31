"""Point-in-time, read-only money-flow summaries shared by ranking and reports."""

from __future__ import annotations

import logging
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

NOTE = "Money flow is supporting evidence, not proven to predict price; flow alone is not a reason to change a verdict or leave the plan."
MISSING_ONE = "Money flow data is unavailable for this listing."
MISSING_ALL = "Money flow data is unavailable for the basket."

# The columns that must all be known for a stored row to hold a flow figure.
_FIGURES = (("windows", ("buy_volume", "sell_volume")), ("minutes", ("buy_volume", "sell_volume")),
            ("ratios", ("buy_ratio",)), ("summaries", ("foreign_buy", "foreign_sell")), ("summaries", ("foreign_room",)))


@dataclass
class Flow:
    """The results of one point-in-time read, with no network side effects."""

    results: dict[str, dict] = field(default_factory=dict)
    requested: tuple[str, ...] = ()
    basket_day: str | None = None
    day_totals: dict[str, dict] = field(default_factory=dict)

    def has(self, symbol: str) -> bool:
        return bool(self.results.get(_symbol(symbol), {}).get("has"))

    @property
    def empty(self) -> bool:
        return not any(self.has(symbol) for symbol in self.requested)

    def lines(self, symbol: str) -> str:
        result = self.results.get(_symbol(symbol), {})
        if not result.get("has"):
            return ""
        active, groups, foreign = result["active"], result["groups"], result["foreign"]
        day = result["day"]
        ratio = _figure(active.get("day", {}).get("buy_ratio"), "ratio")
        averages = "; ".join(_period_value(active.get(f"avg_{n}"), "ratio", n) for n in (5, 20))
        shark = groups.get("shark", {})
        shark_values = "; ".join(_period_value(shark.get("net_volume") if n == "day" else shark.get(f"net_{n}"), "shares", n)
                                   for n in ("day", 5, 20))
        foreign_values = "; ".join(_period_value(foreign.get("net_volume") if n == "day" else foreign.get(f"net_{n}"), "shares", n)
                                     for n in ("day", 5, 20))
        room = foreign.get("room", {})
        room_text = _number(room.get("volume")) if isinstance(room, dict) else None
        room_day = f" ({room.get('day')})" if isinstance(room, dict) and room.get("day") and room.get("day") != day else ""
        lines = [
            f"Latest session {day}: buy ratio {_value_or_unavailable(ratio)}; 5-session average {averages.split('; ')[0]}; 20-session average {averages.split('; ')[1]}"
            + (f" (from websocket, {active.get('minutes')} minutes)."
               if active.get("day", {}).get("source") == "stream" and _is_number(active.get("minutes")) else "."),
            f"Large institutions (shark) net: latest {_with_unit(shark_values.split('; ')[0], 'shares')}; 5-session {_with_unit(shark_values.split('; ')[1], 'shares')}; 20-session {_with_unit(shark_values.split('; ')[2], 'shares')}.",
            f"Foreign net: latest {_with_unit(foreign_values.split('; ')[0], 'shares')}; 5-session {_with_unit(foreign_values.split('; ')[1], 'shares')}; 20-session {_with_unit(foreign_values.split('; ')[2], 'shares')}.",
            f"Foreign room: {_value_or_unavailable(room_text)}{room_day} shares.",
        ]
        return "\n".join(lines)[:600]

    def summary(self, basket) -> str:
        symbols = [_symbol(symbol) for symbol in basket]
        basket_results = [self.results[s] for s in symbols if self.results.get(s, {}).get("has")]
        basket_day = max((result.get("day") for result in basket_results), default=None)
        if not symbols or not basket_day:
            return ""
        matching = [result for result in basket_results if result.get("day") == basket_day]
        if not matching:
            return ""
        ratios = [r["active"].get("day", {}).get("buy_ratio") for r in matching]
        ratios = [v for v in ratios if v is not None]
        foreign_values = []
        shark_values = []
        for result in matching:
            close = result.get("close")
            foreign = result["foreign"].get("net_volume")
            shark = result["groups"].get("shark", {}).get("net_volume")
            if _is_number(close) and _is_number(foreign):
                foreign_values.append((result["symbol"], foreign * close))
            if _is_number(close) and _is_number(shark):
                shark_values.append((result["symbol"], shark * close))
        foreign_total = sum(value for _, value in foreign_values) if foreign_values else None
        bought = max((item for item in shark_values if item[1] > 0), key=lambda item: item[1], default=None)
        sold = min((item for item in shark_values if item[1] < 0), key=lambda item: item[1], default=None)
        missing_value = len(matching) - len(foreign_values)
        ratio_line = (f"Buy ratio above 0.5: {sum(v > 0.5 for v in ratios)}/{len(ratios)}."
                      if ratios else "Buy ratio above 0.5: unavailable.")
        lines = [f"Basket money flow: {len(matching)}/{len(symbols)} listings with data (latest session {basket_day}).",
                 ratio_line,
                 f"Foreign net value: {_value_or_unavailable(_number(foreign_total))} VND" + (f"; {missing_value} listing(s) missing price or foreign value." if missing_value else ".")]
        if bought:
            lines.append(f"Largest institutional buying: {bought[0]} {_number(bought[1])} VND.")
        if sold:
            lines.append(f"Largest institutional selling: {sold[0]} {_number(sold[1])} VND.")
        return "\n".join(lines[:5])

    def day_record(self, symbols) -> dict:
        """Return the end-of-day figures for the requested basket, ready for the report."""
        requested = [_symbol(symbol) for symbol in symbols]
        items = {symbol: self.day_totals.get(symbol, {}) for symbol in requested}
        sources = {"collect": 0, "websocket": 0}
        usable = 0
        for item in items.values():
            for source in item.get("sources", ()):
                sources[source] += 1
            if item.get("close") is not None and any(item.get(key) is not None for key in ("active_net", "foreign_net")):
                usable += 1
        return {"day": self.day_totals.get("day") or self.basket_day, "items": items,
                "count": usable, "total": len(requested), "sources": sources,
                "open": bool(self.day_totals.get("open")),
                "has_source": any(item.get("sources") for item in items.values())}


def read(config: dict, symbols, day: str, *, before: bool = False, now: datetime | None = None,
         day_totals: bool = False) -> Flow:
    """Read all requested listings from one SQLite snapshot; never fetch or raise."""
    requested = tuple(dict.fromkeys(_symbol(symbol) for symbol in symbols))
    effective_now = now
    if day_totals and effective_now is None:
        try:
            from tradingagents import rank
            effective_now = rank.hanoi_now()
        except Exception:  # pragma: no cover - only protects the missing-data fallback
            effective_now = datetime.now()
    if day_totals and effective_now is not None and effective_now.tzinfo is not None:
        try:
            from tradingagents import rank
            effective_now = effective_now.astimezone(rank.HANOI)
        except Exception:  # pragma: no cover - only protects the missing-data fallback
            pass
    if not requested:
        return Flow(requested=(), day_totals=_empty_day_totals(day, effective_now) if day_totals else {})
    try:
        from tradingagents import collect, rank
        from tradingagents.dataflows import order_flow

        now = effective_now or rank.hanoi_now()
        if now.tzinfo is not None:
            now = now.astimezone(rank.HANOI)
        cutoff = day
        if before or not rank.session_closed(day, now):
            cutoff = _previous_day(day)
        path = collect.db_path(config)
        if not path.exists():
            return Flow(requested=requested, day_totals=_empty_day_totals(day, now) if day_totals else {})
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1.0)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN")
            tables = order_flow._stored_tables(conn)
            day_results = _read_day_totals(conn, tables, requested, day, now) if day_totals else {}
            sessions = order_flow._sessions(conn, tables, cutoff)
            if not sessions:
                return Flow(requested=requested, day_totals=day_results)
            oldest, newest = sessions[-1], sessions[0]
            data = {symbol: order_flow._Data(sessions=list(sessions), snapshot_day=newest, snapshot_loaded=True)
                    for symbol in requested}
            placeholders = ", ".join("?" for _ in requested)
            params = (*requested, oldest, newest)
            for name, table, source in (("windows", "flow_15m", "bsa-ext"),
                                        ("ratios", "flow_ratio_1d", "bsa-month"),
                                        ("summaries", "day_summary", "day_summary")):
                if table not in tables:
                    continue
                for row in conn.execute(f"SELECT * FROM {table} WHERE symbol IN ({placeholders}) AND day BETWEEN ? AND ?", params):
                    item = dict(row, source=source)
                    data[item["symbol"]].__dict__[name].append(item)
            if "day_summary" in tables and "foreign_room" in {row[1] for row in conn.execute("PRAGMA table_info(day_summary)") }:
                for row in conn.execute(f"SELECT * FROM day_summary WHERE symbol IN ({placeholders}) AND day < ? AND foreign_room IS NOT NULL ORDER BY day DESC", (*requested, oldest)):
                    target = data[row["symbol"]]
                    if not any(item.get("foreign_room") is not None for item in target.summaries):
                        target.summaries.append(dict(row, source="day_summary"))
            days_with_windows = {symbol: {r["day"] for r in item.windows if r.get("investor_group") == "all"}
                                 for symbol, item in data.items()}
            stream_pairs = [(symbol, session) for symbol, window_days in days_with_windows.items()
                            for session in sessions if session not in window_days]
            if "stream_1m" in tables and stream_pairs:
                # Not a chain of ORs: SQLite refuses an expression over 1000 deep, about 48 listings.
                pairs = ", ".join("(?, ?)" for _ in stream_pairs)
                pair_params = tuple(value for pair in stream_pairs for value in pair)
                for row in conn.execute(f"SELECT * FROM stream_1m WHERE (symbol, day) IN (VALUES {pairs})", pair_params):
                    data[row["symbol"]].minutes.append(dict(row, source="stream"))
        results = {}
        for symbol, item in data.items():
            candidates = [d for d in sessions if _has_figures(item, d)]
            if not candidates:
                continue
            latest = candidates[0]
            closed = [d for d in item.sessions if d <= cutoff and rank.session_closed(d, now)]
            active, _intraday, groups = order_flow._active_and_groups(item, latest, closed, now, False)
            foreign = order_flow._foreign(item, latest, closed)
            useful = not _missing(active) or not _missing(foreign)
            close = next((r.get("close") for r in item.summaries if r.get("day") == latest and r.get("close") is not None), None)
            results[symbol] = {"symbol": symbol, "day": latest, "active": active, "groups": groups, "foreign": foreign,
                                   "close": close, "has": useful and _fresh_enough(latest, day)}
        basket_day = max((r["day"] for r in results.values() if r.get("has")), default=None)
        return Flow(results=results, requested=requested, basket_day=basket_day, day_totals=day_results)
    except Exception as exc:
        logger.warning("Could not read money flow (%s)", type(exc).__name__)
        return Flow(requested=requested, day_totals=_empty_day_totals(day, effective_now) if day_totals else {})


def _empty_day_totals(day: str, now: datetime | None) -> dict:
    """Preserve the report's date and open-session state when the store cannot be read."""
    return {"day": day, "open": bool(now and now.date().isoformat() == day and (now.hour, now.minute) < (15, 0))}


def _read_day_totals(conn, tables: set[str], symbols: tuple[str, ...], day: str, now: datetime) -> dict[str, dict]:
    """Read one day's collect/websocket totals from the already-open market snapshot."""
    result = {symbol: {"sources": set()} for symbol in symbols}
    result["day"] = day
    if now.date().isoformat() == day and (now.hour, now.minute) < (15, 0):
        result["open"] = True
        for item in result.values():
            if isinstance(item, dict):
                item["sources"] = ()
        return result
    placeholders = ", ".join("?" for _ in symbols)
    params = (*symbols, day)
    if "flow_15m" in tables:
        from tradingagents.dataflows import order_flow

        rows_by_symbol = {symbol: [] for symbol in symbols}
        for raw in conn.execute(f"SELECT symbol, buy_volume, sell_volume FROM flow_15m "
                                f"WHERE symbol IN ({placeholders}) AND day = ? AND investor_group = 'all'", params):
            rows_by_symbol[raw["symbol"]].append(dict(raw))
        for symbol, rows in rows_by_symbol.items():
            if rows and all(_is_number(row.get("buy_volume")) and _is_number(row.get("sell_volume")) for row in rows):
                total = order_flow._sum_volumes(rows)
                result[symbol].update(active_buy=total["buy_volume"], active_sell=total["sell_volume"])
                result[symbol]["sources"].add("collect")
    if "day_summary" in tables:
        for raw in conn.execute(f"SELECT symbol, close, foreign_buy, foreign_sell FROM day_summary "
                                f"WHERE symbol IN ({placeholders}) AND day = ?", params):
            row = dict(raw)
            item = result[row["symbol"]]
            if row["close"] is not None:
                item["close"] = row["close"]
            if row["foreign_buy"] is not None and row["foreign_sell"] is not None:
                item.update(foreign_buy=row["foreign_buy"], foreign_sell=row["foreign_sell"])
                item["sources"].add("collect")
    if "stream_latest" in tables:
        for raw in conn.execute(f"SELECT * FROM stream_latest WHERE symbol IN ({placeholders}) AND day = ?", params):
            row = dict(raw)
            item = result[row["symbol"]]
            history_alive = _after_1445(row.get("history_at"), day)
            board_alive = _after_1445(row.get("board_at"), day)
            if history_alive and row.get("buy_total") is not None and row.get("sell_total") is not None \
                    and "active_buy" not in item:
                item.update(active_buy=row["buy_total"], active_sell=row["sell_total"])
                item["sources"].add("websocket")
            if board_alive and row.get("foreign_buy") is not None and row.get("foreign_sell") is not None \
                    and "foreign_buy" not in item:
                item.update(foreign_buy=row["foreign_buy"], foreign_sell=row["foreign_sell"])
                item["sources"].add("websocket")
            if board_alive and row.get("price") is not None and "close" not in item:
                item["close"] = row["price"]
    if "stream_1m" in tables:
        rows_by_symbol = {symbol: [] for symbol in symbols}
        for raw in conn.execute(f"SELECT * FROM stream_1m WHERE symbol IN ({placeholders}) AND day = ? "
                                "AND time >= '14:45' ORDER BY time DESC", params):
            rows_by_symbol[raw["symbol"]].append(dict(raw))
        for symbol, rows in rows_by_symbol.items():
            if not rows:
                continue
            row = rows[0]
            item = result[symbol]
            active_row = next((candidate for candidate in rows if candidate.get("buy_total") is not None
                               and candidate.get("sell_total") is not None), None)
            foreign_row = next((candidate for candidate in rows if candidate.get("foreign_buy") is not None
                                and candidate.get("foreign_sell") is not None), None)
            price_row = next((candidate for candidate in rows if candidate.get("price") is not None), None)
            if "active_buy" not in item and active_row is not None:
                item.update(active_buy=active_row["buy_total"], active_sell=active_row["sell_total"])
                item["sources"].add("websocket")
            if "foreign_buy" not in item and foreign_row is not None:
                item.update(foreign_buy=foreign_row["foreign_buy"], foreign_sell=foreign_row["foreign_sell"])
                item["sources"].add("websocket")
            if "close" not in item and price_row is not None:
                item["close"] = price_row["price"]
    if "bars_1m" in tables:
        bar_columns = {row[1] for row in conn.execute("PRAGMA table_info(bars_1m)")}
        clock_column = "time" if "time" in bar_columns else "ts"
        cutoff = "14:45" if clock_column == "time" else f"{day} 14:45"
        for raw in conn.execute(f"SELECT symbol, close FROM bars_1m WHERE symbol IN ({placeholders}) AND day = ? "
                                f"AND {clock_column} >= ? ORDER BY {clock_column} DESC", (*params, cutoff)):
            row = dict(raw)
            if result[row["symbol"]].get("close") is None and row["close"] is not None:
                result[row["symbol"]]["close"] = row["close"]
    for symbol, item in result.items():
        if symbol == "day":
            continue
        item["active_net"] = _net(item.get("active_buy"), item.get("active_sell"))
        item["foreign_net"] = _net(item.get("foreign_buy"), item.get("foreign_sell"))
        item["sources"] = tuple(sorted(item["sources"]))
    return result


def _after_1445(value, day: str) -> bool:
    if not value:
        return False
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if stamp.tzinfo is not None:
            from tradingagents import rank
            stamp = stamp.astimezone(rank.HANOI)
        return stamp.date().isoformat() == day and stamp.time().replace(tzinfo=None) >= datetime.strptime("14:45", "%H:%M").time()
    except (TypeError, ValueError, OverflowError):
        return False


def _has_figures(item, day: str) -> bool:
    """A row alone does not make a session: the stream keeps lost minutes with every figure NULL."""
    return any(row.get("day") == day and all(row.get(column) is not None for column in columns)
               for name, columns in _FIGURES for row in getattr(item, name))


def _symbol(symbol: str) -> str:
    return str(symbol).upper().split(".", 1)[0]


def _previous_day(day: str) -> str:
    return (datetime.fromisoformat(day) - timedelta(days=1)).date().isoformat()


def _fresh_enough(latest: str, cutoff: str) -> bool:
    return (datetime.fromisoformat(cutoff).date() - datetime.fromisoformat(latest).date()).days <= 10


def _missing(value) -> bool:
    return not isinstance(value, dict) or isinstance(value.get("missing"), str)


def _net(buy, sell):
    return buy - sell if _is_number(buy) and _is_number(sell) else None


def _number(value) -> str | None:
    return f"{value:,.0f}" if _is_number(value) else None


def _figure(value, kind):
    if not _is_number(value):
        return None
    return f"{value:.2%}" if kind == "ratio" else _number(value)


def _period_value(part, kind, label=None):
    if isinstance(part, (int, float)):
        return _figure(part, kind) or "unavailable"
    if not isinstance(part, dict) or isinstance(part.get("missing"), str):
        return "unavailable"
    value = part.get("value")
    if value is None:
        value = part.get("buy_ratio") if kind == "ratio" else part.get("net_volume")
    shown = _figure(value, kind) or "unavailable"
    if label in (5, 20) and part.get("sessions") is not None:
        return f"{shown} ({part['sessions']} of {part.get('wanted', label)} sessions)"
    return shown


def _value_or_unavailable(value):
    return value if value is not None else "unavailable"


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _with_unit(value, unit):
    return value if value == "unavailable" or value.endswith(unit) else f"{value} {unit}"
