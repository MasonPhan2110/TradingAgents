"""Analysis saves validated data without taking the place of a collection."""

import sqlite3
from contextlib import closing
from datetime import datetime

import pytest

from tests.test_collect import EVENING, Tcbs, _bar, _rows, _run
from tests.test_collect_flow import TODAY, _full, _minute
from tradingagents import collect, rank
from tradingagents.dataflows.vendors import tcbs_market
from tradingagents.ui import views

pytestmark = pytest.mark.unit
PREVIOUS = "2026-11-03"


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setattr(rank, "hanoi_now", lambda: EVENING)
    return {"results_dir": str(tmp_path)}


def _download():
    client = collect.Client(get=_full(), sleep=lambda _: None)
    bars = collect.bars_page(client, "HDB", int(EVENING.timestamp()))
    board = tcbs_market.board(tickers=["HDB"], get=client.call)
    items = [
        collect.fetch_ticks(client, "HDB", TODAY, 250),
        collect.fetch_flow(client, "HDB", TODAY, 250),
        collect.fetch_month(client, "HDB", TODAY, EVENING),
        collect.summary_item("HDB", TODAY, board["rows"][0], board["trading_date"], 2, 250, EVENING),
        *(collect.fetch_deals(client, floor, TODAY, EVENING, []) for floor in tcbs_market.FLOORS),
    ]
    assert [item.requests for item in items] == [1, 4, 4, 0, 1, 1, 1]
    assert all(item.status == "ok" for item in items)
    assert [row[6] for row in items[0].rows] == ["BU", "BU"]
    return items, bars


@pytest.mark.parametrize("prior", [False, True])
def test_analysis_does_not_appear_in_ui_until_collect_adopts_it(config, monkeypatch, prior):
    class Clock(datetime):
        at = EVENING.replace(hour=16).astimezone().replace(tzinfo=None)

        @classmethod
        def now(cls):
            return cls.at

    monkeypatch.setattr(collect, "datetime", Clock)
    # As collect writes it: this machine's time, without an offset.
    prior_at = EVENING.replace(hour=15, minute=10).astimezone().replace(tzinfo=None).isoformat()
    if prior:
        with closing(collect.connect(config)) as conn, conn:
            conn.execute("INSERT INTO collect_runs VALUES ('FPT', ?, 'ticks', 'ok', 1, 1, NULL, ?)",
                         (PREVIOUS, prior_at))

    items, bars = _download()
    assert collect.keep(config, items, bars) == {(item.name, item.kind): "ok" for item in items}

    def check_views(last, task_at, activity):
        assert views.status(config, None, EVENING)["collect"] == last
        tasks = views.tasks(config, "VN30", None, EVENING)
        assert next(task for task in tasks["tasks"] if task["id"] == "collect")["at"] == task_at
        assert tasks["activity"] == activity

    check_views({"day": PREVIOUS, "at": prior_at} if prior else None, views._local(prior_at).isoformat() if prior else None,
                [{"at": "15:10", "kind": "collect", "symbols": 1}] if prior else [])

    Clock.at = EVENING.replace(hour=17).astimezone().replace(tzinfo=None)
    tcbs = _full()
    result = _run(config, tcbs)
    assert [path for path, _ in tcbs.calls] == ["/nyx/v2/stock/bars"]
    assert result.statuses == {"already": ["HDB"]}
    assert result.new_statuses == {
        "flow_15m": {"already": ["HDB"]},
        "flow_ratio_1d": {"already": ["HDB"]},
        "day_summary": {"already": ["HDB"]},
        "put_through": {"already": list(tcbs_market.FLOORS)},
    }
    at = Clock.at.isoformat(timespec="seconds")
    check_views({"day": TODAY, "at": at}, views._local(at).isoformat(),
                [{"at": "17:30", "kind": "collect", "symbols": 2 if prior else 1}])
    recorded = _rows(config, f"SELECT symbol, kind, detail, at FROM collect_runs WHERE day = '{TODAY}'")
    assert {(name, kind): (detail, when) for name, kind, detail, when in recorded} == {
        (item.name, item.kind): (item.detail, at) for item in items
    }


