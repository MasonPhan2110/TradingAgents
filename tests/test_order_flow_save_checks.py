"""Saving through the real REST path and collect's real checks (AC-23, AC-25, AC-27)."""

import logging
import os
import shutil
import sqlite3
import time
from datetime import datetime

import pytest

from tradingagents import collect, market_stream, rank
from tradingagents.dataflows import order_flow
from tradingagents.dataflows.vendors import tcbs, tcbs_market

DAY = "2026-11-06"  # a Friday
# What a later past run must give again; the order book is never given for a past run.
DAY_PARTS = ("active", "intraday", "groups", "foreign", "large_trades", "price_levels", "average_price",
             "put_through")


@pytest.fixture(autouse=True)
def reset_request_pacer(monkeypatch):
    monkeypatch.setattr(order_flow, "_PACE_LAST", None)


def _config(tmp_path):
    return {"market_db_path": str(tmp_path / "market.db"), "results_dir": str(tmp_path)}


def _at(clock, day=DAY):
    return datetime.fromisoformat(f"{day}T{clock}:00+07:00")


def _served(calls=None, on_first=None):
    """A fake TCBS that answers every request of one analysis for Friday's session."""
    stamp = int(datetime.fromisoformat(f"{DAY}T14:45:00+07:00").timestamp())

    def get(path, params):
        if calls is not None:
            calls.append(path)
            if on_first and len(calls) == 1:
                on_first()
        if path.endswith("/stock/bars"):
            return {"data": [{"tradingDate": f"{DAY}T07:45:00Z", "open": 100000, "high": 100000,
                              "low": 100000, "close": 100000, "volume": 3000}]}
        if path.endswith("/his/paging"):
            return {"data": [{"t": "14:45:00", "p": 100000, "v": 3000, "a": "BU"}], "total": 1}
        if path.endswith("/bsa-ext"):
            return {"data": [{"s": stamp, "t": "14:45", "bu": 1200, "sd": 800}]}
        if path.endswith("/bsa-month"):
            return {"data": [{"t": "05/11", "bup": 0.6, "sdp": 0.4, "bsr": 1.5}]}
        if path == tcbs.QUOTES_PATH:
            return {"tradingDate": "06/11/2026", "data": [
                {"symbol": "FPT", "buyForeignQtty": 700, "sellForeignQtty": 200, "room": 5000, "avg": 100000,
                 "totalVol": 3000, "totalVal": 300000000, "matchPrice": 100000}]}
        if path == tcbs_market.PUT_THROUGH_PATH:
            return {"match": [{"symbol": "FPT", "price": 100000, "vol": 500, "val": 50000000,
                               "time": "14:50:00", "accumulatedValue": 50000000}]
                    if params["floor"] == 1 else []}
        raise AssertionError(f"unexpected request {path}")

    return get


def _figures(part):
    """A part without its source label and the columns the store's reader does not select."""
    if isinstance(part, dict):
        return {key: _figures(value) for key, value in part.items()
                if key not in ("source", "symbol", "accumulated_value")}
    if isinstance(part, list):
        return [_figures(value) for value in part]
    return part


def _no_requests(path, params):
    pytest.fail(f"a past run sent {path}")


@pytest.mark.parametrize(("day", "clock", "next_day"), [
    (DAY, "16:00", "2026-11-07"),           # after Friday's close
    ("2026-11-07", "10:00", "2026-11-08"),  # Saturday: the session day is Friday, closed
    ("2026-11-09", "08:30", "2026-11-10"),  # Monday before the open: the same
], ids=["after-close", "saturday", "pre-open"])
def test_what_rest_gave_for_a_closed_session_is_given_again_by_a_later_past_run(
        tmp_path, day, clock, next_day):
    """AC-23: the session day is closed when the call starts, whatever today is."""
    config = _config(tmp_path)
    live = order_flow.build("FPT.VN", day, config=config, now=_at(clock, day), get=_served())
    assert live["session_day"] == DAY
    assert live["active"]["day"]["buy_volume"] == 1200

    past = order_flow.build("FPT.VN", DAY, config=config, now=_at("10:00", next_day), get=_no_requests)

    saved = [part for part in DAY_PARTS if "missing" not in live[part]]
    if day != DAY:
        saved = [part for part in saved if part != "put_through"]  # cannot be dated on a later day
    assert {part: _figures(past[part]) for part in saved} == {part: _figures(live[part]) for part in saved}


