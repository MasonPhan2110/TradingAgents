"""Pure in-memory state transitions for the UI's five-second market beat.

The beat receives rows already read by ``market_stream``.  It never opens a file,
starts a thread, or talks to a vendor; the scan loop owns all of those concerns.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

from tradingagents import rank, scan
from tradingagents.ui import held_alerts

MAX_AGE = 60
INDEXES = ("VNINDEX", "VN30")


@dataclass(frozen=True)
class Reading:
    price: float
    ref: float | None
    ceil: float | None
    floor: float | None
    read_at: datetime
    source: str
    seen_at: datetime | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class IndexReading:
    last: float
    prev: float | None
    change: float | None
    date: str
    read_at: datetime
    source: str
    seen_at: datetime | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class FastState:
    day: str
    rev: int
    basis: scan.Basis | None
    readings: dict[str, Reading]
    indices: dict[str, IndexReading]
    alerts: dict[held_alerts.Key, held_alerts.Held]
    buys_held: dict[held_alerts.Key, held_alerts.Held]
    range: dict[str, tuple[float, float]]
    last_good: datetime | None
    recorded: frozenset[tuple[str, str, str]]
    unwritten: dict[tuple[str, str, str], dict]
    blocked: frozenset[str] = field(default_factory=frozenset)
    blocked_indices: frozenset[str] = field(default_factory=frozenset)
    served_listings: frozenset[str] = field(default_factory=frozenset)
    served_indices: frozenset[str] = field(default_factory=frozenset)
    data_rev: int = 0   # as ``rev``, but not raised by the served sets, which ``serving`` tells by the clock

    @classmethod
    def empty(cls, day: str, basis: scan.Basis | None = None, *, recorded=(), points=()) -> FastState:
        ranges: dict[str, tuple[float, float]] = {}
        for point in points or ():
            prices = point.get("prices", {}) if isinstance(point, dict) else {}
            for symbol, value in prices.items():
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    old = ranges.get(symbol)
                    ranges[symbol] = (value, value) if old is None else (min(old[0], value), max(old[1], value))
        return cls(day, 0, basis, {}, {}, {}, {}, ranges, None, frozenset(recorded), {},
                   frozenset(), frozenset(), frozenset(), frozenset())

    def serving(self, now: datetime) -> tuple[frozenset[str], frozenset[str]]:
        if not rank.session_open(self.day, now) or time_in_lunch(now):
            return frozenset(), frozenset()
        listings = frozenset(symbol for symbol, reading in self.readings.items()
                             if symbol not in self.blocked and reading.source == "websocket" and
                             _age(reading.read_at, now) <= MAX_AGE)
        indices = frozenset(symbol for symbol, reading in self.indices.items()
                            if symbol not in self.blocked_indices and reading.source == "websocket" and
                            reading.date == self.day and _age(reading.read_at, now) <= MAX_AGE)
        return listings, indices


def time_in_lunch(now: datetime) -> bool:
    return (now.hour, now.minute) >= (11, 30) and (now.hour, now.minute) < (13, 0)


def _age(read_at: datetime, now: datetime) -> float:
    left, right = _timestamps(read_at, now)
    return max(0.0, (right - left).total_seconds())


def _timestamps(left: datetime, right: datetime) -> tuple[datetime, datetime]:
    if left.tzinfo is None and right.tzinfo is not None:
        left = left.replace(tzinfo=right.tzinfo)
    elif right.tzinfo is None and left.tzinfo is not None:
        right = right.replace(tzinfo=left.tzinfo)
    return left, right


def _at(row: dict[str, Any], now: datetime) -> datetime:
    value = row.get("board_at") or row.get("read_at")
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    return now


def _quote(row: dict, now: datetime) -> Reading | None:
    quote = scan.stream_quote(row, row.get("day", ""), now)
    if quote is None:
        return None
    return Reading(quote["price"], quote.get("ref"), quote.get("ceil"), quote.get("floor"), _at(row, now),
                   quote.get("source", "websocket"), now)


def _index(row: dict, previous: float | None, day: str, now: datetime) -> IndexReading | None:
    value = scan.stream_index(row, previous, day, now)
    if value is None:
        return None
    return IndexReading(value["last"], value.get("prev"), value.get("change"), value["date"], _at(row, now),
                        value.get("source", "websocket"), now)


def _later(left: datetime, right: datetime) -> bool:
    left, right = _timestamps(left, right)
    return left > right


def _latest(old: datetime | None, new: datetime) -> datetime:
    return new if old is None or _later(new, old) else old


def _newer(old: Reading | IndexReading | None, new: Reading | IndexReading) -> bool:
    if old is None or _later(new.read_at, old.read_at):
        return True
    left, right = _timestamps(new.read_at, old.read_at)
    if left != right:
        return False
    if old.seen_at is not None and new.seen_at is not None:
        if _later(new.seen_at, old.seen_at):
            return True
        if _later(old.seen_at, new.seen_at):
            return False
    if isinstance(old, Reading) and isinstance(new, Reading):
        return (new.price, new.ref, new.ceil, new.floor) != (old.price, old.ref, old.ceil, old.floor)
    if isinstance(old, IndexReading) and isinstance(new, IndexReading):
        return (new.last, new.prev, new.change, new.date) != (old.last, old.prev, old.change, old.date)
    return False


def _plan_stops(watch: rank.Watch | None, prices: dict[str, float] | None = None) -> dict[str, float | None]:
    """The plan's first stop level of each pick; ``None`` when the plan gives none."""
    stops = {}
    for pick in watch.picks if watch else []:
        if pick.get("symbol"):
            stops[pick["symbol"]] = scan.stop_of(None, pick, (prices or {}).get(pick["symbol"]))
    return stops


