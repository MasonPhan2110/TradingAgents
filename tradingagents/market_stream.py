"""The session followed over TCBS's websockets, kept in ``market.db`` for every other process.

One process holds the connections and writes; scan, rank or the analysis of one listing read the file
without opening a connection of their own. Not every message is stored, only:

- ``stream_latest``, ``stream_index_latest``: the latest state of each listing and index.
  ``board_at`` and ``history_at`` are when the price board's stream and the match history's stream
  feeding the row were last alive, ``record_at`` when the last market record of it came.
- ``stream_1m``, ``stream_index_1m``: one row per listing or index and trading minute, named by its
  start in Hanoi. ``*_total`` and ``foreign_*`` are the day's running totals; ``volume``,
  ``buy_volume`` and ``sell_volume`` are the minute's own.

Prices and values are in VND, volumes in shares, days ``YYYY-MM-DD``; an unknown number is NULL, never 0.

Like ``collect``'s tables in the same file, this cannot be rebuilt: TCBS does not send an earlier part
of the session again, so what was not received is gone. A gap stays visible and nothing is
interpolated: a quiet minute has a row with ``volume`` 0, a lost one has ``volume`` NULL or no row.
``collect`` stays the full source of matches.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import re
import sqlite3
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from tradingagents import collect, rank
from tradingagents.dataflows import files
from tradingagents.dataflows.errors import VendorNotConfiguredError, VendorUnavailableError
from tradingagents.dataflows.vendors import tcbs, tcbs_stream
from tradingagents.settings_store import redact_ids

logger = logging.getLogger(__name__)

_BOOK = tuple(f"{side}{level}_{what}" for side in ("bid", "ask") for level in (1, 2, 3) for what in ("price", "volume"))
_INDEX = ("value", "change", "volume_total", "value_total", "advances", "declines", "unchanged", "ceilings", "floors")
_COUNTS = {"advances", "declines", "unchanged", "ceilings", "floors"}

# Each table's key and its other columns.
_TABLES = {
    "stream_latest": (("symbol",), ("day", "price", "change", "volume_total", "value_total", "ceiling", "floor",
                                    "reference", *_BOOK, "foreign_buy", "foreign_sell", "foreign_room",
                                    "buy_total", "sell_total", "record_at", "board_at", "history_at")),
    "stream_index_latest": (("code",), ("day", "change_percent", *_INDEX, "record_at", "board_at")),
    "stream_1m": (("symbol", "day", "time"), ("price", "volume", "volume_total", "buy_volume", "sell_volume",
                                             "buy_total", "sell_total", "imbalance", "foreign_buy", "foreign_sell")),
    "stream_index_1m": (("code", "day", "time"), _INDEX),
}


def _column(name: str) -> str:
    if name in ("symbol", "code", "day", "time") or name.endswith("_at"):
        return f"{name} TEXT"
    return f"{name} {'INTEGER' if name in _COUNTS else 'REAL'}"


SCHEMA = "".join(
    f"CREATE TABLE IF NOT EXISTS {table} ({', '.join(map(_column, key + others))}, PRIMARY KEY ({', '.join(key)}));\n"
    for table, (key, others) in _TABLES.items())


class Store:
    """The writing side. The file is opened and the tables made at the first write, so a locked file
    is a failed write like any other, tried again by the next one. ``timeout`` is how long a write
    waits for a lock, in seconds."""

    def __init__(self, config: dict, timeout: float = 1.0):
        self.path = collect.db_path(config)
        self.timeout = timeout
        self._conn: sqlite3.Connection | None = None

    def _open(self) -> sqlite3.Connection:
        if self._conn is None:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise sqlite3.OperationalError(f"cannot make the database's folder: {exc}") from exc
            conn = sqlite3.connect(self.path, timeout=self.timeout)
            try:
                conn.executescript(SCHEMA)
            except BaseException:
                conn.close()
                raise
            self._conn = conn
        return self._conn

    def write(self, latest: Iterable[dict] = (), indices: Iterable[dict] = (), minutes: Iterable[dict] = (),
              index_minutes: Iterable[dict] = ()) -> None:
        """Put the rows, dicts by column name, in one short transaction. A row replaces the one of
        its key as a whole: a column it lacks becomes NULL. Raises ``sqlite3.Error`` with nothing
        stored."""
        conn = self._open()
        try:
            for (table, (key, others)), rows in zip(_TABLES.items(), (latest, indices, minutes, index_minutes), strict=True):
                columns = key + others
                conn.executemany(
                    f"INSERT OR REPLACE INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
                    [[row.get(column) for column in columns] for row in rows])
            conn.commit()
        except BaseException:
            conn.rollback()
            raise

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None


# --- merging --------------------------------------------------------------------------------------

_INDEX_CODES = {1: "VNINDEX", 2: "VN30"}
_SHARED = ("price", "change", "volume_total", "value_total")  # sent by both streams
_BANDS = ("ceiling", "floor", "reference")
_SILENCE = 30  # seconds without a sign of life after which a stream is not alive
_TRADING_MINUTES = {f"{minute // 60:02d}:{minute % 60:02d}": minute * 60  # name -> seconds into the day
                    for minute in (*range(9 * 60, 11 * 60 + 30), *range(13 * 60, 15 * 60))}


def _price(value: float | None) -> float | None:
    return value if value is not None and value > 0 else None


def _keep(fields: dict, **values) -> None:
    """Take the values that are known; None never erases one."""
    fields.update((name, value) for name, value in values.items() if value is not None)


def _raise(fields: dict, **totals) -> None:
    """Take TCBS's running totals, which never go down."""
    _keep(fields, **{name: max(value, fields.get(name, value)) for name, value in totals.items() if value is not None})


def _side(fields: dict, side: str, prices, volumes) -> None:
    """Replace the side's three levels whole."""
    for level, (price, volume) in enumerate(zip(prices, volumes, strict=True), 1):
        fields[f"{side}{level}_price"], fields[f"{side}{level}_volume"] = _price(price), volume


def _stamp(moment: datetime | None) -> str | None:
    return None if moment is None else moment.astimezone(rank.HANOI).isoformat()


class _Listing:
    def __init__(self):
        self.record_at: datetime | None = None  # None: not heard of yet, so no row
        self.fields: dict[str, dict] = {"board": {}, "history": {}}
        self.match_key = None  # (time_sec, total_value) of the history's latest match
        self.seen: set[int] = set()  # the history records already applied


