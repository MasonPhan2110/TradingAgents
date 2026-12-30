"""Acceptance checks of stream s1 (AC-1 to AC-7 and AC-46) for ``money_flow``."""

import sqlite3
from datetime import date, datetime, timedelta

import pytest

from tradingagents import collect, market_stream, money_flow
from tradingagents.dataflows import order_flow

NOW = datetime(2026, 11, 20, 10)


def _config(tmp_path):
    return {"results_dir": str(tmp_path)}


def _sql(config, statement, rows):
    conn = collect.connect(config)
    conn.executescript(market_stream.SCHEMA)
    conn.executemany(statement, rows)
    conn.commit()
    conn.close()


def _windows(config, symbol, day, buy, sell, groups=("all", "shark")):
    _sql(config, "INSERT INTO flow_15m(symbol, day, investor_group, time, buy_volume, sell_volume) "
                 "VALUES (?, ?, ?, '09:15', ?, ?)", [(symbol, day, group, buy, sell) for group in groups])


def _summary(config, symbol, day, close=100, buy=50, sell=20, room=1000):
    _sql(config, "INSERT INTO day_summary(symbol, day, close, foreign_buy, foreign_sell, foreign_room) "
                 "VALUES (?, ?, ?, ?, ?, ?)", [(symbol, day, close, buy, sell, room)])


def _full(config, symbol, days, **summary):
    for index, day in enumerate(days):
        _windows(config, symbol, day, 600 + 100 * index, 400)
        _summary(config, symbol, day, **summary)


def _days(last, count):
    end = date.fromisoformat(last)
    return [(end - timedelta(days=i)).isoformat() for i in reversed(range(count))]


def test_ac1_figures_equal_order_flow_over_many_sessions(tmp_path):
    config = _config(tmp_path)
    days = _days("2026-11-10", 22)
    _full(config, "FPT", days)

    actual = money_flow.read(config, ["FPT"], "2026-11-10", now=NOW).results["FPT"]
    expected = order_flow.build("FPT", "2026-11-10", config=config, now=NOW, fetch=False)

    for part in ("active", "groups", "foreign"):
        assert actual[part] == expected[part]
    lines = money_flow.read(config, ["FPT"], "2026-11-10", now=NOW).lines("FPT")
    assert f"{expected['active']['day']['buy_ratio']:.2%}" in lines
    for n in (5, 20):
        assert f"{expected['active'][f'avg_{n}']['buy_ratio']:.2%}" in lines
        assert f"{expected['groups']['shark'][f'net_{n}']['net_volume']:,.0f}" in lines
        assert f"{expected['foreign'][f'net_{n}']['net_volume']:,.0f}" in lines


def test_ac2_lines_name_units_and_partial_session_counts(tmp_path):
    config = _config(tmp_path)
    _full(config, "FPT", _days("2026-11-05", 3))

    lines = money_flow.read(config, ["FPT"], "2026-11-05", now=NOW).lines("FPT").splitlines()

    assert len(lines) <= 4 and len("\n".join(lines)) <= 600
    assert "3 of 5" in lines[1] and "3 of 20" in lines[2]
    for line in lines[1:3]:
        assert "shares" in line, f"no unit on: {line}"


def test_ac3_no_room_is_never_written_as_none(tmp_path):
    config = _config(tmp_path)
    _windows(config, "FPT", "2026-11-05", 600, 400)

    lines = money_flow.read(config, ["FPT"], "2026-11-05", now=NOW).lines("FPT")

    assert "None" not in lines, lines


@pytest.mark.parametrize("room, shown", [(0, "Foreign room: 0 "), (-500, "Foreign room: -500 ")])
def test_ac3_zero_and_negative_room_are_given_as_they_are(tmp_path, room, shown):
    config = _config(tmp_path)
    _full(config, "FPT", ["2026-11-05"], room=room)

    assert shown in money_flow.read(config, ["FPT"], "2026-11-05", now=NOW).lines("FPT")


