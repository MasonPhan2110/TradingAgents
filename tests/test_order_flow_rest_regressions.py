from datetime import datetime
import sqlite3
import time

import pytest

from tradingagents.dataflows import order_flow
from tradingagents.dataflows.errors import NoMarketDataError


@pytest.fixture(autouse=True)
def reset_request_pacer(monkeypatch):
    monkeypatch.setattr(order_flow, "_PACE_LAST", None)


@pytest.mark.parametrize(("clock", "quote_day", "bar_day"), [
    ("2026-11-06T10:30:00+07:00", "2026-11-05", None),
    ("2026-11-06T16:30:00+07:00", "2026-11-06", "2026-11-05"),
])
def test_closed_board_summary_is_only_added_after_summary_item_validation(
        monkeypatch, tmp_path, clock, quote_day, bar_day):
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-05"]))
    bars = [] if bar_day is None else [("FPT", f"{bar_day} 14:59", bar_day, 1, 1, 1, 1, 10)]
    monkeypatch.setattr(collect, "bars_page", lambda *args: bars)
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: {
        "trading_date": quote_day, "rows": [{"symbol": "FPT", "price": 100, "average": 99,
            "volume": 100_000, "foreign_buy": 777, "foreign_sell": 0, "foreign_room": 50,
            "bids": [], "asks": []}],
    })

    flow = order_flow.build("FPT.VN", "2026-11-06", config={"market_db_path": str(tmp_path / "absent.db"),
        "results_dir": str(tmp_path)}, now=datetime.fromisoformat(clock), get=lambda *args: {})

    assert flow["foreign"].get("buy_volume") != 777
    assert flow["average_price"].get("price") is None


@pytest.mark.parametrize("clock", ["2026-11-06T10:30:00+07:00", "2026-11-06T16:30:00+07:00"])
def test_board_listing_missing_keeps_stored_figures(monkeypatch, tmp_path, clock):
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    data = order_flow._Data(sessions=["2026-11-05"], summaries=[{
        "symbol": "FPT", "day": "2026-11-05", "average": 90, "volume": 10,
        "foreign_buy": 4, "foreign_sell": 2, "foreign_room": 20, "source": "day_summary",
    }])
    monkeypatch.setattr(order_flow, "_stored", lambda *args: data)
    monkeypatch.setattr(collect, "bars_page", lambda *args: [])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: (_ for _ in ()).throw(
        NoMarketDataError("FPT.VN", "FPT", "not listed")))

    flow = order_flow.build("FPT.VN", "2026-11-06", config={"market_db_path": str(tmp_path / "absent.db"),
        "results_dir": str(tmp_path)}, now=datetime.fromisoformat(clock), get=lambda *args: {})

    assert flow["foreign"]["buy_volume"] == 4


def test_monday_preopen_recognizes_stored_friday_without_requests(monkeypatch, tmp_path):
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    config = {"market_db_path": str(tmp_path / "market.db"), "results_dir": str(tmp_path)}
    conn = collect.connect(config)
    rows = [("FPT", "2026-11-06", kind, "ok") for kind in ("ticks", "flow_15m", "day_summary")]
    rows.extend((floor, "2026-11-06", "put_through", "empty") for floor in tcbs_market.FLOORS)
    conn.executemany("INSERT INTO collect_runs (symbol, day, kind, status, rows, requests, detail, at) "
                     "VALUES (?, ?, ?, ?, 0, 0, '', '')", rows)
    conn.commit()
    conn.close()
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-06"]))
    monkeypatch.setattr(collect, "bars_page", lambda *args: pytest.fail("stored Friday is already current"))
    flow = order_flow.build("FPT.VN", "2026-11-09", config=config,
        now=datetime.fromisoformat("2026-11-09T08:30:00+07:00"),
        get=lambda *args: pytest.fail("should not fetch"))
    assert flow["session_day"] == "2026-11-06"


def test_unreadable_locked_store_does_not_reopen_for_stream_latest(monkeypatch, tmp_path):
    from tradingagents import collect, market_stream
    from tradingagents.dataflows.vendors import tcbs_market

    path = tmp_path / "market.db"
    setup = sqlite3.connect(path)
    setup.execute("CREATE TABLE marker (value INTEGER)")
    setup.commit()
    setup.close()
    locker = sqlite3.connect(path, timeout=0)
    locker.execute("BEGIN EXCLUSIVE")
    monkeypatch.setattr(collect, "bars_page", lambda *args: [])
    monkeypatch.setattr(market_stream, "latest", lambda *args, **kwargs: pytest.fail(
        "do not touch the locked store again"))
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: {
        "trading_date": "2026-11-06", "rows": [{"symbol": "FPT", "foreign_buy": 5,
            "foreign_sell": 2, "foreign_room": 30, "average": 99, "bids": [], "asks": []}],
    })

    try:
        started = time.monotonic()
        flow = order_flow.build("FPT.VN", "2026-11-06", config={"market_db_path": str(path),
            "results_dir": str(tmp_path)}, now=datetime.fromisoformat("2026-11-06T10:30:00+07:00"),
            get=lambda *args: {})
        elapsed = time.monotonic() - started
    finally:
        locker.rollback()
        locker.close()

    assert flow["foreign"]["buy_volume"] == 5
    assert elapsed < 5

