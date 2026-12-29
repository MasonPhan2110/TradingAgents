"""``MarketStream``: the listings followed, the token, database trouble and unexpected errors (AC-23 to
AC-27, AC-36, AC-39), on fake streams and a fake clock."""

import base64
import json
import logging
import sqlite3
import threading
import time
from datetime import timedelta
from types import SimpleNamespace

import pytest

from tests.test_market_stream_loop import _CLOSE, DAY, World, _when
from tests.test_market_stream_state import _snapshot
from tradingagents import market_stream
from tradingagents.dataflows.errors import VendorNotConfiguredError, VendorUnavailableError
from tradingagents.dataflows.vendors import tcbs
from tradingagents.dataflows.vendors import tcbs_stream as ts

pytestmark = pytest.mark.unit

CUSTODY = "105C" + "123456"
ACCOUNT = "0001" + "234567"
CHANNELS = {"board": ("bp", "bi", "op", "tm", "fe"), "history": ("C001", "C002S60")}


def _jwt(name):
    parts = ('{"alg": "HS256"}', f'{{"sub": "{name}"}}', "signature")
    return ".".join(base64.urlsafe_b64encode(part.encode()).decode().rstrip("=") for part in parts)


TOKEN, NEW_TOKEN, OTHER_TOKEN = _jwt("first"), _jwt("second"), _jwt("other")
SECRETS = (TOKEN, NEW_TOKEN, OTHER_TOKEN, CUSTODY, ACCOUNT)


def _leak():
    return VendorUnavailableError(f"Bearer {TOKEN} and {OTHER_TOKEN} of {CUSTODY}, account {ACCOUNT}")


def _book(*codes):
    return SimpleNamespace(positions=[SimpleNamespace(ticker=code, quantity=100) for code in codes])


class Account:
    """A ``read_book``; set ``error`` to have it fail."""

    def __init__(self, *codes):
        self.codes, self.error, self.reads = codes, None, 0

    def __call__(self):
        self.reads += 1
        if self.error:
            raise self.error
        return _book(*self.codes)


class SignIn:
    def __init__(self, value=TOKEN):
        self.value = value

    def __call__(self):
        return self.value


@pytest.fixture
def world(tmp_path):
    made = []

    def make(*args, **kwargs):
        made.append(World(tmp_path, *args, **kwargs))
        return made[-1]

    yield make
    for each in made:
        each.loop.close()


def _subscribed(stream):
    return [request[1] for request in stream.requests if request[0] == "subscribe"]


def _no_secret(w, caplog):
    text = "\n".join(w.said) + caplog.text
    stored = w.db.read_bytes() if w.db.exists() else b""
    for secret in SECRETS:
        assert secret not in text and secret.encode() not in stored


# --- the listings (AC-23, AC-24) ------------------------------------------------------------------


def test_the_basket_and_the_stocks_held_are_followed_without_repeats(world):
    w = world(symbols=("FPT", "VCB"), read_book=Account("VCB", "HPG"))

    w.step()

    for kind, stream in (("board", w.board), ("history", w.history)):
        assert [r for r in stream.requests if r[0] == "subscribe"] == [
            ("subscribe", ("FPT", "VCB", "HPG"), CHANNELS[kind])]
    assert ("snapshot", ("FPT", "VCB", "HPG"), True) in w.board.requests
    assert w.told("mã đang giữ") == ["Theo dõi thêm 1 mã đang giữ: HPG."]


def test_both_are_read_again_at_the_start_of_each_session(world):
    account = Account("HPG")
    w = world("14:59:00", read_book=account)
    w.step()
    w.until("15:00:30")
    account.codes = ("SSI",)
    w.symbols = ["VCB"]

    w.clock = _when("09:00:00", "2026-12-30")
    w.step()

    assert w.listed == ["VN30", "VN30"] and account.reads == 2
    assert _subscribed(w.board) == [("VCB", "SSI")]


