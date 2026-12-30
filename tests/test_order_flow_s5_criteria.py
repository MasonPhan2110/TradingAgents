"""Stream s5 checks that go through the real request and stream-reading paths."""

import json
import sqlite3
from datetime import datetime, timedelta

import pytest
import requests

from tradingagents import collect, market_stream
from tradingagents.dataflows import order_flow
from tradingagents.dataflows.errors import NoMarketDataError, VendorError

DAY = "2026-11-06"  # A Friday.


@pytest.fixture(autouse=True)
def reset_request_pacer(monkeypatch):
    monkeypatch.setattr(order_flow, "_PACE_LAST", None)


def _config(tmp_path):
    return {"market_db_path": str(tmp_path / "market.db"), "results_dir": str(tmp_path)}


def _at(clock, day=DAY):
    return datetime.fromisoformat(f"{day}T{clock}+07:00")


def _quote(day, **values):
    """TCBS's board answer for FPT dated ``day``."""
    year, month, date_ = day.split("-")
    row = {"symbol": "FPT", "buyForeignQtty": 7, "sellForeignQtty": 2, "room": 30, "avg": 99,
           "totalVol": 100, "matchPrice": 100, "bidPrice01": 99, "bidQtty01": 4,
           "offerPrice01": 101, "offerQtty01": 2, **values}
    return {"tradingDate": f"{date_}/{month}/{year}", "data": [row]}


def _board_get(day, calls=None):
    from tradingagents.dataflows.vendors import tcbs

    def get(path, params):
        if calls is not None:
            calls.append(path)
        return _quote(day) if path == tcbs.QUOTES_PATH else {}

    return get


