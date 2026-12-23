"""How the AI's words turned out: the measuring rules of the results screen, as pure functions.

Every measure starts at the first close after the words were written and compares a listing with the
VN30 ETF over the same sessions. Returns are fractions, before fees and tax."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from statistics import mean, stdev

import pandas as pd

from tradingagents import rank, scan
from tradingagents.agents.rating import RATINGS_5_TIER
from tradingagents.screen_backtest import benchmark_return, forward_return

HORIZONS = (5, 20)      # sessions after the entry
MIN_WINDOWS = 10        # separate windows needed before anything is concluded
T_MIN = 2.8             # standard errors the mean must be away from zero; 2.3 for independent windows, but these overlap
OPEN = time(9)          # Hanoi; what is written later counts from the next session
ACTIONS = ("add", "hold", "trim", "sell")


@dataclass
class Prices:
    bars: dict[str, pd.DataFrame]      # Date, Close; closed sessions only; one scale per listing
    etf: pd.Series                     # date-indexed closes, same scale throughout
    raw: dict[str, dict[str, float]]   # symbol -> day -> the close as it was collected, VND


@dataclass
class Span:
    start: str | None
    end: str | None         # None until the last session has closed
    ret: float | None
    etf: float | None
    done: int               # sessions elapsed, capped at the horizon

    @property
    def diff(self) -> float | None:
        return None if self.ret is None or self.etf is None else self.ret - self.etf


def _day(stamp) -> str:
    return stamp.strftime("%Y-%m-%d")


def span(prices: Prices, symbol: str, after: str, horizon: int) -> Span:
    """The listing's return over ``horizon`` of its own sessions from the first close after ``after``."""
    bars = prices.bars.get(symbol)
    start, ret = forward_return(bars, after, horizon)
    if start is None:
        return Span(None, None, None, None, 0)
    days = bars.loc[bars["Date"] > pd.Timestamp(after), "Date"]
    done = min(len(days) - 1, horizon)
    return Span(start, _day(days.iloc[horizon]) if done == horizon else None, ret,
                benchmark_return(prices.etf, start, bars, after, horizon), done)


# --- the evidence -------------------------------------------------------------------------------

def windows(items: list[tuple[str, str, float]]) -> list[float]:
    """One mean per window of ``(start, end, value)`` items. A window ends where its first item does;
    an item starting before that joins it, as listings of the same weeks move together."""
    groups: list[tuple[str, list[float]]] = []
    for start, end, value in sorted(items):
        if groups and start < groups[-1][0]:
            groups[-1][1].append(value)
        else:
            groups.append((end, [value]))
    return [mean(values) for _, values in groups]


def level(values: list[float]) -> str:
    """What the windows' values allow to be said: "none", "few", "useful" or "useless"."""
    if len(values) < MIN_WINDOWS:
        return "few" if values else "none"
    average, margin = mean(values), T_MIN * stdev(values) / len(values) ** 0.5
    return "useful" if average > margin else "useless" if average < -margin else "few"


# --- question 1: the picks ------------------------------------------------------------------------

def plans(rankings: list[tuple[Path, dict]]) -> list[tuple[Path, dict]]:
    """The last ranking of each day ranked, newest first (``rankings`` in ``rank.load_rankings``' order)."""
    latest = {r["as_of"]: (path, r) for path, r in rankings}
    return [latest[day] for day in sorted(latest, reverse=True)]


def _weighted(values: list[float | None], weights: list[float]) -> float | None:
    """The weighted mean; None when a value is missing."""
    if not sum(weights) or None in values:
        return None
    return sum(v * w for v, w in zip(values, weights, strict=True)) / sum(weights)


def _picks_over(ranking: dict, prices: Prices, horizon: int) -> tuple[dict, dict[str, Span]]:
    """A ranking's figures over one horizon, and each pick's span."""
    picks = ranking["picks"]
    spans = {p["symbol"]: span(prices, p["symbol"], ranking["as_of"], horizon) for p in picks}
    # A pick with no bars at all is missing, not waiting: the others say how far the sessions are.
    out = {"done": min((s.done for s in spans.values() if s.start), default=0),
           **dict.fromkeys(("picks", "basket", "etf", "diff", "beat", "of", "end"))}
    weights = [p["weight_pct"] for p in picks]
    ret = _weighted([spans[p["symbol"]].ret for p in picks], weights)
    if ret is None:
        return out, spans
    etf = _weighted([spans[p["symbol"]].etf for p in picks], weights)
    known = [r for s in ranking["basket"] if (r := span(prices, s, ranking["as_of"], horizon).ret) is not None]
    basket = mean(known) if known and 2 * len(known) >= len(ranking["basket"]) else None
    out.update(picks=ret, basket=basket, etf=etf, diff=None if etf is None else ret - etf,
               beat=None if basket is None else sum(s.ret > basket for s in spans.values()),
               of=len(spans), end=max(s.end for s in spans.values()))
    return out, spans


