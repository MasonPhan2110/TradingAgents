"""``MarketStream``: the loop through the session, on fake streams and a fake clock, driven by ``step()``."""

import base64
import logging
import queue
import sqlite3
import threading
import time
from datetime import datetime, timedelta

import pytest

from tests.test_market_stream_state import NOW, _ask, _bid, _demand, _index, _snapshot, _tick
from tradingagents import market_stream, rank
from tradingagents.dataflows.errors import VendorNotConfiguredError, VendorUnavailableError
from tradingagents.dataflows.vendors import tcbs_stream as ts

pytestmark = pytest.mark.unit

DAY = "2026-12-29"  # a Tuesday
_CLOSE = object()


def _when(clock, day=DAY):
    return datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=rank.HANOI)


class FakeStream:
    """A client whose ``records()`` hands out what the test gives it, on the reader thread.
    ``give`` returns once the reader has passed it to the loop."""

    def __init__(self, kind, **options):
        self.kind, self.options = kind, options
        self.inbox = queue.Queue()
        self.signed_in = False
        self.last_frame_at = None
        self.requests = []
        self.closed = threading.Event()
        self.thread = None
        self.read_token = lambda: None
        self.sent_token = None  # as the real client: read once per connection

    def subscribe(self, symbols, channels):
        self.requests.append(("subscribe", tuple(symbols), tuple(channels)))

    def subscribe_indices(self, ids):
        self.requests.append(("indices", tuple(ids)))

    def request_snapshot(self, symbols, every_sign_in=False):
        self.requests.append(("snapshot", tuple(symbols), every_sign_in))

    def records(self):
        self.thread = threading.current_thread()
        self.sent_token = self.read_token()
        while True:
            item = self.inbox.get()
            try:
                if item is _CLOSE:
                    return
                if isinstance(item, BaseException):
                    raise item
                if callable(item):
                    item()
                else:
                    yield item
            finally:
                self.inbox.task_done()

    def give(self, item):
        self.inbox.put(item)
        self.inbox.join()

    def fail(self, error):
        self.inbox.put(error)
        self.thread.join(2)
        assert not self.thread.is_alive()

    def sign_in(self, at):
        def accept():
            self.signed_in, self.last_frame_at = True, at
            self.options["on_connection"](True, at)

        self.give(accept)

    def lose(self, at):
        def drop():
            self.signed_in = False
            self.options["on_connection"](False, at)

        self.give(drop)

    def close(self):
        self.closed.set()
        self.signed_in = False
        self.inbox.put(_CLOSE)


class World:
    """A ``MarketStream`` with a clock of its own. While ``online``, a stream it opens is signed in
    at the next pass and gives a sign of life at every pass."""

    def __init__(self, tmp_path, start="13:30:00", day=DAY, symbols=("FPT",), **options):
        self.clock = _when(start, day)
        self.streams = {"board": [], "history": []}
        self.online = {"board": True, "history": True}
        self.said, self.listed = [], []
        self.db = tmp_path / "market.db"
        self.symbols = list(symbols)
        self.token = options.setdefault("token", lambda: "test-token")  # tests have no sign-in of their own
        self.loop = market_stream.MarketStream(
            {"market_db_path": str(self.db)}, now=lambda: self.clock, say=self.said.append,
            board=lambda **kw: self._new("board", kw), history=lambda **kw: self._new("history", kw),
            list_symbols=self._list, **options)

    def _list(self, basket):
        self.listed.append(basket)
        return [{"symbol": symbol} for symbol in self.symbols]

    def _new(self, kind, options):
        self.streams[kind].append(FakeStream(kind, **options))
        self.streams[kind][-1].read_token = self.token
        return self.streams[kind][-1]

    @property
    def board(self):
        return self.streams["board"][-1]

    @property
    def history(self):
        return self.streams["history"][-1]

    def opened(self):
        return {kind: len(streams) for kind, streams in self.streams.items()}

    def _serve(self):
        for kind, streams in self.streams.items():
            if not streams or not self.online[kind] or streams[-1].closed.is_set():
                continue
            fake = streams[-1]
            if not fake.signed_in:
                if fake.thread is None or fake.thread.is_alive():
                    fake.sign_in(self.clock)
            else:
                fake.last_frame_at = self.clock

    def step(self):
        self.loop.step()
        self._serve()
        self.loop.step()

    def until(self, clock, day=None, every=1):
        target = _when(clock, day or self.clock.date().isoformat())
        self.step()
        while self.clock < target:
            self.clock = min(target, self.clock + timedelta(seconds=every))
            self._serve()
            self.loop.step()

    def give(self, maker, *args, **kw):
        """A record received now."""
        record = maker(*args, at=(self.clock - NOW).total_seconds(), **kw)
        record = record[0] if isinstance(record, list) else record
        (self.board if record.stream == "board" else self.history).give(record)

    def dated(self):
        self.give(_snapshot, {"symbol": "FPT"})

    def tick(self, total, **kw):
        self.give(_tick, total=total, sec=int(self.clock.timestamp()), **kw)

    def minutes(self, day=DAY, symbol="FPT"):
        return {row["time"]: row for row in market_stream.minutes(self.db, symbol, day)}

    def latest(self):
        return market_stream.latest(self.db, now=self.clock)

    def told(self, part):
        return [line for line in self.said if part in line]