def test_collect_does_not_ask_again_for_what_an_analysis_saved(monkeypatch, tmp_path):
    """AC-23: saved in collect's tables and form, so a pass takes the items as held."""
    config = _config(tmp_path)
    order_flow.build("FPT.VN", DAY, config=config, now=_at("16:00"), get=_served())
    monkeypatch.setattr(rank, "hanoi_now", lambda: _at("16:30"))
    calls = []

    collect.run(config, ["FPT"], get=_served(calls), sleep=lambda _s: None)

    again = [path for path in calls if path.endswith(("/his/paging", "/bsa-ext", "/bsa-month"))
             or path == tcbs.QUOTES_PATH]
    assert again == []


@pytest.mark.parametrize("existing", [False, True], ids=["no-file", "existing-file"])
def test_an_in_session_analysis_leaves_the_store_as_it_was(tmp_path, existing):
    """AC-25: no row, record, file or table."""
    config = _config(tmp_path)
    path = collect.db_path(config)
    if existing:
        sqlite3.connect(path).close()  # a file with no table at all
    before = sorted(p.name for p in tmp_path.iterdir()), path.read_bytes() if existing else None

    order_flow.build("FPT.VN", DAY, config=config, now=_at("14:59"), get=_served())

    assert (sorted(p.name for p in tmp_path.iterdir()), path.read_bytes() if existing else None) == before


@pytest.mark.parametrize("failure", ["read-only", "disk-full"])
def test_a_save_that_fails_keeps_every_figure_and_asks_nothing_twice(monkeypatch, tmp_path, caplog, failure):
    """AC-27."""
    clean_calls = []
    (tmp_path / "clean").mkdir()
    collect.connect(_config(tmp_path / "clean")).close()
    clean = order_flow.build("FPT.VN", DAY, config=_config(tmp_path / "clean"), now=_at("16:00"),
                             get=_served(clean_calls))
    config = _config(tmp_path)
    collect.connect(config).close()
    path = collect.db_path(config)
    if failure == "read-only":
        os.chmod(path, 0o400)
    else:
        def full(*args, **kwargs):
            raise sqlite3.OperationalError("database or disk is full")

        monkeypatch.setattr(collect, "_insert_rows", full)
    calls = []

    with caplog.at_level(logging.WARNING):
        flow = order_flow.build("FPT.VN", DAY, config=config, now=_at("16:00"), get=_served(calls))

    assert calls == clean_calls
    assert {part: flow[part] for part in DAY_PARTS} == {part: clean[part] for part in DAY_PARTS}
    assert "Could not save" in caplog.text


@pytest.mark.parametrize("request_number", range(1, 13))
def test_a_save_blocked_by_a_lock_taken_at_any_request_is_warned_and_bounded(
        tmp_path, caplog, request_number):
    """AC-27: wherever in the call the lock appears, the figures stay, a warning is logged, the wait is bounded."""
    (tmp_path / "free").mkdir()
    collect.connect(_config(tmp_path / "free")).close()
    free_calls = []
    started = time.monotonic()
    order_flow.build("FPT.VN", DAY, config=_config(tmp_path / "free"), now=_at("16:00"), get=_served(free_calls))
    unlocked = time.monotonic() - started
    assert len(free_calls) >= request_number

    config = _config(tmp_path)
    collect.connect(config).close()
    locker = sqlite3.connect(collect.db_path(config), timeout=0, isolation_level=None)
    served, calls = _served(), []

    def get(path, params):
        calls.append(path)
        if len(calls) == request_number:
            locker.execute("BEGIN EXCLUSIVE")
        return served(path, params)

    try:
        with caplog.at_level(logging.WARNING):
            started = time.monotonic()
            flow = order_flow.build("FPT.VN", DAY, config=config, now=_at("16:00"), get=get)
            waited = time.monotonic() - started - unlocked
    finally:
        locker.close()

    assert flow["active"]["day"]["buy_volume"] == 1200
    assert len(calls) <= len(free_calls)
    # Up to 5s of lock waits; the margin covers timer overshoot and still catches a further 1s wait.
    assert waited <= 5.5, f"waited {waited:.1f}s for the lock"
    assert [r for r in caplog.records if r.levelno >= logging.WARNING], "nothing was saved and nothing was logged"