def _evaluate(state: FastState, now: datetime, served: set[str], served_indices: set[str]):
    basis = state.basis
    if basis is None:
        return state.alerts, state.buys_held
    table = {s: {"price": r.price, "ref": r.ref, "ceil": r.ceil, "floor": r.floor}
             for s, r in state.readings.items() if s in served}
    indices = {s: {"last": r.last, "prev": r.prev, "change": r.change, "date": r.date}
               for s, r in state.indices.items() if s in served_indices}
    capital = basis.cash
    if capital is None and basis.held:
        capital = 0
    if capital is not None:
        capital += sum(item.get("shares", 0) * state.readings[symbol].price
                       for symbol, item in basis.held.items() if symbol in state.readings)
    _rows, found, _replan = scan.evaluate(basis.watch, basis.held, table, indices, {}, basis.levels, now, capital)
    found = [alert for alert in found if alert.symbol in served or alert.symbol in served_indices
             if alert.kind not in scan.SLOW_ONLY and alert.kind != "no_quote"]
    alerts = held_alerts.observe(state.alerts, found, served | served_indices, now, scan.SLOW_ONLY)
    prices = {s: r.price for s, r in state.readings.items() if s in served}
    stops = _plan_stops(basis.watch, prices)
    buys = held_alerts.hold_buys(state.buys_held, prices, stops, now)
    return alerts, buys


def _finish(old: FastState, new: FastState, *, force_changed=False) -> FastState:
    """``new`` with its revision: one up when what a screen shows differs from ``old``; a time alone does not count."""
    changed = (_readings_view(new.readings) != _readings_view(old.readings) or
               _indices_view(new.indices) != _indices_view(old.indices) or
               _alerts_view(new.alerts) != _alerts_view(old.alerts) or
               _alerts_view(new.buys_held) != _alerts_view(old.buys_held))
    served = new.served_listings != old.served_listings or new.served_indices != old.served_indices
    return replace(new, rev=old.rev + int(changed or served or force_changed), data_rev=old.data_rev + int(changed))


def _readings_view(readings):
    return tuple(sorted((s, r.price, r.ref, r.ceil, r.floor, r.source) for s, r in readings.items()))


def _indices_view(indices):
    return tuple(sorted((s, r.last, r.prev, r.change, r.date, r.source) for s, r in indices.items()))


def _alerts_view(alerts):
    return tuple(sorted((key, item.level, item.message, item.holds) for key, item in alerts.items()))


