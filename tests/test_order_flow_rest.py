import threading
from datetime import datetime, timedelta

import pytest

from tradingagents.dataflows import order_flow
from tradingagents.dataflows.errors import (
    NoMarketDataError,
    VendorNotConfiguredError,
    VendorUnavailableError,
)


@pytest.fixture(autouse=True)
def reset_request_pacer(monkeypatch):
    monkeypatch.setattr(order_flow, "_PACE_LAST", None)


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


def test_client_stops_all_later_calls_after_second_failure():
    calls = []
    client = order_flow._Client(get=lambda *args: (calls.append(args), (_ for _ in ()).throw(
        VendorUnavailableError("offline")))[1], sleep=lambda _: None, clock=lambda: 0)
    with pytest.raises(VendorUnavailableError):
        client.call("/x", {})
    with pytest.raises(VendorUnavailableError):
        client.call("/y", {})
    assert len(calls) == 2


def test_client_caps_total_retry_wait_at_five_seconds():
    attempts = {}

    def get(path, params):
        attempts[path] = attempts.get(path, 0) + 1
        if attempts[path] == 1:
            raise VendorUnavailableError("temporary")
        return {"ok": True}

    client = order_flow._Client(get=get, sleep=lambda _: None, clock=lambda: 0)
    for index in range(7):
        assert client.call(f"/x/{index}", {}) == {"ok": True}

    assert sum(attempts.values()) == 14
    assert client.retry_wait <= 5


def test_live_stored_session_fetches_missing_flow_parts_in_collect_validation_order(monkeypatch, tmp_path):
    from tradingagents import collect

    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    conn = collect.connect(config)
    conn.execute("INSERT INTO bars_1m (symbol, ts, day, open, high, low, close, volume) "
                 "VALUES ('FPT', '2026-11-06 10:00', '2026-11-06', 1, 1, 1, 1, 250)")
    conn.commit()
    conn.close()
    data = order_flow._Data(sessions=["2026-11-06"])
    calls = []

    def flow(client, symbol, day, volume):
        calls.append(("flow", symbol, day, volume))
        return collect.Item(symbol, day, "flow_15m", "ok", "", [], 4)

    def month(client, symbol, day, now):
        calls.append(("month", symbol, day))
        return collect.Item(symbol, day, "flow_ratio_1d", "ok", "", [], 4)

    def deals(client, floor, day, now, before):
        calls.append(("deals", floor, day, before))
        return collect.Item(floor, day, "put_through", "empty", "", [], 1)

    def ticks(client, symbol, day, volume):
        calls.append(("ticks", symbol, day, volume))
        return collect.Item(symbol, day, "ticks", "ok", "", [], 1)

    monkeypatch.setattr(collect, "fetch_flow", flow)
    monkeypatch.setattr(collect, "fetch_month", month)
    monkeypatch.setattr(collect, "fetch_deals", deals)
    monkeypatch.setattr(collect, "fetch_ticks", ticks)

    client = order_flow._Client(get=lambda *args: {})
    order_flow._fetch_missing(data, "FPT", "2026-11-06", client, config,
                              datetime.fromisoformat("2026-11-06T16:00:00+07:00"))

    assert [call[0] for call in calls] == ["flow", "month", "deals", "deals", "deals", "ticks"]
    assert calls[0] == ("flow", "FPT", "2026-11-06", 250)
    assert data.items and all(item.status in {"ok", "empty"} for item in data.items)


def test_complete_closed_collect_session_rechecks_missing_month_ratios(monkeypatch, tmp_path):
    from tradingagents import collect
    from tradingagents.dataflows import order_flow as module
    from tradingagents.dataflows.vendors import tcbs_market

    config = {"market_db_path": str(tmp_path / "market.db"), "results_dir": str(tmp_path)}
    conn = collect.connect(config)
    # A completed day's collection still needs a month refresh when no
    # flow_ratio_1d run exists for this exact session day.
    rows = [("FPT", "2026-11-06", kind, "ok") for kind in
            ("ticks", "flow_15m", "day_summary")]
    rows.extend((floor, "2026-11-06", "put_through", "empty") for floor in tcbs_market.FLOORS)
    conn.executemany("INSERT INTO collect_runs (symbol, day, kind, status, rows, requests, detail, at) "
                     "VALUES (?, ?, ?, ?, 0, 0, '', '')", rows)
    conn.commit()
    conn.close()
    data = module._Data(sessions=["2026-11-06"])
    calls = []
    monkeypatch.setattr(collect, "bars_page", lambda *args: [])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: None)
    monkeypatch.setattr(collect, "fetch_month", lambda *args: (
        calls.append(args[2]) or collect.Item(args[1], args[2], "flow_ratio_1d", "empty", "", [], 4)))
    client = module._Client(get=lambda *args: pytest.fail("only the month gap should call REST"))

    assert not module._collection_complete(config, "FPT", "2026-11-06")
    module._populate_rest(data, "FPT", client, config,
                          datetime.fromisoformat("2026-11-06T16:00:00+07:00"), "2026-11-06")
    assert calls == ["2026-11-06"]
    assert client.requests == 0


def test_closed_collect_recheck_keeps_computed_result(monkeypatch, tmp_path):
    from tradingagents import collect
    from tradingagents.dataflows import order_flow as module
    from tradingagents.dataflows.vendors import tcbs_market

    config = {"market_db_path": str(tmp_path / "market.db"), "results_dir": str(tmp_path)}
    conn = collect.connect(config)
    rows = [("FPT", "2026-11-06", kind, "ok") for kind in ("ticks", "flow_15m", "day_summary")]
    rows.extend((floor, "2026-11-06", "put_through", "empty") for floor in tcbs_market.FLOORS)
    conn.executemany("INSERT INTO collect_runs (symbol, day, kind, status, rows, requests, detail, at) "
                     "VALUES (?, ?, ?, ?, 0, 0, '', '')", rows)
    conn.commit()
    conn.close()
    monkeypatch.setattr(collect, "bars_page", lambda *args: [])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: None)
    monkeypatch.setattr(collect, "fetch_month", lambda *args:
                        collect.Item(args[1], args[2], "flow_ratio_1d", "empty", "", [], 4))
    flow = module.build("FPT.VN", "2026-11-06", config=config,
                        now=datetime.fromisoformat("2026-11-06T16:00:00+07:00"), get=lambda *args: {})
    assert flow["session_day"] == "2026-11-06"


