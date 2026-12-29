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


class SessionState:
    """The latest state of the listings followed and of the two indices, for the session of ``day``
    (``YYYY-MM-DD``, Hanoi). A new session takes a new object, which drops the earlier day.

    Each stream's fields are kept apart. ``stream`` is ``"board"`` or ``"history"``."""

    def __init__(self, day: str):
        self.day = day
        self.dated_today = False  # until a record dated ``day`` arrives there are no rows
        self.followed: dict[str, datetime] = {}  # listing -> since when
        self._listings: dict[str, _Listing] = {}
        self._indices: dict[str, _Listing] = {}
        self._lost: set[str] = set()
        self._alive: dict[str, datetime] = {}

    def follow(self, symbols: Iterable[str], at: datetime) -> None:
        for symbol in symbols:
            symbol = symbol.upper()
            self.followed.setdefault(symbol, at)
            self._listings.setdefault(symbol, _Listing())

    def signed_in(self, stream: str, at: datetime) -> None:
        """Forget what the stream sent on an earlier connection."""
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

    def alive(self, stream: str, at: datetime) -> None:
        self._alive[stream] = at

    def apply(self, record: tcbs_stream.StreamRecord) -> None:
        """Merge one record. Channels without a column, listings not followed and history records
        not of ``day`` are ignored."""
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
        live = [fields for stream, fields in listing.fields.items()  # the board first, so it wins a tie
                if stream not in self._lost and any(name in fields for name in _SHARED)]
        chosen = max(live, key=lambda fields: fields.get("volume_total", -1), default=None)
        if chosen is None:
            chosen = listing.fields["board"] if "board" in self._lost else {}
        return {name: chosen.get(name) for name in _SHARED}

    def index_rows(self) -> list[dict]:
        """The rows of ``stream_index_latest``; none while the board, their only source, is lost."""
        if not self.dated_today or "board" in self._lost:
            return []
        columns = _TABLES["stream_index_latest"][1]
        return [{**dict.fromkeys(columns), **index.fields["board"], "code": code, "day": self.day,
                 "record_at": _stamp(index.record_at), "board_at": _stamp(self._alive.get("board"))}
                for code, index in sorted(self._indices.items(), key=lambda item: item[0] != "VNINDEX")]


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
