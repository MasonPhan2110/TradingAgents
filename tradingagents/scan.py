"""The scan: what has moved in the session, and what it means for the plan.

``tradingagents scan`` reads the live quotes (one TCBS request for the basket, one for each
listing outside it) and the index, sets them against the plan's levels and the holdings' levels
from the latest review, and raises alerts. It calls no model and never changes the plan:

- a holding at or under its stop, near it, at its take-profit, near its floor or ceiling, or
  moving sharply on the day;
- a pick due to be bought inside its entry zone, or under its stop;
- an index level of a tranche or of the cut being crossed: a plan's level counts at the close, so
  in the session it is only a warning;
- the market falling broadly, with the signals that a new ranking may be due.

``review=True`` adds the news and the holdings review (quick model calls) on what the scan found.
Alerts are kept in the day's journal under ``scans``, so a later scan marks only what is new,
each scan's prices of the listings held or planned are kept under ``scans.points`` for the UI's charts,
and each scan with a TCBS account also captures the day's executions.
Prices come from the stored websocket state during today's open session when that state is fresh;
TCBS REST is the fallback.  This routine calls no model and never changes the plan.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from tradingagents import daily, rank, tracing

logger = logging.getLogger(__name__)

NEAR_STOP = 0.01             # within this of a stop or an index level is worth a look
NEAR_INDEX = 0.005
MOVE_WATCH, MOVE_ACT = 0.03, 0.05    # a day's move in a listing
NEAR_BAND = 0.01             # within this of the floor or the ceiling
INDEX_WATCH, INDEX_ACT = -0.015, -0.03
STOPS_FOR_REPLAN = 3
BROAD_UP_SHARE = 0.10        # at most this share of the basket up, on a falling index, is a broad fall
LATE = (14, 15)              # from here a stop is decided today: the closing auction is near
# Initial estimates, not calibrated against historical data.
BID_DRY_PRICE = 1.02
BID_DRY_RATIO = 0.20
BID_DRY_ASK_VALUE = 1_000_000_000
FOREIGN_SELL_RATIO = 0.15
FOREIGN_SELL_VALUE = 10_000_000_000
SELL_PRESSURE_PRICE = 1.03
SELL_PRESSURE_RATIO = 0.65
SELL_PRESSURE_VALUE = 2_000_000_000

LEVEL_VI = {"action": "CẦN XỬ LÝ", "watch": "theo dõi", "info": "thông tin"}
_ORDER = {"action": 0, "watch": 1, "info": 2}
SLOW_ONLY = {"no_quote", "sell_pressure", "bid_dry", "foreign_sell"}


@dataclass
class Alert:
    level: str                   # "action", "watch" or "info"
    symbol: str                  # a listing, an index, or "THỊ TRƯỜNG"
    kind: str
    message: str
    new: bool = True

    @property
    def key(self) -> str:
        return f"{self.symbol}:{self.kind}:{self.level}"


@dataclass
class Basis:
    watch: rank.Watch | None
    held: dict[str, dict]
    cash: float | None
    levels: dict[str, dict]
    symbols: list[str]
    index_prev: dict[str, float | None]
    read_at: dict[str, str]


@dataclass
class Scan:
    basket: str
    day: str
    at: str
    indices: dict[str, dict]
    width: dict
    rows: list[dict]
    alerts: list[Alert]
    replan: list[str]
    executions_added: int | None = None
    review: daily.HoldingsReview | None = None
    review_holdings: list[dict] = field(default_factory=list)
    news: list = field(default_factory=list)
    quotes: dict[str, dict] = field(default_factory=dict)   # the live quotes of the listings held or planned
    missing: str | None = None
    basis: Basis | None = field(default=None, repr=False, compare=False)


# --- reading the market ---------------------------------------------------------------------------

def _quote(row: dict) -> dict:
    from tradingagents.dataflows.vendors import tcbs

    n = tcbs._number
    return {"price": n(row.get("matchPrice")) or n(row.get("refPrice")), "ref": n(row.get("refPrice")),
            "ceil": n(row.get("ceilPrice")), "floor": n(row.get("floorPrice")), "high": n(row.get("high")),
            "low": n(row.get("low")), "volume": n(row.get("totalVol")), "foreign_buy": n(row.get("buyForeignQtty")),
            "foreign_sell": n(row.get("sellForeignQtty")), "bids": _rest_side(row, "bid"),
            "asks": _rest_side(row, "offer"), "source": "rest"}


def _rest_side(row: dict, prefix: str) -> list[dict] | None:
    from tradingagents.dataflows.vendors import tcbs

    values = []
    received = False
    malformed = False
    for level in range(1, 4):
        price, volume = row.get(f"{prefix}Price0{level}"), row.get(f"{prefix}Qtty0{level}")
        price, volume = (tcbs._number(price), tcbs._number(volume))
        if price is not None or volume is not None:
            received = True
        malformed |= price is not None and volume is None
        values.append(None if price is None or volume is None else {"price": price, "volume": volume})
    return values if received and not malformed else None


def _stream_side(row: dict, side: str) -> list[dict] | None:
    from tradingagents.dataflows.vendors import tcbs

    values = []
    received = False
    malformed = False
    for level in range(1, 4):
        price, volume = row.get(f"{side}{level}_price"), row.get(f"{side}{level}_volume")
        price, volume = tcbs._number(price), tcbs._number(volume)
        if price is not None or volume is not None:
            received = True
        malformed |= price is not None and volume is None
        values.append(None if price is None or volume is None else {"price": price, "volume": volume})
    return values if received and not malformed else None


def _stream_quote(row: dict) -> dict:
    from tradingagents.dataflows.vendors import tcbs

    price = tcbs._number(row.get("price")) or tcbs._number(row.get("reference"))
    return {"price": price, "ref": tcbs._number(row.get("reference")),
            "ceil": tcbs._number(row.get("ceiling")), "floor": tcbs._number(row.get("floor")),
            "high": None, "low": None, "volume": tcbs._number(row.get("volume_total")),
            "foreign_buy": tcbs._number(row.get("foreign_buy")),
            "foreign_sell": tcbs._number(row.get("foreign_sell")), "bids": _stream_side(row, "bid"),
            "asks": _stream_side(row, "ask"), "source": "websocket"}


def stream_quote(row: dict, day: str, now: datetime) -> dict | None:
    """Return a usable websocket quote, applying the same rules as the slow scan."""
    from tradingagents.dataflows.vendors import tcbs

    parsed = {key: tcbs._number(row.get(key)) for key in ("price", "reference", "ceiling", "floor")}
    price_is_damaged = row.get("price") is not None and parsed["price"] is None
    if not rank.session_open(day, now) or row.get("day") != day or row.get("age") is None or row["age"] > 60:
        return None
    if price_is_damaged or any(parsed[key] is None for key in ("reference", "ceiling", "floor")):
        return None
    return _stream_quote(row)


def stream_index(row: dict, prev: float | None, day: str, now: datetime) -> dict | None:
    """Return a usable websocket index value with fractional change from the prior close."""
    from tradingagents.dataflows.vendors import tcbs

    value = tcbs._number(row.get("value"))
    if not rank.session_open(day, now) or row.get("day") != day or row.get("age") is None or row["age"] > 60 or not value or value <= 0:
        return None
    prior = tcbs._number(prev)
    if prior is None:
        point_change = tcbs._number(row.get("change"))
        prior = value - point_change if point_change is not None else None
    return {"last": value, "prev": prior, "change": value / prior - 1 if prior else None,
            "date": row.get("day"), "source": "websocket"}


def _quote_one(code: str) -> dict | None:
    from tradingagents.dataflows.vendors import tcbs

    row, _date = tcbs.fetch_quote(code)
    return {**_quote(row), "in_basket": False} if row else None


@tracing.tool("quotes")
def quotes(basket: str, symbols: list[str]) -> dict[str, dict]:
    """Live quotes of the basket, in one request, and of the other ``symbols``; in VND."""
    from tradingagents.dataflows.vendors import tcbs

    body = tcbs._get(tcbs.QUOTES_PATH, {"index": tcbs.BASKETS[basket.upper()]})
    out = {str(r["symbol"]).upper(): {**_quote(r), "in_basket": True}
           for r in (body.get("data") or []) if isinstance(r, dict) and r.get("symbol")}
    for code in symbols:
        if code not in out:
            try:
                if quote := _quote_one(code):
                    out[code] = quote
            except Exception as exc:  # noqa: BLE001 — that listing is shown as unread
                logger.warning("No quote for %s: %s", code, exc)
    return out


def _known_basket(config: dict, basket: str, day: str) -> list[str]:
    body = daily.read_day(config, basket, day).get("scans") or {}
    if isinstance(body.get("basket"), list):
        return [str(code).upper() for code in body["basket"]]
    ranked = [r for _path, r in rank.load_rankings(config, basket) if r.get("as_of", "") <= day]
    return [str(code).upper() for code in (ranked[-1].get("basket", []) if ranked else [])]


def _websocket_state(config: dict, basket: str, symbols: list[str], day: str, now: datetime):
    fresh, missing, minutes, _read_at = _websocket_state_data(config, basket, symbols, day, now)
    return fresh, missing, minutes


def _websocket_state_data(config: dict, basket: str, symbols: list[str], day: str, now: datetime):
    from tradingagents import collect, market_stream

    try:
        stored, _minutes = market_stream.scan_state(collect.db_path(config), day, now=now, symbols=symbols,
                                                   since="09:15")
    except Exception as exc:  # noqa: BLE001 — REST is the existing fallback
        logger.warning("The stored market stream could not be read: %s", exc)
        return {}, symbols, {}, {}
    fresh = {}
    known = set(_known_basket(config, basket, day))
    read_at = {}
    for code, row in stored.items():
        if quote := stream_quote(row, day, now):
            fresh[code] = {**quote, "in_basket": code in known}
            if row.get("board_at"):
                read_at[code] = row["board_at"]
    return fresh, [code for code in symbols if code not in fresh], _minutes, read_at


def _websocket_quotes(config: dict, basket: str, symbols: list[str], day: str, now: datetime) -> tuple[dict, list[str]]:
    fresh, missing, _minutes = _websocket_state(config, basket, symbols, day, now)
    return fresh, missing


def index_levels(day: str, bars: Callable | None = None) -> dict[str, dict]:
    """Each index's latest price and the close of the bar before it."""
    import pandas as pd

    bars = bars or rank._index_bars
    out = {}
    for code in rank.INDICES:
        try:
            b = bars(code, day)
        except Exception as exc:  # noqa: BLE001 — the scan goes on with the listings
            logger.warning("Index %s unavailable: %s", code, exc)
            continue
        if b is None or b.empty:
            continue
        # the bar before the last one: a last bar older than ``day`` (before the open, a holiday) still has a change
        last, prev = float(b["Close"].iloc[-1]), float(b["Close"].iloc[-2]) if len(b) > 1 else None
        out[code] = {"last": last, "prev": prev, "change": last / prev - 1 if prev else None,
                     "date": pd.Timestamp(b["Date"].iloc[-1]).date().isoformat()}
    return out


