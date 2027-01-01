from datetime import datetime
from types import SimpleNamespace

from tradingagents import scan
from tradingagents.ui import fastbeat

DAY = "2026-12-31"
NOW = datetime(2026, 12, 31, 10, 0)


def quote(price=24_000):
    return {"day": DAY, "age": 0, "price": price, "reference": 24_000,
            "ceiling": 25_000, "floor": 23_000, "board_at": NOW.isoformat()}


def buy_plan(stop="24.500"):
    return SimpleNamespace(
        picks=[{"symbol": "HDB", "stop": stop, "entry_zone": "23.000-25.000", "action": "buy"}],
        holdings={"HDB": 100}, triggers=[], stance=None,
    )


def test_fastbeat_treats_unknown_cash_as_zero_like_slow_scan_for_held_position():
    plan = buy_plan(stop=None)
    basis = scan.Basis(plan, {"HDB": {"shares": 1, "cost": 100}}, None, {}, ["HDB"], {}, {})
    state = fastbeat.FastState.empty(DAY, basis)

    fast = fastbeat.beat(state, {"HDB": {**quote(100), "reference": 100, "ceiling": 110, "floor": 90}}, {}, NOW)
    _, slow_alerts, _ = scan.evaluate(plan, basis.held, {"HDB": {"price": 100, "ref": 100, "ceil": 110, "floor": 90}},
                                      {}, {}, {}, NOW, 100)

    assert [(a.kind, a.level, a.message) for a in fast.alerts.values()] == [
        (a.kind, a.level, a.message) for a in slow_alerts if a.kind not in scan.SLOW_ONLY
    ]
    assert not any(a.kind in {"in_zone", "buy_under_stop"} for a in fast.alerts.values())


def test_plan_stop_ignores_unrelated_large_number_before_price_near_stop():
    plan = buy_plan("1.700 / 24.500")

    assert fastbeat._plan_stops(plan, {"HDB": 24_000}) == {"HDB": 24_500}


def test_a_buy_is_held_back_at_the_real_stop_after_another_number_in_the_text():
    plan = buy_plan("VN-Index 1.700, cắt lỗ 24.500")
    basis = scan.Basis(plan, {}, 1_000_000, {}, ["HDB"], {}, {})
    state = fastbeat.beat(fastbeat.FastState.empty(DAY, basis), {"HDB": quote(24_000)}, {}, NOW)
    assert ("HDB", "buy_under_stop") in state.alerts
    assert ("HDB", "buy_under_stop") in state.buys_held

    result = scan.Scan("VN30", DAY, "10:00", {}, {}, [], [], [], basis=basis)
    merged = fastbeat.merge_scan(state, result, NOW, object(), set(), [])
    assert ("HDB", "buy_under_stop") in merged.buys_held


def test_fastbeat_ignores_rows_outside_latest_followed_symbols():
    basis = scan.Basis(None, {}, 0, {}, ["HDB"], {}, {})
    state = fastbeat.FastState.empty(DAY, basis)

    after = fastbeat.beat(state, {"FPT": quote()}, {}, NOW)

    assert after.readings == {}
    assert after.serving(NOW)[0] == set()


def test_slow_rest_merge_keeps_price_alert_from_listing_served_before_merge():
    basis = scan.Basis(None, {"HDB": {"shares": 1, "cost": 100}}, 0, {"HDB": {"stop": 100}},
                       ["HDB"], {}, {"HDB": NOW.isoformat()})
    state = fastbeat.FastState.empty(DAY, basis)
    state = fastbeat.beat(state, {"HDB": {**quote(99), "board_at": NOW.isoformat()}}, {}, NOW)
    state = fastbeat.beat(state, {"HDB": {**quote(103), "board_at": (NOW.replace(second=5)).isoformat()}}, {},
                          NOW.replace(second=5))

    scan_basis = scan.Basis(None, basis.held, basis.cash, basis.levels, basis.symbols, basis.index_prev,
                            {"HDB": (NOW.replace(second=8)).isoformat()})
    result = scan.Scan("VN30", DAY, "10:00", {}, {}, [], [], [], basis=scan_basis)
    result.quotes = {"HDB": {"price": 103, "ref": 100, "ceil": 110, "floor": 90, "source": "rest"}}

    merged = fastbeat.merge_scan(state, result, NOW.replace(second=8), object(), set(), [])

    assert ("HDB", "stop") in merged.alerts


def test_a_slow_rest_read_raises_the_stop_alert_of_a_listing_whose_row_was_gone():
    """The row is gone when the scan reads, before any beat noticed: the scan's new alert must not be dropped."""
    basis = scan.Basis(None, {"HDB": {"shares": 1, "cost": 100}}, 0, {"HDB": {"stop": 100}},
                       ["HDB"], {}, {"HDB": NOW.isoformat()})
    state = fastbeat.FastState.empty(DAY, basis)
    row = {**quote(103), "reference": 103, "ceiling": 110, "floor": 90}
    state = fastbeat.beat(state, {"HDB": row}, {}, NOW)
    assert ("HDB", "stop") not in state.alerts

    at = NOW.replace(second=8)
    scan_basis = scan.Basis(None, basis.held, basis.cash, basis.levels, basis.symbols, {}, {"HDB": at.isoformat()})
    alert = scan.Alert("watch", "HDB", "stop", "stop crossed")
    result = scan.Scan("VN30", DAY, "10:00", {}, {}, [], [alert], [], basis=scan_basis)
    result.quotes = {"HDB": {"price": 99, "ref": 103, "ceil": 110, "floor": 90, "source": "rest"}}

    merged = fastbeat.merge_scan(state, result, at, object(), set(), [])
    after = fastbeat.beat(merged, {}, {}, NOW.replace(second=10))

    assert after.readings["HDB"].price == 99
    assert ("HDB", "stop") in after.alerts