def test_an_unreadable_account_is_warned_of_once_and_tried_every_ten_minutes(world):
    account = Account("HPG")
    account.error = RuntimeError("no account")
    w = world(read_book=account)
    w.step()
    w.dated()  # or the day would pass for a holiday
    board, history = w.board, w.history

    w.until("13:39:59", every=10)

    assert account.reads == 1 and _subscribed(board) == [("FPT",)]

    w.until("13:51:00", every=10)  # read at about 13:40 and 13:50

    assert account.reads == 3
    assert len(w.told("Không đọc được tài khoản")) == 1

    account.error = None
    w.until("14:01:00", every=10)

    assert account.reads == 4 and w.board is board and w.history is history
    for stream in (board, history):
        assert _subscribed(stream) == [("FPT",), ("HPG",)]
    assert ("snapshot", ("HPG",), True) in board.requests

    w.until("14:30:00", every=30)

    assert account.reads == 4


def test_an_unreadable_basket_is_the_last_one_known_and_tried_every_minute(world):
    w = world("14:59:00", symbols=("FPT", "VCB"), read_book=Account("HPG"))
    w.step()
    w.until("15:00:30")
    listed = []

    def broken(basket):
        listed.append(w.clock)
        raise VendorUnavailableError("down")

    w.loop._list_symbols = broken
    w.clock = _when("09:00:00", "2026-12-30")
    w.step()

    assert sorted(_subscribed(w.board)[0]) == ["FPT", "HPG", "VCB"]

    w.until("09:02:30")

    assert listed == [_when(f"09:0{minute}:00", "2026-12-30") for minute in range(3)]
    assert len(w.told("Không đọc được rổ VN30")) == 1

    w.loop._list_symbols = lambda basket: [{"symbol": "FPT"}, {"symbol": "SSI"}]
    board = w.board
    w.until("09:03:00")

    assert w.board is board and _subscribed(board)[-1] == ("SSI",)
    assert ("snapshot", ("SSI",), True) in board.requests


def test_with_no_basket_known_the_stocks_held_are_followed_alone(world):
    w = world(read_book=Account("HPG"))

    def broken(basket):
        raise VendorUnavailableError("down")

    w.loop._list_symbols = broken

    w.step()

    assert _subscribed(w.board) == [("HPG",)] and _subscribed(w.history) == [("HPG",)]


def test_a_slow_listing_read_holds_up_nothing_and_is_not_read_twice(world):
    release, began = threading.Event(), []
    w = world(read_book=Account("HPG"))

    def slow(basket):
        began.append(basket)
        release.wait(20)
        return [{"symbol": "FPT"}]

    w.loop._list_symbols = slow
    started = time.monotonic()

    w.step()  # the account alone is enough to connect
    w.give(_snapshot, {"symbol": "HPG"})
    w.until("13:35:00", every=5)

    assert time.monotonic() - started < 5
    assert began == ["VN30"] and _subscribed(w.board) == [("HPG",)]
    assert "13:33" in w.minutes(symbol="HPG")

    release.set()
    deadline = time.monotonic() + 3
    while len(_subscribed(w.board)) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
        w.step()

    assert _subscribed(w.board) == [("HPG",), ("FPT",)]


# --- the token (AC-25, AC-26) ---------------------------------------------------------------------


def test_with_no_token_nothing_is_requested_and_a_sign_in_is_picked_up(world):
    token, account = SignIn(None), Account("HPG")
    w = world(token=token, read_book=account)

    w.until("13:35:00", every=10)

    assert w.opened() == {"board": 0, "history": 0} and w.listed == [] and account.reads == 0
    assert len(w.told("tradingagents login tcbs")) == 1
    assert w.told("TCBS_TOKEN") == []

    token.value = TOKEN
    w.clock += timedelta(seconds=10)
    w.step()

    assert w.opened() == {"board": 1, "history": 1} and w.board.signed_in