@pytest.fixture
def world(tmp_path):
    made = []

    def make(*args, **kwargs):
        made.append(World(tmp_path, *args, **kwargs))
        return made[-1]

    yield make
    for each in made:
        each.loop.close()


# --- the session (AC-20, AC-21, AC-22) ------------------------------------------------------------


def test_before_the_session_no_stream_is_opened_until_nine(world):
    w = world("08:00:00")

    w.until("08:59:59", every=30)

    assert w.opened() == {"board": 0, "history": 0} and w.listed == []
    assert w.told("ngủ đến") == ["Ngoài phiên, ngủ đến 09:00 ngày 29/12/2026."]

    w.until("09:00:00")

    assert w.opened() == {"board": 1, "history": 1} and w.listed == ["VN30"]


def test_each_stream_is_asked_for_its_channels(world):
    w = world(symbols=("fpt", "VCB"))

    w.step()

    codes = ("FPT", "VCB")
    assert w.board.requests == [("subscribe", codes, ("bp", "bi", "op", "tm", "fe")), ("indices", (1, 2)),
                                ("snapshot", codes, True)]
    assert w.history.requests == [("subscribe", codes, ("C001", "C002S60"))]
    for stream in (w.board, w.history):
        assert stream.options["silence_limit"] == 30
        assert stream.options["now"]() == w.clock
    assert w.told("Theo dõi") == ["Theo dõi 2 mã rổ VN30: FPT, VCB."]
    assert len(w.told("Đã kết nối bảng giá lúc 13:30:00")) == 1
    assert len(w.told("Đã kết nối luồng khớp lệnh lúc 13:30:00")) == 1


def test_on_a_saturday_the_loop_sleeps_until_monday(world):
    w = world("10:00:00", day="2027-01-02")

    w.until("10:05:00", every=30)

    assert w.opened() == {"board": 0, "history": 0}
    assert w.told("ngủ đến") == ["Ngoài phiên, ngủ đến 09:00 ngày 04/01/2027."]

    w.clock = _when("09:00:00", "2027-01-04")
    w.step()

    assert w.opened() == {"board": 1, "history": 1}


def test_after_the_close_the_last_minute_is_stored_and_the_streams_closed(world):
    w = world("14:58:00")
    w.step()
    w.dated()
    w.until("14:59:30")
    w.tick(1000)
    w.until("15:00:04")

    assert not w.board.closed.is_set()

    w.until("15:00:30")

    assert w.board.closed.is_set() and w.history.closed.is_set()
    assert w.minutes()["14:59"]["volume"] == 200
    assert w.latest()["FPT"]["volume_total"] == 1000
    assert w.told("ngủ đến") == ["Ngoài phiên, ngủ đến 09:00 ngày 30/12/2026."]
    assert w.told("Mất kết nối") == []

    w.until("15:30:00", every=60)

    assert w.opened() == {"board": 1, "history": 1}


def test_the_next_session_starts_afresh(world):
    w = world("14:59:00")
    w.step()
    w.dated()
    w.tick(5000)
    w.until("15:01:00")

    w.clock = _when("09:00:00", "2026-12-30")
    w.step()
    w.give(_snapshot, {"symbol": "FPT"}, day="30/12/2026")
    w.until("09:00:10")

    assert w.opened() == {"board": 2, "history": 2} and w.listed == ["VN30", "VN30"]
    row = w.latest()["FPT"]
    assert (row["day"], row["volume_total"]) == ("2026-12-30", None)


