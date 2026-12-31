from datetime import datetime, timedelta
from threading import Event, Thread
from types import SimpleNamespace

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

