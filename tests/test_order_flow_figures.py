"""Stored order flow figures, with a scratch market database and no requests."""

import json
import sqlite3
from datetime import date, datetime, timedelta

import pytest

from tradingagents import collect, market_stream, rank
from tradingagents.dataflows.errors import NoMarketDataError, VendorUnavailableError


@pytest.fixture
def store(tmp_path):
    config = {"market_db_path": str(tmp_path / "market.db")}
    conn = collect.connect(config)
    conn.executescript(market_stream.SCHEMA)
    try:
        yield config, conn
    finally:
        conn.close()


def insert(conn, table, day, symbol="FPT", **values):
    columns = {"day": day, "symbol": symbol, **values}
    values_sql = ", ".join(f":{column}" for column in columns)
    with conn:
        conn.execute(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({values_sql})", columns)


def window(conn, day, buy, sell, time="09:15:00", group="all"):
    insert(conn, "flow_15m", day, investor_group=group, time=time, buy_volume=buy, sell_volume=sell)


def build(config, day="2026-11-06", clock="2026-11-06T10:19:00", **kwargs):
    from tradingagents.dataflows.order_flow import build

    return build("FPT.VN", day, config=config, now=datetime.fromisoformat(clock).replace(tzinfo=rank.HANOI), **kwargs)


def test_active_uses_window_volumes_and_marks_only_the_current_window(store):
    config, conn = store
    window(conn, "2026-11-06", 300, 400, "10:15:00")
    window(conn, "2026-11-06", 100, 200)
    window(conn, "2026-11-06", 7_000, 1, group="shark")
    window(conn, "2026-11-05", 2_000, 100, "09:30:00")
    day = build(config)["active"]["day"]
    assert day == {"day": "2026-11-06", "source": "bsa-ext", "buy_volume": 400, "sell_volume": 600,
                       "net_volume": -200, "buy_ratio": 0.4}
    result = build(config)
    assert result["provisional"] is True
    assert [(row["time"], row["unfinished"]) for row in result["intraday"]["windows"]] == [
        ("09:15:00", False), ("10:15:00", True),
    ]
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize(("clock", "unfinished"), [
    ("10:14:59", [True, False]),
    ("10:15:00", [False, True]),
    ("10:30:00", [False, False]),
    ("15:00:00", [False, False]),
])
def test_intraday_flags_the_quarter_hour_containing_the_clock(store, clock, unfinished):
    config, conn = store
    window(conn, "2026-11-06", 10, 0, "10:15:00")
    window(conn, "2026-11-06", 0, 20, "10:00:00")
    windows = build(config, clock=f"2026-11-06T{clock}")["intraday"]["windows"]
    assert [(row["time"], row["net_volume"], row["buy_ratio"]) for row in windows] == [
        ("10:00:00", -20, 0), ("10:15:00", 10, 1),
    ]
    assert [row["unfinished"] for row in windows] == unfinished


def test_closed_ratios_and_group_nets_use_global_sessions(store):
    config, conn = store
    window(conn, "2026-11-02", 900, 100)
    window(conn, "2026-11-02", 70, 30, group="sheep")
    insert(conn, "flow_ratio_1d", "2026-11-02", investor_group="all", buy_ratio=0.1)
    insert(conn, "flow_ratio_1d", "2026-11-03", investor_group="all", buy_ratio=0.3)
    insert(conn, "flow_ratio_1d", "2026-11-03", investor_group="wolf", buy_ratio=0.7)
    insert(conn, "bars_1m", "2026-11-04", "VCB", ts="2026-11-04T09:16")
    window(conn, "2026-11-05", None, 50)
    insert(conn, "flow_ratio_1d", "2026-11-05", investor_group="all", buy_ratio=0.6)
    window(conn, "2026-11-06", 0, 0)
    window(conn, "2026-11-06", 10, 20, group="sheep")
    window(conn, "2026-11-09", 1, 0)

    result = build(config)
    assert result["active"]["day"]["buy_ratio"] is None
    for key, wanted in [("avg_5", 5), ("avg_20", 20)]:
        avg = result["active"][key]
        assert avg["buy_ratio"] == pytest.approx(0.6)
        assert (avg["sessions"], avg["wanted"], avg["missing"]) == (3, wanted, 1)
        assert (avg["first_day"], avg["last_day"]) == ("2026-11-02", "2026-11-05")
        assert {"bsa-ext", "bsa-month"} <= set(avg["source"].split(" + "))
    assert result["groups"]["sheep"]["net_volume"] == -10
    assert result["groups"]["sheep"]["net_5"]["net_volume"] == 40
    assert result["groups"]["sheep"]["net_5"]["sessions"] == 1
    assert isinstance(result["groups"]["wolf"]["net_5"]["missing"], str)

    result = build(config, clock="2026-11-06T15:00:00")
    assert result["provisional"] is False
    assert result["active"]["avg_5"]["missing"] == 2
    assert result["groups"]["sheep"]["net_5"]["net_volume"] == 30
    assert result["groups"]["sheep"]["net_5"]["sessions"] == 2


def test_foreign_keeps_partial_day_and_last_room_with_own_date(store):
    config, conn = store
    insert(conn, "day_summary", "2026-10-30", foreign_buy=0, foreign_sell=40, foreign_room=90)
    insert(conn, "day_summary", "2026-11-04", foreign_buy=90, foreign_sell=10, foreign_room=-10)
    insert(conn, "day_summary", "2026-11-05", foreign_buy=80, foreign_room=0)
    insert(conn, "day_summary", "2026-11-06", foreign_sell=50)
    insert(conn, "day_summary", "2026-11-09", foreign_buy=1, foreign_sell=0, foreign_room=40)

    foreign = build(config)["foreign"]
    assert (foreign["buy_volume"], foreign["sell_volume"], foreign["net_volume"]) == (None, 50, None)
    assert foreign["net_5"]["net_volume"] == foreign["net_20"]["net_volume"] == 40
    assert (foreign["net_5"]["sessions"], foreign["net_5"]["missing"]) == (2, 1)
    assert [(row["day"], row["net_volume"]) for row in foreign["sessions"]] == [
        ("2026-10-30", -40), ("2026-11-04", 80),
    ]
    assert foreign["room"]["volume"] == 0
    assert foreign["room"]["day"] == "2026-11-05"
    assert build(config, day="2026-11-04")["foreign"]["room"]["volume"] == -10


def test_foreign_lookbacks_keep_a_known_zero_and_room_older_than_twenty_sessions(store):
    config, conn = store
    today = date(2026, 11, 6)
    days = [(today - timedelta(days=offset)).isoformat() for offset in range(23)]
    for day in days:
        insert(conn, "bars_1m", day, "VCB", ts=f"{day}T09:15")
    insert(conn, "day_summary", days[1], foreign_buy=0, foreign_sell=0)
    insert(conn, "day_summary", days[5], foreign_buy=5, foreign_sell=25)
    insert(conn, "day_summary", days[20], foreign_buy=75, foreign_sell=25)
    insert(conn, "day_summary", days[21], foreign_buy=250, foreign_sell=50)
    insert(conn, "day_summary", days[22], foreign_room=-25)

    foreign = build(config)["foreign"]
    assert foreign["net_5"] == {"net_volume": -20, "sessions": 2, "wanted": 5, "missing": 3,
                                    "first_day": days[5], "last_day": days[1], "source": "day_summary"}
    assert foreign["net_20"] == {"net_volume": 30, "sessions": 3, "wanted": 20, "missing": 17,
                                     "first_day": days[20], "last_day": days[1], "source": "day_summary"}
    assert foreign["room"] == {"day": days[22], "volume": -25, "source": "day_summary"}


def test_foreign_reports_missing_nets_when_no_closed_session_has_both_sides(store):
    config, conn = store
    insert(conn, "day_summary", "2026-11-04", foreign_buy=25)
    insert(conn, "day_summary", "2026-11-05", foreign_sell=20, foreign_room=0)
    insert(conn, "day_summary", "2026-11-06", foreign_buy=100, foreign_sell=50)

    foreign = build(config)["foreign"]
    assert foreign["net_volume"] == 50
    assert foreign["sessions"] == []
    assert foreign["room"] == {"day": "2026-11-05", "volume": 0, "source": "day_summary"}
    for wanted in (5, 20):
        assert foreign[f"net_{wanted}"]["missing"]


@pytest.mark.parametrize(("clock", "sessions", "ratio", "group_net", "foreign_net"), [
    ("14:59:59", 1, 0.25, -20, -30),
    ("15:00:00", 2, 0.5, 20, 20),
])
def test_all_lookbacks_include_today_only_from_the_close(store, clock, sessions, ratio, group_net, foreign_net):
    config, conn = store
    for day, buy, sell, foreign_buy, foreign_sell in [
        ("2026-11-05", 10, 30, 5, 35), ("2026-11-06", 60, 20, 60, 10),
    ]:
        window(conn, day, buy, sell)
        window(conn, day, buy, sell, group="sheep")
        insert(conn, "day_summary", day, foreign_buy=foreign_buy, foreign_sell=foreign_sell)
    result = build(config, clock=f"2026-11-06T{clock}")
    assert result["active"]["day"]["buy_ratio"] == 0.75
    assert result["groups"]["sheep"]["net_volume"] == 40
    assert result["foreign"]["net_volume"] == 50
    for wanted in (5, 20):
        active = result["active"][f"avg_{wanted}"]
        group = result["groups"]["sheep"][f"net_{wanted}"]
        foreign = result["foreign"][f"net_{wanted}"]
        assert (active["buy_ratio"], group["net_volume"], foreign["net_volume"]) == (ratio, group_net, foreign_net)
        for figure in (active, group, foreign):
            assert (figure["sessions"], figure["wanted"], figure["missing"]) == (sessions, wanted, 0)
            assert figure["last_day"] == ("2026-11-05" if sessions == 1 else "2026-11-06")


def test_each_group_counts_only_real_volumes_within_both_lookbacks(store):
    config, conn = store
    days = ["2026-11-06", "2026-11-05", "2026-11-04", "2026-11-03",
            "2026-11-02", "2026-10-30", "2026-10-29"]
    for i, day in enumerate(days):
        window(conn, day, 500, 200)
        for group, multiplier in [("sheep", 1), ("wolf", 2), ("shark", -1)]:
            insert(conn, "flow_ratio_1d", day, investor_group=group, buy_ratio=0.9)
            if i == 2:
                window(conn, day, None, 40, group=group)
            elif i != 4:
                window(conn, day, 100 + multiplier * (i + 1), 100, group=group)

    groups = build(config)["groups"]
    for group, multiplier in [("sheep", 1), ("wolf", 2), ("shark", -1)]:
        assert groups[group]["net_volume"] == multiplier
        assert groups[group]["net_5"] == {"net_volume": 12 * multiplier, "sessions": 3, "wanted": 5, "missing": 2,
                                              "first_day": days[5], "last_day": days[1], "source": "bsa-ext"}
        assert groups[group]["net_20"] == {"net_volume": 19 * multiplier, "sessions": 4, "wanted": 20, "missing": 2,
                                               "first_day": days[6], "last_day": days[1], "source": "bsa-ext"}


def test_groups_are_missing_when_the_store_has_only_monthly_ratios(store):
    config, conn = store
    for group in ("all", "sheep", "wolf", "shark"):
        insert(conn, "flow_ratio_1d", "2026-11-05", investor_group=group, buy_ratio=0.5)

    result = build(config)
    assert result["active"]["avg_5"]["buy_ratio"] == 0.5
    assert result["groups"]["missing"]


def test_closed_stream_volumes_take_precedence_over_monthly_ratio(store):
    config, conn = store
    window(conn, "2026-11-06", 10, 10)
    insert(conn, "stream_1m", "2026-11-05", time="09:15", volume=100, buy_volume=80, sell_volume=20)
    insert(conn, "stream_1m", "2026-11-04", time="09:15", volume=50, buy_volume=20, sell_volume=30)
    insert(conn, "flow_ratio_1d", "2026-11-05", investor_group="all", buy_ratio=0.2)

    active = build(config)["active"]
    for wanted in (5, 20):
        average = active[f"avg_{wanted}"]
        assert average.pop("buy_ratio") == pytest.approx(0.6)
        assert average == {"sessions": 2, "wanted": wanted, "missing": 0,
                               "first_day": "2026-11-04", "last_day": "2026-11-05", "source": "stream"}


def test_closed_ratio_uses_stream_when_only_investor_group_windows_are_stored(store):
    config, conn = store
    window(conn, "2026-11-06", 10, 10)
    window(conn, "2026-11-05", 5, 45, group="sheep")
    insert(conn, "stream_1m", "2026-11-05", time="09:15", volume=100, buy_volume=80, sell_volume=20)
    insert(conn, "flow_ratio_1d", "2026-11-05", investor_group="all", buy_ratio=0.2)

    active = build(config)["active"]
    for wanted in (5, 20):
        assert active[f"avg_{wanted}"] == {"buy_ratio": 0.8, "sessions": 1, "wanted": wanted, "missing": 0,
                                               "first_day": "2026-11-05", "last_day": "2026-11-05", "source": "stream"}


def test_stream_fallback_skips_lost_minutes_and_preserves_unknown_sides(store):
    config, conn = store
    for time, volume, buy, sell in [
        ("09:15", 30, 20, 10), ("09:16", None, 30, 70),
        ("09:17", 0, 0, 0), ("09:32", None, None, None),
        ("10:16", 40, None, 20),
    ]:
        insert(conn, "stream_1m", "2026-11-06", time=time, volume=volume, buy_volume=buy, sell_volume=sell)
    result = build(config, fetch=False)
    assert result["active"]["day"]["buy_volume"] is None
    assert result["active"]["day"]["sell_volume"] == 30
    assert result["active"]["day"]["minutes"] == result["intraday"]["minutes"] == 3
    assert result["active"]["day"]["source"] == result["intraday"]["source"] == "stream"
    assert [row["time"] for row in result["intraday"]["windows"]] == ["09:15:00", "10:15:00"]
    assert result["intraday"]["windows"][0]["buy_volume"] == 20
    assert result["intraday"]["windows"][1]["time"] == "10:15:00"
    assert result["intraday"]["windows"][1]["unfinished"] is True
    assert isinstance(result["groups"]["missing"], str)


def test_stream_fallback_leaves_groups_missing_even_with_older_group_rows(store):
    config, conn = store
    window(conn, "2026-11-05", 70, 30, group="sheep")
    insert(conn, "stream_1m", "2026-11-06", time="09:15", volume=100, buy_volume=80, sell_volume=20)

    result = build(config, fetch=False)
    assert result["active"]["day"]["source"] == result["intraday"]["source"] == "stream"
    assert result["active"]["day"]["buy_ratio"] == 0.8
    assert result["groups"].get("missing")


def test_past_uses_latest_global_date_without_substituting_listing_data(store):
    config, conn = store
    window(conn, "2026-11-04", 10, 10)
    insert(conn, "collect_runs", "2026-11-05", "VCB", kind="ticks", status="ok")
    insert(conn, "collect_runs", "2026-11-06", "VCB", kind="ticks", status="partial")
    window(conn, "2026-11-09", 20, 20)
    calls = []
    result = build(config, day="2026-11-07", clock="2026-11-09T10:19:00", get=lambda *args: calls.append(args))
    assert calls == []
    assert result["session_day"] == "2026-11-05"
    assert result["taken_at"] is None
    assert isinstance(result["active"]["day"]["missing"], str)
    assert result["active"]["avg_5"]["buy_ratio"] == 0.5
    assert "2026-11-09" not in json.dumps(result)


def test_the_twenty_session_range_does_not_reach_past_known_sessions(store):
    config, conn = store
    today = date(2026, 11, 6)
    for offset in range(24):
        session = (today - timedelta(days=offset)).isoformat()
        insert(conn, "bars_1m", session, "VCB", ts=f"{session}T09:15")
    for offset, ratio in [(1, 0.75), (20, 0.25), (21, 0.95)]:
        insert(conn, "flow_ratio_1d", (today - timedelta(days=offset)).isoformat(), investor_group="all", buy_ratio=ratio)

    result = build(config)
    assert result["active"]["avg_5"]["buy_ratio"] == 0.75
    avg = result["active"]["avg_20"]
    assert (avg["buy_ratio"], avg["sessions"], avg["missing"]) == (0.5, 2, 18)


def test_a_store_with_only_minute_bars_still_identifies_the_session(tmp_path):
    path = tmp_path / "old-market.db"
    conn = sqlite3.connect(path)
    conn.executescript("CREATE TABLE bars_1m (day TEXT, symbol TEXT); CREATE INDEX bars_1m_day ON bars_1m (day, symbol);")
    with conn:
        conn.execute("INSERT INTO bars_1m VALUES ('2026-11-05', 'VCB')")
    conn.close()

    result = build({"market_db_path": str(path)})
    assert result["session_day"] == "2026-11-05"
    assert isinstance(result["active"]["missing"], str)
    assert result["taken_at"].startswith("2026-11-06T10:19")


def test_foreign_symbols_are_rejected_before_opening_the_store(monkeypatch):
    from tradingagents.dataflows.order_flow import _code

    monkeypatch.setattr(sqlite3, "connect", lambda *args, **kwargs: pytest.fail("Unexpected database open"))
    for symbol in ("0700.HK", "AAPL", "NVDA", "VNINDEX", "^VN30", "VN30F1M", "41I1GB000", "BTC-USD"):
        with pytest.raises(NoMarketDataError):
            _code(symbol)
    assert [_code(symbol) for symbol in (" fpt.vn ", "SHB.HM", "HUT.HN", "VGI.UPCOM", "IBM", "E1VFVN30", "FUEVFVND")] == [
        "FPT", "SHB", "HUT", "VGI", "IBM", "E1VFVN30", "FUEVFVND",
    ]


def test_storage_error_stops_all_reads_after_one_read_only_open(store, monkeypatch):
    from tradingagents.dataflows.order_flow import _build

    config, conn = store
    window(conn, "2026-11-06", 20, 30)
    opens, queries = [], []
    connect = sqlite3.connect

    class BrokenReader(sqlite3.Connection):
        def execute(self, sql, params=()):
            queries.append(sql)
            raise sqlite3.OperationalError("database is locked")

    def open_once(path, **kwargs):
        opens.append((path, kwargs))
        return connect(path, factory=BrokenReader, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", open_once)
    result, error = _build("FPT", "2026-11-06", config=config)
    assert len(opens) == len(queries) == 1
    assert opens[0][0].endswith("?mode=ro")
    assert opens[0][1] == {"uri": True, "timeout": 1.0}
    assert isinstance(error, VendorUnavailableError)
    assert "read" in result["active"]["missing"]
