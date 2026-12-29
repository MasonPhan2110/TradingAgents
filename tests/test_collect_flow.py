"""Supply and demand in 15-minute windows, four investor groups, collected with the bars and the tape."""

import inspect
import logging
import time
from datetime import datetime

import pytest

from tests.test_collect import DAY, Tcbs, _bar, _rows, _run, _ticks, config  # noqa: F401
from tradingagents import collect, rank
from tradingagents.dataflows.errors import VendorNotConfiguredError

pytestmark = pytest.mark.unit

GROUPS = ("sheep", "wolf", "shark", "all")
TODAY = "2026-11-04"


def _minute(clock="09:15", buy=60, sell=40, day=TODAY):
    at = datetime.fromisoformat(f"{day}T{clock}:00").replace(tzinfo=rank.HANOI)
    return {"t": clock, "s": int(at.timestamp()), "bu": buy, "sd": sell}


def _tcbs(groups=GROUPS, rows=None, symbol="HDB", pages=None):
    """Bars of 250 shares, a tape that agrees, and each of ``groups`` with ``rows``."""
    tcbs = Tcbs(pages or {symbol: DAY}, _ticks(2, 125))
    for group in groups:
        tcbs.flow[symbol, group] = [_minute(), _minute("09:31", 30, 20)] if rows is None else rows
    return tcbs


def _flow_calls(tcbs):
    return [p["type"] for path, p in tcbs.calls if path.endswith("/bsa-ext")]


def _record(config, symbol="HDB"):  # noqa: F811
    got = _rows(config, "SELECT day, status, rows, requests, detail FROM collect_runs "
                        f"WHERE kind = 'flow_15m' AND symbol = '{symbol}'")
    return got[0] if got else None


def _stored(config, what="day, investor_group, time, buy_volume, sell_volume, buy_total, sell_total"):  # noqa: F811
    return _rows(config, f"SELECT {what} FROM flow_15m ORDER BY day, investor_group, time")


def test_the_four_groups_are_stored_under_the_session_day(config):  # noqa: F811
    tcbs = _tcbs()
    result = _run(config, tcbs)
    assert _flow_calls(tcbs) == list(GROUPS)
    assert all(p["timeWindow"] == 15 for path, p in tcbs.calls if path.endswith("/bsa-ext"))
    assert [r for r in _stored(config) if r[1] == "all"] == [
        (TODAY, "all", "09:15:00", 60.0, 40.0, 60.0, 40.0), (TODAY, "all", "09:30:00", 30.0, 20.0, 90.0, 60.0)]
    assert len(_stored(config)) == 8
    assert _record(config)[:4] == (TODAY, "ok", 8, 4)
    assert result.new_statuses["flow_15m"] == {"ok": ["HDB"]} and result.new_rows["flow_15m"] == 8
    assert result.new_requests == 4
    assert _rows(config, "SELECT kind FROM collect_runs WHERE symbol = 'HDB' ORDER BY rowid")[0] == ("ticks",)
    # What speaks of the tape and bars is as before.
    assert result.statuses == {"ok": ["HDB"]} and result.tick_rows == 2 and result.bars_added == 2


def test_an_ok_item_is_not_asked_again(config):  # noqa: F811
    tcbs = _tcbs()
    _run(config, tcbs)
    before = _rows(config, "SELECT * FROM flow_15m"), _record(config)
    tcbs.calls.clear()
    result = _run(config, tcbs)
    assert _flow_calls(tcbs) == [] and result.new_requests == 0
    assert result.new_statuses["flow_15m"] == {"already": ["HDB"]} and result.new_rows["flow_15m"] == 0
    assert (_rows(config, "SELECT * FROM flow_15m"), _record(config)) == before


def test_a_listing_without_bars_is_not_asked(config):  # noqa: F811
    tcbs = Tcbs()
    result = _run(config, tcbs)
    assert _flow_calls(tcbs) == [] and "flow_15m" not in result.new_statuses