def test_the_connection_is_kept_over_lunch_and_reconnected_when_lost(world):
    w = world("11:29:00")
    w.step()
    w.dated()
    w.until("11:45:00", every=10)
    w.online["history"] = False
    w.history.lose(w.clock)
    w.until("12:10:00", every=10)
    w.online["history"] = True
    w.until("13:02:00", every=10)

    assert w.opened() == {"board": 1, "history": 1}
    assert not w.board.closed.is_set() and w.board.signed_in and w.history.signed_in
    assert set(w.minutes()) == {"11:29", "13:00"}  # none of lunch
    assert w.told("Mất kết nối luồng khớp lệnh") == ["Mất kết nối luồng khớp lệnh lúc 11:45:00, đang nối lại."]
    assert w.told("Đã nối lại") == ["Đã nối lại luồng khớp lệnh lúc 12:10:00."]


def test_a_day_with_nothing_dated_today_is_a_holiday_from_twenty_past_nine(world):
    w = world("09:00:00")
    w.step()
    w.give(_snapshot, {"symbol": "FPT"}, day="28/12/2026")

    w.until("09:19:59", every=10)

    assert not w.board.closed.is_set()

    w.until("09:20:00")

    assert w.board.closed.is_set() and w.history.closed.is_set()
    assert w.told("ngày nghỉ") == ["Hôm nay không có giao dịch (ngày nghỉ)."]
    assert w.told("ngủ đến") == ["Ngoài phiên, ngủ đến 09:00 ngày 30/12/2026."]

    w.until("14:00:00", every=600)

    assert w.opened() == {"board": 1, "history": 1}


def test_a_holiday_needs_five_minutes_of_both_streams_alive(world):
    w = world("10:00:00")
    w.until("10:04:00", every=10)
    w.history.lose(w.clock)  # the five minutes start again
    w.until("10:08:50", every=10)

    assert not w.board.closed.is_set()

    w.until("10:09:00", every=10)

    assert w.board.closed.is_set()


def test_a_stream_that_is_down_never_makes_a_holiday(world):
    w = world("09:00:00")
    w.online["history"] = False

    w.until("09:40:00", every=10)

    assert not w.board.closed.is_set() and w.told("ngày nghỉ") == []


def test_streams_gone_silent_do_not_make_a_holiday(world):
    w = world("09:00:00")
    w.step()
    w.online = {"board": False, "history": False}  # signed in, but no more sign of life

    w.until("09:40:00", every=10)

    assert w.told("ngày nghỉ") == []


def test_a_day_with_a_record_of_today_is_no_holiday(world):
    w = world("09:00:00")
    w.step()
    w.dated()

    w.until("09:40:00", every=10)

    assert not w.board.closed.is_set()


def test_with_nothing_followed_no_day_is_taken_for_a_holiday(world):
    w = world("09:00:00", symbols=())

    w.until("09:40:00", every=10)

    assert w.board.requests == [("indices", (1, 2))] and w.history.requests == []
    assert not w.board.closed.is_set()


def test_a_listing_read_that_fails_leaves_the_streams_open(world, caplog):
    w = world()

    def broken(basket):
        raise VendorUnavailableError("account 0001234567890 unreadable")

    w.loop._list_symbols = broken

    w.step()

    assert w.opened() == {"board": 1, "history": 1}
    assert "0001234567890" not in caplog.text and "VN30" in caplog.text


# --- the minute series and the latest state (AC-7, AC-38) -----------------------------------------


def test_a_minute_is_stored_between_five_and_fifteen_seconds_after_it_ends(world):
    w = world()
    w.step()
    w.dated()
    w.until("13:31:10")
    w.tick(1000)
    w.until("13:32:04")

    assert "13:31" not in w.minutes()

    w.until("13:32:15")

    assert w.minutes()["13:31"]["volume"] == 200
    assert set(w.minutes()) == {"13:30", "13:31"}


def test_a_late_record_updates_the_same_row(world):
    w = world()
    w.step()
    w.dated()
    w.until("13:32:30")

    assert w.minutes()["13:31"]["buy_volume"] == 0

    w.give(_demand, sec=int(_when("13:31:00").timestamp()), totalBUVol=300, totalSDVol=100)
    w.until("13:32:36")

    assert (w.minutes()["13:31"]["buy_volume"], w.minutes()["13:31"]["sell_volume"]) == (300, 100)


