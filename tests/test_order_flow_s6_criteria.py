"""Acceptance checks for the REST gap-filling of order flow (AC-14, 20, 21, 32, 33)."""

from datetime import date, datetime, timedelta

import pytest

from tradingagents import collect, market_stream, rank
from tradingagents.dataflows import order_flow
from tradingagents.dataflows.errors import VendorError, VendorNotConfiguredError
from tradingagents.dataflows.vendors import tcbs, tcbs_market

DAY = "2026-11-06"  # a Friday


@pytest.fixture(autouse=True)
def reset_request_pacer(monkeypatch):
    monkeypatch.setattr(order_flow, "_PACE_LAST", None)


def _config(tmp_path):
    return {"market_db_path": str(tmp_path / "market.db"), "results_dir": str(tmp_path)}


def _store_day(config, symbol="FPT", floors=("HOSE", "HNX", "UPCOM")):
    """What a ``collect`` pass leaves for one listing and day, with only ``floors`` answered."""
    conn = collect.connect(config)
    conn.execute("INSERT INTO bars_1m VALUES (?, ?, ?, 100, 100, 100, 100, 200)", (symbol, f"{DAY} 14:45", DAY))
    conn.execute("INSERT INTO flow_15m VALUES (?, ?, 'all', '14:45:00', 120, 80, 120, 80, .6, .4, 1.5)",
                 (symbol, DAY))
    conn.execute("INSERT INTO ticks VALUES (?, ?, 0, '14:45:00', 100, 200, 'BU', 120, 80)", (symbol, DAY))
    conn.execute(f"INSERT INTO day_summary VALUES ({', '.join('?' * 25)})",
                 (symbol, DAY, *([100] * 6), 200, 20000, 10, 5, 500, *([100, 10] * 6)))
    # A ratio for each of the 20 weekdays before the day, so the month is held too (AC-17).
    before = [date.fromisoformat(DAY) - timedelta(days=back) for back in range(1, 29)]
    conn.executemany("INSERT INTO flow_ratio_1d VALUES (?, ?, 'all', .5, .5, 1, 'bsa-month')",
                     [(symbol, day.isoformat()) for day in before if day.weekday() < 5])
    runs = [(symbol, kind) for kind in ("ticks", "flow_15m", "day_summary", "flow_ratio_1d")]
    runs.extend((floor, "put_through") for floor in floors)
    conn.executemany("INSERT INTO collect_runs VALUES (?, ?, ?, 'ok', 1, 0, '', '')",
                     [(name, DAY, kind) for name, kind in runs])
    conn.commit()
    conn.close()


@pytest.mark.parametrize("now", [
    f"{DAY}T16:00:00+07:00",        # Friday after the close
    "2026-11-07T12:00:00+07:00",    # Saturday
    "2026-11-09T08:30:00+07:00",    # Monday before the open
])
def test_partly_collected_day_asks_only_for_the_missing_floor(tmp_path, now):
    config = _config(tmp_path)
    _store_day(config, floors=("HOSE", "HNX"))
    paths = []

    order_flow.build("FPT.VN", now[:10], config=config, now=datetime.fromisoformat(now),
                     get=lambda path, params: paths.append(path) or {})

    assert paths == [tcbs_market.PUT_THROUGH_PATH]


@pytest.mark.parametrize("now", [f"{DAY}T16:00:00+07:00", "2026-11-09T16:00:00+07:00"])
def test_signed_out_with_only_another_listing_stored_is_unavailable(monkeypatch, tmp_path, now):
    """Live on the stored day, then a past run of a day before anything was stored for FPT."""
    config = _config(tmp_path)
    conn = collect.connect(config)
    conn.execute("INSERT INTO flow_15m VALUES ('ABC', ?, 'all', '14:45:00', 120, 80, 120, 80, .6, .4, 1.5)", (DAY,))
    conn.commit()
    conn.close()
    monkeypatch.setattr(order_flow, "get_config", lambda: config)
    monkeypatch.setattr(rank, "hanoi_now", lambda: datetime.fromisoformat(now))

    def signed_out(*args, **kwargs):
        raise VendorNotConfiguredError("not signed in")

    monkeypatch.setattr(tcbs, "_get", signed_out)

    with pytest.raises(VendorError):
        order_flow.get_order_flow("FPT.VN", DAY)