def picks(rankings: list[tuple[Path, dict]], prices: Prices) -> list[dict]:
    """Each day's ranking: its picks by weight against the ETF and the basket's mean, newest first."""
    out = []
    for path, r in plans(rankings):
        over = {n: _picks_over(r, prices, n) for n in HORIZONS}
        out.append({
            "id": path.stem, "as_of": r["as_of"],
            "start": min((s.start for s in over[HORIZONS[0]][1].values() if s.start), default=None),
            **{f"h{n}": figures for n, (figures, _) in over.items()},
            "rows": [{"rank": p["rank"], "symbol": p["symbol"], "weight": p["weight_pct"],
                      **{f"r{n}": spans[p["symbol"]].ret for n, (_, spans) in over.items()}}
                     for p in sorted(r["picks"], key=lambda p: p["rank"])],
            "lesson": r.get("lesson")})
    return out


# --- question 2: the cash and the tranches ----------------------------------------------------------

def _closes(prices: Prices, symbols: list[str], after: str) -> pd.DataFrame:
    """The listings' closes on every session after ``after`` that any of them traded, a column each."""
    columns = {}
    for symbol in symbols:
        bars = prices.bars.get(symbol)
        if bars is None or bars.empty:
            columns[symbol] = pd.Series(dtype=float, index=pd.DatetimeIndex([]))
        else:
            columns[symbol] = bars[bars["Date"] > pd.Timestamp(after)].set_index("Date")["Close"]
    return pd.DataFrame(columns).sort_index()


def _hits(stance: rank.MarketStance, as_of: str, sessions: list[str], last: str, index_bars: dict[str, pd.DataFrame],
          breadth: list[tuple[str, dict]]) -> tuple[dict[str, str | None], list[str]]:
    """When each trigger was met on the records, and those that could not be checked on every one of the
    market's ``sessions`` up to that day, or up to ``last``: words only, or a missing index close or breadth.
    A cut that names no exposure to cut to changes nothing, so it is not listed."""
    triggers = [(str(i), t.rule, t.breadth_rules) for i, t in enumerate(stance.tranches, 1)]
    hits, unchecked = {}, []
    for label, rule, breadth_rules in [*triggers, ("cut", stance.reduce_rule, [])]:
        found, read = [], []        # each condition's date, and the sessions it could be read on
        if rule:
            bars = index_bars.get(rule.index)
            found.append(rank.first_hit(bars, as_of, rule))
            read.append(set() if bars is None or bars.empty else {_day(d) for d in bars["Date"]})
        if breadth_rules:
            found.append(rank.first_breadth_hit(breadth, as_of, breadth_rules))
            # An evening run before the next session, on a Saturday say, reads the session before it.
            read.append({sessions[bisect_right(sessions, d) - 1] for d, b in breadth
                         if sessions and d >= sessions[0] and all(r.value(b) is not None for r in breadth_rules)})
        # As in rank.watch: every condition must have held, and the last of them decides the day.
        hit = hits[label] = max(found) if found and all(found) else None
        due = {s for s in sessions if s <= min(hit or last, last)}
        if not (read and all(due <= r for r in read)) and (label != "cut" or stance.reduce_to_pct is not None):
            unchecked.append(label)
    return hits, unchecked


def _plan_return(picks: list[dict], stance: rank.MarketStance, hits: dict[str, str | None],
                 closes: pd.DataFrame) -> float:
    """What the plan made of the capital over ``closes``: shares and idle cash, traded only when the
    triggers met before a session change the plan's holdings."""
    cash, shares, held = 1.0, dict.fromkeys(closes, 0.0), None
    for stamp, row in closes.iterrows():
        # A trigger is met at a close, so it is acted on at the first close of a later day.
        _, target = rank.holdings_at(picks, stance, hits, _day(stamp - pd.Timedelta(days=1)))
        if target != held:
            # shortcut: a listing halted on this session trades at its last close; skip it if halts become common.
            value = cash + sum(n * row[s] for s, n in shares.items())
            shares = {s: value * pct / 100 / row[s] for s, pct in target.items()}
            cash, held = value * (1 - sum(target.values()) / 100), target
    return float(cash + sum(n * closes[s].iloc[-1] for s, n in shares.items()) - 1)