def test_empty_month_status_does_not_count_as_an_ok_ratio_day(tmp_path):
    from tradingagents import collect
    from tradingagents.dataflows import order_flow as module
    from tradingagents.dataflows.vendors import tcbs_market

    config = {"market_db_path": str(tmp_path / "market.db"), "results_dir": str(tmp_path)}
    conn = collect.connect(config)
    rows = [("FPT", "2026-11-06", kind, "ok") for kind in ("ticks", "flow_15m", "day_summary")]
    rows.append(("FPT", "2026-11-06", "flow_ratio_1d", "empty"))
    rows.extend((floor, "2026-11-06", "put_through", "empty") for floor in tcbs_market.FLOORS)
    conn.executemany("INSERT INTO collect_runs (symbol, day, kind, status, rows, requests, detail, at) "
                     "VALUES (?, ?, ?, ?, 0, 0, '', '')", rows)
    conn.commit()
    conn.close()

    assert not module._collection_complete(config, "FPT", "2026-11-06")


def test_complete_friday_collection_on_saturday_does_not_send_rest_requests(monkeypatch, tmp_path):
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
    data = order_flow._Data(sessions=["2026-11-06"])
    client = order_flow._Client(get=lambda *args: pytest.fail("complete Friday must not call REST on Saturday"))

    order_flow._populate_rest(data, "FPT", client, config,
                              datetime.fromisoformat("2026-11-07T12:00:00+07:00"), "2026-11-07")

    assert client.requests == 0


@pytest.mark.parametrize("now", ["2026-11-07T12:00:00+07:00", "2026-11-09T08:30:00+07:00"])
def test_complete_session_with_prior_month_and_twenty_ratio_days_needs_no_requests(monkeypatch, tmp_path, now):
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    config = {"market_db_path": str(tmp_path / "market.db"), "results_dir": str(tmp_path)}
    conn = collect.connect(config)
    session = "2026-11-06"
    rows = [("FPT", session, kind, "ok") for kind in ("ticks", "flow_15m", "day_summary")]
    rows.extend((floor, session, "put_through", "empty") for floor in tcbs_market.FLOORS)
    # Month collection is recorded on an earlier day, as collect does for a listing.
    rows.append(("FPT", "2026-10-30", "flow_ratio_1d", "ok"))
    conn.executemany("INSERT INTO collect_runs (symbol, day, kind, status, rows, requests, detail, at) "
                     "VALUES (?, ?, ?, ?, 0, 0, '', '')", rows)
    cursor = datetime.fromisoformat("2026-11-05")
    ratio_rows = []
    while len(ratio_rows) < 20:
        if cursor.weekday() < 5:
            ratio_rows.append(("FPT", cursor.date().isoformat(), "all", 0.5, 0.5, 1.0, "bsa-month"))
        cursor -= timedelta(days=1)
    conn.executemany("INSERT INTO flow_ratio_1d VALUES (?, ?, ?, ?, ?, ?, ?)", ratio_rows)
    conn.commit()
    conn.close()

    assert order_flow._collection_complete(config, "FPT", session)
    data = order_flow._Data(sessions=[session])
    client = order_flow._Client(get=lambda *args: pytest.fail("complete collection must not call REST"))
    order_flow._populate_rest(data, "FPT", client, config, datetime.fromisoformat(now), now[:10])
    assert client.requests == 0


def test_rejected_board_summary_keeps_collect_validation_reason(monkeypatch, tmp_path):
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    config = {"market_db_path": str(tmp_path / "market.db"), "results_dir": str(tmp_path)}
    data = order_flow._Data(sessions=["2026-11-06"])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: {
        "trading_date": "2026-11-06", "rows": [{"symbol": "FPT", "average": 100}]
    })
    monkeypatch.setattr(collect, "summary_item", lambda *args: collect.Item(
        "FPT", "2026-11-06", "day_summary", "mismatch", "board trading date does not match", [], 1))
    monkeypatch.setattr(collect, "fetch_flow", lambda *args: collect.Item(
        "FPT", args[2], "flow_15m", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_month", lambda *args: collect.Item(
        "FPT", args[2], "flow_ratio_1d", "ok", "", [], 1))
    monkeypatch.setattr(collect, "fetch_deals", lambda *args: collect.Item(
        args[1], args[2], "put_through", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_ticks", lambda *args: collect.Item(
        "FPT", args[2], "ticks", "empty", "", [], 1))

    order_flow._populate_rest(data, "FPT", order_flow._Client(get=lambda *args: {}), config,
                              datetime.fromisoformat("2026-11-06T16:00:00+07:00"), "2026-11-06")

    assert not data.summaries
    assert data.missing.get("day_summary") == "board trading date does not match"


