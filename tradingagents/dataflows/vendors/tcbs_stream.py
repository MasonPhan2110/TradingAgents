"""TCBS's two market-data websockets (developers.tcbs.com.vn).

* **board** (:data:`BOARD_URL`, docs section 5.2): best three bids and asks,
  matches, the day's match history, foreign trading, price band, indices and
  put-through.
* **history** (:data:`HISTORY_URL`, docs section 5.10): price per match or
  minute (``C001``) and supply and demand (``C002S60``, ``C002S900``).

Live check, 2026-12-29 13:31 to 13:35 Hanoi time (the run in
``docs/office/t417/requirements.md``, "Seen live"):

1. Both streams can be open at once with one token: they stayed open together for
   nearly 3 minutes and were not cut.
2. What ``C002S900`` means (foreign trading or 15-minute supply and demand):
   not verified, as no message came during the session, so its meaning is
   unclear.
3. One subscription accepted 10, 30, 100 and 711 symbols on both streams
   (``bp+bi+tm`` and ``C001``).
4. Prices are VND on both streams, equal to REST, and volumes are in shares.
   Prices are not to be rescaled.
5. The earlier part of the session is not sent again, on subscribing or after a
   reconnect.
6. ``C001`` is one record per match. Whether ``tmh`` frames name their symbol:
   not verified, as the session's ``tmh`` frames were binary.

``C001``: ``timeSec`` is the match's epoch second, and the running totals
(``totalTrading``, ``buyUpAcc``, ``sellDownAcc``) include that match. Records of
one second arrive out of order and often share one ``totalTrading``, which can
also lag by a match. ``C002S60`` arrives 0.1 to 0.3 s after each minute, its
``timeSec`` being the start of the minute it describes; a side with no volume can
lack its field (``totalBUVol``).

The band (ceiling, floor, reference) came only in the snapshot, never as ``s|4``.
The snapshot is one frame ``{"data": [{"symbol": ..}, ..], "tradingDate":
"dd/mm/yyyy"}`` with numbers as text, holding each listing's band, last match,
book, day totals, foreign trading and room (2 listings were asked). Index 1 is
VNINDEX and 2 is VN30, about every 5 s; VN30 has no ceiling or floor counts, and
volume and value are running totals. ``tmh`` frames (``s|22``) are binary in
base64 and count as malformed here.

Signs of life: the board sends ``d|34|1`` about every 5 s, the history stream
``d|pi`` about every 10 s. Before answering the sign-in the board stream sends
``d|33|15`` and the history stream ``d|33|30``.

Still unseen: the opening and closing auctions, the lunch break, the time before
09:00, a holiday, a token expiring while connected, a snapshot of over 2
listings, and held listings outside HOSE.

Data frames decode to :class:`StreamRecord` subclasses (:func:`decode_board`,
:func:`decode_history`). Prices are kept as TCBS sends them. A numeric field
that is missing or unusable is ``None``, and ``raw`` keeps the JSON as sent.

:class:`BoardStream` and :class:`HistoryStream` are each one connection to one
stream. They are synchronous and start no thread of their own (the
``websockets`` library has its own receiving thread). Keepalives go out while the
caller reads :meth:`~_Stream.records`, so a caller that stops reading for over
15 seconds is disconnected by the server.

A lost connection is reconnected inside :meth:`~_Stream.records`, after 1, 2, 4,
8, 16 and then 30 seconds, ten times at most; a data frame restores the ten. The
subscriptions still active are sent again, and ``reconnects`` tells how often
that happened, so a caller can notice a gap. Earlier data was not seen to be
sent again after a reconnect, but duplicates are not removed. A refused or
missing token is never retried.

A caller can tell that a silent stream is alive: ``last_frame_at`` is the time of
the last frame of any kind, control frames included, ``signed_in`` and
``on_connection`` tell of sign-ins and losses, and ``silence_limit`` makes that
many seconds without a frame a lost connection. Subscribing, asking for a
snapshot and closing may be done from another thread while one is inside
:meth:`~_Stream.records`.
"""

import base64
import contextlib
import json
import logging
import math
import re
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from websockets.exceptions import InvalidStatus, WebSocketException
from websockets.sync import client as ws_client

