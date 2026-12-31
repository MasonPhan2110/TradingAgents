"""A slow scan without the account: what it decides for the holdings of the last good read."""

from types import SimpleNamespace

import pytest

from tests.test_ui_fastbeat import NOW, basis, later, quote, rest, slow, started
from tradingagents import scan
from tradingagents.ui import fastbeat

KINDS = ["sell_pressure", "bid_dry", "foreign_sell"]


def held_pick():
    b = basis()
    b.watch = SimpleNamespace(picks=[{"symbol": "HDB"}], holdings={"HDB": 5}, triggers=[], stance=None)
    return b


def with_alerts(b, *kinds):
    found = [scan.Alert("watch", "HDB", kind, "old") for kind in kinds]
    return fastbeat.merge_scan(started(b), slow(b, {"HDB": rest(99)}, alerts=found), NOW, object(), set(), [])


def blind_scan(state, watch, symbols, alerts=()):
    b = scan.Basis(watch, {}, None, {}, symbols, {}, dict.fromkeys(symbols, later(120).isoformat()))
    result = slow(b, {s: rest(99) for s in symbols}, alerts=list(alerts))
    return fastbeat.merge_scan(state, result, later(121), None, set(), [])


@pytest.mark.parametrize("kind", KINDS)
def test_a_blind_scan_clears_the_slow_only_alert_it_no_longer_finds_on_a_held_pick(kind):
    b = held_pick()
    state = blind_scan(with_alerts(b, "stop", kind), b.watch, ["HDB"])
    assert ("HDB", kind) not in state.alerts
    assert ("HDB", "stop") in state.alerts


def test_a_blind_scan_does_not_decide_the_price_alerts_of_a_held_pick():
    b = held_pick()
    found = [scan.Alert("watch", "HDB", "buy_under_stop", "as a pick")]
    state = blind_scan(with_alerts(b, "stop"), b.watch, ["HDB"], found)
    assert set(state.alerts) == {("HDB", "stop")}


@pytest.mark.parametrize("kind", KINDS)
def test_a_blind_scan_takes_the_slow_only_alert_of_a_served_held_pick(kind):
    b = held_pick()
    state = fastbeat.beat(with_alerts(b), {"HDB": quote(at=later(120))}, {}, later(120))
    state = blind_scan(state, b.watch, ["HDB"], [scan.Alert("watch", "HDB", kind, "slow")])
    assert ("HDB", kind) in state.alerts
    assert ("HDB", "stop") in state.alerts


@pytest.mark.parametrize("kind", KINDS)
def test_a_blind_scan_that_did_not_read_a_holding_keeps_all_its_alerts(kind):
    state = blind_scan(with_alerts(basis(), "stop", kind), None, [])
    assert {("HDB", "stop"), ("HDB", kind)} <= set(state.alerts)