def test_missing_groups_make_it_partial_and_it_is_tried_again(config, caplog):  # noqa: F811
    tcbs = _tcbs(("sheep", "all"))
    with caplog.at_level(logging.WARNING):
        result = _run(config, tcbs)
    assert result.new_statuses["flow_15m"] == {"partial": ["HDB"]}
    day, status, rows, _requests, detail = _record(config)
    assert (status, rows) == ("partial", 4) and "wolf" in detail and "shark" in detail and "sheep" not in detail
    assert "HDB" in caplog.text
    tcbs = _tcbs()
    _run(config, tcbs)
    assert _record(config)[1] == "ok" and len(_stored(config)) == 8


def test_no_group_with_rows_is_empty_without_a_warning(config, caplog):  # noqa: F811
    with caplog.at_level(logging.WARNING):
        result = _run(config, _tcbs(()))
    assert result.new_statuses["flow_15m"] == {"empty": ["HDB"]} and _stored(config) == []
    assert _record(config)[1] == "empty" and caplog.records == []


@pytest.mark.parametrize("bad,status", [
    ({"t": "09:45", "bu": 1, "sd": 1}, "undated"),
    (_minute("09:45", day="2026-11-03"), "mismatch"),
])
def test_one_row_without_the_session_s_date_stores_nothing(config, caplog, bad, status):  # noqa: F811
    tcbs = _tcbs()
    tcbs.flow["HDB", "shark"].append(bad)
    with caplog.at_level(logging.WARNING):
        result = _run(config, tcbs)
    assert result.new_statuses["flow_15m"] == {status: ["HDB"]} and result.new_rows["flow_15m"] == 0
    assert _stored(config) == [] and _record(config)[1] == status and _record(config)[4]
    assert "HDB" in caplog.text
    assert result.stopped is None and result.statuses == {"ok": ["HDB"]} and len(_rows(config, "SELECT * FROM ticks")) == 2


def test_yesterday_s_rows_are_stored_for_neither_day(config):  # noqa: F811
    result = _run(config, _tcbs(rows=[_minute(day="2026-11-03")]))
    assert result.new_statuses["flow_15m"] == {"mismatch": ["HDB"]} and _stored(config) == []


@pytest.mark.parametrize("volume,status", [(263, "mismatch"), (262, "ok"), (10, "ok")])
def test_the_all_group_may_not_exceed_the_day_s_bars(config, volume, status):  # noqa: F811
    tcbs = _tcbs(rows=[_minute(buy=5, sell=0)])
    tcbs.flow["HDB", "all"] = [_minute(buy=volume - 100, sell=50), _minute("09:31", 50, 0)]   # the bars say 250
    result = _run(config, tcbs)
    assert result.new_statuses["flow_15m"] == {status: ["HDB"]}
    assert bool(_stored(config)) == (status == "ok")


@pytest.mark.parametrize("groups,rows", [
    (("sheep", "wolf", "shark"), None),
    (GROUPS, [_minute(buy="x", sell=10_000)]),
])
def test_without_the_all_group_s_volume_the_day_is_still_proven_by_the_stamps(config, groups, rows):  # noqa: F811
    result = _run(config, _tcbs(groups, rows))
    assert result.new_statuses["flow_15m"] == {("ok" if rows else "partial"): ["HDB"]}
    assert _stored(config) and "not compared" in _record(config)[4]


def test_a_minute_without_its_clock_takes_it_from_the_stamp(config):  # noqa: F811
    untimed = {k: v for k, v in _minute("09:17", 1, 2).items() if k != "t"}
    _run(config, _tcbs(rows=[_minute(), untimed]))
    assert [r for r in _stored(config) if r[1] == "all"] == [(TODAY, "all", "09:15:00", 61.0, 42.0, 61.0, 42.0)]


@pytest.mark.parametrize("now", [
    datetime(2026, 11, 7, 20, 0, tzinfo=rank.HANOI),     # Saturday
    datetime(2026, 11, 9, 8, 30, tzinfo=rank.HANOI),     # Monday, before the open
])
def test_a_pass_after_friday_s_session_stores_friday_s(config, monkeypatch, now):  # noqa: F811
    monkeypatch.setattr(rank, "hanoi_now", lambda: now)
    bars = [_bar("2026-11-06T02:15:00.000Z", 250)]
    result = _run(config, _tcbs(rows=[_minute(day="2026-11-06")], pages={"HDB": bars}))
    assert result.new_statuses["flow_15m"] == {"ok": ["HDB"]}
    assert {r[0] for r in _stored(config)} == {"2026-11-06"} and _record(config)[0] == "2026-11-06"


