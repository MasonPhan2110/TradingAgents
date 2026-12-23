"""The UI's scan: every two minutes in the session, never on a weekend or a holiday, a failure
kept and tried again at the next beat, and never the model's review."""

from datetime import datetime, timedelta
from types import SimpleNamespace

import pandas as pd
import pytest

from tradingagents import daily, rank
from tradingagents.ui import scanloop
from tradingagents.ui.scanloop import ScanLoop

MONDAY = datetime(2026, 11, 9, 9, 50, tzinfo=rank.HANOI)
BOOK = {"accounts": [{"accountNo": "1", "error": None, "cash": 100.0,
                      "holdings": [{"symbol": "TCB", "stock": True, "quantity": 10.0, "avgPrice": 20_000.0}]}],
        "derivatives": {}}


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


def _loop(clock, index_date="2026-11-09", fail=None, book=None, quotes=None, during=None):
    calls = []

    def run(config, basket, portfolio, **kw):
        calls.append({"portfolio": portfolio, **kw})
        if during:
            during()
        if fail and fail():
            raise RuntimeError("TCBS 500")
        return SimpleNamespace(day=clock().date().isoformat(), indices={"VN30": {"date": index_date}}, quotes=quotes or {})

    def read_book():
        if book is not None:
            return book()
        return BOOK

    loop = ScanLoop({"results_dir": "/unused"}, "VN30", now=clock, run=run, read_book=read_book,
                    matches=lambda: [])
    return loop, calls


@pytest.mark.unit
def test_it_scans_every_two_minutes_in_the_session_only():
    clock = Clock(MONDAY)
    loop, calls = _loop(clock)
    assert loop.tick() is True and len(calls) == 1
    clock.now = MONDAY + timedelta(minutes=1)
    assert loop.tick() is False
    clock.now = MONDAY + timedelta(minutes=2)
    assert loop.tick() is True and len(calls) == 2 and loop.version == 2
    for when in (datetime(2026, 11, 9, 8, 59, tzinfo=rank.HANOI), datetime(2026, 11, 9, 15, 0, tzinfo=rank.HANOI),
                 datetime(2026, 11, 7, 10, 0, tzinfo=rank.HANOI)):              # before, after, a Saturday
        clock.now = when
        assert loop.tick() is False
    assert all("review" not in c for c in calls)


@pytest.mark.unit
def test_the_account_is_read_once_and_handed_to_the_scan():
    clock = Clock(MONDAY)
    loop, calls = _loop(clock)
    loop.tick()
    assert calls[0]["portfolio"].positions[0].ticker == "TCB" and callable(calls[0]["capture"])
    assert loop.state.book == BOOK and loop.state.book_at == MONDAY and loop.state.book_error == ""


@pytest.mark.unit
def test_without_the_account_the_scan_still_reads_the_market():
    clock = Clock(MONDAY)

    def no_sign_in():
        raise RuntimeError("TCBS is not signed in")

    loop, calls = _loop(clock, book=no_sign_in)
    loop.tick()
    assert calls[0]["portfolio"] is None and calls[0]["capture"] is None
    assert loop.state.book_error == "TCBS is not signed in" and loop.state.last_ok == MONDAY


@pytest.mark.unit
def test_failures_are_kept_and_turn_red_after_three():
    clock = Clock(MONDAY)
    failing = [True, True, True, False]
    loop, _calls = _loop(clock, fail=lambda: failing.pop(0))
    for i in range(3):
        clock.now = MONDAY + timedelta(minutes=2 * i)
        loop.tick()
    assert loop.state.failures == 3 and loop.red() and loop.state.error == "TCBS 500" and loop.version == 3
    clock.now = MONDAY + timedelta(minutes=6)
    loop.tick()
    assert loop.state.failures == 0 and not loop.red() and loop.state.error == ""


@pytest.mark.unit
def test_a_holiday_stops_the_scans_for_the_day():
    early = datetime(2026, 11, 9, 9, 10, tzinfo=rank.HANOI)
    clock = Clock(early)
    loop, calls = _loop(clock, index_date="2026-11-06")
    loop.tick()
    assert loop.state.no_session is None                         # before 09:20 the index may not have traded yet
    clock.now = datetime(2026, 11, 9, 9, 25, tzinfo=rank.HANOI)
    loop.tick()
    assert loop.state.no_session == "2026-11-09"
    clock.now = datetime(2026, 11, 9, 9, 40, tzinfo=rank.HANOI)
    assert loop.tick() is False and len(calls) == 2 and not loop.stale(clock.now)


