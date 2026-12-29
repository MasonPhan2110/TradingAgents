"""TCBS's cash-market data beyond quotes and bars: supply and demand, the day's trades,
a basket's order book with foreign room, and put-through (block) deals.

Every function takes ``get``, a callable ``get(path, params) -> dict``; by default the
signed ``tcbs._get``. TCBS asks for fewer than 10 requests a second: pass a paced
client's ``call`` (``collect.Client(...).call``) when making many.

Supply and demand splits active buying and selling by investor group: ``sheep``
(individuals), ``wolf`` (mid-sized institutions), ``shark`` (large institutions) and
``all``. TCBS does not publish the thresholds between sheep, wolf and shark.

Live check of 2026-12-29, a Tuesday, read-only between 12:29 and 12:35 Hanoi time (the
lunch break), mainly on HDB, FPT and SHS:

- ``bup`` and ``sdp`` are fractions from 0 to 1 that add up to 1, in ``bsa-ext``, ``bsa``
  and ``bsa-month``; both are 0 where TCBS has nothing to divide, passed on as None.
- ``bsr`` is buying over selling volume (``bms`` / ``sms`` in ``bsa-ext``), null without
  selling.
- ``bsa-ext`` rows are single minutes, whatever ``tWindow`` is. ``bu`` and ``sd`` are that
  minute's volumes; their sums equal the tape's ``BU`` and ``SD`` volumes of the day.
  ``bms`` and ``sms`` are sums over the last ``timeWindow`` rows, not running totals of
  the day, so ``supply_demand_windows`` builds its windows from ``bu`` and ``sd``.
- ``timeWindow=60`` gives rows of single minutes too, with 60-row ``bms`` and ``sms``.
- ``s`` is in seconds, carries the session's date and shows the same clock time as ``t``.
- ``bu``, ``sd``, the trades' ``v``, the board's quantities, ``room`` and put-through
  ``vol`` are shares (``room`` by its size only). The board's ``totalVol`` equalled the
  sum of the day's minute bars.
- Prices, the board's total value and put-through ``val`` are VND, and ``price`` x
  ``vol`` equals ``val`` (all 765 deals of the three floors).
- The board's ``tradingDate`` (``dd/MM/yyyy``) was the session's date; before 09:00 it
  is not verified, the check ran at midday.
- ``room`` can be negative (GVR), and a row can lack both foreign quantities (GVR).
- ``tickers`` takes codes joined by commas; unknown ones are left out. 600 codes were
  answered in one request, 711 were refused (HTTP 414). A list answers its first only.
- The order book held three levels a side at the lunch break; after the close it is not
  verified, the check ran before it.
- ``a`` reads ``BU``, ``SD`` or nothing.
- TCBS serves trades and put-through deals newest first (the order of the other series
  is not relied on).
- The time format of put-through ``time``: ``HH:MM:SS`` of Hanoi for a match, with no
  date; ``YYYYMMDD-HH:MM:SS.fff``, apparently UTC, for an advert.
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
BOARD_TICKERS = 400  # listings in one board request; a longer address is refused (HTTP 414)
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
    buy, sell = _num(row.get("bup")), _num(row.get("sdp"))
    if buy == 0 and sell == 0:  # nothing traded either way: unknown, not zero
        buy = sell = None
    return {"buy_ratio": buy, "sell_ratio": sell, "buy_sell_ratio": _num(row.get("bsr"))}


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


def _sum(total: float | None, value: float | None) -> float | None:
    """``total`` + ``value``; unknown once either is."""
    return None if total is None or value is None else total + value


def _slot(row: dict, window: int) -> tuple[str | None, str | None]:
    """The start of the window holding a minute's row: ``at`` and ``time``."""
    stamp, clock = _stamp(row.get("s")), _clock(row.get("t"))

    def start(moment: datetime) -> datetime:
        return moment - timedelta(minutes=(moment.hour * 60 + moment.minute) % window, seconds=moment.second)

    at = None if stamp is None else start(datetime.fromisoformat(stamp)).isoformat(timespec="seconds")
    if clock is None:  # the stamp shows the same clock: the minute stays in its window
        return at, None if at is None else at[11:19]
    return at, start(datetime.strptime(clock, "%H:%M:%S")).strftime("%H:%M:%S")


def _windows(rows: list[dict], window: int) -> list[dict]:
    """Single minutes summed into windows, oldest first, with running totals per day."""
    volumes: dict[tuple, tuple] = {}
    for r in rows:
        key = _slot(r, window)
        buy, sell = volumes.get(key, (0.0, 0.0))
        volumes[key] = _sum(buy, _num(r.get("bu"))), _sum(sell, _num(r.get("sd")))
    out, totals = [], {}
    # By time, windows without one last; a date keeps another day's minutes apart.
    for at, time in sorted(volumes, key=lambda k: (k[1] is None, (k[0] or "")[:10], k[1] or "")):
        buy, sell = volumes[at, time]
        day = (at or "")[:10]
        buy_total, sell_total = totals.get(day, (0.0, 0.0))
        totals[day] = buy_total, sell_total = _sum(buy_total, buy), _sum(sell_total, sell)
        active = _sum(buy, sell)
        out.append({"time": time, "at": at, "buy_volume": buy, "sell_volume": sell,
                    "buy_total": buy_total, "sell_total": sell_total,
                    "buy_ratio": buy / active if active else None,
                    "sell_ratio": sell / active if active else None,
                    "buy_sell_ratio": buy / sell if active and sell else None})
    return out


