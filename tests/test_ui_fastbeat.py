from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from tradingagents import scan
from tradingagents.ui import fastbeat

DAY = "2026-12-31"
NOW = datetime(2026, 12, 31, 10, 0)


def basis():
    return scan.Basis(None, {"HDB": {"shares": 1, "cost": 100}}, 1_000, {"HDB": {"stop": 100}},
                      ["HDB"], {"VNINDEX": 1_200, "VN30": 1_300}, {"HDB": "10:00"})


def quote(at=NOW, price=99):
    return {"day": DAY, "age": 0, "price": price, "reference": 100, "ceiling": 110, "floor": 90,
            "board_at": at.isoformat()}


def index(at=NOW, value=1_180):
    return {"day": DAY, "age": 0, "value": value, "change": -20, "board_at": at.isoformat()}


def test_beat_keeps_readings_and_serves_them_until_the_sixty_second_boundary():
    state = fastbeat.FastState.empty(DAY, basis())
    state = fastbeat.beat(state, {"HDB": quote()}, {"VNINDEX": index()}, NOW)

    assert state.readings["HDB"].price == 99
    assert state.serving(NOW + timedelta(seconds=60)) == ({"HDB"}, {"VNINDEX"})
    assert state.serving(NOW + timedelta(seconds=61)) == (set(), set())


def test_beat_uses_scan_evaluate_and_holds_stop_alerts():
    state = fastbeat.FastState.empty(DAY, basis())
    state = fastbeat.beat(state, {"HDB": quote()}, {}, NOW)

    held = state.alerts[("HDB", "stop")]
    assert held.level == "watch"
    assert held.message == scan.evaluate(None, basis().held, {"HDB": {
        "price": 99, "ref": 100, "ceil": 110, "floor": 90}}, {}, {}, basis().levels, NOW)[1][0].message


def test_failed_read_keeps_a_fresh_listing_but_not_an_old_one():
    state = fastbeat.FastState.empty(DAY, basis())
    state = fastbeat.beat(state, {"HDB": quote()}, {}, NOW)

    state = fastbeat.beat(state, None, {}, NOW + timedelta(seconds=60))
    assert state.serving(NOW + timedelta(seconds=60))[0] == {"HDB"}
    state = fastbeat.beat(state, None, {}, NOW + timedelta(seconds=61))
    assert state.serving(NOW + timedelta(seconds=61))[0] == set()


def test_a_damaged_listing_falls_back_without_replacing_its_last_price():
    state = fastbeat.FastState.empty(DAY, basis())
    state = fastbeat.beat(state, {"HDB": quote(price=98)}, {}, NOW)
    state = fastbeat.beat(state, {"HDB": {**quote(), "reference": None}}, {}, NOW + timedelta(seconds=5))

    assert state.readings["HDB"].price == 98
    assert state.serving(NOW + timedelta(seconds=5))[0] == set()


def test_one_stale_index_does_not_remove_the_other_from_fast_service():
    state = fastbeat.FastState.empty(DAY, basis())
    state = fastbeat.beat(state, {}, {"VNINDEX": index(), "VN30": index(at=NOW + timedelta(seconds=10), value=1_280)}, NOW)
    state = fastbeat.beat(state, {}, {"VNINDEX": {**index(), "age": 61}}, NOW + timedelta(seconds=61))

    assert state.serving(NOW + timedelta(seconds=61))[1] == {"VN30"}


def test_rows_from_another_day_are_ignored_before_a_holiday_is_recognised():
    holiday = datetime(2027, 1, 1, 9, 10)
    state = fastbeat.FastState.empty("2027-01-01", basis())
    old = {**quote(), "day": DAY}

    state = fastbeat.beat(state, {"HDB": old}, {}, holiday)

    assert state.readings == {}
    assert state.alerts == {}


def test_fast_alert_is_unwritten_once_and_range_never_shrinks():
    state = fastbeat.FastState.empty(DAY, basis())
    state = fastbeat.beat(state, {"HDB": quote(price=99)}, {}, NOW)
    state = fastbeat.beat(state, {"HDB": quote(at=NOW + timedelta(seconds=5), price=101)}, {}, NOW + timedelta(seconds=5))

    assert state.range["HDB"] == (99, 101)
    assert {key[:2] for key in state.unwritten} == {("HDB", "stop"), ("HDB", "near_stop")}


