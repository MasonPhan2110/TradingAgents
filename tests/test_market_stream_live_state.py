import sqlite3
from datetime import datetime, timedelta

import pytest

from tradingagents import market_stream, rank

pytestmark = pytest.mark.unit

NOW = datetime(2026, 11, 4, 10, 0, tzinfo=rank.HANOI)


def _listing(symbol="HDB", age=0):
    at = (NOW - timedelta(seconds=age)).isoformat()
    return {"symbol": symbol, "day": "2026-11-04", "price": 21_800,
            "reference": 21_000, "ceiling": 22_450, "floor": 19_550,
            "board_at": at, "record_at": at}


def _index(code="VNINDEX"):
    return {"code": code, "day": "2026-11-04", "value": 1_250,
            "change": 10, "change_percent": 0.8, "board_at": NOW.isoformat()}


def _store(path, listings=(), indices=(), *, schema=True):
    conn = sqlite3.connect(path)
    if schema:
        conn.executescript(market_stream.SCHEMA)
    market_stream.Store({"market_db_path": str(path)}).write(latest=listings, indices=indices) if schema else None
    conn.close()


def test_live_state_reads_both_stream_tables_with_one_read_only_connection_and_two_queries(tmp_path, monkeypatch):
    path = tmp_path / "market.db"
    _store(path, [_listing()], [_index()])
    calls = []
    real_connect = sqlite3.connect

    def connect(*args, **kwargs):
        original = real_connect(*args, **kwargs)

        class Connection:
            @property
            def row_factory(self):
                return original.row_factory

            @row_factory.setter
            def row_factory(self, value):
                original.row_factory = value

            def __getattr__(self, name):
                return getattr(original, name)

            def execute(self, query, params=()):
                calls.append(query)
                return original.execute(query, params)

        return Connection()

    monkeypatch.setattr(market_stream.sqlite3, "connect", connect)
    listings, indices = market_stream.live_state(path, ["HDB"], now=NOW)

    assert listings["HDB"]["age"] == 0
    assert indices["VNINDEX"]["age"] == 0
    assert len(calls) == 2
    assert all("stream_1m" not in query for query in calls)


@pytest.mark.parametrize("age, expected", [(60, True), (61, False)])
def test_live_state_keeps_raw_rows_and_age_for_the_caller(tmp_path, age, expected):
    path = tmp_path / "market.db"
    _store(path, [_listing(age=age)])

    listings, _ = market_stream.live_state(path, ["HDB"], now=NOW)

    assert ("HDB" in listings) is True
    assert listings["HDB"]["age"] == age


def test_live_state_does_not_read_unfollowed_listings_when_symbols_are_empty(tmp_path):
    path = tmp_path / "market.db"
    _store(path, [_listing("HDB")])

    listings, indices = market_stream.live_state(path, [], now=NOW)

    assert listings == {}
    assert indices == {}


@pytest.mark.parametrize("kind", ["missing", "partial"])
def test_live_state_returns_empty_part_for_missing_store_or_table(tmp_path, kind):
    path = tmp_path / "market.db"
    if kind == "partial":
        conn = sqlite3.connect(path)
        conn.execute("CREATE TABLE stream_latest (symbol TEXT, day TEXT, board_at TEXT)")
        conn.commit()
        conn.close()

    listings, indices = market_stream.live_state(path, ["HDB"], now=NOW)

    assert listings == {} and indices == {}


def test_live_state_propagates_damaged_database(tmp_path):
    path = tmp_path / "market.db"
    path.write_bytes(b"not sqlite")

    with pytest.raises(sqlite3.DatabaseError):
        market_stream.live_state(path, ["HDB"], now=NOW)
