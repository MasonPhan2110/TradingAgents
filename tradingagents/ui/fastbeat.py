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


@dataclass(frozen=True)
class IndexReading:
    last: float
    prev: float | None
    change: float | None
    date: str
    read_at: datetime
    source: str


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
    unwritten: dict[tuple[str, str, str], datetime]
    blocked: frozenset[str] = field(default_factory=frozenset)
    blocked_indices: frozenset[str] = field(default_factory=frozenset)
    served_listings: frozenset[str] = field(default_factory=frozenset)
    served_indices: frozenset[str] = field(default_factory=frozenset)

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
                   quote.get("source", "websocket"))


def _index(row: dict, previous: float | None, day: str, now: datetime) -> IndexReading | None:
    value = scan.stream_index(row, previous, day, now)
    if value is None:
        return None
    return IndexReading(value["last"], value.get("prev"), value.get("change"), value["date"], _at(row, now),
                        value.get("source", "websocket"))


def _newer(old: Reading | IndexReading | None, new: Reading | IndexReading) -> bool:
    return old is None or _timestamps(old.read_at, new.read_at)[0] < _timestamps(old.read_at, new.read_at)[1]


def _evaluate(state: FastState, now: datetime, served: set[str], served_indices: set[str]):
    basis = state.basis
    if basis is None:
        return state.alerts, state.buys_held
    table = {s: {"price": r.price, "ref": r.ref, "ceil": r.ceil, "floor": r.floor}
             for s, r in state.readings.items() if s in served}
    indices = {s: {"last": r.last, "prev": r.prev, "change": r.change, "date": r.date}
               for s, r in state.indices.items() if s in served_indices}
    capital = basis.cash
    if capital is not None:
        capital += sum(item.get("shares", 0) * state.readings[symbol].price
                       for symbol, item in basis.held.items() if symbol in state.readings)
    _rows, found, _replan = scan.evaluate(basis.watch, basis.held, table, indices, {}, basis.levels, now, capital)
    found = [alert for alert in found if alert.symbol in served or alert.symbol in served_indices
             if alert.kind not in scan.SLOW_ONLY and alert.kind != "no_quote"]
    alerts = held_alerts.observe(state.alerts, found, served | served_indices, now, scan.SLOW_ONLY)
    stops = {}
    for symbol, pick in ((p.get("symbol"), p) for p in (basis.watch.picks if basis.watch else [])):
        if symbol:
            stops[symbol] = rank.vnd_levels(pick.get("stop"))[0] if rank.vnd_levels(pick.get("stop")) else None
    prices = {s: r.price for s, r in state.readings.items() if s in served}
    buys = held_alerts.hold_buys(state.buys_held, prices, stops, now)
    return alerts, buys


def _finish(old: FastState, *, force_changed=False, **changes) -> FastState:
    candidate = replace(old, **changes)
    changed = (_readings_view(candidate.readings) != _readings_view(old.readings) or
               _indices_view(candidate.indices) != _indices_view(old.indices) or
               _alerts_view(candidate.alerts) != _alerts_view(old.alerts) or
               _alerts_view(candidate.buys_held) != _alerts_view(old.buys_held) or
               candidate.basis != old.basis)
    return replace(candidate, rev=old.rev + int(changed or force_changed))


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
    if rows is not None:
        blocked.update(set(state.readings) - set(rows))
    for symbol, row in (rows or {}).items():
        reading = _quote(row, now)
        if reading is not None:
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
            if _newer(indices.get(symbol), reading):
                indices[symbol] = reading
            elif indices.get(symbol) is not None and indices[symbol].source == "rest":
                indices[symbol] = replace(indices[symbol], source="websocket")
            blocked_indices.discard(symbol)
        else:
            blocked_indices.add(symbol)
    if index_rows is not None:
        if not index_rows:
            blocked_indices.update(state.indices)
        elif any(_index(row, state.basis.index_prev.get(symbol), state.day, now) is not None
                 for symbol, row in index_rows.items()):
            blocked_indices.update(set(state.indices) - set(index_rows))
        else:
            missing = set(state.indices) - set(index_rows)
            stale_snapshot = (missing == {"VN30"} and set(index_rows) == {"VNINDEX"} and
                              all(_age(_at(row, now), now) > MAX_AGE for row in index_rows.values()))
            if not stale_snapshot:
                blocked_indices.update(missing)
    candidate = replace(state, readings=readings, indices=indices,
                        blocked=frozenset(blocked), blocked_indices=frozenset(blocked_indices),
                        last_good=now if rows is not None and index_rows is not None else state.last_good)
    if rows is None and index_rows is None:
        served_now, indices_now = candidate.serving(now)
        candidate = replace(candidate, served_listings=served_now, served_indices=indices_now)
        return _finish(candidate, force_changed=state.served_listings != served_now or
                       state.served_indices != indices_now)
    served, served_indices = candidate.serving(now)
    candidate = replace(candidate, served_listings=served, served_indices=served_indices)
    alerts, buys = _evaluate(candidate, now, set(served), set(served_indices))
    ranges = dict(candidate.range)
    for symbol, reading in readings.items():
        old = ranges.get(symbol)
        ranges[symbol] = (reading.price, reading.price) if old is None else (min(old[0], reading.price), max(old[1], reading.price))
    recorded, unwritten = _record_new(candidate.recorded, candidate.unwritten, alerts, now)
    return _finish(candidate, alerts=alerts, buys_held=buys, range=ranges, recorded=recorded, unwritten=unwritten,
                   force_changed=old_serving != candidate.serving(now) or
                   state.served_listings != served or state.served_indices != served_indices)