def supply_demand_windows(ticker: str, window: int = 15, group: str = "all", *,
                          get=None) -> list[dict]:
    """Today's active buying and selling per ``window`` of 15 or 60 minutes, oldest first:
    ``time`` and ``at`` (the window's start), ``buy_volume``, ``sell_volume``,
    ``buy_total``, ``sell_total`` (from the day's first minute), ``buy_ratio``,
    ``sell_ratio``, ``buy_sell_ratio``. A window TCBS sent no minute of has no row.

    Seen live on 2026-12-29 (at the lunch break): TCBS answers one row a minute, so the
    windows, totals and ratios are computed here from ``bu`` and ``sd``, in shares;
    ``s`` is in seconds and agrees with ``t``."""
    if window not in WINDOWS:
        raise ValueError(f"Unknown window {window!r}; one of {', '.join(map(str, WINDOWS))}")
    _, rows = _supply_demand(ticker, "bsa-ext", group, {"timeWindow": window, "tWindow": 15}, get)
    return _windows(rows, window)


def supply_demand_day(ticker: str, group: str = "all", *, get=None) -> list[dict]:
    """Today's supply and demand ratios, oldest first: ``time``, ``buy_ratio``,
    ``sell_ratio``, ``buy_sell_ratio``.

    Seen live on 2026-12-29: one row a minute, the ratios those of the day so far, as
    fractions adding up to 1."""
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

    Seen live on 2026-12-29 at midday: ratios as fractions adding up to 1 (both 0, read
    as None, where there is nothing), a row per session day up to the day before."""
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

    Seen live on 2026-12-29: ``a`` is ``BU``, ``SD`` or empty, TCBS serves the newest
    first, volumes are shares and prices VND, and the total volume equalled the minute
    bars' and the board's.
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


def _board_row(r: dict) -> dict:
    return {"symbol": str(r["symbol"]).upper(), "price": _price(r.get("matchPrice")),
            "match_volume": _num(r.get("matchQtty")), "change": _num(r.get("change")),
            "change_percent": _num(r.get("changePercent")), "reference": _num(r.get("refPrice")),
            "ceiling": _num(r.get("ceilPrice")), "floor": _num(r.get("floorPrice")),
            "open": _price(r.get("open")), "high": _price(r.get("high")),
            "low": _price(r.get("low")), "average": _price(r.get("avg")),
            "volume": _num(r.get("totalVol")), "value": _num(r.get("totalVal")),
            "foreign_buy": _num(r.get("buyForeignQtty")),
            "foreign_sell": _num(r.get("sellForeignQtty")), "foreign_room": _num(r.get("room")),
            "bids": _levels(r, "bid"), "asks": _levels(r, "offer")}


def _codes(tickers) -> list[str]:
    """The listed shares' codes among ``tickers``, each once, in the order given."""
    codes = []
    for ticker in tickers:
        try:
            codes.append(_listed(ticker))
        except NoMarketDataError:
            logger.warning("TCBS board: %r is not a listed share, left out", ticker)
    return list(dict.fromkeys(codes))


def board(basket: str = "VN30", *, tickers=None, get=None) -> dict:
    """A basket's quotes in one request, or those of the listings in ``tickers`` (``basket``
    is then ignored and returned as None): ``basket``, ``trading_date`` (ISO) and ``rows``
    sorted by symbol. A row has ``symbol``, ``price`` (last match), ``match_volume``,
    ``change``, ``change_percent``, ``reference``, ``ceiling``, ``floor``, ``open``, ``high``,
    ``low``, ``average``, ``volume``, ``value``, ``foreign_buy``, ``foreign_sell``,
    ``foreign_room``, and three levels each of ``bids`` and ``asks``.

    Listings TCBS does not know have no row. More than ``BOARD_TICKERS`` are asked in
    several requests; ``trading_date`` is None when their dates differ.

    Seen live on 2026-12-29 at midday: volumes and ``foreign_room`` in shares (the room
    can be negative), ``value`` and prices in VND, ``trading_date`` the session's date.
    """
    if tickers is None:
        key = basket.strip().upper().replace("-", "").replace("_", "")
        if key not in tcbs.BASKETS:
            raise ValueError(f"Unknown basket {basket!r}; one of {', '.join(tcbs.BASKETS)}")
        asked, queries, name = basket, [{"index": tcbs.BASKETS[key]}], key
    else:
        tickers = list(tickers)
        if not tickers:
            raise ValueError("No listings asked of the board")
        asked, key, name = ", ".join(map(str, tickers)), "", None
        codes = _codes(tickers)
        if not codes:
            raise NoMarketDataError(asked, key, "no listed share among them")
        queries = [{"tickers": ",".join(codes[i:i + BOARD_TICKERS])}
                   for i in range(0, len(codes), BOARD_TICKERS)]
    bodies = [_fetch(get, tcbs.QUOTES_PATH, params) for params in queries]
    rows = [_board_row(r) for body in bodies for r in _rows(body) if r.get("symbol")]
    if tickers is not None:
        rows = [r for r in rows if r["symbol"] in codes]
    rows = sorted(_usable(rows, asked, key), key=lambda r: r["symbol"])
    dates = {_trading_date(body.get("tradingDate")) for body in bodies}
    return {"basket": name, "trading_date": dates.pop() if len(dates) == 1 else None, "rows": rows}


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

    ``time`` and ``status`` are passed on as TCBS sends them. It does not explain
    ``status``.

    Seen live on 2026-12-29: a match's ``time`` is ``HH:MM:SS`` of Hanoi and carries no
    date (an advert's is ``YYYYMMDD-HH:MM:SS.fff``, apparently UTC); ``volume`` is shares
    (bonds, for a bond), ``price``, ``value`` and ``accumulated_value`` (the symbol's
    running total) VND, ``price`` x ``volume`` equals ``value``, newest first.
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
