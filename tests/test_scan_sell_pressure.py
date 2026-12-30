"""Active-selling windows and missing-flow propagation (t420, s7)."""

from datetime import datetime
from types import SimpleNamespace

from tradingagents import rank, scan

DAY = "2026-11-04"
OPEN = datetime(2026, 11, 4, 10, 0, tzinfo=rank.HANOI)


def _minute(time, buy=100_000, sell=200_000, day=DAY):
    return {"day": day, "time": time, "buy_volume": buy, "sell_volume": sell}


def _morning_minutes(end="09:59"):
    return [_minute(f"09:{minute:02d}") for minute in range(15, int(end[3:]) + 1)]


def test_sell_window_skips_lunch_and_accepts_three_minute_delay():
    rows = [_minute(f"09:{minute:02d}") for minute in range(15, 60)]
    rows += [_minute(f"{hour:02d}:{minute:02d}") for hour in (10, 11) for minute in range(60)]
    rows += [_minute(f"13:{minute:02d}") for minute in range(0, 5)]

    result = scan.sell_window(OPEN.replace(hour=13, minute=8), rows)

    assert result == (3_000_000, 6_000_000)


def test_sell_pressure_requires_complete_thirty_trading_minutes_and_exact_limits():
    rows = _morning_minutes()
    base = {"symbol": "AAA", "price": 103_000, "stop": 100_000}
    quote = {"price": 103_000}

    alerts, missing = scan.flow_alerts([base], {"AAA": quote}, DAY, OPEN, {"AAA": rows})
    assert [a.kind for a in alerts] == ["sell_pressure"] and missing is None

    for price, buy, sell, raised in ((103_100, 7_000_000, 13_000_000, False),
                                     (103_000, 7_020_000, 12_980_000, False),
                                     (103_000, 7_000_000, 12_300_000, False),
                                     (99_000, 100_000, 200_000, True)):
        minutes = [_minute(f"09:{minute:02d}", buy, sell) for minute in range(15, 60)]
        got, _ = scan.flow_alerts([{**base, "price": price}], {"AAA": {"price": price}}, DAY, OPEN,
                                  {"AAA": minutes})
        assert any(a.kind == "sell_pressure" for a in got) is raised


def test_sell_pressure_is_not_computed_for_a_gap_or_before_full_window():
    rows = _morning_minutes()
    rows.pop(15)
    alerts, missing = scan.flow_alerts([{"symbol": "AAA", "price": 103_000, "stop": 100_000}],
                                       {"AAA": {"price": 103_000}}, DAY, OPEN, {"AAA": rows})
    assert not alerts and "lực bán 30 phút qua của AAA" in missing

    alerts, missing = scan.flow_alerts([{"symbol": "AAA", "price": 103_000, "stop": 100_000}],
                                       {"AAA": {"price": 103_000}}, DAY,
                                       OPEN.replace(hour=9, minute=44), {"AAA": rows})
    assert not alerts and missing is None


def test_missing_line_combines_selling_and_book_with_three_symbols_each():
    rows = [{"symbol": symbol, "price": 102, "stop": 100} for symbol in ("AAA", "BBB", "CCC", "DDD")]
    incomplete = _morning_minutes()
    incomplete.pop(15)
    minutes = {symbol: incomplete for symbol in ("AAA", "BBB", "CCC", "DDD")}
    live = {row["symbol"]: {"price": 102, "floor": 100, "bids": None, "asks": None} for row in rows}

    _alerts, missing = scan.flow_alerts(rows, live, DAY, OPEN, minutes)

    assert missing == ("Thiếu số liệu: chưa xét được lực bán 30 phút qua của AAA, BBB, CCC và 1 mã khác; "
                       "chưa xét được bên mua gần sàn của AAA, BBB, CCC và 1 mã khác.")


def test_terminal_and_telegram_keep_missing_line_outside_alerts():
    result = SimpleNamespace(at="10:00", indices={}, width={}, alerts=[], missing="Thiếu số liệu: AAA.",
                             replan=["x"], executions_added=None)

    from tradingagents.telegram_bot import scan_text

    assert "Thiếu số liệu: AAA." in scan_text(result)
