from datetime import datetime, timedelta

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
    assert state.serving(NOW + timedelta(seconds=5))[0] == {"HDB"}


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