from tradingagents.dataflows.errors import (
    NoMarketDataError,
    VendorNotConfiguredError,
    VendorUnavailableError,
)
from tradingagents.dataflows.vendors import tcbs

logger = logging.getLogger(__name__)

BOARD_URL = "wss://openapi.tcbs.com.vn/ws/thesis/v1/stream/normal"
HISTORY_URL = "wss://openapi.tcbs.com.vn/ws/ouranos/v1/stream"


# --- records ----------------------------------------------------------------------

@dataclass(frozen=True)
class StreamRecord:
    stream: str  # "board" or "history"
    channel: str  # the board's frame id ("1", "22") or the history code ("C001")
    symbol: str | None
    received_at: datetime
    raw: dict


Levels = tuple[float | None, float | None, float | None]


@dataclass(frozen=True)
class BidLevels(StreamRecord):
    prices: Levels  # best first
    volumes: Levels


@dataclass(frozen=True)
class AskLevels(StreamRecord):
    prices: Levels  # best first
    volumes: Levels


@dataclass(frozen=True)
class ForeignFlow(StreamRecord):
    buy_volume: float | None
    sell_volume: float | None
    room: float | None


@dataclass(frozen=True)
class PriceBand(StreamRecord):
    ceiling: float | None
    floor: float | None
    reference: float | None


@dataclass(frozen=True)
class SessionPrices(StreamRecord):
    high: float | None
    low: float | None
    average: float | None
    open: float | None


@dataclass(frozen=True)
class Match(StreamRecord):
    price: float | None
    volume: float | None
    change: float | None
    change_percent: float | None
    total_volume: float | None
    total_value: float | None


@dataclass(frozen=True)
class HistoryMatch(StreamRecord):
    time: str | None  # HH:mm:ss
    price: float | None
    volume: float | None
    change: float | None


@dataclass(frozen=True)
class IndexQuote(StreamRecord):
    index_number: float | None
    index: float | None
    change: float | None
    change_percent: float | None
    volume: float | None
    value: float | None
    advances: float | None
    declines: float | None
    unchanged: float | None
    session: str | None
    ceiling_count: float | None
    floor_count: float | None


@dataclass(frozen=True)
class PutThroughAd(StreamRecord):
    price: float | None
    volume: float | None
    time: str | None
    status: float | None
    color: float | None
    order_id: str | None
    side: str | None  # "B" or "S"


@dataclass(frozen=True)
class PutThroughMatch(StreamRecord):
    price: float | None
    volume: float | None
    value: float | None
    time: str | None
    color: float | None
    accumulated_value: float | None


@dataclass(frozen=True)
class Snapshot(StreamRecord):
    """One listing of a snapshot; ``raw`` is that listing's object."""

    trading_date: str | None  # ISO
    bid_prices: Levels  # best first, like the other three
    bid_volumes: Levels
    ask_prices: Levels
    ask_volumes: Levels
    ceiling: float | None
    floor: float | None
    reference: float | None
    price: float | None  # of the last match
    volume: float | None  # of the last match
    change: float | None
    change_percent: float | None
    total_volume: float | None
    total_value: float | None
    foreign_buy: float | None
    foreign_sell: float | None
    room: float | None


@dataclass(frozen=True)
class PriceTick(StreamRecord):
    price: float | None
    volume: float | None
    change: float | None
    reference: float | None
    total_volume: float | None
    total_value: float | None
    time_sec: float | None  # epoch seconds
    action: str | None  # "BU", "SD" or whatever else TCBS sends
    unit_time_frame: float | None
    value: float | None
    buy_up_acc: float | None
    sell_down_acc: float | None
    bid_price: float | None
    bid_volume: float | None
    ask_price: float | None
    ask_volume: float | None
    prev_change: float | None


@dataclass(frozen=True)
class SupplyDemand(StreamRecord):
    time_sec: float | None  # epoch seconds
    buy_volume: float | None
    buy_volume_acc: float | None
    sell_volume: float | None
    sell_volume_acc: float | None
    ratio: float | None
    unit_time_frame: float | None
    meaning_clear: bool  # False for C002S900: supply and demand, or foreign trading?


# --- decoding ---------------------------------------------------------------------

class UnknownFrame(Exception):
    """A data frame with an id or code this client does not know."""


class MalformedFrame(Exception):
    """A frame that cannot be read as a data frame."""