def basket_width(table: dict[str, dict]) -> dict:
    """How the basket trades now: the share up and down on the reference, and its foreign flow."""
    rows = [q for q in table.values() if q.get("in_basket", True) and q.get("price") and q.get("ref")]
    if not rows:
        return {}
    volume = sum(r["volume"] or 0 for r in rows)
    net = sum((r["foreign_buy"] or 0) - (r["foreign_sell"] or 0) for r in rows)
    return {"listings": len(rows), "up": sum(r["price"] > r["ref"] for r in rows) / len(rows),
            "down": sum(r["price"] < r["ref"] for r in rows) / len(rows),
            "foreign_net": net / volume if volume else None}


def latest_levels(config: dict, basket: str, day: str) -> dict[str, dict]:
    """Each holding's stop and take-profit from the latest review in the journal."""
    return daily.latest_review(daily.journal(config, basket), day)[1]


# --- what it means --------------------------------------------------------------------------------

def _near(levels: list[float], price: float) -> list[float]:
    return [v for v in levels if price / 2 <= v <= price * 2]


def stop_of(review: dict | None, pick: dict | None, price: float | None) -> float | None:
    """The stop in force: the review's, else the plan's first level near the price."""
    if review and review.get("stop"):
        return review["stop"]
    levels = rank.vnd_levels(pick.get("stop")) if pick else []
    if price:
        levels = _near(levels, price)
    return levels[0] if levels else None


