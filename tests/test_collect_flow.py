"""The day's other data, collected with the bars and the tape: supply and demand in 15-minute windows of
four investor groups, a month of its ratios, and the day's summary from the board."""

import inspect
import logging
import re
import time
from datetime import datetime

import pytest

from tests.test_collect import DAY, Tcbs, _bar, _rows, _run, _ticks, config  # noqa: F401
from tradingagents import collect, rank
from tradingagents.dataflows.errors import VendorNotConfiguredError, VendorUnavailableError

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
    assert result.new_requests == 4 + 4 + 1 + 3                                 # with the month, board and floors
    assert _rows(config, "SELECT kind FROM collect_runs WHERE symbol = 'HDB' ORDER BY rowid")[0] == ("ticks",)
    # What speaks of the tape and bars is as before.
    assert result.statuses == {"ok": ["HDB"]} and result.tick_rows == 2 and result.bars_added == 2


def test_an_ok_item_is_not_asked_again(config):  # noqa: F811
    tcbs = _tcbs()
    _run(config, tcbs)
    before = _rows(config, "SELECT * FROM flow_15m"), _record(config)
    tcbs.calls.clear()
    result = _run(config, tcbs)
    assert _flow_calls(tcbs) == [] and result.new_requests == 4 + 1 + 3          # month, board, floors were empty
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


# --- the day's summary from the board ---------------------------------------------

def _quote(symbol="HDB", volume=250, **more):
    return {"symbol": symbol, "matchPrice": 21_900, "refPrice": 21_500, "open": 21_600, "high": 22_000,
            "low": 21_550, "avg": 21_800, "totalVol": volume, "totalVal": 5_450_000, "buyForeignQtty": 70,
            "sellForeignQtty": 30, "room": 1_000, "bidPrice01": 21_850, "bidQtty01": 500,
            "bidPrice02": 21_800, "bidQtty02": 600, "bidPrice03": 21_750, "bidQtty03": 700,
            "offerPrice01": 21_900, "offerQtty01": 800, **more}


def _boarded(*quotes, day="04/11/2026", pages=None):
    """Bars of 250 shares for each quoted listing (or ``pages``) and the board's answer."""
    tcbs = Tcbs(pages if pages is not None else {q["symbol"]: DAY for q in quotes}, _ticks(2, 125))
    tcbs.board = {"tradingDate": day, "data": list(quotes)}
    return tcbs


def _board_calls(tcbs):
    return [params for path, params in tcbs.calls if path.endswith("/tickerCommons")]


def _summaries(config, what="symbol, day, close, volume"):  # noqa: F811
    return _rows(config, f"SELECT {what} FROM day_summary ORDER BY symbol, day")


def _records(config, kind="day_summary", what="symbol, day, status, rows, requests"):  # noqa: F811
    return _rows(config, f"SELECT {what} FROM collect_runs WHERE kind = '{kind}' ORDER BY symbol, day")


def test_the_listings_are_read_together_and_stored_one_row_each(config):  # noqa: F811
    tcbs = _boarded(_quote("HDB"), _quote("FPT"), _quote("SHS", room=0))       # SHS: held outside VN30
    said = []
    result = _run(config, tcbs, ("HDB", "FPT", "SHS"), progress=said.append)
    assert _board_calls(tcbs) == [{"tickers": "HDB,FPT,SHS"}]
    assert _summaries(config, "*")[1] == (
        "HDB", TODAY, 21_500, 21_600, 22_000, 21_550, 21_900, 21_800, 250, 5_450_000, 70, 30, 1_000,
        21_850, 500, 21_800, 600, 21_750, 700, 21_900, 800, None, None, None, None)
    assert _summaries(config, "symbol, foreign_room")[2] == ("SHS", 0)
    assert _records(config) == [("FPT", TODAY, "ok", 1, 0), ("HDB", TODAY, "ok", 1, 1), ("SHS", TODAY, "ok", 1, 0)]
    assert result.new_statuses["day_summary"] == {"ok": ["HDB", "FPT", "SHS"]} and result.new_rows["day_summary"] == 3
    assert result.new_requests == result.requests - sum(
        1 for path, _p in tcbs.calls if path.endswith(("/bars", "/paging")))
    assert len(said) == 3 + 1 + 3 and [m for m in said if re.search(r"\(\d+/\d+\)", m)] == ["HDB (1/3)", "FPT (2/3)", "SHS (3/3)"]


def test_an_unreadable_room_is_null(config):  # noqa: F811
    _run(config, _boarded(_quote(room="-")))
    assert _summaries(config, "foreign_room") == [(None,)]