class _Bucket(_Listing):
    """What the history sent, on one connection, of one listing's records stamped within one minute."""

    def __init__(self):
        super().__init__()
        self.first_second: int | None = None  # of the minute's matches
        self.first_total: float | None = None  # highest running total of that second
        self.first_volume: float | None = 0  # of that second's matches together; None: one is unknown

    def count(self, match) -> None:
        second = int(match.time_sec)
        if self.first_second is None or second < self.first_second:
            self.first_second, self.first_total, self.first_volume = second, None, 0
        if second != self.first_second:
            return
        if match.total_volume is not None:
            self.first_total = max(match.total_volume, self.first_total or 0)
        known = self.first_volume is not None and match.volume is not None
        self.first_volume = self.first_volume + match.volume if known else None

    def volume(self) -> float | None:
        """How much the running total rose over the minute, its first match included. Matches of one
        second share a total and arrive shuffled, so the minute starts at that second's highest
        total less all of its matches."""
        if self.first_second is None:
            return 0
        if self.first_total is None or self.first_volume is None:
            return None
        return self.fields["history"]["volume_total"] - self.first_total + self.first_volume


def _imbalance(board: dict) -> float | None:
    """(bid - ask) / (bid + ask) volumes over the three levels; None unless both sides were received
    and one of them holds something."""
    if "bid1_volume" not in board or "ask1_volume" not in board:
        return None
    bid, ask = (sum(board[f"{side}{level}_volume"] or 0 for level in (1, 2, 3)) for side in ("bid", "ask"))
    return (bid - ask) / (bid + ask) if bid + ask else None