def _met(w: rank.Watch | None) -> set[int]:
    return {int(t.label) for t in w.triggers if t.hit and t.label != "cut"} if w else set()


def todo(pick: dict | None, review: dict | None, *, held: bool, share: float | None, target: float | None,
         met: set[int], planned: bool, cash: float | None = None, price: float | None = None) -> str | None:
    """What is due for a listing: "sell", "trim", "buy", "wait" or nothing, by the rules of
    ``rank.rebalance``. ``share`` and ``target`` are percent of the capital; ``cash=None`` leaves money out.
    A holding outside the plan is due even under the threshold, where ``rebalance`` leaves it alone."""
    if held and ((review or {}).get("action") == "sell" or (planned and pick is None)):
        return "sell"
    if pick is None or not planned:
        return None
    buying = rank.action(pick) in ("buy", "add")
    k = rank.buy_on(pick)
    if k and k not in met:
        return "wait" if buying else None
    if share is None or target is None:
        return None
    if held and share - target >= rank.MIN_ORDER_PCT:
        return "trim"
    if buying and target - share >= rank.MIN_ORDER_PCT:
        return "wait" if cash is not None and price and cash < price else "buy"
    return None


def evaluate(w: rank.Watch | None, held: dict[str, dict], table: dict[str, dict], indices: dict[str, dict],
             width: dict, levels: dict[str, dict], now: datetime, capital: float | None = None) -> tuple[list[dict], list[Alert], list[str]]:
    """``(rows, alerts, replan)`` from the live numbers; no model, no request."""
    alerts: list[Alert] = []
    rows: list[dict] = []
    picks = {p["symbol"]: p for p in (w.picks if w else [])}
    late = (now.hour, now.minute) >= LATE
    met = _met(w)
    under = []

    for symbol in list(held) + [s for s in picks if s not in held]:
        q, pick, h = table.get(symbol), picks.get(symbol), held.get(symbol)
        if not q or not q.get("price"):
            rows.append({"symbol": symbol, "role": "giữ" if h else "kế hoạch", "price": None})
            alerts.append(Alert("watch", symbol, "no_quote", "không đọc được giá"))
            continue
        price, ref = q["price"], q.get("ref")
        change = price / ref - 1 if ref else None
        review = levels.get(symbol) or {}
        stops = _near(rank.vnd_levels(pick.get("stop")), price) if pick else []
        stop = stop_of(review, pick, price)
        target = review.get("take_profit")
        buying = bool(pick) and rank.action(pick) in ("buy", "add")
        zone = _near(rank.vnd_levels(pick.get("entry_zone")), price)[:2] if buying else []
        k = rank.buy_on(pick) if pick else None
        rows.append({"symbol": symbol, "role": "giữ" if h else (f"chờ đợt {k}" if k and k not in met else "mua"),
                     "price": price, "change": change, "low": q.get("low"), "high": q.get("high"), "stop": stop,
                     "take_profit": target, "zone": zone, "profit": (price / h["cost"] - 1) if h and h.get("cost") else None})
        if h:
            share = h["shares"] * price / capital * 100 if capital else None
            due = todo(pick, review, held=True, share=share, target=w.holdings.get(symbol, 0) if w else None,
                       met=met, planned=w is not None)
            if due in ("sell", "trim"):
                alerts.append(Alert("watch", symbol, "to_sell", "theo kế hoạch cần bán"
                                    + (f" (đang {share:.1f}% vốn, mục tiêu {w.holdings.get(symbol, 0):.1f}%)." if share is not None and w else ".")))
            if stop and price <= stop:
                under.append(symbol)
                alerts.append(Alert("action" if late else "watch", symbol, "stop",
                                    f"giá {price:,.0f} đang dưới mức cắt lỗ {stop:,.0f}. Mức này tính theo giá đóng cửa"
                                    + (": quyết định trước phiên ATC." if late else ", chưa phải tín hiệu bán.")))
            elif stop and price <= stop * (1 + NEAR_STOP):
                alerts.append(Alert("watch", symbol, "near_stop", f"giá {price:,.0f} sát mức cắt lỗ {stop:,.0f}."))
            if target and price >= target:
                alerts.append(Alert("action", symbol, "take_profit", f"giá {price:,.0f} đã tới mức chốt lời {target:,.0f}."))
        if h or (k == 0 or k in met):
            if q.get("floor") and price <= q["floor"] * (1 + NEAR_BAND):
                alerts.append(Alert("action", symbol, "floor", f"giá {price:,.0f} sát giá sàn {q['floor']:,.0f}: có thể không bán được."))
            elif q.get("ceil") and price >= q["ceil"] * (1 - NEAR_BAND):
                alerts.append(Alert("action", symbol, "ceiling", f"giá {price:,.0f} sát giá trần {q['ceil']:,.0f}."))
            elif change is not None and abs(change) >= MOVE_ACT:
                alerts.append(Alert("action", symbol, "move", f"biến động mạnh {change:+.1%} trong ngày, cần tìm nguyên nhân."))
            elif change is not None and abs(change) >= MOVE_WATCH:
                alerts.append(Alert("watch", symbol, "move", f"biến động {change:+.1%} trong ngày."))
        if buying and (k == 0 or k in met):
            short = (h["shares"] * price / capital * 100 if h and capital else 0) < (w.holdings.get(symbol, 0) - 0.5)
            if short and stops and price <= stops[0]:
                alerts.append(Alert("watch", symbol, "buy_under_stop", f"giá {price:,.0f} dưới mức cắt lỗ {stops[0]:,.0f} của kế hoạch: đừng mua theo."))
            elif short and len(zone) == 2 and min(zone) <= price <= max(zone):
                alerts.append(Alert("info", symbol, "in_zone", f"giá {price:,.0f} trong vùng mua {min(zone):,.0f}-{max(zone):,.0f}."))

    replan = []
    for t in (w.triggers if w else []):
        q = indices.get(t.rule.index) if t.rule else None
        if t.hit or not q:
            continue
        name = "ngưỡng giảm tỷ trọng" if t.label == "cut" else f"điều kiện đợt {t.label}"
        crossed = q["last"] >= t.rule.level if t.rule.direction == "above" else q["last"] <= t.rule.level
        if crossed:
            alerts.append(Alert("action" if t.label == "cut" else "watch", t.rule.index, f"cross_{t.label}",
                                f"{q['last']:,.2f} đang vượt {name} ({t.rule.describe()}). Chỉ tính khi đóng cửa."))
            if t.label == "cut":
                replan.append(f"{t.rule.index} đang vượt ngưỡng giảm tỷ trọng")
        elif abs(q["last"] / t.rule.level - 1) <= NEAR_INDEX:
            alerts.append(Alert("info", t.rule.index, f"near_{t.label}", f"{q['last']:,.2f} sát {name} ({t.rule.describe()})."))

    change = (indices.get("VNINDEX") or {}).get("change")
    if change is not None and change <= INDEX_ACT:
        alerts.append(Alert("action", "VNINDEX", "fall", f"giảm {change:+.1%} trong ngày."))
        replan.append(f"VN-Index giảm {change:+.1%} trong ngày")
    elif change is not None and change <= INDEX_WATCH:
        alerts.append(Alert("watch", "VNINDEX", "fall", f"giảm {change:+.1%} trong ngày."))
    if len(under) >= STOPS_FOR_REPLAN:
        replan.append(f"{len(under)} mã đang giữ dưới mức cắt lỗ ({', '.join(under)})")
    if width.get("up") is not None and width["up"] <= BROAD_UP_SHARE and change is not None and change <= INDEX_WATCH:
        replan.append(f"Giảm trên diện rộng: chỉ {width['up']:.0%} số mã trong rổ tăng")
    alerts.sort(key=lambda a: _ORDER[a.level])
    return rows, alerts, replan


