"""The TCBS websocket client: the real snapshot, signs of life, use from other threads.

Fake connections and clocks only; see ``test_tcbs_stream`` for the fakes and for
where the sample frames come from.
"""

import base64
import json
import logging
import threading

import pytest
from websockets.exceptions import ConnectionClosedError

from tests.test_tcbs_stream import (
    ACCEPTED,
    AUTH,
    BID,
    C001,
    DROPPED,
    FAKE_TOKEN,
    NOW,
    REFUSED,
    SNAPSHOT,
    Clock,
    FakeConnection,
    dialled_stream,
    fake_stream,
    sent_requests,
    sign_in_stream,
    ts,
)


@pytest.fixture(autouse=True)
def _token(monkeypatch):
    monkeypatch.setenv("TCBS_TOKEN", FAKE_TOKEN)


# --- the snapshot -----------------------------------------------------------------


def test_the_real_snapshot_gives_each_listing_its_fields():
    tcb, vcb = ts.decode_board(SNAPSHOT, NOW)
    assert (type(tcb), tcb.stream, tcb.channel, tcb.symbol) == (ts.Snapshot, "board", "38", "TCB")
    assert tcb.received_at == NOW
    assert tcb.raw == json.loads(SNAPSHOT[5:])["data"][0]
    assert vcb.symbol == "VCB"
    expected = {
        "trading_date": "2026-12-29",
        "bid_prices": (17800, 17750, 17700), "bid_volumes": (221600, 180500, 302100),
        "ask_prices": (17850, 17900, 17950), "ask_volumes": (257300, 410200, 198700),
        "ceiling": 18800, "floor": 16400, "reference": 17600,
        "price": 17800, "volume": 200, "change": 200, "change_percent": 1.136,
        "total_volume": 18615600, "total_value": 327544735000,
        "foreign_buy": 8745100, "foreign_sell": 3621275, "room": 174112875,
    }
    assert {name: getattr(tcb, name) for name in expected} == expected


@pytest.mark.parametrize("date", [..., None, "", "2026-12-29", "31/02/2026", 29122026, ["x"]])
def test_an_unreadable_snapshot_date_is_none(date):
    body = {"data": [{"symbol": "TCB"}]} | ({} if date is ... else {"tradingDate": date})
    (record,) = ts.decode_board("s|38|" + json.dumps(body), NOW)
    assert (record.symbol, record.trading_date) == ("TCB", None)


def test_a_snapshot_without_fields_is_all_unknown():
    (record,) = ts.decode_board('s|38|{"data": [{"symbol": "TCB"}]}', NOW)
    levels = (None, None, None)
    assert record.bid_prices == record.bid_volumes == levels
    assert record.ask_prices == record.ask_volumes == levels
    for name in ("ceiling", "floor", "reference", "price", "volume", "change", "change_percent",
                 "total_volume", "total_value", "foreign_buy", "foreign_sell", "room"):
        assert getattr(record, name) is None, name


def test_a_snapshot_of_no_listing_gives_no_record():
    assert ts.decode_board('s|38|{"data": [], "tradingDate": "29/12/2026"}', NOW) == []


def test_a_snapshot_whose_data_holds_something_else_is_malformed():
    with pytest.raises(ts.MalformedFrame):
        ts.decode_board('s|38|{"data": [1]}', NOW)


# --- signs of life ----------------------------------------------------------------


@pytest.mark.parametrize("cls", [ts.BoardStream, ts.HistoryStream])
def test_the_last_frame_time_counts_control_frames(cls):
    times = iter(range(100))
    seen = []
    stream, connection, _ = fake_stream(cls, "d|34|1", lambda: seen.append(stream.last_frame_at),
                                        "d|pi", lambda: stream.close(), now=lambda: next(times))
    assert stream.last_frame_at is None
    assert list(stream.records()) == []
    first = seen[0]  # after "d|34|1"
    assert stream.last_frame_at > first


