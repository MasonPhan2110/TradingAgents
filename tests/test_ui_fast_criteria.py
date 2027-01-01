"""End-to-end criteria for the UI fast beat, using only scratch data."""

import json
import socket
import sqlite3
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tradingagents import collect, daily, market_stream, rank, scan  # noqa: E402
from tradingagents.market_stream import Store  # noqa: E402
from tradingagents.ui import app as ui_app  # noqa: E402
from tradingagents.ui.scanloop import ScanLoop  # noqa: E402

DAY = "2026-11-09"
NOW = datetime(2026, 11, 9, 9, 0, tzinfo=rank.HANOI)


class Clock:
    def __init__(self, now=NOW):
        self.now = now

    def __call__(self):
        return self.now


def quote(symbol, price, at, age=0):
    return {"symbol": symbol, "day": DAY, "age": age, "price": price, "reference": 100,
            "ceiling": 110, "floor": 90, "board_at": at.isoformat(), "record_at": at.isoformat(),
            "source": "websocket"}


def make_loop(tmp_path, clock, *, read_live, book_calls=None, match_calls=None):
    watch = SimpleNamespace(picks=[{"symbol": "TCB", "stop": "95", "entry_zone": "90-100", "action": "hold"}],
                            holdings={"TCB": 1}, triggers=[], stance=None)
    basis = scan.Basis(watch, {"TCB": {"shares": 1, "cost": 100}}, 1_000,
                       {"TCB": {"stop": 95, "action": "hold"}}, ["TCB"],
                       {"VNINDEX": 1_000, "VN30": 1_000}, {})
    calls = book_calls if book_calls is not None else []
    fills = match_calls if match_calls is not None else []

    def run(*_args, **_kwargs):
        if capture := _kwargs.get("capture"):
            capture()
        return SimpleNamespace(day=DAY, indices={}, quotes={"TCB": {"price": 100, "ref": 100,
                          "ceil": 110, "floor": 90}}, basis=basis, alerts=[])

    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    ranking_dir = tmp_path / "rankings"
    ranking_dir.mkdir(parents=True)
    (ranking_dir / "VN30_2026-11-03.json").write_text(json.dumps({
        "as_of": "2026-11-03", "picks": [{"symbol": "TCB", "stop": "95", "entry_zone": "90-100"}],
        "stance": {"stance": "neutral", "exposure_pct": 50},
    }))
    book = {"accounts": [{"accountNo": "1", "error": None, "cash": 1_000,
                          "holdings": [{"symbol": "TCB", "stock": True, "quantity": 1,
                                        "avgPrice": 100, "available": 1, "settling": 0}]}],
            "derivatives": {}}
    return ScanLoop(config,
                    now=clock, run=run, read_book=lambda: calls.append(clock()) or book,
                    matches=lambda: fills.append(clock()) or [], read_live=read_live)


def test_fast_beat_updates_all_api_views_without_slow_scan_or_network(tmp_path):
    clock = Clock()
    rows = {"TCB": quote("TCB", 100, NOW)}
    store_reads = []
    loop = make_loop(tmp_path, clock, read_live=lambda *_a, **_k: store_reads.append(True) or (rows, {}))
    assert loop.tick() is True
    loop.fast_tick()

    app = ui_app.create_app({"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")},
                            "VN30", loop=loop, now=clock, dist=tmp_path / "no-build")
    client = TestClient(app, base_url="http://127.0.0.1")
    before = client.get("/api/overview").json()
    rows["TCB"] = quote("TCB", 94, NOW + timedelta(seconds=5))
    clock.now += timedelta(seconds=5)
    assert loop.fast_tick() is True
    overview = client.get("/api/overview").json()
    account = client.get("/api/account").json()
    chart = client.get("/api/chart/TCB").json()
    assert before["tiles"][0]["price"] != overview["tiles"][0]["price"]
    assert overview["tiles"][0]["price"] == account["rows"][0]["price"] == 94
    assert chart["tile"]["price"] == 94
    assert any(alert["kind"] == "stop" for alert in overview["alerts"])
    assert len(store_reads) == 2