@pytest.mark.parametrize("lock_mode", ["IMMEDIATE", "EXCLUSIVE"])
def test_a_lock_taken_during_the_requests_costs_at_most_five_seconds(tmp_path, lock_mode):
    """AC-27: the limit is on the whole call, also when the file is locked only after it was first read."""
    (tmp_path / "free").mkdir()
    collect.connect(_config(tmp_path / "free")).close()
    started = time.monotonic()
    order_flow.build("FPT.VN", DAY, config=_config(tmp_path / "free"), now=_at("16:00"), get=_served([]))
    unlocked = time.monotonic() - started

    config = _config(tmp_path)
    collect.connect(config).close()
    locker = sqlite3.connect(collect.db_path(config), timeout=0, isolation_level=None)
    try:
        started = time.monotonic()
        flow = order_flow.build("FPT.VN", DAY, config=config, now=_at("16:00"),
                                get=_served([], on_first=lambda: locker.execute(f"BEGIN {lock_mode}")))
        waited = time.monotonic() - started - unlocked
    finally:
        locker.close()

    assert flow["active"]["day"]["buy_volume"] == 1200
    assert waited <= 5.5, f"waited {waited:.1f}s for the lock"


@pytest.mark.parametrize(("day", "clock"), [("2026-11-07", "10:00"), ("2026-11-09", "08:30")],
                         ids=["saturday", "pre-open"])
def test_lock_on_first_request_with_session_snapshot_does_not_add_reopen_waits(tmp_path, caplog, day, clock):
    """AC-27: a session known through another listing must not lead to repeated locked reads or a save."""
    config = _config(tmp_path)
    # Seed valid data for another listing, making Friday the store's known session day.
    order_flow.build("FPT.VN", DAY, config=config, now=_at("16:00"), get=_served())
    db = collect.db_path(config)
    with sqlite3.connect(db) as conn:
        for table in ("bars_1m", "ticks", "flow_15m", "day_summary", "put_through", "collect_runs"):
            conn.execute(f"UPDATE {table} SET symbol = 'OTHER' WHERE symbol = 'FPT'")
        conn.execute("UPDATE collect_runs SET symbol = 'OTHER' WHERE symbol = 'HOSE'")

    (tmp_path / "free").mkdir()
    free = order_flow.build("FPT.VN", day, config=_config(tmp_path / "free"), now=_at(clock, day), get=_served())
    locker = sqlite3.connect(db, timeout=0, isolation_level=None)
    served, calls = _served(), []

    def get(path, params):
        calls.append(path)
        if len(calls) == 1:
            locker.execute("BEGIN EXCLUSIVE")
        return served(path, params)

    try:
        with caplog.at_level(logging.WARNING):
            started = time.monotonic()
            actual = order_flow.build("FPT.VN", day, config=config, now=_at(clock, day), get=get)
            waited = time.monotonic() - started
    finally:
        locker.close()

    assert actual["session_day"] == free["session_day"] == DAY
    assert {part: actual[part] for part in DAY_PARTS} == {part: free[part] for part in DAY_PARTS}
    assert waited <= 5.5, f"waited {waited:.1f}s for the lock"
    assert "became locked" in caplog.text


@pytest.mark.parametrize(("day", "clock"), [("2026-11-07", "10:00"), ("2026-11-09", "08:30")],
                         ids=["saturday", "pre-open"])
