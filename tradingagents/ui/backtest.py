"""Backtest: every session of market.db traded on a throwaway paper account, with only what was
known at 08:30 that day. Reads the plan and the bars; writes nothing outside a temporary folder."""

from __future__ import annotations

import logging
import sqlite3
import tempfile
from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime, time
from itertools import pairwise

from tradingagents import collect, paper, rank

logger = logging.getLogger(__name__)

MIN_CAPITAL = 10_000_000
MAX_CAPITAL = 999_999_999_999
MORNING = time(8, 30)


def _minutes(con: sqlite3.Connection, symbol: str, day: str) -> list[dict] | None:
    """The listing's one-minute bars as ``paper.fill`` reads them (collect stores VND)."""
    rows = con.execute("SELECT ts, open, high, low, close, volume FROM bars_1m "
                       "WHERE symbol = ? AND day = ? ORDER BY ts", (symbol, day)).fetchall()
    return [{"time": ts.split(" ", 1)[-1][:5], "open": o, "high": h, "low": lo, "close": c, "volume": v}
            for ts, o, h, lo, c, v in rows] or None


def _closes(con: sqlite3.Connection, day: str) -> dict[str, float]:
    # SQLite takes the bare `close` from the MAX(ts) row.
    rows = con.execute("SELECT symbol, close, MAX(ts) FROM bars_1m WHERE day = ? GROUP BY symbol", (day,))
    return {symbol: close for symbol, close, _ in rows}


def _once_per_code(fetch: Callable, last: str) -> Callable:
    """``fetch`` asked once a code, up to the last session, and cut to the day asked for."""
    loaded: dict = {}

    def bars(code: str, as_of: str):
        if code not in loaded:
            try:
                loaded[code] = fetch(code, last)
            except Exception as exc:  # noqa: BLE001 — its triggers and benchmark stay unchecked
                logger.warning("Index %s unavailable: %s", code, exc)
                loaded[code] = None
        got = loaded[code]
        return got if got is None or got.empty else got[got["Date"] <= as_of]

    bars.unread = lambda: sorted(code for code, got in loaded.items() if got is None or got.empty)
    return bars


def run(config: dict, basket: str, capital: float, index_bars: Callable | None = None) -> dict:
    """The whole backtest at once: the account and the VN30 after each session from the first one
    that had a plan, and every trade. ``reason`` says why there is nothing (no_data, no_plan), and
    ``unchecked`` names the indices the plans' rules asked for and did not get."""
    out = {"reason": "no_data", "capital": int(capital), "vn30": False, "days": [], "trades": [], "unchecked": []}
    db = collect.db_path(config)
    if not db.is_file():
        return out
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con, \
            tempfile.TemporaryDirectory() as tmp:
        sessions = [d for (d,) in con.execute("SELECT DISTINCT day FROM bars_1m ORDER BY day")]
        if len(sessions) < 2:
            return out
        bars = _once_per_code(index_bars or rank._index_bars, sessions[-1])
        # A simulation: the kill switch, like the live KILL file, is not for it; the limits are.
        account = {**config, "results_dir": tmp, "risk_kill_switch": False}
        prices = _closes(con, sessions[0])      # each listing's latest close, carried over gaps
        base_day, marks = None, []
        for previous, day in pairwise(sessions):
            now = datetime.combine(date.fromisoformat(day), MORNING, rank.HANOI)
            plan = rank.watch(config, basket, day, index_bars=bars, now=now)
            if base_day is None and plan is not None:
                base_day = previous
                paper.start(account, basket, capital, day=day)
            if base_day is not None:
                paper.place(account, basket, plan, day, price=prices.get, now=now)
                paper.fill(account, basket, day, bar=lambda s, d: None,
                           minutes=lambda s, d: _minutes(con, s, d))
            prices.update(_closes(con, day))
            if base_day is None:
                continue
            state = paper.load(account, basket)
            held = paper._shares(state)
            equity = round(state["cash"] + sum(q * prices[s] for s, q in held.items()))
            # fill marks a listing without bars at its cost; the next morning's loss limits read this
            state["equity"][-1]["value"] = equity
            paper.save(account, basket, state)
            marks.append({"day": day, "equity": equity, "vn30": None, "positions": [
                {"symbol": s, "shares": int(q), "cost": round(paper._cost(state, s), 2), "price": prices[s]}
                for s, q in sorted(held.items())]})
        if base_day is None:
            return {**out, "reason": "no_plan"}
        unchecked = bars.unread()               # before the benchmark asks for its own
        index = bars("VN30", sessions[-1])
        closes = {} if index is None else {str(d)[:10]: float(c)
                                           for d, c in zip(index["Date"], index["Close"], strict=True)}
        base = closes.get(base_day)
        if base:
            for mark in marks:
                if close := closes.get(mark["day"]):
                    mark["vn30"] = round(capital * close / base)
        trades = [{k: t[k] for k in ("day", "time", "symbol", "side", "shares", "price")}
                  for t in paper.load(account, basket)["trades"]]
    return {**out, "reason": None, "vn30": bool(base), "days": marks, "trades": trades,
            "unchecked": unchecked}
