from datetime import datetime, timedelta

import pytest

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


def test_alert_keeps_first_seen_time_across_fast_slow_and_buy_reads():
    state = beat({}, [alert()], NOW)
    state = beat(state, [alert()], at(1))
    assert state[("HDB", "stop")].at == NOW

    state = held_alerts.settle(state, [alert()], {"HDB"}, set(), at(2), SLOW)
    assert state[("HDB", "stop")].at == NOW

    buys = held_alerts.hold_buys({}, {"HDB": 99}, {"HDB": 100}, NOW)
    buys = held_alerts.hold_buys(buys, {"HDB": 99}, {"HDB": 100}, at(3))
    assert buys[("HDB", "buy_under_stop")].at == NOW


SLOW = {"no_quote", "sell_pressure", "bid_dry", "foreign_sell"}


def test_slow_only_alert_of_a_served_listing_keeps_first_seen_time():
    found = [alert(kind="bid_dry")]
    state = held_alerts.settle({}, found, {"HDB"}, {"HDB"}, NOW, SLOW)
    state = held_alerts.settle(state, found, {"HDB"}, {"HDB"}, at(120), SLOW)
    assert state[("HDB", "bid_dry")].at == NOW


def test_served_but_uncovered_listing_keeps_slow_only_and_price_alerts():
    found = [alert(kind="sell_pressure", symbol="FPT"), alert(symbol="FPT")]
    state = held_alerts.settle({}, found, {"FPT"}, {"FPT"}, NOW, SLOW)
    assert held_alerts.settle(state, [], {"HDB"}, {"HDB", "FPT"}, at(120), SLOW) == state


def at(seconds):
    return NOW + timedelta(seconds=seconds)


def test_still_active_at_1m55_gone_at_2m5_and_one_true_reading_restarts():
    state = beat({}, [alert()], NOW)
    for seconds in range(5, 120, 5):
        state = beat(state, [], at(seconds))
    assert ("HDB", "stop") in state  # 1 min 55 s
    state = beat(state, [alert()], at(120))
    for seconds in range(125, 240, 5):
        state = beat(state, [], at(seconds))
    assert ("HDB", "stop") in state
    state = beat(state, [], at(245))
    assert state == {}


@pytest.mark.parametrize("kind,level,symbol", [
    ("stop", "watch", "HDB"), ("in_zone", "info", "HDB"), ("floor", "action", "HDB"),
    ("move", "watch", "HDB"), ("move", "action", "HDB"), ("cross_cut", "action", "VNINDEX"),
])
def test_ten_minutes_of_oscillation_raises_once_and_never_leaves(kind, level, symbol):
    state, raised = {}, 0
    for index, seconds in enumerate(range(0, 605, 5)):
        found = [alert(kind, level, symbol)] if index % 2 == 0 else []
        new = beat(state, found, at(seconds), read=(symbol,))
        raised += (symbol, kind) in new and (symbol, kind) not in state
        state = new
        assert (symbol, kind) in state
    assert raised == 1


def test_stop_becomes_action_at_the_first_beat_after_1415_without_a_price_change():
    def found(now):
        return scan.evaluate(None, {"HDB": {"shares": 100, "cost": 110}}, {"HDB": {"price": 99, "ref": 100}},
                             {}, {}, {"HDB": {"stop": 100}}, now)[1]

    before, after = datetime(2026, 12, 31, 14, 14, 55), datetime(2026, 12, 31, 14, 15)
    state = beat({}, found(before), before)
    assert state[("HDB", "stop")].level == "watch"
    state = beat(state, found(after), after)
    assert state[("HDB", "stop")].level == "action"


def test_lunch_gap_does_not_count_as_calm():
    state = beat({}, [alert()], datetime(2026, 12, 31, 11, 29, 50))
    state = beat(state, [], datetime(2026, 12, 31, 11, 29, 55))
    state = beat(state, [], datetime(2026, 12, 31, 13, 0))
    assert ("HDB", "stop") in state