def test_a_data_record_carries_the_time_of_its_frame():
    times = iter(range(100))
    stream, _, _ = fake_stream(ts.BoardStream, BID, now=lambda: next(times))
    record = next(stream.records())
    assert record.received_at == stream.last_frame_at


@pytest.mark.parametrize("cls, frame", [(ts.BoardStream, BID), (ts.HistoryStream, C001)])
def test_a_silent_stream_is_lost_after_the_limit_and_reconnected(cls, frame):
    stream, clock, connections = dialled_stream([ACCEPTED, frame], [ACCEPTED, frame], cls=cls)
    stream._silence_limit = 30
    reader = stream.records()
    next(reader)
    next(reader)
    assert clock.sleeps == [1]
    assert connections[0].closes == 1
    assert stream.reconnects == 1
    assert 31 < clock.time <= 33  # over 30 seconds of silence, then the wait of 1


def test_control_frames_keep_a_stream_with_a_silence_limit_alive():
    stream, connection, urls = fake_stream(
        ts.BoardStream, *[(25.0, "d|34|1")] * 4, (25.0, BID), silence_limit=30)
    next(stream.records())
    assert len(urls) == 1
    assert connection.closes == 0


def test_without_a_silence_limit_silence_is_not_a_loss():
    stream, _, urls = fake_stream(ts.BoardStream, (600.0, BID))
    next(stream.records())
    assert len(urls) == 1


def test_frames_already_waiting_are_read_however_late():
    stream, connection, urls = fake_stream(ts.BoardStream, BID, BID, silence_limit=30)
    reader = stream.records()
    next(reader)
    connection.clock.time += 100  # the caller was busy
    next(reader)
    assert len(urls) == 1


def _watched(*attempts, cls=ts.BoardStream):
    """A dialled stream and the list of ``(connected, at, what was sent so far)``."""
    stream, clock, connections = dialled_stream(*attempts, cls=cls)
    events = []
    stream._on_connection = lambda up, at: events.append((up, at, len(connections[-1].sent)))
    return stream, connections, events


def test_the_caller_is_told_of_each_sign_in_before_anything_is_subscribed():
    stream, connections, events = _watched([ACCEPTED, BID, DROPPED], [ACCEPTED, BID])
    stream.subscribe(["FPT"], ["tm"])
    stream.request_snapshot(["FPT"])
    assert not stream.signed_in
    reader = stream.records()
    next(reader)
    assert events == [(True, NOW, 1)]  # only the sign-in had been sent
    assert stream.signed_in
    next(reader)
    assert events[1:] == [(False, NOW, 3), (True, NOW, 1)]
    stream.close()
    stream.close()
    assert [up for up, *_ in events] == [True, False, True, False]
    assert not stream.signed_in


def test_a_subscription_made_in_the_callback_is_sent_once():
    stream, connection, _ = fake_stream(ts.BoardStream, BID)
    stream._on_connection = lambda up, at: up and stream.subscribe(["FPT"], ["tm"])
    next(stream.records())
    assert sent_requests(connection) == ["d|s|tk|tm|FPT"]


@pytest.mark.parametrize("attempt", [[REFUSED], []], ids=["refused", "no answer"])
def test_a_connection_that_never_signed_in_is_not_announced(attempt):
    stream, _, events = _watched(attempt)
    with pytest.raises((ts.VendorNotConfiguredError, ts.VendorUnavailableError)):
        next(stream.records())
    assert events == []


def test_a_token_refused_later_announces_the_end_once():
    stream, _, events = _watched([ACCEPTED, BID, REFUSED])
    reader = stream.records()
    next(reader)
    with pytest.raises(ts.VendorNotConfiguredError):
        next(reader)
    stream.close()
    assert [up for up, *_ in events] == [True, False]


