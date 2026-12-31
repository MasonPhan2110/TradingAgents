from datetime import datetime, timedelta

from tradingagents import scan
from tradingagents.ui import held_alerts

NOW = datetime(2026, 12, 31, 9, 30)


def alert(kind="stop", level="watch", symbol="HDB"):
    return scan.Alert(level, symbol, kind, f"{kind}-{level}")


def beat(state, found, at, read=("HDB",)):
    return held_alerts.observe(state, found, read, at, {"no_quote", "sell_pressure", "bid_dry", "foreign_sell"})


def test_condition_is_held_until_two_minutes_of_consecutive_calm():
    state = beat({}, [alert()], NOW)
    for seconds in range(5, 120, 5):
        state = beat(state, [], NOW + timedelta(seconds=seconds))
    assert ("HDB", "stop") in state
    state = beat(state, [], NOW + timedelta(seconds=125))
    assert ("HDB", "stop") not in state


def test_true_reading_restarts_calm_and_same_kind_uses_one_highest_level():
    state = beat({}, [alert(level="watch")], NOW)
    state = beat(state, [alert(level="action")], NOW + timedelta(seconds=5))
    assert state[("HDB", "stop")].level == "action"
    state = beat(state, [alert(level="watch")], NOW + timedelta(seconds=10))
    assert state[("HDB", "stop")].level == "action"
    for seconds in range(15, 135, 5):
        state = beat(state, [alert(level="watch")], NOW + timedelta(seconds=seconds))
    assert state[("HDB", "stop")].level == "watch"


def test_fast_read_does_not_add_slow_only_or_no_quote_and_read_removes_no_quote():
    state = beat({}, [alert("no_quote")], NOW)
    assert state == {}
    state = held_alerts.settle({}, [alert("sell_pressure"), alert("no_quote")], {"HDB"}, set(), NOW, {"sell_pressure"})
    assert ("HDB", "sell_pressure") in state
    state = beat(state, [], NOW + timedelta(seconds=5))
    assert ("HDB", "sell_pressure") in state
    state = beat(state, [], NOW + timedelta(seconds=10))
    assert ("HDB", "sell_pressure") in state


def test_unserved_read_does_not_count_as_calm_and_slow_settle_replaces_fallback():
    state = beat({}, [alert()], NOW)
    state = beat(state, [], NOW + timedelta(seconds=5), read=())
    state = beat(state, [], NOW + timedelta(seconds=130))
    assert ("HDB", "stop") in state
    state = held_alerts.settle(state, [alert("floor", "action")], {"HDB"}, set(), NOW + timedelta(seconds=135), set())
    assert set(state) == {("HDB", "floor")}


def test_slow_result_older_than_fast_read_does_not_replace_served_alert():
    state = beat({}, [alert(level="action")], NOW + timedelta(seconds=30))
    state = held_alerts.settle(state, [alert(level="watch")], {"HDB"}, {"HDB"}, NOW, set())
    assert state[("HDB", "stop")].level == "action"


def test_hold_buys_requires_two_minutes_above_stop():
    state = held_alerts.hold_buys({}, {"HDB": 99}, {"HDB": 100}, NOW)
    assert ("HDB", "buy_under_stop") in state
    for seconds in range(5, 120, 5):
        state = held_alerts.hold_buys(state, {"HDB": 101}, {"HDB": 100}, NOW + timedelta(seconds=seconds))
    assert ("HDB", "buy_under_stop") in state
    state = held_alerts.hold_buys(state, {"HDB": 101}, {"HDB": 100}, NOW + timedelta(seconds=125))
    assert ("HDB", "buy_under_stop") not in state