def _num(value) -> float | None:
    """A finite number, sent as a number or as text; anything else is None."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _text(value) -> str | None:
    return None if value is None or value == "" else str(value)


def _levels(raw: dict, prefix: str) -> Levels:
    return tuple(_num(raw.get(f"{prefix}0{level}")) for level in (1, 2, 3))


def _numbers(**names: str):
    """A reader of numeric fields, given as ``record_field="jsonField"``."""
    return lambda raw: {field: _num(raw.get(name)) for field, name in names.items()}


_SUPPLY_DEMAND = _numbers(
    time_sec="timeSec", buy_volume="totalBUVol", buy_volume_acc="totalBUVolAcc",
    sell_volume="totalSDVol", sell_volume_acc="totalSDVolAcc", ratio="bsAccRatio",
    unit_time_frame="unitTimeFrame",
)
_TICK = _numbers(
    price="closePrice", volume="closeVol", change="change", reference="reference",
    total_volume="totalTrading", total_value="totalTradingValue", time_sec="timeSec",
    unit_time_frame="unitTimeFrame", value="tradingValue", buy_up_acc="buyUpAcc",
    sell_down_acc="sellDownAcc", bid_price="bidPrice", bid_volume="bidVol",
    ask_price="askPrice", ask_volume="askVol", prev_change="prevChange",
)
_MATCH = _numbers(
    price="matchPrice", volume="matchQtty", change="change", change_percent="changePercent",
    total_volume="totalVolume", total_value="totalValue",
)
_HISTORY_MATCH = _numbers(price="matchPrice", volume="matchQtty", change="change")
_INDEX = _numbers(
    index_number="indexNumber", index="index", change="change", change_percent="changePercent",
    volume="volume", value="value", advances="increase", declines="decrease",
    unchanged="notChange", ceiling_count="ceilIncrease", floor_count="floorDecrease",
)
_PT_AD = _numbers(price="price", volume="vol", status="status", color="color")
_PT_MATCH = _numbers(
    price="price", volume="vol", value="val", color="color", accumulated_value="accumulatedValue"
)
_BAND = _numbers(ceiling="ceilPrice", floor="floorPrice", reference="refPrice")
_SNAPSHOT_FOREIGN = _numbers(foreign_buy="buyForeignQtty", foreign_sell="sellForeignQtty", room="room")


def _snapshot(raw: dict) -> dict:
    return {
        "bid_prices": _levels(raw, "bidPrice"), "bid_volumes": _levels(raw, "bidQtty"),
        "ask_prices": _levels(raw, "offerPrice"), "ask_volumes": _levels(raw, "offerQtty"),
        **_BAND(raw), **_MATCH(raw), **_SNAPSHOT_FOREIGN(raw),
    }


def _day(value) -> str | None:
    """``dd/mm/yyyy`` as an ISO day; None when it cannot be read."""
    try:
        return datetime.strptime(value, "%d/%m/%Y").date().isoformat()
    except (TypeError, ValueError):
        return None

# id or code -> the record's class and how to read its own fields from the JSON.
_BOARD = {
    "1": (BidLevels, lambda r: {"prices": _levels(r, "bidPrice"), "volumes": _levels(r, "bidQtty")}),
    "2": (AskLevels, lambda r: {"prices": _levels(r, "offerPrice"), "volumes": _levels(r, "offerQtty")}),
    "3": (ForeignFlow, _numbers(buy_volume="buyForeignQtty", sell_volume="sellForeignQtty", room="room")),
    "4": (PriceBand, _BAND),
    "5": (SessionPrices, _numbers(high="high", low="low", average="avg", open="open")),
    "6": (Match, _MATCH),
    "8": (IndexQuote, lambda r: {**_INDEX(r), "session": _text(r.get("session"))}),
    "16": (PutThroughAd, lambda r: {
        **_PT_AD(r), "time": _text(r.get("time")),
        "order_id": _text(r.get("orderId")), "side": _text(r.get("side")),
    }),
    "17": (PutThroughMatch, lambda r: {**_PT_MATCH(r), "time": _text(r.get("time"))}),
    "22": (HistoryMatch, lambda r: {**_HISTORY_MATCH(r), "time": _text(r.get("time"))}),
    "38": (Snapshot, _snapshot),
}
_HISTORY = {
    "C001": (PriceTick, lambda r: {**_TICK(r), "action": _text(r.get("action"))}),
    "C002S60": (SupplyDemand, lambda r: {**_SUPPLY_DEMAND(r), "meaning_clear": True}),
    "C002S900": (SupplyDemand, lambda r: {**_SUPPLY_DEMAND(r), "meaning_clear": False}),
}


def _parts(frame: str | bytes) -> list[str]:
    """The three parts of a data frame; a ``|`` inside the JSON stays in the last."""
    if isinstance(frame, bytes):
        try:
            frame = frame.decode("utf-8")
        except UnicodeDecodeError:
            raise MalformedFrame("not UTF-8") from None
    parts = frame.split("|", 2)
    if len(parts) != 3:
        raise MalformedFrame("not three parts")
    return parts


def _json(text: str):
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        raise MalformedFrame("invalid JSON") from None


def decode_board(frame: str | bytes, received_at: datetime) -> list[StreamRecord]:
    """The records of a board frame ``s|<id>|<JSON>``."""
    prefix, channel, text = _parts(frame)
    if prefix != "s":
        raise MalformedFrame("not a data frame")
    if channel not in _BOARD:
        raise UnknownFrame("unknown id")
    kind, fields = _BOARD[channel]
    body = _json(text)
    items, common = [body], {}
    # Only the snapshot may hold several objects, one record each.
    if channel == "38":
        common = {"trading_date": None}
        if isinstance(body, list):
            items = body
        elif isinstance(body, dict) and isinstance(body.get("data"), list):
            items, common = body["data"], {"trading_date": _day(body.get("tradingDate"))}
    if not all(isinstance(item, dict) for item in items):
        raise MalformedFrame("JSON of an unexpected type")
    return [
        kind("board", channel, _text(raw.get("symbol")), received_at, raw, **fields(raw), **common)
        for raw in items
    ]


def decode_history(frame: str | bytes, received_at: datetime) -> list[StreamRecord]:
    """The record of a history frame ``CODE|SYMBOL|{JSON}``."""
    code, symbol, text = _parts(frame)
    if code not in _HISTORY:
        raise UnknownFrame("unknown code")
    raw = _json(text)
    if not symbol or not isinstance(raw, dict):
        raise MalformedFrame("no symbol, or JSON of an unexpected type")
    kind, fields = _HISTORY[code]
    return [kind("history", code, symbol, received_at, raw, **fields(raw))]


# --- connection -------------------------------------------------------------------

_PING_EVERY = 1.9  # seconds; TCBS asks for 2, and this leaves room for a late wake-up
_SIGN_IN_WAIT = 10.0  # seconds
_RETRY_WAITS = tuple(min(2 ** n, 30) for n in range(10))  # seconds, one per reconnect
_MAX_MESSAGE = 16 * 1024 * 1024  # a day's `tmh` replay is far over the library's 1 MiB
# The library logs every frame it sends at DEBUG, the sign-in and its token included.
# This logger is outside the logging tree, so no application setting can turn it on.
_WIRE_LOG = logging.Logger(f"{__name__}.wire")
_WIRE_LOG.disabled = True
_LOSSES = (OSError, WebSocketException)


class _LibraryConnection:
    """The library's connection, reading every message as bytes.

    Left to decode a text frame itself, the library closes the connection on bytes
    that are not UTF-8; the decoders here count such a frame and read on.
    """

    def __init__(self, connection):
        self._connection = connection

    def send(self, message: str) -> None:
        self._connection.send(message)

    def recv(self, timeout: float) -> bytes:
        return self._connection.recv(timeout, decode=False)

    def close(self) -> None:
        self._connection.close()


def _connect(url: str) -> _LibraryConnection:
    return _LibraryConnection(
        ws_client.connect(url, ping_interval=None, max_size=_MAX_MESSAGE, logger=_WIRE_LOG))


class _Lost(Exception):
    """The connection is gone. The message names the kind of failure, nothing more."""


def _lossy(call: Callable, *args):
    """A call on the connection; its failure becomes :class:`_Lost`.

    A handshake answered with HTTP 401 or 403 is a refused token instead.
    """
    status = None
    try:
        return call(*args)
    except InvalidStatus as exc:
        status, why = exc.response.status_code, type(exc).__name__
    except _LOSSES as exc:
        why = type(exc).__name__
    # Raised out here so the original, which may quote the sign-in, is not chained.
    if status in (401, 403):
        raise VendorNotConfiguredError(
            f"TCBS refused the connection (HTTP {status}); run `tradingagents login tcbs` again.")
    raise _Lost(why)


def _reply(text: str) -> dict:
    """The JSON object of a control frame, or ``{}``."""
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}


def _error_code(reply: dict) -> str:
    """TCBS's numeric error code. Its text is never used: it may repeat the token."""
    error = reply.get("error")
    nested = error.get("code") if isinstance(error, dict) else error
    for value in (reply.get("error_code"), nested):
        if re.fullmatch(r"\d{1,9}", str(value)):
            return f"error {value}"
    return "no error code"