def _stream_row(config, now, age):
    conn = sqlite3.connect(collect.db_path(config))
    conn.executescript(market_stream.SCHEMA)
    alive = (now - timedelta(seconds=age)).isoformat()
    values = {"symbol": "FPT", "day": now.date().isoformat(), "foreign_buy": 80, "foreign_sell": 30,
              "foreign_room": 400, "bid1_price": 98, "bid1_volume": 6, "ask1_price": 102, "ask1_volume": 2,
              "record_at": alive, "board_at": alive, "history_at": alive}
    conn.execute(f"INSERT INTO stream_latest ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                 tuple(values.values()))
    conn.commit()
    conn.close()


# AC-15
@pytest.mark.parametrize("age, source, bought, room", [
    (0, "stream_latest", 80, 400),
    (60, "stream_latest", 80, 400),
    (61, "board", 7, 30),
])
def test_stream_row_is_used_up_to_60_seconds_old_then_the_board(tmp_path, age, source, bought, room):
    config, now, calls = _config(tmp_path), _at("10:30:00"), []
    _stream_row(config, now, age)

    flow = order_flow.build("FPT.VN", DAY, config=config, now=now, get=_board_get(DAY, calls))

    assert flow["foreign"]["source"] == source
    assert flow["foreign"]["buy_volume"] == bought
    assert flow["foreign"]["room"] == {"day": DAY, "source": source, "volume": room}
    assert flow["order_book"]["source"] == source


# AC-18
@pytest.mark.parametrize("today, clock, latest, phrase", [
    ("2026-11-08", "10:30:00", "2026-11-06", "had no session"),  # Sunday
    ("2026-11-06", "16:00:00", "2026-11-05", "had no session"),  # weekday holiday, after 15:00
    ("2026-11-06", "08:59:59", "2026-11-05", "had not yet had a session"),
])
def test_day_without_a_session_uses_the_latest_one_and_dates_nothing_today(tmp_path, today, clock, latest, phrase):
    flow = order_flow.build("FPT.VN", today, config=_config(tmp_path), now=_at(clock, today),
                            get=_board_get(latest))
    text = order_flow.render(flow)

    assert flow["session_day"] == latest
    assert flow["provisional"] is False
    assert f"{today} {phrase}" in text
    parts = {name: value for name, value in flow.items() if isinstance(value, dict)}
    assert f'"{today}"' not in json.dumps(parts)


# AC-19
@pytest.mark.parametrize("clock, provisional", [
    ("09:00:00", True), ("14:59:59", True), ("15:00:00", False),
])
def test_provisional_notice_boundaries(tmp_path, clock, provisional):
    flow = order_flow.build("FPT.VN", DAY, config=_config(tmp_path), now=_at(clock), get=_board_get(DAY))
    text = order_flow.render(flow)

    assert flow["session_day"] == DAY
    assert flow["provisional"] is provisional
    assert ("provisional, not final" in text) is provisional
    if provisional:
        assert text.index(f"Reading taken at {DAY}T{clock}") < text.index("Active flow")


# AC-30
def test_live_run_sends_only_gets(monkeypatch, tmp_path):
    sent = []

    class Response:
        status_code = 200

        def json(self):
            return {}

    monkeypatch.setenv("TCBS_TOKEN", "test-token")
    monkeypatch.setattr(requests, "get", lambda url, **kwargs: sent.append(url) or Response())
    for method in ("post", "put", "patch", "delete", "request"):
        monkeypatch.setattr(requests, method, lambda *args, **kwargs: pytest.fail("not a GET"))

    with pytest.raises(NoMarketDataError):
        order_flow.build("FPT", DAY, config=_config(tmp_path), now=_at("10:30:00"))

    assert sent


# AC-31
def test_a_whole_call_stops_after_the_second_failure(tmp_path):
    from tradingagents.dataflows.errors import VendorUnavailableError

    calls = []

    def get(path, params):
        calls.append(path)
        raise VendorUnavailableError("throttled")

    order_flow.build("FPT.VN", DAY, config=_config(tmp_path), now=_at("10:30:00"), get=get)

    assert len(calls) == 2


# AC-35
@pytest.mark.parametrize("today, clock", [
    (DAY, "10:30:00"), (DAY, "15:30:00"), (DAY, "08:30:00"), ("2026-11-07", "10:30:00"),
])
@pytest.mark.parametrize("others_stored", [False, True])
def test_unknown_bare_code_takes_at_most_two_requests_and_saves_nothing(tmp_path, today, clock, others_stored):
    config, calls = _config(tmp_path), []
    if others_stored:
        conn = collect.connect(config)
        for day in ("2026-11-05", today):
            conn.execute("INSERT INTO flow_ratio_1d VALUES ('FPT', ?, 'all', 0.5, 0.5, 1, 'bsa-month')", (day,))
        conn.commit()
        conn.close()
    path = collect.db_path(config)
    before = path.read_bytes() if path.exists() else None

    with pytest.raises(NoMarketDataError):
        order_flow.build("IBM", today, config=config, now=_at(clock, today),
                         get=lambda p, params: calls.append(p) or {})

    assert len(calls) <= 2
    assert (path.read_bytes() if path.exists() else None) == before


# AC-36
@pytest.mark.parametrize("body", [
    {"data": 5}, {"data": [1]}, {"data": "x"}, {"data": [{}]}, {"data": [{"tradingDate": None}]},
    {"data": [{"symbol": "FPT"}], "tradingDate": "soon"},
])
def test_unexpected_answers_raise_only_vendor_errors(tmp_path, body):
    try:
        flow = order_flow.build("FPT.VN", DAY, config=_config(tmp_path), now=_at("10:30:00"),
                                get=lambda *args: body)
    except VendorError:
        return
    order_flow.render(flow)


# AC-36
@pytest.mark.parametrize("status", [401, 403])
def test_refused_sign_in_text_and_log_hold_no_token_or_account_number(monkeypatch, tmp_path, caplog, status):
    token = "eyJhbGciOi.eyJzdWIiOi.c2lnbmF0dXJl"

    class Response:
        status_code = status

        def json(self):
            return {"message": f"account 105C123456 may not use token {token}"}

    monkeypatch.setenv("TCBS_TOKEN", token)
    monkeypatch.setattr(requests, "get", lambda url, **kwargs: Response())
    config = _config(tmp_path)
    conn = collect.connect(config)  # Stored figures, so that the text is rendered.
    conn.execute("INSERT INTO flow_ratio_1d VALUES ('FPT', '2026-11-05', 'all', 0.5, 0.5, 1, 'bsa-month')")
    conn.commit()
    conn.close()

    text = order_flow.render(order_flow.build("FPT.VN", DAY, config=config, now=_at("10:30:00")))

    assert "tradingagents login tcbs" in text
    for secret in ("105C123456", token):
        assert secret not in text
        assert secret not in caplog.text