class SessionState:
    """The latest state of the listings followed and of the two indices, for the session of ``day``
    (``YYYY-MM-DD``, Hanoi), and their series by trading minute. A new session takes a new object,
    which drops the earlier day.

    Each stream's fields are kept apart. ``stream`` is ``"board"`` or ``"history"``."""

    def __init__(self, day: str):
        self.day = day
        self.dated_today = False  # until a record dated ``day`` arrives there are no rows
        self.followed: dict[str, datetime] = {}  # listing -> since when
        self._listings: dict[str, _Listing] = {}
        self._indices: dict[str, _Listing] = {}
        self._lost: set[str] = set()
        self._alive: dict[str, datetime] = {}
        # The minute series; times are epoch seconds.
        self._midnight = datetime.fromisoformat(day).replace(tzinfo=rank.HANOI).timestamp()
        # Stretches each stream was alive: [signed in or heard again, last sign of life, end or None].
        self._spans: dict[str, list[list]] = {"board": [], "history": []}
        self._history_sign_ins: list[float] = []
        self._buckets: dict[str, dict[int, dict[int, _Bucket]]] = {}  # listing, minute, connection
        self._demand: dict[tuple[str, int], tuple[float, float]] = {}  # (listing, minute): bought, sold
        self._frozen: dict[str, tuple[dict, dict]] = {}  # minute -> the board's fields at its end
        self._unfrozen = list(_TRADING_MINUTES)
        self._finished: set[str] = set()
        self._taken: dict[tuple[str, str], dict] = {}  # (symbol or code, minute) -> the row given out
        self._changed_from: float | None = None  # rows of minutes ending after this may differ now

    def follow(self, symbols: Iterable[str], at: datetime) -> None:
        for symbol in symbols:
            symbol = symbol.upper()
            if symbol not in self.followed:
                self.followed[symbol] = at
                self._touch(at.timestamp())
            self._listings.setdefault(symbol, _Listing())

    def signed_in(self, stream: str, at: datetime) -> None:
        """Forget what the stream sent on an earlier connection."""
        now = at.timestamp()
        if stream == "board":
            self._freeze(now)
        else:
            self._history_sign_ins.append(now)
        self._close_span(stream, now)
        self._spans[stream].append([now, now, None])
        self._touch(now)
        self._lost.discard(stream)
        for listing in self._listings.values():
            listing.fields[stream] = {}
            if stream == "history":
                listing.match_key = None
                listing.seen.clear()
        if stream == "board":
            for index in self._indices.values():
                index.fields[stream] = {}

    def lost(self, stream: str, at: datetime) -> None:
        """The stream's values are kept but no longer count as current."""
        self._lost.add(stream)
        self._close_span(stream, at.timestamp())

    def alive(self, stream: str, at: datetime) -> None:
        self._alive[stream] = at
        spans, now = self._spans[stream], at.timestamp()
        if not spans or spans[-1][2] is not None:
            return
        span = spans[-1]
        last = span[1]
        if now - last > _SILENCE:  # a gap, though no loss was told
            span[2] = last
            spans.append([now, now, None])
        else:
            span[1] = max(last, now)
        self._touch(last)

    def _close_span(self, stream: str, now: float) -> None:
        spans = self._spans[stream]
        if spans and spans[-1][2] is None:
            last = spans[-1][1]
            # A loss told after a silence dates from the last sign of life.
            spans[-1][2] = last if now - last > _SILENCE else now
            self._touch(spans[-1][2])

    def apply(self, record: tcbs_stream.StreamRecord) -> None:
        """Merge one record. Channels without a column, listings not followed and history records
        not of ``day`` are ignored."""
        if record.stream == "board":  # minutes over by now must not take it in
            self._freeze(record.received_at.timestamp())
        if isinstance(record, tcbs_stream.IndexQuote):
            self._apply_index(record)
            return
        listing = self._listings.get(record.symbol)
        if listing is None:
            return
        board, history = listing.fields["board"], listing.fields["history"]
        match record:
            case tcbs_stream.BidLevels():
                _side(board, "bid", record.prices, record.volumes)
            case tcbs_stream.AskLevels():
                _side(board, "ask", record.prices, record.volumes)
            case tcbs_stream.ForeignFlow():
                _keep(board, foreign_buy=record.buy_volume, foreign_sell=record.sell_volume, foreign_room=record.room)
            case tcbs_stream.PriceBand():
                _keep(board, **{name: _price(getattr(record, name)) for name in _BANDS})
            case tcbs_stream.Match():
                self._apply_match(board, record)
            case tcbs_stream.Snapshot():
                if record.trading_date != self.day:
                    return
                self.dated_today = True
                self._apply_match(board, record)
                _keep(board, foreign_buy=record.foreign_buy, foreign_sell=record.foreign_sell,
                      foreign_room=record.room, **{name: _price(getattr(record, name)) for name in _BANDS})
                for side, prices, volumes in (("bid", record.bid_prices, record.bid_volumes),
                                              ("ask", record.ask_prices, record.ask_volumes)):
                    if any(value is not None for value in (*prices, *volumes)):  # none sent: keep the side
                        _side(board, side, prices, volumes)
            case tcbs_stream.PriceTick() | tcbs_stream.SupplyDemand(channel="C002S60"):
                if not self._of_today(record.time_sec):
                    return
                self.dated_today = True
                seen = hash((record.channel, json.dumps(record.raw, sort_keys=True)))
                if seen in listing.seen:
                    return
                listing.seen.add(seen)
                self._keep_minute(record)
                if isinstance(record, tcbs_stream.PriceTick):
                    self._apply_tick(listing, record)
                else:
                    _raise(history, buy_total=record.buy_volume_acc, sell_total=record.sell_volume_acc)
            case _:
                return
        listing.record_at = record.received_at

    def _of_today(self, time_sec: float | None) -> bool:
        if time_sec is None:
            return False
        try:
            return datetime.fromtimestamp(time_sec, rank.HANOI).date().isoformat() == self.day
        except (OverflowError, OSError, ValueError):
            return False

    @staticmethod
    def _apply_match(board: dict, record) -> None:
        """The board's own match and day totals, of a match or a snapshot."""
        total = record.total_volume
        if total is None or total >= board.get("volume_total", total):  # not an older one arriving late
            _keep(board, price=_price(record.price), change=record.change)
        _raise(board, volume_total=total, value_total=record.total_value)

    @staticmethod
    def _apply_tick(listing: _Listing, record) -> None:
        history = listing.fields["history"]
        # Matches of one second arrive out of order; the value traded so far tells them apart.
        key = (record.time_sec, record.total_value if record.total_value is not None else 0)
        if listing.match_key is None or key >= listing.match_key:
            listing.match_key = key
            _keep(history, price=_price(record.price), change=record.change)
        _raise(history, volume_total=record.total_volume, value_total=record.total_value,
               buy_total=record.buy_up_acc, sell_total=record.sell_down_acc)

    def _apply_index(self, record) -> None:
        code = _INDEX_CODES.get(record.index_number)
        if code is None:
            return
        index = self._indices.setdefault(code, _Listing())
        fields = index.fields["board"]
        _keep(fields, value=record.index, change=record.change, change_percent=record.change_percent,
              advances=record.advances, declines=record.declines, unchanged=record.unchanged,
              ceilings=record.ceiling_count, floors=record.floor_count)
        _raise(fields, volume_total=record.volume, value_total=record.value)
        index.record_at = record.received_at

    def latest_rows(self) -> list[dict]:
        """The rows of ``stream_latest``, of each listing heard of. None while both streams are
        lost, so what is stored stays."""
        if not self.dated_today or {"board", "history"} <= self._lost:
            return []
        columns = _TABLES["stream_latest"][1]
        rows = []
        for symbol, listing in self._listings.items():
            if listing.record_at is None:
                continue
            values = {**listing.fields["board"], **{
                name: listing.fields["history"].get(name) for name in ("buy_total", "sell_total")},
                **self._shared(listing)}
            rows.append({**dict.fromkeys(columns), **values, "symbol": symbol, "day": self.day,
                         "record_at": _stamp(listing.record_at), "board_at": _stamp(self._alive.get("board")),
                         "history_at": _stamp(self._alive.get("history"))})
        return rows

    def _shared(self, listing: _Listing) -> dict:
        """The columns both streams send, from the stream not lost whose total is larger, the board
        on a tie. A lost board's values remain when the history has sent none: ``board_at`` shows
        their age. A lost history's never stand in, as they would pass for current."""
        chosen = self._larger(fields for stream, fields in listing.fields.items()  # the board first
                              if stream not in self._lost)
        if chosen is None:
            chosen = listing.fields["board"] if "board" in self._lost else {}
        return {name: chosen.get(name) for name in _SHARED}

    @staticmethod
    def _larger(candidates: Iterable[dict]) -> dict | None:
        """Of the streams' fields, those with shared columns and the larger total; the first on a tie."""
        sent = [fields for fields in candidates if any(name in fields for name in _SHARED)]
        return max(sent, key=lambda fields: fields.get("volume_total", -1), default=None)

    def index_rows(self) -> list[dict]:
        """The rows of ``stream_index_latest``; none while the board, their only source, is lost."""
        if not self.dated_today or "board" in self._lost:
            return []
        columns = _TABLES["stream_index_latest"][1]
        return [{**dict.fromkeys(columns), **index.fields["board"], "code": code, "day": self.day,
                 "record_at": _stamp(index.record_at), "board_at": _stamp(self._alive.get("board"))}
                for code, index in sorted(self._indices.items(), key=lambda item: item[0] != "VNINDEX")]

    # The minute series. A minute is complete for a stream alive from its start to its end; only then
    # are its own figures (volume bought and sold) known. State columns need the stream alive at its
    # end.

    def end_minute(self, time: str) -> None:
        """The trading minute starting at ``time`` (``HH:MM``) is over; other minutes have no rows."""
        if time not in _TRADING_MINUTES:
            return
        start = self._start(time)
        self._freeze(start + 60)
        self._finished.add(time)
        self._touch(start)

    def take_minutes(self) -> tuple[list[dict], list[dict]]:
        """``(rows of stream_1m, rows of stream_index_1m)`` of the finished minutes that are new or
        have changed since the last call; none before something dated ``day`` has arrived. A row
        given out whose streams turn out to have been both dead comes again with every figure None."""
        if not self.dated_today or self._changed_from is None:
            return [], []
        changed = sorted(minute for minute in self._finished if self._start(minute) + 60 > self._changed_from)
        self._changed_from = None
        rows, index_rows = [], []
        for minute in changed:
            start = self._start(minute)
            end = start + 60
            board_up, history_up = self._alive_at("board", end), self._alive_at("history", end)
            listings, indices = self._frozen[minute]
            for symbol, since in self.followed.items():
                if since.timestamp() >= end:
                    continue
                values = None
                if board_up or history_up:
                    complete = since.timestamp() <= start and self._covered("history", start, end)
                    values = self._minute_values(symbol, int(start), listings.get(symbol, {}) if board_up else {},
                                                 history_up, complete)
                self._give(rows, "stream_1m", symbol, minute, values)
            for code in _INDEX_CODES.values():
                self._give(index_rows, "stream_index_1m", code, minute, indices.get(code) if board_up else None)
        return rows, index_rows

    def _minute_values(self, symbol: str, start: int, board: dict, history_up: bool, complete: bool) -> dict:
        """``board`` is the board's fields at the minute's end, empty when it was not alive then."""
        connection = sum(at < start + 60 for at in self._history_sign_ins)  # the one at the minute's end
        buckets = self._buckets.get(symbol, {})
        history: dict = {}
        if history_up:
            for minute in sorted(minute for minute in buckets if minute <= start):
                if (bucket := buckets[minute].get(connection)) is not None:
                    sent = bucket.fields["history"]
                    _keep(history, price=sent.get("price"), change=sent.get("change"))
                    _raise(history, **{name: sent.get(name) for name in (
                        "volume_total", "value_total", "buy_total", "sell_total")})
        shared = self._larger((board, history)) or {}
        values = {"price": shared.get("price"), "volume_total": shared.get("volume_total"),
                  "buy_total": history.get("buy_total"), "sell_total": history.get("sell_total"),
                  "imbalance": _imbalance(board), "foreign_buy": board.get("foreign_buy"),
                  "foreign_sell": board.get("foreign_sell")}
        if complete:
            bucket = buckets.get(start, {}).get(connection)
            volume = values["volume"] = 0 if bucket is None else bucket.volume()
            unsent = (0, 0) if volume == 0 else (None, None)
            values["buy_volume"], values["sell_volume"] = self._demand.get((symbol, start), unsent)
        return values

    def _give(self, rows: list, table: str, name: str, time: str, values: dict | None) -> None:
        """Add the minute's row to ``rows`` if it differs from the one given out before. ``values``
        None: there is no row, so one given out before is blanked."""
        (key, *_), columns = _TABLES[table]
        taken = self._taken.get((name, time))
        if values is None and taken is None:
            return
        row = {**dict.fromkeys(columns), **{column: (values or {}).get(column) for column in columns},
               key: name, "day": self.day, "time": time}
        if row != taken:
            self._taken[name, time] = row
            rows.append(dict(row))

    def _keep_minute(self, record) -> None:
        """File a history record under the minute of its ``timeSec``, however late it came."""
        minute = int(record.time_sec // 60) * 60
        connections = self._buckets.setdefault(record.symbol, {}).setdefault(minute, {})
        bucket = connections.setdefault(len(self._history_sign_ins), _Bucket())
        if isinstance(record, tcbs_stream.PriceTick):
            self._apply_tick(bucket, record)
            bucket.count(record)
        else:
            _raise(bucket.fields["history"], buy_total=record.buy_volume_acc, sell_total=record.sell_volume_acc)
            self._demand[record.symbol, minute] = (record.buy_volume or 0, record.sell_volume or 0)
        self._touch(record.time_sec)

    def _freeze(self, now: float) -> None:
        """Keep the board's fields of every minute over by ``now``, before anything changes them."""
        while self._unfrozen and self._start(self._unfrozen[0]) + 60 <= now:
            self._frozen[self._unfrozen.pop(0)] = tuple(
                {name: dict(kept.fields["board"]) for name, kept in group.items()}
                for group in (self._listings, self._indices))

    def _start(self, time: str) -> float:
        return self._midnight + _TRADING_MINUTES[time]

    def _touch(self, since: float) -> None:
        self._changed_from = since if self._changed_from is None else min(self._changed_from, since)

    def _stretches(self, stream: str):
        """``(from, to)`` of each stretch the stream was alive; an open one holds while silence may."""
        return ((start, last + _SILENCE if end is None else end) for start, last, end in self._spans[stream])

    def _alive_at(self, stream: str, moment: float) -> bool:
        return any(start < moment <= end for start, end in self._stretches(stream))

    def _covered(self, stream: str, first: float, last: float) -> bool:
        return any(start <= first and last <= end for start, end in self._stretches(stream))


# --- reading --------------------------------------------------------------------------------------

def _hanoi(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=rank.HANOI)


def _age(now: datetime, at: str | None) -> float | None:
    """Seconds from ``at`` to ``now``, never negative."""
    return None if at is None else max(0.0, (now - _hanoi(datetime.fromisoformat(at))).total_seconds())


def _fresh(age: float | None, max_age: float | None) -> bool:
    return max_age is None or (age is not None and age <= max_age)


def _latest_rows(db, table: str, key: str, now: datetime | None, max_age: float | None) -> tuple[dict, datetime]:
    now = _hanoi(now or rank.hanoi_now())
    rows = {}
    for row in collect._read(db, f"SELECT * FROM {table} ORDER BY {key}", {}):
        row["age"], row["record_age"] = _age(now, row["board_at"]), _age(now, row["record_at"])
        if _fresh(row["age"], max_age):
            rows[row[key]] = row
    return rows, now


def latest(db, symbols: Iterable[str] | None = None, now: datetime | None = None,
           max_age: float | None = 60) -> dict[str, dict]:
    """``{symbol: row}`` of the latest state, of every listing kept or of ``symbols``.

    ``age`` is the seconds since the price board's stream feeding the row was last alive (not since
    the listing last traded: that is ``record_age``). A row older than ``max_age`` is left out, and
    ``buy_total`` and ``sell_total`` are None when the match history's stream is. ``max_age=None``
    returns the last state as stored whatever its age; an age that is not known is None."""
    rows, now = _latest_rows(db, "stream_latest", "symbol", now, max_age)
    if symbols is not None:
        asked = {symbol.upper() for symbol in symbols}
        rows = {symbol: row for symbol, row in rows.items() if symbol in asked}
    for row in rows.values():
        if not _fresh(_age(now, row["history_at"]), max_age):
            row["buy_total"] = row["sell_total"] = None
    return rows


def latest_indices(db, now: datetime | None = None, max_age: float | None = 60) -> dict[str, dict]:
    """``{code: row}`` of the latest state of ``VNINDEX`` and ``VN30``, with ``age`` and
    ``record_age`` as in ``latest``."""
    return _latest_rows(db, "stream_index_latest", "code", now, max_age)[0]


def live_state(db, symbols: Iterable[str], now: datetime | None = None, timeout: float = 0.5) -> tuple[dict[str, dict], dict[str, dict]]:
    """Read the two live stream tables using one short-lived read-only connection.

    The fast UI beat deliberately does not read the minute tables.  A missing table is treated as
    an empty part because an older database can legitimately have only one stream table; other
    SQLite errors remain visible to the caller so the beat can retry on its next tick.
    """
    path = Path(db)
    if not path.exists():
        return {}, {}
    uri = path.resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=timeout)
    conn.row_factory = sqlite3.Row
    now = _hanoi(now or rank.hanoi_now())
    asked = [str(symbol).upper() for symbol in symbols]
    try:
        try:
            where = " WHERE 0" if not asked else f" WHERE symbol IN ({','.join('?' for _ in asked)})"
            rows = [dict(row) for row in conn.execute(
                f"SELECT * FROM stream_latest{where} ORDER BY symbol", asked)]
            listings = {}
            for row in rows:
                row["age"] = _age(now, row.get("board_at"))
                listings[row["symbol"]] = row
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc):
                raise
            listings = {}
        try:
            rows = [dict(row) for row in conn.execute("SELECT * FROM stream_index_latest ORDER BY code")]
            indices = {}
            for row in rows:
                row["age"] = _age(now, row.get("board_at"))
                indices[row["code"]] = row
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc):
                raise
            indices = {}
        return listings, indices
    finally:
        conn.close()