def test_ac4_summary_figures(tmp_path):
    config = _config(tmp_path)
    _windows(config, "FPT", "2026-11-05", 900, 100)
    _windows(config, "VCB", "2026-11-05", 100, 900)
    for symbol in ("FPT", "VCB"):
        _summary(config, symbol, "2026-11-05")

    summary = money_flow.read(config, ["FPT", "VCB", "HPG"], "2026-11-05", now=NOW).summary(["FPT", "VCB", "HPG"])

    assert len(summary.splitlines()) <= 5
    assert "2/3" in summary and "1/2" in summary and "6,000 VND" in summary
    assert "buying: FPT 80,000 VND" in summary and "selling: VCB -80,000 VND" in summary


def test_ac4_holding_outside_the_basket_does_not_move_the_basket_latest_session(tmp_path):
    config = _config(tmp_path)
    _full(config, "FPT", ["2026-11-04"])
    _full(config, "HELD", ["2026-11-05"])

    summary = money_flow.read(config, ["FPT", "HELD"], "2026-11-05", now=NOW).summary(["FPT"])

    assert "1/1" in summary, repr(summary)


def test_ac4_institutional_figures_do_not_depend_on_foreign_figures(tmp_path):
    config = _config(tmp_path)
    _full(config, "FPT", ["2026-11-05"])
    _windows(config, "VCB", "2026-11-05", 9000, 100)
    _summary(config, "VCB", "2026-11-05", buy=None, sell=None)

    summary = money_flow.read(config, ["FPT", "VCB"], "2026-11-05", now=NOW).summary(["FPT", "VCB"])

    assert "buying: VCB" in summary, summary


def test_ac4_a_net_seller_is_not_named_as_institutional_buying(tmp_path):
    config = _config(tmp_path)
    for symbol in ("FPT", "VCB"):
        _windows(config, symbol, "2026-11-05", 100, 900)
        _summary(config, symbol, "2026-11-05")

    summary = money_flow.read(config, ["FPT", "VCB"], "2026-11-05", now=NOW).summary(["FPT", "VCB"])

    assert not any("buying:" in line and "-" in line.split("buying:")[1] for line in summary.splitlines()), summary


@pytest.mark.parametrize("day, before, now", [
    ("2026-11-04", False, NOW),
    ("2026-11-05", True, NOW),
    ("2026-11-05", False, datetime(2026, 11, 5, 14, 59)),
])
def test_ac5_nothing_after_the_cutoff_appears(tmp_path, day, before, now):
    config = _config(tmp_path)
    _full(config, "FPT", ["2026-11-03", "2026-11-04"])
    _windows(config, "FPT", "2026-11-05", 7777, 1)
    _summary(config, "FPT", "2026-11-05", buy=8888, room=9999)

    flow = money_flow.read(config, ["FPT"], day, before=before, now=now)
    text = flow.lines("FPT") + flow.summary(["FPT"])

    assert "2026-11-04" in text
    for figure in ("2026-11-05", "7,77", "8,8", "9,999"):
        assert figure not in text


@pytest.mark.parametrize("day, used", [("2026-11-15", True), ("2026-11-16", False)])
def test_ac6_ten_days_is_used_and_eleven_is_missing(tmp_path, day, used):
    config = _config(tmp_path)
    _full(config, "FPT", ["2026-11-05"])

    flow = money_flow.read(config, ["FPT"], day, now=NOW)

    assert flow.has("FPT") is used
    assert bool(flow.lines("FPT")) is used
    assert flow.empty is not used


@pytest.mark.parametrize("count", [5, 35])
def test_ac7_the_store_is_opened_once(tmp_path, monkeypatch, count):
    config = _config(tmp_path)
    symbols = [f"A{i:02d}" for i in range(count)]
    for symbol in symbols:
        _full(config, symbol, ["2026-11-05"])
    opened, real = [], sqlite3.connect
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: opened.append(1) or real(*a, **k))

    flow = money_flow.read(config, symbols, "2026-11-05", now=NOW)
    for symbol in symbols:
        flow.lines(symbol)
    flow.summary(symbols)

    assert len(opened) == 1
    assert all(flow.has(symbol) for symbol in symbols)


