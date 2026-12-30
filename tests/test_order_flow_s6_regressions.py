from datetime import datetime

from tradingagents import collect, rank
from tradingagents.dataflows import order_flow
from tradingagents.dataflows.vendors import tcbs_market


def test_live_empty_floor_without_previous_rows_is_empty(monkeypatch):
    monkeypatch.setattr(tcbs_market, "put_through", lambda floor, get: {"matches": []})

    item = order_flow._fetch_live_deals(
        order_flow._Client(get=lambda *args: {}), "HOSE", "2026-11-06",
        datetime.fromisoformat("2026-11-06T10:30:00+07:00"), [],
    )

    assert item.status == "empty"


def test_live_empty_floor_converts_no_market_data_to_empty(monkeypatch):
    from tradingagents.dataflows.errors import NoMarketDataError

    monkeypatch.setattr(tcbs_market, "put_through", lambda *args, **kwargs: (_ for _ in ()).throw(
        NoMarketDataError("empty floor")))

    item = order_flow._fetch_live_deals(
        order_flow._Client(get=lambda *args: {}), "HOSE", "2026-11-06",
        datetime.fromisoformat("2026-11-06T10:30:00+07:00"), [],
    )

    assert item.status == "empty"


def test_non_session_day_uses_dated_deals_not_live_floor_data(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "missing.db"), "results_dir": str(tmp_path)}
    live_calls = []
    saved_calls = []
    monkeypatch.setattr(order_flow, "_fetch_live_deals", lambda *args: (
        live_calls.append(args) or collect.Item(args[1], args[2], "put_through", "ok", "", [], 1)))
    monkeypatch.setattr(collect, "fetch_flow", lambda *args: collect.Item(
        args[1], args[2], "flow_15m", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_month", lambda *args: collect.Item(
        args[1], args[2], "flow_ratio_1d", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_deals", lambda *args: (
        saved_calls.append(args[1]) or collect.Item(args[1], args[2], "put_through", "undated", "no date", [], 1)))
    monkeypatch.setattr(collect, "fetch_ticks", lambda *args: collect.Item(
        args[1], args[2], "ticks", "empty", "", [], 1))

    order_flow._fetch_missing(
        order_flow._Data(), "FPT", "2026-11-06", order_flow._Client(get=lambda *args: {}), config,
        datetime.fromisoformat("2026-11-07T14:50:00+07:00"),
    )

    assert live_calls == []
    assert saved_calls == list(tcbs_market.FLOORS)


def test_completed_collect_day_rechecks_missing_month_ratios(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "market.db"), "results_dir": str(tmp_path)}
    conn = collect.connect(config)
    rows = [("FPT", "2026-11-06", kind, "ok") for kind in ("ticks", "flow_15m", "day_summary")]
    rows.extend((floor, "2026-11-06", "put_through", "empty") for floor in tcbs_market.FLOORS)
    conn.executemany("INSERT INTO collect_runs (symbol, day, kind, status, rows, requests, detail, at) "
                     "VALUES (?, ?, ?, ?, 0, 0, '', '')", rows)
    conn.commit()
    conn.close()
    requested = []
    monkeypatch.setattr(collect, "bars_page", lambda *args: [])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: None)
    monkeypatch.setattr(collect, "fetch_month", lambda *args: (
        requested.append(args[2]) or collect.Item(args[1], args[2], "flow_ratio_1d", "empty", "", [], 4)))

    order_flow._populate_rest(
        order_flow._Data(sessions=["2026-11-06"]), "FPT",
        order_flow._Client(get=lambda *args: {}), config,
        datetime.fromisoformat("2026-11-06T16:00:00+07:00"), "2026-11-06",
    )

    assert requested == ["2026-11-06"]


def test_populate_rest_sums_prior_pages_when_full_page_still_on_session_day(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "absent.db"), "results_dir": str(tmp_path)}
    today = "2026-11-06"
    newest = [("FPT", f"{today} 14:{i % 60:02d}", today, 1, 1, 1, 1, 2) for i in range(250)]
    older = [("FPT", f"{today} 09:{i % 60:02d}", today, 1, 1, 1, 1, 3) for i in range(20)]
    pages = [newest, older]
    bar_calls = []
    flow_volumes = []
    monkeypatch.setattr(collect, "bars_page", lambda client, symbol, to: (
        bar_calls.append(to) or pages.pop(0)))
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: None)
    monkeypatch.setattr(collect, "fetch_flow", lambda client, symbol, day, volume: (
        flow_volumes.append(volume) or collect.Item(symbol, day, "flow_15m", "empty", "", [], 1)))
    monkeypatch.setattr(collect, "fetch_month", lambda *args: collect.Item(
        args[1], args[2], "flow_ratio_1d", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_deals", lambda *args: collect.Item(
        args[1], args[2], "put_through", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_ticks", lambda *args: collect.Item(
        args[1], args[2], "ticks", "empty", "", [], 1))

    order_flow._populate_rest(
        order_flow._Data(), "FPT", order_flow._Client(get=lambda *args: {}), config,
        datetime.fromisoformat("2026-11-06T16:00:00+07:00"), today,
    )

    assert len(bar_calls) == 2
    assert flow_volumes == [250 * 2 + 20 * 3]


def test_past_run_with_absent_store_explains_nothing_was_stored(monkeypatch, tmp_path):
    monkeypatch.setattr(order_flow, "get_config", lambda: {
        "market_db_path": str(tmp_path / "does-not-exist.db"), "results_dir": str(tmp_path)})
    monkeypatch.setattr(rank, "hanoi_now", lambda: datetime.fromisoformat(
        "2026-11-06T10:00:00+07:00"))

    try:
        order_flow.get_order_flow("FPT.VN", "2026-11-04")
    except Exception as exc:
        rendered = str(exc)
    else:
        rendered = ""

    assert "No order flow figures were stored for this listing on or before the requested day" in rendered
    assert "TCBS serves only the current day" in rendered
    assert "Could not read market.db" not in rendered
    assert not (tmp_path / "does-not-exist.db").exists()

