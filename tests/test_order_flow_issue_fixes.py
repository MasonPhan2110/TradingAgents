from datetime import datetime

from tradingagents.dataflows import order_flow


def test_month_failure_is_reported_on_missing_multi_session_ratios(monkeypatch, tmp_path):
    from tradingagents import collect

    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-06"]))
    monkeypatch.setattr(collect, "bars_page", lambda *args: [
        ("FPT", "2026-11-06 10:00", "2026-11-06", 1, 1, 1, 1, 100),
    ])
    monkeypatch.setattr(collect, "fetch_flow", lambda *args: collect.Item(
        "FPT", "2026-11-06", "flow_15m", "ok", "", [
            ("FPT", "2026-11-06", "all", "10:00", 100, 50, 100, 50, .667, .333, 2),
        ], 1))

    def fail_month(*args):
        raise RuntimeError("month unavailable")

    monkeypatch.setattr(collect, "fetch_month", fail_month)
    monkeypatch.setattr(collect, "fetch_deals", lambda *args: collect.Item(
        args[1], args[2], "put_through", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_ticks", lambda *args: collect.Item(
        args[1], args[2], "ticks", "empty", "", [], 1))
    config = {"market_db_path": str(tmp_path / "missing.db"), "results_dir": str(tmp_path)}

    flow = order_flow.build("FPT.VN", "2026-11-06", config=config,
                            now=datetime.fromisoformat("2026-11-06T10:30:00+07:00"), get=lambda *args: {})
    text = order_flow.render(flow)

    assert "DATA_UNAVAILABLE: TCBS returned an unexpected answer" in text
    assert "No buy ratios in the closed sessions" not in text


def test_rejected_board_date_keeps_missing_reason(monkeypatch, tmp_path):
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=["2026-11-05"]))
    monkeypatch.setattr(collect, "bars_page", lambda *args: [])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: {
        "trading_date": "2026-11-07", "rows": [{"symbol": "FPT", "foreign_buy": 777,
            "foreign_sell": 0, "foreign_room": 50, "average": 100, "bids": [], "asks": []}],
    })
    config = {"market_db_path": str(tmp_path / "missing.db"), "results_dir": str(tmp_path)}

    flow = order_flow.build("FPT.VN", "2026-11-07", config=config,
                            now=datetime.fromisoformat("2026-11-07T10:30:00+07:00"), get=lambda *args: {})

    assert "missing" in flow["foreign"]
    assert "board dated 2026-11-07" in flow["foreign"]["missing"]


def test_ticks_skipped_without_bars_has_an_explicit_reason(monkeypatch, tmp_path):
    from tradingagents import collect

    monkeypatch.setattr(collect, "fetch_flow", lambda *args: collect.Item(
        "FPT", "2026-11-06", "flow_15m", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_month", lambda *args: collect.Item(
        "FPT", "2026-11-06", "flow_ratio_1d", "empty", "", [], 1))
    monkeypatch.setattr(collect, "fetch_deals", lambda *args: collect.Item(
        args[1], args[2], "put_through", "empty", "", [], 1))
    tick_calls = []
    monkeypatch.setattr(collect, "fetch_ticks", lambda *args: tick_calls.append(args))
    data = order_flow._Data(sessions=["2026-11-06"])
    config = {"market_db_path": str(tmp_path / "missing.db"), "results_dir": str(tmp_path)}

    order_flow._fetch_missing(data, "FPT", "2026-11-06", order_flow._Client(get=lambda *args: {}), config,
                              datetime.fromisoformat("2026-11-06T16:30:00+07:00"))

    assert not tick_calls
    assert "minute bars" in data.missing["ticks"]
