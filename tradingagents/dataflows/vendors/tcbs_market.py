"""TCBS's cash-market data beyond quotes and bars: supply and demand, the day's trades,
a basket's order book with foreign room, and put-through (block) deals.

Every function takes ``get``, a callable ``get(path, params) -> dict``; by default the
signed ``tcbs._get``. TCBS asks for fewer than 10 requests a second: pass a paced
client's ``call`` (``collect.Client(...).call``) when making many.

Supply and demand splits active buying and selling by investor group: ``sheep``
(individuals), ``wolf`` (mid-sized institutions), ``shark`` (large institutions) and
``all``. TCBS does not publish the thresholds between sheep, wolf and shark.

Live check: nothing below is verified. One read-only run was tried on 2026-12-29 at
11:21 Hanoi time and TCBS refused the stored sign-in (HTTP 401) on every call, so no
answer was seen. vnstock's sign-in store could not be read by the interpreter used.
The values are passed on unconverted, on these assumptions:

- ``bup`` and ``sdp`` are fractions from 0 to 1 that add up to 1 (TCBS's documentation
  says percentage, its sample is 0.65): not verified, not signed in.
- ``bsr`` is buying over selling; what it divides: not verified, not signed in.
- ``timeWindow=60`` with ``tWindow=15`` gives 60-minute rows: not verified, not signed in.
- ``s`` is in milliseconds (seconds are read too) and shows the same clock time as ``t``:
  not verified, not signed in.
- ``bu``, ``sd``, the board's quantities, ``room`` and put-through ``vol`` are shares:
  not verified, not signed in.
- Prices, the board's total value and put-through ``val`` are VND, and ``price`` x
  ``vol`` equals ``val``: not verified, not signed in.
- ``a`` reads ``BU``/``Buy up`` or ``SD``/``Sell down``: not verified, not signed in.
- TCBS serves trades newest first (the order of the other series is not relied on):
  not verified, not signed in.
- The time format and zone of put-through ``time``: not verified, not signed in.
"""

import logging
import math
import re
from datetime import date, datetime, timedelta, timezone

from tradingagents.dataflows.errors import NoMarketDataError
from tradingagents.dataflows.vendors import tcbs

logger = logging.getLogger(__name__)

HANOI = timezone(timedelta(hours=7))

INTRADAY_PATH = "/nyx/v1/intraday"
GROUPS = ("sheep", "wolf", "shark", "all")
WINDOWS = (15, 60)
PAGE_SIZE = 100
PUT_THROUGH_PATH = "/tartarus/v1/putThroughSnaps"
# The put-through endpoint's ``floor`` numbers; not those of ``tcbs.BASKETS``.
FLOORS = {"HOSE": 1, "HNX": 2, "UPCOM": 3}
_DAY_MONTH = re.compile(r"(\d{1,2})/(\d{1,2})")
_SIDES = {"bu": "buy", "buy up": "buy", "sd": "sell", "sell down": "sell"}


# --- shared by every request ------------------------------------------------------

def _fetch(get, path: str, params: dict) -> dict:
    """One GET; ``tcbs._get`` is looked up here, at call time. Its errors pass through."""
    return (get or tcbs._get)(path, params)


def _rows(body, key: str = "data") -> list[dict]:
    """The objects in ``body[key]``; empty when the key is missing or not a list."""
    rows = body.get(key) if isinstance(body, dict) else None
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _num(value) -> float | None:
    """``tcbs._number``, with NaN, infinity and numbers too large for a float as None."""
    try:
        number = tcbs._number(value)
    except OverflowError:
        return None
    return number if number is not None and math.isfinite(number) else None


def _listed(ticker: str) -> str:
    """The share's code. NoMarketDataError, without a request, for anything else."""
    code, kind = tcbs.vn_symbol(ticker)
    # vn_symbol reads an HNX contract code (41I1GB000) as a share's.
    if kind != "stock" or tcbs.contract_from_hnx(code):
        raise NoMarketDataError(ticker, code, "not a listed share")
    return code