def test_a_refusal_midway_keeps_what_was_stored_and_the_tape(config):  # noqa: F811
    _run(config, _tcbs(("sheep", "all")))                                         # partial: tried again
    held = _rows(config, "SELECT * FROM flow_15m"), _record(config)
    conn = collect.connect(config)
    with conn:
        conn.execute("DELETE FROM ticks")
        conn.execute("DELETE FROM collect_runs WHERE kind = 'ticks'")
    conn.close()
    tcbs = _tcbs(rows=[_minute(buy=1, sell=1)])

    def refusing(path, params):
        if params.get("type") == "shark":                                         # the third group
            raise VendorNotConfiguredError("run login")
        return tcbs(path, params)

    result = _run(config, refusing, ("HDB", "FPT"))
    assert result.stopped.startswith("HDB:")
    assert (_rows(config, "SELECT * FROM flow_15m"), _record(config)) == held
    assert result.statuses == {"ok": ["HDB"]} and result.tick_rows == 2
    assert result.new_requests == 3 and "flow_15m" not in result.new_statuses
    assert not any(p.get("ticker") == "FPT" for _path, p in tcbs.calls)
    result = _run(config, tcbs)                                                   # the next pass carries on
    assert result.new_statuses["flow_15m"] == {"ok": ["HDB"]}


def test_a_worse_retry_keeps_the_better_rows_and_warns(config, caplog):  # noqa: F811
    _run(config, _tcbs(("all",)))
    held = _rows(config, "SELECT * FROM flow_15m"), _record(config)
    with caplog.at_level(logging.WARNING):
        result = _run(config, _tcbs(()))
    assert result.new_statuses["flow_15m"] == {"empty": ["HDB"]} and result.new_rows["flow_15m"] == 0
    assert (_rows(config, "SELECT * FROM flow_15m"), _record(config)) == held
    assert "HDB" in caplog.text


@pytest.mark.parametrize("rate,interval", [(1000, 1 / 9), (collect.RATE, 1 / 3)])
def test_a_pass_sends_at_most_nine_requests_a_second(config, monkeypatch, rate, interval):  # noqa: F811
    made, slept = [], []

    class Spy(collect.Client):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            made.append(self)

    monkeypatch.setattr(collect, "Client", Spy)
    collect.run(config, ["HDB"], rate=rate, get=_tcbs(), sleep=slept.append)
    assert made[0].interval == pytest.approx(interval)
    assert slept and max(slept) <= interval and max(slept) > interval - 0.05


def test_a_partial_retry_replaces_the_rows_whole(config):  # noqa: F811
    _run(config, _tcbs(("sheep", "all")))
    _run(config, _tcbs(("wolf", "all"), rows=[_minute("10:00", 1, 1)]))
    assert _stored(config, "investor_group, time") == [("all", "10:00:00"), ("wolf", "10:00:00")]
    assert _record(config)[1:3] == ("partial", 2)


def test_a_refusal_on_a_first_pass_stores_no_part_of_the_listing(config):  # noqa: F811
    tcbs = _tcbs()

    def refusing(path, params):
        if params.get("type") == "all":                                           # the last group
            raise VendorNotConfiguredError("run login")
        return tcbs(path, params)

    result = _run(config, refusing)
    assert result.stopped.startswith("HDB:")
    assert _stored(config) == [] and _record(config) is None


def test_run_keeps_its_parameters_and_result_its_new_defaults():
    parameters = inspect.signature(collect.run).parameters
    assert {name: p.default for name, p in parameters.items()} == {
        "config": inspect.Parameter.empty, "symbols": inspect.Parameter.empty, "backfill": False, "rate": 3.0,
        "get": None, "sleep": time.sleep, "progress": None, "no_session": False}
    result = collect.Result()
    assert (result.new_statuses, result.new_rows, result.new_requests) == ({}, {}, 0)