def _unique(values, what: str) -> list:
    """``values`` without repeats, in the caller's order; at least one."""
    if isinstance(values, str):
        raise ValueError(f"{what} must be a list, not a string")
    unique = list(dict.fromkeys(values))
    if not unique:
        raise ValueError(f"no {what} given")
    return unique


def _stock_codes(symbols) -> list[str]:
    codes = []
    for symbol in _unique(symbols, "symbols"):
        code, kind = tcbs.vn_symbol(symbol)
        if kind != "stock":
            raise NoMarketDataError(symbol, code, "not a stock code")
        codes.append(code)
    return list(dict.fromkeys(codes))  # `fpt` and `FPT.VN` are one code


def _ids(values, what: str) -> list[str]:
    """Index or floor numbers, as the text that goes on the wire."""
    ids = [str(value) for value in _unique(values, what)]
    if not all(re.fullmatch(r"\d{1,4}", value) for value in ids):
        raise ValueError(f"{what} must be whole numbers")
    return list(dict.fromkeys(ids))


class _Stream:
    """One connection to one stream; use :class:`BoardStream` or :class:`HistoryStream`.

    The connection is opened, and signed in with ``tcbs.token()``, when
    :meth:`records` is first read. ``connect(url)`` returns an object with
    ``send(str)``, ``recv(timeout)`` (raising ``TimeoutError``) and ``close()``;
    ``now`` gives the timezone-aware time put on records.

    Requests made before the sign-in is accepted go out right after it. One that
    cannot be sent makes :meth:`records` treat the connection as lost.
    ``sleep`` does the waiting between reconnects; ``reconnects`` counts the
    sign-ins accepted after the first one.

    With ``silence_limit``, that many seconds without any frame is a lost
    connection. ``on_connection(True, at)`` is called on the reading thread when
    a sign-in is accepted, before anything is subscribed and before any record of
    that connection; ``on_connection(False, at)`` once when a signed-in
    connection ends, on the thread that ended it. What it raises is only logged.

    ``sent_token`` is the token the latest connection took to sign in, so that a
    caller can tell which one a refusal is about; a secret, never to be logged.
    """

    _NAME: str
    _URL: str
    _PING: str
    _decode: Callable[[str | bytes, datetime], list[StreamRecord]]
    _FAMILIES: dict[str, str]  # channel -> the part of a message that precedes it

    def __init__(
        self,
        *,
        url: str | None = None,
        connect: Callable | None = None,
        now: Callable[[], datetime] | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        silence_limit: float | None = None,
        on_connection: Callable[[bool, datetime], None] | None = None,
    ):
        self._url = self._URL if url is None else url
        if not self._url.startswith("wss://"):
            raise ValueError("a TCBS stream address must start with wss://")
        self._connect = connect or _connect
        self._now = now or (lambda: datetime.now(UTC))
        self._monotonic = monotonic
        self._sleep = sleep
        self._silence_limit = silence_limit
        self._on_connection = on_connection
        # Guards the socket, the tables of requests and every send; never held
        # while waiting in ``recv`` or ``sleep``.
        self._lock = threading.RLock()
        self._notify_lock = threading.RLock()  # keeps the two callbacks in order
        self._announced = False  # the caller was told of a sign-in, not yet of its end
        self._socket = None
        self._signed_in = False
        self._ready = False  # signed in and subscribed: requests go out at once
        self._closed = False
        self._heard = 0.0  # ``monotonic`` of the last frame
        self.last_frame_at: datetime | None = None
        self._ping_due = 0.0
        self._broken: str | None = None  # why a request could not be sent
        self._active: dict[tuple[str, str], None] = {}  # (channel, code), in order
        self._once: list[str] = []  # one-time requests not yet sent
        self._every: dict[str, None] = {}  # requests made again after each sign-in
        self.unknown_frames = 0
        self.malformed_frames = 0
        self.reconnects = 0
        self.sent_token: str | None = None
        self._has_signed_in = False
        self._retries = 0  # reconnects tried since the last data frame

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()

    @property
    def signed_in(self) -> bool:
        """Whether the present connection's sign-in was accepted."""
        return self._signed_in

    def close(self) -> None:
        """Close the connection for good; :meth:`records` then ends."""
        with self._lock:  # no sign-in is sent after this
            self._closed = True
        self._drop()

    def records(self) -> Iterator[StreamRecord]:
        """The records as they arrive, until :meth:`close`.

        A lost connection is reconnected without leaving the loop. Raises
        VendorNotConfiguredError when there is no token or TCBS refuses it, and
        VendorUnavailableError when the tenth reconnect fails too.
        """
        while not self._closed:
            lost = None
            try:
                if not self._signed_in:
                    self._open()
                yield from self._read()
            except _Lost as exc:
                lost = str(exc)
            if lost and not self._closed:
                self._on_lost(lost)
        self._drop()

    def _on_lost(self, why: str) -> None:
        """Close the lost connection and wait before the next one, or give up."""
        self._drop()
        if self._retries == len(_RETRY_WAITS):
            raise VendorUnavailableError(f"TCBS {self._NAME} stream: connection lost ({why})")
        wait = _RETRY_WAITS[self._retries]
        self._retries += 1
        logger.debug("TCBS %s stream: connection lost (%s), reconnecting in %s s", self._NAME, why, wait)
        self._sleep(wait)

    def _drop(self) -> None:
        with self._lock:
            socket, self._socket = self._socket, None
            self._reset()
        if socket is not None:
            with contextlib.suppress(*_LOSSES):  # it is being thrown away
                socket.close()
        with self._notify_lock:
            if self._announced:
                self._announced = False
                self._notify(False)

    def _reset(self) -> None:
        """Forget what belonged to the connection; the lock is held."""
        self._signed_in = False
        self._ready = False
        self._broken = None

    def _notify(self, connected: bool) -> None:
        if self._on_connection is None:
            return
        try:
            self._on_connection(connected, self._now())
        except Exception as exc:  # the caller's bug; its text may quote anything
            logger.warning("TCBS %s stream: on_connection failed (%s)", self._NAME, type(exc).__name__)

    def _open(self) -> None:
        """Connect and sign in."""
        self._drop()
        jwt = self.sent_token = tcbs.token()
        if not jwt:
            raise VendorNotConfiguredError(tcbs.LOGIN_HINT)
        socket = _lossy(self._connect, self._url)
        with self._lock:
            self._socket = socket
            if not self._closed:
                _lossy(socket.send, "d|a|||" + base64.b64encode(jwt.encode("utf-8")).decode("ascii"))
        if self._closed:  # closed while connecting
            self._drop()
            return
        deadline = self._monotonic() + _SIGN_IN_WAIT
        while not self._closed:
            left = deadline - self._monotonic()
            if left <= 0:
                raise _Lost("no answer to the sign-in")
            frame = self._recv(socket, left)
            if frame is not None and frame[:2] in ("d|", b"d|") and self._control(frame):
                self._accepted(socket)
                return

    def _accepted(self, socket) -> None:
        """The sign-in was accepted: tell the caller, then send the requests."""
        with self._notify_lock:
            with self._lock:  # a close() comes wholly before this or after it
                if self._closed:
                    return
                self._signed_in = True
            self.reconnects += self._has_signed_in
            self._has_signed_in = True
            self._announced = True
            self._notify(True)
        with self._lock:
            if self._socket is not socket:  # closed meanwhile
                return
            self._ready = True
            self._ping_due = self._monotonic() + _PING_EVERY
            for channels, codes in self._subscriptions():
                self._send_subscription(channels, codes)
            for message in self._every:
                self._send(message)
            self._send_once()

    def _subscriptions(self) -> list[tuple[list[str], list[str]]]:
        """The active subscriptions as ``(channels, codes)``, one per message:
        channels of one family with the same codes share it."""
        by_channel: dict[str, list[str]] = {}
        for channel, code in self._active:
            by_channel.setdefault(channel, []).append(code)
        messages: dict[tuple, list[str]] = {}
        for channel, codes in by_channel.items():
            messages.setdefault((self._FAMILIES[channel], tuple(codes)), []).append(channel)
        return [(channels, list(codes)) for (_, codes), channels in messages.items()]

    def _add(self, channels: list[str], codes: list[str]) -> None:
        with self._lock:
            self._active.update(dict.fromkeys((channel, code) for channel in channels for code in codes))
            if self._ready:
                self._send_subscription(channels, codes)

    def _remove(self, verb: str, channels: list[str], codes: list[str]) -> None:
        with self._lock:
            for channel in channels:
                for code in codes:
                    self._active.pop((channel, code), None)
            if self._ready:  # otherwise the server has nothing to forget
                self._send(f"{verb}|{'+'.join(channels)}|{','.join(codes)}")

    def _send_subscription(self, channels: list[str], codes: list[str]) -> None:
        self._send(f"{self._FAMILIES[channels[0]]}|{'+'.join(channels)}|{','.join(codes)}")

    def _send_once(self) -> None:
        while self._once and self._send(self._once[0]):
            del self._once[0]

    def _send(self, message: str) -> bool:
        """Send a request on the signed-in connection; False when it is broken."""
        if not self._broken:
            try:
                _lossy(self._socket.send, message)
            except _Lost as exc:
                self._broken = str(exc)  # :meth:`_read` reports it
        return not self._broken

    def _named(self, record: StreamRecord) -> StreamRecord:
        return record

    def _channels(self, channels) -> list[str]:
        wanted = _unique(channels, "channels")
        unknown = [channel for channel in wanted if channel not in self._FAMILIES]
        if unknown:
            raise ValueError(f"not a channel of the {self._NAME} stream: {unknown}")
        return wanted

    def _read(self) -> Iterator[StreamRecord]:
        socket = self._socket
        while not self._closed:
            if self._broken:
                raise _Lost(self._broken)
            if self._monotonic() >= self._ping_due:
                with self._lock:
                    _lossy(socket.send, self._PING)
                self._ping_due = self._monotonic() + _PING_EVERY
            frame = self._recv(socket, max(self._ping_due - self._monotonic(), 0.001))
            if frame is None:
                # Judged only when nothing is waiting: a caller busy elsewhere loses nothing.
                if self._silence_limit is not None and self._monotonic() - self._heard > self._silence_limit:
                    raise _Lost(f"silent for over {self._silence_limit} s")
                continue
            if frame[:2] in ("d|", b"d|"):
                self._control(frame)
                continue
            try:
                records = self._decode(frame, self.last_frame_at)
            except UnknownFrame:
                self.unknown_frames += 1
                continue
            except MalformedFrame:
                self.malformed_frames += 1
                continue
            if records:
                self._retries = 0
            for record in records:
                if self._closed:
                    return
                yield self._named(record)

    def _recv(self, socket, timeout: float) -> str | bytes | None:
        """The next frame, or None when there is none to handle."""
        try:
            frame = _lossy(self._wait, socket, timeout)
        except UnicodeDecodeError:  # a passed-in connection that decodes its own text
            self.malformed_frames += 1
            self._mark_heard()
            return None
        if frame is not None:
            self._mark_heard()
        return frame

    def _mark_heard(self) -> None:
        self._heard = self._monotonic()
        self.last_frame_at = self._now()

    @staticmethod
    def _wait(socket, timeout: float):
        try:
            return socket.recv(timeout)
        except TimeoutError:  # silence, though it is a subclass of OSError
            return None

    def _control(self, frame: str | bytes) -> bool:
        """Handle a ``d|`` frame; True when it accepts the sign-in."""
        if isinstance(frame, bytes):
            frame = frame.decode("utf-8", errors="replace")
        _, kind, body = (frame.split("|", 2) + [""])[:3]
        if kind == "33":
            seconds = body if re.fullmatch(r"\d{1,4}", body) else "a few"
            logger.warning("TCBS %s stream: the server disconnects after %s seconds without a keepalive",
                           self._NAME, seconds)
            return False
        reply = _reply(body)
        if kind == "0":
            if reply.get("success") is True:
                return True
            if reply.get("success") is False or reply.get("error") is not None:
                self._drop()
                raise VendorNotConfiguredError(
                    f"TCBS refused the sign-in on the {self._NAME} stream ({_error_code(reply)}); "
                    "run `tradingagents login tcbs` again.")
        elif reply.get("success") is False:
            logger.warning("TCBS %s stream: a request failed (%s)", self._NAME, _error_code(reply))
        return False