def _usable(rows: list[dict], ticker: str, code: str) -> list[dict]:
    if not rows:
        raise NoMarketDataError(ticker, code, "TCBS returned no rows")
    return rows


# --- supply and demand ------------------------------------------------------------

def _supply_demand(ticker: str, endpoint: str, group: str, params: dict,
                   get) -> tuple[str, list[dict]]:
    kind = group.lower()
    if kind not in GROUPS:
        raise ValueError(f"Unknown group {group!r}; one of {', '.join(GROUPS)}")
    code = _listed(ticker)
    body = _fetch(get, f"{INTRADAY_PATH}/{code}/{endpoint}", {**params, "type": kind})
    return code, _usable(_rows(body), ticker, code)


def _ratios(row: dict) -> dict:
    return {"buy_ratio": _num(row.get("bup")), "sell_ratio": _num(row.get("sdp")),
            "buy_sell_ratio": _num(row.get("bsr"))}


def _clock(value) -> str | None:
    """``09:15`` or ``09:15:00`` as ``HH:MM:SS``."""
    for pattern in ("%H:%M:%S", "%H:%M"):
        try:
            return datetime.strptime(str(value).strip(), pattern).strftime("%H:%M:%S")
        except ValueError:
            continue
    return None


def _stamp(value) -> str | None:
    """An epoch in seconds or milliseconds as ISO 8601 in Hanoi time."""
    seconds = _num(value)
    if seconds is None or seconds <= 0:
        return None
    if seconds >= 1e11:  # 13 digits: milliseconds
        seconds /= 1000
    try:
        return datetime.fromtimestamp(seconds, HANOI).isoformat(timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return None


def _oldest_first(rows: list[dict]) -> list[dict]:
    """By ``time``, rows without one last; TCBS's order is kept among equals."""
    return sorted(rows, key=lambda r: (r["time"] is None, r["time"] or ""))


def supply_demand_windows(ticker: str, window: int = 15, group: str = "all", *,
                          get=None) -> list[dict]:
    """Today's active buying and selling per ``window`` of 15 or 60 minutes, oldest first:
    ``time``, ``at``, ``buy_volume``, ``sell_volume``, ``buy_total``, ``sell_total``
    (cumulative), ``buy_ratio``, ``sell_ratio``, ``buy_sell_ratio``.

    Not verified (the live run of 2026-12-29 was refused, HTTP 401): 60-minute rows for
    ``window=60``, ``s`` in milliseconds and agreeing with ``t``, volumes in shares, the
    ratios as fractions adding up to 1, and what ``bsr`` divides."""
    if window not in WINDOWS:
        raise ValueError(f"Unknown window {window!r}; one of {', '.join(map(str, WINDOWS))}")
    _, rows = _supply_demand(ticker, "bsa-ext", group, {"timeWindow": window, "tWindow": 15}, get)
    return _oldest_first([
        {"time": _clock(r.get("t")), "at": _stamp(r.get("s")),
         "buy_volume": _num(r.get("bu")), "sell_volume": _num(r.get("sd")),
         "buy_total": _num(r.get("bms")), "sell_total": _num(r.get("sms")), **_ratios(r)}
        for r in rows])


def supply_demand_day(ticker: str, group: str = "all", *, get=None) -> list[dict]:
    """Today's supply and demand ratios, oldest first: ``time``, ``buy_ratio``,
    ``sell_ratio``, ``buy_sell_ratio``.

    Not verified (the live run of 2026-12-29 was refused, HTTP 401): the ratios as
    fractions adding up to 1, what ``bsr`` divides, and the order TCBS sends."""
    _, rows = _supply_demand(ticker, "bsa", group, {}, get)
    return _oldest_first([{"time": _clock(r.get("t")), **_ratios(r)} for r in rows])


def _month_date(value, today: date) -> date | None:
    """``DD/MM`` in the latest year, this one or the one before, not after ``today``."""
    match = _DAY_MONTH.fullmatch(str(value).strip())
    if not match:
        return None
    for year in (today.year, today.year - 1):
        try:
            day = date(year, int(match.group(2)), int(match.group(1)))
        except ValueError:
            continue
        if day <= today:
            return day
    return None


def supply_demand_month(ticker: str, group: str = "all", *, today: date | None = None,
                        get=None) -> list[dict]:
    """A month of daily supply and demand ratios, oldest first: ``date``, ``buy_ratio``,
    ``sell_ratio``, ``buy_sell_ratio``. TCBS sends ``DD/MM``; the year is inferred from
    ``today`` (by default today in Hanoi).

    Not verified (the live run of 2026-12-29 was refused, HTTP 401): the ratios as
    fractions adding up to 1, what ``bsr`` divides, and the order TCBS sends."""
    code, rows = _supply_demand(ticker, "bsa-month", group, {"timeWindow": "1M"}, get)
    today = today or datetime.now(HANOI).date()
    out = []
    for r in rows:
        day = _month_date(r.get("t"), today)
        if day is None:
            logger.warning("TCBS %s: dropped a supply and demand row dated %r", code, r.get("t"))
            continue
        out.append({"date": day.isoformat(), **_ratios(r)})
    return sorted(_usable(out, ticker, code), key=lambda r: r["date"])


# --- matched trades ---------------------------------------------------------------

def trades(ticker: str, *, get=None) -> list[dict]:
    """The matched trades, oldest first: ``time``, ``price``, ``volume``, ``side``
    ("buy", "sell" or None, as for an auction), ``buy_total``, ``sell_total``, ``highlight``.

    TCBS serves the current day only, and the rows are undated. During the session new
    trades shift the pages, so rows can repeat or be missed (they carry no id to tell
    them apart). A busy listing takes many requests: pass a paced client's ``call``
    as ``get``.

    Not verified (the live run of 2026-12-29 was refused, HTTP 401): the text of ``a``,
    TCBS serving the newest first, volumes in shares, prices in VND, and the total volume
    agreeing with the board's and with the cumulative supply and demand.
    """
    code = _listed(ticker)
    served, total, page = [], None, 0
    while True:
        body = _fetch(get, f"{INTRADAY_PATH}/{code}/his/paging", {"page": page, "size": PAGE_SIZE})
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, list) or not data:
            if total is not None and len(served) < total:
                logger.warning("TCBS %s: the trades ended at %d rows of %d",
                               code, len(served), total)
            break
        served.extend(data)  # counted as served, unreadable ones included
        stated = _num(body.get("total"))
        total = total if stated is None else int(stated)
        if (len(data) < PAGE_SIZE) if total is None else (len(served) >= total):
            break
        page += 1
    rows = [r for r in reversed(served) if isinstance(r, dict)]  # TCBS serves the newest first
    return [{"time": r.get("t") or None, "price": _num(r.get("p")), "volume": _num(r.get("v")),
             "side": _SIDES.get(str(r.get("a")).strip().lower()),
             "buy_total": _num(r.get("ba")), "sell_total": _num(r.get("sa")),
             "highlight": str(r.get("hl")).lower() in ("true", "1")}
            for r in _usable(rows, ticker, code)]


