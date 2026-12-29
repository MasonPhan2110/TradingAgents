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
import sqlite3
from collections.abc import Iterable
from datetime import datetime

from tradingagents import collect, rank
from tradingagents.dataflows.vendors import tcbs_stream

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
        times = sorted(time for time in self._finished if self._start(time) + 60 > self._changed_from)
        self._changed_from = None
        rows, index_rows = [], []
        for time in times:
            start = self._start(time)
            end = start + 60
            board_up, history_up = self._alive_at("board", end), self._alive_at("history", end)
            listings, indices = self._frozen[time]
            for symbol, since in self.followed.items():
                if since.timestamp() >= end:
                    continue
                values = None
                if board_up or history_up:
                    complete = since.timestamp() <= start and self._covered("history", start, end)
                    values = self._minute_values(symbol, int(start), listings.get(symbol, {}) if board_up else {},
                                                 history_up, complete)
                self._give(rows, "stream_1m", symbol, time, values)
            for code in _INDEX_CODES.values():
                self._give(index_rows, "stream_index_1m", code, time, indices.get(code) if board_up else None)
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
