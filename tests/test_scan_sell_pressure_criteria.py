"""Acceptance criteria of the active-selling alert and the missing-data line (t420, stream s7)."""

from datetime import datetime
from types import SimpleNamespace

import pytest

from tests.test_rank import _book
from tests.test_scan_price_sources import DAY, NOW, Rest, _members, _row, _scan, _store
from tradingagents import daily, market_stream, rank, scan
from tradingagents.telegram_bot import scan_text
from tradingagents.ui import views

pytestmark = pytest.mark.unit

LINE = "Thiếu số liệu: chưa xét được lực bán 30 phút qua của HDB."


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setattr(rank, "hanoi_now", lambda: NOW)
    return {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}


def _at(hour, minute):
    return NOW.replace(hour=hour, minute=minute)


def _times(first, last):
    """Trading minutes from ``first`` to ``last``, both included."""
    return [t for t in (s.split(" ")[1] for s in scan._trading_minutes(DAY)) if first <= t <= last]


def _minutes(first="09:15", last="14:29", buy=100_000, sell=200_000, symbol="HDB"):
    return [{"symbol": symbol, "day": DAY, "time": t, "buy_volume": buy, "sell_volume": sell}
            for t in _times(first, last)]


def _alerts(rows, now=NOW, price=100_000, stop=100_000):
    return scan.flow_alerts([{"symbol": "HDB", "price": price, "stop": stop}], {"HDB": {"price": price}},
                            DAY, now, {"HDB": rows})


# --- AC-30 ------------------------------------------------------------------------------------------

def _window(buy, sell):
    """30 minutes whose totals are ``buy`` and ``sell``."""
    rows = _minutes("09:15", "09:44", 0, 0)
    rows[0].update(buy_volume=buy, sell_volume=sell)
    return rows


@pytest.mark.parametrize(("buy", "sell", "raised"), [
    (7_000, 13_000, True),       # 65% of 2.0 billion
    (7_020, 12_980, False),      # 64.9%
    (6_000, 13_900, False),      # 69.8% of 1.99 billion
])
def test_the_ratio_and_value_limits(buy, sell, raised):
    alerts, missing = _alerts(_window(buy, sell), now=_at(9, 45))

    assert [a.kind for a in alerts] == (["sell_pressure"] if raised else []) and missing is None


@pytest.mark.parametrize(("price", "stop", "raised"), [
    (103_000, 100_000, True), (103_100, 100_000, False), (90_000, 100_000, True), (100_000, None, False),
])
def test_the_price_limit_against_the_stop(price, stop, raised):
    alerts, missing = _alerts(_minutes("09:15", "09:59"), price=price, stop=stop)

    assert bool(alerts) is raised and missing is None


def test_the_message_follows_the_design():
    [alert], _ = _alerts(_minutes("09:15", "09:59", 2_880, 7_120), price=59_900, stop=58_900)

    assert (alert.level, alert.message) == ("watch", (
        "bán chủ động chiếm 71.2% trong 30 phút giao dịch gần nhất (khớp 18.0 tỷ đồng); "
        "giá 59,900, mức cắt lỗ 58,900."))


# --- AC-31 ------------------------------------------------------------------------------------------

def test_at_1305_the_window_joins_both_sides_of_lunch():
    rows = _minutes("09:15", "13:04", 0, 0)
    for row in rows:
        row["buy_volume"] = {"11:04": 1_000_000, "11:05": 1, "11:29": 10, "13:00": 100, "13:04": 1_000}.get(row["time"], 0)

    # 25 minutes before 11:30 (from 11:05) and the 5 from 13:00
    assert scan.sell_window(_at(13, 5), rows) == (1_111, 0)


@pytest.mark.parametrize("clock", [(14, 30), (14, 45), (14, 59)])
def test_after_1430_the_window_is_the_last_30_minutes_before_it(clock):
    rows = _minutes("09:15", "14:29", 0, 0)
    for row in rows:
        row["buy_volume"] = {"13:59": 1_000_000, "14:00": 1, "14:29": 10}.get(row["time"], 0)

    assert scan.sell_window(_at(*clock), rows) == (11, 0)


