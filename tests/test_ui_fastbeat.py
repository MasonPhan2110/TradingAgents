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
    state = fastbeat.beat(state, {}, {"VNINDEX": {**index(), "age": 61},
                                      "VN30": index(at=NOW + timedelta(seconds=10), value=1_280)},
                          NOW + timedelta(seconds=61))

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
    state = fastbeat.beat(state, {"HDB": quote(at=NOW + timedelta(seconds=30), price=98)}, {}, NOW + timedelta(seconds=30))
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


def test_an_unchanged_row_stays_served_up_to_sixty_seconds():
    rows, indices = {"HDB": quote()}, {"VNINDEX": index()}
    state = fastbeat.beat(started(), rows, indices, NOW)
    state = fastbeat.beat(state, rows, indices, later(60))
    assert state.serving(later(60)) == ({"HDB"}, {"VNINDEX"})


def test_a_slow_scan_leaves_fresh_websocket_readings_served():
    state = fastbeat.beat(started(), {"HDB": quote()}, {"VNINDEX": index()}, NOW)
    state = fastbeat.merge_scan(state, slow(basis()), later(5), object(), set(), [])
    assert state.serving(later(5)) == ({"HDB"}, {"VNINDEX"})


def test_an_index_with_no_row_is_on_the_fallback_and_the_other_is_not():
    state = fastbeat.beat(started(), {}, {"VNINDEX": index(), "VN30": index(value=1_280)}, NOW)
    state = fastbeat.beat(state, {}, {"VN30": index(at=later(5), value=1_280)}, later(5))
    assert state.serving(later(5))[1] == {"VN30"}


def test_the_slow_scan_updates_the_value_of_a_fallback_index():
    state = fastbeat.beat(started(), {}, {"VNINDEX": index()}, NOW)
    bar = {"VNINDEX": {"last": 1_100, "prev": 1_200, "change": -1 / 12, "date": DAY}}
    state = fastbeat.merge_scan(state, slow(basis(), indices=bar), later(120), object(), set(), [])
    assert state.indices["VNINDEX"].last == 1_100


def test_a_late_slow_scan_does_not_bring_back_an_older_index_alert():
    state = fastbeat.beat(started(), {}, {"VNINDEX": index(at=later(30), value=1_200)}, later(30))
    old = scan.Alert("action", "VNINDEX", "fall", "old")
    state = fastbeat.merge_scan(state, slow(basis(), alerts=[old]), later(35), object(), set(), [])
    assert ("VNINDEX", "fall") not in state.alerts


def test_a_new_price_from_the_slow_scan_changes_the_revision():
    state = fastbeat.merge_scan(started(), slow(basis(), {"HDB": rest(105)}), NOW, object(), set(), [])
    newer = slow(basis(), {"HDB": rest(106)})
    assert fastbeat.merge_scan(state, newer, later(120), object(), set(), []).rev > state.rev


def test_a_newer_rest_price_replaces_an_older_reading_of_the_same_minute():
    state = fastbeat.beat(started(), {"HDB": quote(at=later(10), price=101)}, {}, later(10))
    state = fastbeat.beat(state, {}, {}, later(15))
    b = basis()
    b.read_at = {"HDB": later(40).isoformat()}
    state = fastbeat.merge_scan(state, slow(b, {"HDB": rest(99)}), later(45), object(), set(), [])
    assert (state.readings["HDB"].price, state.readings["HDB"].read_at) == (99, later(40))


def test_a_late_slow_scan_does_not_bring_back_an_older_alert_of_a_lost_listing():
    state = fastbeat.beat(started(), {"HDB": quote(at=later(30), price=105)}, {}, later(30))
    state = fastbeat.beat(state, {}, {}, later(100))
    b = basis()
    b.read_at = {"HDB": NOW.isoformat()}
    old = scan.Alert("watch", "HDB", "stop", "old")
    state = fastbeat.merge_scan(state, slow(b, {"HDB": rest(99)}, alerts=[old]), later(600), object(), set(), [])
    assert state.readings["HDB"].price == 105
    assert ("HDB", "stop") not in state.alerts