def test_one_listing_s_disagreement_does_not_affect_the_others(config, caplog):  # noqa: F811
    tcbs = _boarded(_quote("HDB", 262), _quote("FPT", 263), pages={"HDB": DAY, "FPT": DAY, "SHS": DAY})
    with caplog.at_level(logging.WARNING):
        result = _run(config, tcbs, ("HDB", "FPT", "SHS"))
    assert result.new_statuses["day_summary"] == {"ok": ["HDB"], "mismatch": ["FPT"], "empty": ["SHS"]}
    assert [r[0] for r in _summaries(config)] == ["HDB"]
    assert [(r[0], r[2]) for r in _records(config)] == [("FPT", "mismatch"), ("HDB", "ok"), ("SHS", "empty")]
    assert "FPT" in caplog.text and "SHS" not in caplog.text
    tcbs = _boarded(_quote("FPT"), pages={"HDB": DAY, "FPT": DAY, "SHS": DAY})
    _run(config, tcbs, ("HDB", "FPT", "SHS"))
    assert _board_calls(tcbs) == [{"tickers": "FPT,SHS"}]                      # what is ok is not asked again
    assert [r[0] for r in _summaries(config)] == ["FPT", "HDB"]
    assert _records(config)[0][2:] == ("ok", 1, 1)


def test_nothing_is_asked_of_the_board_once_all_are_ok(config):  # noqa: F811
    tcbs = _boarded(_quote())
    _run(config, tcbs)
    held = _summaries(config, "*"), _records(config)
    tcbs.calls.clear()
    said = []
    result = _run(config, tcbs, progress=said.append)
    assert _board_calls(tcbs) == [] and result.new_statuses["day_summary"] == {"already": ["HDB"]}
    assert (_summaries(config, "*"), _records(config)) == held


@pytest.mark.parametrize("volume,status", [(0, "ok"), (None, "ok"), (10, "mismatch")])
def test_a_listing_without_bars_on_the_pass_s_day_is_stored_only_if_it_did_not_trade(config, volume, status):  # noqa: F811
    old = [_bar("2026-11-03T02:15:00.000Z", 250)]
    tcbs = _boarded(_quote("HDB"), _quote("FPT", volume), pages={"HDB": DAY, "FPT": old})
    result = _run(config, tcbs, ("HDB", "FPT"))
    assert result.new_statuses["day_summary"]["ok"][0] == "HDB"
    assert "FPT" in result.new_statuses["day_summary"][status]
    assert [(r[0], r[1]) for r in _summaries(config)] == ([("FPT", TODAY)] if status == "ok" else []) + [("HDB", TODAY)]


@pytest.mark.parametrize("day,status", [(None, "undated"), ("03/11/2026", "mismatch")])
def test_a_board_not_dated_the_pass_s_day_stores_nothing(config, day, status):  # noqa: F811
    result = _run(config, _boarded(_quote(), day=day))
    assert result.new_statuses["day_summary"] == {status: ["HDB"]} and _summaries(config) == []
    assert _records(config, what="status, detail")[0][0] == status and _records(config, what="detail")[0][0]


def test_a_day_that_is_not_closed_stores_no_summary(config, monkeypatch):  # noqa: F811
    monkeypatch.setattr(rank, "hanoi_now", lambda: datetime(2026, 11, 4, 10, 0, tzinfo=rank.HANOI))
    result = _run(config, _boarded(_quote()), no_session=True)
    assert result.new_statuses["day_summary"] == {"mismatch": ["HDB"]} and _summaries(config) == []


def test_before_the_open_on_monday_the_new_board_is_neither_day_s(config, monkeypatch):  # noqa: F811
    monkeypatch.setattr(rank, "hanoi_now", lambda: datetime(2026, 11, 9, 8, 30, tzinfo=rank.HANOI))
    friday = [_bar("2026-11-06T02:15:00.000Z", 250)]
    result = _run(config, _boarded(_quote(volume=0), day="09/11/2026", pages={"HDB": friday}))
    assert result.new_statuses["day_summary"] == {"mismatch": ["HDB"]} and _summaries(config) == []


def test_a_board_with_no_rows_leaves_every_listing_empty(config):  # noqa: F811
    result = _run(config, _boarded(pages={"HDB": DAY, "FPT": DAY}), ("HDB", "FPT"))
    assert result.new_statuses["day_summary"] == {"empty": ["HDB", "FPT"]} and result.stopped is None