def test_a_callback_that_raises_does_not_break_the_stream(caplog):
    def broken(up, at):
        raise RuntimeError(f"cannot use {FAKE_TOKEN}")

    stream, _, connections = dialled_stream([ACCEPTED, BID, DROPPED], [ACCEPTED, BID])
    stream._on_connection = broken
    stream.subscribe(["FPT"], ["tm"])
    caplog.set_level(logging.DEBUG)
    reader = stream.records()
    next(reader)
    next(reader)
    stream.close()
    assert connections[1].sent == [AUTH, "d|s|tk|tm|FPT"]
    assert "RuntimeError" in caplog.text
    assert FAKE_TOKEN not in caplog.text


@pytest.mark.parametrize("cls", [ts.BoardStream, ts.HistoryStream])
def test_both_streams_take_the_new_parameters(cls):
    events = []
    stream, _, _ = fake_stream(cls, BID if cls is ts.BoardStream else C001, silence_limit=30,
                               on_connection=lambda up, at: events.append(up))
    next(stream.records())
    stream.close()
    assert events == [True, False]


# --- the snapshot after every sign-in ---------------------------------------------


def test_a_snapshot_asked_for_every_sign_in_is_sent_after_each():
    stream, _, connections = dialled_stream(
        [ACCEPTED, BID, DROPPED], [ACCEPTED, BID, DROPPED], [ACCEPTED, BID])
    stream.subscribe(["FPT"], ["tm"])
    stream.request_snapshot(["FPT"], every_sign_in=True)
    stream.request_snapshot(["FPT"], every_sign_in=True)  # the same request is one
    reader = stream.records()
    for _ in range(3):
        next(reader)
    for connection in connections:
        assert connection.sent == [AUTH, "d|s|tk|tm|FPT", "d|r|tk||FPT"]


def test_a_snapshot_asked_for_every_sign_in_while_signed_in_is_sent_at_once():
    stream, connection, _ = sign_in_stream()
    stream.request_snapshot(["VCB"], every_sign_in=True)
    assert sent_requests(connection) == ["d|r|tk||VCB"]


# --- calls from another thread ----------------------------------------------------


def test_close_during_the_connect_sends_no_sign_in():
    connection = FakeConnection(Clock(), ACCEPTED, BID)

    def connect(url):
        stream.close()
        return connection

    stream = ts.BoardStream(connect=connect)
    assert list(stream.records()) == []
    assert connection.sent == []
    assert connection.closes == 1


class _BlockingSocket:
    """A connection whose ``recv`` waits, as the real one does, until closed or fed."""

    def __init__(self):
        self.sent, self.closed = [], False
        self.frames = [ACCEPTED]
        self.waiting, self.wake = threading.Event(), threading.Event()

    def send(self, message):
        if self.closed:
            raise ConnectionClosedError(None, None)
        self.sent.append(message)

    def recv(self, timeout):
        if self.frames:
            return self.frames.pop(0)
        self.waiting.set()
        assert self.wake.wait(5), "nothing woke the reader"
        self.wake.clear()
        if self.closed:
            raise ConnectionClosedError(None, None)
        return self.frames.pop(0)

    def close(self):
        self.closed = True
        self.wake.set()


def test_requests_and_close_from_another_thread_while_the_reader_waits():
    socket = _BlockingSocket()
    events, records, failures = [], [], []
    stream = ts.BoardStream(connect=lambda url: socket, sleep=lambda s: None,
                            on_connection=lambda up, at: events.append(up))

    def read():
        try:
            records.extend(stream.records())
        except BaseException as exc:  # seen by the test's thread
            failures.append(exc)

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    assert socket.waiting.wait(5)
    # Each of these returns while the other thread is inside ``recv``.
    stream.subscribe(["FPT"], ["tm"])
    stream.unsubscribe(["FPT"], ["tm"])
    stream.subscribe_indices([1])
    stream.request_snapshot(["FPT"], every_sign_in=True)
    stream.close()
    reader.join(5)
    assert not reader.is_alive()
    assert failures == []
    assert records == []
    assert events == [True, False]
    assert socket.sent[1:] == ["d|s|tk|tm|FPT", "d|u|tk|tm|FPT", "d|s|si|rt|1", "d|r|tk||FPT"]


