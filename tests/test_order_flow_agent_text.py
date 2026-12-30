"""Agent-facing order-flow text and point-in-time safeguards."""

from datetime import datetime

import pytest

from tradingagents import collect, market_stream, rank
from tradingagents.dataflows import order_flow, router
from tradingagents.dataflows.errors import NoMarketDataError, VendorUnavailableError


def _store(path):
    config = {"market_db_path": str(path)}
    conn = collect.connect(config)
    conn.executescript(market_stream.SCHEMA)
    return config, conn


def _window(conn, day, buy, sell):
    conn.execute(
        "INSERT INTO flow_15m (day,symbol,investor_group,time,buy_volume,sell_volume) VALUES (?,?,?,?,?,?)",
        (day, "FPT", "all", "09:00:00", buy, sell),
    )
    conn.commit()


def test_past_run_never_calls_get_and_excludes_later_dates(tmp_path):
    config, conn = _store(tmp_path / "market.db")
    for day in ("2026-11-03", "2026-11-04", "2026-11-05"):
        _window(conn, day, 100, 50)
    conn.execute("INSERT INTO flow_ratio_1d VALUES ('FPT','2026-11-05','all',.7,.3,2.33,'month')")
    conn.execute("INSERT INTO day_summary (symbol,day,foreign_buy,foreign_sell,foreign_room) VALUES ('FPT','2026-11-05',10,5,100)")
    conn.execute("INSERT INTO ticks (symbol,day,seq,time,price,volume,side) VALUES ('FPT','2026-11-05',1,'10:00:00',100,10,'B')")
    conn.execute("INSERT INTO put_through (floor,day,seq,symbol,price,volume,value,time) VALUES ('HOSE','2026-11-05',1,'FPT',100,10,1000,'10:00:00')")
    conn.commit()
    conn.close()
    before = (tmp_path / "market.db").read_bytes()

    requests = []

    def fake_get(*args, **kwargs):
        requests.append((args, kwargs))
        raise AssertionError("past runs must not send requests")

    flow = order_flow.build(
        "FPT.VN", "2026-11-04", config=config,
        now=datetime(2026, 11, 6, 10, tzinfo=rank.HANOI), get=fake_get,
    )
    assert requests == []
    assert flow["session_day"] == "2026-11-04"
    assert "2026-11-05" not in repr(flow)
    assert "2026-11-06" not in repr(flow)
    rendered = order_flow.render(flow)
    assert "2026-11-05" not in rendered
    assert "2026-11-06" not in rendered
    assert "2026-11-04" in rendered
    assert (tmp_path / "market.db").read_bytes() == before


@pytest.mark.parametrize("symbol", ["0700.HK", "AAPL", "NVDA", "VNINDEX", "^VN30", "VN30F1M", "41I1GB000", "BTC-USD"])
def test_non_vietnamese_symbol_returns_no_data_without_store_or_request(tmp_path, monkeypatch, symbol):
    from tradingagents.dataflows.vendors import tcbs

    requests = []
    storage_reads = []

    def fake_get(*args, **kwargs):
        requests.append((args, kwargs))

    def forbidden(*args, **kwargs):
        storage_reads.append((args, kwargs))
        raise AssertionError("non-Vietnamese symbols must return before storage access")

    monkeypatch.setattr(tcbs, "_get", fake_get)
    monkeypatch.setattr(order_flow, "_stored", forbidden)
    with pytest.raises(NoMarketDataError) as raised:
        order_flow.get_order_flow(symbol, "2026-11-04")
    text = router.no_data_available(raised.value)
    assert text.startswith("NO_DATA_AVAILABLE")
    assert requests == []
    assert storage_reads == []


def test_past_without_stored_data_is_unavailable_and_names_current_day_limit(tmp_path):
    config, conn = _store(tmp_path / "market.db")
    conn.close()
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(order_flow, "get_config", lambda: config)
    monkeypatch.setattr(rank, "hanoi_now", lambda: datetime(2026, 11, 6, 10, tzinfo=rank.HANOI))
    try:
        with pytest.raises(VendorUnavailableError) as raised:
            order_flow.get_order_flow("FPT.VN", "2026-11-04")
        text = router.vendor_unavailable("get_order_flow", raised.value)
    finally:
        monkeypatch.undo()
    assert text.startswith("DATA_UNAVAILABLE")
    assert "No order flow figures were stored" in text
    assert "TCBS serves only the current day" in text


def test_past_without_market_database_says_nothing_was_stored(tmp_path, monkeypatch):
    monkeypatch.setattr(order_flow, "get_config", lambda: {"market_db_path": str(tmp_path / "missing.db")})
    monkeypatch.setattr(rank, "hanoi_now", lambda: datetime(2026, 11, 6, 10, tzinfo=rank.HANOI))
    with pytest.raises(VendorUnavailableError) as raised:
        order_flow.get_order_flow("FPT.VN", "2026-11-04")
    text = router.vendor_unavailable("get_order_flow", raised.value)

    assert text.startswith("DATA_UNAVAILABLE")
    assert "No order flow figures were stored" in text
    assert "TCBS serves only the current day" in text