def test_lock_met_with_a_stored_summary_still_gives_every_rest_figure(tmp_path, caplog, day, clock):
    """AC-27: only the summary is stored; a lock during the first request must not drop the other REST parts."""
    config = _config(tmp_path)
    order_flow.build("FPT.VN", DAY, config=config, now=_at("16:00"), get=_served())
    db = collect.db_path(config)
    with sqlite3.connect(db) as conn:
        for table in ("bars_1m", "ticks", "flow_15m", "flow_ratio_1d", "put_through"):
            conn.execute(f"DELETE FROM {table}")
        conn.execute("DELETE FROM collect_runs WHERE kind != 'day_summary'")
    shutil.copy(db, tmp_path / "copy.db")
    free_calls = []
    free = order_flow.build("FPT.VN", day, config=dict(config, market_db_path=str(tmp_path / "copy.db")),
                            now=_at(clock, day), get=_served(free_calls))
    assert free["active"]["day"]["buy_volume"] == 1200
    locker = sqlite3.connect(db, timeout=0, isolation_level=None)
    calls = []

    try:
        with caplog.at_level(logging.WARNING):
            started = time.monotonic()
            actual = order_flow.build("FPT.VN", day, config=config, now=_at(clock, day),
                                      get=_served(calls, on_first=lambda: locker.execute("BEGIN EXCLUSIVE")))
            waited = time.monotonic() - started
    finally:
        locker.close()

    assert waited <= 5.5, f"waited {waited:.1f}s for the lock"
    assert calls == free_calls
    assert {part: _figures(actual[part]) for part in DAY_PARTS} == {part: _figures(free[part]) for part in DAY_PARTS}
    assert [r for r in caplog.records if r.levelno >= logging.WARNING]


@pytest.mark.parametrize("made_by", ["empty-file", "stream-recorder", "stream-recorder-with-minutes"])
def test_a_store_without_collects_tables_is_not_taken_for_a_locked_one(tmp_path, caplog, made_by):
    """AC-23: a file nobody holds, which `collect` has never written to, still receives the save."""
    config = _config(tmp_path)
    if made_by == "empty-file":
        sqlite3.connect(collect.db_path(config)).close()
    else:
        minutes = [{"symbol": "FPT", "day": DAY, "time": "10:00", "volume": 100}] if "minutes" in made_by else []
        store = market_stream.Store(config)
        store.write(minutes=minutes)
        store.close()

    with caplog.at_level(logging.WARNING):
        live = order_flow.build("FPT.VN", DAY, config=config, now=_at("16:00"), get=_served())

    assert "became locked" not in caplog.text
    past = order_flow.build("FPT.VN", DAY, config=config, now=_at("10:00", "2026-11-07"), get=_no_requests)
    assert past["active"].get("day", {}).get("buy_volume") == live["active"]["day"]["buy_volume"] == 1200
    assert "missing" not in past["large_trades"], past["large_trades"]


@pytest.mark.parametrize("lock_mode", ["IMMEDIATE", "EXCLUSIVE"])
def test_lock_after_partial_store_read_keeps_and_does_not_refetch_stored_figures(tmp_path, lock_mode):
    """AC-27: preserve the first snapshot when storage locks during the board request."""
    config = _config(tmp_path)
    order_flow.build("FPT.VN", DAY, config=config, now=_at("16:00"), get=_served())
    db = collect.db_path(config)
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM day_summary WHERE symbol = 'FPT' AND day = ?", (DAY,))
        conn.execute("DELETE FROM collect_runs WHERE symbol = 'FPT' AND day = ? AND kind = 'day_summary'", (DAY,))

    expected_calls = []
    expected = order_flow.build("FPT.VN", DAY, config=config, now=_at("16:00"), get=_served(expected_calls))
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM day_summary WHERE symbol = 'FPT' AND day = ?", (DAY,))
        conn.execute("DELETE FROM collect_runs WHERE symbol = 'FPT' AND day = ? AND kind = 'day_summary'", (DAY,))

    locker = sqlite3.connect(db, timeout=0, isolation_level=None)
    calls = []
    served = _served()

    def get(path, params):
        calls.append((path, dict(params)))
        if len(calls) == 1:
            locker.execute(f"BEGIN {lock_mode}")
        return served(path, params)

    try:
        actual = order_flow.build("FPT.VN", DAY, config=config, now=_at("16:00"), get=get)
    finally:
        locker.close()

    for part in ("put_through", "large_trades", "price_levels", "average_price", "foreign"):
        assert _figures(actual[part]) == _figures(expected[part])
    assert [path for path, _ in calls] == expected_calls
    assert all(path not in (tcbs_market.PUT_THROUGH_PATH,) and not path.endswith(("/bsa-ext", "/his/paging"))
               for path, _ in calls)


