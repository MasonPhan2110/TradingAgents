"""The other cases of the faults found on the fast screens: the recorded close, what a held-back buy changes,
the one alert list behind every screen, and the time of the last good reading."""

from dataclasses import replace
from datetime import timedelta

import pytest

from tests.test_ui_views import DAY, IN_SESSION, _live, _records
from tests.test_ui_views_fast_criteria import CLOSE, _hdb, _with_fast, _World
from tradingagents import daily
from tradingagents.ui import fastbeat, views
from tradingagents.ui.held_alerts import Held


@pytest.fixture
def config(tmp_path):
    return {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}


def _evening(config, *, account=True):
    body = {"closes": {"VNINDEX": 1750.0, "VN30": 1860.0}}
    if account:
        body["account"] = {"cash": 403_969.0,
                           "positions": {"TCB": {"shares": 433.0, "price": 22_000, "cost": 22_909.0}}}
    daily.write_day(config, "VN30", DAY, "evening", body)
    daily.update_top(config, "VN30", DAY, "evening", lambda old: {**old, "written_at": f"{DAY}T15:30:00+07:00"})


def _beaten_before_the_close(config):
    world = _World(config)
    world.clock = CLOSE - timedelta(minutes=1)
    world.scan()
    world.price = 21_900
    world.beat()
    return world


@pytest.mark.unit
def test_the_chart_closes_at_the_last_price_read_until_the_close_is_recorded(config):
    world = _beaten_before_the_close(config)
    world.clock = CLOSE + timedelta(minutes=1)
    data = views.chart(config, "VN30", "TCB", world.loop, world.clock)
    assert data["tile"]["price"] == data["today"]["candle"]["c"] == 21_900

    _evening(config)
    world.clock = CLOSE + timedelta(minutes=45)
    data = views.chart(config, "VN30", "TCB", world.loop, world.clock)
    assert data["tile"]["price"] == data["today"]["candle"]["c"] == 22_000


@pytest.mark.unit
def test_a_record_without_the_account_holds_no_close_of_a_holding(config):
    world = _beaten_before_the_close(config)
    _evening(config, account=False)
    world.clock = CLOSE + timedelta(minutes=45)
    assert world.row()["price"] == world.tile()["price"] == 21_900


def _held(level, symbol, kind):
    return Held(level, symbol, kind, "giữ", IN_SESSION, last_read=IN_SESSION)


def _unwritten(level, symbol, kind):
    return {"at": IN_SESSION, "level": level, "symbol": symbol, "kind": kind, "message": "chưa ghi"}


@pytest.mark.unit
def test_an_alert_waiting_to_be_written_stays_listed_after_it_is_removed(config):
    _records(config)
    loop = _live(config)
    fast = replace(fastbeat.FastState.empty(DAY), unwritten={("HDB", "stop", "action"): _unwritten("action", "HDB", "stop")})
    state = replace(loop.state, fast=fast)

    alerts = views.overview(config, "VN30", loop, IN_SESSION, state=state)["alerts"]
    assert [(a["kind"], a["at"], a["active"]) for a in alerts][0] == ("stop", "10:00", False)
    assert _hdb(config, loop, state)["alert"] is True
    chart = views.chart(config, "VN30", "HDB", loop, IN_SESSION, state=state)["alerts"]
    assert [(a["kind"], a["at"]) for a in chart] == [("in_zone", "09:58"), ("stop", "10:00")]
    loop.state = state
    activity = views.tasks(config, "VN30", loop, IN_SESSION)["activity"]
    assert [e["at"] for e in activity if e["kind"] == "alert"] == ["10:00", "09:58", "09:56"]


@pytest.mark.unit
def test_an_alert_held_and_waiting_to_be_written_is_listed_once(config):
    _records(config)
    loop = _live(config)
    fast = replace(fastbeat.FastState.empty(DAY), alerts={("HDB", "stop"): _held("action", "HDB", "stop")},
                   unwritten={("HDB", "stop", "action"): _unwritten("action", "HDB", "stop")})
    alerts = views.overview(config, "VN30", loop, IN_SESSION, state=replace(loop.state, fast=fast))["alerts"]
    assert [(a["at"], a["active"]) for a in alerts if a["kind"] == "stop"] == [("10:00", True)]