def tranches(rankings: list[tuple[Path, dict]], prices: Prices, index_bars: dict[str, pd.DataFrame],
             breadth: list[tuple[str, dict]]) -> list[dict]:
    """Each day's ranking: its cash and tranches against the same picks bought in full, newest first."""
    horizon, out = HORIZONS[-1], []
    for path, r in plans(rankings):
        picks = r["picks"]
        traded = _closes(prices, [p["symbol"] for p in picks], r["as_of"])
        # A pick that skipped a session keeps its last close, one that starts late is priced at its first;
        # cut to the span before filling, so no price comes from after it.
        closes = traded.iloc[:horizon + 1].ffill().bfill()
        days = [_day(d) for d in closes.index]
        done = max(len(days) - 1, 0)
        row = {"id": path.stem, "as_of": r["as_of"], "start": days[0] if days else None,
               "end": days[-1] if done == horizon else None, "done": done,
               **dict.fromkeys(("exposure", "plan", "all_in", "diff")), "unchecked": [], "reason": None}
        out.append(row)
        if not r.get("stance"):
            row["reason"] = "no_stance"
            continue
        stance = rank.MarketStance.model_validate(r["stance"])
        # The market's sessions, the ETF's among them: a day all the picks were halted still had an evening.
        sessions = sorted({_day(d) for index in (traded.index, prices.etf.index) for d in index
                           if d > pd.Timestamp(r["as_of"])})
        last = row["end"] or (sessions[-1] if sessions else r["as_of"])
        hits, row["unchecked"] = _hits(stance, r["as_of"], sessions, last, index_bars, breadth)
        row["exposure"] = stance.exposure_pct
        if done < horizon or closes.isna().any(axis=None):
            continue
        growth = closes.iloc[-1] / closes.iloc[0] - 1
        all_in = _weighted([float(growth[p["symbol"]]) for p in picks], [p["weight_pct"] for p in picks])
        if all_in is None:
            continue
        plan = _plan_return(picks, stance, hits, closes)
        row.update(plan=plan, all_in=all_in, diff=plan - all_in)
    return out


# --- question 3: the stops --------------------------------------------------------------------------

def _opens(day: str) -> datetime:
    return datetime.combine(date.fromisoformat(day), OPEN, rank.HANOI)


def _priced_on(day: str, before_open: bool) -> str:
    """The day whose prices a record of ``day`` speaks of: written before the open, it knew only the close before."""
    return (date.fromisoformat(day) - timedelta(days=1)).isoformat() if before_open else day


def _reviews(days: list[tuple[str, dict]]) -> list[tuple[str, datetime | None, dict[str, dict]]]:
    """Every holdings review as ``(day, when written, positions by symbol)``, oldest first as in
    ``daily.latest_review``. The earlier runs of a part are kept: one may be what was known at the open."""
    out = []
    for day, body in days:
        for part in ("morning", "evening"):
            for record in [*(body.get(f"{part}_runs") or []), body.get(part) or {}]:
                positions = (record.get("holdings_review") or {}).get("positions")
                if positions:
                    # A time without an offset is this machine's, as daily.write_day stamps it.
                    written = record.get("written_at")
                    out.append((day, datetime.fromisoformat(written).astimezone(rank.HANOI) if written else None,
                                {p["symbol"].upper(): p for p in positions}))
    return out


def _scale(prices: Prices, symbol: str, closes: list[tuple[str, float]]) -> Callable[[str], float]:
    """What turns a price written on a day into the scale of the bars: the adjusted close over the one
    collected, on the last day up to then that has both; 1 without any."""
    raw = prices.raw.get(symbol) or {}
    known = [(day, close / raw[day]) for day, close in closes if raw.get(day)]

    def at(day: str) -> float:
        i = bisect_right(known, day, key=lambda k: k[0])
        return known[i - 1][1] if i else 1.0

    return at


