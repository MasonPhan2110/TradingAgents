"""End-to-end checks of the REST gap-filling through collect's real checks (AC-14, 17, 20, 32, 33)."""

from datetime import date, datetime, timedelta

import pytest

from tradingagents import collect
from tradingagents.dataflows import order_flow
from tradingagents.dataflows.errors import VendorNotConfiguredError

DAY = "2026-11-06"  # a Friday
PARTS = ("active", "intraday", "groups", "foreign", "large_trades", "price_levels", "average_price",
         "order_book", "put_through")


@pytest.fixture(autouse=True)
def reset_request_pacer(monkeypatch):
    monkeypatch.setattr(order_flow, "_PACE_LAST", None)


def _config(tmp_path):
    return {"market_db_path": str(tmp_path / "market.db"), "results_dir": str(tmp_path)}


def _weekdays_before(count):
    cursor, out = date.fromisoformat(DAY), []
    while len(out) < count:
        cursor -= timedelta(days=1)
        if cursor.weekday() < 5:
            out.append(cursor.isoformat())
    return out


def _served(tape_volume=200, flow_day=DAY):
    """A fake ``get``: minute bars of 200 shares, a tape and supply/demand minutes."""
    stamp = int(datetime.fromisoformat(f"{flow_day}T14:45:00+07:00").timestamp())

    def get(path, params):
        if path.endswith("/stock/bars"):
            return {"data": [{"tradingDate": f"{DAY}T07:45:00Z", "open": 100, "high": 100, "low": 100,
                              "close": 100, "volume": 200}]}
        if path.endswith("/his/paging"):
            return {"data": [{"t": "14:45:00", "p": 100, "v": tape_volume, "a": "BU"}], "total": 1}
        if path.endswith("/bsa-ext"):
            return {"data": [{"s": stamp, "t": "14:45", "bu": 120, "sd": 80}]}
        return {}

    return get


def _live(tmp_path, get):
    return order_flow.build("FPT.VN", DAY, config=_config(tmp_path), get=get,
                            now=datetime.fromisoformat(f"{DAY}T16:00:00+07:00"))


@pytest.mark.parametrize(("volume", "used"), [(191, True), (209, True), (189, False), (211, False)])
def test_served_tape_is_used_only_within_the_tolerance_of_the_bars(tmp_path, volume, used):
    """AC-20: collect's own volume check decides, and a failed tape leaves the flow alone."""
    flow = _live(tmp_path, _served(tape_volume=volume))

    assert ("missing" not in flow["large_trades"]) is used
    if not used:
        assert f"tape {volume}, bars 200" in flow["large_trades"]["missing"]
    assert flow["active"]["day"]["buy_volume"] == 120


def test_served_windows_of_another_day_are_not_used(tmp_path):
    """AC-20: row timestamps prove the day; the tape is unaffected."""
    flow = _live(tmp_path, _served(flow_day="2026-11-05"))

    assert "rows dated 2026-11-05" in flow["intraday"]["missing"]
    assert "buy_volume" not in flow["active"].get("day", {})
    assert flow["price_levels"]["levels"][0]["volume"] == 200