def test_a_late_slow_scan_does_not_bring_back_an_older_value_of_a_lost_index():
    state = fastbeat.beat(started(), {}, {"VNINDEX": index(at=later(30), value=1_180)}, later(30))
    state = fastbeat.beat(state, {}, {}, later(100))
    bar = {"VNINDEX": {"last": 1_150, "prev": 1_200, "change": -1 / 24, "date": DAY}}
    # The scan started at 10:00, before the reading above, and only ends ten minutes later.
    state = fastbeat.merge_scan(state, slow(basis(), indices=bar), later(600), object(), set(), [])
    assert state.indices["VNINDEX"].last == 1_180


def test_an_index_with_no_row_falls_back_when_the_other_row_is_unusable():
    state = fastbeat.beat(started(), {}, {"VNINDEX": index(), "VN30": index(value=1_280)}, NOW)
    state = fastbeat.beat(state, {}, {"VN30": {**index(), "age": 61}}, later(5))
    assert state.serving(later(5))[1] == set()


def test_a_valid_row_just_older_than_the_rest_read_is_served_at_the_next_beat():
    b = basis()
    b.read_at = {"HDB": later(40).isoformat()}
    state = fastbeat.merge_scan(started(b), slow(b, {"HDB": rest(99)}), later(41), object(), set(), [])
    state = fastbeat.beat(state, {"HDB": quote(at=later(39))}, {}, later(42))
    assert state.serving(later(42))[0] == {"HDB"}


@pytest.mark.parametrize("kind", ["sell_pressure", "bid_dry", "foreign_sell", "no_quote"])
def test_the_slow_only_alerts_of_a_scan_are_taken(kind):
    found = scan.Alert("watch", "HDB", kind, "slow")
    state = fastbeat.merge_scan(started(), slow(basis(), {"HDB": rest(105)}, alerts=[found]), NOW, object(), set(), [])
    assert ("HDB", kind) in state.alerts


@pytest.mark.parametrize("read, merged", [
    (datetime(2026, 12, 31, 12, 0, 30), datetime(2026, 12, 31, 12, 0, 31)),  # lunch: the slow scan decides
    (NOW + timedelta(seconds=20), NOW + timedelta(seconds=120)),             # the websocket was lost meanwhile
])
def test_a_scan_keeps_the_alert_of_its_own_websocket_price_on_the_fallback(read, merged):
    b = basis()
    b.read_at = {"HDB": read.isoformat()}
    result = slow(b, {"HDB": {**rest(99), "source": "websocket"}}, alerts=[scan.Alert("watch", "HDB", "stop", "under")])
    result.at = read.strftime("%H:%M")
    state = fastbeat.merge_scan(started(b), result, merged, object(), set(), [])
    assert ("HDB", "stop") in state.alerts


def test_an_index_with_no_row_falls_back_when_the_other_row_is_really_stale():
    state = fastbeat.beat(started(), {}, {"VNINDEX": index(), "VN30": index(value=1_280)}, NOW)
    # As the store gives it: the age follows board_at.
    stale = {**index(at=later(-56), value=1_280), "age": 61}
    state = fastbeat.beat(state, {}, {"VN30": stale}, later(5))
    assert state.serving(later(5))[1] == set()


def test_an_index_with_no_row_falls_back_while_the_only_other_row_is_stale():
    state = fastbeat.beat(started(), {}, {"VNINDEX": index(), "VN30": index(value=1_280)}, NOW)
    state = fastbeat.beat(state, {}, {"VNINDEX": {**index(at=later(-56)), "age": 61}}, later(5))
    assert state.serving(later(5))[1] == set()


def test_rows_from_another_day_cause_no_push():
    holiday = datetime(2027, 1, 1, 9, 10)
    state = fastbeat.FastState.empty("2027-01-01", basis())
    after = fastbeat.beat(state, {"HDB": quote()}, {"VNINDEX": index()}, holiday)
    assert (after.rev, after.readings, after.indices, after.alerts) == (state.rev, {}, {}, {})


@pytest.mark.parametrize("read, merged", [
    (datetime(2026, 12, 31, 12, 0, 20), datetime(2026, 12, 31, 12, 0, 45)),  # lunch
    (NOW + timedelta(seconds=20), NOW + timedelta(seconds=120)),             # the websocket was lost meanwhile
])
def test_a_scan_keeps_the_index_alert_on_the_fallback_after_a_websocket_row_of_the_same_minute(read, merged):
    state = fastbeat.beat(started(), {}, {"VNINDEX": index(at=read, value=1_150)}, read)
    bar = {"VNINDEX": {"last": 1_150, "prev": 1_200, "change": -1 / 24, "date": DAY}}
    b = basis()
    b.read_at = {"VNINDEX": (read + timedelta(seconds=5)).isoformat()}
    result = slow(b, indices=bar, alerts=[scan.Alert("action", "VNINDEX", "fall", "fall")])
    result.at = read.strftime("%H:%M")  # the scan reads the index after the row, in the same minute
    state = fastbeat.merge_scan(state, result, merged, object(), set(), [])
    assert ("VNINDEX", "fall") in state.alerts


