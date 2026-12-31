"""Pure state transitions for alerts which can outlive a fast price reading."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime

from tradingagents import scan

CALM_FOR = 120
MAX_GAP = 15


@dataclass(frozen=True)
class Held:
    level: str
    symbol: str
    kind: str
    message: str
    at: datetime
    calm: float = 0
    holds: bool = True
    last_read: datetime | None = None


Key = tuple[str, str]


def _key(alert: scan.Alert) -> Key:
    return alert.symbol, alert.kind


def _new(alert: scan.Alert, now: datetime) -> Held:
    return Held(alert.level, alert.symbol, alert.kind, alert.message, now, 0, True, now)


def _refresh(current: Held | None, alert: scan.Alert, now: datetime) -> Held:
    """Refresh an alert without changing when this listing/kind/level was first seen."""
    if current is not None and current.level == alert.level:
        return replace(current, message=alert.message, calm=0, holds=True, last_read=now)
    return _new(alert, now)


def _rank(level: str) -> int:
    return scan._ORDER[level]


def _best(alerts: Iterable[scan.Alert]) -> dict[Key, scan.Alert]:
    result: dict[Key, scan.Alert] = {}
    for alert in alerts:
        key = _key(alert)
        if key not in result or _rank(alert.level) < _rank(result[key].level):
            result[key] = alert
    return result


def _false(item: Held, now: datetime) -> Held | None:
    gap = (now - item.last_read).total_seconds() if item.last_read is not None else MAX_GAP + 1
    calm = item.calm + gap if not item.holds and 0 <= gap <= MAX_GAP else 0
    if calm >= CALM_FOR:
        return None
    return replace(item, calm=calm, holds=False, last_read=now)


def observe(held: dict[Key, Held], found: Iterable[scan.Alert], read: Iterable[str], now: datetime,
            slow_only: set[str]) -> dict[Key, Held]:
    """Apply one fast reading, preserving alerts for symbols not read this time."""
    before = dict(held)
    result = dict(held)
    read_symbols = set(read)
    candidates = {key: alert for key, alert in _best(found).items()
                  if alert.kind not in slow_only and alert.kind != "no_quote"}

    for key, alert in candidates.items():
        if key not in before:
            result[key] = _new(alert, now)
            continue
        current = before[key]
        if alert.level == current.level:
            result[key] = _refresh(current, alert, now)
            continue
        if _rank(alert.level) < _rank(current.level):
            result[key] = _new(alert, now)
            continue
        # A less serious level is not allowed to replace an active higher level yet.
        quiet = _false(current, now)
        result.pop(key, None) if quiet is None else result.__setitem__(key, quiet)
        if quiet is None:
            result[key] = _new(alert, now)

    for key, current in before.items():
        if current.symbol not in read_symbols:
            result[key] = replace(current, calm=0, last_read=None)
            continue
        if current.kind == "no_quote":
            result.pop(key, None)
            continue
        if current.kind in slow_only:
            continue
        if key in candidates:
            continue
        quiet = _false(current, now)
        if quiet is None:
            result.pop(key, None)
        else:
            result[key] = quiet
    return result


def settle(held: dict[Key, Held], found: Iterable[scan.Alert], covered: Iterable[str], served: Iterable[str],
           now: datetime, slow_only: set[str]) -> dict[Key, Held]:
    """Merge one completed slow scan; fallback symbols are authoritative."""
    result = dict(held)
    found_by_symbol: dict[str, list[scan.Alert]] = {}
    for alert in found:
        found_by_symbol.setdefault(alert.symbol, []).append(alert)
    served_symbols = set(served)
    covered_symbols = set(covered)
    for symbol in covered_symbols - served_symbols:
        existing = {key: item for key, item in result.items() if item.symbol == symbol}
        for key in [key for key, item in result.items() if item.symbol == symbol]:
            result.pop(key)
        for alert in _best(found_by_symbol.get(symbol, ())).values():
            key = _key(alert)
            result[key] = _refresh(existing.get(key), alert, now)
    for symbol in served_symbols & covered_symbols:
        newer_fast_read = any(item.symbol == symbol and item.last_read is not None and item.last_read > now
                              for item in result.values())
        existing_slow = {key: item for key, item in result.items()
                         if item.symbol == symbol and item.kind in slow_only}
        for key in [key for key, item in result.items() if item.symbol == symbol and item.kind in slow_only]:
            result.pop(key)
        for alert in found_by_symbol.get(symbol, ()):
            if alert.kind in slow_only and alert.kind != "no_quote":
                key = _key(alert)
                result[key] = _refresh(existing_slow.get(key), alert, now)
        price_alerts = [] if newer_fast_read else [
            alert for alert in found_by_symbol.get(symbol, ())
            if alert.kind not in slow_only and alert.kind != "no_quote"
        ]
        if price_alerts:
            local = {key: item for key, item in result.items() if item.symbol == symbol}
            updated = observe(local, price_alerts, {symbol}, now, slow_only)
            result = {key: item for key, item in result.items() if item.symbol != symbol} | updated
    return result


def hold_buys(held: dict[Key, Held], prices: dict[str, float | None], stops: dict[str, float | None],
              now: datetime) -> dict[Key, Held]:
    """Keep a plan buy blocked until it has been above its stop for two minutes."""
    result = dict(held)
    symbols = set(prices) | set(stops) | {key[0] for key in held if key[1] == "buy_under_stop"}
    for symbol in symbols:
        key = (symbol, "buy_under_stop")
        price, stop = prices.get(symbol), stops.get(symbol)
        under = price is not None and stop is not None and price <= stop
        current = result.get(key)
        if under:
            message = f"giá {price:,.0f} dưới mức cắt lỗ {stop:,.0f} của kế hoạch: đừng mua theo."
            result[key] = _refresh(current, scan.Alert("watch", symbol, "buy_under_stop", message), now)
        elif current is not None:
            if price is None or stop is None:
                result[key] = replace(current, calm=0, last_read=None)
            else:
                quiet = _false(current, now)
                if quiet is None:
                    result.pop(key, None)
                else:
                    result[key] = quiet
    return result