class BoardStream(_Stream):
    """The price board (:data:`BOARD_URL`)."""

    _NAME = "board"
    _URL = BOARD_URL
    _PING = "d|p|||"
    _decode = staticmethod(decode_board)
    _STOCK = ("bp", "bi", "tm", "mp", "op", "fe", "tmh")
    _PUT_THROUGH = ("ptm", "ptb", "pts")
    _FAMILIES = {**dict.fromkeys(_STOCK, "d|s|tk"), "rt": "d|s|si",
                 **dict.fromkeys(_PUT_THROUGH, "d|s|pt")}

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._tmh_codes: set[str] = set()  # every one asked for on this connection

    def subscribe(self, symbols, channels) -> None:
        """Follow stocks on any of ``bp bi tm mp op fe tmh``.

        A ``tmh`` record whose frame names no symbol gets the subscribed one only
        if this connection has had exactly one ``tmh`` symbol; otherwise None.
        """
        channels = self._stock_channels(channels)
        self._add(channels, _stock_codes(symbols))

    def unsubscribe(self, symbols, channels) -> None:
        """Stop following stocks on these channels."""
        channels = self._stock_channels(channels)
        self._remove("d|u|tk", channels, _stock_codes(symbols))

    def subscribe_indices(self, ids) -> None:
        """Follow indices by TCBS's numbers."""
        self._add(["rt"], _ids(ids, "indices"))

    def subscribe_put_through(self, floors) -> None:
        """Follow put-through advertisements and matches by floor number."""
        self._add(list(self._PUT_THROUGH), _ids(floors, "floors"))

    def request_snapshot(self, symbols, every_sign_in: bool = False) -> None:
        """Ask for a :class:`Snapshot` of each of ``symbols``.

        It is asked once, and a reconnect does not ask again; with
        ``every_sign_in`` it is asked after each later sign-in too.
        """
        message = f"d|r|tk||{','.join(_stock_codes(symbols))}"
        with self._lock:
            if every_sign_in:
                self._every[message] = None
                if self._ready:
                    self._send(message)
            else:
                self._once.append(message)
                if self._ready:
                    self._send_once()

    def _stock_channels(self, channels) -> list[str]:
        channels = self._channels(channels)
        if not set(channels) <= set(self._STOCK):
            raise ValueError(f"channels of stocks are {', '.join(self._STOCK)}")
        return channels

    def _reset(self) -> None:
        super()._reset()
        self._tmh_codes = set()

    def _send_subscription(self, channels: list[str], codes: list[str]) -> None:
        if "tmh" in channels:
            self._tmh_codes.update(codes)
        super()._send_subscription(channels, codes)

    def _named(self, record: StreamRecord) -> StreamRecord:
        if isinstance(record, HistoryMatch) and record.symbol is None:
            with self._lock:  # another thread may be subscribing
                if len(self._tmh_codes) == 1:
                    return replace(record, symbol=next(iter(self._tmh_codes)))
        return record


class HistoryStream(_Stream):
    """Price history and supply and demand (:data:`HISTORY_URL`)."""

    _NAME = "history"
    _URL = HISTORY_URL
    _PING = "d|po"
    _decode = staticmethod(decode_history)
    _FAMILIES = dict.fromkeys(("C001", "C002S60", "C002S900"), "d|st")

    def subscribe(self, symbols, channels=("C001", "C002S60")) -> None:
        """Follow stocks. ``C002S900``, whose meaning is unclear, only when named."""
        channels = self._channels(channels)
        self._add(channels, _stock_codes(symbols))

    def unsubscribe(self, symbols, channels) -> None:
        """Stop following stocks on these channels."""
        channels = self._channels(channels)
        self._remove("d|ut", channels, _stock_codes(symbols))
