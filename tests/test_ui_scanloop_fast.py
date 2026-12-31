import dataclasses
from datetime import datetime, timedelta
from threading import Event, Thread
from types import SimpleNamespace

import pytest

from tradingagents import rank, scan
from tradingagents.ui.scanloop import ScanLoop

NOW = datetime(2026, 11, 9, 9, 0, tzinfo=rank.HANOI)


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


def _loop(clock, reads):
    basis = scan.Basis(None, {}, 0, {}, ["TCB"], {}, {})

    def run(*_args, **_kwargs):
        return SimpleNamespace(day=clock().date().isoformat(), indices={}, quotes={}, basis=basis, alerts=[])

    return ScanLoop({"results_dir": "/unused", "market_db_path": "/unused.db"}, now=clock,
                    run=run, read_book=lambda: {"accounts": [], "derivatives": {}}, matches=lambda: [],
                    read_live=lambda *_args, **_kwargs: reads.append(clock()) or ({}, {}))


def test_fast_beats_are_at_least_five_seconds_apart_and_only_in_session():
    clock = Clock(NOW)
    reads = []
    loop = _loop(clock, reads)
    loop.tick()

    assert loop.fast_tick() is True
    clock.now += timedelta(seconds=4)
    assert loop.fast_tick() is False
    clock.now += timedelta(seconds=1)
    assert loop.fast_tick() is True
    assert reads == [NOW, NOW + timedelta(seconds=5)]

    clock.now = datetime(2026, 11, 9, 11, 30, tzinfo=rank.HANOI)
    assert loop.fast_tick() is False
    clock.now = datetime(2026, 11, 9, 12, 59, 59, tzinfo=rank.HANOI)
    assert loop.fast_tick() is False
    clock.now = datetime(2026, 11, 9, 13, 0, tzinfo=rank.HANOI)
    assert loop.fast_tick() is True


def test_fast_beats_continue_while_a_slow_scan_is_hung():
    clock = Clock(NOW)
    reads = []
    entered = Event()
    release = Event()
    calls = [0]
    basis = scan.Basis(None, {}, 0, {}, ["TCB"], {}, {})

    def run(*_args, **_kwargs):
        calls[0] += 1
        if calls[0] == 2:
            entered.set()
            release.wait(2)
        return SimpleNamespace(day=clock().date().isoformat(), indices={}, quotes={}, basis=basis, alerts=[])

    loop = ScanLoop({"results_dir": "/unused", "market_db_path": "/unused.db"}, now=clock,
                    run=run, read_book=lambda: {"accounts": [], "derivatives": {}}, matches=lambda: [],
                    read_live=lambda *_args, **_kwargs: reads.append(clock()) or ({}, {}))
    loop.tick()
    clock.now += timedelta(seconds=5)
    thread = Thread(target=loop.scan_once, args=(clock(),))
    thread.start()
    assert entered.wait(1)

    assert loop.fast_tick() is True
    clock.now += timedelta(seconds=5)
    assert loop.fast_tick() is True
    release.set()
    thread.join(1)
    assert len(reads) == 2 and loop.state.last_ok == clock.now - timedelta(seconds=5)


def test_fast_read_failure_is_logged_once_and_does_not_count_as_slow_failure(caplog):
    clock = Clock(NOW)
    basis = scan.Basis(None, {}, 0, {}, ["TCB"], {}, {})
    loop = ScanLoop({"results_dir": "/unused", "market_db_path": "/unused.db"}, now=clock,
                    run=lambda *_args, **_kwargs: SimpleNamespace(day=clock().date().isoformat(),
                                                                     indices={}, quotes={}, basis=basis, alerts=[]),
                    read_book=lambda: {"accounts": [], "derivatives": {}}, matches=lambda: [],
                    read_live=lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("store locked")))
    loop.tick()
    with caplog.at_level("WARNING"):
        assert loop.fast_tick() is True
        clock.now += timedelta(seconds=5)
        assert loop.fast_tick() is True
    messages = [record.getMessage() for record in caplog.records if "fast beat failed" in record.getMessage()]
    assert messages == ["The UI's fast beat failed: store locked"]
    assert loop.state.failures == 0