@pytest.mark.parametrize("count", [35, 60])
def test_ac7_a_full_window_of_websocket_sessions_is_read_for_many_listings(tmp_path, count):
    """Listings without 15-minute windows are read from ``stream_1m``: basket plus holdings."""
    config = _config(tmp_path)
    symbols = [f"A{i:02d}" for i in range(count)]
    _sql(config, "INSERT INTO stream_1m(symbol, day, time, volume, buy_volume, sell_volume) "
                 "VALUES (?, ?, '09:15', 10, 6, 4)",
         [(symbol, day) for symbol in symbols for day in _days("2026-11-10", 21)])

    flow = money_flow.read(config, symbols, "2026-11-10", now=NOW)

    assert all(flow.has(symbol) for symbol in symbols)
    assert "from websocket, 1 minutes" in flow.lines(symbols[0])


def _assert_missing(config):
    flow = money_flow.read(config, ["FPT"], "2026-11-05", now=NOW)
    assert flow.empty
    assert flow.lines("FPT") == "" and flow.summary(["FPT"]) == ""


def test_ac46_absent_and_damaged_store(tmp_path):
    config = _config(tmp_path)
    _assert_missing(config)
    collect.db_path(config).write_bytes(b"not a database" * 100)
    _assert_missing(config)


def test_ac46_locked_store(tmp_path):
    config = _config(tmp_path)
    _full(config, "FPT", ["2026-11-05"])
    holder = sqlite3.connect(collect.db_path(config))
    holder.execute("BEGIN EXCLUSIVE")
    try:
        _assert_missing(config)
    finally:
        holder.close()


@pytest.mark.parametrize("table", ["flow_15m", "flow_ratio_1d", "day_summary"])
def test_ac46_absent_table(tmp_path, table):
    config = _config(tmp_path)
    _full(config, "FPT", ["2026-11-05"])
    conn = sqlite3.connect(collect.db_path(config))
    conn.execute(f"DROP TABLE {table}")
    conn.commit()
    conn.close()

    flow = money_flow.read(config, ["FPT"], "2026-11-05", now=NOW)

    flow.lines("FPT")
    flow.summary(["FPT"])


def test_ac2_a_session_missing_from_the_calendar_keeps_the_sums_and_says_how_many(tmp_path):
    """VCB has all five sessions; FPT lacks one of them, so its figures cover 4 of 5."""
    config = _config(tmp_path)
    days = _days("2026-11-10", 5)
    _full(config, "VCB", days)
    _full(config, "FPT", [day for day in days if day != days[2]])

    flow = money_flow.read(config, ["FPT", "VCB"], "2026-11-10", now=NOW)
    lines = flow.lines("FPT")
    part = flow.results["FPT"]["groups"]["shark"]["net_5"]

    assert part["sessions"] == 4
    assert f"5-session {part['net_volume']:,.0f} (4 of 5 sessions) shares" in lines, lines
    assert "5-session 120 (4 of 5 sessions) shares" in lines, lines  # foreign: 4 x (50 - 20)
    assert "5-session average unavailable" not in lines, lines


def _foreign_only_latest_after_websocket_days(config, symbol):
    """Websocket minutes on earlier days; the latest day has only the collected board figures."""
    _sql(config, "INSERT INTO stream_1m(symbol, day, time, volume, buy_volume, sell_volume) "
                 "VALUES (?, ?, '09:15', 10, 6, 4)", [(symbol, "2026-11-03"), (symbol, "2026-11-04")])
    _summary(config, symbol, "2026-11-05")


def test_ac3_unknown_websocket_minutes_are_never_written_as_none(tmp_path):
    config = _config(tmp_path)
    _foreign_only_latest_after_websocket_days(config, "FPT")

    lines = money_flow.read(config, ["FPT"], "2026-11-05", now=NOW).lines("FPT")

    assert "Latest session 2026-11-05: buy ratio unavailable" in lines
    assert "None" not in lines, lines