def beat(state: FastState, rows: dict[str, dict] | None, index_rows: dict[str, dict] | None, now: datetime) -> FastState:
    """Apply one market-store read. ``None`` means that the store could not be read."""
    if state.basis is None or state.day != now.date().isoformat():
        return state
    old_serving = state.serving(now)
    readings = dict(state.readings)
    indices = dict(state.indices)
    blocked = set(state.blocked)
    blocked_indices = set(state.blocked_indices)
    followed = set(state.basis.symbols) | set(state.basis.held)
    followed.update(pick.get("symbol") for pick in (state.basis.watch.picks if state.basis.watch else [])
                    if pick.get("symbol"))
    readings = {symbol: reading for symbol, reading in readings.items() if symbol in followed}
    indices = {symbol: reading for symbol, reading in indices.items() if symbol in INDEXES}
    rows = {symbol: row for symbol, row in (rows or {}).items() if symbol in followed} if rows is not None else None
    index_rows = {symbol: row for symbol, row in (index_rows or {}).items() if symbol in INDEXES} \
        if index_rows is not None else None
    if rows is not None:
        blocked.update(set(state.readings) - set(rows))
    last_good = state.last_good
    for symbol, row in (rows or {}).items():
        reading = _quote(row, now)
        if reading is not None:
            last_good = _latest(last_good, reading.read_at)
            if _newer(readings.get(symbol), reading):
                readings[symbol] = reading
            elif readings.get(symbol) is not None and readings[symbol].source == "rest":
                readings[symbol] = replace(readings[symbol], source="websocket")
            blocked.discard(symbol)
        else:
            blocked.add(symbol)
    for symbol, row in (index_rows or {}).items():
        reading = _index(row, state.basis.index_prev.get(symbol), state.day, now)
        if reading is not None:
            last_good = _latest(last_good, reading.read_at)
            if _newer(indices.get(symbol), reading):
                indices[symbol] = reading
            elif indices.get(symbol) is not None and indices[symbol].source == "rest":
                indices[symbol] = replace(indices[symbol], source="websocket")
            blocked_indices.discard(symbol)
        else:
            blocked_indices.add(symbol)
    if index_rows is not None:
        blocked_indices.update(set(state.indices) - set(index_rows))
    candidate = replace(state, readings=readings, indices=indices,
                        blocked=frozenset(blocked), blocked_indices=frozenset(blocked_indices),
                        last_good=last_good)
    if rows is None and index_rows is None:
        served_now, indices_now = candidate.serving(now)
        candidate = replace(candidate, served_listings=served_now, served_indices=indices_now)
        return _finish(state, candidate)
    served, served_indices = candidate.serving(now)
    candidate = replace(candidate, served_listings=served, served_indices=served_indices)
    alerts, buys = _evaluate(candidate, now, set(served), set(served_indices))
    ranges = dict(candidate.range)
    for symbol, reading in readings.items():
        old = ranges.get(symbol)
        ranges[symbol] = (reading.price, reading.price) if old is None else (min(old[0], reading.price), max(old[1], reading.price))
    recorded, unwritten = _record_new(candidate.recorded, candidate.unwritten, alerts, now)
    return _finish(state, replace(candidate, alerts=alerts, buys_held=buys, range=ranges, recorded=recorded,
                                  unwritten=unwritten), force_changed=old_serving != candidate.serving(now))