def test_the_latest_state_is_stored_within_five_seconds_and_no_transaction_stays_open(world):
    w = world()
    w.step()
    w.dated()
    for total in (1000, 2000, 3000):
        w.tick(total)
        w.give(_index)
        w.until((w.clock + timedelta(seconds=5)).strftime("%H:%M:%S"))

        assert w.latest()["FPT"]["volume_total"] == total
        assert market_stream.latest_indices(w.db, now=w.clock)["VNINDEX"]["value"] == 1700.5
        other = sqlite3.connect(w.db, timeout=0)
        other.execute("BEGIN EXCLUSIVE")
        other.rollback()
        other.close()


def test_a_locked_database_loses_no_minute(world):
    w = world()
    w.step()
    w.dated()
    w.until("13:30:30")
    other = sqlite3.connect(w.db)
    w.loop._store.timeout = 0
    w.loop._store.close()
    other.execute("BEGIN EXCLUSIVE")

    w.until("13:32:30")

    other.rollback()
    other.close()
    w.until("13:32:40")
    assert set(w.minutes()) == {"13:30", "13:31"}


# --- the streams (AC-17, AC-18, AC-19) ------------------------------------------------------------


def test_with_the_history_down_prices_book_and_indices_are_still_stored(world):
    w = world()
    w.online["history"] = False
    w.step()
    w.dated()
    w.give(_bid)
    w.give(_ask)
    w.give(_index)

    w.until("13:32:10")

    row = w.minutes()["13:31"]
    assert row["imbalance"] is not None and row["volume"] is None
    assert w.latest()["FPT"]["bid1_price"] == 99900
    assert market_stream.index_minutes(w.db, "VNINDEX", DAY)[-1]["value"] == 1700.5


def test_with_the_board_down_the_history_is_still_stored(world):
    w = world()
    w.online["board"] = False
    w.step()
    w.until("13:30:30")
    w.tick(1000)

    w.until("13:32:10")

    assert w.minutes()["13:31"]["volume"] == 0
    assert w.minutes()["13:31"]["imbalance"] is None
    (row,) = market_stream.latest(w.db, max_age=None, now=w.clock).values()
    assert row["volume_total"] == 1000


@pytest.mark.parametrize("error", [VendorUnavailableError("gave up"), RuntimeError("bug")])
def test_a_stream_that_gave_up_is_started_again_a_minute_later(world, error):
    w = world()
    w.step()
    w.online["history"] = False
    board = w.board
    w.history.fail(error)
    w.until("13:30:59")

    assert w.opened() == {"board": 1, "history": 1}

    for _ in range(2):  # it gives up twice more
        w.until((w.clock + timedelta(seconds=2)).strftime("%H:%M:%S"))
        w.history.fail(error)
        w.until((w.clock + timedelta(seconds=59)).strftime("%H:%M:%S"))
    w.online["history"] = True
    w.until("13:34:00")

    assert w.opened() == {"board": 1, "history": 4} and w.board is board and not board.closed.is_set()
    assert w.told("Mất kết nối") == ["Mất kết nối luồng khớp lệnh lúc 13:30:00, đang nối lại."]
    assert len(w.told("Đã nối lại luồng khớp lệnh lúc 13:3")) == 1


def test_an_unexpected_error_of_a_reader_is_logged_without_identifiers(world, caplog):
    w = world()
    w.step()

    with caplog.at_level(logging.ERROR):
        w.history.fail(RuntimeError("account 0001234567890"))
        w.step()

    assert "RuntimeError" in caplog.text and "0001234567890" not in caplog.text


def test_no_stream_is_started_again_after_the_session(world):
    w = world("14:59:30")
    w.step()
    w.online["history"] = False
    w.history.fail(VendorUnavailableError("gave up"))

    w.until("15:02:00")

    assert w.opened() == {"board": 1, "history": 1}


def test_a_refused_token_closes_both_streams_for_the_session(world):
    w = world("09:30:00")
    w.step()
    w.online = {"board": False, "history": False}
    w.board.fail(VendorNotConfiguredError("refused"))

    w.until("10:30:00", every=10)

    assert w.history.closed.is_set() and w.opened() == {"board": 1, "history": 1}
    assert len(w.told("tradingagents login tcbs")) == 1
    assert w.told("ngày nghỉ") == []

    w.online = {"board": True, "history": True}
    w.clock = _when("09:00:00", "2026-12-30")
    w.step()

    assert w.opened() == {"board": 2, "history": 2}