def test_live_month_recheck_handles_stored_ratio_rows(monkeypatch, tmp_path):
    from tradingagents import collect

    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    data = order_flow._Data(
        sessions=["2026-11-06"],
        ratios=[{"day": "2026-11-05", "investor_group": "all", "buy_ratio": 0.6}],
    )
    requested = []
    monkeypatch.setattr(collect, "fetch_flow", lambda *args: collect.Item("FPT", args[2], "flow_15m", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_month", lambda *args: (
        requested.append((args[1], args[2])) or collect.Item(args[1], args[2], "flow_ratio_1d", "empty", "", [], 1)
    ))
    monkeypatch.setattr(collect, "fetch_deals", lambda *args: collect.Item(args[1], args[2], "put_through", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_ticks", lambda *args: collect.Item("FPT", args[2], "ticks", "empty", "", [], 1))

    order_flow._fetch_missing(data, "FPT", "2026-11-06", order_flow._Client(get=lambda *args: {}), config,
                              datetime.fromisoformat("2026-11-06T16:00:00+07:00"))

    assert requested == [("FPT", "2026-11-06")]


@pytest.mark.parametrize("kind", ["flow_15m", "ticks"])
def test_rejected_collect_item_is_not_used_and_keeps_its_reason(monkeypatch, tmp_path, kind):
    from tradingagents import collect

    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    data = order_flow._Data(sessions=["2026-11-06"])
    rejected = collect.Item("FPT", "2026-11-06", kind, "mismatch", "wrong day volume", [], 1)
    monkeypatch.setattr(collect, "fetch_flow", lambda *args: rejected)
    monkeypatch.setattr(collect, "fetch_month", lambda *args: collect.Item(
        "FPT", args[2], "flow_ratio_1d", "ok", "", [], 1))
    monkeypatch.setattr(collect, "fetch_deals", lambda *args: collect.Item(
        args[1], args[2], "put_through", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_ticks", lambda *args: rejected)

    order_flow._fetch_missing(data, "FPT", "2026-11-06", order_flow._Client(get=lambda *args: {}), config,
                              datetime.fromisoformat("2026-11-06T16:00:00+07:00"),
                              [("FPT", "2026-11-06 10:00", "2026-11-06", 1, 1, 1, 1, 100)] if kind == "ticks" else ())

    assert not data.windows
    assert not data.trades
    assert data.missing[kind] == "wrong day volume"


@pytest.mark.parametrize(
    ("matches", "before", "expected"),
    [
        ([{"symbol": "FPT", "price": 100, "volume": 10, "value": 1000, "time": "10:29:00",
           "accumulated_value": 1000}], [], "ok"),
        ([{"symbol": "FPT", "price": 100, "volume": 10, "value": 1000, "time": "10:31:00",
           "accumulated_value": 1000}], [], "mismatch"),
        ([{"symbol": "FPT", "price": 100, "volume": 10, "value": 1000, "time": "10:29:00",
           "accumulated_value": 1000}], [("FPT", 100, 10, 1000, "10:29:00", 1000)], "mismatch"),
    ],
)
def test_live_put_through_requires_current_nonduplicate_floor_list(monkeypatch, matches, before, expected):
    from tradingagents.dataflows.vendors import tcbs_market

    monkeypatch.setattr(tcbs_market, "put_through", lambda floor, get: {"matches": matches})
    item = order_flow._fetch_live_deals(
        order_flow._Client(get=lambda *args: {}), "MAIN", "2026-11-06",
        datetime.fromisoformat("2026-11-06T10:30:00+07:00"), before,
    )

    assert item.status == expected


def test_live_put_through_accepts_empty_when_no_prior_floor_list(monkeypatch):
    from tradingagents.dataflows.vendors import tcbs_market

    monkeypatch.setattr(tcbs_market, "put_through", lambda floor, get: {"matches": []})
    item = order_flow._fetch_live_deals(
        order_flow._Client(get=lambda *args: {}), "MAIN", "2026-11-06",
        datetime.fromisoformat("2026-11-06T10:30:00+07:00"), [],
    )

    assert item.status == "empty"


def test_live_put_through_accepts_empty_floor_list_as_answer(monkeypatch):
    from tradingagents.dataflows.vendors import tcbs_market

    monkeypatch.setattr(tcbs_market, "put_through", lambda floor, get: {"matches": []})
    item = order_flow._fetch_live_deals(
        order_flow._Client(get=lambda *args: {}), "MAIN", "2026-11-06",
        datetime.fromisoformat("2026-11-06T10:30:00+07:00"), [],
    )

    assert item.status == "empty"


@pytest.mark.parametrize("now", ["2026-11-07T14:50:00+07:00", "2026-11-09T08:30:00+07:00"])
def test_prior_session_put_through_never_uses_undated_live_path(monkeypatch, tmp_path, now):
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    calls = []
    monkeypatch.setattr(collect, "fetch_flow", lambda *args: collect.Item("FPT", args[2], "flow_15m", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_month", lambda *args: collect.Item("FPT", args[2], "flow_ratio_1d", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_deals", lambda *args: (
        calls.append(args[1]) or collect.Item(args[1], args[2], "put_through", "empty", "", [], 1)))
    monkeypatch.setattr(collect, "fetch_ticks", lambda *args: collect.Item("FPT", args[2], "ticks", "empty", "", [], 1))
    monkeypatch.setattr(order_flow, "_fetch_live_deals", lambda *args: pytest.fail("live deals require today's session"))
    monkeypatch.setattr(tcbs_market, "put_through", lambda *args, **kwargs: pytest.fail("must use dated collector"))

    order_flow._fetch_missing(order_flow._Data(sessions=["2026-11-06"]), "FPT", "2026-11-06",
                              order_flow._Client(get=lambda *args: {}), config, datetime.fromisoformat(now))

    assert calls == list(tcbs_market.FLOORS)


def test_live_put_through_no_market_deals_means_empty(monkeypatch, tmp_path):
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(collect, "fetch_flow", lambda *args: collect.Item("FPT", args[2], "flow_15m", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_month", lambda *args: collect.Item("FPT", args[2], "flow_ratio_1d", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_ticks", lambda *args: collect.Item("FPT", args[2], "ticks", "empty", "", [], 1))
    monkeypatch.setattr(tcbs_market, "put_through", lambda floor, get: (_ for _ in ()).throw(
        NoMarketDataError(floor, floor, "no deals")))

    data = order_flow._Data(sessions=["2026-11-06"])
    order_flow._fetch_missing(data, "FPT", "2026-11-06", order_flow._Client(get=lambda *args: {}), config,
                              datetime.fromisoformat("2026-11-06T10:30:00+07:00"))

    assert set(data.floor_statuses.values()) == {"empty"}
    assert "put_through" not in data.missing


def test_live_fetch_reads_previous_minute_bar_page_for_day_volume(monkeypatch, tmp_path):
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    day = "2026-11-06"
    pages = []
    first = [("FPT", (datetime(2026, 11, 6, 10) + timedelta(minutes=minute)).strftime("%Y-%m-%d %H:%M"),
              day, 1, 1, 1, 1, 1) for minute in range(250)]
    second = [("FPT", (datetime(2026, 11, 6, 9) + timedelta(minutes=minute)).strftime("%Y-%m-%d %H:%M"),
               day, 1, 1, 1, 1, 1) for minute in range(20)]
    monkeypatch.setattr(collect, "bars_page", lambda client, symbol, to: (
        pages.append(to) or (first if len(pages) == 1 else second)))
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: {"trading_date": day, "rows": []})
    volumes = []
    monkeypatch.setattr(collect, "fetch_flow", lambda client, symbol, session, volume: (
        volumes.append(volume) or collect.Item(symbol, session, "flow_15m", "empty", "", [], 1)))
    monkeypatch.setattr(collect, "fetch_month", lambda *args: collect.Item("FPT", args[2], "flow_ratio_1d", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_deals", lambda *args: collect.Item(args[1], args[2], "put_through", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_ticks", lambda *args: collect.Item("FPT", args[2], "ticks", "empty", "", [], 1))

    order_flow._populate_rest(order_flow._Data(sessions=[day]), "FPT", order_flow._Client(get=lambda *args: {}),
                              config, datetime.fromisoformat(f"{day}T10:30:00+07:00"), day)

    assert len(pages) == 2
    assert volumes == [270]


def test_weekend_fetch_pages_while_oldest_bar_is_on_latest_session(monkeypatch):
    from tradingagents import collect

    pages = []
    day = "2026-11-06"
    first = [("FPT", f"{day} 13:{minute:02d}", day, 1, 1, 1, 1, 1) for minute in range(250)]
    second = [("FPT", f"{day} 09:{minute:02d}", day, 1, 1, 1, 1, 1) for minute in range(30)]
    monkeypatch.setattr(collect, "bars_page", lambda client, symbol, to:
                        pages.append(to) or (first if len(pages) == 1 else second))
    result = order_flow._fetch_session_bars(
        collect, order_flow._Client(get=lambda *args: {}), "FPT",
        datetime.fromisoformat("2026-11-07T12:00:00+07:00"), "2026-11-07")

    assert len(pages) == 2
    assert len(result) == 280


@pytest.mark.parametrize("now", ["2026-11-06T10:30:00+07:00", "2026-11-06T16:00:00+07:00"])
def test_build_filters_rest_put_through_to_analysed_listing(monkeypatch, tmp_path, now):
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    day = "2026-11-06"
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=[day]))
    monkeypatch.setattr(collect, "bars_page", lambda *args: [
        ("FPT", f"{day} 10:00", day, 100, 100, 100, 100, 100)])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: {"trading_date": day, "rows": []})
    monkeypatch.setattr(collect, "fetch_flow", lambda *args: collect.Item("FPT", day, "flow_15m", "empty", "", [], 0))
    monkeypatch.setattr(collect, "fetch_month", lambda *args: collect.Item("FPT", day, "flow_ratio_1d", "empty", "", [], 0))
    monkeypatch.setattr(collect, "fetch_ticks", lambda *args: collect.Item("FPT", day, "ticks", "empty", "", [], 0))
    statuses = dict.fromkeys(tcbs_market.FLOORS, "ok")

    def floor_rows(floor, session):
        symbols = {"HOSE": [("FPT", 100, 10, 1000, "10:00:00", 1000)],
                   "HNX": [("ABC", 200, 20, 4000, "10:01:00", 4000)]}
        return [(floor, session, seq, *row) for seq, row in enumerate(symbols.get(floor, []))]

    monkeypatch.setattr(collect, "fetch_deals", lambda client, floor, session, clock, before: collect.Item(
        floor, session, "put_through", statuses[floor], "", floor_rows(floor, session), 0))
    monkeypatch.setattr(order_flow, "_fetch_live_deals", lambda client, floor, session, clock, before:
                        collect.Item(floor, session, "put_through", statuses[floor], "",
                                     floor_rows(floor, session), 0))
    flow = order_flow.build("FPT.VN", day, config=config, now=datetime.fromisoformat(now),
                            get=lambda *args: {}, fetch=True)

    assert flow["put_through"].get("count") == 1
    assert flow["put_through"].get("value") == 1000


def test_build_reports_zero_put_through_for_listing_when_all_floors_answer_other_symbols(monkeypatch, tmp_path):
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    day = "2026-11-06"
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=[day]))
    monkeypatch.setattr(collect, "bars_page", lambda *args: [("FPT", f"{day} 10:00", day, 1, 1, 1, 1, 1)])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: {"trading_date": day, "rows": []})
    monkeypatch.setattr(collect, "fetch_flow", lambda *args: collect.Item("FPT", day, "flow_15m", "empty", "", [], 0))
    monkeypatch.setattr(collect, "fetch_month", lambda *args: collect.Item("FPT", day, "flow_ratio_1d", "empty", "", [], 0))
    monkeypatch.setattr(collect, "fetch_ticks", lambda *args: collect.Item("FPT", day, "ticks", "empty", "", [], 0))
    monkeypatch.setattr(order_flow, "_fetch_live_deals", lambda client, floor, session, clock, before:
                        collect.Item(floor, session, "put_through", "empty", "", [], 0))
    monkeypatch.setattr(collect, "fetch_deals", lambda client, floor, session, clock, before: collect.Item(
        floor, session, "put_through", "ok", "",
        [(floor, session, 1, "ABC", 100, 10, 1000, "10:00:00", 1000)] if floor == "HOSE" else [], 0))

    flow = order_flow.build("FPT.VN", day, config=config,
                            now=datetime.fromisoformat("2026-11-06T16:00:00+07:00"),
                            get=lambda *args: {}, fetch=True)

    assert flow["put_through"]["count"] == 0