@pytest.mark.parametrize("refusing", ["board", "history"])
def test_a_refused_token_is_not_sent_again_until_a_new_sign_in(world, refusing):
    token, account = SignIn(), Account("HPG")
    account.error = RuntimeError("down")
    w = world("09:30:00", token=token, read_book=account)
    w.step()
    w.online = {"board": False, "history": False}
    old = (w.board, w.history)
    getattr(w, refusing).fail(VendorNotConfiguredError("refused"))
    w.step()

    assert all(stream.closed.is_set() for stream in old)

    w.until("10:30:00", every=10)

    assert w.opened() == {"board": 1, "history": 1} and account.reads == 1 and w.listed == ["VN30"]
    assert len(w.told("tradingagents login tcbs")) == 1
    assert w.told("ngày nghỉ") == [] and w.told("Mất kết nối") == []

    token.value, account.error = NEW_TOKEN, None
    w.online = {"board": True, "history": True}
    w.until("10:30:10")

    assert w.opened() == {"board": 2, "history": 2} and w.board.signed_in and w.history.signed_in
    assert account.reads == 2 and _subscribed(w.board) == [("FPT", "HPG")]
    assert len(w.told("Đã nối lại bảng giá")) == 1


def test_the_next_session_tries_a_refused_token_once(world):
    w = world("14:30:00", token=SignIn())
    w.step()
    w.online = {"board": False, "history": False}
    w.board.fail(VendorNotConfiguredError("refused"))
    w.until("15:30:00", every=30)

    w.clock = _when("09:00:00", "2026-12-30")
    w.step()
    assert w.opened() == {"board": 2, "history": 2}

    w.board.fail(VendorNotConfiguredError("refused"))
    w.until("09:30:00", every=10)

    assert w.opened() == {"board": 2, "history": 2}
    assert len(w.told("tradingagents login tcbs")) == 2


def test_with_tcbs_token_set_the_message_says_to_replace_it_and_restart(world, monkeypatch):
    monkeypatch.setenv("TCBS_TOKEN", TOKEN)
    w = world(token=SignIn())
    w.step()

    w.board.fail(VendorNotConfiguredError("refused"))
    w.step()

    (line,) = w.told("tradingagents login tcbs")
    assert "TCBS_TOKEN" in line and "khởi động lại" in line and TOKEN not in line


def test_a_token_that_disappears_closes_both_streams(world):
    token = SignIn()
    w = world(token=token)
    w.step()

    token.value = None
    w.until("13:30:10")

    assert w.board.closed.is_set() and w.history.closed.is_set()
    assert w.opened() == {"board": 1, "history": 1}
    assert len(w.told("tradingagents login tcbs")) == 1


def test_a_refusal_while_reading_the_account_is_only_the_accounts_failure(world):
    account = Account("HPG")
    account.error = VendorNotConfiguredError("refused")
    w = world(token=SignIn(), read_book=account)

    w.step()
    w.until("13:31:00")

    assert not w.board.closed.is_set() and w.board.signed_in
    assert w.told("tradingagents login tcbs") == [] and len(w.told("Không đọc được tài khoản")) == 1


# --- secrets (AC-27) ------------------------------------------------------------------------------


def test_errors_of_the_listings_and_a_reader_are_told_without_secrets(world, caplog):
    account = Account("HPG")
    account.error = _leak()
    w = world(token=SignIn(), read_book=account)

    def broken(basket):
        raise _leak()

    w.loop._list_symbols = broken

    with caplog.at_level(logging.DEBUG):
        w.step()
        w.until("13:30:05")
        w.history.fail(RuntimeError(str(_leak())))
        w.step()

    assert "VN30" in caplog.text and "RuntimeError" in caplog.text
    assert w.told("Không đọc được tài khoản") and w.told("Không đọc được rổ")
    _no_secret(w, caplog)


def test_errors_of_a_pass_a_write_and_a_close_are_logged_without_secrets(world, caplog):
    w = world(token=SignIn())
    w.step()
    w.dated()
    w.until("13:30:05")

    def disk(*rows):
        raise sqlite3.OperationalError(str(_leak()))

    def bug():
        raise RuntimeError(str(_leak()))

    def close():
        bug()

    write, w.loop._store.write = w.loop._store.write, disk
    w.board.close = close
    with caplog.at_level(logging.DEBUG):
        w.until("13:30:15")
        w.loop._store.write = write
        w.loop._heard = bug
        w.step()

    assert "RuntimeError" in caplog.text and "OperationalError" in caplog.text
    assert "Traceback" not in caplog.text
    _no_secret(w, caplog)
    del w.loop._heard
    w.board.inbox.put(_CLOSE)  # the reader its failed close left waiting


