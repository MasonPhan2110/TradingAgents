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
"""

import json
import math
from dataclasses import dataclass
from datetime import datetime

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