def test_failed_live_fetch_marks_each_missing_part_unavailable_with_login_hint(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-06"]))
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    monkeypatch.setattr(collect, "bars_page", lambda *args: [])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: {"trading_date": "2026-11-06", "rows": []})
    from tradingagents.dataflows.errors import VendorNotConfiguredError
    flow = order_flow.build("FPT.VN", "2026-11-06", config=config,
                            now=datetime.fromisoformat("2026-11-06T10:30:00+07:00"),
                            get=lambda *args: (_ for _ in ()).throw(VendorNotConfiguredError("not signed in")))
    rendered = order_flow.render(flow)

    assert "DATA_UNAVAILABLE" in rendered
    assert "tradingagents login tcbs" in rendered


def test_sign_in_failure_keeps_stored_figures_and_marks_missing_parts(monkeypatch, tmp_path):
    data = order_flow._Data(
        sessions=["2026-11-06"],
        windows=[{"symbol": "FPT", "day": "2026-11-06", "investor_group": "all", "time": "10:00:00",
                  "buy_volume": 120, "sell_volume": 80, "source": "bsa-ext"}],
    )
    monkeypatch.setattr(order_flow, "_stored", lambda *args: data)
    config = {"market_db_path": str(tmp_path / "unused.db"), "results_dir": str(tmp_path)}
    from tradingagents import collect
    monkeypatch.setattr(collect, "bars_page", lambda *args: [])
    from tradingagents.dataflows.vendors import tcbs_market
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: (_ for _ in ()).throw(
        VendorNotConfiguredError("not signed in")))

    flow = order_flow.build("FPT.VN", "2026-11-06", config=config,
                            now=datetime.fromisoformat("2026-11-06T10:30:00+07:00"),
                            get=lambda *args: (_ for _ in ()).throw(VendorNotConfiguredError("not signed in")))
    rendered = order_flow.render(flow)

    assert "120" in rendered
    assert "DATA_UNAVAILABLE" in rendered
    assert "tradingagents login tcbs" in rendered


