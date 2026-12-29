from datetime import datetime
import threading

import pytest

from tradingagents.dataflows import order_flow
from tradingagents.dataflows.errors import NoMarketDataError, VendorNotConfiguredError, VendorUnavailableError


def test_client_retries_a_vendor_failure_once_with_injected_waits():
    calls = []
    waits = []

    def get(path, params):
        calls.append((path, params))
        if len(calls) == 1:
            raise VendorUnavailableError("temporary")
        return {"ok": True}

    client = order_flow._Client(get=get, sleep=waits.append, clock=lambda: 0)
    assert client.call("/x", {"a": 1}) == {"ok": True}
    assert len(calls) == 2
    assert sum(waits) <= 5


def test_client_stops_after_its_second_vendor_failure():
    calls = []
    waits = []

    def get(*args):
        calls.append(args)
        raise VendorUnavailableError("offline")

    client = order_flow._Client(get=get, sleep=waits.append, clock=lambda: 0)
    with pytest.raises(VendorUnavailableError):
        client.call("/x", {})
    assert len(calls) == 2
    assert sum(waits) <= 5


def test_client_does_not_retry_missing_tcbs_sign_in():
    calls = []
    client = order_flow._Client(get=lambda *args: (calls.append(args), (_ for _ in ()).throw(
        VendorNotConfiguredError("sign in")))[1], sleep=lambda _: None, clock=lambda: 0)
    with pytest.raises(VendorNotConfiguredError):
        client.call("/x", {})
    assert len(calls) == 1


def test_clients_share_eight_per_second_pacing_across_threads(monkeypatch):
    monkeypatch.setattr(order_flow, "_PACE_LAST", None)
    clock_value = [0.0]
    sent = []
    clock_lock = threading.Lock()

    def clock():
        with clock_lock:
            return clock_value[0]

    def sleep(delay):
        with clock_lock:
            clock_value[0] += delay

    def get(path, params):
        sent.append(clock())
        return {}

    clients = [order_flow._Client(get=get, sleep=sleep, clock=clock) for _ in range(2)]
    threads = [threading.Thread(target=client.call, args=("/x", {})) for client in clients for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(sent) == 10
    assert all(later - earlier >= 0.125 for earlier, later in zip(sorted(sent), sorted(sent)[1:]))


def test_live_intraday_day_comes_from_dated_bars_and_board(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-05"]))
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    monkeypatch.setattr(collect, "bars_page", lambda client, symbol, to: [
        (symbol, "2026-11-06 10:00", "2026-11-06", 1, 1, 1, 1, 100),
    ])
    board_calls = []

    def board(*, tickers, get):
        board_calls.append(tickers)
        return {"trading_date": "2026-11-06", "rows": [{
            "symbol": "FPT", "price": 100, "average": 99, "volume": 100,
            "foreign_buy": 2, "foreign_sell": 1, "foreign_room": 50,
            "bids": [{"price": 99, "volume": 4}] * 3,
            "asks": [{"price": 101, "volume": 2}] * 3,
        }]}

    monkeypatch.setattr(tcbs_market, "board", board)
    flow = order_flow.build("FPT.VN", "2026-11-06", config=config,
                            now=datetime.fromisoformat("2026-11-06T10:30:00+07:00"),
                            get=lambda *args: {}, fetch=True)
    assert flow["session_day"] == "2026-11-06"
    assert board_calls == [["FPT"]]
    assert flow["foreign"]["buy_volume"] == 2


def test_live_intraday_prefers_fresh_today_stream_row(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data())
    from tradingagents import collect, market_stream
    from tradingagents.dataflows.vendors import tcbs_market

    monkeypatch.setattr(collect, "bars_page", lambda *args: [
        ("FPT", "2026-11-06 10:00", "2026-11-06", 1, 1, 1, 1, 100),
    ])
    row = {"day": "2026-11-06", "price": 100, "average": 99, "volume_total": 100,
           "foreign_buy": 8, "foreign_sell": 3, "foreign_room": 40,
           "bid1_price": 99, "bid1_volume": 4, "ask1_price": 101, "ask1_volume": 2}
    monkeypatch.setattr(market_stream, "latest", lambda *args, **kwargs: {"FPT": row})
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: pytest.fail("fresh stream row should avoid board REST"))

    flow = order_flow.build("FPT.VN", "2026-11-06", config=config,
                            now=datetime.fromisoformat("2026-11-06T10:30:00+07:00"),
                            get=lambda *args: {}, fetch=True)

    assert flow["foreign"]["source"] == "stream_latest"
    assert flow["foreign"]["buy_volume"] == 8
    assert flow["order_book"]["source"] == "stream_latest"


def test_live_intraday_uses_board_when_stream_row_is_stale(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-06"]))
    from tradingagents import market_stream
    from tradingagents.dataflows.vendors import tcbs_market

    monkeypatch.setattr(market_stream, "latest", lambda *args, **kwargs: {})
    board_calls = []
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: (
        board_calls.append(kwargs["tickers"]) or {
            "trading_date": "2026-11-06", "rows": [{"symbol": "FPT", "foreign_buy": 7,
                "foreign_sell": 2, "foreign_room": 30, "bids": [], "asks": []}],
        }
    ))

    flow = order_flow.build("FPT.VN", "2026-11-06", config=config,
                            now=datetime.fromisoformat("2026-11-06T10:30:00+07:00"),
                            get=lambda *args: {}, fetch=True)

    assert board_calls == [["FPT"]]
    assert flow["foreign"]["source"] == "board"
    assert flow["foreign"]["buy_volume"] == 7


def test_live_stored_session_still_fetches_missing_book_and_foreign(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-06"]))
    from tradingagents.dataflows.vendors import tcbs_market

    board_calls = []
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: (
        board_calls.append(kwargs["tickers"]) or {
            "trading_date": "2026-11-06", "rows": [{"symbol": "FPT", "foreign_buy": 4,
                "foreign_sell": 1, "foreign_room": 25, "bids": [], "asks": []}],
        }
    ))
    flow = order_flow.build("FPT.VN", "2026-11-06", config=config,
                            now=datetime.fromisoformat("2026-11-06T10:30:00+07:00"),
                            get=lambda *args: {}, fetch=True)

    assert board_calls == [["FPT"]]
    assert flow["foreign"]["buy_volume"] == 4


@pytest.mark.parametrize("day, clock, expected", [
    ("2026-11-06", "2026-11-06T08:30:00+07:00", "2026-11-05"),
    ("2026-11-07", "2026-11-07T10:30:00+07:00", "2026-11-06"),
])
def test_live_preopen_and_weekend_text_identifies_latest_session(monkeypatch, tmp_path, day, clock, expected):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=[expected]))

    flow = order_flow.build("FPT.VN", day, config=config,
                            now=datetime.fromisoformat(clock), get=lambda *args: pytest.fail("must not fetch"))
    text = order_flow.render(flow)

    assert flow["session_day"] == expected
    assert flow["provisional"] is False
    assert f"{day} had not yet had a session" in text
    assert f"{day};" not in text