def test_fast_beat_reads_the_scratch_market_db_written_by_store(tmp_path):
    clock = Clock()
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    store = Store(config)
    store.write(latest=[quote("TCB", 100, NOW)])
    loop = make_loop(tmp_path, clock, read_live=lambda db, symbols, now, timeout: market_stream.live_state(
        db, symbols, now=now, timeout=timeout))
    assert loop.tick() is True
    assert loop.fast_tick() is True
    assert loop.state.fast.readings["TCB"].price == 100
    store.close()


def test_fast_beat_reads_book_and_matches_only_on_slow_ticks(tmp_path):
    clock = Clock()
    books, fills = [], []
    loop = make_loop(tmp_path, clock, read_live=lambda *_a, **_k: ({"TCB": quote("TCB", 100, clock())}, {}),
                     book_calls=books, match_calls=fills)
    assert loop.tick() is True
    for _ in range(24):
        clock.now += timedelta(seconds=5)
        loop.fast_tick()
    assert len(books) == len(fills) == 1
    clock.now += timedelta(minutes=2)
    assert loop.tick() is True
    assert len(books) == len(fills) == 2


def test_fallback_and_recovery_keep_honest_read_time_and_partial_rows(tmp_path):
    clock = Clock()
    rows = {"TCB": quote("TCB", 100, NOW)}
    loop = make_loop(tmp_path, clock, read_live=lambda *_a, **_k: (rows, {}))
    loop.tick()
    loop.fast_tick()
    clock.now += timedelta(seconds=61)
    rows["TCB"] = quote("TCB", 100, NOW, age=61)
    assert loop.fast_tick() is True
    assert loop.state.fast.serving(clock.now)[0] == set()
    assert loop.state.fast.readings["TCB"].read_at == NOW
    clock.now += timedelta(seconds=5)
    rows["TCB"] = quote("TCB", 101, clock.now)
    assert loop.fast_tick() is True
    assert loop.state.fast.served_listings == {"TCB"}
    assert loop.state.fast.readings["TCB"].price == 101


@pytest.mark.parametrize("when", [datetime(2026, 11, 9, 8, 59, 59, tzinfo=rank.HANOI),
                                   datetime(2026, 11, 9, 11, 30, tzinfo=rank.HANOI),
                                   datetime(2026, 11, 9, 12, 59, 59, tzinfo=rank.HANOI),
                                   datetime(2026, 11, 14, 9, 0, tzinfo=rank.HANOI)])
def test_fast_beat_does_not_open_store_outside_session_or_lunch(tmp_path, when):
    clock = Clock(when)
    opened = []
    loop = make_loop(tmp_path, clock, read_live=lambda *_a, **_k: opened.append(True) or ({}, {}))
    assert loop.fast_tick() is False
    assert opened == []


def test_missing_tables_and_locked_store_are_quiet_and_retryable(tmp_path):
    clock = Clock()
    db = tmp_path / "market.db"
    db.touch()
    loop = make_loop(tmp_path, clock, read_live=lambda *_a, **_k: (_ for _ in ()).throw(sqlite3.OperationalError("locked")))
    loop.tick()
    assert loop.fast_tick() is True
    assert loop.state.failures == 0

    Store({"market_db_path": str(db)}).write()
    rows = {"TCB": quote("TCB", 100, clock())}
    loop._read_live = lambda *_a, **_k: (rows, {})
    clock.now += timedelta(seconds=5)
    assert loop.fast_tick() is True


def _stream_loop(tmp_path, clock, **kwargs):
    def read_live(db, symbols, now, timeout):
        return market_stream.live_state(db, symbols, now=now, timeout=timeout)

    return make_loop(tmp_path, clock, read_live=read_live, **kwargs)