def scan_state(db, day: str, *, now: datetime | None = None, symbols: Iterable[str] = (),
               since: str | None = None) -> tuple[dict[str, dict], dict[str, list[dict]]]:
    """Read listing state and, optionally, minute rows for one scan from one read-only connection.

    The latest rows are returned regardless of freshness; callers decide whether a row is usable for
    the current session.  A missing minute table is an empty series, while other database errors are
    deliberately allowed through so the scan can fall back to REST.
    """
    path = Path(db)
    uri = path.resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=1.0)
    conn.row_factory = sqlite3.Row
    now = _hanoi(now or rank.hanoi_now())
    asked = [str(symbol).upper() for symbol in symbols]
    try:
        params: list = []
        where = ""
        if asked:
            where = f" WHERE symbol IN ({','.join('?' for _ in asked)})"
            params.extend(asked)
        rows = [dict(row) for row in conn.execute(f"SELECT * FROM stream_latest{where} ORDER BY symbol", params)]
        latest_rows = {}
        for row in rows:
            row["age"], row["record_age"] = _age(now, row.get("board_at")), _age(now, row.get("record_at"))
            if not _fresh(_age(now, row.get("history_at")), 60):
                row["buy_total"] = row["sell_total"] = None
            latest_rows[row["symbol"]] = row

        by_symbol = {}
        if since is not None:
            minute_params = [day, since, *asked]
            minute_where = "day = ? AND time >= ?"
            if asked:
                minute_where += f" AND symbol IN ({','.join('?' for _ in asked)})"
            try:
                minute_rows = conn.execute(
                    f"SELECT * FROM stream_1m WHERE {minute_where} ORDER BY symbol, time", minute_params)
            except sqlite3.OperationalError as exc:
                if "no such table" in str(exc):
                    minute_rows = ()
                else:
                    raise
            for row in minute_rows:
                item = dict(row)
                by_symbol.setdefault(item["symbol"], []).append(item)
        return latest_rows, by_symbol
    finally:
        conn.close()