def test_a_late_slow_scan_does_not_remove_the_alert_of_a_newer_price_of_a_lost_listing():
    state = fastbeat.beat(started(), {"HDB": quote(at=later(30), price=99)}, {}, later(30))
    assert ("HDB", "stop") in state.alerts
    state = fastbeat.beat(state, {}, {}, later(100))
    b = basis()
    b.read_at = {"HDB": NOW.isoformat()}
    state = fastbeat.merge_scan(state, slow(b, {"HDB": rest(105)}), later(110), object(), set(), [])
    assert state.readings["HDB"].price == 99
    assert ("HDB", "stop") in state.alerts


def test_a_plan_that_drops_a_listing_drops_its_buy_block():
    b = basis()
    b.held = {}
    b.watch = SimpleNamespace(picks=[{"symbol": "HDB", "stop": "100000"}], holdings={"HDB": 5},
                              triggers=[], stance=None)
    row = {**quote(price=90_000), "reference": 92_000, "ceiling": 98_000, "floor": 86_000}
    state = fastbeat.beat(started(b), {"HDB": row}, {}, NOW)
    assert ("HDB", "buy_under_stop") in state.buys_held
    dropped = scan.Basis(None, {}, 1_000, {}, [], {}, {})
    state = fastbeat.merge_scan(state, slow(dropped), later(5), object(), set(), [])
    state = fastbeat.beat(state, {}, {}, later(10))
    assert state.buys_held == {}


@pytest.mark.parametrize("kind", ["sell_pressure", "bid_dry", "foreign_sell"])
def test_a_scan_without_the_account_still_gives_the_slow_only_alerts_of_a_held_pick(kind):
    b = basis()
    b.watch = SimpleNamespace(picks=[{"symbol": "HDB"}], holdings={"HDB": 5}, triggers=[], stance=None)
    state = fastbeat.merge_scan(started(b), slow(b, {"HDB": rest(99)}), NOW, object(), set(), [])
    # The account read fails; the scan still reads HDB as a pick of the plan.
    blind = scan.Basis(b.watch, {}, None, {}, ["HDB"], {}, {"HDB": later(120).isoformat()})
    found = scan.Alert("watch", "HDB", kind, "slow")
    state = fastbeat.merge_scan(state, slow(blind, {"HDB": rest(99)}, alerts=[found]), later(121), None, set(), [])
    assert ("HDB", kind) in state.alerts


def test_a_scan_without_the_account_keeps_the_holdings_of_the_last_good_read():
    b = basis()
    state = fastbeat.merge_scan(started(b), slow(b, {"HDB": rest(99)}), NOW, object(), set(), [])
    blind = scan.Basis(None, {}, None, {}, [], {}, {})
    state = fastbeat.merge_scan(state, slow(blind), later(120), None, set(), [])
    assert state.basis.held == b.held


def test_a_scan_without_the_account_keeps_the_stop_alert_of_a_holding():
    b = basis()
    state = fastbeat.merge_scan(started(b), slow(b, {"HDB": rest(99)},
                                alerts=[scan.Alert("watch", "HDB", "stop", "under")]), NOW, object(), set(), [])
    assert ("HDB", "stop") in state.alerts
    blind = scan.Basis(None, {}, None, {}, [], {}, {})
    state = fastbeat.merge_scan(state, slow(blind), later(120), None, set(), [])
    assert ("HDB", "stop") in state.alerts


@pytest.mark.parametrize("price, value", [(106, 1_200), (105, 1_199)])
def test_a_new_price_or_index_value_at_a_beat_changes_the_revision(price, value):
    state = fastbeat.beat(started(), {"HDB": quote(price=105)}, {"VNINDEX": index(value=1_200)}, NOW)
    after = fastbeat.beat(state, {"HDB": quote(at=later(5), price=price)},
                          {"VNINDEX": index(at=later(5), value=value)}, later(5))
    assert after.rev > state.rev