@pytest.mark.unit
@pytest.mark.parametrize("review", ["sell", "trim"])
def test_a_held_back_buy_leaves_a_sale_as_it_is(config, review):
    held = Held("watch", "HDB", "buy_under_stop", "dưới", IN_SESSION, last_read=IN_SESSION)
    loop, state = _with_fast(config, price=22_450, buys_held={("HDB", "buy_under_stop"): held})
    state.book["accounts"][0]["holdings"].append(
        {"symbol": "HDB", "stock": True, "quantity": 500.0, "available": 500.0, "settling": 0.0,
         "avgPrice": 21_806.0, "currentPrice": 22_450.0})
    daily.write_day(config, "VN30", DAY, "morning",
                    {"holdings_review": {"positions": [{"symbol": "HDB", "action": review}]}})
    before, after = _hdb(config, loop, replace(state, fast=None)), _hdb(config, loop, state)
    assert before["todo"] == review
    assert (after["todo"], after["waiting_for"]) == (before["todo"], before["waiting_for"])


@pytest.mark.unit
@pytest.mark.parametrize("stale", [False, True])
def test_the_last_good_reading_is_the_time_the_fresh_rows_were_read(config, stale):
    """Rows over 60 seconds old are not a reading; a fresh one is dated by its board, not by the beat."""
    world = _World(config)
    world.scan()
    world.beat()
    board = (IN_SESSION + timedelta(seconds=5)).isoformat()

    def old_rows(db, symbols, now=None, timeout=0.5):
        listings, indices = world.read_live(db, symbols, now, timeout)
        age = 61 if stale else 50
        return tuple({s: {**row, "age": age, "board_at": board} for s, row in rows.items()}
                     for rows in (listings, indices))

    world.loop._read_live = old_rows
    world.beat(300)
    assert world.loop.state.fast.last_good == IN_SESSION + timedelta(seconds=5)


def _lost(world):
    world.loop._read_live = lambda *a, **k: ({}, {})
    world.beat()


def _index(world, code="VNINDEX"):
    value = world.overview()["indices"][code]
    return value["last"], value["as_of"], value["served"]


@pytest.mark.unit
def test_an_index_on_the_fallback_keeps_its_own_read_time_until_a_scan_reads_a_newer_value(config):
    world = _World(config)
    world.scan()
    world.index = 1_742.0
    world.beat()
    _lost(world)
    assert _index(world) == (1_742.0, f"{DAY} 10:00", False)
    assert _index(world, "VN30") == (1_842.0, f"{DAY} 10:00", False)

    world.clock += timedelta(minutes=2)
    world.scan()
    assert _index(world) == (1_730.0, f"{DAY} 10:02", False)


@pytest.mark.unit
def test_an_index_lost_before_the_close_keeps_its_value_after_it(config):
    world = _World(config)
    world.clock = CLOSE - timedelta(minutes=1)
    world.scan()
    world.index = 1_742.0
    world.beat()
    _lost(world)
    before = _index(world)
    world.clock = CLOSE + timedelta(minutes=1)
    assert _index(world) == before == (1_742.0, f"{DAY} 14:59", False)

    _evening(config)
    world.clock = CLOSE + timedelta(minutes=45)
    assert _index(world)[0] == 1_750.0


@pytest.mark.unit
def test_the_indices_read_by_the_beat_show_when_the_scan_read_none(config):
    """Neither a journal without indices nor the evening closes before it hide the fresh values."""
    world = _World(config)
    daily.write_day(config, "VN30", "2026-11-06", "evening", {"closes": {"VNINDEX": 1725.36, "VN30": 1846.39}})
    daily.update_top(config, "VN30", "2026-11-06", "evening",
                     lambda old: {**old, "written_at": "2026-11-06T15:30:00+07:00"})
    world.scan()
    daily.update_top(config, "VN30", DAY, "scans", lambda old: {k: v for k, v in old.items() if k != "indices"})
    world.index = 1_742.0
    world.beat()
    assert _index(world) == (1_742.0, f"{DAY} 10:00", True)
