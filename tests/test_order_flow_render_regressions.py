import pytest

from tradingagents.dataflows import order_flow, router
from tradingagents.dataflows.errors import NoMarketDataError, VendorUnavailableError


def _flow(**parts):
    base = {
        "symbol": "FPT", "as_of": "2026-11-06", "session_day": "2026-11-06",
        "provisional": False, "taken_at": None,
        "active": {"day": {"day": "2026-11-06", "source": "stream_1m", "minutes": 247,
                            "buy_volume": None, "sell_volume": None, "net_volume": None,
                            "buy_ratio": None}},
        "intraday": {"day": "2026-11-06", "source": "stream_1m", "minutes": 247, "windows": [
            {"time": "09:00:00", "buy_volume": None, "sell_volume": None,
             "net_volume": None, "buy_ratio": None, "unfinished": False}]},
        "groups": {"missing": "No matched volumes"},
        "foreign": {"day": "2026-11-06", "source": "day_summary", "buy_volume": None,
                    "sell_volume": None, "net_volume": None,
                    "net_5": {"missing": "No foreign flow rows"},
                    "net_20": {"missing": "No foreign flow rows"},
                    "room": {"day": "2026-11-06", "source": "day_summary", "volume": 123}},
        "large_trades": {"missing": "No ticks"}, "price_levels": {"missing": "No ticks"},
        "average_price": {"missing": "No trades"}, "order_book": {"missing": "Outside session"},
        "put_through": {"day": "2026-11-06", "source": "put_through", "count": 1,
                        "volume": None, "value": None, "largest": []},
    }
    base.update(parts)
    return base


def test_render_explains_unknown_active_foreign_and_put_through_values():
    text = order_flow.render(_flow())
    assert "buy volume unavailable" in text
    assert "sell volume unavailable" in text
    assert "net volume unavailable" in text
    assert "buy ratio unavailable" in text
    assert "foreign buy volume unavailable" in text
    assert "foreign sell volume unavailable" in text
    assert "foreign net volume unavailable" in text
    assert text.count("247 minutes received") == 2
    assert "volume unavailable" in text and "value unavailable" in text
    assert "None" not in text


def test_get_order_flow_raises_vendor_errors_and_router_formats_them(monkeypatch):
    unavailable = VendorUnavailableError("TCBS signed out")
    monkeypatch.setattr(order_flow, "_build", lambda *args: ({"as_of": "2026-11-04"}, unavailable))
    with pytest.raises(VendorUnavailableError):
        order_flow.get_order_flow("FPT.VN", "2026-11-04")
    assert router.vendor_unavailable("get_order_flow", unavailable).startswith("DATA_UNAVAILABLE")

    unsupported = NoMarketDataError("AAPL", "AAPL", "not a Vietnamese share")
    monkeypatch.setattr(order_flow, "_build", lambda *args: (_ for _ in ()).throw(unsupported))
    with pytest.raises(NoMarketDataError):
        order_flow.get_order_flow("AAPL", "2026-11-04")
    assert router.no_data_available(unsupported).startswith("NO_DATA_AVAILABLE")


def test_render_only_says_not_yet_had_a_session_for_live_data():
    flow = _flow(as_of="2026-11-07", session_day="2026-11-06", taken_at="2026-11-07T08:30:00+07:00",
                 session_status="not_yet")
    assert "2026-11-07 had not yet had a session" in order_flow.render(flow)


@pytest.mark.parametrize("day, session, status, expected", [
    ("2026-11-06", "2026-11-05", None, "Today's session could not be read"),
    ("2026-11-07", "2026-11-06", "no_session", "2026-11-07 had no session"),
    ("2026-11-06", "2026-11-05", "no_session", "2026-11-06 had no session"),
])
def test_render_distinguishes_unread_weekday_weekend_and_holiday(day, session, status, expected):
    flow = _flow(as_of=day, session_day=session,
                 taken_at=f"{day}T10:30:00+07:00", session_status=status)
    assert expected in order_flow.render(flow)


def test_render_uses_fallback_for_missing_large_trade_and_deal_times():
    flow = _flow(
        large_trades={"day": "2026-11-06", "source": "ticks", "threshold": 200000000,
                      "count": 1, "value": 250000000, "buy_value": 250000000,
                      "sell_value": 0, "unsided_value": 0, "share_of_value": 0.5,
                      "largest": [{"time": None, "price": 50000, "volume": 5000, "value": 250000000}]},
        put_through={"day": "2026-11-06", "source": "put_through", "count": 1,
                     "volume": 5000, "value": 250000000,
                     "largest": [{"time": "", "price": 50000, "volume": 5000, "value": 250000000}]},
    )
    text = order_flow.render(flow)
    assert "time unavailable" in text
    assert "None" not in text