def test_a_refused_board_stops_the_pass_under_the_first_listing_asked(config):  # noqa: F811
    tcbs = _boarded(_quote("HDB"), _quote("FPT"))
    tcbs.fail["tickerCommons"] = VendorNotConfiguredError("run login")
    result = _run(config, tcbs, ("HDB", "FPT"))
    assert result.stopped.startswith("HDB:") and _records(config) == []
    assert result.statuses == {"ok": ["HDB", "FPT"]} and len(_records(config, "flow_15m")) == 2
    assert result.new_requests == result.requests - 4                          # a bars page and a tape page each


def test_no_board_after_a_refusal_or_without_bars(config):  # noqa: F811
    tcbs = _boarded(_quote("HDB"), _quote("FPT"))
    tcbs.fail["FPT"] = VendorNotConfiguredError("run login")
    _run(config, tcbs, ("HDB", "FPT"))
    assert _board_calls(tcbs) == [] and _records(config) == []
    tcbs = Tcbs()
    _run(config, tcbs, ("SSI",))
    assert _board_calls(tcbs) == []


# --- the month of ratios ----------------------------------------------------------

def _ratio(day="03/11", buy=0.6):
    return {"t": day, "bup": buy, "sdp": round(1 - buy, 2), "bsr": 1.5}


def _monthly(groups=GROUPS, rows=None, pages=None):
    tcbs = Tcbs(pages or {"HDB": DAY}, _ticks(2, 125))
    for group in groups:
        tcbs.month["HDB", group] = [_ratio("02/11"), _ratio()] if rows is None else rows
    return tcbs


def _month_calls(tcbs):
    return [p["type"] for path, p in tcbs.calls if path.endswith("/bsa-month")]


def _ratios(config, what="day, investor_group, buy_ratio, sell_ratio, buy_sell_ratio, source"):  # noqa: F811
    return _rows(config, f"SELECT {what} FROM flow_ratio_1d ORDER BY day, investor_group")


def test_the_month_is_stored_once(config, monkeypatch):  # noqa: F811
    tcbs = _monthly()
    result = _run(config, tcbs)
    assert _month_calls(tcbs) == list(GROUPS)
    assert _ratios(config)[0] == ("2026-11-02", "all", 0.6, 0.4, 1.5, "bsa-month") and len(_ratios(config)) == 8
    assert _records(config, "flow_ratio_1d") == [("HDB", TODAY, "ok", 8, 4)]
    assert result.new_statuses["flow_ratio_1d"] == {"ok": ["HDB"]} and result.new_rows["flow_ratio_1d"] == 8
    assert _rows(config, "SELECT * FROM flow_15m") == []                       # no volume is made up
    tcbs.calls.clear()
    tcbs.pages["HDB"] = DAY + [_bar("2026-11-05T02:15:00.000Z", 250)]          # a later day
    monkeypatch.setattr(rank, "hanoi_now", lambda: datetime(2026, 11, 5, 15, 30, tzinfo=rank.HANOI))
    result = _run(config, tcbs)
    assert _month_calls(tcbs) == [] and result.new_statuses["flow_ratio_1d"] == {"already": ["HDB"]}


@pytest.mark.parametrize("now,no_session,kept", [
    (datetime(2026, 11, 4, 8, 30, tzinfo=rank.HANOI), False, ["2026-11-03"]),
    (datetime(2026, 11, 4, 10, 0, tzinfo=rank.HANOI), True, ["2026-11-03"]),
    (datetime(2026, 11, 4, 15, 0, tzinfo=rank.HANOI), False, ["2026-11-03", TODAY]),
])
def test_only_closed_days_of_the_month_are_stored(config, monkeypatch, now, no_session, kept):  # noqa: F811
    monkeypatch.setattr(rank, "hanoi_now", lambda: now)
    bars = [_bar("2026-11-03T02:15:00.000Z", 250)] + DAY                       # before 09:15 only the 3rd's are served
    _run(config, _monthly(rows=[_ratio(), _ratio("04/11")], pages={"HDB": bars}), no_session=no_session)
    assert [r[0] for r in _ratios(config, "DISTINCT day")] == kept