def test_what_arrived_before_a_refusal_is_still_stored(world):
    w = world()
    w.step()
    w.dated()
    w.until("13:30:10")
    w.tick(1000)
    w.online = {"board": False, "history": False}

    w.board.fail(VendorNotConfiguredError("refused"))
    w.loop.step()

    assert w.latest()["FPT"]["volume_total"] == 1000


def test_events_of_a_closed_stream_are_ignored(world):
    w = world()
    w.step()
    old = w.board
    w.clock += timedelta(seconds=100)  # the computer slept
    w.step()
    said = list(w.said)

    old.options["on_connection"](False, w.clock)
    w.step()

    assert w.said == said


def test_records_are_never_told_one_by_one(world):
    w = world()
    w.step()
    w.dated()
    w.step()
    said = list(w.said)

    for total in range(100, 2100, 100):
        w.tick(total)
    w.until("13:31:30")

    assert w.minutes()["13:30"]["volume_total"] == 2000
    assert w.said == said


def test_a_sleeping_computer_loses_both_streams_and_opens_them_again(world):
    w = world()
    w.step()
    w.dated()
    w.until("13:31:30")
    old = (w.board, w.history)

    w.clock = _when("13:35:00")
    w.step()
    w.dated()
    w.until("13:36:10")

    assert all(stream.closed.is_set() for stream in old)
    assert w.opened() == {"board": 2, "history": 2}
    assert set(w.minutes()) == {"13:30", "13:35"}
    assert w.told("Mất kết nối bảng giá") == ["Mất kết nối bảng giá lúc 13:31:30, đang nối lại."]
    assert w.told("Đã nối lại bảng giá") == ["Đã nối lại bảng giá lúc 13:35:00."]


def test_a_silent_connection_of_the_real_client_is_reconnected(tmp_path, monkeypatch):
    claims = base64.urlsafe_b64encode(b'{"sub": "test"}').decode()
    monkeypatch.setenv("TCBS_TOKEN", f"header.{claims}.signature")
    clock = [0.0]
    again, release = threading.Event(), threading.Event()
    opened = []

    class Connection:
        def __init__(self, first):
            self.frames, self.first, self.closed = ['d|0|{"success": true}'], first, False

        def send(self, message):
            pass

        def recv(self, timeout):
            if self.frames:
                if not self.first:
                    again.set()
                return self.frames.pop()
            if self.first:
                clock[0] += timeout
            else:
                release.wait(timeout)
            raise TimeoutError

        def close(self):
            self.closed = True

    def connect(url):
        opened.append(Connection(not opened))
        return opened[-1]

    said = []
    loop = market_stream.MarketStream(
        {"market_db_path": str(tmp_path / "market.db")}, now=lambda: _when("13:30:00"), say=said.append,
        board=lambda **kw: ts.BoardStream(connect=connect, monotonic=lambda: clock[0],
                                          **{**kw, "sleep": lambda _seconds: None}),
        history=lambda **kw: FakeStream("history", **kw), list_symbols=lambda basket: [{"symbol": "FPT"}])
    try:
        loop.step()
        assert again.wait(3)
        deadline = time.monotonic() + 3
        while not any("Đã nối lại bảng giá" in line for line in said) and time.monotonic() < deadline:
            time.sleep(0.01)
            loop.step()

        assert len(opened) == 2 and opened[0].closed and clock[0] > 30
        assert [line.split(" lúc")[0] for line in said if "bảng giá" in line] == [
            "Đã kết nối bảng giá", "Mất kết nối bảng giá", "Đã nối lại bảng giá"]
    finally:
        release.set()
        loop.close()


# --- running and stopping -------------------------------------------------------------------------


def test_run_waits_a_second_in_the_session_and_longer_while_asleep(world):
    waits = []

    def wait(seconds):
        waits.append(seconds)
        w.clock += timedelta(seconds=seconds)
        if w.clock >= _when("09:00:03"):
            w.loop.stop()

    w = world("08:58:00", wait=wait)

    w.loop.run()

    assert waits == [30, 30, 30, 30, 1, 1, 1]
    assert w.opened() == {"board": 1, "history": 1}


def test_stop_ends_a_sleeping_loop_at_once(tmp_path):
    loop = market_stream.MarketStream({"market_db_path": str(tmp_path / "market.db")}, say=lambda _line: None,
                                      now=lambda: _when("20:00:00"))
    thread = threading.Thread(target=loop.run, daemon=True)
    thread.start()

    loop.stop()
    thread.join(2)
    loop.close()

    assert not thread.is_alive()