def merge_scan(state: FastState, result, now: datetime, book, recorded, points) -> FastState:
    """Merge a completed slow scan without discarding a newer fast reading."""
    basis = getattr(result, "basis", None)
    if basis is None or getattr(result, "day", None) != state.day:
        return state
    if book is None and state.basis is not None:
        basis = replace(basis, held=state.basis.held, cash=state.basis.cash,
                        symbols=list(dict.fromkeys(set(state.basis.held) | set(basis.symbols))))
    served_before, served_indices_before = state.serving(now)
    followed = set(basis.symbols) | set(basis.held) | {symbol for pick in (basis.watch.picks if basis.watch else [])
                                                       for symbol in [pick.get("symbol")] if symbol}
    readings = {symbol: item for symbol, item in state.readings.items() if symbol in followed}
    indices = {symbol: item for symbol, item in state.indices.items() if symbol in INDEXES}
    scan_at = _scan_time(result, now)

    def read_time(symbol: str) -> datetime:
        """When the scan read ``symbol``; ``result.at``, only to the minute, when it does not say."""
        return _parse_at(basis.read_at[symbol], now) if symbol in basis.read_at else scan_at

    for symbol, quote in (getattr(result, "quotes", {}) or {}).items():
        if quote.get("price") is None:
            continue
        item = Reading(quote["price"], quote.get("ref"), quote.get("ceil"), quote.get("floor"), read_time(symbol),
                       quote.get("source", "rest"), read_time(symbol))
        current = readings.get(symbol)
        if (_newer(current, item) or
                (current is not None and current.source == "rest" and current.read_at == item.read_at)):
            readings[symbol] = item
    scan_indices = getattr(result, "indices", {}) or {}
    served_indices_at_scan = state.serving(now)[1]
    earlier_bars = {symbol for symbol, item in scan_indices.items() if item.get("date", state.day) < state.day}
    for symbol, item in scan_indices.items():
        if item.get("last") is None or symbol in served_indices_at_scan or symbol in earlier_bars:
            continue
        reading = IndexReading(item["last"], item.get("prev"), item.get("change"), item.get("date", state.day),
                               read_time(symbol), "rest", read_time(symbol))
        current = indices.get(symbol)
        if _newer(current, reading) or (current is not None and current.read_at == reading.read_at):
            indices[symbol] = reading
    ranges = dict(state.range)
    for point in points or ():
        values = point.get("prices", {}) if isinstance(point, dict) else {}
        for symbol, value in values.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                old = ranges.get(symbol)
                ranges[symbol] = (value, value) if old is None else (min(old[0], value), max(old[1], value))
    merged = replace(state, basis=basis, readings=readings, indices=indices, range=ranges,
                     recorded=frozenset(recorded or ()))
    served, served_indices = merged.serving(now)
    # The scan's price alerts do not decide for a symbol whose stored reading is newer than the one it was computed
    # from, nor for an index the websocket serves (the scan's daily bar is not the value kept). ``settle`` leaves
    # the price alerts of such a symbol as they are and still takes the slow-only ones.
    newer = {symbol for symbol, reading in (merged.readings | merged.indices).items()
             if _later(reading.read_at, read_time(symbol))}
    # Nor do they decide for a holding when the scan had no account: it read the listing, if at all, as a pick.
    unpriced = set(state.basis.held) if book is None and state.basis is not None else set()
    kept = newer | served_indices | served_before | served_indices_before | (earlier_bars & set(merged.indices)) | unpriced
    scan_alerts = [alert for alert in (getattr(result, "alerts", ()) or ())
                   if alert.kind in scan.SLOW_ONLY or alert.symbol not in
                   (newer | served_indices | served_indices_before | (earlier_bars & set(merged.indices)) | unpriced)]
    followed_now = set(basis.symbols) | set(basis.held) | set(INDEXES)
    # A holding such a scan did not read at all keeps its slow-only alerts too.
    covered = followed_now - (unpriced - set(result.basis.symbols))
    alerts = held_alerts.settle(merged.alerts, scan_alerts, covered, served | kept, now, scan.SLOW_ONLY)
    alerts = {key: item for key, item in alerts.items() if item.symbol in followed_now}
    prices = {symbol: reading.price for symbol, reading in readings.items()}
    stops = _plan_stops(basis.watch, prices)
    # On the fallback the scan's price decides at once, as for the other price alerts: no beat counts two calm minutes.
    # A newer REST price alone does not put a served listing there: the next beat serves it again.
    decided = {symbol for symbol, quote in (getattr(result, "quotes", {}) or {}).items()
               if quote.get("price") is not None and symbol not in served | newer | state.serving(now)[0]}
    buys = {key: item for key, item in state.buys_held.items()
            if (stop := stops.get(key[0])) is not None and not (key[0] in decided and prices[key[0]] > stop)}
    return _finish(state, replace(merged, alerts=alerts, buys_held=buys,
                                  served_listings=served, served_indices=served_indices))


def _record_new(recorded, unwritten, alerts, now):
    known = frozenset(recorded or ())
    pending = dict(unwritten or {})
    for item in alerts.values():
        key = (item.symbol, item.kind, item.level)
        if key not in known and key not in pending:
            pending[key] = {"at": item.at or now, "level": item.level, "symbol": item.symbol,
                            "kind": item.kind, "message": item.message}
    return known, pending


def _parse_at(value, now: datetime) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            try:
                return datetime.strptime(f"{now.date().isoformat()} {value}", "%Y-%m-%d %H:%M")
            except ValueError:
                pass
    return now


def _scan_time(result, now: datetime) -> datetime:
    value = getattr(result, "at", None)
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(f"{now.date().isoformat()} {value}")
        except ValueError:
            pass
    return now