def test_a_timestamp_only_change_does_not_increment_revision():
    state = fastbeat.FastState.empty(DAY, basis())
    state = fastbeat.beat(state, {"HDB": quote()}, {}, NOW)
    same_price = quote(at=NOW + timedelta(seconds=5))
    newer = fastbeat.beat(state, {"HDB": same_price}, {}, NOW + timedelta(seconds=5))

    assert newer.rev == state.rev


def test_newer_slow_scan_does_not_overwrite_a_newer_fast_reading():
    state = fastbeat.FastState.empty(DAY, basis())
    state = fastbeat.beat(state, {"HDB": quote(price=98)}, {}, NOW + timedelta(seconds=30))
    result = scan.Scan("VN30", DAY, "10:00", {}, {}, [], [], [], basis=basis())
    result.quotes = {"HDB": {"price": 97, "ref": 100, "ceil": 110, "floor": 90, "source": "rest"}}
    merged = fastbeat.merge_scan(state, result, NOW, None, set(), [])

    assert merged.readings["HDB"].price == 98


def later(seconds):
    return NOW + timedelta(seconds=seconds)


def slow(b, quotes=None, indices=None, alerts=()):
    result = scan.Scan("VN30", DAY, "10:00", indices or {}, {}, [], list(alerts), [], basis=b)
    result.quotes = quotes or {}
    return result


def rest(price):
    return {"price": price, "ref": 100, "ceil": 110, "floor": 90, "source": "rest"}


def started(b=None):
    return fastbeat.FastState.empty(DAY, b or basis())


def test_no_basis_means_no_alert():
    state = fastbeat.FastState.empty(DAY)
    assert fastbeat.beat(state, {"HDB": quote()}, {"VNINDEX": index()}, NOW) is state


def test_the_day_before_is_not_used_overnight():
    state = fastbeat.beat(started(), {"HDB": quote()}, {}, NOW)
    tomorrow = NOW + timedelta(days=1)
    assert fastbeat.beat(state, {"HDB": quote()}, {}, tomorrow) is state
    assert state.serving(tomorrow) == (set(), set())


def test_a_new_stop_counts_from_the_first_beat_after_the_slow_scan():
    b = basis()
    b.levels = {"HDB": {"stop": 80}}
    state = fastbeat.beat(started(b), {"HDB": quote()}, {}, NOW)
    assert ("HDB", "stop") not in state.alerts
    state = fastbeat.merge_scan(state, slow(basis()), later(5), object(), set(), [])
    state = fastbeat.beat(state, {"HDB": quote(at=later(10))}, {}, later(10))
    assert ("HDB", "stop") in state.alerts


def test_a_listing_no_longer_followed_keeps_no_alert():
    state = fastbeat.beat(started(), {"HDB": quote()}, {}, NOW)
    sold = scan.Basis(None, {}, 1_000, {}, [], {}, {})
    state = fastbeat.merge_scan(state, slow(sold), later(5), object(), set(), [])
    state = fastbeat.beat(state, {}, {}, later(10))
    assert state.alerts == {}


@pytest.mark.parametrize("rows", [{}, {"HDB": {**quote(), "day": "2026-12-30"}},
                                  {"HDB": {**quote(), "reference": None}},
                                  {"HDB": {**quote(), "ceiling": None}},
                                  {"HDB": {**quote(), "floor": None}}])
def test_an_unusable_row_puts_the_listing_on_the_fallback(rows):
    state = fastbeat.beat(started(), {"HDB": quote()}, {}, NOW)
    state = fastbeat.beat(state, rows, {}, later(5))
    assert state.serving(later(5))[0] == set()


def test_a_rest_reading_is_not_served_by_the_fast_beat():
    result = slow(basis(), {"HDB": rest(99)}, {"VNINDEX": {"last": 1_180, "prev": 1_200, "change": -1 / 60,
                                                          "date": DAY}})
    state = fastbeat.merge_scan(started(), result, NOW, object(), set(), [])
    assert state.serving(NOW) == (set(), set())