def test_a_slow_scan_that_reads_nothing_new_keeps_the_revision():
    state = fastbeat.merge_scan(started(), slow(basis()), NOW, object(), set(), [])
    b = basis()
    b.read_at = {"HDB": later(10).isoformat()}
    assert fastbeat.merge_scan(state, slow(b), later(10), object(), set(), []).rev == state.rev


def test_a_slow_scan_does_not_clear_the_alert_of_a_served_index():
    state = fastbeat.beat(started(), {}, {"VNINDEX": index(value=1_150)}, NOW)
    b = basis()
    b.read_at = {"VNINDEX": later(5).isoformat()}
    state = fastbeat.merge_scan(state, slow(b), later(6), object(), set(), [])
    assert state.alerts[("VNINDEX", "fall")].holds


def test_a_slow_scan_raises_no_price_alert_for_a_served_index():
    state = fastbeat.beat(started(), {}, {"VNINDEX": index(value=1_200)}, NOW)
    b = basis()
    b.read_at = {"VNINDEX": later(5).isoformat()}
    found = scan.Alert("action", "VNINDEX", "fall", "from the daily bar")
    state = fastbeat.merge_scan(state, slow(b, alerts=[found]), later(6), object(), set(), [])
    assert state.alerts == {}


def test_a_previous_session_index_does_not_decide_the_alerts_of_a_value_read_today():
    state = fastbeat.beat(started(), {}, {"VNINDEX": index(value=1_150)}, NOW)
    b = basis()
    b.read_at = {"VNINDEX": later(120).isoformat()}
    bar = {"VNINDEX": {"last": 1_200, "prev": 1_190, "change": 0.008, "date": "2026-12-30"}}
    state = fastbeat.merge_scan(state, slow(b, indices=bar), later(120), object(), set(), [])
    assert ("VNINDEX", "fall") in state.alerts


def test_a_plan_that_removes_the_stop_of_a_listing_drops_its_buy_block():
    plan = SimpleNamespace(picks=[{"symbol": "HDB", "stop": "100000"}], holdings={"HDB": 5}, triggers=[], stance=None)
    b = basis()
    b.held, b.watch = {}, plan
    row = {**quote(price=90_000), "reference": 92_000, "ceiling": 98_000, "floor": 86_000}
    state = fastbeat.beat(started(b), {"HDB": row}, {}, NOW)
    assert ("HDB", "buy_under_stop") in state.buys_held
    without = SimpleNamespace(picks=[{"symbol": "HDB"}], holdings={"HDB": 5}, triggers=[], stance=None)
    state = fastbeat.merge_scan(state, slow(scan.Basis(without, {}, 1_000, {}, ["HDB"], {}, {})), later(5),
                                object(), set(), [])
    assert state.buys_held == {}


@pytest.mark.parametrize("other", [None, {**quote(), "age": 61, "board_at": later(-56).isoformat()},
                                   {**quote(), "day": "2026-12-30"}, {**quote(), "reference": None}])
def test_one_listing_on_the_fallback_leaves_the_others_served(other):
    b = basis()
    b.symbols = ["HDB", "FPT"]
    state = fastbeat.beat(started(b), {"HDB": quote(), "FPT": quote()}, {}, NOW)
    rows = {"HDB": quote(at=later(5))} | ({"FPT": other} if other else {})
    state = fastbeat.beat(state, rows, {}, later(5))
    assert state.serving(later(5))[0] == {"HDB"}
    assert state.readings["FPT"].read_at == NOW


@pytest.mark.parametrize("row", [{**index(), "day": "2026-12-30"}, {**index(), "value": 0},
                                 {**index(), "age": 61}])
def test_an_unusable_index_row_falls_back_keeps_its_value_and_returns(row):
    state = fastbeat.beat(started(), {}, {"VNINDEX": index(), "VN30": index(value=1_280)}, NOW)
    state = fastbeat.beat(state, {}, {"VNINDEX": row, "VN30": index(value=1_280)}, later(5))
    assert state.serving(later(5))[1] == {"VN30"}
    assert (state.indices["VNINDEX"].last, state.indices["VNINDEX"].read_at) == (1_180, NOW)
    state = fastbeat.beat(state, {}, {"VNINDEX": index(at=later(10), value=1_185),
                                      "VN30": index(value=1_280)}, later(10))
    assert state.serving(later(10))[1] == {"VNINDEX", "VN30"}
    assert state.indices["VNINDEX"].last == 1_185