def test_a_close_that_overtakes_the_sign_in_leaves_the_stream_signed_out():
    """The other thread has dropped the connection but waits for the callback to return."""
    events = []

    def on_connection(up, at):
        events.append(up)
        if up:
            thread.start()
            while not connection.closes:  # its close() got as far as the socket
                threading.Event().wait(0.001)

    stream, connection, _ = fake_stream(ts.BoardStream, BID, on_connection=on_connection)
    thread = threading.Thread(target=stream.close, daemon=True)
    assert list(stream.records()) == []
    thread.join(5)
    assert not stream.signed_in
    assert events == [True, False]


def test_a_connection_closed_between_two_reads_ends_the_loop():
    stream, connection, _ = fake_stream(ts.BoardStream, BID, BID)
    reader = stream.records()
    next(reader)
    thread = threading.Thread(target=stream.close)
    thread.start()
    thread.join(5)
    assert list(reader) == []
    assert connection.closes == 1


def test_a_frame_at_exactly_the_silence_limit_is_in_time():
    stream, connection, urls = fake_stream(ts.BoardStream, (30.0, BID), silence_limit=30)
    next(stream.records())
    assert len(urls) == 1
    assert connection.closes == 0


def test_silence_is_counted_from_the_last_control_frame():
    stream, clock, connections = dialled_stream([ACCEPTED, (25.0, "d|34|1")], [ACCEPTED, BID])
    stream._silence_limit = 30
    next(stream.records())
    assert connections[0].closes == 1
    assert 25 + 30 + 1 < clock.time <= 25 + 30 + 1 + 2  # the silence, then the wait of 1


def test_a_stream_that_stays_silent_is_given_up_after_ten_tries():
    stream, clock, connections = dialled_stream(*[[ACCEPTED]] * 11)
    stream._silence_limit = 30
    events = []
    stream._on_connection = lambda up, at: events.append(up)
    with pytest.raises(ts.VendorUnavailableError, match="silent"):
        next(stream.records())
    assert clock.sleeps == [1, 2, 4, 8, 16, 30, 30, 30, 30, 30]
    assert [connection.closes for connection in connections] == [1] * 11
    assert events == [True, False] * 11


def test_a_listing_left_out_of_the_snapshot_stops_nothing():
    partial = 's|38|{"data": [{"symbol": "TCB"}], "tradingDate": "29/12/2026"}'
    stream, _, _ = fake_stream(ts.BoardStream, partial, BID)
    stream.request_snapshot(["TCB", "VCB"])
    reader = stream.records()
    assert next(reader).symbol == "TCB"
    assert type(next(reader)) is ts.BidLevels


def test_a_binary_tmh_frame_counts_as_malformed():
    frame = "s|22|" + base64.b64encode(b"\x0a\x03TCB\x12\x05\x00\xff").decode("ascii")
    stream, _, _ = fake_stream(ts.BoardStream, frame, BID)
    assert type(next(stream.records())) is ts.BidLevels
    assert (stream.malformed_frames, stream.unknown_frames) == (1, 0)


def test_the_lock_is_free_while_the_client_waits():
    """No recv or sleep holds the lock: another thread's request returns meanwhile."""
    finished = []

    def ask(*_):
        thread = threading.Thread(target=lambda: stream.subscribe(["FPT"], ["tm"]), daemon=True)
        thread.start()
        thread.join(2)
        finished.append(not thread.is_alive())

    stream, _, connections = dialled_stream([ACCEPTED, ask, BID, DROPPED], [ACCEPTED, BID])
    stream._sleep = ask
    reader = stream.records()
    next(reader)
    next(reader)
    assert finished == [True, True]
    assert connections[1].sent == [AUTH, "d|s|tk|tm|FPT"]