def _trading_minutes(day: str) -> list[str]:
    return ([f"{day} 09:{minute:02d}" for minute in range(15, 60)] +
            [f"{day} 10:{minute:02d}" for minute in range(60)] +
            [f"{day} 11:{minute:02d}" for minute in range(30)] +
            [f"{day} 13:{minute:02d}" for minute in range(60)] +
            [f"{day} 14:{minute:02d}" for minute in range(30)])


def _sell_window_state(now: datetime, rows: list[dict]) -> tuple[list[dict] | None, bool]:
    """Return the window and whether its absence should be reported as missing data."""
    day = now.date().isoformat()
    schedule = _trading_minutes(day)
    current = f"{day} {now:%H:%M}"
    finished = [stamp for stamp in schedule if stamp < current]
    if not finished:
        return None, False
    known = {f"{row.get('day', day)} {row.get('time', '')}": row for row in rows
             if row.get("day", day) == day and row.get("time")}
    complete = [stamp for stamp in finished if (known.get(stamp) or {}).get("buy_volume") is not None
                and (known.get(stamp) or {}).get("sell_volume") is not None]
    if not complete:
        return None, len(finished) >= 30
    end = complete[-1]
    if finished.index(finished[-1]) - finished.index(end) > 3:
        return None, True
    end_index = schedule.index(end)
    if end_index < 29:
        return None, False
    window_stamps = schedule[end_index - 29:end_index + 1]
    values = [known.get(stamp) for stamp in window_stamps]
    if any(row is None or row.get("buy_volume") is None or row.get("sell_volume") is None for row in values):
        return None, True
    if any(not isinstance(row[side], (int, float)) or isinstance(row[side], bool)
           for row in values for side in ("buy_volume", "sell_volume")):
        return None, True
    return values, True


