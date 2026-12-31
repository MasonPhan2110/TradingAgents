"""The UI's two independent beats: prices about every five seconds from the stream store,
and the account and full scan every two minutes in the session.

Each scan reads the account once (``tcbs.book()``), hands the scan the summed portfolio and the
day's matches, and keeps the book and the scan's result in memory for the screens; what the scan
records goes to the journal as with ``tradingagents scan``. It never asks for the review, so it
calls no model. A failure is kept with its time and tried again at the next beat, never sooner;
a weekend is skipped, and a day whose index has not traded by 09:20 is taken for a holiday. A server
started too late to scan learns that from the indices' daily bars, asked once."""

from __future__ import annotations

import dataclasses
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from tradingagents import collect, daily, market_stream, rank
from tradingagents.settings_store import redact_ids

logger = logging.getLogger(__name__)

EVERY = timedelta(minutes=2)
FAST_EVERY = timedelta(seconds=5)
STALE = timedelta(minutes=5)       # in the session, data older than this is shown as stale
RED_AFTER = 3                      # failures in a row that turn the banner red
HOLIDAY_CHECK = time(9, 20)        # an index with no bar of the day by then: no session today
HOLIDAY_RECHECK = timedelta(minutes=30)    # how often a holiday found after the close is asked again
TICK_S = 15                        # how often the thread looks at the clock


@dataclass
class LoopState:
    """Replaced whole after each scan, never changed in place: read ``loop.state`` once and use that
    object, so a request sees one scan's state, not a mix of two."""

    last_try: datetime | None = None
    last_ok: datetime | None = None
    error: str = ""
    failures: int = 0
    no_session: str | None = None   # a day found to have no session
    book: dict | None = None        # the last whole book; a later failed read keeps it and sets ``book_error``
    book_at: datetime | None = None
    book_error: str = ""
    result: object | None = None    # the last scan's ``scan.Scan``
    fast: object | None = None      # the latest in-memory market beat


def _no_session(result, day: str) -> bool:
    """No session today: every index's latest bar is older than today and no listing has traded."""
    dates = [v.get("date") for v in (getattr(result, "indices", None) or {}).values() if v.get("date")]
    traded = any((q or {}).get("volume") for q in (getattr(result, "quotes", None) or {}).values())
    return bool(dates) and all(d < day for d in dates) and not traded


def _latest_index_dates(day: str) -> list[str]:
    """The day of each index's latest daily bar."""
    return [bars["Date"].iloc[-1].strftime("%Y-%m-%d")
            for bars in (rank._index_bars(code, day) for code in rank.INDICES) if not bars.empty]