def _row(price, at):
    return {"symbol": "TCB", "day": at.date().isoformat(), "age": 1, "price": price, "reference": 20_000,
            "ceiling": 21_400, "floor": 18_600, "board_at": at.isoformat()}


def _real_loop(tmp_path, clock, *, held=None, cash=0, read_live=None, read_book=None, run=None):
    def scan_run(_config, _basket, portfolio, **_kwargs):
        has = portfolio is not None
        basis = scan.Basis(None, dict(held or {}) if has else {}, cash if has else None, {}, ["TCB"], {}, {})
        return SimpleNamespace(day=clock().date().isoformat(), at=clock().strftime("%H:%M"), indices={},
                               quotes={}, basis=basis, alerts=[])

    return ScanLoop({"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}, now=clock,
                    run=run or scan_run, read_book=read_book or (lambda: {"accounts": [], "derivatives": {}}),
                    matches=lambda: [], read_live=read_live or (lambda *_a, **_k: ({"TCB": _row(20_000, clock())}, {})))


@pytest.mark.parametrize(("when", "runs"), [
    ((2026, 11, 9, 8, 59, 59), False), ((2026, 11, 9, 9, 0, 0), True), ((2026, 11, 9, 11, 29, 59), True),
    ((2026, 11, 9, 11, 30, 0), False), ((2026, 11, 9, 12, 59, 59), False), ((2026, 11, 9, 13, 0, 0), True),
    ((2026, 11, 9, 14, 59, 59), True), ((2026, 11, 9, 15, 0, 0), False), ((2026, 11, 7, 10, 0, 0), False),
    ((2026, 11, 8, 10, 0, 0), False),
])
def test_fast_beat_hours_and_weekend(tmp_path, when, runs):
    clock = Clock(datetime(*when, tzinfo=rank.HANOI))
    reads = []
    loop = _real_loop(tmp_path, clock, read_live=lambda *_a, **_k: reads.append(1) or ({}, {}))
    loop.scan_once(clock())
    assert loop.fast_tick() is runs
    assert len(reads) == int(runs)


def test_no_fast_beat_on_a_day_marked_without_session(tmp_path):
    clock = Clock(NOW)
    reads = []
    loop = _real_loop(tmp_path, clock, read_live=lambda *_a, **_k: reads.append(1) or ({}, {}))
    loop.tick()
    loop.state = dataclasses.replace(loop.state, no_session=NOW.date().isoformat())
    assert loop.fast_tick() is False and reads == []


def test_an_exception_in_a_beat_stops_neither_later_beats_nor_the_scan(tmp_path):
    clock = Clock(NOW)
    boom = [True]

    def read_live(*_a, **_k):
        if boom.pop() if boom else False:
            raise RuntimeError("boom")
        return {"TCB": _row(20_000, clock())}, {}

    loop = _real_loop(tmp_path, clock, read_live=read_live)
    loop.tick()
    assert loop.fast_tick() is True
    clock.now += timedelta(minutes=2)
    assert loop.fast_tick() is True and loop.state.fast.readings["TCB"].price == 20_000
    assert loop.tick() is True and loop.state.failures == 0


def test_a_beat_ending_after_a_scan_keeps_the_scans_fields(tmp_path):
    clock = Clock(NOW)
    during = []

    def read_live(*_a, **_k):
        if during:
            during.pop()()
        return {"TCB": _row(20_000, clock())}, {}

    loop = _real_loop(tmp_path, clock, read_live=read_live)
    loop.tick()
    clock.now += timedelta(seconds=5)
    during.append(lambda: loop.scan_once(clock()))
    loop.fast_tick()
    assert loop.state.last_ok == clock.now and loop.state.book_at == clock.now
    assert loop.state.failures == 0 and loop.state.no_session is None


def test_stop_ends_both_threads(tmp_path):
    clock = Clock(datetime(2026, 11, 7, 10, 0, tzinfo=rank.HANOI))
    loop = _real_loop(tmp_path, clock)
    loop._index_dates = lambda _day: []
    loop.start()
    loop.stop()
    for thread in (loop._thread, loop._fast_thread):
        thread.join(1)
        assert not thread.is_alive()


def test_a_fast_failure_is_logged_again_after_a_recovery_or_another_failure(tmp_path, caplog):
    clock = Clock(NOW)
    outcomes = ["locked", "locked", None, "locked", "damaged", "damaged"]

    def read_live(*_a, **_k):
        if error := outcomes.pop(0):
            raise RuntimeError(error)
        return {}, {}

    loop = _real_loop(tmp_path, clock, read_live=read_live)
    loop.tick()
    with caplog.at_level("WARNING"):
        while outcomes:
            loop.fast_tick()
            clock.now += timedelta(seconds=5)
    messages = [r.getMessage().split(": ", 1)[1] for r in caplog.records if "fast beat failed" in r.getMessage()]
    assert messages == ["locked", "locked", "damaged"]


def test_a_failed_slow_scan_leaves_the_fast_state_as_it_was(tmp_path):
    clock = Clock(NOW)
    fail = []

    def run(*_a, **_k):
        if fail:
            raise RuntimeError("TCBS 500")
        basis = scan.Basis(None, {}, 0, {}, ["TCB"], {}, {})
        return SimpleNamespace(day=NOW.date().isoformat(), at="09:00", indices={}, quotes={}, basis=basis, alerts=[])

    loop = _real_loop(tmp_path, clock, run=run)
    loop.tick()
    loop.fast_tick()
    before = loop.state.fast
    fail.append(True)
    clock.now += timedelta(minutes=2)
    loop.tick()
    assert loop.state.failures == 1 and loop.state.fast is before


def test_fast_beats_work_on_the_second_day_of_a_running_ui(tmp_path):
    clock = Clock(NOW)
    loop = _real_loop(tmp_path, clock)
    loop.tick()
    loop.fast_tick()
    clock.now = NOW + timedelta(days=1)
    loop.tick()
    assert loop.state.fast.day == clock.now.date().isoformat()
    assert loop.fast_tick() is True
    assert loop.state.fast.readings["TCB"].read_at == clock.now
    assert loop.state.fast.served_listings == {"TCB"}


def test_a_long_beat_delays_the_next_and_missed_beats_are_not_made_up(tmp_path):
    clock = Clock(NOW)
    starts = []

    def read_live(*_a, **_k):
        starts.append(clock())
        if len(starts) == 1:
            clock.now += timedelta(seconds=17)
        return {}, {}

    loop = _real_loop(tmp_path, clock, read_live=read_live)
    loop.tick()
    assert loop.fast_tick() is True
    assert loop.fast_tick() is True
    assert loop.fast_tick() is False
    assert starts == [NOW, NOW + timedelta(seconds=17)]


def test_a_beat_that_changes_nothing_does_not_push(tmp_path):
    clock = Clock(NOW)
    row = _row(20_000, NOW)
    loop = _real_loop(tmp_path, clock, read_live=lambda *_a, **_k: ({"TCB": row}, {}))
    loop.tick()
    loop.fast_tick()
    version = loop.version
    clock.now += timedelta(seconds=5)
    loop.fast_tick()
    assert loop.version == version


def test_holdings_stay_followed_when_the_account_read_fails_but_the_scan_works(tmp_path):
    clock = Clock(NOW)
    broken = []

    def read_book():
        if broken:
            raise RuntimeError("TCBS token expired")
        return {"accounts": [], "derivatives": {}}

    loop = _real_loop(tmp_path, clock, held={"TCB": {"shares": 100}}, read_book=read_book)
    loop.tick()
    loop.fast_tick()
    broken.append(True)
    clock.now += timedelta(minutes=2)
    loop.tick()
    assert "TCB" in loop.state.fast.basis.held


def test_a_listing_leaves_the_websocket_and_is_pushed_when_the_store_stays_unreadable(tmp_path):
    clock = Clock(NOW)
    broken = []

    def read_live(*_a, **_k):
        if broken:
            raise RuntimeError("database is locked")
        return {"TCB": _row(20_000, NOW)}, {}

    loop = _real_loop(tmp_path, clock, read_live=read_live)
    loop.tick()
    loop.fast_tick()
    assert loop.state.fast.served_listings == {"TCB"}
    version = loop.version
    broken.append(True)
    clock.now += timedelta(seconds=65)
    loop.fast_tick()
    assert loop.state.fast.served_listings == frozenset()
    assert loop.version == version + 1