def test_time_without_readings_does_not_count_after_leaving_the_fast_beat():
    state = beat({}, [alert()], NOW)
    for seconds in range(5, 120, 5):
        state = beat(state, [], at(seconds))  # 110 s of calm
    state = beat(state, [], at(120), read=())  # on the fallback
    state = beat(state, [], at(125))  # served again: 10 s without a reading are not calm
    assert ("HDB", "stop") in state


def test_no_quote_from_a_scan_goes_as_soon_as_a_beat_reads_a_price():
    state = held_alerts.settle({}, [alert("no_quote")], {"HDB"}, set(), NOW, SLOW)
    state = beat(state, [], at(5))
    assert ("HDB", "no_quote") not in state


def test_slow_scan_does_not_raise_no_quote_beside_a_served_price():
    state = held_alerts.settle({}, [alert("no_quote")], {"HDB"}, {"HDB"}, NOW, SLOW)
    assert ("HDB", "no_quote") not in state


@pytest.mark.parametrize("kind", ["sell_pressure", "bid_dry", "foreign_sell"])
def test_slow_only_alerts_change_with_a_scan_even_when_older_than_the_last_beat(kind):
    state = beat({}, [alert()], at(30))
    state = held_alerts.settle(state, [alert(), alert(kind)], {"HDB"}, {"HDB"}, NOW, SLOW)
    assert ("HDB", kind) in state
    state = beat(state, [alert(kind)], at(35))
    assert ("HDB", kind) in state


def test_a_missing_price_does_not_count_toward_unblocking_a_buy():
    state = held_alerts.hold_buys({}, {"HDB": 99}, {"HDB": 100}, NOW)
    for seconds in range(5, 135, 5):
        state = held_alerts.hold_buys(state, {}, {"HDB": 100}, at(seconds))
    assert ("HDB", "buy_under_stop") in state


def test_buy_crossing_the_stop_back_and_forth_stays_blocked():
    state = {}
    for index, seconds in enumerate(range(0, 605, 5)):
        state = held_alerts.hold_buys(state, {"HDB": 100 if index % 2 == 0 else 101}, {"HDB": 100}, at(seconds))
        assert ("HDB", "buy_under_stop") in state


def test_a_scan_does_not_restart_the_calm_of_other_served_listings():
    both = ("HDB", "FPT")
    state = beat({}, [alert(symbol="HDB"), alert(symbol="FPT")], NOW, read=both)
    for seconds in range(5, 125, 5):
        state = beat(state, [], at(seconds), read=both)
        if seconds == 60:
            state = held_alerts.settle(state, [], set(both), set(both), at(seconds), SLOW)
    state = beat(state, [], at(125), read=both)
    assert state == {}


def test_an_older_scan_does_not_replace_newer_reads_of_any_served_listing():
    both = ("HDB", "FPT")
    found = [alert(level="action", symbol=s) for s in both]
    state = beat({}, found, at(30), read=both)
    older = [alert("near_stop", symbol=s) for s in both]
    state = held_alerts.settle(state, older, set(both), set(both), NOW, SLOW)
    assert set(state) == {("HDB", "stop"), ("FPT", "stop")}


def test_an_older_scan_does_not_mark_a_newer_true_condition_as_no_longer_holding():
    state = beat({}, [alert()], at(30))
    state = held_alerts.settle(state, [], {"HDB"}, {"HDB"}, NOW, SLOW)
    assert state[("HDB", "stop")].holds is True


def test_a_beat_without_a_price_is_not_counted_toward_unblocking_a_buy():
    state = held_alerts.hold_buys({}, {"HDB": 99}, {"HDB": 100}, NOW)
    for seconds in range(5, 120, 5):
        state = held_alerts.hold_buys(state, {"HDB": 101}, {"HDB": 100}, at(seconds))
    state = held_alerts.hold_buys(state, {}, {"HDB": 100}, at(120))
    state = held_alerts.hold_buys(state, {"HDB": 101}, {"HDB": 100}, at(125))
    assert ("HDB", "buy_under_stop") in state


