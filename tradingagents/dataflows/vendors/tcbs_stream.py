"""TCBS's two market-data websockets (developers.tcbs.com.vn).

* **board** (:data:`BOARD_URL`, docs section 5.2): best three bids and asks,
  matches, the day's match history, foreign trading, price band, indices and
  put-through.
* **history** (:data:`HISTORY_URL`, docs section 5.10): price per match or
  minute (``C001``) and supply and demand (``C002S60``, ``C002S900``).

Live check, 2026-12-29 10:05 Hanoi time: the stored token had expired and TCBS
refused it on both streams (error ``211110``), so none of these is verified
(evidence in ``docs/office/t414/live-check.md``):

1. Whether both streams can be open at once with one token: not verified.
2. What ``C002S900`` means (foreign trading or 15-minute supply and demand):
   not verified, so its meaning is unclear.
3. How many symbols one subscription accepts: not verified.
4. The price unit of either stream: not verified. Prices are not to be rescaled.
5. Whether ``tmh`` and ``C001`` send the earlier part of the session, on
   subscribing or after a reconnect: not verified.
6. Whether ``tmh`` frames name their symbol, and whether ``C001`` is one record
   per match or per minute: not verified.

Seen with the refused token: before answering the sign-in, the board stream
sends ``d|33|15`` and the history stream ``d|33|30``.

Data frames decode to :class:`StreamRecord` subclasses (:func:`decode_board`,
:func:`decode_history`). Prices are kept as TCBS sends them. A numeric field
that is missing or unusable is ``None``, and ``raw`` keeps the JSON as sent.

:class:`BoardStream` and :class:`HistoryStream` are each one connection to one
stream. They are synchronous and start no thread of their own (the
``websockets`` library has its own receiving thread). Keepalives go out while the
caller reads :meth:`~_Stream.records`, so a caller that stops reading for over
15 seconds is disconnected by the server.
"""

import base64
import contextlib
import json
import logging
import math
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime

from websockets.exceptions import WebSocketException
from websockets.sync import client as ws_client

from tradingagents.dataflows.errors import VendorNotConfiguredError, VendorUnavailableError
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
    """The one-time snapshot. TCBS documents none of its fields: read ``raw``."""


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