def test_two_minutes_of_beats_open_no_connection_and_build_no_model(tmp_path, monkeypatch):
    """AC-4: attempts are counted, since a beat would swallow the suite's refusal to connect."""
    from tradingagents.llm_clients import factory

    attempts = []
    monkeypatch.setattr(socket.socket, "connect", lambda *a: attempts.append(a))
    monkeypatch.setattr(socket.socket, "connect_ex", lambda *a: attempts.append(a))
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: attempts.append(a))
    monkeypatch.setattr(factory, "create_llm_client", lambda *a, **k: attempts.append(a))
    clock = Clock()
    books, fills = [], []
    store = Store({"market_db_path": str(tmp_path / "market.db")})
    store.write(latest=[quote("TCB", 94, NOW)])
    loop = _stream_loop(tmp_path, clock, book_calls=books, match_calls=fills)
    loop.tick()
    for _ in range(24):
        store.write(latest=[quote("TCB", 94, clock.now)])
        assert loop.fast_tick() is True
        clock.now += timedelta(seconds=5)
    store.close()
    assert loop.state.fast.readings["TCB"].price == 94 and loop.state.fast.recorded
    assert attempts == [] and len(books) == len(fills) == 1


def test_a_really_locked_store_ends_quickly_and_is_read_again(tmp_path):
    clock = Clock()
    db = tmp_path / "market.db"
    store = Store({"market_db_path": str(db)})
    store.write(latest=[quote("TCB", 100, NOW)])
    store.close()
    loop = _stream_loop(tmp_path, clock)
    loop.tick()
    lock = sqlite3.connect(db)
    lock.execute("PRAGMA journal_mode=DELETE")
    lock.execute("BEGIN EXCLUSIVE")
    started = time.monotonic()
    assert loop.fast_tick() is True
    assert time.monotonic() - started < 2 and loop.state.failures == 0
    assert "locked" in loop._fast_error
    lock.rollback()
    lock.close()
    clock.now += timedelta(seconds=5)
    assert loop.fast_tick() is True
    assert loop._fast_error is None and loop.state.fast.readings["TCB"].price == 100


def test_beats_leave_the_journal_points_and_runs_and_record_one_stop(tmp_path):
    clock = Clock()
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    points = [{"at": "09:00", "prices": {"TCB": 100}}]
    daily.update_top(config, "VN30", DAY, "scans", lambda _old: {"runs": 1, "points": points, "alerts": []})
    rows = {"TCB": quote("TCB", 94, NOW)}
    loop = make_loop(tmp_path, clock, read_live=lambda *_a, **_k: (rows, {}))
    loop.tick()
    for step in range(24):
        clock.now += timedelta(seconds=5)
        rows["TCB"] = quote("TCB", 96 if step % 2 else 94, clock.now)
        loop.fast_tick()
    scans = daily.read_day(config, "VN30", DAY)["scans"]
    assert scans["points"] == points and scans["runs"] == 1
    assert [a["kind"] for a in scans["alerts"]].count("stop") == 1


def test_no_beat_after_a_scan_finds_a_holiday(tmp_path):
    clock = Clock(NOW.replace(minute=20))
    opened = []
    loop = make_loop(tmp_path, clock, read_live=lambda *_a, **_k: opened.append(True) or ({}, {}))
    loop._run = lambda *_a, **_k: SimpleNamespace(
        day=DAY, indices={"VNINDEX": {"date": "2026-11-06"}}, quotes={}, basis=None, alerts=[])
    loop.tick()
    assert loop.state.no_session == DAY
    assert loop.fast_tick() is False and opened == []


def test_fast_beat_does_not_add_journal_points_or_duplicate_stop_alerts(tmp_path):
    clock = Clock()
    rows = {"TCB": quote("TCB", 94, NOW)}
    loop = make_loop(tmp_path, clock, read_live=lambda *_a, **_k: (rows, {}))
    loop.tick()
    loop.fast_tick()
    points = collect.db_path({"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")})
    assert not points.exists()
    for price in (96, 94, 96, 94):
        clock.now += timedelta(seconds=5)
        rows["TCB"] = quote("TCB", price, clock.now)
        loop.fast_tick()
    assert len(loop.state.fast.recorded) == len(set(loop.state.fast.recorded))