def test_the_next_slow_scan_decides_for_a_fallback_listing():
    state = fastbeat.beat(started(), {"HDB": quote()}, {}, NOW)
    state = fastbeat.merge_scan(state, slow(basis(), {"HDB": rest(105)}), later(120), object(), set(), [])
    assert ("HDB", "stop") not in state.alerts


def test_the_next_slow_scan_decides_for_a_fallback_index():
    state = fastbeat.beat(started(), {}, {"VNINDEX": index(value=1_150)}, NOW)
    assert ("VNINDEX", "fall") in state.alerts
    flat = {"VNINDEX": {"last": 1_200, "prev": 1_200, "change": 0.0, "date": DAY}}
    state = fastbeat.merge_scan(state, slow(basis(), indices=flat), later(120), object(), set(), [])
    assert ("VNINDEX", "fall") not in state.alerts


def test_a_fallback_listing_keeps_its_price_and_time_and_returns_with_the_websocket():
    state = fastbeat.beat(started(), {"HDB": quote(price=98)}, {}, NOW)
    state = fastbeat.beat(state, {}, {}, later(90))
    assert (state.readings["HDB"].price, state.readings["HDB"].read_at) == (98, NOW)
    state = fastbeat.beat(state, {"HDB": quote(at=later(95), price=97)}, {}, later(95))
    assert state.serving(later(95))[0] == {"HDB"}
    assert state.readings["HDB"].price == 97


def test_losing_the_websocket_changes_the_revision():
    state = fastbeat.beat(started(), {"HDB": quote()}, {}, NOW)
    assert fastbeat.beat(state, {}, {}, later(90)).rev > state.rev


def test_a_late_slow_scan_does_not_bring_back_an_older_price_alert():
    state = fastbeat.beat(started(), {"HDB": quote(at=later(30), price=105)}, {}, later(30))
    old = scan.Alert("watch", "HDB", "stop", "old")
    state = fastbeat.merge_scan(state, slow(basis(), {"HDB": rest(99)}, alerts=[old]), later(35), object(), set(), [])
    assert ("HDB", "stop") not in state.alerts


def test_a_previous_session_index_does_not_replace_a_newer_websocket_value():
    state = fastbeat.beat(started(), {}, {"VNINDEX": index()}, NOW)
    bar = {"VNINDEX": {"last": 1_200, "prev": 1_190, "change": 0.008, "date": "2026-12-30"}}
    state = fastbeat.merge_scan(state, slow(basis(), indices=bar), later(120), object(), set(), [])
    assert state.indices["VNINDEX"].last == 1_180


def test_nothing_is_served_at_lunch():
    noon = datetime(2026, 12, 31, 12, 0)
    state = fastbeat.beat(started(), {"HDB": quote(at=noon)}, {"VNINDEX": index(at=noon)}, noon)
    assert state.serving(noon) == (set(), set())


def test_a_failed_read_does_not_count_as_calm():
    state = fastbeat.beat(started(), {"HDB": quote()}, {}, NOW)
    state = fastbeat.beat(state, {"HDB": quote(at=later(5), price=105)}, {}, later(5))
    for second in range(10, 65, 5):
        state = fastbeat.beat(state, None, None, later(second))
    assert state.alerts[("HDB", "stop")].calm == 0


def test_capital_counts_a_held_listing_that_is_on_the_fallback():
    b = basis()
    b.held = {"HDB": {"shares": 10, "cost": 100}, "FPT": {"shares": 1_000, "cost": 100}}
    b.symbols = ["HDB", "FPT"]
    b.watch = SimpleNamespace(picks=[{"symbol": "HDB"}, {"symbol": "FPT"}], holdings={"HDB": 5, "FPT": 95},
                              triggers=[], stance=None)
    seen = []
    real = scan.evaluate

    def spy(*args, **kwargs):
        seen.append(args[7])
        return [], [], []

    state = fastbeat.merge_scan(started(b), slow(b, {"FPT": rest(100)}), NOW, object(), set(), [])
    scan.evaluate = spy
    try:
        fastbeat.beat(state, {"HDB": quote(at=later(90))}, {}, later(90))
    finally:
        scan.evaluate = real
    assert seen == [1_000 + 10 * 99 + 1_000 * 100]