def stops(rankings: list[tuple[Path, dict]], days: list[tuple[str, dict]], prices: Prices) -> list[dict]:
    """Each time a listing held or planned closed under its stop, newest first, and its return from that
    close. It must close back above the stop before another break counts. ``stop`` and ``close`` are in
    the VND of the day of the break."""
    reviews = _reviews(days)
    known: dict[str, tuple] = {}

    def in_force(day: str) -> tuple:
        """The latest review and the latest ranking written before the session of ``day`` opened, each
        behind the day whose prices it speaks of."""
        if day not in known:
            opens = _opens(day)
            known[day] = (
                next(((_priced_on(d, bool(written) and written < _opens(d)), positions)
                      for d, written, positions in reversed(reviews)
                      if (written < opens if written else d < day)), ("", {})),
                next(((_priced_on(r["as_of"], rank._saved_by(path, r["as_of"], _opens(r["as_of"]))),
                       {p["symbol"]: p for p in r["picks"]}) for path, r in reversed(rankings)
                      if r["as_of"] <= day and rank._saved_by(path, r["as_of"], opens)), ("", {})))
        return known[day]

    out = []
    for symbol, bars in prices.bars.items():
        closes = [(_day(d), float(c)) for d, c in zip(bars["Date"], bars["Close"], strict=True)]
        scale, under, held = _scale(prices, symbol, closes), False, None    # held: the last stop, in the bars' scale
        for i, (day, close) in enumerate(closes):
            (reviewed, positions), (ranked, picks) = in_force(day)
            written, stop = reviewed, scan.stop_of(positions.get(symbol), None, None)
            if stop is None:            # the plan's level is looked for near the price, in the scale it was written in
                written, stop = ranked, scan.stop_of(None, picks.get(symbol), close / scale(ranked))
            if stop is not None:
                held = stop * scale(written)
            if held is None:
                continue
            # Whole VND, so that a close on the stop is not a break by a rounding error.
            level, price = round(held / scale(day)), round(close / scale(day))
            if price > level:           # also while the listing has no stop: the break is over
                under = False
            elif price < level and stop is not None and not under:
                under = True
                after = closes[i:]
                row = {"day": day, "symbol": symbol, "stop": level, "close": price,
                       "done": min(len(after) - 1, HORIZONS[-1])}
                for n in HORIZONS:
                    end, last = after[n] if len(after) > n else (None, None)
                    row.update({f"r{n}": None if last is None else last / close - 1, f"end{n}": end})
                out.append(row)
    return sorted(out, key=lambda b: b["day"], reverse=True)


# --- questions 4 and 5: the advice and the ratings -----------------------------------------------------

def _lot(prices: Prices, symbol: str, day: str) -> dict:
    s = span(prices, symbol, day, HORIZONS[0])
    return {"day": day, "symbol": symbol, "ret": s.ret, "etf": s.etf, "diff": s.diff, "done": s.done,
            "start": s.start, "end": s.end}


def advice(days: list[tuple[str, dict]], prices: Prices) -> dict[str, list[dict]]:
    """The reviews' advice on each holding by action, newest first: the same advice in a row is one lot,
    measured from the first day it was given."""
    out: dict[str, list[dict]] = {action: [] for action in ACTIONS}
    last: dict[str, str] = {}
    for day, body in days:
        for part in ("morning", "evening"):
            for p in ((body.get(part) or {}).get("holdings_review") or {}).get("positions") or []:
                symbol, action = p["symbol"].upper(), p.get("action")
                if action in ACTIONS and last.get(symbol) != action:
                    last[symbol] = action
                    out[action].append(_lot(prices, symbol, day))
    return {action: lots[::-1] for action, lots in out.items()}


def ratings(entries: list[dict], prices: Prices) -> dict[str, list[dict]]:
    """The memory log's calls on Vietnamese listings by rating, newest first, settled or not; the last
    one of a day stands for it."""
    latest = {(e["date"], e["ticker"].upper()): e["rating"] for e in entries if e["ticker"].upper().endswith(".VN")}
    out: dict[str, list[dict]] = {rating: [] for rating in RATINGS_5_TIER}
    for (day, ticker), rating in sorted(latest.items(), key=lambda kv: kv[0][0], reverse=True):
        if rating in out:
            out[rating].append(_lot(prices, ticker.removesuffix(".VN"), day))
    return out