def test_live_list_identical_to_the_stored_floor_list_is_not_used(tmp_path):
    config = _config(tmp_path)
    conn = collect.connect(config)
    for seq, floor in enumerate(tcbs_market.FLOORS):
        conn.execute("INSERT INTO put_through VALUES (?, '2026-11-05', 0, 'FPT', 100, 10, 1000, '10:00:00', 1000)",
                     (floor,))
    conn.commit()
    conn.close()
    deal = {"ticker": "FPT"}
    served = {"symbol": "FPT", "price": 100, "volume": 10, "value": 1000, "time": "10:00:00",
              "accumulated_value": 1000}
    data = order_flow._Data(sessions=[DAY])

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tcbs_market, "put_through", lambda floor, get: {"matches": [served], **deal})
        for name, kind in (("fetch_flow", "flow_15m"), ("fetch_month", "flow_ratio_1d"), ("fetch_ticks", "ticks")):
            patch.setattr(collect, name, lambda *args, kind=kind: collect.Item("FPT", DAY, kind, "empty", "", [], 0))
        order_flow._fetch_missing(data, "FPT", DAY, order_flow._Client(get=lambda *args: {}), config,
                                  datetime.fromisoformat(f"{DAY}T10:30:00+07:00"))

    assert data.put_through == []
    assert set(data.floor_statuses.values()) == {"mismatch"}


def test_one_part_crashing_does_not_stop_the_parts_after_it(monkeypatch, tmp_path):
    config = _config(tmp_path)
    asked = []

    def broken_flow(*args):
        raise ValueError("unreadable answer")

    monkeypatch.setattr(collect, "bars_page", lambda *args: [("FPT", f"{DAY} 14:45", DAY, 100, 100, 100, 100, 200)])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: None)
    monkeypatch.setattr(collect, "fetch_flow", broken_flow)
    monkeypatch.setattr(collect, "fetch_month", lambda *args: (
        asked.append("month") or collect.Item("FPT", DAY, "flow_ratio_1d", "empty", "", [], 0)))
    monkeypatch.setattr(collect, "fetch_deals", lambda client, floor, *args: (
        asked.append(floor) or collect.Item(floor, DAY, "put_through", "empty", "", [], 0)))
    monkeypatch.setattr(collect, "fetch_ticks", lambda *args: (
        asked.append("ticks") or collect.Item("FPT", DAY, "ticks", "empty", "", [], 0)))

    order_flow.build("FPT.VN", DAY, config=config, now=datetime.fromisoformat(f"{DAY}T16:00:00+07:00"),
                     get=lambda *args: {})

    assert asked == ["month", *tcbs_market.FLOORS, "ticks"]


@pytest.mark.parametrize("broken", ["fetch_month", "fetch_ticks", "board", "summary_item"])
def test_each_crashing_part_keeps_the_others(monkeypatch, tmp_path, broken):
    config = _config(tmp_path)
    asked = []

    def crash(*args, **kwargs):
        raise ValueError("secret-vendor-payload")

    def part(name, kind):
        return lambda *args: asked.append(name) or collect.Item("FPT", DAY, kind, "empty", "", [], 0)

    monkeypatch.setattr(collect, "bars_page", lambda *args: [("FPT", f"{DAY} 14:45", DAY, 100, 100, 100, 100, 200)])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: {"trading_date": DAY, "rows": [{"symbol": "FPT"}]})
    monkeypatch.setattr(collect, "summary_item", part("summary_item", "day_summary"))
    monkeypatch.setattr(collect, "fetch_flow", part("fetch_flow", "flow_15m"))
    monkeypatch.setattr(collect, "fetch_month", part("fetch_month", "flow_ratio_1d"))
    monkeypatch.setattr(collect, "fetch_deals", lambda client, floor, *args: (
        asked.append(floor) or collect.Item(floor, DAY, "put_through", "empty", "", [], 0)))
    monkeypatch.setattr(collect, "fetch_ticks", part("fetch_ticks", "ticks"))
    monkeypatch.setattr(tcbs_market if broken == "board" else collect, broken, crash)

    flow = order_flow.build("FPT.VN", DAY, config=config, now=datetime.fromisoformat(f"{DAY}T16:00:00+07:00"),
                            get=lambda *args: {})

    expected = ["summary_item", "fetch_flow", "fetch_month", *tcbs_market.FLOORS, "fetch_ticks"]
    skipped = {broken} | ({"summary_item"} if broken == "board" else set())
    assert asked == [name for name in expected if name not in skipped]
    rendered = order_flow.render(flow)
    assert "secret-vendor-payload" not in rendered


def test_in_session_board_crash_marks_the_order_book_unavailable(monkeypatch, tmp_path):
    """AC-32: REST gave no usable board, stored figures exist: the missing book says DATA_UNAVAILABLE."""
    config = _config(tmp_path)
    _store_day(config)

    def crash(**kwargs):
        raise ValueError("unreadable board")

    monkeypatch.setattr(collect, "bars_page", lambda *args: [("FPT", f"{DAY} 10:29", DAY, 100, 100, 100, 100, 200)])
    monkeypatch.setattr(tcbs_market, "board", crash)

    flow = order_flow.build("FPT.VN", DAY, config=config, now=datetime.fromisoformat(f"{DAY}T10:30:00+07:00"),
                            get=lambda *args: {})

    line = next(line for line in order_flow.render(flow).splitlines() if line.startswith("Order book"))
    assert "DATA_UNAVAILABLE" in line