def test_a_partial_month_is_tried_again_and_older_days_stay(config, caplog, monkeypatch):  # noqa: F811
    monkeypatch.setattr(rank, "hanoi_now", lambda: datetime(2026, 11, 4, 8, 30, tzinfo=rank.HANOI))
    bars = {"HDB": [_bar("2026-11-03T02:15:00.000Z", 250)]}
    tcbs = _monthly(("sheep", "all"), pages=bars)
    tcbs.month["HDB", "wolf"] = [_ratio("04/11")]                              # today's only: not closed
    with caplog.at_level(logging.WARNING):
        result = _run(config, tcbs)
    assert result.new_statuses["flow_ratio_1d"] == {"partial": ["HDB"]}
    detail = _records(config, "flow_ratio_1d", "detail")[0][0]
    assert "wolf" in detail and "shark" in detail and "sheep" not in detail and "month" in caplog.text
    tcbs = _monthly(rows=[_ratio(buy=0.7)], pages=bars)
    _run(config, tcbs)
    assert _month_calls(tcbs) == list(GROUPS)
    assert _ratios(config, "day, buy_ratio") == [("2026-11-02", 0.6)] * 2 + [("2026-11-03", 0.7)] * 4
    assert _records(config, "flow_ratio_1d")[0][2] == "ok"


def test_a_month_with_nothing_is_empty_without_a_warning_and_tried_again(config, caplog):  # noqa: F811
    tcbs = _monthly(())
    with caplog.at_level(logging.WARNING):
        result = _run(config, tcbs)
        _run(config, tcbs)
    assert result.new_statuses["flow_ratio_1d"] == {"empty": ["HDB"]} and _ratios(config) == []
    assert _month_calls(tcbs) == list(GROUPS) * 2 and caplog.records == []


def test_a_refusal_midway_stores_no_part_of_the_month(config):  # noqa: F811
    tcbs = _monthly()

    def refusing(path, params):
        if path.endswith("/bsa-month") and params["type"] == "shark":
            raise VendorNotConfiguredError("run login")
        return tcbs(path, params)

    result = _run(config, refusing)
    assert result.stopped.startswith("HDB:")
    assert _ratios(config) == [] and _records(config, "flow_ratio_1d") == []
    assert result.new_requests == 4 + 3 and "flow_ratio_1d" not in result.new_statuses


def test_a_listing_without_bars_is_asked_no_month(config):  # noqa: F811
    tcbs = Tcbs()
    result = _run(config, tcbs)
    assert _month_calls(tcbs) == [] and "flow_ratio_1d" not in result.new_statuses


# --- boundaries of the summary ----------------------------------------------------

def test_thirty_listings_take_one_board_request(config):  # noqa: F811
    symbols = [f"A{i:02d}" for i in range(30)]
    tcbs = _boarded(*(_quote(s) for s in symbols))
    result = _run(config, tcbs, symbols)
    assert [p["tickers"].split(",") for p in _board_calls(tcbs)] == [symbols]
    assert result.new_rows["day_summary"] == 30 and len(_summaries(config)) == 30
    assert sum(r[0] for r in _records(config, what="requests")) == 1


@pytest.mark.parametrize("volume,status", [(238, "ok"), (237, "mismatch"), (None, "mismatch"), (0, "mismatch")])
def test_the_board_s_volume_may_not_fall_short_of_the_bars_either(config, volume, status):  # noqa: F811
    result = _run(config, _boarded(_quote(volume=volume), pages={"HDB": DAY}))       # the bars say 250
    assert result.new_statuses["day_summary"] == {status: ["HDB"]}
    assert bool(_summaries(config)) == (status == "ok")


# --- put-through deals ------------------------------------------------------------

FLOOR_NUMBERS = [1, 2, 3]                                                      # HOSE, HNX, UPCOM


def _match(symbol="HDB", volume=1_000, **more):
    return {"symbol": symbol, "price": 21_800, "vol": volume, "val": 21_800 * volume, "time": "14:05:00",
            "accumulatedValue": 21_800 * volume, **more}


def _dealing(deals=None, pages=None):
    """Bars of 250 shares, and each floor number of ``deals`` with its matches."""
    tcbs = Tcbs(pages or {"HDB": DAY}, _ticks(2, 125))
    tcbs.deals = {number: {"match": rows} for number, rows in (deals or {}).items()}
    return tcbs


def _floor_calls(tcbs):
    return [p["floor"] for path, p in tcbs.calls if path.endswith("/putThroughSnaps")]


def _deals(config, what="floor, day, seq, symbol, volume"):  # noqa: F811
    return _rows(config, f"SELECT {what} FROM put_through ORDER BY day, floor, seq")


def _floors(config, what="symbol, day, status, rows, requests"):  # noqa: F811
    return _records(config, "put_through", what)


def _at(monkeypatch, day, hour=15):
    monkeypatch.setattr(rank, "hanoi_now", lambda: datetime(2026, 11, day, hour, 30, tzinfo=rank.HANOI))