@pytest.mark.unit
def test_a_machine_that_slept_scans_once_on_waking_and_shows_stale_data_before():
    clock = Clock(MONDAY)
    loop, calls = _loop(clock)
    loop.tick()
    assert not loop.stale(MONDAY + timedelta(minutes=4))
    assert loop.stale(MONDAY + timedelta(minutes=6))
    clock.now = MONDAY + timedelta(hours=1, minutes=40)
    assert loop.tick() is True and loop.tick() is False and len(calls) == 2


@pytest.mark.unit
def test_a_book_with_a_failed_sub_account_is_never_taken_for_the_book():
    clock = Clock(MONDAY)
    partial = {"accounts": [*BOOK["accounts"], {"accountNo": "2", "error": "806003", "cash": None, "holdings": []}],
               "derivatives": {}}
    current = [BOOK]
    loop, calls = _loop(clock, book=lambda: current[0])
    loop.tick()
    current[0] = partial
    clock.now = MONDAY + timedelta(minutes=2)
    loop.tick()
    assert loop.state.book == BOOK and loop.state.book_at == MONDAY
    assert "could not serve the whole book" in loop.state.book_error
    assert calls[1]["portfolio"] is None and calls[1]["capture"] is None


@pytest.mark.unit
def test_a_first_scan_with_a_failed_sub_account_keeps_no_book():
    clock = Clock(MONDAY)
    partial = {"accounts": [{"accountNo": "2", "error": "806003", "cash": None, "holdings": []}], "derivatives": {}}
    loop, calls = _loop(clock, book=lambda: partial)
    loop.tick()
    assert loop.state.book is None and "could not serve the whole book" in loop.state.book_error
    assert calls[0]["portfolio"] is None and calls[0]["capture"] is None


@pytest.mark.unit
def test_readers_see_the_previous_scan_until_the_new_one_is_published():
    clock = Clock(MONDAY)
    seen = []
    holder = {}
    loop, _calls = _loop(clock, during=lambda: seen.append((holder["loop"].state.result, holder["loop"].state.last_try)))
    holder["loop"] = loop
    loop.tick()
    first = loop.state.result
    clock.now = MONDAY + timedelta(minutes=2)
    loop.tick()
    assert seen[0] == (None, None)
    assert seen[1] == (first, MONDAY)
    assert loop.state.result is not first and loop.state.last_try == clock.now


@pytest.mark.unit
def test_an_index_without_a_bar_but_a_traded_quote_is_not_a_holiday():
    clock = Clock(datetime(2026, 11, 9, 9, 25, tzinfo=rank.HANOI))
    loop, calls = _loop(clock, index_date="2026-11-06", quotes={"TCB": {"price": 21_000, "volume": 1200}})
    loop.tick()
    assert loop.state.no_session is None
    clock.now = datetime(2026, 11, 9, 9, 40, tzinfo=rank.HANOI)
    assert loop.tick() is True and len(calls) == 2


@pytest.mark.unit
def test_errors_shown_to_the_screens_carry_no_account_numbers():
    clock = Clock(MONDAY)

    def book():
        raise RuntimeError("TCBS 806003 for 0001L00001 custody 105C123456 ref 123456789012")

    loop, _calls = _loop(clock, book=book, fail=lambda: True)
    loop.tick()
    for text in (loop.state.book_error, loop.state.error):
        assert "0001L00001" not in text and "105C123456" not in text and "123456789012" not in text
    assert "***" in loop.state.book_error and "806003" in loop.state.book_error


# --- secrets in errors (t329 s3) ---------------------------------------------

SECRET = "tcbs-secret-token-ABCDEF"