def test_keep_only_improves_records_and_preserves_ratio_rows(config):
    item = collect.Item
    tick = ("HDB", TODAY, 0, "09:15", 21800, 100, "SD", None, None)
    ratio = ("HDB", PREVIOUS, "all", 0.6, 0.4, 1.5, "bsa-month")
    month = item("HDB", TODAY, "flow_ratio_1d", "ok", "", [ratio], 4)
    ticks = item("HDB", TODAY, "ticks", "ok", "", [tick], 1)
    collect.keep(config, [month, ticks])
    with closing(collect.connect(config)) as conn:
        assert collect.collect_month(conn, None, "HDB", TODAY, EVENING) == ("already", 0)
        assert collect.collect_ticks(conn, None, "HDB", TODAY, 100) == ("already", 0)
    before = _rows(config, "SELECT * FROM collect_runs ORDER BY kind")

    other_ratio = ("HDB", TODAY, *ratio[2:])
    changed_ratio = (*ratio[:3], 0.5, 0.5, 1.0, ratio[-1])
    changed_tick = (*tick[:5], 200, *tick[6:])
    kept = collect.keep(config, [
        item("HDB", TODAY, "flow_ratio_1d", "ok", "retry", [changed_ratio, other_ratio], 4),
        item("HDB", TODAY, "ticks", "ok", "retry", [changed_tick], 1),
    ])
    assert kept == {("HDB", "flow_ratio_1d"): "ok", ("HDB", "ticks"): "ok"}
    collect.keep(config, [item("HDB", TODAY, "ticks", "mismatch", "retry", [], 1)])
    assert _rows(config, "SELECT * FROM collect_runs ORDER BY kind") == before
    assert _rows(config, "SELECT * FROM ticks") == [tick]
    assert _rows(config, "SELECT * FROM flow_ratio_1d ORDER BY day") == [ratio, other_ratio]


def test_keep_records_rejected_checks_and_never_writes_their_rows(config):
    client = collect.Client(get=_full(), sleep=lambda _: None)
    ticks = collect.fetch_ticks(client, "HDB", TODAY, 500)
    deals = collect.fetch_deals(client, next(iter(tcbs_market.FLOORS)), PREVIOUS, EVENING, [])
    assert (ticks.status, deals.status) == ("mismatch", "undated")
    assert not ticks.rows and not deals.rows
    ticks.rows.append(("HDB", TODAY, 0, "09:15", 21800, 100, "", None, None))
    deals.rows.append((deals.name, PREVIOUS, 0, "HDB", 21800, 100, None, "14:05", None))
    assert collect.keep(config, [ticks, deals]) == {
        ("HDB", "ticks"): "mismatch", (deals.name, "put_through"): "undated"
    }
    assert _rows(config, "SELECT * FROM ticks") == []
    assert _rows(config, "SELECT * FROM put_through") == []
    assert _rows(config, "SELECT status FROM collect_runs ORDER BY kind") == [("undated",), ("mismatch",)]
    valid_ticks = collect.fetch_ticks(client, "HDB", TODAY, 250)
    assert collect.keep(config, [valid_ticks]) == {("HDB", "ticks"): "ok"}
    assert _rows(config, "SELECT side FROM ticks") == [("BU",), ("BU",)]


@pytest.mark.parametrize("bad_day, expected", [(PREVIOUS, "mismatch"), (None, "undated")])
def test_keep_rejects_unproven_flow_and_board_but_saves_valid_ticks(config, bad_day, expected):
    tcbs = _full()
    window = _minute(day=bad_day) if bad_day else {"t": "09:15", "bu": 60, "sd": 40}
    tcbs.flow["HDB", "all"] = [window]
    client = collect.Client(get=tcbs, sleep=lambda _: None)
    board = tcbs_market.board(tickers=["HDB"], get=client.call)
    items = [
        collect.fetch_flow(client, "HDB", TODAY, 250),
        collect.summary_item("HDB", TODAY, board["rows"][0], bad_day, 2, 250, EVENING),
        collect.fetch_ticks(client, "HDB", TODAY, 250),
    ]
    assert [(item.kind, item.status) for item in items] == [
        ("flow_15m", expected), ("day_summary", expected), ("ticks", "ok")
    ]
    assert all(not item.rows for item in items[:2])
    collect.keep(config, items)
    assert _rows(config, "SELECT * FROM flow_15m") == []
    assert _rows(config, "SELECT * FROM day_summary") == []
    assert _rows(config, "SELECT kind, status, rows FROM collect_runs ORDER BY kind") == [
        ("day_summary", expected, 0), ("flow_15m", expected, 0), ("ticks", "ok", 2)
    ]
    assert _rows(config, "SELECT side FROM ticks") == [("BU",), ("BU",)]


