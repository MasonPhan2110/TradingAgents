from dataclasses import replace
from datetime import datetime
from types import SimpleNamespace

import pytest

from tests.test_ui_views import DAY, IN_SESSION, _live, _records
from tradingagents import rank
from tradingagents.ui import fastbeat, views
from tradingagents.ui.held_alerts import Held


@pytest.fixture
def config(tmp_path):
    return {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}


def _fast():
    return fastbeat.FastState.empty(DAY)


def test_views_use_today_fast_prices_and_read_times(config):
    _records(config)
    loop = _live(config)
    fast = replace(_fast(),
                   readings={"TCB": fastbeat.Reading(21_800, 21_650, 22_900, 20_000,
                                                       datetime(2026, 11, 9, 9, 59, tzinfo=rank.HANOI),
                                                       "websocket")},
                   indices={"VNINDEX": fastbeat.IndexReading(1_735, 1_725.36, 0.0056, DAY,
                                                               datetime(2026, 11, 9, 9, 59, tzinfo=rank.HANOI),
                                                               "websocket")},
                   served_listings=frozenset({"TCB"}), served_indices=frozenset({"VNINDEX"}))
    state = replace(loop.state, fast=fast)

    overview = views.overview(config, "VN30", loop, IN_SESSION, state=state)
    tile = next(t for t in overview["tiles"] if t["symbol"] == "TCB")
    account = views.account(config, "VN30", loop, IN_SESSION, state=state)
    row = next(r for r in account["rows"] if r["symbol"] == "TCB")
    assert tile["price"] == row["price"] == 21_800
    assert tile["as_of"] == row["as_of"] == "2026-11-09 09:59"
    assert tile["served"] and row["served"]
    assert overview["indices"]["VNINDEX"] == {
        **overview["indices"]["VNINDEX"], "last": 1_735, "as_of": "2026-11-09 09:59", "served": True}

    chart = views.chart(config, "VN30", "TCB", loop, IN_SESSION, state=state)
    assert chart["tile"]["price"] == 21_800
    assert chart["tile"]["as_of"] == "2026-11-09 09:59"


def test_fast_alerts_are_active_and_report_whether_condition_still_holds(config):
    _records(config)
    loop = _live(config)
    held = Held("watch", "TCB", "stop", "giữ", IN_SESSION, holds=False, last_read=IN_SESSION)
    fast = replace(_fast(), alerts={("TCB", "stop"): held},
                   readings={"TCB": fastbeat.Reading(21_800, 21_650, 22_900, 20_000, IN_SESSION, "websocket")},
                   served_listings=frozenset({"TCB"}))
    state = replace(loop.state, fast=fast)
    alerts = views.overview(config, "VN30", loop, IN_SESSION, state=state)["alerts"]
    alert = next(a for a in alerts if a["symbol"] == "TCB" and a["kind"] == "stop")
    assert alert["active"] is True and alert["holds"] is False


def test_scan_status_describes_fast_service_counts(config):
    loop = _live(config)
    fast = replace(_fast(), last_good=IN_SESSION,
                   readings={"TCB": fastbeat.Reading(1, 1, 2, 0, IN_SESSION, "websocket")},
                   indices={"VNINDEX": fastbeat.IndexReading(1, 1, 0, DAY, IN_SESSION, "websocket")},
                   basis=SimpleNamespace(symbols=["TCB", "HDB"], held={"TCB": {}}, watch=None))
    state = replace(loop.state, fast=fast)
    result = views.scan_status(loop, IN_SESSION, state)
    assert result["fast"] == {"running": True, "at": "10:00", "listings": {"served": 1, "total": 2},
                               "indices": {"served": 1, "total": 2}}
