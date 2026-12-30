"""Saving through the real REST path and collect's real checks (AC-23, AC-25, AC-27)."""

import logging
import os
import sqlite3
import time
from datetime import datetime

import pytest

from tradingagents import collect, rank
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
    assert waited <= 5.2, f"waited {waited:.1f}s for the lock"