@pytest.mark.parametrize("stored", ["older_ratios", "summary", "windows", "ticks"])
def test_signed_out_marks_every_missing_part_and_keeps_the_stored_one(tmp_path, stored):
    """AC-32: whatever one kind of data is stored, each missing part says why and how to sign in."""
    config = _config(tmp_path)
    conn = collect.connect(config)
    if stored == "older_ratios":
        conn.execute("INSERT INTO flow_ratio_1d VALUES ('FPT', '2026-11-05', 'all', .5, .5, 1, 'bsa-month')")
    elif stored == "summary":
        conn.execute(f"INSERT INTO day_summary VALUES ({', '.join('?' * 25)})",
                     ("FPT", DAY, *([100] * 6), 200, 20000, 10, 5, 500, *([100, 10] * 6)))
    elif stored == "windows":
        conn.execute("INSERT INTO flow_15m VALUES ('FPT', ?, 'all', '14:45:00', 120, 80, 120, 80, .6, .4, 1.5)",
                     (DAY,))
    else:
        conn.execute("INSERT INTO ticks VALUES ('FPT', ?, 0, '14:45:00', 100, 200, 'BU', 120, 80)", (DAY,))
        conn.execute("INSERT INTO collect_runs VALUES ('FPT', ?, 'ticks', 'ok', 1, 0, '', '')", (DAY,))
    conn.commit()
    conn.close()

    def signed_out(path, params):
        raise VendorNotConfiguredError("not signed in")

    flow = _live(tmp_path, signed_out)

    missing = [part for part in PARTS if "missing" in flow[part]]
    assert 0 < len(missing) < len(PARTS)
    for part in missing:
        assert flow[part]["missing"].startswith("DATA_UNAVAILABLE"), part
        assert "tradingagents login tcbs" in flow[part]["missing"], part
    lines = order_flow.render(flow).splitlines()
    unexplained = [line for line in lines if line.startswith("Active flow: unavailable")
                   and "DATA_UNAVAILABLE" not in line]
    assert unexplained == []


def test_signed_out_with_nothing_stored_names_the_sign_in(monkeypatch, tmp_path):
    """AC-33: a configuration failure, not an invalid symbol."""
    config = _config(tmp_path)

    def signed_out(path, params):
        raise VendorNotConfiguredError("not signed in")

    _, error = order_flow._build("FPT.VN", DAY, config=config, get=signed_out,
                                 now=datetime.fromisoformat(f"{DAY}T16:00:00+07:00"))

    assert type(error) is VendorNotConfiguredError
    assert "tradingagents login tcbs" in str(error)


def test_a_fully_collected_friday_sends_nothing_after_the_close(tmp_path):
    """AC-14: every part recorded for the listing and day."""
    config = _config(tmp_path)
    conn = collect.connect(config)
    runs = [("FPT", kind) for kind in ("ticks", "flow_15m", "day_summary", "flow_ratio_1d")]
    runs += [("HOSE", "put_through"), ("HNX", "put_through"), ("UPCOM", "put_through")]
    conn.executemany("INSERT INTO collect_runs VALUES (?, ?, ?, ?, 0, 0, '', '')",
                     [(name, DAY, kind, "empty" if kind == "put_through" else "ok") for name, kind in runs])
    conn.commit()
    conn.close()
    calls = []

    _live(tmp_path, lambda path, params: calls.append(path) or {})

    assert calls == []


@pytest.mark.parametrize(("held", "asked"), [
    (_weekdays_before(20), 0),
    (_weekdays_before(21)[:19] + _weekdays_before(21)[20:], 4),  # the 20th weekday back is missing
])
def test_month_is_asked_again_when_one_of_the_latest_twenty_weekdays_lacks_a_ratio(tmp_path, held, asked):
    """AC-17: the boundary of the 20 weekdays, with a month recorded on an earlier day."""
    config = _config(tmp_path)
    conn = collect.connect(config)
    runs = [("FPT", kind) for kind in ("ticks", "flow_15m", "day_summary")]
    runs += [("HOSE", "put_through"), ("HNX", "put_through"), ("UPCOM", "put_through")]
    conn.executemany("INSERT INTO collect_runs VALUES (?, ?, ?, 'ok', 0, 0, '', '')",
                     [(name, DAY, kind) for name, kind in runs])
    conn.execute("INSERT INTO collect_runs VALUES ('FPT', '2026-10-30', 'flow_ratio_1d', 'ok', 0, 0, '', '')")
    conn.executemany("INSERT INTO flow_ratio_1d VALUES ('FPT', ?, 'all', .5, .5, 1, 'bsa-month')",
                     [(day,) for day in held])
    conn.commit()
    conn.close()
    calls = []

    _live(tmp_path, lambda path, params: calls.append(path) or {})

    assert len(calls) == asked
    assert all(path.endswith("/bsa-month") for path in calls), calls