def test_hold_buys_requires_two_minutes_above_stop():
    state = held_alerts.hold_buys({}, {"HDB": 99}, {"HDB": 100}, NOW)
    assert ("HDB", "buy_under_stop") in state
    for seconds in range(5, 120, 5):
        state = held_alerts.hold_buys(state, {"HDB": 101}, {"HDB": 100}, NOW + timedelta(seconds=seconds))
    assert ("HDB", "buy_under_stop") in state
    state = held_alerts.hold_buys(state, {"HDB": 101}, {"HDB": 100}, NOW + timedelta(seconds=125))
    assert ("HDB", "buy_under_stop") not in state


def test_a_scan_for_one_listing_leaves_uncovered_served_alerts_unchanged():
    held = {
        ("FPT", "sell_pressure"): held_alerts.Held("watch", "FPT", "sell_pressure", "old flow", NOW),
        ("FPT", "stop"): held_alerts.Held("watch", "FPT", "stop", "old price", NOW),
    }
    result = held_alerts.settle(held, [], {"HDB"}, {"HDB", "FPT"}, NOW + timedelta(minutes=2), SLOW)
    assert result == held


def test_alert_first_seen_time_stays_while_the_same_condition_is_seen_again():
    first, second = NOW, NOW + timedelta(minutes=1)
    state = beat({}, [alert()], first)
    assert beat(state, [alert()], second)[("HDB", "stop")].at == first

    state = held_alerts.settle({}, [alert()], {"HDB"}, set(), first, SLOW)
    assert held_alerts.settle(state, [alert()], {"HDB"}, set(), second, SLOW)[("HDB", "stop")].at == first

    state = held_alerts.settle({}, [alert("sell_pressure")], {"HDB"}, {"HDB"}, first, SLOW)
    assert held_alerts.settle(state, [alert("sell_pressure")], {"HDB"}, {"HDB"}, second, SLOW)[("HDB", "sell_pressure")].at == first

    state = held_alerts.hold_buys({}, {"HDB": 99}, {"HDB": 100}, first)
    assert held_alerts.hold_buys(state, {"HDB": 99}, {"HDB": 100}, second)[("HDB", "buy_under_stop")].at == first


def test_first_seen_time_is_new_on_a_level_change_and_kept_through_calm():
    state = beat({}, [alert(level="watch")], NOW)
    state = beat(state, [alert(level="action")], at(5))
    assert state[("HDB", "stop")].at == at(5)
    state = beat(state, [], at(10))
    state = beat(state, [alert(level="action")], at(15))
    assert state[("HDB", "stop")].at == at(5)

    state = held_alerts.settle(state, [alert(level="watch")], {"HDB"}, set(), at(20), SLOW)
    assert state[("HDB", "stop")].at == at(20)


def test_a_scan_that_finds_an_alert_does_not_restart_the_calm_of_other_listings():
    both = ("HDB", "FPT")
    state = beat({}, [alert(symbol="HDB"), alert(symbol="FPT")], NOW, read=both)
    for seconds in range(5, 125, 5):
        state = beat(state, [alert(symbol="FPT")], at(seconds), read=both)
        if seconds == 60:
            state = held_alerts.settle(state, [alert(symbol="FPT")], set(both), set(both), at(seconds), SLOW)
    state = beat(state, [alert(symbol="FPT")], at(125), read=both)
    assert set(state) == {("FPT", "stop")}


def test_a_scan_for_one_listing_leaves_the_calm_and_last_read_of_others_unchanged():
    both = ("HDB", "FPT")
    state = beat({}, [alert(symbol="FPT")], NOW, read=both)
    state = beat(state, [], at(5), read=both)
    state = beat(state, [], at(10), read=both)
    after = held_alerts.settle(state, [alert(symbol="HDB")], set(both), set(both), at(12), SLOW)
    assert after[("FPT", "stop")] == state[("FPT", "stop")]
    assert ("HDB", "stop") in after


def test_an_older_scan_finding_alerts_does_not_replace_newer_reads():
    both = ("HDB", "FPT")
    state = beat({}, [alert(level="action", symbol=s) for s in both], at(30), read=both)
    older = [alert("near_stop", symbol=s) for s in both]
    state = held_alerts.settle(state, older, set(both), set(both), NOW, SLOW)
    assert set(state) == {("HDB", "stop"), ("FPT", "stop")}