def test_render_does_not_print_none_for_unknown_group_lookback():
    groups = {"day": "2026-11-06", "source": "flow_15m"}
    for name in ("sheep", "wolf", "shark"):
        groups[name] = {
            "day": "2026-11-06", "net_volume": 10,
            "net_5": {"net_volume": None, "sessions": 0, "wanted": 5,
                      "first_day": "2026-11-02", "last_day": "2026-11-06", "source": "flow_15m"},
            "net_20": {"missing": "No matched volumes"},
        }

    text = order_flow.render(_flow(groups=groups))

    assert "None" not in text
    assert "sheep net flow" in text
    assert "unavailable" in text


def test_render_full_day_with_realistic_figures_stays_within_limit():
    day = "2026-11-06"
    period5 = {"sessions": 5, "wanted": 5, "first_day": "2026-11-02", "last_day": day, "source": "flow_ratio_1d"}
    period20 = {"sessions": 20, "wanted": 20, "first_day": "2026-10-12", "last_day": day, "source": "flow_ratio_1d"}
    windows = [{"time": f"{hour:02d}:{minute:02d}:00", "buy_volume": 123456789,
                "sell_volume": 987654321, "net_volume": -864197532, "buy_ratio": .111,
                "unfinished": False}
               for hour, minute in [(h, m) for h in range(9, 12) for m in (0, 15, 30, 45)] +
                                    [(h, m) for h in range(13, 15) for m in (0, 15, 30, 45)]]
    windows[-1]["unfinished"] = True
    flow = _flow(
        active={"day": {"day": day, "source": "flow_15m", "buy_volume": 123456789,
                        "sell_volume": 987654321, "net_volume": -864197532, "buy_ratio": .111},
                "avg_5": {**period5, "buy_ratio": .521}, "avg_20": {**period20, "buy_ratio": .487}},
        intraday={"day": day, "source": "flow_15m", "windows": windows},
        groups={"day": day, "source": "flow_15m", **{
            name: {"day": day, "net_volume": 123456789, "net_5": {**period5, "net_volume": 234567890},
                   "net_20": {**period20, "net_volume": 345678901}}
            for name in ("sheep", "wolf", "shark")}},
        foreign={"day": day, "source": "day_summary", "buy_volume": 123456789, "sell_volume": 234567890,
                 "net_volume": -111111101, "net_5": {**period5, "net_volume": -234567890},
                 "net_20": {**period20, "net_volume": 345678901},
                 "sessions": [{"day": day, "net_volume": -111111101}],
                 "room": {"day": day, "source": "day_summary", "volume": 456789012}},
        large_trades={"day": day, "source": "ticks", "threshold": 200000000, "count": 45,
                      "value": 9876543210, "buy_value": 4567890123, "sell_value": 3456789012,
                      "unsided_value": 1851860075, "share_of_value": .321,
                      "largest": [{"time": f"10:{minute:02d}:00", "price": 123456, "volume": 98765,
                                   "value": 12193101840} for minute in (15, 30, 45, 50, 55)]},
        price_levels={"day": day, "source": "ticks", "levels": [
            {"price": price, "volume": 987654321, "share_of_volume": .456}
            for price in (123456, 123789, 124000)]},
        average_price={"day": day, "source": "ticks", "price": 123456},
        order_book={"day": day, "source": "bsa-ext + bsa-month", "provisional": True,
                    "bids": [{"price": 123456 - i, "volume": 987654321 + i} for i in range(3)],
                    "asks": [{"price": 123789 + i, "volume": 876543210 + i} for i in range(3)], "imbalance": .06},
        put_through={"day": day, "source": "put_through", "count": 12, "volume": 123456789,
                     "value": 9876543210, "largest": [{"time": f"14:{minute:02d}:00", "price": 123456,
                                                          "volume": 98765, "value": 12193101840}
                                                        for minute in (30, 31, 32, 33, 34)]},
        provisional=True, taken_at="2026-11-06T14:59:30+07:00",
    )
    text = order_flow.render(flow)
    assert len(text) <= 5800
    for figure in ("buy value 4,567,890,123 VND", "sell value 3,456,789,012 VND",
                   "unsided value 1,851,860,075 VND", "share of traded value 32.10%",
                   "share of volume 45.60%", "bid price 123,456 VND", "ask volume 876,543,210 shares",
                   "value 12,193,101,840 VND"):
        assert figure in text