def sell_window(now: datetime, rows: list[dict]) -> tuple[float, float] | None:
    """Return active buying and selling in the latest complete 30 trading-minute window."""
    values, _report_missing = _sell_window_state(now, rows)
    if values is None:
        return None
    return (sum(row["buy_volume"] for row in values), sum(row["sell_volume"] for row in values))


def _missing_part(label: str, symbols: list[str]) -> str:
    shown = symbols[:3]
    text = ", ".join(shown)
    if len(symbols) > 3:
        text += f" và {len(symbols) - 3} mã khác"
    return f"chưa xét được {label} của {text}"


def flow_alerts(rows: list[dict], live: dict[str, dict], day: str, now: datetime,
                minutes: dict[str, list[dict]] | None = None) -> tuple[list[Alert], str | None]:
    """Raise book, foreign-flow and active-selling alerts without a request."""
    if not rank.session_open(day, now):
        return [], None
    continuous = (now.hour, now.minute) >= (9, 15) and (
        (now.hour, now.minute) < (11, 30) or (now.hour, now.minute) >= (13, 0) and (now.hour, now.minute) < (14, 30)
    )
    alerts, selling_missing, book_missing = [], [], []
    sell_eligible = (now.hour, now.minute) >= (9, 45) and (now.hour, now.minute) < (15, 0)
    for item in rows:
        symbol, price = item.get("symbol"), item.get("price")
        quote = live.get(symbol) or {}
        stop = item.get("stop")
        near_stop = stop is not None and price is not None and price <= stop * SELL_PRESSURE_PRICE
        if near_stop and sell_eligible:
            window_rows = (minutes or {}).get(symbol, []) if minutes is not None else []
            window_values, report_missing = _sell_window_state(now, window_rows)
            window = ((sum(row["buy_volume"] for row in window_values),
                       sum(row["sell_volume"] for row in window_values))
                      if window_values is not None else None)
            if window is None and report_missing:
                selling_missing.append(symbol)
            elif window is not None:
                buying, selling = window
                total = buying + selling
                if total and selling / total >= SELL_PRESSURE_RATIO and total * price >= SELL_PRESSURE_VALUE:
                    alerts.append(Alert("watch", symbol, "sell_pressure",
                                        f"bán chủ động chiếm {selling / total:.1%} trong 30 phút giao dịch gần nhất "
                                        f"(khớp {total * price / 1e9:.1f} tỷ đồng); giá {price:,.0f}, mức cắt lỗ {stop:,.0f}."))
        near_floor = (continuous and price is not None and quote.get("floor") is not None
                      and price <= quote["floor"] * BID_DRY_PRICE)
        if near_floor:
            bids, asks = quote.get("bids"), quote.get("asks")
            if bids is None or asks is None:
                book_missing.append(symbol)
            else:
                ask_levels = [level for level in asks if level is not None and level["volume"]]
                bid_levels = [level for level in bids if level is not None and level["volume"]]
                ask_value = sum(level["price"] * level["volume"] for level in ask_levels)
                bid_volume = sum(level["volume"] for level in bid_levels)
                ask_volume = sum(level["volume"] for level in ask_levels)
                if ask_value >= BID_DRY_ASK_VALUE and (not bid_levels or bid_volume <= BID_DRY_RATIO * ask_volume):
                    if not bid_levels:
                        message = (f"không còn lệnh mua ở ba giá tốt nhất, bên bán đang chờ "
                                   f"{ask_value / 1e9:.1f} tỷ đồng; "
                                   f"giá {price:,.0f}, giá sàn {quote['floor']:,.0f}.")
                    else:
                        ratio = bid_volume / ask_volume * 100 if ask_volume else 0
                        message = (f"ba giá mua tốt nhất còn {bid_volume:,.0f} cổ phiếu, bằng "
                                   f"{ratio:.1f}% ba giá bán tốt nhất "
                                   f"({ask_value / 1e9:.1f} tỷ đồng); giá {price:,.0f}, giá sàn {quote['floor']:,.0f}.")
                    alerts.append(Alert("watch", symbol, "bid_dry", message))
        volume, foreign_buy, foreign_sell = quote.get("volume"), quote.get("foreign_buy"), quote.get("foreign_sell")
        if price and volume and foreign_buy is not None and foreign_sell is not None:
            net = foreign_sell - foreign_buy
            ratio = net / volume
            value = net * price
            if ratio >= FOREIGN_SELL_RATIO and value >= FOREIGN_SELL_VALUE:
                message = (f"khối ngoại bán ròng {value / 1e9:.1f} tỷ đồng từ đầu phiên, "
                           f"bằng {ratio:.1%} khối lượng khớp.")
                alerts.append(Alert("watch", symbol, "foreign_sell", message))
    parts = []
    if selling_missing:
        parts.append(_missing_part("lực bán 30 phút qua", selling_missing))
    if book_missing:
        parts.append(_missing_part("bên mua gần sàn", book_missing))
    missing_text = f"Thiếu số liệu: {'; '.join(parts)}." if parts else None
    return alerts, missing_text