def test_ac3_a_share_with_no_known_buy_ratio_is_not_written_as_zero(tmp_path):
    config = _config(tmp_path)
    _summary(config, "FPT", "2026-11-05")

    summary = money_flow.read(config, ["FPT"], "2026-11-05", now=NOW).summary(["FPT"])

    assert "0/0" not in summary, summary


def test_ac2_large_figures_stay_within_600_characters_and_are_not_cut(tmp_path):
    config = _config(tmp_path)
    for day in _days("2026-11-10", 21):
        _windows(config, "FPT", day, 900_000_000, 1)
        _summary(config, "FPT", day, buy=1, sell=900_000_000, room=9_999_999_999)

    lines = money_flow.read(config, ["FPT"], "2026-11-10", now=NOW).lines("FPT")

    assert len(lines.splitlines()) == 4 and len(lines) <= 600
    assert lines.endswith("Foreign room: 9,999,999,999 shares.")


@pytest.mark.parametrize("table, column", [("flow_15m", "buy_volume"), ("flow_ratio_1d", "buy_ratio")])
def test_ac46_an_unexpected_flow_value_never_raises(tmp_path, table, column):
    config = _config(tmp_path)
    _full(config, "FPT", ["2026-11-04", "2026-11-05"])
    conn = sqlite3.connect(collect.db_path(config))
    if table == "flow_ratio_1d":
        conn.execute("INSERT INTO flow_ratio_1d(symbol, day, investor_group, buy_ratio) VALUES ('FPT', '2026-11-03', 'all', 'n/a')")
    else:
        conn.execute(f"UPDATE {table} SET {column} = 'n/a'")
    conn.commit()
    conn.close()

    flow = money_flow.read(config, ["FPT"], "2026-11-05", now=NOW)

    flow.lines("FPT")
    flow.summary(["FPT"])


def _lost_minutes(config, symbol, day):
    """What ``market_stream`` keeps for minutes it did not receive: every figure NULL."""
    _sql(config, "INSERT INTO stream_1m(symbol, day, time) VALUES (?, ?, ?)",
         [(symbol, day, "09:15"), (symbol, day, "09:16")])


def test_ac6_a_day_of_lost_minutes_is_not_the_latest_session(tmp_path):
    config = _config(tmp_path)
    _full(config, "FPT", ["2026-11-04"])
    _lost_minutes(config, "FPT", "2026-11-05")

    lines = money_flow.read(config, ["FPT"], "2026-11-05", now=NOW).lines("FPT")

    assert "Latest session 2026-11-04: buy ratio 60.00%" in lines, lines


def test_ac6_lost_minutes_do_not_make_old_figures_current(tmp_path):
    """The last figures are 15 days before D; the newer rows hold none."""
    config = _config(tmp_path)
    _full(config, "FPT", ["2026-11-05"])
    _lost_minutes(config, "FPT", "2026-11-19")

    flow = money_flow.read(config, ["FPT"], "2026-11-20", now=datetime(2026, 11, 23, 10))

    assert not flow.has("FPT"), flow.lines("FPT")


def test_ac4_a_listing_with_only_lost_minutes_does_not_move_the_basket_latest_session(tmp_path):
    config = _config(tmp_path)
    for symbol in ("FPT", "VCB"):
        _full(config, symbol, ["2026-11-04"])
    _lost_minutes(config, "FPT", "2026-11-05")

    summary = money_flow.read(config, ["FPT", "VCB"], "2026-11-05", now=NOW).summary(["FPT", "VCB"])

    assert "2/2" in summary, summary


@pytest.mark.parametrize("column", ["close", "foreign_buy", "foreign_room"])
def test_ac46_an_unexpected_stored_value_never_raises(tmp_path, column):
    config = _config(tmp_path)
    _full(config, "FPT", ["2026-11-05"])
    conn = sqlite3.connect(collect.db_path(config))
    conn.execute(f"UPDATE day_summary SET {column} = 'n/a'")
    conn.commit()
    conn.close()

    flow = money_flow.read(config, ["FPT"], "2026-11-05", now=NOW)

    flow.lines("FPT")
    flow.summary(["FPT"])