def test_every_match_of_the_three_floors_is_stored_in_tcbs_s_order(config):  # noqa: F811
    tcbs = _dealing({1: [_match("VIC", 500), _match("HDB", 300)], 2: [_match("SHS")], 3: [_match("BSR")]})
    tcbs.deals[1]["buyAdv"] = [{"symbol": "FPT", "price": 1, "vol": 1, "time": "20261104-03:00:00.000"}]
    said = []
    result = _run(config, tcbs, progress=said.append)
    assert _floor_calls(tcbs) == FLOOR_NUMBERS
    assert _deals(config) == [("HNX", TODAY, 0, "SHS", 1_000.0), ("HOSE", TODAY, 0, "VIC", 500.0),
                              ("HOSE", TODAY, 1, "HDB", 300.0), ("UPCOM", TODAY, 0, "BSR", 1_000.0)]
    assert _deals(config, "price, value, time, accumulated_value")[0] == (21_800.0, 21_800_000.0, "14:05:00",
                                                                         21_800_000.0)
    assert _floors(config) == [("HNX", TODAY, "ok", 1, 1), ("HOSE", TODAY, "ok", 2, 1), ("UPCOM", TODAY, "ok", 1, 1)]
    assert result.new_statuses["put_through"] == {"ok": ["HOSE", "HNX", "UPCOM"]}
    assert result.new_rows["put_through"] == 4
    # A floor is not counted as a listing on the web page.
    assert [m for m in said if re.fullmatch(r"\S+ \(\d+/\d+\)", m)] == ["HDB (1/1)"]


@pytest.mark.parametrize("answer", [{"match": []}, {}])                        # {}: no lists at all
def test_a_floor_without_deals_is_empty_and_the_others_are_stored(config, caplog, answer):  # noqa: F811
    tcbs = _dealing({1: [_match()], 3: [_match("BSR")]})
    tcbs.deals[2] = answer
    with caplog.at_level(logging.WARNING):
        result = _run(config, tcbs)
    assert result.new_statuses["put_through"] == {"ok": ["HOSE", "UPCOM"], "empty": ["HNX"]}
    assert [r[0] for r in _deals(config)] == ["HOSE", "UPCOM"] and caplog.records == []


def test_no_floor_is_asked_without_bars(config):  # noqa: F811
    tcbs = Tcbs()
    result = _run(config, tcbs)
    assert _floor_calls(tcbs) == [] and "put_through" not in result.new_statuses


@pytest.mark.parametrize("stamp,status", [
    ("20261104-07:05:00.000", "ok"), ("2026-11-04T14:05:00", "ok"), ("20261103-07:05:00.000", "mismatch")])
def test_deals_that_carry_a_date_must_all_be_the_session_day_s(config, monkeypatch, stamp, status):  # noqa: F811
    _at(monkeypatch, 5, 8)                                                     # a dated deal proves itself
    tcbs = _dealing({1: [_match(time="20261104-02:30:00.000"), _match(time=stamp)]})
    result = _run(config, tcbs)
    assert "HOSE" in result.new_statuses["put_through"][status]
    assert len(_deals(config)) == (2 if status == "ok" else 0)


@pytest.mark.parametrize("deals", [[_match()], [], [_match(time="20261104-07:05:00.000"), _match()]])
@pytest.mark.parametrize("day,hour,no_session", [(5, 8, False), (4, 11, True)])    # another day; not closed
def test_undated_deals_are_kept_only_on_their_own_closed_day(config, caplog, monkeypatch, deals, day, hour,  # noqa: F811
                                                             no_session):
    _at(monkeypatch, day, hour)
    with caplog.at_level(logging.WARNING):
        result = _run(config, _dealing({1: deals}), no_session=no_session)
    assert "HOSE" in result.new_statuses["put_through"]["undated"] and _deals(config) == []
    assert _floors(config, "status")[1] == ("undated",) and "HOSE" in caplog.text


@pytest.mark.parametrize("change,status", [({}, "mismatch"), ({"accumulatedValue": 1}, "ok"),
                                           ({"time": "14:06:00"}, "ok")])
def test_an_undated_list_identical_to_the_last_stored_one_is_refused(config, monkeypatch, change, status):  # noqa: F811
    _run(config, _dealing({1: [_match()], 2: [_match("SHS")]}))
    _at(monkeypatch, 6)                                                        # the 5th was not collected
    bars = {"HDB": DAY + [_bar("2026-11-06T02:15:00.000Z", 250)]}
    result = _run(config, _dealing({1: [_match(**change)], 2: [_match("SHS"), _match("SHS")]}, pages=bars))
    assert "HOSE" in result.new_statuses["put_through"][status]
    assert "HNX" in result.new_statuses["put_through"]["ok"]                   # one deal more: not the same list
    assert result.new_statuses["put_through"]["empty"] == ["UPCOM"]            # an empty list may repeat
    assert [r[:2] for r in _deals(config) if r[0] == "HOSE"][1:] == ([("HOSE", "2026-11-06")] if status == "ok" else [])