# id or code -> the record's class and how to read its own fields from the JSON.
_BOARD = {
    "1": (BidLevels, lambda r: {"prices": _levels(r, "bidPrice"), "volumes": _levels(r, "bidQtty")}),
    "2": (AskLevels, lambda r: {"prices": _levels(r, "offerPrice"), "volumes": _levels(r, "offerQtty")}),
    "3": (ForeignFlow, _numbers(buy_volume="buyForeignQtty", sell_volume="sellForeignQtty", room="room")),
    "4": (PriceBand, _numbers(ceiling="ceilPrice", floor="floorPrice", reference="refPrice")),
    "5": (SessionPrices, _numbers(high="high", low="low", average="avg", open="open")),
    "6": (Match, _MATCH),
    "8": (IndexQuote, lambda r: {**_INDEX(r), "session": _text(r.get("session"))}),
    "16": (PutThroughAd, lambda r: {
        **_PT_AD(r), "time": _text(r.get("time")),
        "order_id": _text(r.get("orderId")), "side": _text(r.get("side")),
    }),
    "17": (PutThroughMatch, lambda r: {**_PT_MATCH(r), "time": _text(r.get("time"))}),
    "22": (HistoryMatch, lambda r: {**_HISTORY_MATCH(r), "time": _text(r.get("time"))}),
    "38": (Snapshot, lambda r: {}),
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
    # Only the snapshot may hold several objects, one record each.
    items = body if channel == "38" and isinstance(body, list) else [body]
    if not all(isinstance(item, dict) for item in items):
        raise MalformedFrame("JSON of an unexpected type")
    return [
        kind("board", channel, _text(raw.get("symbol")), received_at, raw, **fields(raw))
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
    """A call on the connection; its failure becomes :class:`_Lost`."""
    try:
        return call(*args)
    except _LOSSES as exc:
        why = type(exc).__name__
    # Raised out here so the original, which may quote the sign-in, is not chained.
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


class _Stream:
    """One connection to one stream; use :class:`BoardStream` or :class:`HistoryStream`.

    The connection is opened, and signed in with ``tcbs.token()``, when
    :meth:`records` is first read. ``connect(url)`` returns an object with
    ``send(str)``, ``recv(timeout)`` (raising ``TimeoutError``) and ``close()``;
    ``now`` gives the timezone-aware time put on records.
    """

    _NAME: str
    _URL: str
    _PING: str
    _decode: Callable[[str | bytes, datetime], list[StreamRecord]]

    def __init__(
        self,
        *,
        url: str | None = None,
        connect: Callable | None = None,
        now: Callable[[], datetime] | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._url = self._URL if url is None else url
        if not self._url.startswith("wss://"):
            raise ValueError("a TCBS stream address must start with wss://")
        self._connect = connect or _connect
        self._now = now or (lambda: datetime.now(UTC))
        self._monotonic = monotonic
        self._sleep = sleep
        self._socket = None
        self._signed_in = False
        self._closed = False
        self._ping_due = 0.0
        self.unknown_frames = 0
        self.malformed_frames = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()

    def close(self) -> None:
        """Close the connection for good; :meth:`records` then ends."""
        self._closed = True
        self._drop()

    def records(self) -> Iterator[StreamRecord]:
        """The records as they arrive, until :meth:`close`.

        Raises VendorNotConfiguredError when there is no token or TCBS refuses
        it, and VendorUnavailableError when the connection is lost.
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
        self._drop()
        raise VendorUnavailableError(f"TCBS {self._NAME} stream: connection lost ({why})")

    def _drop(self) -> None:
        socket, self._socket = self._socket, None
        self._signed_in = False
        if socket is not None:
            with contextlib.suppress(*_LOSSES):  # it is being thrown away
                socket.close()

    def _open(self) -> None:
        """Connect and sign in."""
        self._drop()
        jwt = tcbs.token()
        if not jwt:
            raise VendorNotConfiguredError(tcbs.LOGIN_HINT)
        socket = self._socket = _lossy(self._connect, self._url)
        _lossy(socket.send, "d|a|||" + base64.b64encode(jwt.encode("utf-8")).decode("ascii"))
        deadline = self._monotonic() + _SIGN_IN_WAIT
        while not self._closed:
            left = deadline - self._monotonic()
            if left <= 0:
                raise _Lost("no answer to the sign-in")
            frame = self._recv(socket, left)
            if frame is not None and frame[:2] in ("d|", b"d|") and self._control(frame):
                self._signed_in = True
                self._ping_due = self._monotonic() + _PING_EVERY
                return

    def _read(self) -> Iterator[StreamRecord]:
        socket = self._socket
        while not self._closed:
            if self._monotonic() >= self._ping_due:
                _lossy(socket.send, self._PING)
                self._ping_due = self._monotonic() + _PING_EVERY
            frame = self._recv(socket, max(self._ping_due - self._monotonic(), 0.001))
            if frame is None:
                continue
            if frame[:2] in ("d|", b"d|"):
                self._control(frame)
                continue
            try:
                records = self._decode(frame, self._now())
            except UnknownFrame:
                self.unknown_frames += 1
                continue
            except MalformedFrame:
                self.malformed_frames += 1
                continue
            for record in records:
                if self._closed:
                    return
                yield record

    def _recv(self, socket, timeout: float) -> str | bytes | None:
        """The next frame, or None when there is none to handle."""
        try:
            return _lossy(self._wait, socket, timeout)
        except UnicodeDecodeError:  # a passed-in connection that decodes its own text
            self.malformed_frames += 1
            return None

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


class HistoryStream(_Stream):
    """Price history and supply and demand (:data:`HISTORY_URL`)."""

    _NAME = "history"
    _URL = HISTORY_URL
    _PING = "d|po"
    _decode = staticmethod(decode_history)
