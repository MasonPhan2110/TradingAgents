"""The shared reads and the basis a scan hands to the fast beat (t425 s1: AC-10, 11, 15, 28)."""

import sqlite3
import time

import pytest

from tests.test_daily import _closes
from tests.test_rank import _book
from tests.test_scan_price_sources import NOW, Rest, _members, _row, _scan, _store, config  # noqa: F401
from tradingagents import market_stream, rank, scan

pytestmark = pytest.mark.unit

DAY = "2026-11-04"


def _index_row(value):
    return {"code": "VNINDEX", "day": DAY, "value": value, "change": value - 1_700,
            "change_percent": (value / 1_700 - 1) * 100, "board_at": NOW.isoformat()}


def test_one_read_only_connection_and_two_queries_for_thirty_listings(tmp_path, monkeypatch):
    path = tmp_path / "market.db"
    symbols = [f"S{i:02d}" for i in range(30)]
    market_stream.Store({"market_db_path": str(path)}).write(latest=[_row(s) for s in symbols])
    opened, queries = [], []
    real = sqlite3.connect

    def connect(*args, **kwargs):
        opened.append((args, kwargs))
        conn = real(*args, **kwargs)
        conn.set_trace_callback(queries.append)
        return conn

    monkeypatch.setattr(market_stream.sqlite3, "connect", connect)
    listings, _ = market_stream.live_state(path, symbols, now=NOW)

    assert len(listings) == 30
    assert len(opened) == 1 and opened[0][0][0].endswith("?mode=ro")
    assert len(queries) == 2 and not any("_1m" in q for q in queries)


def test_a_locked_store_raises_within_two_seconds_and_reads_after_release(tmp_path):
    path = tmp_path / "market.db"
    market_stream.Store({"market_db_path": str(path)}).write(latest=[_row("HDB")])
    lock = sqlite3.connect(path, isolation_level=None)
    lock.execute("PRAGMA journal_mode=DELETE")
    lock.execute("BEGIN EXCLUSIVE")
    started = time.monotonic()
    try:
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            market_stream.live_state(path, ["HDB"], now=NOW)
    finally:
        lock.close()

    assert time.monotonic() - started < 2
    assert "HDB" in market_stream.live_state(path, ["HDB"], now=NOW)[0]


def test_an_index_table_alone_is_still_read(tmp_path):
    path = tmp_path / "market.db"
    market_stream.Store({"market_db_path": str(path)}).write(indices=[_index_row(1_717)])
    conn = sqlite3.connect(path)
    conn.execute("DROP TABLE stream_latest")
    conn.commit()
    conn.close()

    listings, indices = market_stream.live_state(path, ["HDB"], now=NOW)

    assert listings == {} and indices["VNINDEX"]["value"] == 1_717


@pytest.mark.parametrize("last_bar", [DAY, "2026-11-03"])
def test_both_index_sources_give_the_same_change(config, monkeypatch, last_bar):  # noqa: F811
    _members(config, "HDB")
    _store(config, _row("HDB"))
    Rest(monkeypatch, basket=["HDB"])
    # previous session closed at 1700; today's bar, when there, stands at 1717
    bars = (_closes([1700, 1717], start="2026-11-03") if last_bar == DAY
            else _closes([1650, 1700], start="2026-11-02"))

    result = scan.run(config, "VN30", None, index_bars=lambda c, t: bars)

    prev = result.basis.index_prev["VNINDEX"]
    assert prev == 1_700
    fast = scan.stream_index(dict(_index_row(1_717), age=0), prev, DAY, NOW)
    assert fast["change"] == pytest.approx(1_717 / 1_700 - 1, abs=1e-4)
    if last_bar == DAY:
        assert fast["change"] == pytest.approx(result.indices["VNINDEX"]["change"], abs=1e-4)


@pytest.mark.parametrize("price", [20_500, 20_800, 21_800, 22_440])
def test_evaluate_from_the_basis_raises_the_scan_s_price_alerts(config, monkeypatch, price):  # noqa: F811
    _members(config, "HDB")
    _store(config, _row("HDB", price=price))
    Rest(monkeypatch, basket=["HDB"])
    result = _scan(config, _book(1_000_000, HDB=10))
    basis = result.basis
    capital = basis.cash + sum(h["shares"] * result.quotes[s]["price"] for s, h in basis.held.items())

    _rows, alerts, _replan = scan.evaluate(basis.watch, basis.held, result.quotes, result.indices, result.width,
                                           basis.levels, NOW, capital)

    def price_alerts(found):
        return sorted((a.key, a.message) for a in found if a.kind not in scan.SLOW_ONLY)

    assert price_alerts(alerts) == price_alerts(result.alerts)


def test_a_stream_price_keeps_its_board_time_when_rest_reads_the_basket(config, monkeypatch):  # noqa: F811
    """HDB is served by the stream; FPT is missing, so the whole basket is asked. HDB's price is still the
    stream's, so its time must be the stream's too (design: ``read_at`` is ``board_at`` for a websocket price)."""
    _members(config, "HDB", "FPT")
    _store(config, _row("HDB", age=45))
    Rest(monkeypatch, basket=["HDB", "FPT"])
    monkeypatch.setattr(rank, "hanoi_now", lambda: NOW)

    result = _scan(config, _book(0, HDB=10, FPT=10))

    assert result.quotes["HDB"]["source"] == "websocket"
    assert result.basis.read_at["FPT"] == NOW.isoformat()
    assert result.basis.read_at["HDB"] == _row("HDB", age=45)["board_at"]