def _series(db, table: str, key: str, value: str, day: str) -> list[dict]:
    try:
        collect._iso_day(day)
    except ValueError:
        raise ValueError(f"day must be a day as YYYY-MM-DD, not {day!r}") from None
    return collect._read(db, f"SELECT * FROM {table} WHERE {key} = :key AND day = :day ORDER BY time",
                         {"key": value.upper(), "day": day})


def minutes(db, symbol: str, day: str) -> list[dict]:
    """The listing's minutes of ``day`` (``YYYY-MM-DD``), oldest first.

    A quiet minute, one followed in full without a match, has a row with ``volume`` 0. A minute
    lost with a connection is absent, or has None where it was not received: ``volume`` None means
    unknown, not zero. Nothing is filled in."""
    return _series(db, "stream_1m", "symbol", symbol, day)


def index_minutes(db, code: str, day: str) -> list[dict]:
    """The index's minutes of ``day``, oldest first; a lost minute is absent, never filled in."""
    return _series(db, "stream_index_1m", "code", code, day)


# --- the loop -------------------------------------------------------------------------------------

_KINDS = {"board": "bảng giá", "history": "luồng khớp lệnh"}
_BOARD_CHANNELS = ("bp", "bi", "op", "tm", "fe")
_HISTORY_CHANNELS = ("C001", "C002S60")
_MINUTE_DELAY = 5  # seconds after its end that a minute is finished, for late records
_WRITE_EVERY = 3  # seconds
_PASS_GAP = 30  # seconds between two passes beyond which the computer is taken to have slept
_RESTART_AFTER = 60  # seconds after a client gave up
_HOLIDAY_FROM = (9, 20)
_HOLIDAY_ALIVE = 300  # seconds both streams have been alive
_ASLEEP_WAIT = 30  # seconds, the longest wait with nothing to do
_CLOSE_WAIT = 2.0  # seconds given to connections and readers to end
_READ_WAIT = 0.2  # seconds the pass that starts a listing read waits, so a quick answer is used at once
_RETRY = {"basket": 60, "account": 600}  # seconds until a listing that could not be read is read again
_JWT = re.compile(r"eyJ[\w-]*(?:\.[\w-]*){1,2}")
_LOGIN = "chạy `tradingagents login tcbs`."


def _close_time(day: str) -> datetime:
    """When the session's last minute is finished."""
    return datetime.fromisoformat(f"{day}T15:00").replace(tzinfo=rank.HANOI) + timedelta(seconds=_MINUTE_DELAY)


def _within(threads: list[threading.Thread], seconds: float = _CLOSE_WAIT) -> None:
    """Join them all, within ``seconds`` together."""
    deadline = time.monotonic() + seconds
    for thread in threads:
        thread.join(max(0.0, deadline - time.monotonic()))


class _Link:
    """One client and its reader thread. What it sends is tagged with the object itself, so that
    nothing of a closed one is taken in."""

    def __init__(self, kind: str):
        self.kind = kind
        self.client = None
        self.thread: threading.Thread | None = None
        self.closed = threading.Event()  # ends the client's wait between tries
        self.signed_in = False