def test_keep_preserves_partial_flow_until_a_strict_improvement(config):
    tcbs = _full()
    del tcbs.flow["HDB", "wolf"]
    client = collect.Client(get=tcbs, sleep=lambda _: None)
    partial = collect.fetch_flow(client, "HDB", TODAY, 250)
    assert partial.status == "partial"
    collect.keep(config, [partial])
    before = _rows(config, "SELECT * FROM collect_runs")
    rows = _rows(config, "SELECT * FROM flow_15m ORDER BY investor_group, time")

    tcbs.flow["HDB", "sheep"] = [_minute(buy=80)]
    equal = collect.fetch_flow(client, "HDB", TODAY, 250)
    worse = collect.fetch_flow(client, "HDB", TODAY, 50)
    assert (equal.status, worse.status) == ("partial", "mismatch")
    assert equal.rows != partial.rows
    for item in (equal, worse):
        assert collect.keep(config, [item]) == {("HDB", "flow_15m"): "partial"}
        assert _rows(config, "SELECT * FROM collect_runs") == before
        assert _rows(config, "SELECT * FROM flow_15m ORDER BY investor_group, time") == rows

    tcbs.flow["HDB", "wolf"] = [_minute()]
    improved = collect.fetch_flow(client, "HDB", TODAY, 250)
    assert collect.keep(config, [improved]) == {("HDB", "flow_15m"): "ok"}
    assert _rows(config, "SELECT count(*) FROM flow_15m") == [(4,)]


def test_keep_rolls_back_all_writes_on_a_bad_item(config):
    items, bars = _download()
    collect.keep(config, [])
    items[1].rows.append(("missing columns",))
    with pytest.raises(sqlite3.Error):
        collect.keep(config, items, bars)
    for table in ("collect_runs", "ticks", "flow_15m", "bars_1m"):
        assert _rows(config, f"SELECT * FROM {table}") == []


def test_disconnected_analysis_bars_leave_collect_able_to_fill_the_gap(config, monkeypatch):
    monkeypatch.setattr(collect, "BARS_PER_CALL", 1)
    tcbs = Tcbs({"HDB": [_bar(f"2026-11-04T02:{minute}:00Z") for minute in (15, 16, 17, 18)]})
    client = collect.Client(get=tcbs, sleep=lambda _: None)
    first = collect.bars_page(client, "HDB", int(EVENING.replace(hour=9, minute=15).timestamp()))
    last = collect.bars_page(client, "HDB", int(EVENING.timestamp()))

    collect.keep(config, [], first)
    collect.keep(config, [], last)
    assert _rows(config, "SELECT ts FROM bars_1m") == [(f"{TODAY} 09:15",)]
    assert _run(config, tcbs).bars_added == 3
    assert _rows(config, "SELECT ts FROM bars_1m ORDER BY ts") == [
        (f"{TODAY} 09:{minute}",) for minute in (15, 16, 17, 18)
    ]


def test_keep_adds_connected_bars_without_replacing_stored_bars(config):
    tcbs = _full()
    client = collect.Client(get=tcbs, sleep=lambda _: None)
    bars = collect.bars_page(client, "HDB", int(EVENING.timestamp()))
    collect.keep(config, [], bars[:1])
    collect.keep(config, [], [(*bars[0][:-1], 999), bars[1]])
    assert _rows(config, "SELECT volume FROM bars_1m ORDER BY ts") == [(150,), (100,)]