# --- a scan ----------------------------------------------------------------------------------------

def run(*args, review: bool = False, **kwargs) -> Scan:
    """One scan (see ``_scan``); a Lookout run only with ``review``, the one scan that calls a model."""
    with tracing.run("scan") if review else contextlib.nullcontext():
        return _scan(*args, review=review, **kwargs)


def _scan(config: dict, basket: str = "VN30", book=None, day: str | None = None, review: bool = False, llm=None,
        table: Callable | None = None, index_bars: Callable | None = None, capture: Callable | None = None,
        metrics: Callable | None = None, fetch_news: Callable | None = None) -> Scan:
    """One scan: read, evaluate, mark what is new since the day's earlier scans, record."""
    from tradingagents import executions, screen

    now = rank.hanoi_now()
    day = day or now.date().isoformat()
    w = rank.watch(config, basket, day, index_bars=index_bars)
    positions = {p.ticker.upper().removesuffix(".VN"): p for p in (book.positions if book else [])}
    codes = rank.held_codes(book)
    held = {c: {"shares": positions[c].quantity, "cost": positions[c].average_price} for c in codes}
    symbols = list(dict.fromkeys(codes + [p["symbol"] for p in (w.picks if w else [])]))
    rest_basket = None
    rest_answered = False
    rest_error = None
    minutes = {}
    read_at = {}
    if table is not None:
        live = table()
        try:
            from tradingagents import collect, market_stream
            _stored, minutes = market_stream.scan_state(collect.db_path(config), day, now=now, symbols=symbols,
                                                        since="09:15")
        except Exception as exc:  # noqa: BLE001 — table quotes remain usable without stored minutes
            logger.warning("The stored market minutes could not be read: %s", exc)
    else:
        known_basket = set(_known_basket(config, basket, day))
        read_symbols = list(dict.fromkeys(symbols + list(known_basket)))
        live, missing, minutes, read_at = _websocket_state_data(config, basket, read_symbols, day, now)
        basket_needed = not known_basket or any(code in missing for code in known_basket)
        if basket_needed:
            rest_at = rank.hanoi_now().isoformat()
            try:
                rest = quotes(basket, [code for code in missing if code in symbols])
                rest_answered = True
            except Exception as exc:  # noqa: BLE001 — fresh websocket rows remain usable
                logger.warning("The basket quote could not be read: %s", exc)
                rest = {}
                rest_error = exc
            live.update({code: quote for code, quote in rest.items() if code not in live or code in missing})
            read_at.update(dict.fromkeys((code for code in rest if code in missing), rest_at))
            rest_basket = [code for code, quote in rest.items() if quote.get("in_basket")]
            if rest_answered:
                members = set(rest_basket)
                for code, quote in live.items():
                    quote["in_basket"] = code in members
        else:
            for code in missing:
                rest_at = rank.hanoi_now().isoformat()
                try:
                    if quote := _quote_one(code):
                        live[code] = quote
                        read_at[code] = rest_at
                except Exception as exc:  # noqa: BLE001 — this listing keeps its no_quote alert
                    logger.warning("No quote for %s: %s", code, exc)
    if rest_error is not None and not any(quote.get("price") for quote in live.values()):
        raise rest_error
    # The fast beat orders its index readings against this time, as it does a listing's.
    read_at.update(dict.fromkeys(rank.INDICES, rank.hanoi_now().isoformat()))
    indices = index_levels(day, index_bars)
    width = basket_width(live)
    capital = None
    if book is not None:
        capital = (book.cash or 0) + sum(h["shares"] * (live.get(c, {}).get("price") or 0) for c, h in held.items())
    levels = latest_levels(config, basket, day)
    index_prev = {
        code: (item.get("prev") if item.get("date") == day else item.get("last"))
        for code, item in indices.items()
    }
    rows, alerts, replan = evaluate(w, held, live, indices, width, levels, now, capital)
    missing_text = None
    try:
        extra, missing_text = flow_alerts(rows, live, day, now, minutes)
        alerts.extend(extra)
        alerts.sort(key=lambda a: _ORDER[a.level])
    except Exception as exc:  # noqa: BLE001 — flow must never stop the scan
        logger.warning("Flow alerts could not be computed: %s", exc)
    result = Scan(basket.upper(), day, now.strftime("%H:%M"), indices, width, rows, alerts, replan,
                  missing=missing_text,
                  basis=Basis(w, held, book.cash if book is not None else None, levels, symbols, index_prev, read_at))
    result.quotes = {s: live[s] for s in symbols if s in live}

    if capture is not None:
        try:
            _kept, result.executions_added = executions.capture(config, basket, day, capture)
        except Exception as exc:  # noqa: BLE001 — the scan stands without them
            logger.warning("The day's executions could not be read: %s", exc)

    if review and codes:
        if llm is None:
            from tradingagents.llm_clients import create_tier_client

            llm = create_tier_client(config, "quick").get_llm()
        news = daily.overnight_news(symbols, day, fetch_news)
        result.news = daily.news_alerts(llm, news, daily._plan_context(w, codes) if w else {}, day)
        plan = rank.rebalance(w, book, lambda s: (live.get(s) or {}).get("price")) if w else None
        result.review_holdings = daily.holding_inputs(config, book, plan, w, day, news,
                                                      metrics or (lambda c: screen.listing_metrics(c, as_of=day)))
        found = "\n".join(f"- {a.symbol}: {a.message}" for a in alerts)
        context = (f"The plan's stance: {w.stance.stance}, {w.exposure_pct:g}% of the capital in stocks today.\n" if w else "") + (
            f"What the scan found at {result.at}:\n{found}\n" if found else "")
        result.review = daily.review_holdings(llm, result.review_holdings, day, book.cash, capital, context,
                                              session=f"at {result.at}, during the session of")

    def merge(kept):
        kept = kept or {"runs": 0, "alerts": []}
        seen = {f"{a['symbol']}:{a['kind']}:{a['level']}" for a in kept["alerts"]}
        for a in alerts:
            a.new = a.key not in seen
        kept["alerts"] += [{"at": result.at, "level": a.level, "symbol": a.symbol, "kind": a.kind, "message": a.message}
                           for a in alerts if a.new]
        # A scan that read no price still adds its point, with empty prices: the chart shows the gap.
        # Two scans in the same minute leave one point, and a slow
        # scan merging late still leaves the points sorted by time.
        point = {"at": result.at, "prices": {s: q["price"] for s, q in result.quotes.items() if q.get("price")}}
        points = kept.get("points") or []
        earlier = next((p for p in points if p["at"] == result.at), None)
        if earlier and earlier["prices"] and not point["prices"]:
            point = earlier                 # the same minute already has prices: an empty point adds nothing
        points = sorted([p for p in points if p["at"] != result.at] + [point], key=lambda p: p["at"])
        kept["runs"] = kept["runs"] + 1
        kept["points"] = points
        kept["alerts"].sort(key=lambda a: a["at"])
        if result.at >= (kept.get("last_at") or ""):      # a slow scan merging late keeps the newer snapshot
            kept.update(last_at=result.at, replan=replan, width=width, indices=indices,
                        active=[a.key for a in alerts], targets=w.holdings if w else None,
                        met=sorted(_met(w)), ranked_on=w.ranked_on if w else None, ranking=w.ranking if w else None,
                        missing=result.missing)
            if rest_basket:
                kept["basket"] = rest_basket
            if result.review is not None:
                kept["review"] = {"at": result.at, **result.review.model_dump()}
        return kept

    daily.update_top(config, basket, day, "scans", merge)
    daily._sync_warehouse(config, basket, day)
    return result