def test_at_0945_the_first_full_window_is_computed():
    alerts, missing = _alerts(_minutes("09:15", "09:44"), now=_at(9, 45))

    assert [a.kind for a in alerts] == ["sell_pressure"] and missing is None


@pytest.mark.parametrize(("clock", "last"), [((9, 45), "09:43"), ((9, 46), "09:43"), ((9, 47), "09:43")])
def test_an_allowed_delay_that_reaches_before_0915_says_nothing(clock, last):
    """Stream s7: a window pushed past 09:15 by the allowed delay raises nothing and is not missing."""
    assert _alerts(_minutes("09:15", last), now=_at(*clock)) == ([], None)


# --- AC-32 ------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("last", "computed"), [("09:56", True), ("09:55", False)])
def test_the_latest_known_minute_may_be_three_behind_not_four(last, computed):
    alerts, missing = _alerts(_minutes("09:15", last))

    assert bool(alerts) is computed and (missing is None) is computed


@pytest.mark.parametrize("change", [{"buy_volume": None}, {"sell_volume": None}])
def test_an_unknown_side_inside_the_window_is_not_filled_in(change):
    rows = _minutes("09:15", "09:59")
    rows[-10].update(change)

    assert _alerts(rows) == ([], LINE)


def test_a_quiet_minute_is_known():
    rows = _minutes("09:15", "09:59")
    rows[-10].update(buy_volume=0, sell_volume=0)

    alerts, missing = _alerts(rows)

    assert [a.kind for a in alerts] == ["sell_pressure"] and missing is None


# --- AC-38 ------------------------------------------------------------------------------------------

def test_a_listing_far_from_its_stop_is_not_named():
    assert _alerts([], price=103_100) == ([], None)


def test_the_line_is_journalled_kept_off_the_alerts_and_cleared(config, monkeypatch):
    _members(config, "HDB")
    monkeypatch.setattr(scan, "stop_of", lambda *a: 100_000)
    quote = {"HDB": {"price": 100_000, "ref": 100_000, "in_basket": True, "volume": 1_000,
                     "foreign_buy": 0, "foreign_sell": 0}}

    first = _scan(config, _book(0, HDB=10), table=lambda: quote)
    kept = daily.read_day(config, "VN30", DAY)["scans"]

    assert first.missing == kept["missing"] == LINE
    assert not any("Thiếu số liệu" in a["message"] for a in kept["alerts"])
    assert not any(a.kind == "sell_pressure" for a in first.alerts)

    # the stored minutes arrive: the same scan through ``table=`` reads them and the line goes
    market_stream.Store(config).write(minutes=_minutes("09:15", "09:59"))
    second = _scan(config, _book(0, HDB=10), table=lambda: quote)

    assert second.missing is None and daily.read_day(config, "VN30", DAY)["scans"]["missing"] is None
    assert [a.kind for a in second.alerts if a.kind == "sell_pressure"] == ["sell_pressure"]


def test_minutes_are_read_with_the_websocket_prices(config, monkeypatch):
    _members(config, "HDB")
    monkeypatch.setattr(scan, "stop_of", lambda *a: 100_000)
    _store(config, _row("HDB", price=100_000, reference=100_000, ceiling=107_000, floor=93_000))
    market_stream.Store(config).write(minutes=_minutes("09:15", "09:59"))
    Rest(monkeypatch)

    result = _scan(config, _book(0, HDB=10))

    assert result.quotes["HDB"]["source"] == "websocket" and result.missing is None
    assert any(a.kind == "sell_pressure" for a in result.alerts)


def _result(**kw):
    return SimpleNamespace(at="10:00", day=DAY, basket="VN30", indices={}, width={}, alerts=[], rows=[], missing=LINE,
                           replan=["x"], executions_added=None, review=None, review_holdings=[], news=[], **kw)


def test_telegram_puts_the_line_before_the_rerank_hint():
    text = scan_text(_result())

    assert text.index("Không có gì cần chú ý.") < text.index(LINE) < text.index("Có thể cần xếp hạng lại")