def test_a_failed_index_read_keeps_a_fresh_index_but_not_an_old_one():
    state = fastbeat.beat(started(), {}, {"VNINDEX": index()}, NOW)
    state = fastbeat.beat(state, {}, None, later(60))
    assert state.serving(later(60))[1] == {"VNINDEX"}
    state = fastbeat.beat(state, {}, None, later(61))
    assert state.serving(later(61))[1] == set()


def test_a_new_holding_and_plan_count_from_the_first_beat_after_the_slow_scan():
    state = fastbeat.beat(started(), {"HDB": quote()}, {}, NOW)
    b = basis()
    b.held = {**b.held, "FPT": {"shares": 1, "cost": 100}}
    b.levels = {**b.levels, "FPT": {"stop": 100}}
    b.watch = SimpleNamespace(picks=[{"symbol": "VCB", "stop": "100000"}], holdings={"VCB": 5},
                              triggers=[], stance=None)
    b.symbols = ["HDB", "FPT", "VCB"]
    planned = {**quote(at=later(10), price=90_000), "reference": 92_000, "ceiling": 98_000, "floor": 86_000}
    state = fastbeat.merge_scan(state, slow(b), later(5), object(), set(), [])
    state = fastbeat.beat(state, {"HDB": quote(at=later(10)), "FPT": quote(at=later(10)), "VCB": planned},
                          {}, later(10))
    assert ("FPT", "stop") in state.alerts
    assert ("VCB", "buy_under_stop") in state.alerts


def buy_blocked_on_the_fallback():
    """A pick that touched the plan's stop on the websocket, which then stopped sending it."""
    b = basis()
    b.held = {}
    b.watch = SimpleNamespace(picks=[{"symbol": "HDB", "stop": "100000"}], holdings={"HDB": 5}, triggers=[], stance=None)
    b.read_at = {"HDB": later(90).isoformat()}
    row = {**quote(price=90_000), "reference": 92_000, "ceiling": 110_000, "floor": 86_000}
    state = fastbeat.beat(started(b), {"HDB": row}, {}, NOW)
    state = fastbeat.beat(state, {}, {}, later(70))
    assert ("HDB", "buy_under_stop") in state.buys_held
    return b, state


def test_a_slow_scan_above_the_plan_stop_releases_a_buy_on_the_fallback():
    b, state = buy_blocked_on_the_fallback()
    state = fastbeat.merge_scan(state, slow(b, {"HDB": rest(105_000)}), later(100), object(), set(), [])
    assert state.buys_held == {}


@pytest.mark.parametrize("price", [99_000, 100_000])
def test_a_slow_scan_at_or_under_the_plan_stop_keeps_the_buy_blocked(price):
    b, state = buy_blocked_on_the_fallback()
    state = fastbeat.merge_scan(state, slow(b, {"HDB": rest(price)}), later(100), object(), set(), [])
    assert ("HDB", "buy_under_stop") in state.buys_held


def test_a_slow_scan_older_than_the_stored_price_keeps_the_buy_blocked():
    b, state = buy_blocked_on_the_fallback()
    b.read_at = {"HDB": (NOW - timedelta(seconds=30)).isoformat()}
    state = fastbeat.merge_scan(state, slow(b, {"HDB": rest(105_000)}), later(100), object(), set(), [])
    assert ("HDB", "buy_under_stop") in state.buys_held


def test_a_slow_scan_that_did_not_read_the_listing_keeps_the_buy_blocked():
    b, state = buy_blocked_on_the_fallback()
    state = fastbeat.merge_scan(state, slow(b), later(100), object(), set(), [])
    assert ("HDB", "buy_under_stop") in state.buys_held


def test_a_slow_scan_does_not_release_the_buy_of_a_served_listing():
    b, state = buy_blocked_on_the_fallback()
    row = {**quote(at=later(80), price=105_000), "reference": 92_000, "ceiling": 110_000, "floor": 86_000}
    state = fastbeat.beat(state, {"HDB": row}, {}, later(80))
    state = fastbeat.merge_scan(state, slow(b, {"HDB": rest(105_000)}), later(100), object(), set(), [])
    assert ("HDB", "buy_under_stop") in state.buys_held