def test_an_empty_floor_stays_empty_when_tried_again_the_next_morning(config, caplog, monkeypatch):  # noqa: F811
    _run(config, _dealing({1: [_match()]}))
    _at(monkeypatch, 5, 8)
    tcbs = _dealing({1: [_match()]})
    with caplog.at_level(logging.WARNING):
        _run(config, tcbs)
    assert _floor_calls(tcbs) == [2, 3]                                        # HOSE is ok
    assert [r[:3] for r in _floors(config)] == [("HNX", TODAY, "empty"), ("HOSE", TODAY, "ok"),
                                                ("UPCOM", TODAY, "empty")]
    assert "kept" in caplog.text


# --- the pass as a whole ----------------------------------------------------------

def _full(symbols=("HDB",)):
    """A TCBS that gives every listing and floor something to store."""
    tcbs = _boarded(*(_quote(s) for s in symbols))
    for symbol in symbols:
        for group in GROUPS:
            tcbs.flow[symbol, group] = [_minute()]
            tcbs.month[symbol, group] = [_ratio()]
    tcbs.deals = {number: {"match": [_match()]} for number in FLOOR_NUMBERS}
    return tcbs


def _kept(config):  # noqa: F811
    """Everything stored, records without their time of writing."""
    tables = ("bars_1m", "ticks", "flow_15m", "flow_ratio_1d", "day_summary", "put_through")
    kept = {t: sorted(_rows(config, f"SELECT * FROM {t}"), key=repr) for t in tables}
    kept["collect_runs"] = sorted(_rows(config, "SELECT symbol, day, kind, status, rows FROM collect_runs"))
    return kept


def test_a_second_pass_with_everything_ok_asks_only_bars(config):  # noqa: F811
    _run(config, _full(("HDB", "FPT")), ("HDB", "FPT"))
    before = _kept(config)
    tcbs = _full(("HDB", "FPT"))
    result = _run(config, tcbs, ("HDB", "FPT"))
    assert [path for path, _ in tcbs.calls] == ["/nyx/v2/stock/bars"] * 2
    assert result.new_requests == 0 and _kept(config) == before


def test_what_is_not_ok_is_asked_again(config):  # noqa: F811
    result = _run(config, Tcbs({"HDB": DAY}, _ticks(2, 125)))
    assert result.new_requests == 4 + 4 + 1 + 3
    tcbs = _full()
    result = _run(config, tcbs)
    assert result.new_requests == 4 + 4 + 1 + 3 and _floor_calls(tcbs) == FLOOR_NUMBERS
    assert [r[0] for r in _rows(config, "SELECT DISTINCT status FROM collect_runs")] == ["ok"]


# Where a pass is cut: the part of the path, the parameters, what ``stopped`` starts with, the stored kinds.
STAGES = {
    "bars": ("bars", {"ticker": "FPT"}, "FPT", {"ticks", "flow_15m", "flow_ratio_1d"}),
    "tape": ("FPT/his/paging", {}, "FPT", {"ticks", "flow_15m", "flow_ratio_1d"}),
    "flow": ("FPT/bsa-ext", {"type": "shark"}, "FPT", {"ticks", "flow_15m", "flow_ratio_1d"}),
    "month": ("FPT/bsa-month", {"type": "shark"}, "FPT", {"ticks", "flow_15m", "flow_ratio_1d"}),
    "board": ("tickerCommons", {}, "HDB", {"ticks", "flow_15m", "flow_ratio_1d"}),
    "floor": ("putThroughSnaps", {"floor": 2}, "HNX",
              {"ticks", "flow_15m", "flow_ratio_1d", "day_summary", "put_through"}),
}