# --- database trouble (AC-39) ---------------------------------------------------------------------


def _every_minute(w):
    assert set(w.minutes()) == {f"13:{minute}" for minute in range(30, 35)}
    assert w.minutes()["13:31"]["volume"] == 0 and w.latest()["FPT"]["volume_total"] == 1000


def test_minutes_that_ended_while_the_database_was_locked_are_stored_afterwards(world, tmp_path, caplog):
    store = market_stream.Store({"market_db_path": str(tmp_path / "market.db")}, timeout=0.01)
    w = world(store=store)
    w.step()
    w.dated()
    w.until("13:30:30")
    w.tick(1000)
    w.until("13:30:40")
    other = sqlite3.connect(w.db)
    other.execute("BEGIN EXCLUSIVE")
    readers = (w.board.thread, w.history.thread)

    w.until("13:35:10")

    assert all(reader.is_alive() for reader in readers) and w.opened() == {"board": 1, "history": 1}
    assert caplog.text.count("Storing the stream failed") == 1
    assert w.told("Đã ghi lại được") == []
    other.rollback()
    other.close()
    w.until("13:35:15")

    _every_minute(w)
    assert len(w.told("Đã ghi lại được")) == 1


def test_a_write_that_fails_as_on_a_full_disk_is_tried_again_within_five_seconds(world, caplog):
    w = world()
    w.step()
    w.dated()
    w.until("13:30:30")
    w.tick(1000)
    w.until("13:30:40")
    write, tries = w.loop._store.write, []

    def full(*rows):
        tries.append(w.clock)
        raise sqlite3.OperationalError("database or disk is full")

    w.loop._store.write = full
    w.until("13:35:10")

    assert max((b - a).total_seconds() for a, b in zip(tries, tries[1:], strict=False)) <= 5
    assert caplog.text.count("Storing the stream failed") == 1

    w.loop._store.write = write
    w.until("13:35:15")

    _every_minute(w)
    assert len(w.told("Đã ghi lại được")) == 1


# --- unexpected errors (AC-36) --------------------------------------------------------------------


def test_after_an_unexpected_error_the_loop_goes_on_a_minute_later(world, caplog):
    w = world()
    w.step()
    w.dated()
    w.until("13:30:30")
    w.tick(1000)
    w.until("13:30:40")
    write = w.loop._store.write
    w.loop._store.write = _raise(sqlite3.OperationalError("locked"))
    w.until("13:31:10")  # 13:30 is finished and pending
    old = (w.board, w.history)
    w.loop._store.write = write
    collect, w.loop._collect_minutes = w.loop._collect_minutes, _raise(KeyError("bug"))

    w.clock += timedelta(seconds=1)
    w.loop.step()  # does not raise
    w.loop._collect_minutes = collect

    assert "KeyError" in caplog.text and all(stream.closed.is_set() for stream in old)

    w.until("13:32:09")
    assert w.opened() == {"board": 1, "history": 1}

    w.until("13:32:15")

    assert w.opened() == {"board": 2, "history": 2} and w.board.signed_in
    assert w.minutes()["13:30"]["volume"] == 200
    assert DAY in {row["day"] for row in w.minutes().values()}


@pytest.mark.parametrize("refusing", ["board", "history"])
def test_waiting_for_a_sign_in_stops_the_basket_retries_and_keeps_looking_at_the_token(world, refusing):
    token, listed = SignIn(), []
    w = world(token=token)

    def broken(basket):
        listed.append(w.clock)
        raise VendorUnavailableError("down")

    w.loop._list_symbols = broken
    w.step()
    getattr(w, refusing).fail(VendorNotConfiguredError("refused"))
    w.step()

    w.until("13:40:00", every=10)

    assert len(listed) == 1 and w.opened() == {"board": 1, "history": 1}
    assert w.loop._pause() <= 10  # how long run() sleeps before it looks at the token again

    token.value = NEW_TOKEN
    w.clock += timedelta(seconds=10)
    w.step()

    assert len(listed) == 2 and w.opened() == {"board": 2, "history": 2}