@pytest.mark.parametrize("ticks_stored", [True, False])
def test_sign_in_failure_on_first_missing_floor_keeps_hint_and_stops_requests(monkeypatch, tmp_path, ticks_stored):
    from tradingagents import collect

    day = "2026-11-06"
    config = {"market_db_path": str(tmp_path / "market.db"), "results_dir": str(tmp_path)}
    conn = collect.connect(config)
    conn.execute("INSERT INTO bars_1m VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 ("FPT", f"{day} 14:59", day, 100, 100, 100, 100, 200))
    conn.execute("INSERT INTO flow_15m VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 ("FPT", day, "all", "14:45:00", 120, 80, 120, 80, .6, .4, 1.5))
    conn.execute("INSERT INTO day_summary VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 ("FPT", day, 100, 100, 100, 100, 100, 100, 200, 20000, 10, 5, 500,
                  99, 10, 98, 10, 97, 10, 101, 10, 102, 10, 103, 10))
    ratio_days = []
    cursor = datetime.fromisoformat(day) - timedelta(days=1)
    while len(ratio_days) < 20:
        if cursor.weekday() < 5:
            ratio_days.append(cursor.date().isoformat())
        cursor -= timedelta(days=1)
    conn.executemany("INSERT INTO flow_ratio_1d VALUES (?, ?, 'all', .5, .5, 1, 'bsa-month')",
                     [("FPT", ratio_day) for ratio_day in ratio_days])
    stored_runs = [("FPT", day, kind, "ok", 1, 0, "", "") for kind in
                   ("flow_15m", "day_summary", "flow_ratio_1d")]
    if ticks_stored:
        conn.execute("INSERT INTO ticks VALUES (?, ?, 1, '14:59:00', 100, 200, 'B', 120, 80)",
                     ("FPT", day))
        stored_runs.append(("FPT", day, "ticks", "ok", 1, 0, "", ""))
    conn.executemany("INSERT INTO collect_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?)", stored_runs)
    conn.commit()
    conn.close()

    requests = []

    def signed_out(path, params):
        requests.append((path, params))
        raise VendorNotConfiguredError("not signed in")

    flow = order_flow.build("FPT.VN", day, config=config,
                            now=datetime.fromisoformat(f"{day}T16:00:00+07:00"), get=signed_out)
    rendered = order_flow.render(flow)

    assert "120" in rendered
    put_through_line = next(line for line in rendered.splitlines() if line.startswith("Put-through:"))
    assert "DATA_UNAVAILABLE" in put_through_line
    assert "tradingagents login tcbs" in put_through_line
    assert len(requests) == 1


def test_unexpected_put_through_error_uses_safe_reason_and_does_not_leak_vendor_text(monkeypatch, tmp_path):
    from tradingagents import collect

    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    data = order_flow._Data(sessions=["2026-11-06"])
    monkeypatch.setattr(collect, "fetch_flow", lambda *args: collect.Item(
        "FPT", args[2], "flow_15m", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_month", lambda *args: collect.Item(
        "FPT", args[1], "flow_ratio_1d", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_deals", lambda *args: (_ for _ in ()).throw(
        RuntimeError("secret-token-vendor-payload")))
    monkeypatch.setattr(collect, "fetch_ticks", lambda *args: collect.Item(
        "FPT", args[2], "ticks", "empty", "", [], 1))

    order_flow._fetch_missing(data, "FPT", "2026-11-06", order_flow._Client(get=lambda *args: {}), config,
                              datetime.fromisoformat("2026-11-06T16:00:00+07:00"))

    assert data.missing["put_through"] == "TCBS returned an unexpected answer"
    assert "secret-token-vendor-payload" not in str(data.missing)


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
    assert all(later - earlier >= 0.125 for earlier, later in zip(sorted(sent), sorted(sent)[1:], strict=False))


def test_live_intraday_day_comes_from_dated_bars_and_board(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-04"]))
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
    assert flow["order_book"]["bids"] == [
        {"price": 99, "volume": 4}, {"price": 99, "volume": 4}, {"price": 99, "volume": 4}
    ]
    assert flow["order_book"]["asks"] == [
        {"price": 101, "volume": 2}, {"price": 101, "volume": 2}, {"price": 101, "volume": 2}
    ]
    assert flow["order_book"]["imbalance"] == pytest.approx(1 / 3)


def test_malformed_live_bars_still_fall_back_to_board(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data())
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    calls = []
    monkeypatch.setattr(collect, "bars_page", lambda *args: None)
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: (
        calls.append(kwargs["tickers"]) or {"trading_date": "2026-11-06", "rows": [{
            "symbol": "FPT", "price": 100, "average": 99, "volume": 100,
            "foreign_buy": 4, "foreign_sell": 1, "foreign_room": 50,
            "bids": [], "asks": [],
        }]}
    ))

    flow = order_flow.build("FPT.VN", "2026-11-06", config=config,
                            now=datetime.fromisoformat("2026-11-06T10:30:00+07:00"),
                            get=lambda *args: {}, fetch=True)

    assert calls == [["FPT"]]
    assert flow["session_day"] == "2026-11-06"
    assert flow["foreign"]["net_volume"] == 3
    assert flow["average_price"]["price"] == 99


def test_malformed_bar_date_still_falls_back_to_board(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data())
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    calls = []
    monkeypatch.setattr(collect, "bars_page", lambda *args: [("FPT", "bad", [], 1, 1, 1, 1, 100)])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: (
        calls.append(kwargs["tickers"]) or {"trading_date": "2026-11-06", "rows": [{
            "symbol": "FPT", "price": 100, "average": 99, "volume": 100,
            "foreign_buy": 4, "foreign_sell": 1, "foreign_room": 50,
            "bids": [], "asks": [],
        }]}
    ))

    flow = order_flow.build("FPT.VN", "2026-11-06", config=config,
                            now=datetime.fromisoformat("2026-11-06T10:30:00+07:00"),
                            get=lambda *args: {}, fetch=True)

    assert calls == [["FPT"]]
    assert flow["session_day"] == "2026-11-06"
    assert flow["foreign"]["net_volume"] == 3


def test_live_render_does_not_claim_session_data_was_stored():
    rendered = order_flow.render({"symbol": "FPT", "as_of": "2026-11-07", "session_day": "2026-11-06",
                                  "taken_at": "2026-11-07T10:30:00+07:00", "provisional": False,
                                  "session_status": "no_session"})
    assert "had no session" in rendered
    assert "no stored session data" not in rendered