def test_failed_month_reason_is_rendered_for_missing_session_averages(monkeypatch, tmp_path):
    config = _config(tmp_path)
    monkeypatch.setattr(order_flow, "_stored", lambda *args: order_flow._Data(sessions=[DAY]))

    def missing_month(data, *args, **kwargs):
        data.missing["flow_ratio_1d"] = "TCBS returned an unexpected answer"

    monkeypatch.setattr(order_flow, "_populate_rest", missing_month)
    flow = order_flow.build("FPT.VN", DAY, config=config, now=datetime.fromisoformat(f"{DAY}T16:00:00+07:00"))

    for horizon in ("avg_5", "avg_20"):
        assert flow["active"][horizon]["missing"] == (
            "DATA_UNAVAILABLE: TCBS returned an unexpected answer")
        line = next(line for line in order_flow.render(flow).splitlines()
                    if line.startswith(f"{horizon} active buy ratio"))
        assert "DATA_UNAVAILABLE" in line


def test_missing_minute_bars_explain_why_ticks_were_not_requested(monkeypatch, tmp_path):
    config = _config(tmp_path)
    monkeypatch.setattr(collect, "fetch_flow", lambda *args: collect.Item("FPT", DAY, "flow_15m", "empty", "", [], 0))
    monkeypatch.setattr(collect, "fetch_month", lambda *args: collect.Item("FPT", DAY, "flow_ratio_1d", "empty", "", [], 0))
    monkeypatch.setattr(collect, "fetch_deals", lambda client, floor, *args: collect.Item(
        floor, DAY, "put_through", "empty", "", [], 0))
    monkeypatch.setattr(collect, "fetch_ticks", lambda *args: pytest.fail("ticks need proven minute bars"))
    data = order_flow._Data(sessions=[DAY])

    order_flow._fetch_missing(data, "FPT", DAY, order_flow._Client(get=lambda *args: {}), config,
                              datetime.fromisoformat(f"{DAY}T16:00:00+07:00"))

    assert "No minute bars" in data.missing["ticks"]


def test_fresh_stream_row_needs_no_board_when_no_bar_is_served_yet(monkeypatch, tmp_path):
    """AC-14: the stream row already holds the session, the book and foreign trading."""
    config = _config(tmp_path)
    collect.connect(config).close()
    boards = []
    row = {"day": DAY, "foreign_buy": 8, "foreign_sell": 3, "foreign_room": 40,
           "bid1_price": 99, "bid1_volume": 4, "ask1_price": 101, "ask1_volume": 2}
    monkeypatch.setattr(market_stream, "latest", lambda *args, **kwargs: {"FPT": row})
    monkeypatch.setattr(collect, "bars_page", lambda *args: [])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: boards.append(kwargs["tickers"]))

    order_flow.build("FPT.VN", DAY, config=config, now=datetime.fromisoformat(f"{DAY}T10:30:00+07:00"),
                     get=lambda *args: {})

    assert boards == []


def _unreadable_board(**kwargs):
    raise ValueError("unreadable board")


def test_board_crash_is_not_given_as_the_reason_for_an_empty_tape(monkeypatch, tmp_path):
    """AC-20: the trades were answered (with none), so the board's failure is not their reason."""
    monkeypatch.setattr(collect, "bars_page", lambda *args: [("FPT", f"{DAY} 14:45", DAY, 100, 100, 100, 100, 200)])
    monkeypatch.setattr(tcbs_market, "board", _unreadable_board)

    flow = order_flow.build("FPT.VN", DAY, config=_config(tmp_path),
                            now=datetime.fromisoformat(f"{DAY}T16:00:00+07:00"), get=lambda *args: {})

    assert "unexpected answer" not in flow["large_trades"]["missing"]


def test_board_crash_before_today_is_proven_marks_the_order_book_unavailable(monkeypatch, tmp_path):
    """AC-32: in session on Monday, Friday stored, no bar served yet and the board is unreadable."""
    config = _config(tmp_path)
    _store_day(config)
    monkeypatch.setattr(collect, "bars_page", lambda *args: [])
    monkeypatch.setattr(tcbs_market, "board", _unreadable_board)

    flow = order_flow.build("FPT.VN", "2026-11-09", config=config,
                            now=datetime.fromisoformat("2026-11-09T10:30:00+07:00"), get=lambda *args: {})

    assert "DATA_UNAVAILABLE" in flow["order_book"]["missing"]