@pytest.mark.parametrize("error", [VendorNotConfiguredError("run login"), VendorUnavailableError("429")])
@pytest.mark.parametrize("stage", STAGES)
def test_a_pass_stopped_at_any_stage_keeps_what_it_has_and_the_next_carries_on(config, stage, error):  # noqa: F811
    part, wanted, name, kinds = STAGES[stage]
    tcbs = _full(("HDB", "FPT"))

    def cut(path, params):
        if part in path and wanted.items() <= params.items():
            raise error
        return tcbs(path, params)

    result = _run(config, cut, ("HDB", "FPT"))
    assert result.stopped.startswith(f"{name}:")
    assert {r[0] for r in _rows(config, "SELECT kind FROM collect_runs")} == kinds
    before = _kept(config)

    tcbs = _full(("HDB", "FPT"))
    assert _run(config, tcbs, ("HDB", "FPT")).stopped is None
    after = _kept(config)
    for table, rows in before.items():
        assert [r for r in rows if r not in after[table]] == []
    assert len(after["put_through"]) == 3 and len(after["day_summary"]) == 2 and len(after["flow_15m"]) == 8
    assert {r[3] for r in after["collect_runs"]} == {"ok"}


@pytest.mark.parametrize("spoil", ["empty", "undated", "mismatch", "partial"])
def test_bad_new_data_changes_neither_bars_nor_the_tape(config, monkeypatch, spoil):  # noqa: F811
    tcbs = _full()
    if spoil == "empty":
        tcbs.flow, tcbs.month, tcbs.deals, tcbs.board = {}, {}, {}, {}
    elif spoil == "undated":
        tcbs.flow = {key: [{"t": "09:15", "bu": 1, "sd": 1}] for key in tcbs.flow}
        del tcbs.board["tradingDate"]
        _at(monkeypatch, 5, 8)
    elif spoil == "mismatch":
        tcbs.flow = {key: [_minute(day="2026-11-03")] for key in tcbs.flow}
        tcbs.board["tradingDate"] = "03/11/2026"
        tcbs.deals = {n: {"match": [_match(time="20261103-07:05:00.000")]} for n in FLOOR_NUMBERS}
    else:
        del tcbs.flow["HDB", "wolf"], tcbs.month["HDB", "wolf"]
    result = _run(config, tcbs)
    assert result.stopped is None and spoil in result.new_statuses["flow_15m"]
    assert result.statuses == {"ok": ["HDB"]} and result.bars_added == 2 and result.tick_rows == 2
    assert len(_rows(config, "SELECT * FROM bars_1m")) == 2 and len(_rows(config, "SELECT * FROM ticks")) == 2


def test_no_listings_send_no_request(config):  # noqa: F811
    tcbs = _full()
    said = []
    result = _run(config, tcbs, (), progress=said.append)
    assert tcbs.calls == [] and said == [] and result.requests == 0 and result.new_statuses == {}


@pytest.mark.parametrize("month_held,added", [(True, 124), (False, 244)])
def test_thirty_listings_add_these_requests(config, month_held, added):  # noqa: F811
    symbols = [f"A{i:02d}" for i in range(30)]
    if month_held:
        conn = collect.connect(config)
        for symbol in symbols:
            collect._store(conn, symbol, "2026-11-03", "flow_ratio_1d", "ok", 0)
        conn.close()
    tcbs = _full(symbols)
    said = []
    result = _run(config, tcbs, symbols, progress=said.append)
    assert result.new_requests == added
    paths = [path for path, _ in tcbs.calls]
    assert result.requests == len(paths) == added + 30 + 30                    # bars and one tape page each
    stored = _rows(config, "SELECT TOTAL(requests) FROM collect_runs "
                           f"WHERE kind IN ({', '.join(repr(k) for k in collect.NEW_KINDS)})")
    assert stored == [(added,)]
    assert [m for m in said if re.fullmatch(r"\S+ \(\d+/\d+\)", m)] == [f"{s} ({i}/30)" for i, s in enumerate(symbols, 1)]


# --- boundaries of the floors and of the pass --------------------------------------

def test_the_floors_are_asked_once_for_the_latest_session_day_of_the_pass(config):  # noqa: F811
    older = [_bar("2026-11-03T02:15:00.000Z", 250)]
    tcbs = _dealing({1: [_match()]}, pages={"HDB": older, "FPT": DAY})
    _run(config, tcbs, ("HDB", "SHS", "FPT"))                                  # SHS has no bars
    assert _floor_calls(tcbs) == FLOOR_NUMBERS
    assert {r[1] for r in _floors(config)} == {TODAY} and [r[1] for r in _deals(config)] == [TODAY]


@pytest.mark.parametrize("hour,minute,status", [(14, 59, "undated"), (15, 0, "ok")])
def test_the_session_day_is_closed_from_three(config, monkeypatch, hour, minute, status):  # noqa: F811
    monkeypatch.setattr(rank, "hanoi_now", lambda: datetime(2026, 11, 4, hour, minute, tzinfo=rank.HANOI))
    result = _run(config, _dealing({1: [_match()]}), no_session=True)
    assert "HOSE" in result.new_statuses["put_through"][status]