@pytest.mark.parametrize("failing", ["factory", "token"])
def test_an_error_at_the_start_does_not_end_the_loop(world, caplog, failing):
    w = world()
    name = "_token" if failing == "token" else "_factories"
    good = getattr(w.loop, name)
    error = RuntimeError(f"start failed for {CUSTODY}")
    setattr(w.loop, name, _raise(error) if failing == "token" else dict.fromkeys(good, _raise(error)))

    w.loop.step()  # does not raise

    assert "RuntimeError" in caplog.text and CUSTODY not in caplog.text

    setattr(w.loop, name, good)
    w.until("13:30:59")
    assert w.opened() == {"board": 0, "history": 0}

    w.until("13:31:01")

    assert w.opened() == {"board": 1, "history": 1} and w.board.signed_in


def _raise(error):
    def fail(*_args, **_kwargs):
        raise error

    return fail


# --- a sign-in while connected (AC-25, AC-26) -----------------------------------------------------


@pytest.mark.parametrize("refusing", ["board", "history"])
@pytest.mark.parametrize("signed_in", [True, False], ids=["connected", "handshaking"])
def test_only_the_token_a_refused_connection_used_is_not_sent_again(world, refusing, signed_in):
    token = SignIn()
    w = world(token=token)
    if not signed_in:
        w.online = {"board": False, "history": False}
    w.step()
    old = (w.board, w.history)
    deadline = time.monotonic() + 3
    while any(stream.sent_token is None for stream in old) and time.monotonic() < deadline:
        time.sleep(0.01)

    token.value = NEW_TOKEN  # the user signs in again, the old token not yet refused
    w.until("13:30:20")

    assert w.opened() == {"board": 1, "history": 1}

    w.online = {"board": True, "history": True}
    getattr(w, refusing).fail(VendorNotConfiguredError("refused"))
    w.until("13:30:50")

    assert all(stream.closed.is_set() for stream in old)
    assert w.opened() == {"board": 2, "history": 2}
    for stream in (w.board, w.history):
        assert stream.sent_token == NEW_TOKEN and stream.signed_in
    assert w.told("tradingagents login tcbs") == []

    token.value = TOKEN  # the refused one is not sent again in this session
    w.board.fail(VendorNotConfiguredError("refused"))
    w.until("13:31:30")

    assert w.opened() == {"board": 2, "history": 2}
    assert len(w.told("tradingagents login tcbs")) == 1


class _Socket:
    """Accepts the sign-in, then answers each ``recv`` with the next of ``after``."""

    def __init__(self, *after):
        self.frames = ['d|0|{"success": true}', *after]

    def send(self, message):
        pass

    def recv(self, timeout):
        frame = self.frames.pop(0)
        if isinstance(frame, BaseException):
            raise frame
        return frame

    def close(self):
        pass


def test_the_client_names_the_token_its_connection_signed_in_with(monkeypatch):
    token = SignIn()
    monkeypatch.setattr(tcbs, "token", token)
    refusal = "d|0|" + json.dumps({"success": False})
    sockets = [_Socket(OSError("reset")), _Socket(refusal)]
    sent = []

    def connected(up, at):
        if up:
            sent.append(client.sent_token)
            token.value = NEW_TOKEN if len(sent) == 1 else OTHER_TOKEN

    client = ts.BoardStream(connect=lambda url: sockets.pop(0), sleep=lambda _seconds: None, on_connection=connected)
    assert client.sent_token is None

    with pytest.raises(VendorNotConfiguredError):
        list(client.records())

    assert sent == [TOKEN, NEW_TOKEN] and client.sent_token == NEW_TOKEN