def test_a_slow_rest_read_raises_the_level_of_a_held_alert_and_keeps_the_others():
    basis = scan.Basis(None, {}, 0, {}, ["HDB"], {}, {})
    state = fastbeat.FastState.empty(DAY, basis)
    state = fastbeat.beat(state, {"HDB": quote()}, {}, NOW)
    held = {("HDB", kind): fastbeat.held_alerts.Held("watch", "HDB", kind, kind, NOW, 0, True, NOW)
            for kind in ("move", "stop")}
    state = fastbeat.replace(state, alerts=held)
    at = NOW.replace(second=8)
    scan_basis = scan.Basis(None, {}, 0, {}, ["HDB"], {}, {"HDB": at.isoformat()})
    result = scan.Scan("VN30", DAY, "10:00", {}, {}, [], [scan.Alert("action", "HDB", "move", "down 5%")], [],
                       basis=scan_basis)
    result.quotes = {"HDB": {"price": 23_000, "ref": 24_000, "ceil": 25_000, "floor": 22_000, "source": "rest"}}

    merged = fastbeat.merge_scan(state, result, at, object(), set(), [])

    assert merged.alerts[("HDB", "move")].level == "action"
    assert ("HDB", "stop") in merged.alerts


def test_slow_scan_merge_does_not_set_or_move_last_good():
    basis = scan.Basis(None, {}, 0, {}, ["HDB"], {}, {})
    state = fastbeat.FastState.empty(DAY, basis)
    state = fastbeat.beat(state, {"HDB": {**quote(), "board_at": NOW.isoformat()}}, {}, NOW)
    result = scan.Scan("VN30", DAY, "10:00", {}, {}, [], [], [], basis=basis)

    merged = fastbeat.merge_scan(state, result, NOW.replace(minute=10), object(), set(), [])

    assert merged.last_good == NOW


def test_same_board_time_with_a_new_price_replaces_the_fast_reading_and_raises_stop():
    basis = scan.Basis(None, {"HDB": {"shares": 1, "cost": 100}}, 0, {"HDB": {"stop": 100}},
                       ["HDB"], {}, {"HDB": NOW.isoformat()})
    state = fastbeat.FastState.empty(DAY, basis)
    row = {**quote(103), "reference": 103, "ceiling": 110, "floor": 90}
    state = fastbeat.beat(state, {"HDB": row}, {}, NOW)

    state = fastbeat.beat(state, {"HDB": {**row, "price": 99}}, {}, NOW.replace(second=5))

    assert state.readings["HDB"].price == 99
    assert ("HDB", "stop") in state.alerts


def test_same_board_time_websocket_quote_in_slow_scan_replaces_the_stored_price():
    basis = scan.Basis(None, {"HDB": {"shares": 1, "cost": 100}}, 0, {"HDB": {"stop": 100}},
                       ["HDB"], {}, {"HDB": NOW.isoformat()})
    state = fastbeat.FastState.empty(DAY, basis)
    row = {**quote(103), "reference": 103, "ceiling": 110, "floor": 90}
    state = fastbeat.beat(state, {"HDB": row}, {}, NOW)
    scan_basis = scan.Basis(None, basis.held, basis.cash, basis.levels, basis.symbols, basis.index_prev,
                            {"HDB": NOW.isoformat()})
    result = scan.Scan("VN30", DAY, "10:00", {}, {}, [], [], [], basis=scan_basis)
    result.quotes = {"HDB": {"price": 99, "ref": 103, "ceil": 110, "floor": 90, "source": "websocket"}}

    merged = fastbeat.merge_scan(state, result, NOW.replace(second=5), object(), set(), [])

    assert merged.readings["HDB"].price == 99


def test_a_late_slow_scan_does_not_bring_back_an_older_price_of_the_same_board_time():
    # With the price board's stream lost, ``board_at`` stands still while the match history moves the price.
    basis = scan.Basis(None, {"HDB": {"shares": 1, "cost": 100}}, 0, {"HDB": {"stop": 100}},
                       ["HDB"], {}, {"HDB": NOW.isoformat()})
    row = {**quote(103), "reference": 103, "ceiling": 110, "floor": 90}
    state = fastbeat.beat(fastbeat.FastState.empty(DAY, basis), {"HDB": row}, {}, NOW)
    # the scan reads 103 here and is still running when the next beat reads 99
    result = scan.Scan("VN30", DAY, "10:00", {}, {}, [], [], [], basis=basis)
    result.quotes = {"HDB": {"price": 103, "ref": 103, "ceil": 110, "floor": 90, "source": "websocket"}}
    state = fastbeat.beat(state, {"HDB": {**row, "price": 99}}, {}, NOW.replace(second=5))

    merged = fastbeat.merge_scan(state, result, NOW.replace(second=10), object(), set(), [])

    assert merged.readings["HDB"].price == 99