def _third_pass(config, monkeypatch, second, third):  # noqa: F811
    """HOSE's ``[_match("VIC"), _match()]`` on the 4th, ``second`` on the 5th, ``third`` on the 6th."""
    _run(config, _dealing({1: [_match("VIC"), _match()]}))
    result = None
    for day, deals in ((5, second), (6, third)):
        _at(monkeypatch, day)
        bars = {"HDB": DAY + [_bar(f"2026-11-0{day}T02:15:00.000Z", 250)]}
        result = _run(config, _dealing({1: deals}, pages=bars))
    return result


def test_only_the_latest_stored_list_is_compared(config, monkeypatch):  # noqa: F811
    result = _third_pass(config, monkeypatch, [_match("BSR")], [_match("VIC"), _match()])
    assert "HOSE" in result.new_statuses["put_through"]["ok"]


def test_the_same_deals_in_another_order_are_another_list(config, monkeypatch):  # noqa: F811
    result = _third_pass(config, monkeypatch, [], [_match(), _match("VIC")])
    assert "HOSE" in result.new_statuses["put_through"]["ok"]


def test_an_empty_day_does_not_hide_the_list_before_it(config, monkeypatch):  # noqa: F811
    result = _third_pass(config, monkeypatch, [], [_match("VIC"), _match()])
    assert "HOSE" in result.new_statuses["put_through"]["mismatch"]


def test_one_deal_of_another_day_refuses_a_partly_dated_list(config):  # noqa: F811
    result = _run(config, _dealing({1: [_match(), _match(time="20261103-07:05:00.000")]}))
    assert "HOSE" in result.new_statuses["put_through"]["mismatch"] and _deals(config) == []


@pytest.mark.parametrize("part", ["bsa-ext", "bsa-month", "tickerCommons", "putThroughSnaps"])
def test_a_new_request_is_retried_and_counted(config, part):  # noqa: F811
    tcbs, waits, failures = _full(), [], [VendorUnavailableError("429") for _ in range(3)]

    def flaky(path, params):
        if part in path and failures:
            raise failures.pop()
        return tcbs(path, params)

    result = collect.run(config, ["HDB"], get=flaky, sleep=waits.append)
    assert result.stopped is None and failures == [] and result.retries == 3
    assert [w for w in waits if w >= 1] == [5, 15, 45]
    assert result.requests == len(tcbs.calls) + 3 and result.new_requests == 4 + 4 + 1 + 3 + 3
    assert any(0 < w < 1 for w in waits)                                       # paced between requests


def test_after_a_stop_at_a_floor_the_next_pass_asks_only_what_is_left(config):  # noqa: F811
    tcbs = _full()

    def cut(path, params):
        if params.get("floor") == 2:
            raise VendorNotConfiguredError("run login")
        return tcbs(path, params)

    assert _run(config, cut).stopped.startswith("HNX:")
    tcbs = _full()
    _run(config, tcbs)
    assert _floor_calls(tcbs) == [2, 3] and len(tcbs.calls) == 1 + 2             # bars and the two floors


@pytest.mark.parametrize("spoil,kinds", [
    ("undated", ("supply and demand", "day summary", "put-through deals")),
    ("mismatch", ("supply and demand", "day summary", "put-through deals")),
    ("partial", ("supply and demand", "month of ratios"))])
def test_bad_new_data_is_logged_as_a_warning(config, caplog, monkeypatch, spoil, kinds):  # noqa: F811
    tcbs = _full()
    if spoil == "undated":
        tcbs.flow = {key: [{"t": "09:15", "bu": 1, "sd": 1}] for key in tcbs.flow}
        del tcbs.board["tradingDate"]
        _at(monkeypatch, 5, 8)
    elif spoil == "mismatch":
        tcbs.flow = {key: [_minute(day="2026-11-03")] for key in tcbs.flow}
        tcbs.board["tradingDate"] = "03/11/2026"
        tcbs.deals = {n: {"match": [_match(time="20261103-07:05:00.000")]} for n in FLOOR_NUMBERS}
    else:
        del tcbs.flow["HDB", "wolf"], tcbs.month["HDB", "wolf"]
    with caplog.at_level(logging.WARNING):
        _run(config, tcbs)
    for kind in kinds:
        assert [r for r in caplog.records
                if r.levelno == logging.WARNING and f"{kind} is {spoil}" in r.getMessage()], kind