def test_live_intraday_uses_board_day_when_bars_only_cover_prior_sessions(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-05"]))
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    monkeypatch.setattr(collect, "bars_page", lambda *args: [
        ("FPT", "2026-11-05 14:59", "2026-11-05", 1, 1, 1, 1, 100),
    ])
    board_calls = []
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: (
        board_calls.append(kwargs["tickers"]) or {"trading_date": "2026-11-06", "rows": [{
            "symbol": "FPT", "foreign_buy": 5, "foreign_sell": 2, "foreign_room": 40,
            "bids": [{"price": 99, "volume": 4}], "asks": [{"price": 101, "volume": 2}],
        }]}
    ))
    flow = order_flow.build("FPT.VN", "2026-11-06", config=config,
                            now=datetime.fromisoformat("2026-11-06T10:30:00+07:00"),
                            get=lambda *args: {}, fetch=True)

    assert flow["session_day"] == "2026-11-06"
    assert flow["provisional"] is True
    assert flow["foreign"]["day"] == "2026-11-06"
    assert board_calls == [["FPT"]]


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

    stream_calls = []
    monkeypatch.setattr(market_stream, "latest", lambda *args, **kwargs: (stream_calls.append(kwargs) or {}))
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
    assert stream_calls[0]["max_age"] == 60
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
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    conn = collect.connect(config)
    rows = [("FPT", expected, kind, "ok") for kind in ("ticks", "flow_15m", "day_summary", "flow_ratio_1d")]
    rows.extend((floor, expected, "put_through", "empty") for floor in tcbs_market.FLOORS)
    conn.executemany("INSERT INTO collect_runs (symbol, day, kind, status, rows, requests, detail, at) "
                     "VALUES (?, ?, ?, ?, 0, 0, '', '')", rows)
    conn.commit()
    conn.close()
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=[expected]))

    flow = order_flow.build("FPT.VN", day, config=config,
                            now=datetime.fromisoformat(clock), get=lambda *args: pytest.fail("must not fetch"))
    text = order_flow.render(flow)

    assert flow["session_day"] == expected
    assert flow["provisional"] is False
    assert (f"{day} had not yet had a session" if day == "2026-11-06"
            else f"{day} had no session") in text
    assert f"{day};" not in text
    for part in ("active", "intraday", "groups", "foreign", "large_trades", "price_levels",
                 "average_price", "order_book", "put_through"):
        assert day not in repr(flow[part])