# --- the board --------------------------------------------------------------------

def _price(value) -> float | None:
    """A price; 0 (nothing there) and text such as "ATO" are None."""
    return _num(value) or None


def _levels(row: dict, side: str) -> list[dict]:
    """Three ``{"price", "volume"}`` levels of ``side`` ("bid" or "offer"), best first."""
    levels = []
    for n in (1, 2, 3):
        price, volume = _price(row.get(f"{side}Price0{n}")), _num(row.get(f"{side}Qtty0{n}"))
        if price is None and not volume:
            volume = None  # a missing level
        levels.append({"price": price, "volume": volume})
    return levels


def _trading_date(value) -> str | None:
    """``dd/MM/yyyy`` as an ISO date."""
    try:
        return datetime.strptime(str(value).strip(), "%d/%m/%Y").date().isoformat()
    except ValueError:
        return None


def board(basket: str = "VN30", *, get=None) -> dict:
    """A basket's quotes in one request: ``basket``, ``trading_date`` (ISO) and ``rows``
    sorted by symbol. A row has ``symbol``, ``price`` (last match), ``match_volume``,
    ``change``, ``change_percent``, ``reference``, ``ceiling``, ``floor``, ``open``, ``high``,
    ``low``, ``average``, ``volume``, ``value``, ``foreign_buy``, ``foreign_sell``,
    ``foreign_room``, and three levels each of ``bids`` and ``asks``.

    Not verified (the live run of 2026-12-29 was refused, HTTP 401): volumes and
    ``foreign_room`` in shares, ``value`` and prices in VND, and ``value`` being about
    ``average`` x ``volume``.
    """
    key = basket.strip().upper().replace("-", "").replace("_", "")
    if key not in tcbs.BASKETS:
        raise ValueError(f"Unknown basket {basket!r}; one of {', '.join(tcbs.BASKETS)}")
    body = _fetch(get, tcbs.QUOTES_PATH, {"index": tcbs.BASKETS[key]})
    rows = [
        {"symbol": str(r["symbol"]).upper(), "price": _price(r.get("matchPrice")),
         "match_volume": _num(r.get("matchQtty")), "change": _num(r.get("change")),
         "change_percent": _num(r.get("changePercent")), "reference": _num(r.get("refPrice")),
         "ceiling": _num(r.get("ceilPrice")), "floor": _num(r.get("floorPrice")),
         "open": _price(r.get("open")), "high": _price(r.get("high")),
         "low": _price(r.get("low")), "average": _price(r.get("avg")),
         "volume": _num(r.get("totalVol")), "value": _num(r.get("totalVal")),
         "foreign_buy": _num(r.get("buyForeignQtty")),
         "foreign_sell": _num(r.get("sellForeignQtty")), "foreign_room": _num(r.get("room")),
         "bids": _levels(r, "bid"), "asks": _levels(r, "offer")}
        for r in _rows(body) if r.get("symbol")]
    rows = sorted(_usable(rows, basket, key), key=lambda r: r["symbol"])
    return {"basket": key, "trading_date": _trading_date(body.get("tradingDate")), "rows": rows}