BEFORE = "2026-11-05"  # the Thursday before DAY


def test_an_earlier_day_held_in_the_store_does_not_stand_for_today(tmp_path):
    """AC-23: yesterday's complete records must not stop today's parts being asked for and saved."""
    config = _config(tmp_path)
    order_flow.build("FPT.VN", DAY, config=config, now=_at("16:00"), get=_served())
    with sqlite3.connect(collect.db_path(config)) as conn:
        for table in ("bars_1m", "ticks", "flow_15m", "day_summary", "put_through", "collect_runs"):
            conn.execute(f"UPDATE {table} SET day = ? WHERE day = ?", (BEFORE, DAY))
        conn.execute("UPDATE bars_1m SET ts = REPLACE(ts, ?, ?)", (DAY, BEFORE))
        conn.execute("UPDATE put_through SET volume = 400")  # yesterday's list differs from today's
    calls = []

    live = order_flow.build("FPT.VN", DAY, config=config, now=_at("16:00"), get=_served(calls))

    assert any(path.endswith("/bsa-ext") for path in calls)
    assert any(path.endswith("/his/paging") for path in calls)
    assert calls.count(tcbs_market.PUT_THROUGH_PATH) == 3
    assert live["session_day"] == DAY
    assert live["active"]["day"]["buy_volume"] == 1200
    assert live["large_trades"]["count"] == 1
    assert live["put_through"]["volume"] == 500


def test_an_earlier_days_list_is_not_saved_as_todays(tmp_path):
    """AC-23: only what passes collect's checks is saved; an unchanged floor list does not."""
    config = _config(tmp_path)
    order_flow.build("FPT.VN", DAY, config=config, now=_at("16:00"), get=_served())
    with sqlite3.connect(collect.db_path(config)) as conn:
        conn.execute("UPDATE put_through SET day = ?", (BEFORE,))
        conn.execute("DELETE FROM collect_runs WHERE kind = 'put_through'")

    live = order_flow.build("FPT.VN", DAY, config=config, now=_at("16:00"), get=_served())

    with sqlite3.connect(collect.db_path(config)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM put_through WHERE day = ?", (DAY,)).fetchone()[0] == 0
        assert conn.execute("SELECT status FROM collect_runs WHERE symbol = 'HOSE' AND day = ? "
                            "AND kind = 'put_through'", (DAY,)).fetchone()[0] == "mismatch"
    assert "missing" in live["put_through"]


def test_a_lock_after_the_first_read_does_not_pass_an_earlier_days_list_as_todays(tmp_path):
    """AC-27: the store's latest day is yesterday; its list was read before the lock and still applies."""
    config = _config(tmp_path)
    order_flow.build("FPT.VN", DAY, config=config, now=_at("16:00"), get=_served())
    with sqlite3.connect(collect.db_path(config)) as conn:
        for table in ("bars_1m", "ticks", "flow_15m", "day_summary", "put_through", "collect_runs"):
            conn.execute(f"UPDATE {table} SET day = ? WHERE day = ?", (BEFORE, DAY))
        conn.execute("UPDATE bars_1m SET ts = REPLACE(ts, ?, ?)", (DAY, BEFORE))
    locker = sqlite3.connect(collect.db_path(config), timeout=0, isolation_level=None)
    try:
        live = order_flow.build("FPT.VN", DAY, config=config, now=_at("16:00"),
                                get=_served([], on_first=lambda: locker.execute("BEGIN EXCLUSIVE")))
    finally:
        locker.close()

    assert live["active"]["day"]["buy_volume"] == 1200
    assert "missing" in live["put_through"], live["put_through"]