class MarketStream:
    """Follow the sessions on both websockets and keep them in ``market.db``.

    A reader thread per stream only reads; ``step`` alone touches the state and the database.
    ``run`` repeats it until ``stop``; then call ``close`` from the same thread.

    ``board`` and ``history`` make a client from the keywords of ``tcbs_stream``'s two classes;
    ``list_symbols(basket)`` names the listings, ``say(text)`` takes one Vietnamese line per event
    and ``wait(seconds)`` is what ``run`` sleeps with. ``read_book()``, when given, returns the
    account whose stocks are followed too and raises when it cannot be read. ``token()`` is the
    sign-in in use; it sends nothing."""

    def __init__(self, config: dict, basket: str = "VN30", read_book: Callable | None = None, *,
                 now: Callable[[], datetime] | None = None, wait: Callable[[float], object] | None = None,
                 board: Callable | None = None, history: Callable | None = None,
                 list_symbols: Callable[[str], list[dict]] | None = None, token: Callable | None = None,
                 store: Store | None = None, say: Callable[[str], None] | None = None):
        self.config, self.basket = config, basket
        self._read_book, self._token = read_book, token or tcbs.token
        self._now = now or (lambda: rank.hanoi_now())
        self._stop = threading.Event()
        self._wait = wait or self._stop.wait
        self._factories = {"board": board or tcbs_stream.BoardStream, "history": history or tcbs_stream.HistoryStream}
        self._list_symbols = list_symbols or tcbs.list_symbols
        self._store = store or Store(config)
        self._say = say or print
        self._events: queue.SimpleQueue = queue.SimpleQueue()
        self._links: dict[str, _Link] = {}
        self._unread: dict[str, tuple[int, int]] = {}  # unknown and malformed frames of closed clients
        self._state: SessionState | None = None  # of the session being followed
        self._symbols: list[str] = []
        # Listings are read on helper threads, which answer through their own queue.
        self._listed: queue.SimpleQueue = queue.SimpleQueue()
        self._reading: set[str] = set()  # "basket", "account": no second read of one under way
        self._due: dict[str, datetime] = {}  # when each is to be read
        self._warned: set[str] = set()
        self._known_basket: list[str] = []  # the last one read by this process
        # The sign-in. Tokens are kept in memory only.
        self._refused_tokens: set[str] = set()  # not sent again in this session
        self._waiting = False  # for a sign-in
        self._resume_at: datetime | None = None  # after an unexpected error
        self._previous: datetime | None = None  # when the last pass ended
        self._done_day: str | None = None  # a day not to be followed any further
        self._holiday: str | None = None
        self._told_sleep: datetime | None = None
        self._lost: set[str] = set()  # the streams whose loss was told
        self._restart_at: dict[str, datetime] = {}
        self._alive_since: datetime | None = None  # both streams, without a break
        # Rows not stored yet, the newest of each key.
        self._latest: dict[str, dict] = {}
        self._indices: dict[str, dict] = {}
        self._minutes: dict[tuple, dict] = {}
        self._index_minutes: dict[tuple, dict] = {}
        self._written: datetime | None = None
        self._write_failed = False
        self._unended: list[str] = []  # the session's minutes not finished yet
        self._closed = False

    def run(self) -> None:
        while not self._stop.is_set():
            self.step()
            self._wait(self._pause())

    def stop(self) -> None:
        """Have ``run`` return; safe from any thread."""
        self._stop.set()
        for link in list(self._links.values()):
            link.closed.set()

    def step(self) -> None:
        """One pass: take in what arrived, follow the clock, finish minutes, store. An unexpected
        error is logged, the streams are closed and the passes go on a minute later."""
        if self._closed:
            return
        now = self._now()
        if self._resume_at is not None:
            if now < self._resume_at:
                return
            self._resume_at = None
        try:
            self._pass(now)
        except Exception as exc:  # noqa: BLE001 — nothing may end the loop
            self._recover(exc)

    def _recover(self, exc: Exception) -> None:
        # No traceback: its text may hold what the message is masked for.
        logger.error("The stream's loop failed, going on in a minute: %s", self._safe(exc))
        now = self._now()
        self._resume_at = now + timedelta(seconds=_RESTART_AFTER)
        self._drop_streams(now)

    def _drop_streams(self, now: datetime) -> None:
        """Close both streams; what they sent no longer counts as current."""
        self._alive_since = None
        for kind in self._links:
            self._state.lost(kind, now)
            self._lost.add(kind)
        self._close_links(list(self._links))

    def _pass(self, now: datetime) -> None:
        # Read before draining: a loss queued meanwhile then outranks the sign of life.
        heard = self._heard()
        self._drain()
        if self._links and self._previous is not None and (now - self._previous).total_seconds() > _PASS_GAP:
            for kind in list(self._links):
                self._loss(kind, self._previous)
            self._close_links(list(self._links))
        self._alive(heard, now)
        self._follow_clock(now)
        if self._state is not None:
            self._end_minutes(now, _MINUTE_DELAY)
            self._collect_minutes()
        if self._written is None or (now - self._written).total_seconds() >= _WRITE_EVERY:
            self._write(now)
        self._previous = self._now()

    def close(self) -> None:
        """Stop, store the finished minutes and close the streams and the database."""
        self.stop()
        if self._closed:
            return
        self._closed = True
        now = self._now()
        try:
            heard = self._heard()
            self._drain()
            self._alive(heard, now)
            if self._state is not None:
                self._end_minutes(now, 0)
                self._collect_minutes()
            self._collect_latest()
        except Exception as exc:  # noqa: BLE001 — what is pending is still stored
            logger.error("Finishing the stream failed: %s", self._safe(exc))
        self._close_links(list(self._links))
        self._write(now)
        self._store.close()
        self._say_unread()

    def _say_unread(self) -> None:
        """How many frames the clients could not read; nothing when none was opened."""
        if not self._unread:
            return
        counts = ", ".join(f"{name} {'/'.join(map(str, self._unread.get(kind, (0, 0))))}"
                           for kind, name in _KINDS.items())
        self._say(f"Khung tin lạ/hỏng: {counts}.")

    def _pause(self) -> float:
        if self._state is not None or self._minutes or self._index_minutes:
            return 1
        now = self._now()
        return max(1, min(_ASLEEP_WAIT, (self._next_open(now) - now).total_seconds()))

    # What the readers sent.

    def _read(self, link: _Link) -> None:
        """A reader thread's whole work."""
        try:
            for record in link.client.records():
                self._events.put((link, "record", record))
        except VendorNotConfiguredError:
            self._events.put((link, "refused", link.client.sent_token))
        except VendorUnavailableError:
            self._events.put((link, "gave_up", None))
        except Exception as exc:  # noqa: BLE001 — the loop starts the stream again
            logger.error("The %s stream's reader failed: %s", link.kind, self._safe(exc))
            self._events.put((link, "gave_up", None))

    def _drain(self) -> None:
        for _ in range(self._events.qsize()):  # what comes meanwhile waits for the next pass
            link, event, value = self._events.get()
            if self._links.get(link.kind) is not link:
                continue
            if event == "record":
                self._state.apply(value)
            elif event == "signed_in":
                self._signed_in(link, value)
            elif event == "lost":
                link.signed_in = False
                self._loss(link.kind, value)
            elif event == "gave_up":
                now = self._now()
                self._loss(link.kind, now)
                self._close_links([link.kind])
                self._restart_at[link.kind] = now + timedelta(seconds=_RESTART_AFTER)
            else:
                self._refused(value)

    def _signed_in(self, link: _Link, at: datetime) -> None:
        link.signed_in = True
        self._alive_since = None
        self._state.signed_in(link.kind, at)
        connected = "Đã nối lại" if link.kind in self._lost else "Đã kết nối"
        self._lost.discard(link.kind)
        self._say(f"{connected} {_KINDS[link.kind]} lúc {at.astimezone(rank.HANOI):%H:%M:%S}.")

    def _loss(self, kind: str, at: datetime) -> None:
        self._alive_since = None
        self._state.lost(kind, at)
        if kind not in self._lost:
            self._lost.add(kind)
            self._say(f"Mất kết nối {_KINDS[kind]} lúc {at.astimezone(rank.HANOI):%H:%M:%S}, đang nối lại.")

    def _refused(self, refused: str | None) -> None:
        """A refused token is not sent again in this session. After a sign-in made since the
        connection took it, both streams are just opened again with the new one."""
        if refused:
            self._refused_tokens.add(refused)
        now = self._now()
        token = self._token()
        if not token or token in self._refused_tokens:
            self._await_sign_in(now, f"TCBS không nhận phiên đăng nhập: {_LOGIN}")
            return
        self._collect_latest()  # what arrived since the last write
        for kind in list(self._links):
            self._loss(kind, now)
        self._close_links(list(self._links))
        self._restart_at.clear()

    def _await_sign_in(self, now: datetime, why: str) -> None:
        """Close both streams and send nothing until ``token()`` gives one not refused."""
        self._waiting = True
        self._collect_latest()  # what arrived since the last write
        self._drop_streams(now)
        self._restart_at.clear()
        if os.environ.get("TCBS_TOKEN"):  # it wins over a new sign-in
            why += " Biến môi trường TCBS_TOKEN đang được ưu tiên: bỏ hoặc thay nó rồi khởi động lại."
        self._say(why)
        self._write(now)

    def _signed_in_to_tcbs(self, now: datetime) -> bool:
        """Whether there is a token to use; asked before any request."""
        token = self._token()
        if token and token not in self._refused_tokens:
            if self._waiting:
                self._waiting = False
                self._due = dict.fromkeys(self._due, now)
            return True
        if not self._waiting:
            why = "TCBS không nhận phiên đăng nhập" if token else "Chưa đăng nhập TCBS"
            self._await_sign_in(now, f"{why}: {_LOGIN}")
        return False

    def _safe(self, exc: Exception) -> str:
        """The only form in which an exception is told or logged: without identifiers or tokens."""
        try:
            token = self._token()
        except Exception:  # noqa: BLE001 — masking must not fail
            token = None
        text = str(exc)
        sent = (link.client.sent_token for link in tuple(self._links.values()))
        for secret in (token, *sent, *tuple(self._refused_tokens)):
            if secret:
                text = text.replace(secret, "***")
        return f"{type(exc).__name__}: {redact_ids(_JWT.sub('***', text))}"

    # The listings.

    def _read_listings(self, now: datetime) -> None:
        """Start the reads that are due, each on a thread of its own."""
        threads = []
        for kind in [kind for kind, at in self._due.items() if at <= now and kind not in self._reading]:
            del self._due[kind]
            self._reading.add(kind)
            threads.append(threading.Thread(target=self._fetch, args=(kind,), name=f"market-stream-{kind}",
                                            daemon=True))
            threads[-1].start()
        _within(threads, _READ_WAIT)

    def _fetch(self, kind: str) -> None:
        """A helper thread's whole work."""
        try:
            if kind == "basket":
                codes = [row["symbol"].upper() for row in self._list_symbols(self.basket)]
            else:
                codes = rank.held_codes(self._read_book())
        except Exception as exc:  # noqa: BLE001 — tried again later
            self._listed.put((kind, None, self._safe(exc)))
        else:
            self._listed.put((kind, codes, None))

    def _take_listings(self, now: datetime) -> None:
        answers = [self._listed.get() for _ in range(self._listed.qsize())]
        for kind, codes, error in sorted(answers, key=lambda answer: answer[0] != "basket"):
            self._reading.discard(kind)
            if kind == "basket" and codes is not None:
                self._known_basket = codes
            if self._state is None:
                continue
            if codes is None:
                self._due[kind] = now + timedelta(seconds=_RETRY[kind])
                self._warn_unread(kind, error)
                codes = self._known_basket if kind == "basket" else []
            else:
                self._due.pop(kind, None)
                self._warned.discard(kind)
            self._follow(kind, codes, now)

    def _warn_unread(self, kind: str, error: str) -> None:
        if kind in self._warned:
            return
        self._warned.add(kind)
        if kind == "basket":
            logger.warning("Basket %s unreadable: %s", self.basket, error)
            self._say(f"Không đọc được rổ {self.basket}, mỗi phút thử lại một lần.")
        else:
            logger.warning("Account unreadable: %s", error)
            self._say("Không đọc được tài khoản nên chưa theo dõi mã đang giữ, 10 phút nữa thử lại.")

    def _follow(self, kind: str, codes: list[str], now: datetime) -> None:
        """Add the listings not followed yet, on the open streams too."""
        new = [code for code in dict.fromkeys(codes) if code not in self._symbols]
        if not new:
            return
        self._symbols += new
        self._state.follow(new, now)
        for link in self._links.values():
            self._add_listings(link, new)
        what = f"mã rổ {self.basket}" if kind == "basket" else "mã đang giữ"
        more = "" if kind == "basket" else "thêm "
        self._say(f"Theo dõi {more}{len(new)} {what}: {', '.join(new)}.")

    def _heard(self) -> dict[_Link, datetime]:
        """When each signed-in client last had a frame."""
        return {link: link.client.last_frame_at for link in self._links.values()
                if link.client.signed_in and link.client.last_frame_at is not None}

    def _alive(self, heard: dict[_Link, datetime], now: datetime) -> None:
        current = 0
        for link, at in heard.items():
            if self._links.get(link.kind) is link and link.signed_in:
                self._state.alive(link.kind, at)
                current += (now - at).total_seconds() <= _SILENCE
        if current < len(_KINDS):
            self._alive_since = None
        elif self._alive_since is None:
            self._alive_since = now

    # The clock.

    def _follow_clock(self, now: datetime) -> None:
        day = now.astimezone(rank.HANOI).date().isoformat()
        if self._state is not None and (day != self._state.day or now >= _close_time(self._state.day)):
            self._end_session(now)
        in_hours = now.weekday() < 5 and rank.session_open(day, now)
        if self._state is None and in_hours and day != self._done_day:
            self._start_session(day, now)
        if self._state is not None and in_hours and self._signed_in_to_tcbs(now):
            self._read_listings(now)
        self._take_listings(now)
        if self._state is not None and self._is_holiday(now):
            self._holiday = day
            self._say("Hôm nay không có giao dịch (ngày nghỉ).")
            self._end_session(now)
        if self._state is not None:
            # With any listing, or none to be had for now: the indices are still followed.
            if in_hours and not self._waiting and (self._symbols or not self._reading):
                for kind in _KINDS:
                    if kind not in self._links and now >= self._restart_at.get(kind, now):
                        self._open(kind)
        elif not in_hours or day == self._done_day:
            until = self._next_open(now)
            if until != self._told_sleep:
                self._told_sleep = until
                self._say(f"Ngoài phiên, ngủ đến {until:%H:%M} ngày {until:%d/%m/%Y}.")

    def _next_open(self, now: datetime) -> datetime:
        opening = now.astimezone(rank.HANOI).replace(hour=9, minute=0, second=0, microsecond=0)
        if opening <= now:
            opening += timedelta(days=1)
        while opening.weekday() >= 5 or opening.date().isoformat() in (self._done_day, self._holiday):
            opening += timedelta(days=1)
        return opening

    def _is_holiday(self, now: datetime) -> bool:
        """Nothing dated today came, though something followed could have: from 09:20, after five
        minutes of both streams alive."""
        return (bool(self._state.followed) and not self._state.dated_today and (now.hour, now.minute) >= _HOLIDAY_FROM
                and self._alive_since is not None and (now - self._alive_since).total_seconds() >= _HOLIDAY_ALIVE)

    def _start_session(self, day: str, now: datetime) -> None:
        self._state = SessionState(day)
        self._unended = list(_TRADING_MINUTES)
        self._lost.clear()
        self._restart_at.clear()
        self._alive_since = None
        self._symbols = []
        self._due = dict.fromkeys(("basket", "account") if self._read_book else ("basket",), now)
        self._warned.clear()
        self._refused_tokens.clear()  # a new session may try once
        self._waiting = False

    def _end_session(self, now: datetime) -> None:
        """Store what the session still holds, close the streams and follow this day no more."""
        self._end_minutes(now, _MINUTE_DELAY)
        self._collect_minutes()
        self._collect_latest()
        self._close_links(list(self._links))
        self._done_day, self._state = self._state.day, None
        self._write(now)

    # The connections.

    def _open(self, kind: str) -> None:
        link = _Link(kind)
        link.client = self._factories[kind](
            silence_limit=_SILENCE, now=self._now, sleep=link.closed.wait,
            on_connection=lambda connected, at: self._events.put((link, "signed_in" if connected else "lost", at)))
        if self._symbols:
            link.client.subscribe(self._symbols, _BOARD_CHANNELS if kind == "board" else _HISTORY_CHANNELS)
        if kind == "board":
            link.client.subscribe_indices(tuple(_INDEX_CODES))
            if self._symbols:
                link.client.request_snapshot(self._symbols, every_sign_in=True)
        self._links[kind] = link
        link.thread = threading.Thread(target=self._read, args=(link,), name=f"market-stream-{kind}", daemon=True)
        link.thread.start()

    @staticmethod
    def _add_listings(link: _Link, symbols: list[str]) -> None:
        """Ask an open stream for listings found after it was opened."""
        link.client.subscribe(symbols, _BOARD_CHANNELS if link.kind == "board" else _HISTORY_CHANNELS)
        if link.kind == "board":
            link.client.request_snapshot(symbols, every_sign_in=True)

    def _close_client(self, client) -> None:
        try:
            client.close()
        except Exception as exc:  # noqa: BLE001 — it is being thrown away
            logger.warning("Closing a stream failed: %s", self._safe(exc))

    def _close_links(self, kinds: list[str]) -> None:
        """Retire the streams. Closing a socket can wait for the server, so it is not waited for
        beyond a short limit."""
        links = [self._links.pop(kind) for kind in kinds]
        closers = []
        for link in links:
            link.closed.set()
            closers.append(threading.Thread(target=self._close_client, args=(link.client,),
                                            name="market-stream-close", daemon=True))
            closers[-1].start()
        _within(closers + [link.thread for link in links])
        for link in links:
            unknown, malformed = self._unread.get(link.kind, (0, 0))
            sent = vars(link.client)
            self._unread[link.kind] = (unknown + sent.get("unknown_frames", 0),
                                       malformed + sent.get("malformed_frames", 0))

    # Storing.

    def _end_minutes(self, now: datetime, delay: float) -> None:
        start_of_day = datetime.fromisoformat(self._state.day).replace(tzinfo=rank.HANOI)
        while self._unended:
            start = start_of_day + timedelta(seconds=_TRADING_MINUTES[self._unended[0]])
            if now < start + timedelta(seconds=60 + delay):
                return
            self._state.end_minute(self._unended.pop(0))

    def _collect_minutes(self) -> None:
        rows, index_rows = self._state.take_minutes()
        self._minutes.update({(row["symbol"], row["day"], row["time"]): row for row in rows})
        self._index_minutes.update({(row["code"], row["day"], row["time"]): row for row in index_rows})

    def _collect_latest(self) -> None:
        if self._state is not None:
            self._latest.update({row["symbol"]: row for row in self._state.latest_rows()})
            self._indices.update({row["code"]: row for row in self._state.index_rows()})

    def _write(self, now: datetime) -> None:
        """Everything pending in one transaction; a failed one is kept for the next."""
        self._collect_latest()
        pending = (self._latest, self._indices, self._minutes, self._index_minutes)
        if not any(pending):
            return
        self._written = now
        try:
            self._store.write(*(rows.values() for rows in pending))
        except sqlite3.Error as exc:
            if not self._write_failed:
                logger.warning("Storing the stream failed, will retry: %s", self._safe(exc))
            self._write_failed = True
            return
        if self._write_failed:
            self._say("Đã ghi lại được vào market.db.")
        self._write_failed = False
        for rows in pending:
            rows.clear()