# --- put-through deals ------------------------------------------------------------

def _deal(row: dict) -> dict:
    return {"symbol": str(row["symbol"]).upper(), "price": _num(row.get("price")),
            "volume": _num(row.get("vol"))}


def _advert(row: dict) -> dict:
    return {**_deal(row), "time": row.get("time"), "status": row.get("status")}


def _match(row: dict) -> dict:
    return {**_deal(row), "value": _num(row.get("val")), "time": row.get("time"),
            "accumulated_value": _num(row.get("accumulatedValue"))}


def put_through(floor: str = "HOSE", *, get=None) -> dict:
    """The put-through deals of HOSE, HNX or UPCOM: ``floor``, ``buy_adverts`` and
    ``sell_adverts`` (``symbol``, ``price``, ``volume``, ``time``, ``status``) and
    ``matches`` (``symbol``, ``price``, ``volume``, ``value``, ``time``,
    ``accumulated_value``), in TCBS's order.

    ``time`` and ``status`` are passed on as TCBS sends them: its documentation shows two
    time formats and explains neither them nor ``status``.

    Not verified (the live run of 2026-12-29 was refused, HTTP 401): the format and zone
    of ``time``, ``volume`` in shares, ``price``, ``value`` and ``accumulated_value`` in
    VND, and ``price`` x ``volume`` equalling ``value``.
    """
    key = floor.strip().upper()
    if key not in FLOORS:
        raise ValueError(f"Unknown floor {floor!r}; one of {', '.join(FLOORS)}")
    body = _fetch(get, PUT_THROUGH_PATH, {"floor": FLOORS[key]})
    lists = (("buy_adverts", "buyAdv", _advert), ("sell_adverts", "sellAdv", _advert),
             ("matches", "match", _match))
    if not (isinstance(body, dict) and any(isinstance(body.get(k), list) for _, k, _ in lists)):
        raise NoMarketDataError(floor, key, "TCBS returned no put-through lists")
    return {"floor": key, **{name: [read(r) for r in _rows(body, k) if r.get("symbol")]
                             for name, k, read in lists}}