def test_live_weekday_holiday_uses_prior_dated_board_session(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-05"]))
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    monkeypatch.setattr(collect, "bars_page", lambda *args: [])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: {
        "trading_date": "2026-11-05", "rows": [{"symbol": "FPT", "foreign_buy": 7,
            "foreign_sell": 2, "foreign_room": 30, "average": 99, "bids": [], "asks": []}],
    })
    flow = order_flow.build("FPT.VN", "2026-11-06", config=config,
                            now=datetime.fromisoformat("2026-11-06T10:30:00+07:00"),
                            get=lambda *args: {}, fetch=True)
    text = order_flow.render(flow)

    assert flow["session_day"] == "2026-11-05"
    assert flow["provisional"] is False
    assert "2026-11-06" in text and "had not yet had a session" in text


def test_live_read_failure_still_uses_rest_board(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "unreadable.db"), "results_dir": str(tmp_path)}
    (tmp_path / "unreadable.db").write_text("not a sqlite database")
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    monkeypatch.setattr(collect, "bars_page", lambda *args: [])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: {
        "trading_date": "2026-11-06", "rows": [{"symbol": "FPT", "foreign_buy": 9,
            "foreign_sell": 2, "foreign_room": 30, "average": 99, "bids": [], "asks": []}],
    })
    flow = order_flow.build("FPT.VN", "2026-11-06", config=config,
                            now=datetime.fromisoformat("2026-11-06T10:30:00+07:00"),
                            get=lambda *args: {}, fetch=True)

    assert flow["session_day"] == "2026-11-06"
    assert flow["foreign"]["buy_volume"] == 9


def test_after_close_text_has_no_provisional_notice(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-06"]))
    flow = order_flow.build("FPT.VN", "2026-11-06", config=config,
                            now=datetime.fromisoformat("2026-11-06T15:00:00+07:00"),
                            get=lambda *args: {}, fetch=False)

    assert flow["provisional"] is False
    assert "provisional" not in order_flow.render(flow)


def test_live_in_session_text_puts_provisional_notice_before_figures(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-06"]))
    from tradingagents import collect

    monkeypatch.setattr(collect, "bars_page", lambda *args: [
        ("FPT", "2026-11-06 10:00", "2026-11-06", 1, 1, 1, 1, 100),
    ])
    flow = order_flow.build("FPT.VN", "2026-11-06", config=config,
                            now=datetime.fromisoformat("2026-11-06T10:30:00+07:00"),
                            get=lambda *args: {}, fetch=True)
    text = order_flow.render(flow)

    assert flow["provisional"] is True
    assert text.index("Reading taken at 2026-11-06T10:30:00+07:00") < text.index("Active flow")
    assert "provisional, not final" in text


def test_unknown_bare_share_stays_no_market_data_after_bars_and_board(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data())
    from tradingagents.dataflows.vendors import tcbs_market

    calls = []
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: (_ for _ in ()).throw(
        (calls.append("board"), NoMarketDataError("IBM", "IBM", "not listed"))[1]))
    with pytest.raises(NoMarketDataError):
        order_flow.build("IBM", "2026-11-06", config=config,
                         now=datetime.fromisoformat("2026-11-06T10:30:00+07:00"),
                         get=lambda path, params: {"data": []}, fetch=True)
    assert calls == ["board"]