def _secret_loop(clock, scan_exc=None, book_exc=None):
    def run(config, basket, portfolio, **kw):
        if scan_exc:
            raise scan_exc
        return SimpleNamespace(day=clock().date().isoformat(), indices={"VN30": {"date": "2026-11-09"}}, quotes={})

    def read_book():
        if book_exc:
            raise book_exc
        return BOOK

    return ScanLoop({"results_dir": "/unused"}, "VN30", now=clock, run=run, read_book=read_book, matches=lambda: [])


@pytest.mark.unit
def test_a_scan_error_with_a_secret_is_masked(monkeypatch):
    from tradingagents import settings_store
    monkeypatch.setenv("TCBS_TOKEN", SECRET)
    loop = _secret_loop(Clock(MONDAY), scan_exc=RuntimeError(f"401 token={SECRET}"))
    loop.tick()
    assert SECRET not in loop.state.error and settings_store.mask(SECRET) in loop.state.error
    assert loop.state.error.startswith("401 token=") and loop.state.failures == 1


@pytest.mark.unit
def test_a_book_error_with_a_secret_is_masked(monkeypatch):
    from tradingagents import settings_store
    monkeypatch.setenv("TCBS_TOKEN", SECRET)
    loop = _secret_loop(Clock(MONDAY), book_exc=RuntimeError(f"bad {SECRET}"))
    loop.tick()
    assert SECRET not in loop.state.book_error and settings_store.mask(SECRET) in loop.state.book_error


@pytest.mark.unit
def test_identifiers_and_all_digit_secrets_are_hidden_together(monkeypatch):
    digits = "98765432101"
    monkeypatch.setenv("TCBS_TOKEN", SECRET)
    monkeypatch.setenv("OPENAI_API_KEY", digits)
    loop = _secret_loop(Clock(MONDAY), scan_exc=RuntimeError(f"{SECRET} 105C123456 {digits} 0001L00001"))
    loop.tick()
    text = loop.state.error
    for hidden in (SECRET, "105C123456", digits, "0001L00001"):
        assert hidden not in text
    assert "***" in text


@pytest.mark.unit
def test_the_warning_log_carries_no_secret(monkeypatch, caplog):
    monkeypatch.setenv("TCBS_TOKEN", SECRET)
    loop = _secret_loop(Clock(MONDAY), scan_exc=RuntimeError(f"401 token={SECRET}"))
    with caplog.at_level("DEBUG"):
        loop.tick()
    assert caplog.records and all(SECRET not in r.getMessage() and not r.exc_info for r in caplog.records)


@pytest.mark.unit
def test_errors_without_secrets_are_unchanged(monkeypatch):
    monkeypatch.setenv("TCBS_TOKEN", SECRET)
    loop = _secret_loop(Clock(MONDAY), scan_exc=RuntimeError("TCBS 500 plain"))
    loop.tick()
    assert loop.state.error == "TCBS 500 plain"


LATE = datetime(2026, 11, 9, 16, 0, tzinfo=rank.HANOI)


def _late(tmp_path, dates, now=LATE):
    asked = []

    def index_dates(day):
        asked.append(day)
        if isinstance(dates, Exception):
            raise dates
        return dates

    loop = ScanLoop({"results_dir": str(tmp_path)}, "VN30", now=Clock(now), run=lambda *a, **kw: None,
                    read_book=lambda: BOOK, matches=lambda: [], index_dates=index_dates)
    return loop, asked


@pytest.mark.unit
def test_holiday_found_after_a_late_start(tmp_path):
    loop, asked = _late(tmp_path, ["2026-11-06", "2026-11-06"])
    loop.check_holiday()
    assert loop.state.no_session == "2026-11-09" and asked == ["2026-11-09"] and loop.version == 1


@pytest.mark.unit
def test_a_trading_day_without_scans_stays_after(tmp_path):
    loop, asked = _late(tmp_path, ["2026-11-06", "2026-11-09"])
    loop.check_holiday()
    assert loop.state.no_session is None and asked == ["2026-11-09"]


@pytest.mark.unit
@pytest.mark.parametrize("dates", [RuntimeError("vnstock down"), []])
def test_holiday_check_failure_changes_nothing(tmp_path, dates):
    loop, asked = _late(tmp_path, dates)
    loop.check_holiday()
    loop.check_holiday()
    assert loop.state.no_session is None and loop.version == 0 and len(asked) == 1