def test_the_terminal_puts_the_line_before_the_rerank_hint(monkeypatch):
    import cli.main

    printed = []
    monkeypatch.setattr(cli.main.console, "print", lambda *a, **k: printed.append(" ".join(str(x) for x in a)))

    cli.main._print_scan(_result())

    out = "\n".join(printed)
    assert f"[dim]  {LINE}[/dim]" in out
    assert out.index("Không có gì cần chú ý.") < out.index(LINE) < out.index("Có thể cần xếp hạng lại")


@pytest.mark.parametrize(("clock", "scans", "expected"), [
    ((10, 0), {"missing": LINE}, LINE), ((16, 0), {"missing": LINE}, None), ((10, 0), {"alerts": []}, None),
])
def test_the_overview_sends_the_line_only_in_session(config, clock, scans, expected):
    daily.write_top(config, "VN30", DAY, "scans", scans)
    now = datetime(2026, 11, 4, *clock, tzinfo=rank.HANOI)

    assert views.overview(config, "VN30", None, now)["flow_missing"] == expected


def test_the_system_activity_carries_each_new_alerts_own_message(config):
    alerts = [{"at": "10:00", "level": "watch", "symbol": "HDB", "kind": kind, "message": f"câu {n}"}
              for n, kind in enumerate(("sell_pressure", "bid_dry", "foreign_sell"))]
    daily.write_top(config, "VN30", DAY, "scans", {"alerts": alerts})

    activity = views.tasks(config, "VN30", None, NOW)["activity"]

    assert {(a["alert"]["kind"], a["alert"]["message"]) for a in activity if a["kind"] == "alert"} == {
        (a["kind"], a["message"]) for a in alerts}


# --- AC-46 ------------------------------------------------------------------------------------------

def test_an_unexpected_stored_minute_is_as_missing_and_keeps_the_other_alerts(config, monkeypatch):
    _members(config, "HDB")
    monkeypatch.setattr(scan, "stop_of", lambda *a: 19_600)
    _store(config, _row("HDB", price=19_600, volume_total=1_000_000, foreign_buy=0, foreign_sell=600_000))
    rows = _minutes("09:15", "09:59")
    rows[-5]["buy_volume"] = "damaged"
    market_stream.Store(config).write(minutes=rows)
    Rest(monkeypatch)

    result = _scan(config, _book(0, HDB=10))

    assert any(a.kind == "foreign_sell" for a in result.alerts)
    assert result.missing is not None and "lực bán 30 phút qua của HDB" in result.missing


def test_a_missing_minute_table_is_as_missing(config, monkeypatch):
    import sqlite3

    _members(config, "HDB")
    monkeypatch.setattr(scan, "stop_of", lambda *a: 19_600)
    _store(config, _row("HDB", price=19_600))
    with sqlite3.connect(config["market_db_path"]) as conn:
        conn.execute("DROP TABLE IF EXISTS stream_1m")
    Rest(monkeypatch)

    result = _scan(config, _book(0, HDB=10))

    assert result.quotes["HDB"]["source"] == "websocket" and result.missing == LINE


@pytest.mark.parametrize("clock", [(9, 48), (10, 30), (13, 30), (14, 45)])
def test_a_stream_that_stopped_early_is_named_as_missing(clock):
    """AC-38: minutes end at 09:20, far more than the allowed delay ago, so selling cannot be computed."""
    assert _alerts(_minutes("09:15", "09:20"), now=_at(*clock)) == ([], LINE)


def test_a_slow_scan_merging_late_keeps_the_newer_line(config, monkeypatch):
    _members(config, "HDB")
    monkeypatch.setattr(scan, "stop_of", lambda *a: 100_000)
    daily.write_top(config, "VN30", DAY, "scans", {"runs": 1, "alerts": [], "last_at": "23:59", "missing": None})

    result = _scan(config, _book(0, HDB=10), table=lambda: {"HDB": {"price": 100_000, "in_basket": True}})

    assert result.missing == LINE
    assert daily.read_day(config, "VN30", DAY)["scans"]["missing"] is None