# --- one process at a time -------------------------------------------------------------------------

LOCK_HELD = "Một tiến trình khác đang giữ kết nối TCBS (mỗi token chỉ một kết nối)."
_LOCK_RETRY = 30  # seconds between two tries for a lock another process holds
_STOP_WAIT = 4.0  # seconds a background thread is given to end


@contextmanager
def connection_lock() -> Iterator[bool]:
    """Hold ``tcbs-stream.lock`` beside the TCBS sign-in, the limit being per token; yields whether it
    is held, without waiting. The operating system frees it when its process dies, killed or not."""
    path = tcbs.AUTH_FILE.with_name("tcbs-stream")
    path.parent.mkdir(parents=True, exist_ok=True)
    with files.locked(path, wait=False) as held:
        yield held


class Background:
    """A ``MarketStream`` on a daemon thread of its own, holding the connection's lock. While another
    process holds it, says so once and tries again every 30 seconds."""

    def __init__(self, config: dict, basket: str, read_book: Callable | None, say: Callable[[str], None]):
        self._args, self._say = (config, basket, read_book), say
        self._stop = threading.Event()
        self._loop: MarketStream | None = None
        self.thread = threading.Thread(target=self._run, name="market-stream", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        """End the wait or the loop, giving the thread 4 seconds."""
        self._stop.set()
        if self._loop is not None:
            self._loop.stop()
        self.thread.join(_STOP_WAIT)

    def _run(self) -> None:
        try:
            told = False
            while not self._stop.is_set():
                with connection_lock() as held:
                    if held:
                        self._follow()
                        return
                if not told:
                    told = True
                    self._say(f"{LOCK_HELD} Sẽ tự nối khi tiến trình đó dừng.")
                self._stop.wait(_LOCK_RETRY)
        except Exception as exc:  # noqa: BLE001 — whoever runs beside it goes on
            why = " ".join(f"{type(exc).__name__}: {redact_ids(_JWT.sub('***', str(exc)))}".split())
            logger.error("The background stream ended: %s", why)
            self._say(f"Luồng dữ liệu TCBS đã dừng: {why}")

    def _follow(self) -> None:
        self._loop = MarketStream(*self._args, say=self._say)
        try:
            if not self._stop.is_set():  # else ``stop`` may have found no loop to end
                self._loop.run()
        finally:
            self._loop.close()


def start_background(config: dict, basket: str, read_book: Callable | None,
                     say: Callable[[str], None]) -> Background:
    """Follow the sessions beside whatever else this process does, until ``stop()``."""
    return Background(config, basket, read_book, say)