def merge_scan(state: FastState, result, now: datetime, book, recorded, points) -> FastState:
    """Merge a completed slow scan without discarding a newer fast reading."""
    basis = getattr(result, "basis", None)
    if basis is None or getattr(result, "day", None) != state.day:
        return state
    if book is None and state.basis is not None and state.last_good is not None:
        basis = replace(basis, held=state.basis.held, cash=state.basis.cash,
                        symbols=list(dict.fromkeys(set(state.basis.held) | set(basis.symbols))))
    followed = set(basis.symbols) | set(basis.held) | {symbol for pick in (basis.watch.picks if basis.watch else [])
                                                       for symbol in [pick.get("symbol")] if symbol}
    readings = {symbol: item for symbol, item in state.readings.items() if symbol in followed}
    indices = {symbol: item for symbol, item in state.indices.items() if symbol in INDEXES}
    scan_at = _scan_time(result, now)
    for symbol, quote in (getattr(result, "quotes", {}) or {}).items():
        read_at = _parse_at(basis.read_at.get(symbol), now)
        if quote.get("price") is None:
            continue
        item = Reading(quote["price"], quote.get("ref"), quote.get("ceil"), quote.get("floor"), read_at,
                       quote.get("source", "rest"))
        current = readings.get(symbol)
        if (_newer(current, item) or
                (current is not None and current.source == "rest" and current.read_at == item.read_at)):
            readings[symbol] = item
    served_indices = state.serving(now)[1]
    for symbol, item in (getattr(result, "indices", {}) or {}).items():
        if item.get("last") is None:
            continue
        if symbol in served_indices or item.get("date", state.day) < state.day:
            continue
        reading = IndexReading(item["last"], item.get("prev"), item.get("change"), item.get("date", state.day), scan_at, "rest")
        current = indices.get(symbol)
        if _newer(current, reading) or (current is not None and symbol not in served_indices and
                                        current.read_at == reading.read_at):
            indices[symbol] = reading
    ranges = dict(state.range)
    for point in points or ():
        values = point.get("prices", {}) if isinstance(point, dict) else {}
        for symbol, value in values.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                old = ranges.get(symbol)
                ranges[symbol] = (value, value) if old is None else (min(old[0], value), max(old[1], value))
    merged = replace(state, basis=basis, readings=readings, indices=indices, range=ranges, last_good=now,
                     recorded=frozenset(recorded or ()))
    served, served_indices = merged.serving(now)
    scan_alerts = [alert for alert in (getattr(result, "alerts", ()) or ())
                   if alert.kind in scan.SLOW_ONLY or not _newer_fast_alert(
                       merged, alert.symbol,
                       _parse_at(basis.read_at.get(alert.symbol), scan_at)
                       if alert.symbol in basis.read_at else scan_at)]
    preserved_held = set(state.basis.held) if book is None and state.basis is not None else set()
    covered = (set(basis.symbols) | set(basis.held) | set(INDEXES)) - preserved_held
    alerts = held_alerts.settle(merged.alerts, scan_alerts, covered, served, now, scan.SLOW_ONLY)
    alerts = {key: item for key, item in alerts.items()
              if item.symbol in covered | preserved_held}
    served_now, indices_now = merged.serving(now)
    return _finish(state, basis=basis, readings=readings, indices=indices, range=ranges,
                   last_good=now, recorded=frozenset(recorded or ()), alerts=alerts,
                   served_listings=served_now, served_indices=indices_now)


def _record_new(recorded, unwritten, alerts, now):
    known = frozenset(recorded or ())
    pending = dict(unwritten or {})
    for item in alerts.values():
        key = (item.symbol, item.kind, item.level)
        if key not in known and key not in pending:
            pending[key] = item.at or now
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


def _newer_fast_alert(state: FastState, symbol: str, scan_at: datetime) -> bool:
    reading = state.readings.get(symbol) or state.indices.get(symbol)
    return (reading is not None and reading.source == "websocket" and
            _timestamps(reading.read_at, scan_at)[0] > _timestamps(reading.read_at, scan_at)[1])