@pytest.mark.unit
def test_holiday_checked_once(tmp_path):
    loop, asked = _late(tmp_path, ["2026-11-09"])
    loop.check_holiday()
    loop.check_holiday()
    assert len(asked) == 1


@pytest.mark.unit
def test_holiday_not_asked_before_15_on_a_weekend_or_after_scans(tmp_path):
    for now in (datetime(2026, 11, 9, 14, 59, tzinfo=rank.HANOI), datetime(2026, 11, 7, 16, 0, tzinfo=rank.HANOI)):
        loop, asked = _late(tmp_path, ["2026-11-06"], now)
        loop.check_holiday()
        assert asked == []
    daily.write_top({"results_dir": str(tmp_path)}, "VN30", "2026-11-09", "scans", {"runs": 1})
    loop, asked = _late(tmp_path, ["2026-11-06"])
    loop.check_holiday()
    assert asked == [] and loop.state.no_session is None


@pytest.mark.unit
def test_not_stale_just_after_start(monkeypatch):
    clock = Clock(MONDAY)
    loop, _calls = _loop(clock)
    monkeypatch.setattr(loop, "_loop", lambda: None)
    loop.start()
    assert loop.stale(MONDAY + timedelta(minutes=1)) is False


@pytest.mark.unit
def test_stale_when_no_scan_succeeds(monkeypatch):
    clock = Clock(MONDAY)
    loop, _calls = _loop(clock)
    assert loop.stale(MONDAY) is True                       # never started: as before
    monkeypatch.setattr(loop, "_loop", lambda: None)
    loop.start()
    assert loop.stale(MONDAY + timedelta(minutes=6)) is True


@pytest.mark.unit
def test_the_loop_checks_for_a_holiday(tmp_path):
    loop, _asked = _late(tmp_path, ["2026-11-06"])
    loop._stop.set()                                        # one pass
    loop._loop()
    assert loop.state.no_session == "2026-11-09"


@pytest.mark.unit
def test_latest_index_dates_reads_each_index_s_last_bar(monkeypatch):
    bars = {"VNINDEX": pd.DataFrame({"Date": pd.to_datetime(["2026-11-05", "2026-11-06"])}), "VN30": pd.DataFrame()}
    monkeypatch.setattr(rank, "_index_bars", lambda code, day: bars[code])
    assert scanloop._latest_index_dates("2026-11-09") == ["2026-11-06"]


@pytest.mark.unit
def test_holiday_not_asked_after_the_evening_record(tmp_path):
    daily.write_day({"results_dir": str(tmp_path)}, "VN30", "2026-11-09", "evening", {"closes": {}})
    loop, asked = _late(tmp_path, ["2026-11-06"])
    loop.check_holiday()
    assert asked == [] and loop.state.no_session is None


@pytest.mark.unit
def test_a_holiday_found_here_is_asked_again_until_the_bar_shows(tmp_path):
    dates = ["2026-11-06"]
    loop, asked = _late(tmp_path, dates)
    clock = loop._now
    loop.check_holiday()
    clock.now = LATE + timedelta(minutes=29)
    loop.check_holiday()
    assert len(asked) == 1
    clock.now = LATE + timedelta(minutes=30)
    loop.check_holiday()
    assert len(asked) == 2 and loop.state.no_session == "2026-11-09" and loop.version == 1
    dates[:] = ["2026-11-09"]                               # the source was only late
    clock.now = LATE + timedelta(minutes=60)
    loop.check_holiday()
    assert loop.state.no_session is None and loop.version == 2
    clock.now = LATE + timedelta(minutes=90)
    loop.check_holiday()
    assert len(asked) == 3


@pytest.mark.unit
def test_a_failed_second_ask_keeps_the_holiday_and_waits(tmp_path):
    loop, asked = _late(tmp_path, ["2026-11-06"])
    loop.check_holiday()

    def down(day):
        asked.append(day)
        raise RuntimeError("vnstock down")

    loop._index_dates = down
    loop._now.now = LATE + timedelta(minutes=30)
    loop.check_holiday()
    loop.check_holiday()
    assert len(asked) == 2 and loop.state.no_session == "2026-11-09"
