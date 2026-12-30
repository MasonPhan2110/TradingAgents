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


def read(config: dict, symbols, day: str, *, before: bool = False, now: datetime | None = None) -> Flow:
    """Read all requested listings from one SQLite snapshot; never fetch or raise."""
    requested = tuple(dict.fromkeys(_symbol(symbol) for symbol in symbols))
    if not requested:
        return Flow(requested=())
    try:
        from tradingagents import collect, rank
        from tradingagents.dataflows import order_flow

        now = now or rank.hanoi_now()
        if now.tzinfo is not None:
            now = now.astimezone(rank.HANOI)
        cutoff = day
        if before or not rank.session_closed(day, now):
            cutoff = _previous_day(day)
        path = collect.db_path(config)
        if not path.exists():
            return Flow(requested=requested)
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1.0)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN")
            tables = order_flow._stored_tables(conn)
            sessions = order_flow._sessions(conn, tables, cutoff)
            if not sessions:
                return Flow(requested=requested)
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
            if "day_summary" in tables:
                for row in conn.execute(f"SELECT * FROM day_summary WHERE symbol IN ({placeholders}) AND day < ? AND foreign_room IS NOT NULL ORDER BY day DESC", (*requested, oldest)):
                    target = data[row["symbol"]]
                    if not any(item.get("foreign_room") is not None for item in target.summaries):
                        target.summaries.append(dict(row, source="day_summary"))
            days_with_windows = {symbol: {r["day"] for r in item.windows if r.get("investor_group") == "all"}
                                 for symbol, item in data.items()}
            stream_pairs = [(symbol, session) for symbol, window_days in days_with_windows.items()
                            for session in sessions if session not in window_days]
            if "stream_1m" in tables and stream_pairs:
                conditions = " OR ".join("(symbol = ? AND day = ?)" for _ in stream_pairs)
                pair_params = tuple(value for pair in stream_pairs for value in pair)
                for row in conn.execute(f"SELECT * FROM stream_1m WHERE {conditions}", pair_params):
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
            results[symbol] = dict(symbol=symbol, day=latest, active=active, groups=groups, foreign=foreign,
                                   close=close, has=useful and _fresh_enough(latest, day))
        basket_day = max((r["day"] for r in results.values() if r.get("has")), default=None)
        return Flow(results=results, requested=requested, basket_day=basket_day)
    except Exception as exc:
        logger.warning("Could not read money flow (%s)", type(exc).__name__)
        return Flow(requested=requested)


def _has_figures(item, day: str) -> bool:
    """A row alone does not make a session: the stream keeps lost minutes with every figure NULL."""
    return any(row["day"] == day and all(row.get(column) is not None for column in columns)
               for name, columns in _FIGURES for row in getattr(item, name))


def _symbol(symbol: str) -> str:
    return str(symbol).upper().split(".", 1)[0]


def _previous_day(day: str) -> str:
    return (datetime.fromisoformat(day) - timedelta(days=1)).date().isoformat()


def _fresh_enough(latest: str, cutoff: str) -> bool:
    return (datetime.fromisoformat(cutoff).date() - datetime.fromisoformat(latest).date()).days <= 10


def _missing(value) -> bool:
    return not isinstance(value, dict) or isinstance(value.get("missing"), str)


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
