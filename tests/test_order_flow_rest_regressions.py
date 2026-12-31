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
    rows = [("FPT", "2026-11-06", kind, "ok") for kind in
            ("ticks", "flow_15m", "day_summary", "flow_ratio_1d")]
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


def test_missing_prior_weekday_ratios_refetch_month_despite_ok_session_record(monkeypatch, tmp_path):
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    config = {"market_db_path": str(tmp_path / "market.db"), "results_dir": str(tmp_path)}
    conn = collect.connect(config)
    conn.executemany(
        "INSERT INTO collect_runs (symbol, day, kind, status, rows, requests, detail, at) "
        "VALUES (?, ?, ?, ?, 0, 0, '', '')",
        [("FPT", "2026-11-06", "flow_ratio_1d", "ok"),
         ("FPT", "2026-11-06", "flow_15m", "empty"),
         ("FPT", "2026-11-06", "ticks", "empty"),
         *((floor, "2026-11-06", "put_through", "empty") for floor in tcbs_market.FLOORS)],
    )
    conn.execute(
        "INSERT INTO flow_ratio_1d (symbol, day, investor_group, buy_ratio, sell_ratio, buy_sell_ratio, source) "
        "VALUES ('FPT', '2026-11-05', 'all', 0.5, 0.5, 1, 'bsa-month')"
    )
    conn.commit()
    conn.close()

    month_calls = []
    monkeypatch.setattr(collect, "fetch_month", lambda *args: month_calls.append(args) or collect.Item(
        "FPT", "2026-11-06", "flow_ratio_1d", "partial", "fixture", [], 4))
    data = order_flow._Data(sessions=["2026-11-06"])
    now = datetime.fromisoformat("2026-11-06T16:30:00+07:00")

    order_flow._fetch_missing(data, "FPT", "2026-11-06", object(), config, now)

    assert len(month_calls) == 1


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
    connect = sqlite3.connect
    opens = []

    def count_store_opens(database, *args, **kwargs):
        if str(path) in str(database):
            opens.append(database)
        return connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", count_store_opens)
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
    assert len(opens) == 1


def _record_complete_collect_day(config, day):
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    conn = collect.connect(config)
    rows = [("FPT", day, kind, "ok") for kind in ("ticks", "flow_15m", "day_summary")]
    rows.extend((floor, day, "put_through", "empty") for floor in tcbs_market.FLOORS)
    conn.executemany("INSERT INTO collect_runs (symbol, day, kind, status, rows, requests, detail, at) "
                     "VALUES (?, ?, ?, ?, 0, 0, '', '')", rows)
    conn.commit()
    conn.close()


@pytest.mark.parametrize(("clock", "stored_day", "bar_rows", "quote_day", "expected_session", "expected_status"), [
    ("2026-11-06T10:30:00+07:00", "2026-11-05", [("2026-11-06",)], "2026-11-06", "2026-11-06", "today"),
    ("2026-11-06T16:30:00+07:00", "2026-11-05", [("2026-11-06",)], "2026-11-06", "2026-11-06", "today"),
    ("2026-11-06T10:30:00+07:00", "2026-11-05", [("2026-11-05",)], "2026-11-05", "2026-11-05", "no_session"),
    ("2026-11-06T08:30:00+07:00", "2026-11-04", [("2026-11-05",)], None, "2026-11-05", "not_yet"),
    ("2026-11-07T10:30:00+07:00", "2026-11-05", [("2026-11-06",)], None, "2026-11-06", "no_session"),
])
def test_complete_old_store_does_not_hide_newer_session_evidence(
        monkeypatch, tmp_path, clock, stored_day, bar_rows, quote_day, expected_session, expected_status):
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    config = {"market_db_path": str(tmp_path / "market.db"), "results_dir": str(tmp_path)}
    _record_complete_collect_day(config, stored_day)
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=[stored_day]))
    requested = {"bars": 0, "board": 0}

    def bars_page(*args):
        requested["bars"] += 1
        return [("FPT", f"{day} 14:59", day, 1, 1, 1, 1, 100) for (day,) in bar_rows]

    def board(**kwargs):
        requested["board"] += 1
        if quote_day is None:
            return None
        return {"trading_date": quote_day, "rows": [{"symbol": "FPT", "average": 100,
            "volume": 100, "foreign_buy": 5, "foreign_sell": 2, "foreign_room": 30,
            "bids": [], "asks": []}]}

    monkeypatch.setattr(collect, "bars_page", bars_page)
    monkeypatch.setattr(tcbs_market, "board", board)
    flow = order_flow.build("FPT.VN", clock[:10], config=config, now=datetime.fromisoformat(clock), get=lambda *args: {})

    assert flow["session_day"] == expected_session
    assert flow["provisional"] is (expected_status == "today" and clock[11:13] != "16")
    assert flow["session_status"] == expected_status
    assert requested["bars"] == 1
    assert requested["board"] >= (1 if expected_status == "today" or "no_session" in expected_status else 0)


@pytest.mark.parametrize("clock", ["2026-11-06T10:30:00+07:00", "2026-11-06T16:30:00+07:00"])
def test_unreadable_store_is_not_reopened_after_first_failed_read(monkeypatch, tmp_path, clock):
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    path = tmp_path / "locked.db"
    path.write_bytes(b"locked store fixture")
    opens = []

    def counted_connect(*args, **kwargs):
        opens.append(args[0])
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(sqlite3, "connect", counted_connect)
    monkeypatch.setattr(collect, "bars_page", lambda *args: [])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: {
        "trading_date": "2026-11-06", "rows": [{"symbol": "FPT", "reference": 99,
            "open": 99, "high": 99, "low": 99, "price": 99, "foreign_buy": 5,
            "foreign_sell": 2, "foreign_room": 30, "average": 99, "volume": 0, "value": 0,
            "bids": [], "asks": []}],
    })
    flow = order_flow.build("FPT.VN", "2026-11-06", config={"market_db_path": str(path),
        "results_dir": str(tmp_path)}, now=datetime.fromisoformat(clock), get=lambda *args: {})

    assert flow["foreign"]["buy_volume"] == 5
    assert len(opens) == 1