def test_live_flow_uses_only_this_listings_stored_bar_volume(monkeypatch, tmp_path):
    from tradingagents import collect

    config = {"market_db_path": str(tmp_path / "market.db"), "results_dir": str(tmp_path)}
    conn = collect.connect(config)
    conn.execute("INSERT INTO bars_1m (symbol, ts, day, open, high, low, close, volume) "
                 "VALUES ('VCB', '2026-11-06 10:00', '2026-11-06', 1, 1, 1, 1, 99)")
    conn.commit()
    conn.close()
    data = order_flow._Data(sessions=["2026-11-06"])
    calls = []

    monkeypatch.setattr(collect, "fetch_flow", lambda client, symbol, day, volume: (
        calls.append((symbol, volume)) or collect.Item(symbol, day, "flow_15m", "empty", "", [], 1)))
    monkeypatch.setattr(collect, "fetch_month", lambda *args: collect.Item("FPT", args[2], "flow_ratio_1d", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_deals", lambda *args: collect.Item(args[1], args[2], "put_through", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_ticks", lambda *args: collect.Item("FPT", args[2], "ticks", "empty", "", [], 1))

    order_flow._fetch_missing(data, "FPT", "2026-11-06", order_flow._Client(get=lambda *args: {}), config,
                              datetime.fromisoformat("2026-11-06T10:30:00+07:00"))

    assert calls == [("FPT", 0)]


def test_live_session_fetches_bars_when_this_listing_has_none(monkeypatch, tmp_path):
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    config = {"market_db_path": str(tmp_path / "market.db"), "results_dir": str(tmp_path)}
    conn = collect.connect(config)
    conn.execute("INSERT INTO bars_1m (symbol, ts, day, open, high, low, close, volume) "
                 "VALUES ('VCB', '2026-11-06 10:00', '2026-11-06', 1, 1, 1, 1, 99)")
    conn.commit()
    conn.close()
    data = order_flow._Data(sessions=["2026-11-06"])
    bars_calls = []
    flow_volumes = []

    monkeypatch.setattr(collect, "bars_page", lambda *args: (
        bars_calls.append(args[1]) or [("FPT", "2026-11-06 10:00", "2026-11-06", 1, 1, 1, 1, 250)]))
    monkeypatch.setattr(collect, "fetch_flow", lambda client, symbol, day, volume: (
        flow_volumes.append(volume) or collect.Item(symbol, day, "flow_15m", "empty", "", [], 1)))
    monkeypatch.setattr(collect, "fetch_month", lambda *args: collect.Item("FPT", args[2], "flow_ratio_1d", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_deals", lambda *args: collect.Item(args[1], args[2], "put_through", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_ticks", lambda *args: collect.Item("FPT", args[2], "ticks", "empty", "", [], 1))
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: {
        "trading_date": "2026-11-06", "rows": [{"symbol": "FPT", "foreign_buy": 0, "foreign_sell": 0}],
    })

    order_flow._populate_rest(data, "FPT", order_flow._Client(get=lambda *args: {}), config,
                              datetime.fromisoformat("2026-11-06T10:30:00+07:00"), "2026-11-06")

    assert bars_calls == ["FPT"]
    assert flow_volumes == [250]


def test_rest_month_days_become_known_sessions(monkeypatch, tmp_path):
    from tradingagents import collect

    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    data = order_flow._Data(sessions=["2026-11-06"])
    month_days = ["2026-11-05", "2026-11-04", "2026-11-03"]
    monkeypatch.setattr(collect, "fetch_flow", lambda *args: collect.Item("FPT", args[2], "flow_15m", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_month", lambda *args: collect.Item("FPT", args[2], "flow_ratio_1d", "ok", "", [
        ("FPT", day, "all", 0.5, 0.5, 1.0, "bsa-month") for day in month_days], 1))
    monkeypatch.setattr(collect, "fetch_deals", lambda *args: collect.Item(args[1], args[2], "put_through", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_ticks", lambda *args: collect.Item("FPT", args[2], "ticks", "empty", "", [], 1))

    order_flow._fetch_missing(data, "FPT", "2026-11-06", order_flow._Client(get=lambda *args: {}), config,
                              datetime.fromisoformat("2026-11-06T16:00:00+07:00"))

    assert set(month_days).issubset(data.sessions)


def test_preopen_bare_code_probe_does_not_accept_board_date_today(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-05"]))
    from tradingagents.dataflows.vendors import tcbs_market
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: {
        "trading_date": "2026-11-06", "rows": [{"symbol": "FPT", "foreign_buy": 9,
            "foreign_sell": 2, "foreign_room": 30, "average": 99, "bids": [], "asks": []}],
    })
    flow = order_flow.build("FPT", "2026-11-06", config=config,
                            now=datetime.fromisoformat("2026-11-06T08:30:00+07:00"), get=lambda *args: {})
    assert flow["session_day"] == "2026-11-05"
    assert flow["foreign"].get("day") != "2026-11-06"


def test_preopen_dated_bars_do_not_make_today_the_session(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-04"]))
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market
    monkeypatch.setattr(collect, "bars_page", lambda *args: [
        ("FPT", "2026-11-06 08:30", "2026-11-06", 1, 1, 1, 1, 100),
    ])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: {
        "trading_date": "2026-11-06", "rows": [{"symbol": "FPT", "foreign_buy": 9,
            "foreign_sell": 2, "foreign_room": 30, "average": 99, "bids": [], "asks": []}],
    })

    flow = order_flow.build("FPT.VN", "2026-11-06", config=config,
                            now=datetime.fromisoformat("2026-11-06T08:30:00+07:00"), get=lambda *args: {})

    assert flow["session_day"] == "2026-11-04"
    assert flow["provisional"] is False
    assert flow["foreign"].get("day") != "2026-11-06"


def test_fresh_stream_is_used_without_fetch_or_stored_session(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data())
    from tradingagents import market_stream
    row = {"day": "2026-11-06", "price": 100, "average": 99, "volume_total": 100,
           "foreign_buy": 8, "foreign_sell": 3, "foreign_room": 40,
           "bid1_price": 99, "bid1_volume": 4, "ask1_price": 101, "ask1_volume": 2}
    monkeypatch.setattr(market_stream, "latest", lambda *args, **kwargs: {"FPT": row})
    flow = order_flow.build("FPT.VN", "2026-11-06", config=config,
                            now=datetime.fromisoformat("2026-11-06T10:30:00+07:00"), fetch=False)
    assert flow["session_day"] == "2026-11-06"
    assert flow["foreign"]["source"] == "stream_latest"


def test_fresh_stream_proves_session_when_tcbs_is_signed_out(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-05"]))
    from tradingagents import market_stream
    from tradingagents.dataflows.errors import VendorNotConfiguredError
    row = {"day": "2026-11-06", "price": 100, "average": 99, "volume_total": 100,
           "foreign_buy": 8, "foreign_sell": 3, "foreign_room": 40,
           "bid1_price": 99, "bid1_volume": 4, "ask1_price": 101, "ask1_volume": 2}
    monkeypatch.setattr(market_stream, "latest", lambda *args, **kwargs: {"FPT": row})
    from tradingagents import collect
    monkeypatch.setattr(collect, "bars_page", lambda *args: [
        ("FPT", "2026-11-06 10:00", "2026-11-06", 1, 1, 1, 1, 100),
    ])
    flow = order_flow.build("FPT.VN", "2026-11-06", config=config,
                            now=datetime.fromisoformat("2026-11-06T10:30:00+07:00"),
                            get=lambda *args: (_ for _ in ()).throw(VendorNotConfiguredError("signed out")))
    assert flow["session_day"] == "2026-11-06"
    assert flow["foreign"]["source"] == "stream_latest"


def test_served_bars_keep_session_day_when_board_request_fails(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-05"]))
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market
    monkeypatch.setattr(collect, "bars_page", lambda *args: [
        ("FPT", "2026-11-06 10:00", "2026-11-06", 1, 1, 1, 1, 100)])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: (_ for _ in ()).throw(
        VendorUnavailableError("offline")))
    flow = order_flow.build("FPT.VN", "2026-11-06", config=config,
                            now=datetime.fromisoformat("2026-11-06T10:30:00+07:00"),
                            get=lambda *args: {})
    assert flow["session_day"] == "2026-11-06"


def test_weekend_with_old_store_fetches_minutes_to_find_latest_weekday(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-02"]))
    from tradingagents import collect

    calls = []
    monkeypatch.setattr(collect, "bars_page", lambda *args: (
        calls.append("bars") or [("FPT", "2026-11-06 14:59", "2026-11-06", 1, 1, 1, 1, 100)]
    ))
    from tradingagents.dataflows.vendors import tcbs_market
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: {
        "trading_date": "2026-11-06", "rows": [{"symbol": "FPT", "foreign_buy": 1,
            "foreign_sell": 1, "foreign_room": 1, "average": 100, "bids": [], "asks": []}],
    })
    flow = order_flow.build("FPT.VN", "2026-11-07", config=config,
                            now=datetime.fromisoformat("2026-11-07T10:30:00+07:00"),
                            get=lambda *args: {}, fetch=True)
    assert calls == ["bars"]
    assert flow["session_day"] == "2026-11-06"


@pytest.mark.parametrize(("symbol", "clock", "board_day", "expected", "status"), [
    ("XYZ.VN", "2026-11-07T10:30:00+07:00", "2026-11-06", "2026-11-06", "no_session"),
    ("XYZ.UPCOM", "2026-11-09T08:30:00+07:00", "2026-11-06", "2026-11-06", "not_yet"),
    ("XYZ.VN", "2026-11-07T10:30:00+07:00", "2026-11-03", "2026-11-04", "no_session"),
    ("XYZ.UPCOM", "2026-11-09T08:30:00+07:00", "2026-11-09", "2026-11-04", "not_yet"),
])
def test_off_hours_latest_proven_session_includes_a_later_board(
        monkeypatch, tmp_path, symbol, clock, board_day, expected, status):
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-02"]))
    monkeypatch.setattr(collect, "bars_page", lambda *args: [
        ("XYZ", "2026-11-04 14:59", "2026-11-04", 1, 1, 1, 1, 100),
    ])
    calls = []
    row = {"symbol": "XYZ", "reference": 100, "open": None, "high": None, "low": None, "price": 100, "average": None,
               "volume": 0, "value": 0, "foreign_buy": 0, "foreign_sell": 0, "foreign_room": 50,
               "bids": [{"price": None, "volume": None}] * 3, "asks": [{"price": None, "volume": None}] * 3}

    def board(**kwargs):
        calls.append(kwargs["tickers"])
        return {"trading_date": board_day, "rows": [row]}

    monkeypatch.setattr(tcbs_market, "board", board)
    flow = order_flow.build(symbol, clock[:10], config=config,
                            now=datetime.fromisoformat(clock), get=lambda *args: {}, fetch=True)

    assert calls == [["XYZ"]]
    assert flow["session_day"] == expected
    assert flow["provisional"] is False
    assert flow["session_status"] == status
    text = order_flow.render(flow)
    assert f"figures below use {expected}" in text
    if expected == board_day:
        assert flow["foreign"]["day"] == board_day
        assert flow["foreign"]["buy_volume"] == 0
        assert flow["foreign"]["room"] == {"day": board_day, "source": "board", "volume": 50}
    else:
        assert "missing" in flow["foreign"]
        assert "board dated" in flow["foreign"].get("day_missing", "")


def test_newer_stored_session_wins_over_older_bar_date(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-06"]))
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    monkeypatch.setattr(collect, "bars_page", lambda *args: [
        ("FPT", "2026-11-05 14:59", "2026-11-05", 1, 1, 1, 1, 100),
    ])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: {
        "trading_date": "2026-11-05", "rows": [{"symbol": "FPT", "foreign_buy": 5,
            "foreign_sell": 2, "foreign_room": 40, "average": 99, "bids": [], "asks": []}],
    })
    flow = order_flow.build("FPT.VN", "2026-11-06", config=config,
                            now=datetime.fromisoformat("2026-11-06T10:30:00+07:00"),
                            get=lambda *args: {}, fetch=True)
    assert flow["session_day"] == "2026-11-06"


def test_put_through_status_from_prior_day_does_not_prove_zero_today():
    from tradingagents.dataflows.vendors.tcbs_market import FLOORS

    statuses = dict.fromkeys(FLOORS, "ok")
    data = order_flow._Data(sessions=["2026-11-06"], floor_statuses=statuses, floor_status_day="2026-11-05")
    part = order_flow._put_through(data, "2026-11-06")
    assert "missing" in part
    assert "floor responses" in part["missing"]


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
    assert "2026-11-06" in text and "had no session" in text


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


@pytest.mark.parametrize("unreadable", [False, True])
def test_live_fetches_rest_parts_without_readable_store(monkeypatch, tmp_path, unreadable):
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    path = tmp_path / "market.db"
    original = b"not a sqlite database"
    if unreadable:
        path.write_bytes(original)
    day = "2026-11-06"
    config = {"market_db_path": str(path), "results_dir": str(tmp_path)}
    now = datetime.fromisoformat(f"{day}T10:30:00+07:00")
    calls = []
    sqlite_connect = order_flow.sqlite3.connect

    def connect(*args, **kwargs):
        calls.append("sqlite")
        return sqlite_connect(*args, **kwargs)

    monkeypatch.setattr(order_flow.sqlite3, "connect", connect)
    monkeypatch.setattr(collect, "bars_page", lambda *args: [
        ("FPT", f"{day} 10:25", day, 1, 1, 1, 1, 250),
    ])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: {
        "trading_date": day, "rows": [{"symbol": "FPT", "foreign_buy": 9,
                                        "foreign_sell": 2, "bids": [], "asks": []}],
    })

    def flow(client, symbol, session, volume):
        calls.append(("flow", volume))
        return collect.Item(symbol, session, "flow_15m", "ok", "", [
            (symbol, session, "all", "10:15:00", 150, 100, 150, 100, .6, .4, 1.5),
        ], 1)

    def month(client, symbol, session, now):
        calls.append("month")
        return collect.Item(symbol, session, "flow_ratio_1d", "ok", "", [
            (symbol, session, "all", .6, .4, 1.5, "bsa-ext"),
        ], 1)

    def deals(client, floor, session, now, before):
        calls.append(("deals", floor, before))
        return collect.Item(floor, session, "put_through", "empty", "", [], 1)

    def ticks(client, symbol, session, volume):
        calls.append(("ticks", volume))
        return collect.Item(symbol, session, "ticks", "ok", "", [
            (symbol, session, 1, "10:20:00", 100, 250, "buy", 150, 100),
        ], 1)

    monkeypatch.setattr(collect, "fetch_flow", flow)
    monkeypatch.setattr(collect, "fetch_month", month)
    monkeypatch.setattr(order_flow, "_fetch_live_deals", deals)
    monkeypatch.setattr(collect, "fetch_ticks", ticks)

    result = order_flow.build("FPT.VN", day, config=config, now=now, get=lambda *args: {})

    expected = [("flow", 250), "month", *(("deals", floor, []) for floor in tcbs_market.FLOORS), ("ticks", 250)]
    if unreadable:
        expected.insert(0, "sqlite")
    assert calls == expected
    assert result["session_day"] == day
    assert result["foreign"]["buy_volume"] == 9
    assert result["price_levels"]["levels"][0]["volume"] == 250
    assert result["put_through"]["count"] == 0
    if unreadable:
        assert path.read_bytes() == original
    else:
        assert not path.exists()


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
    assert not (tmp_path / "absent.db").exists()


def test_unknown_bare_share_with_other_listing_session_still_probes_board(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-06"]))
    from tradingagents.dataflows.vendors import tcbs_market

    calls = []
    def missing_board(**kwargs):
        calls.append("board")
        raise NoMarketDataError("IBM", "IBM", "not listed")
    monkeypatch.setattr(tcbs_market, "board", missing_board)
    with pytest.raises(NoMarketDataError):
        order_flow.build("IBM", "2026-11-06", config=config,
                         now=datetime.fromisoformat("2026-11-06T15:00:00+07:00"),
                         get=lambda *args: {}, fetch=True)
    assert calls == ["board"]


def test_unknown_bare_share_on_weekend_is_checked_within_two_requests(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-06"]))
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    requests = []
    monkeypatch.setattr(collect, "bars_page", lambda *args: (requests.append("bars") or []))
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: (
        requests.append("board"), (_ for _ in ()).throw(NoMarketDataError("IBM", "IBM", "not listed"))
    )[1])
    with pytest.raises(NoMarketDataError):
        order_flow.build("IBM", "2026-11-07", config=config,
                         now=datetime.fromisoformat("2026-11-07T10:30:00+07:00"),
                         get=lambda *args: {}, fetch=True)
    assert requests == ["bars", "board"]


def test_get_order_flow_safely_wraps_unexpected_computation_error(monkeypatch):
    monkeypatch.setattr(order_flow, "_build", lambda *args, **kwargs: (_ for _ in ()).throw(
        ValueError("token=secret account=123456")))
    with pytest.raises(VendorUnavailableError, match="TCBS order-flow data is unavailable") as error:
        order_flow.get_order_flow("FPT.VN", "2026-11-06")
    assert "secret" not in str(error.value)
    assert "123456" not in str(error.value)


def test_get_order_flow_safely_wraps_sqlite_read_error(monkeypatch):
    import sqlite3

    monkeypatch.setattr(order_flow, "_build", lambda *args, **kwargs: (_ for _ in ()).throw(
        sqlite3.OperationalError("database locked; token=secret account=123456")))
    with pytest.raises(VendorUnavailableError, match="TCBS order-flow data is unavailable") as error:
        order_flow.get_order_flow("FPT.VN", "2026-11-06")
    assert "secret" not in str(error.value)
    assert "123456" not in str(error.value)


def test_client_turns_collect_refused_into_safe_vendor_error(monkeypatch):
    from tradingagents import collect

    calls = []
    client = order_flow._Client(get=lambda *args: (
        calls.append(args), (_ for _ in ()).throw(collect.Refused("token=secret account=123456"))
    )[1], sleep=lambda _: None, clock=lambda: 0)
    with pytest.raises(VendorUnavailableError) as error:
        client.call("/board", {})
    assert len(calls) == 1
    assert "secret" not in str(error.value)
    assert "123456" not in str(error.value)