def test_past_missing_requested_day_names_latest_stored_session(tmp_path):
    config, conn = _store(tmp_path / "market.db")
    _window(conn, "2026-11-03", 100, 50)
    conn.close()
    flow = order_flow.build(
        "FPT.VN", "2026-11-04", config=config,
        now=datetime(2026, 11, 6, 10, tzinfo=rank.HANOI),
    )
    text = order_flow.render(flow)
    assert flow["session_day"] == "2026-11-03"
    assert "2026-11-04 had no stored session data" in text
    assert "latest stored session used: 2026-11-03" in text
    assert "had not yet had a session" not in text


def test_render_identifies_units_dates_sources_and_explains_groups():
    flow = {
        "symbol": "FPT", "as_of": "2026-11-06", "session_day": "2026-11-06",
        "provisional": False, "taken_at": None,
        "active": {"day": {"day": "2026-11-06", "source": "bsa-ext", "buy_volume": 100,
                            "sell_volume": 50, "net_volume": 50, "buy_ratio": 2 / 3},
                   "avg_5": {"buy_ratio": 0.6, "sessions": 3, "wanted": 5, "missing": 2,
                             "first_day": "2026-11-02", "last_day": "2026-11-06", "source": "bsa-month"},
                   "avg_20": {"missing": "No closed sessions"}},
        "intraday": {"day": "2026-11-06", "source": "bsa-ext", "windows": []},
        "groups": {"day": "2026-11-06", "source": "bsa-ext", **{
            name: {"net_volume": 1, "net_5": {"missing": "No matched volumes"},
                   "net_20": {"missing": "No matched volumes"}} for name in ("sheep", "wolf", "shark")}},
        **{name: {"missing": "not available"} for name in
           ("foreign", "large_trades", "price_levels", "average_price", "order_book", "put_through")},
    }
    text = order_flow.render(flow)
    assert "3 of 5 sessions" in text
    assert "2026-11-02 to 2026-11-06" in text
    assert "TCBS does not publish" in text
    assert "split into several matches" in text
    assert "No matched volumes" in text
    assert "None" not in text
    assert len(text) < 6000


def test_render_prints_each_available_figure_with_units_dates_and_source():
    flow = {
        "symbol": "FPT", "as_of": "2026-11-06", "session_day": "2026-11-06",
        "provisional": False, "taken_at": None,
        "active": {
            "day": {"day": "2026-11-06", "source": "bsa-ext", "buy_volume": 100,
                    "sell_volume": 50, "net_volume": 50, "buy_ratio": 2 / 3},
            "avg_5": {"buy_ratio": .6, "sessions": 3, "wanted": 5, "first_day": "2026-11-02",
                      "last_day": "2026-11-06", "source": "bsa-month"},
            "avg_20": {"missing": "No closed sessions"},
        },
        "intraday": {"day": "2026-11-06", "source": "bsa-ext", "windows": [
            {"time": f"{hour:02d}:{minute:02d}:00", "buy_volume": 100, "sell_volume": 50,
             "net_volume": 50, "buy_ratio": 2 / 3, "unfinished": False}
            for hour in range(9, 15) for minute in (0, 15, 30, 45)
        ]},
        "groups": {"day": "2026-11-06", "source": "bsa-ext", **{
            name: {"day": "2026-11-06", "net_volume": 25,
                   "net_5": {"net_volume": 20, "sessions": 3, "wanted": 5, "first_day": "2026-11-02",
                             "last_day": "2026-11-06", "source": "bsa-ext"},
                   "net_20": {"missing": "No matched volumes"}}
            for name in ("sheep", "wolf", "shark")}},
        "foreign": {"day": "2026-11-06", "source": "board", "buy_volume": 200, "sell_volume": 100,
                    "net_volume": 100, "net_5": {"missing": "No closed sessions"},
                    "net_20": {"missing": "No closed sessions"},
                    "room": {"day": "2026-11-06", "source": "board", "volume": 500}},
        "large_trades": {"day": "2026-11-06", "source": "ticks", "threshold": 200_000_000,
                         "count": 2, "value": 500_000_000},
        "price_levels": {"day": "2026-11-06", "source": "ticks", "levels": [
            {"price": 10_000, "volume": 500, "share_of_volume": .5}]},
        "average_price": {"day": "2026-11-06", "source": "ticks", "price": 10_000},
        "order_book": {"day": "2026-11-06", "source": "board", "bids": [
            {"price": 10_000, "volume": 500}], "asks": [{"price": 10_100, "volume": 300}], "imbalance": .25},
        "put_through": {"day": "2026-11-06", "source": "put_through", "count": 1,
                        "volume": 100, "value": 1_000_000},
    }
    text = order_flow.render(flow)
    for expected in (
        "buy volume 100 shares", "buy ratio 66.67%", "3 of 5 sessions, 2026-11-02 to 2026-11-06",
        "09:00:00", "500 shares", "10,000 VND", "200,000,000 VND", "board",
        "Order book", "imbalance 25.00%", "put_through",
    ):
        assert expected in text