def test_by_default_the_time_is_hanois(tmp_path, monkeypatch):
    said = []
    loop = market_stream.MarketStream({"market_db_path": str(tmp_path / "market.db")}, say=said.append)
    monkeypatch.setattr(rank, "hanoi_now", lambda: _when("08:00:00"))

    loop.step()
    loop.close()

    assert said == ["Ngoài phiên, ngủ đến 09:00 ngày 29/12/2026."]


def test_stop_ends_the_clients_wait_between_tries(world):
    w = world()
    w.step()

    w.loop.stop()

    began = time.monotonic()
    w.board.options["sleep"](30)
    assert time.monotonic() - began < 2


def test_close_stores_the_finished_minutes_and_stops_the_readers(world):
    w = world()
    w.step()
    w.dated()
    w.until("13:30:30")
    w.tick(1000)
    w.until("13:30:59")
    w.clock = _when("13:31:01")  # over, but not yet five seconds ago
    readers = [w.board.thread, w.history.thread]

    w.loop.close()
    w.loop.close()

    assert w.minutes()["13:30"]["volume"] == 200
    assert w.board.closed.is_set() and w.history.closed.is_set()
    assert not any(thread.is_alive() for thread in readers)
    assert w.loop._store._conn is None


def test_close_does_not_wait_for_a_connection_that_will_not_close(world):
    w = world()
    w.step()
    w.dated()
    release = threading.Event()
    w.board.close = w.history.close = lambda: release.wait(20)

    began = time.monotonic()
    w.loop.close()

    assert time.monotonic() - began < 4
    release.set()
    for stream in (w.board, w.history):
        stream.inbox.put(_CLOSE)


# --- further boundaries (AC-7, AC-19, AC-20, AC-21, AC-38) ----------------------------------------


def test_every_minute_gets_a_row_per_listing_and_per_index_within_fifteen_seconds(world):
    w = world(symbols=("FPT", "VCB"))
    w.step()
    w.dated()
    w.give(_index, 1)
    w.give(_index, 2)

    def times():
        return ([sorted(w.minutes(symbol=symbol)) for symbol in ("FPT", "VCB")]
                + [[row["time"] for row in market_stream.index_minutes(w.db, code, DAY)]
                   for code in ("VNINDEX", "VN30")])

    w.until("13:31:04")
    assert times() == [[], [], [], []]

    w.until("13:31:15")
    assert times() == [["13:30"]] * 4

    w.until("13:32:15")
    assert times() == [["13:30", "13:31"]] * 4


def test_the_latest_state_is_written_at_least_every_five_seconds_without_new_records(world):
    w = world()
    w.step()
    w.dated()
    written = []
    write = w.loop._store.write

    def spy(*rows):
        written.append(w.clock)
        write(*rows)

    w.loop._store.write = spy

    w.until("13:31:00")

    moments = [_when("13:30:00"), *written, w.clock]
    assert max((later - earlier).total_seconds() for earlier, later in zip(moments, moments[1:], strict=False)) <= 5


def test_a_board_that_gave_up_is_started_again_and_asks_for_the_snapshot(world):
    w = world()
    w.step()
    w.online["board"] = False
    history = w.history
    w.board.fail(VendorUnavailableError("gave up"))
    w.until("13:30:59")

    assert w.opened() == {"board": 1, "history": 1}

    w.online["board"] = True
    w.until("13:31:05")

    assert w.opened() == {"board": 2, "history": 1} and w.history is history and not history.closed.is_set()
    assert ("snapshot", ("FPT",), True) in w.board.requests
    assert w.told("Mất kết nối") == ["Mất kết nối bảng giá lúc 13:30:00, đang nối lại."]
    assert len(w.told("Đã nối lại bảng giá lúc 13:31:0")) == 1


def test_a_stream_that_gave_up_over_lunch_is_signed_in_again_before_one(world):
    w = world("11:59:00")
    w.step()
    w.online["history"] = False
    w.history.fail(VendorUnavailableError("gave up"))
    w.online["history"] = True

    w.until("12:01:00")

    assert w.opened() == {"board": 1, "history": 2} and w.history.signed_in
    assert not w.board.closed.is_set()


def test_after_fridays_close_the_loop_sleeps_until_monday(world):
    w = world("14:59:00", day="2027-01-01")
    w.step()

    w.until("15:00:30")

    assert w.board.closed.is_set() and w.history.closed.is_set()
    assert w.told("ngủ đến") == ["Ngoài phiên, ngủ đến 09:00 ngày 04/01/2027."]
