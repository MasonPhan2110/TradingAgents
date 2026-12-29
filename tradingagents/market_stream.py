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

import sqlite3
from collections.abc import Iterable
from datetime import datetime

from tradingagents import collect, rank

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
