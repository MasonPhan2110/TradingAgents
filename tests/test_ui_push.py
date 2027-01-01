import asyncio
import json
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from tests.test_ui_views import DAY  # noqa: E402
from tests.test_ui_views_fast_criteria import _World  # noqa: E402
from tradingagents import collect, daily, rank  # noqa: E402
from tradingagents.ui import app as ui_app, views  # noqa: E402


@pytest.mark.unit
def test_signature_changes_for_fast_revision_and_served_source(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    world = _World(config)
    world.scan()
    first = views.signature(config, "VN30", world.loop, world.clock)
    world.beat()
    second = views.signature(config, "VN30", world.loop, world.clock)
    assert second != first
    assert second[1] > first[1]
    assert second[2][0]


@pytest.mark.unit
def test_signature_ignores_the_mtime_of_a_fast_alert_write(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    world = _World(config)
    world.scan()
    before = views.signature(config, "VN30", world.loop, world.clock)
    journal = rank.journal_dir(config, "VN30") / f"{world.clock.date().isoformat()}.json"
    mtime = journal.stat().st_mtime_ns
    world.loop.journal_mark = (mtime, mtime + 1)
    after = views.signature(config, "VN30", world.loop, world.clock)
    assert after == before


@pytest.mark.unit
def test_unchanged_journal_and_ranking_files_are_not_read_again(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    world = _World(config)
    calls = {"journal": 0, "ranking": 0}
    original_day, original_rank = views.daily.read_day, views.rank.load_rankings

    def read_day(*args, **kwargs):
        calls["journal"] += 1
        return original_day(*args, **kwargs)

    def load_rankings(*args, **kwargs):
        calls["ranking"] += 1
        return original_rank(*args, **kwargs)

    monkeypatch.setattr(views.daily, "read_day", read_day)
    monkeypatch.setattr(views.rank, "load_rankings", load_rankings)
    views.overview(config, "VN30", world.loop, world.clock)
    first = calls.copy()
    views.overview(config, "VN30", world.loop, world.clock)
    assert calls == first


def _events(config, world, steps):
    """The events of one open chart page: ``steps`` run one per poll of the stream."""
    pending = list(steps)

    async def sleep(_):
        pending.pop(0)()

    async def disconnected():
        return not pending

    def build():
        snapshot = world.loop.state
        payload = views.overview(config, "VN30", world.loop, world.clock, state=snapshot)
        payload["_chart"] = views.chart(config, "VN30", "TCB", world.loop, world.clock, state=snapshot)
        return payload

    async def collect():
        stream = ui_app.sse_stream(lambda: views.signature(config, "VN30", world.loop, world.clock), build,
                                   disconnected, sleep=sleep)
        return [item async for item in stream]

    return [(text.split("\n")[0].removeprefix("event: "), json.loads(text.split("data: ", 1)[1]))
            for text in asyncio.run(collect()) if text.startswith("event:")]


@pytest.mark.unit
def test_ac41_only_a_beat_that_changes_something_pushes_one_overview_and_one_chart(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    world = _World(config)
    world.scan()
    world.beat()
    assert _events(config, world, [world.beat, world.beat]) == []

    def move():
        world.price = 21_900
        world.beat()

    events = _events(config, world, [move, lambda: None])
    assert [name for name, _ in events] == ["overview", "chart"]
    tile = next(t for t in events[0][1]["tiles"] if t["symbol"] == "TCB")
    assert tile["price"] == events[1][1]["tile"]["price"] == 21_900

    def alert():                    # at the stop: a new alert, written to the journal by the beat
        world.price = 20_000
        world.beat()

    events = _events(config, world, [alert, lambda: None, lambda: None])
    assert [name for name, _ in events] == ["overview", "chart"]
    # the world's scan plans no stop: the alert the beat raises here is the floor price's
    recorded = daily.read_day(config, "VN30", DAY)["scans"]["alerts"]
    new = {(a["symbol"], a["kind"]) for a in recorded} - {("TCB", "to_sell"), ("HDB", "in_zone")}
    assert new, recorded
    assert new <= {(a["symbol"], a["kind"]) for a in events[0][1]["alerts"]}


@pytest.mark.unit
@pytest.mark.parametrize("status_polled", [False, True], ids=["pushes only", "with the status poll"])
def test_ac42_a_fast_push_reads_no_unchanged_file_again_with_250_days(tmp_path, monkeypatch, status_polled):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    world = _World(config)
    for n in range(250):
        daily.write_top(config, "VN30", (date(2025, 1, 1) + timedelta(days=n)).isoformat(), "scans", {"runs": 1})
    world.scan()

    def push():
        views.overview(config, "VN30", world.loop, world.clock)
        views.chart(config, "VN30", "TCB", world.loop, world.clock)

    push()
    if status_polled:               # the shell of every open page asks for it every 10 seconds
        views.status(config, world.loop, world.clock, "VN30")
    world.price = 21_900
    world.beat()
    read, original = [], Path.read_text

    def read_text(path, *args, **kwargs):
        if path.parent in (rank.journal_dir(config, "VN30"), rank.rankings_dir(config)):
            read.append(path.name)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    push()
    assert len(read) == 0, f"{len(read)} unchanged files read again"


@pytest.mark.unit
@pytest.mark.parametrize("restarted", [False, True], ids=["running", "restarted after the close"])
def test_ac43_ac44_minutes_as_source_keep_the_scan_prices_and_the_journal_line(tmp_path, restarted):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    world = _World(config)
    conn = collect.connect(config)
    conn.executemany("INSERT INTO bars_1m (symbol, ts, day, open, high, low, close, volume) VALUES (?,?,?,?,?,?,?,?)",
                     [("TCB", f"{DAY} 09:15", DAY, 22_000, 22_000, 22_000, 22_000, 1),
                      ("TCB", "2026-11-06 09:15", "2026-11-06", 21_000, 21_100, 20_900, 21_050, 1)])
    conn.commit()
    conn.close()
    if restarted:                   # no scan and no beat since: the journal holds the scans' prices
        world.clock = world.clock.replace(hour=15, minute=30)
    else:
        world.scan()
        world.beat()
    data = views.chart(config, "VN30", "TCB", world.loop, world.clock)
    journal = daily.read_day(config, "VN30", DAY)["scans"]["points"]
    assert data["today"]["source"] == "bars"
    assert data["today"]["points"] == [[p["at"], p["prices"]["TCB"]] for p in journal]
    assert data["today"]["candle"]["l"] <= min(p["prices"]["TCB"] for p in journal)


@pytest.mark.unit
def test_today_candle_keeps_fast_high_low_and_closes_at_current_price(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    world = _World(config)
    world.scan()
    world.price = 22_100
    world.beat()
    world.price = 21_500
    world.beat()
    candle = views.chart(config, "VN30", "TCB", world.loop, world.clock)["today"]["candle"]
    assert candle["c"] == 21_500
    assert candle["h"] >= 22_100
    assert candle["l"] <= 21_500


@pytest.mark.unit
def test_today_candle_includes_fast_range_when_minutes_are_the_source(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    world = _World(config)
    world.scan()
    world.price = 22_100
    world.beat()
    state = world.loop.state
    state = replace(state, fast=replace(state.fast, range={"TCB": (21_400, 22_100)}))
    data = views.chart(config, "VN30", "TCB", world.loop, world.clock, state=state)
    assert data["today"]["source"] in {"scan", "bars"}
    assert data["today"]["candle"]["h"] >= 22_100
    assert data["today"]["candle"]["l"] <= 21_400


@pytest.mark.unit
def test_ac43_the_candles_of_earlier_days_do_not_change_with_a_beat(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    world = _World(config)
    conn = collect.connect(config)
    conn.execute("INSERT INTO bars_1m (symbol, ts, day, open, high, low, close, volume) VALUES (?,?,?,?,?,?,?,?)",
                 ("TCB", "2026-11-06 09:15", "2026-11-06", 21_000, 21_100, 20_900, 21_050, 7))
    conn.commit()
    conn.close()
    world.scan()
    earlier = [{"t": "2026-11-06", "o": 21_000, "h": 21_100, "l": 20_900, "c": 21_050, "v": 7}]
    for price in (21_750, 22_400):
        world.price = price
        world.beat()
        assert views.chart(config, "VN30", "TCB", world.loop, world.clock)["candles"] == earlier


@pytest.mark.unit
def test_ac41_a_price_passing_60_seconds_pushes_once_not_again_at_the_next_beat(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    world = _World(config)
    world.scan()
    world.beat()
    stamp, live = world.clock, world.loop._read_live

    def stopped_stream(db, symbols, now=None, timeout=0.5):
        rows, indices = live(db, symbols, now=stamp, timeout=timeout)
        age = (now - stamp).total_seconds()
        return tuple({s: {**row, "age": age} for s, row in part.items()} for part in (rows, indices))

    world.loop._read_live = stopped_stream

    def expire():                   # the stream's poll comes before the next beat
        world.clock += timedelta(seconds=61)

    events = _events(config, world, [expire, world.beat, lambda: None])
    assert [name for name, _ in events] == ["overview", "chart"]


@pytest.mark.unit
@pytest.mark.parametrize("gone", ["index rows stop ageing", "store unreadable", "row missing", "lunch"])
def test_ac41_one_change_of_source_pushes_once_whoever_sees_it_first(tmp_path, gone):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    world = _World(config)
    if gone == "lunch":
        world.clock = world.clock.replace(hour=11, minute=29, second=40)
    world.scan()
    world.beat()
    stamp, live = world.clock, world.loop._read_live

    def broken(db, symbols, now=None, timeout=0.5):
        if gone == "store unreadable":
            raise RuntimeError("database is locked")
        rows, indices = live(db, symbols, now=now, timeout=timeout)
        if gone == "row missing":
            return {}, indices
        old = {s: {**row, "board_at": stamp.isoformat(), "age": (now - stamp).total_seconds()}
               for s, row in indices.items()}
        return rows, old

    def change():
        if gone == "lunch":
            world.clock = world.clock.replace(hour=11, minute=30, second=1)
            return
        world.loop._read_live = broken
        if gone == "row missing":
            world.beat()
        elif gone == "store unreadable":
            world.clock += timedelta(seconds=61)
        else:                       # the listings stay fresh; the indices pass 60 seconds between two beats
            for _ in range(11):
                world.beat()
            world.clock += timedelta(seconds=6)

    def beat():
        if gone == "lunch":
            assert not world.loop.fast_tick()
        else:
            world.beat()

    events = _events(config, world, [change, beat, beat, lambda: None])
    assert [name for name, _ in events] == ["overview", "chart"]


@pytest.mark.unit
def test_ac41_a_price_coming_back_after_expiry_pushes_once_more(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    world = _World(config)
    world.scan()
    world.beat()

    def expire():
        world.clock += timedelta(seconds=61)

    events = _events(config, world, [expire, world.beat, world.beat])
    assert [name for name, _ in events] == ["overview", "chart"] * 2


@pytest.mark.unit
def test_a_scan_that_changes_no_price_still_changes_the_signature(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    world = _World(config)
    world.scan()
    world.beat()
    before = views.signature(config, "VN30", world.loop, world.clock)

    def fail(*args, **kwargs):
        raise RuntimeError("source down")

    world.loop._run = fail
    world.scan()
    assert views.signature(config, "VN30", world.loop, world.clock) != before