class ScanLoop:
    def __init__(self, config: dict, basket: str = "VN30", *, now: Callable[[], datetime] | None = None,
                 run: Callable | None = None, read_book: Callable | None = None, matches: Callable | None = None,
                 every: timedelta = EVERY, index_dates: Callable[[str], list[str]] | None = None,
                 read_live: Callable | None = None):
        if run is None:
            from tradingagents import scan

            run = scan.run
        if read_book is None or matches is None:
            from tradingagents.dataflows.vendors import tcbs

            read_book, matches = read_book or tcbs.book, matches or tcbs.all_matches
        self.config, self.basket, self.every = config, basket, every
        self._now, self._run, self._read_book, self._matches = now or rank.hanoi_now, run, read_book, matches
        self._read_live = read_live or market_stream.live_state
        self.state = LoopState()
        self._index_dates = index_dates or _latest_index_dates
        self._holiday_checked: str | None = None
        self._holiday_asked: datetime | None = None     # set while the day is marked by this check alone
        self.started: datetime | None = None
        self.version = 0                # bumped after every scan, good or failed, and by a beat that changes something
        self.slow_version = 0           # as ``version``, without the beats; the SSE stream watches it
        self._scan_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._fast_thread: threading.Thread | None = None
        self._fast_started: datetime | None = None
        self._fast_gate = threading.Lock()
        self._fast_error: str | None = None
        self._fastlog_error: str | None = None
        self.journal_mark = (None, None)

    def in_session(self, now: datetime, st: LoopState | None = None) -> bool:
        """``st`` is a snapshot the caller already read; default the current state."""
        day = now.date().isoformat()
        st = st or self.state
        return now.weekday() < 5 and st.no_session != day and rank.session_open(day, now)

    def due(self, now: datetime) -> bool:
        st = self.state
        return self.in_session(now, st) and (st.last_try is None or now - st.last_try >= self.every)

    def stale(self, now: datetime, st: LoopState | None = None) -> bool:
        st = st or self.state
        since = st.last_ok or self.started      # just started: the first scan has had no time yet
        return self.in_session(now, st) and (since is None or now - since > STALE)

    def red(self) -> bool:
        return self.state.failures >= RED_AFTER

    def tick(self) -> bool:
        """Scan if one is due; True when it did."""
        now = self._now()
        if not self.due(now):
            return False
        self.scan_once(now)
        return True

    def scan_once(self, now: datetime) -> None:
        from tradingagents.dataflows.vendors import tcbs

        with self._scan_lock:
            with self._state_lock:
                initial = self.state
            s, portfolio, account_read = dataclasses.replace(initial, last_try=now), None, False
            try:
                data = self._read_book()
                portfolio = tcbs.portfolio_from_book(data)
                s.book, s.book_at, s.book_error = data, now, ""
                account_read = True
            except Exception as exc:  # noqa: BLE001 — the market is still read without the account
                s.book_error = redact_ids(str(exc))
            try:
                result = self._run(self.config, self.basket, portfolio,
                                   capture=self._matches if portfolio is not None else None)
            except Exception as exc:  # noqa: BLE001 — kept and tried again at the next beat
                s.failures, s.error = s.failures + 1, redact_ids(str(exc))
                logger.warning("The UI's scan failed (%d in a row): %s", s.failures, s.error)
            else:
                s.failures, s.error, s.last_ok, s.result = 0, "", now, result
                day = now.date().isoformat()
                if now.time() >= HOLIDAY_CHECK and _no_session(result, day):
                    s.no_session = day
            merged_fast = None
            if s.last_ok == now and getattr(result, "basis", None) is not None:
                from tradingagents.ui import fastbeat

                day = now.date().isoformat()
                record = daily.read_day(self.config, self.basket, day)
                recorded = _recorded_alerts(record)
                points = record.get("scans", {}).get("points", [])
                with self._state_lock:
                    original_fast = self.state.fast
                source_fast = original_fast
                if source_fast is None or source_fast.day != day:
                    source_fast = fastbeat.FastState.empty(day, result.basis, recorded=recorded, points=points)
                merged_fast = fastbeat.merge_scan(source_fast, result, now,
                                                  s.book if account_read else None, recorded, points)
            with self._state_lock:
                current = self.state
                if merged_fast is not None:
                    if current.fast is not original_fast:
                        current_fast = current.fast
                        if current_fast is None or current_fast.day != day:
                            current_fast = fastbeat.FastState.empty(day, result.basis)
                        merged_fast = fastbeat.merge_scan(current_fast, result, now,
                                                         s.book if account_read else None, recorded, points)
                    current = dataclasses.replace(current, fast=merged_fast)
                current = dataclasses.replace(current, book=s.book, book_at=s.book_at,
                                              book_error=s.book_error, failures=s.failures, error=s.error,
                                              last_try=s.last_try, last_ok=s.last_ok, result=s.result,
                                              no_session=s.no_session)
                self.state = current
                self.version += 1
                self.slow_version += 1

    def check_holiday(self) -> None:
        """Once a day, after the close of a weekday nothing recorded: with every index's latest bar
        older than today, there was no session. The source may only be late, so that verdict is asked
        again until an index shows today's bar."""
        now = self._now()
        day = now.date().isoformat()
        if now.weekday() >= 5 or not rank.session_closed(day, now):
            return
        again = self._holiday_checked == day
        if again:
            if self._holiday_asked is None or now - self._holiday_asked < HOLIDAY_RECHECK:
                return
            self._holiday_asked = now
        else:
            self._holiday_checked, self._holiday_asked = day, None
            last_ok = self.state.last_ok
            record = daily.read_day(self.config, self.basket, day)
            if (last_ok and last_ok.date() == now.date()) or record.get("scans") or record.get("evening"):
                return
        try:
            dates = self._index_dates(day)
        except Exception as exc:  # noqa: BLE001 — the day stays as it was
            logger.warning("The holiday check failed: %s", redact_ids(str(exc)))
            return
        holiday = bool(dates) and all(d < day for d in dates)
        if again:
            if day not in dates:
                return
            self._holiday_asked = None
        elif holiday:
            self._holiday_asked = now
        else:
            return
        with self._state_lock:
            self.state = dataclasses.replace(self.state, no_session=day if holiday else None)
            self.version += 1
            self.slow_version += 1

    def fast_tick(self) -> bool:
        """Read the stream store and publish one price beat without touching the network."""
        from tradingagents.ui import fastbeat

        now = self._now()
        with self._state_lock:
            state = self.state
        day = now.date().isoformat()
        if (not self.in_session(now, state) or fastbeat.time_in_lunch(now) or
                state.last_ok is None or state.last_ok.date().isoformat() != day):
            return False
        with self._fast_gate:
            if self._fast_started is not None and now - self._fast_started < FAST_EVERY:
                return False
            self._fast_started = now
        basis = state.fast.basis if state.fast is not None else getattr(state.result, "basis", None)
        if basis is None:
            return False
        symbols = set(basis.symbols) | set(basis.held)
        symbols.update(pick.get("symbol") for pick in (basis.watch.picks if basis.watch else []) if pick.get("symbol"))
        try:
            rows, indices = self._read_live(collect.db_path(self.config), symbols, now=now, timeout=0.5)
            source_fast = state.fast or fastbeat.FastState.empty(day, basis)
            updated = fastbeat.beat(source_fast, rows, indices, now)
            with self._state_lock:
                current = self.state
                if current.fast is not source_fast:
                    updated = fastbeat.beat(current.fast or fastbeat.FastState.empty(day, basis), rows, indices, now)
                old_rev = current.fast.rev if current.fast is not None else None
                self.state = dataclasses.replace(current, fast=updated)
                if updated.rev != old_rev:
                    self.version += 1
            if updated.unwritten:
                self._record_fast_alerts(updated, now)
            self._fast_error = None
            return True
        except Exception as exc:  # noqa: BLE001 — fast failures do not affect slow health
            try:
                with self._state_lock:
                    current = self.state
                    current_fast = current.fast
                if current_fast is not None:
                    updated = fastbeat.beat(current_fast, None, None, now)
                    with self._state_lock:
                        current = self.state
                        if current.fast is not current_fast:
                            updated = fastbeat.beat(current.fast or current_fast, None, None, now)
                        old_rev = current.fast.rev if current.fast is not None else None
                        self.state = dataclasses.replace(current, fast=updated)
                        if updated.rev != old_rev:
                            self.version += 1
            except Exception:  # noqa: BLE001 — preserve the original store error
                logger.exception("The UI's fast fallback transition failed")
            error = redact_ids(str(exc))
            if error != self._fast_error:
                logger.warning("The UI's fast beat failed: %s", error)
                self._fast_error = error
            return True

    def _record_fast_alerts(self, state, now: datetime) -> None:
        from tradingagents.ui import fastlog

        previous_mark = self.journal_mark
        current_mtime = self._journal_mtime()
        before = (previous_mark[0] if previous_mark[1] == current_mtime else current_mtime)
        self.journal_mark = (before, None)
        try:
            recorded = fastlog.record(self.config, self.basket, state, now)
        except Exception as exc:  # noqa: BLE001 — keep the alert live and retry next beat
            self.journal_mark = previous_mark
            error = redact_ids(str(exc))
            if error != self._fastlog_error:
                logger.warning("The UI's fast alert log failed: %s", error)
                self._fastlog_error = error
            return
        with self._state_lock:
            current = self.state
            if current.fast is state:
                self.state = dataclasses.replace(current, fast=recorded)
        self.journal_mark = (before, self._journal_mtime())
        self._fastlog_error = None

    def _journal_mtime(self):
        path = daily._path(self.config, self.basket, self._now().date().isoformat())
        try:
            return path.stat().st_mtime_ns
        except OSError:
            return None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self.started = self._now()
        self._thread = threading.Thread(target=self._loop, name="ui-scan", daemon=True)
        self._fast_thread = threading.Thread(target=self._fast_loop, name="ui-fast", daemon=True)
        self._thread.start()
        self._fast_thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while True:
            try:
                self.tick()
                self.check_holiday()
            except Exception:  # noqa: BLE001 — the thread must outlive any one scan
                logger.exception("The UI's scan loop failed")
            if self._stop.wait(TICK_S):
                return

    def _fast_loop(self) -> None:
        while not self._stop.wait(0.5):
            try:
                self.fast_tick()
            except Exception:  # noqa: BLE001 — one fast beat must not kill the thread
                logger.exception("The UI's fast beat failed")


def _recorded_alerts(record: dict) -> set[tuple[str, str, str]]:
    return {(a.get("symbol"), a.get("kind"), a.get("level"))
            for a in (record.get("scans", {}).get("alerts", []) or [])
            if a.get("symbol") and a.get("kind") and a.get("level")}
