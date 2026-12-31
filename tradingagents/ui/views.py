"""What each screen of the UI shows: built from the records (the journal, the latest ranking,
``market.db``) and the scan loop's latest reading. Read only: nothing here writes, and every
price carries its time and whether it is a live match or a close."""

from __future__ import annotations

import contextlib
import copy
import dataclasses
import json
import re
import sqlite3
import threading
from datetime import date, datetime
from pathlib import Path

from tradingagents import daily, executions, guard, paper, rank, scan
from tradingagents.ui import fastbeat, pnl
from tradingagents.ui.scanloop import EVERY, RED_AFTER, LoopState

HOST = "127.0.0.1 · trên máy này"
NO_ACCOUNT = ("Chưa có dữ liệu tài khoản: chạy `tradingagents evening VN30 --portfolio tcbs`, "
              "hoặc mở giao diện trong phiên.")
__all__ = ["EVERY", "account", "chart", "collect_gate", "overview", "scan_status", "status", "tasks"]


_FILE_CACHE: dict[Path, tuple[int, int, object]] = {}
_FILE_CACHE_LOCK = threading.RLock()


def _cached_day(config: dict, basket: str, path: Path) -> dict:
    """Read one journal file only when its identity changed; callers receive their own copy."""
    try:
        stat = path.stat()
    except OSError:
        return {}
    key = path.resolve()
    marker = (stat.st_mtime_ns, stat.st_size)
    with _FILE_CACHE_LOCK:
        cached = _FILE_CACHE.get(key)
        if cached is None or cached[:2] != marker:
            value = daily.read_day(config, basket, path.stem)
            _FILE_CACHE[key] = (*marker, value)
        return copy.deepcopy(_FILE_CACHE[key][2])


def _cached_rankings(config: dict, basket: str) -> list[tuple[Path, dict]]:
    """Cache rankings per file while retaining ``rank.load_rankings``' ordering."""
    paths = sorted(rank.rankings_dir(config).glob(f"{basket.upper()}_*.json"))
    current = set()
    with _FILE_CACHE_LOCK:
        for path in paths:
            key = path.resolve()
            current.add(key)
            try:
                stat = path.stat()
            except OSError:
                continue
            marker = (stat.st_mtime_ns, stat.st_size)
            cached = _FILE_CACHE.get(key)
            if cached is None or cached[:2] != marker:
                try:
                    value = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    value = None
                _FILE_CACHE[key] = (*marker, value)
        for key in [key for key in _FILE_CACHE if key.parent == rank.rankings_dir(config).resolve() and key not in current]:
            del _FILE_CACHE[key]
        rows = [(path, _FILE_CACHE[path.resolve()][2]) for path in paths
                if path.resolve() in _FILE_CACHE and _FILE_CACHE[path.resolve()][2] is not None]
    return sorted(rows, key=lambda pair: (pair[1].get("as_of", ""), pair[0].stat().st_mtime))


def _hm(t: datetime | None) -> str | None:
    return t.strftime("%H:%M") if t else None


def _recent(config: dict, basket: str, day: str, keep: int = 0) -> list[tuple[str, dict]]:
    """The recorded days up to ``day``, oldest first: all of them, as the scan reads its stops, or the last ``keep``."""
    stems = sorted(p.stem for p in rank.journal_dir(config, basket).glob("*.json") if p.stem <= day)
    paths = [rank.journal_dir(config, basket) / f"{d}.json" for d in stems[-keep:] if keep]
    if not keep:
        paths = [rank.journal_dir(config, basket) / f"{d}.json" for d in stems]
    with _FILE_CACHE_LOCK:
        folder = rank.journal_dir(config, basket).resolve()
        for key in [key for key in _FILE_CACHE if key.parent == folder and not key.exists()]:
            del _FILE_CACHE[key]
    return [(path.stem, _cached_day(config, basket, path)) for path in paths]


def _evenings(days: list[tuple[str, dict]], day: str) -> list[tuple[str, dict]]:
    return [(d, b["evening"]) for d, b in days if d <= day and b.get("evening")]


def _latest(days: list[tuple[str, dict]], part: str, day: str) -> dict:
    return next((b[part] for d, b in reversed(days) if d <= day and b.get(part)), {})


def _ranking(config: dict, basket: str) -> dict:
    """The latest ranking, with its file name and whether it is the only one of its date."""
    rankings = _cached_rankings(config, basket)
    if not rankings:
        return {}
    path, latest = rankings[-1]
    return {**latest, "file": path.name, "alone": sum(r.get("as_of") == latest.get("as_of") for _, r in rankings) == 1}


def _same_ranking(record: dict, ranking: dict) -> bool:
    """Whether a journal record was made from ``ranking``. One from before the file name was kept is told by
    its date, and only when that date has a single ranking."""
    if record.get("ranking"):
        return record["ranking"] == ranking.get("file")
    return bool(ranking.get("alone")) and record.get("ranked_on") == ranking.get("as_of")


def _plan_record(evenings: list[tuple[str, dict]], ranking: dict) -> dict:
    """The plan as the latest evening of this ranking recorded it; empty when none did."""
    return next((ev["plan"] for _, ev in reversed(evenings) if ev.get("plan") and _same_ranking(ev["plan"], ranking)), {})


def _zones(ranking: dict, prices: dict[str, float | None] | None = None) -> dict[str, list[float]]:
    """Each pick's entry zone; with the listing's price known, only levels within half to double of it."""
    out = {}
    for p in ranking.get("picks") or []:
        levels = rank.vnd_levels(p.get("entry_zone"))
        px = (prices or {}).get(p["symbol"])
        if px:
            levels = [v for v in levels if px / 2 <= v <= px * 2]
        if len(levels) >= 2:
            out[p["symbol"]] = sorted(levels[:2])
    return out


def _today_fast(state: LoopState | None, day: str):
    fast = getattr(state, "fast", None)
    return fast if fast is not None and fast.day == day else None


def _fast_served(fast, now: datetime) -> tuple[frozenset[str], frozenset[str]]:
    return fast.serving(now) if fast is not None else (frozenset(), frozenset())


def _fast_symbols(fast) -> set[str]:
    basis = getattr(fast, "basis", None)
    if basis is None:
        return set()
    symbols = set(getattr(basis, "symbols", ()) or ()) | set(getattr(basis, "held", {}) or {})
    symbols.update(p.get("symbol") for p in (getattr(getattr(basis, "watch", None), "picks", ()) or ())
                   if p.get("symbol"))
    return symbols


def _fast_at(value: datetime) -> str:
    return _hanoi_at(value).strftime("%Y-%m-%d %H:%M")


def _hanoi_at(value: datetime) -> datetime:
    return (value.replace(tzinfo=rank.HANOI) if value.tzinfo is None else value.astimezone(rank.HANOI))


def _fast_reading(fast, symbol: str, phase: str, table: str = "readings"):
    """The newest reading to show of a listing, or of an index with ``table="indices"``, served or not."""
    if fast is None or phase not in ("open", "after"):
        return None
    reading = getattr(fast, table).get(symbol)
    if reading is None:
        return None
    local = _hanoi_at(reading.read_at)
    if phase == "after" and local.time() >= datetime.strptime("15:00", "%H:%M").time():
        return None
    return reading


def scan_status(loop, now: datetime, state: LoopState | None = None) -> dict:
    """The scan loop's health for the banner, from one snapshot of its state."""
    if loop is None:
        return {"running": False}
    s, day = state or loop.state, now.date().isoformat()
    in_session = loop.in_session(now, s)
    result = {"running": True, "in_session": in_session, "last_ok": _hm(s.last_ok), "last_try": _hm(s.last_try),
            "next_at": _hm(s.last_try + loop.every) if in_session and s.last_try else None,
            "error": s.error, "failures": s.failures, "red": s.failures >= RED_AFTER, "stale": loop.stale(now, s),
            "no_session": s.no_session == day, "book_error": s.book_error}
    fast = _today_fast(s, day)
    if fast is not None:
        served, served_indices = _fast_served(fast, now)
        result["fast"] = {"running": in_session and not fastbeat.time_in_lunch(now), "at": _hm(_hanoi_at(fast.last_good)) if fast.last_good else None,
                          "listings": {"served": len(served), "total": len(_fast_symbols(fast))},
                          "indices": {"served": len(served_indices), "total": 2}}
    return result


def account(config: dict, basket: str, loop, now: datetime, moves: dict | None = None, *,
            state: LoopState | None = None, days: list[tuple[str, dict]] | None = None,
            ranking: dict | None = None) -> dict:
    """The real account's rows and totals (``pnl.table``), or after ``moves`` (``pnl.whatif``):
    in the session from the loop's book and quotes, else from the last evening's record, whose prices are
    the day's last scan (``last``) when it was written before the close.
    ``state``, ``days`` and ``ranking`` are what the caller has already read."""
    day = now.date().isoformat()
    days = _recent(config, basket, day) if days is None else days
    ranking = _ranking(config, basket) if ranking is None else ranking
    state = state or (loop.state if loop is not None else None)
    result = state.result if state is not None else None
    fast = _today_fast(state, day)
    fast_served, _ = _fast_served(fast, now)
    quotes = (getattr(result, "quotes", None) or {}) if getattr(result, "day", None) == day else {}
    ref_as_of = None
    phase = _phase(now, getattr(state, "no_session", None) == day)
    # a run without the account says nothing of the holdings; today's counts only once it holds the close
    evenings = [(d, ev) for d, ev in _evenings(days, day)
                if ev.get("account") is not None and (d != day or _is_close(d, ev, day, phase))]
    closed = rank.session_closed(day, now)
    book_today = state is not None and state.book is not None and state.book_at and state.book_at.date() == now.date()
    if book_today and not (evenings and evenings[-1][0] == day):   # a written evening is the final word
        holdings = [pnl.Holding(symbol=r["symbol"], shares=r["shares"], cost=r["cost"],
                                price=(quotes.get(r["symbol"]) or {}).get("price") or r["price"],
                                ref=(quotes.get(r["symbol"]) or {}).get("ref") or None,
                                available=r["available"], settling=r["settling"])
                    for r in pnl.holdings_from_book(state.book)]
        cash, as_of, fills_day = pnl.cash_from_book(state.book), state.book_at.isoformat(timespec="minutes"), day
        source = "last" if closed else "live"
    else:
        if not evenings:
            return {"source": None, "as_of": None, "rows": [], "message": NO_ACCOUNT,
                    "book_error": state.book_error if state else ""}
        fills_day, ev = evenings[-1]
        ref_as_of, reference = next(((d, e) for d, e in reversed(evenings[:-1]) if _is_close(d, e, day, phase)), (None, {}))
        before = (reference.get("account") or {}).get("positions") or {}
        source, as_of = "close", fills_day
        if not _is_close(fills_day, ev, day, phase):
            source, written = "last", _written(ev)
            if written and written.date().isoformat() == fills_day:
                as_of = written.strftime("%Y-%m-%dT%H:%M")
        acc = ev.get("account") or {}
        holdings = [pnl.Holding(symbol=s, shares=p["shares"], cost=p.get("cost"), price=p.get("price"),
                                ref=(before.get(s) or {}).get("price"))
                    for s, p in (acc.get("positions") or {}).items()]
        cash = acc.get("cash")
    # the rows of today's record hold the close, which no reading of the session replaces
    priced = None if evenings and evenings[-1][0] == day else fast
    for holding in holdings:
        reading = _fast_reading(priced, holding.symbol, phase)
        if reading is not None:
            holding.price, holding.ref = reading.price, reading.ref
    # since the reference: a day between them may have no close of its own
    fills = [{k: m[k] for k in ("symbol", "side", "shares", "price")} for d, body in days
             if d == fills_day or (ref_as_of and ref_as_of < d < fills_day) for m in executions.kept(body)]
    reviews = daily.latest_review(days, day)[1]
    picks = {p["symbol"]: p for p in ranking.get("picks") or []}
    zones = _zones(ranking, {h.symbol: h.price for h in holdings})
    for h in holdings:
        h.stop = scan.stop_of(reviews.get(h.symbol), picks.get(h.symbol), h.price)
        h.zone = tuple(zones[h.symbol]) if h.symbol in zones else None
    fee, tax = guard.Limits.from_config(config).fee_pct, paper.TAX_PCT
    figures = pnl.whatif(holdings, cash, fills, fee, tax, **moves) if moves else pnl.table(holdings, cash, fills, fee, tax)
    for row in figures["rows"]:
        reading = _fast_reading(priced, row["symbol"], phase)
        row["served"] = row["symbol"] in fast_served
        row["as_of"] = _fast_at(reading.read_at) if reading is not None else as_of
    return {"source": source, "as_of": as_of, "ref_as_of": ref_as_of, "message": "",
            "book_error": state.book_error if state else "", "fee_pct": fee, "tax_pct": tax, **figures}


def _indices(scans: dict, evenings: list[tuple[str, dict]], day: str, kind: str, *, fast=None,
             now: datetime | None = None) -> dict:
    """The indices: today's scan, labelled ``kind``, until the close is written, else the evening's
    closes against the one before. ``evenings`` are the records that hold a close. Until then the newest
    reading of the fast state replaces either, as a listing's does, on the fallback too."""
    written = bool(evenings) and evenings[-1][0] == day
    newest = {}
    if now is not None and not written:
        phase, served = _phase(now, False), _fast_served(fast, now)[1]
        for code in getattr(fast, "indices", {}):
            reading = _fast_reading(fast, code, phase, "indices")
            if reading is not None:
                newest[code] = {"last": reading.last, "prev": reading.prev, "change": reading.change,
                                "date": reading.date, "kind": "live" if phase == "open" else "last",
                                "as_of": _fast_at(reading.read_at), "served": code in served}
    if scans.get("indices") and not written:
        out = {code: ({**v, "kind": "close", "as_of": v["date"]} if v.get("date") and v["date"] < day
                       else {**v, "kind": kind, "as_of": f"{day} {scans.get('last_at')}"})
                for code, v in scans["indices"].items()}
        for value in out.values():
            value.setdefault("served", False)
        return out | newest
    if not evenings:
        return newest
    ev_day, ev = evenings[-1]
    prev = (evenings[-2][1].get("closes") or {}) if len(evenings) > 1 else {}
    prev_day = evenings[-2][0] if len(evenings) > 1 else None
    return {code: {"last": last, "prev": prev.get(code), "change": last / prev[code] - 1 if prev.get(code) else None,
                   "kind": "close", "as_of": ev_day, "prev_as_of": prev_day, "served": False}
            for code, last in (ev.get("closes") or {}).items()} | newest


def _plan(ranking: dict, evenings: list[tuple[str, dict]]) -> dict | None:
    if not ranking:
        return None
    stance = ranking.get("stance") or {}
    ev_plan = _plan_record(evenings, ranking)
    return {"ranked_on": ranking.get("as_of"), "stance": stance.get("stance"),
            "exposure_pct": ev_plan.get("exposure_pct", stance.get("exposure_pct")),
            "target_pct": stance.get("target_pct"), "triggers": ev_plan.get("triggers") or {}}


def _bars(config: dict, symbols: list[str], day: str) -> tuple[dict[str, list], str | None]:
    """Each listing's minute closes of the latest collected day up to ``day``, as ``[HH:MM, close]``,
    and that day."""
    from tradingagents import collect

    out: dict[str, list] = {s: [] for s in symbols}
    path = collect.db_path(config)
    if not symbols or not path.is_file():
        return out, None
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=0.5)
    try:
        latest = conn.execute("SELECT MAX(day) FROM bars_1m WHERE day <= ?", (day,)).fetchone()[0]
        if latest is None:
            return out, None
        marks = ",".join("?" * len(symbols))
        for symbol, ts, close in conn.execute(
                f"SELECT symbol, ts, close FROM bars_1m WHERE day = ? AND symbol IN ({marks}) ORDER BY ts",
                (latest, *symbols)):
            out[symbol].append([ts[11:16], close])
    except sqlite3.Error:
        return {s: [] for s in symbols}, None
    finally:
        conn.close()
    return out, latest


def _targets(days: list[tuple[str, dict]], day: str, ranking: dict) -> tuple[dict[str, float] | None, set[int]]:
    """Each pick's share of the capital today, in percent, and the tranches met: today's scan's, else
    the latest evening's of this ranking, else the plan's with no tranche met. No call is made."""
    scans = dict(days).get(day, {}).get("scans") or {}
    if scans.get("targets") is not None and _same_ranking(scans, ranking):
        return scans["targets"], set(scans.get("met") or [])
    plan = _plan_record(_evenings(days, day), ranking)
    if plan.get("holdings") is not None:
        return plan["holdings"], {int(k) for k, hit in (plan.get("triggers") or {}).items() if hit and k != "cut"}
    if not ranking.get("stance"):
        return None, set()
    try:
        return rank.allocate(ranking["picks"], rank.MarketStance.model_validate(ranking["stance"]), set()), set()
    except (KeyError, TypeError, ValueError):       # a ranking from before the current shape
        return None, set()


def _waiting_for(pick: dict, stance: dict, met: set[int]) -> dict:
    """Why a buy waits: the tranche that has not come, with its conditions, else the cash."""
    k = rank.buy_on(pick)
    if not k or k in met:
        return {"kind": "cash"}
    tranches = stance.get("tranches") or []
    tranche = tranches[k - 1] if k <= len(tranches) else {}
    return {"kind": "tranche", "tranche": k, "price": tranche.get("rule"),
            "breadth": tranche.get("breadth_rules") or [], "text": tranche.get("trigger") or ""}


_ROW = ("shares", "available", "settling", "value", "unrealized", "unrealized_pct", "day", "at_stop")


def _tiles(config: dict, days: list[tuple[str, dict]], acc: dict, ranking: dict, day: str, phase: str,
           outside: str | None = None, *, fast=None, now: datetime | None = None,
           slow_acc: dict | None = None) -> list[dict]:
    """A tile per holding and pick, and for the listing ``outside`` them when one is given: its price
    line and levels, and what is due for it. The price has one source, which gives its kind and time:
    the account when it is the session's own or holds today's close, else the newest of the record's
    price, the scan points and the collected minutes. Only a record or an earlier day's minutes are
    a close."""
    today = dict(days).get(day, {})
    scans = today.get("scans") or {}
    rows = {r["symbol"]: r for r in acc.get("rows") or []}
    slow_rows = {r["symbol"]: r for r in (slow_acc or acc).get("rows") or []}
    recorded = (acc.get("as_of") or "")[:10]
    own = acc.get("source") in ("live", "last") and recorded == day
    session = "live" if phase == "open" else "last"
    acc_kind = {"live": session, "last": "last"}.get(acc.get("source"), "close")
    acc_at = (acc.get("as_of") or "")[:16].replace("T", " ") or None
    slow_recorded = ((slow_acc or {}).get("as_of") or "")[:10]
    slow_own = (slow_acc or {}).get("source") in ("live", "last") and slow_recorded == day
    picks = {p["symbol"]: p for p in ranking.get("picks") or []}
    symbols = list(dict.fromkeys([*rows, *picks, *([outside] if outside else [])]))
    points: dict[str, list] = {s: [] for s in symbols}
    for p in scans.get("points") or []:
        for s, price in (p.get("prices") or {}).items():
            if s in points:
                points[s].append([p["at"], price])
    bare = [s for s in symbols if not points[s]]
    bars, bars_day = _bars(config, bare, day)
    prices, slow_prices, tiles = {}, {}, []
    for s in symbols:
        r = rows.get(s, {})
        line = points[s] or bars.get(s) or []
        line_day = None if not line else day if points[s] else bars_day
        price, ref = r.get("price"), r.get("ref")
        if price is not None and (own or recorded == day or not line or (not points[s] and line_day <= recorded)):
            kind, as_of = acc_kind, acc_at
        else:
            price, ref = (line[-1][1] if line else None), None
            if line_day == day:
                kind, as_of = session, f"{day} {line[-1][0]}"
            else:
                kind, as_of = ("close", line_day) if line_day else (acc_kind, acc_at if r else None)
        slow_prices[s] = price
        closed = s in rows and acc.get("source") == "close" and acc.get("as_of") == day
        reading = None if closed else _fast_reading(fast, s, phase)
        served = s in _fast_served(fast, now)[0] if fast is not None and now is not None else False
        if reading is not None:
            price, ref, kind, as_of = reading.price, reading.ref, "live" if phase == "open" else "last", _fast_at(reading.read_at)
        prices[s] = price
        tiles.append({"symbol": s, "held": s in rows, "ref": ref, "points": line, "kind": kind, "as_of": as_of,
                      "served": served,
                      "cost": r.get("cost"), "weight": r.get("weight"), "alert": False,
                      **{k: r.get(k) for k in _ROW}})
    zones = _zones(ranking, prices)
    alerting = {a.get("symbol") for a in _marked(scans.get("alerts") or [], scans, phase, fast)
                if a.get("level") in ("action", "watch")}
    reviewed, reviews = daily.latest_review(days, day)
    morning_of = daily.latest_review(days, day, before_evening=True)[1]
    targets, met = _targets(days, day, ranking)
    morning = today.get("morning") or {}
    orders = {o["symbol"]: o for o in morning.get("guard") or []} if _same_ranking(morning, ranking) else {}
    stance = ranking.get("stance") or {}
    for t in tiles:
        s = t["symbol"]
        t["price"], t["zone"], t["alert"] = prices[s], zones.get(s), s in alerting
        pick, review = picks.get(s), reviews.get(s)
        t["action"] = pick.get("action") if pick else None
        t["buy_on"] = int(pick["buy_on"]) if pick and pick.get("buy_on") is not None else None
        t["entry_zone"] = rank.vnd_levels(pick["entry_zone"]) or None if pick and pick.get("entry_zone") else None
        slow_row = slow_rows.get(s, {})
        slow_price = (slow_row.get("price") if slow_own and slow_row.get("price") is not None
                      else slow_prices.get(s, t["price"]))
        t["stop"] = scan.stop_of(review, pick, slow_price)
        t["plan_stop"] = scan.stop_of(None, pick, slow_price)
        t["session_stop"] = scan.stop_of(morning_of.get(s), pick, slow_price)
        t["take_profit"] = (review or {}).get("take_profit")
        t["review"] = {"action": review["action"], "day": reviewed} if review and review.get("action") else None
        target = targets.get(s, 0.0) if targets is not None else None
        slow_row = slow_rows.get(s, {})
        share = slow_row.get("weight", t["weight"]) * 100 if slow_row.get("weight", t["weight"]) is not None \
            else (None if t["held"] else 0.0)
        due = scan.todo(pick, review, held=t["held"], share=share, target=target, met=met, planned=bool(stance),
                        cash=(slow_acc or acc).get("cash"), price=slow_price)
        # under the plan's own stop a buy is not to be followed, whatever stop is in force
        stopped = due == "buy" and (
            (None not in (slow_price, t["plan_stop"]) and slow_price <= t["plan_stop"])
            or (fast is not None and (s, "buy_under_stop") in fast.buys_held))
        if stopped:
            due = "wait"
        t["todo"] = due
        t["target"] = target / 100 if target is not None else None
        t["waiting_for"] = {"kind": "stop"} if stopped else _waiting_for(pick, stance, met) if due == "wait" else None
        order, side = orders.get(s), {"buy": "buy", "sell": "sell", "trim": "sell"}.get(due)
        t["order"] = ({"side": side, "shares": order["shares"]}
                      if order and order.get("side") == side and (order.get("shares") or 0) > 0 else None)
    return tiles


def _tcbs(now: datetime) -> dict:
    from tradingagents.dataflows.vendors import tcbs

    exp = tcbs.token_claims().get("exp")
    if isinstance(exp, bool) or not isinstance(exp, (int, float)):
        exp = None
    expired = bool(exp) and exp <= now.timestamp()
    return {"signed_in": tcbs.signed_in() and not expired,
            "expires_at": datetime.fromtimestamp(exp, tz=now.tzinfo).isoformat(timespec="minutes") if exp else None,
            "seconds_left": max(0, int(exp - now.timestamp())) if exp else None, "expired": expired}


def _marked(alerts: list[dict], scans: dict, phase: str, fast=None) -> list[dict]:
    """The day's alerts in the journal's order, each with whether it still holds in the session. Without the
    fast beat: raised by the latest scan (a journal without the scan's own list counts them all). With it:
    held by the beat, and the alerts the journal does not have yet are put in by their time."""
    if fast is None:
        held = scans.get("active")
        return [{**a, "active": phase == "open" and (held is None or f"{a['symbol']}:{a['kind']}:{a['level']}" in held)}
                for a in alerts]
    entries = list(alerts)
    written = {(a.get("symbol"), a.get("kind"), a.get("level")) for a in entries}
    pending = dict(fast.unwritten)
    for item in fast.alerts.values():
        pending.setdefault((item.symbol, item.kind, item.level), {
            "at": item.at, "level": item.level, "symbol": item.symbol, "kind": item.kind, "message": item.message})
    for key, entry in sorted(pending.items(), key=lambda pair: (_hanoi_at(pair[1]["at"]), pair[0])):
        if key not in written:
            at = _hm(_hanoi_at(entry["at"]))
            later = (i for i, a in enumerate(entries) if (a.get("at") or "") > at)
            entries.insert(next(later, len(entries)), {**entry, "at": at})
    result = []
    for a in entries:
        item = fast.alerts.get((a.get("symbol"), a.get("kind")))
        held = item is not None and item.level == a.get("level")
        result.append({**a, "active": phase == "open" and held, "holds": item.holds if item is not None else None})
    return result


def overview(config: dict, basket: str, loop, now: datetime, *, state: LoopState | None = None) -> dict:
    """The home screen: indices, plan, alerts, the account and a tile per listing, each with its time and kind."""
    day = now.date().isoformat()
    state = state if state is not None else (loop.state if loop is not None else None)
    fast = _today_fast(state, day)
    days = _recent(config, basket, day)
    today = dict(days).get(day, {})
    scans = today.get("scans") or {}
    evenings = _evenings(days, day)
    ranking = _ranking(config, basket)
    acc = account(config, basket, loop, now, state=state, days=days, ranking=ranking)
    slow_state = dataclasses.replace(state, fast=None) if state is not None else None
    slow_acc = account(config, basket, loop, now, state=slow_state, days=days, ranking=ranking)
    scan_health = scan_status(loop, now, state)
    phase = _phase(now, scan_health.get("no_session", False))
    closes = [(d, record) for d, record in evenings if _is_close(d, record, day, phase)]
    # signals about another ranking, or read before the close, are not this plan's
    last = closes[-1][1] if closes else {}
    last_rerank = (last.get("rerank") or []) if _same_ranking(last.get("plan") or {}, ranking) else []
    replan = [] if scans.get("ranked_on") and not _same_ranking(scans, ranking) else scans.get("replan") or []
    keys = ("source", "as_of", "capital", "stocks", "cash", "unrealized", "unrealized_pct", "day", "if_sold",
            "sell_costs", "complete", "book_error", "message", "ref_as_of")
    breadth = evenings[-1][1].get("breadth") if evenings else None
    return {"day": day, "now": now.isoformat(timespec="seconds"),
            "phase": phase, "price": _price_stamp(days, day, phase, fast=fast), "fills_today": len(executions.kept(today)),
            "indices": _indices(scans, closes, day, "live" if phase == "open" else "last", fast=fast, now=now),
            "breadth": breadth, "breadth_on": evenings[-1][0] if breadth else None,
            "width": scans.get("width"),
            "world": _latest(days, "morning", day).get("world") or [],
            "plan": _plan(ranking, evenings),
            "rerank": list(dict.fromkeys([*last_rerank, *replan])),
            "alerts": list(reversed(_marked(scans.get("alerts") or [], scans, phase, fast))),
            "flow_missing": scans.get("missing") if phase == "open" else None,
            "account": {k: acc.get(k) for k in keys},
            "tiles": _tiles(config, days, acc, ranking, day, phase, fast=fast, now=now, slow_acc=slow_acc),
            "scan": scan_health,
            "tcbs": _tcbs(now)}


def _last_collect(config: dict) -> dict | None:
    from tradingagents import collect

    path = collect.db_path(config)
    if not path.is_file():
        return None
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=0.5)
    try:
        row = conn.execute("SELECT day, at FROM collect_runs WHERE status = 'ok' "
                           "AND substr(COALESCE(detail, ''), 1, ?) != ? ORDER BY at DESC LIMIT 1",
                           (len(collect.ANALYSIS), collect.ANALYSIS)).fetchone()
    except sqlite3.Error:
        row = None
    finally:
        conn.close()
    return {"day": row[0], "at": row[1]} if row else None


def _docgraph(config: dict) -> dict:
    return {"configured": bool(config.get("docgraph_url")), "url": config.get("docgraph_url")}


def _phase(now: datetime, no_session: bool) -> str:
    """Where the day is: ``none`` (no session), ``before``, ``open`` or ``after``."""
    if no_session or now.weekday() >= 5:
        return "none"
    day = now.date().isoformat()
    if rank.session_closed(day, now):
        return "after"
    return "open" if rank.session_open(day, now) else "before"


def signature(config: dict, basket: str, loop, now: datetime) -> tuple:
    """What an open screen depends on, cheap enough to look at every second: it changes with a scan, the day,
    its phase, and a write to the basket's journal or rankings, whichever process made it."""
    day = now.date().isoformat()
    newest = 0
    journal_today = rank.journal_dir(config, basket) / f"{day}.json"
    mark = getattr(loop, "journal_mark", (None, None)) if loop is not None else (None, None)
    for path in (*rank.journal_dir(config, basket).glob("*.json"), *rank.rankings_dir(config).glob(f"{basket.upper()}_*.json")):
        with contextlib.suppress(OSError):          # moved away since it was listed
            mtime = path.stat().st_mtime_ns
            if path == journal_today and mark[0] is not None and (mark[1] is None or mtime == mark[1]):
                mtime = mark[0]
            newest = max(newest, mtime)
    state = loop.state if loop is not None else None
    fast = _today_fast(state, day)
    served = _fast_served(fast, now) if fast is not None else (frozenset(), frozenset())
    # one change of source, one change here: the beat's own counts of a served set would repeat ``served``
    scanned = getattr(loop, "slow_version", loop.version) if loop is not None else 0
    return (scanned, getattr(fast, "data_rev", 0), served, day,
            _phase(now, loop is not None and state.no_session == day), newest)


def _written(record: dict) -> datetime | None:
    """When a record was written, in Hanoi; one without an offset is this machine's local time."""
    written = record.get("written_at")
    return datetime.fromisoformat(written).astimezone(rank.HANOI) if written else None


def _is_close(day: str, record: dict, today: str, phase: str) -> bool:
    """Whether an evening record holds ``day``'s final close: a run before 15:00 or on a weekend does not."""
    if date.fromisoformat(day).weekday() >= 5 or (day == today and phase != "after"):
        return False
    written = _written(record)
    return written >= datetime.fromisoformat(f"{day}T15:00+07:00") if written else day < today


def _price_stamp(days: list[tuple[str, dict]], day: str, phase: str, *, fast=None) -> dict | None:
    """Which prices the screens hold and from when; ``at`` is a day for a close, else a scan's time."""
    closes = [d for d, record in _evenings(days, day) if _is_close(d, record, day, phase)]
    if closes and closes[-1] == day:
        return {"kind": "close", "at": day}
    if phase != "none":
        points = (dict(days).get(day, {}).get("scans") or {}).get("points") or []
        at = next((p["at"] for p in reversed(points) if p.get("prices")), None)
        if phase == "after" and fast is not None:
            readings = [_hanoi_at(r.read_at) for r in fast.readings.values()
                        if _hanoi_at(r.read_at).date().isoformat() == day and
                        _hanoi_at(r.read_at).time() < datetime.strptime("15:00", "%H:%M").time()]
            latest = max(readings, default=None)
            if latest is not None and (at is None or latest.strftime("%H:%M") > at):
                at = latest.strftime("%H:%M")
        if at:
            return {"kind": "last" if phase == "after" else "live", "at": at}
    return {"kind": "close", "at": closes[-1]} if closes else None


def _llm(config: dict) -> dict:
    return {"provider": config.get("llm_provider"), "deep": config.get("deep_think_llm"),
            "quick": config.get("quick_think_llm")}


def status(config: dict, loop, now: datetime, basket: str = "VN30", runner=None) -> dict:
    """What the shell and the status page read: the day, its phase and prices, the kill switch, the run,
    the scan loop, the TCBS sign-in, DocGraph and the last collection. Files and memory only."""
    day = now.date().isoformat()
    state = loop.state if loop is not None else None
    scan = scan_status(loop, now, state)
    fast = _today_fast(state, day)
    phase = _phase(now, scan.get("no_session", False))
    return {"day": day, "phase": phase, "price": _price_stamp(_recent(config, basket, day, keep=15), day, phase, fast=fast),
            "llm": _llm(config), "host": HOST,
            "kill": guard.killed(config), "run": runner.status() if runner is not None else None,
            "scan": scan, "tcbs": _tcbs(now), "docgraph": _docgraph(config), "collect": _last_collect(config)}


def collect_gate(loop, now: datetime, state: LoopState | None = None) -> tuple[bool, bool]:
    """Whether a collection may start now, and whether it must be told there is no session:
    a weekend or a holiday in market hours. ``state`` is the caller's snapshot of the loop's."""
    day = now.date().isoformat()
    if not rank.session_open(day, now):
        return True, False
    state = state or (loop.state if loop is not None else None)
    closed = _phase(now, getattr(state, "no_session", None) == day) == "none"
    return closed, closed


_REPORT_TIME = re.compile(r"_(\d{4}-\d{2}-\d{2})_(\d{2})-(\d{2})-(\d{2})(?:\.md)?$")
_LEANS = {"buy": "buy", "overweight": "buy", "hold": "hold", "underweight": "sell", "sell": "sell"}


def _local(stamp: str) -> datetime:
    """A time kept without an offset (the runner, the collection, a report's name) is this machine's."""
    return datetime.fromisoformat(stamp).astimezone(rank.HANOI)


def _symbol(ticker: str | None) -> str | None:
    return ticker.split(".")[0] if ticker else None


def _reports_of(config: dict, day: str) -> list[tuple[datetime, dict]]:
    """The reports made on ``day``, oldest first, each with the time in its name."""
    from tradingagents.ui import reports

    found = []
    for r in reports.list_reports(config):
        m = _REPORT_TIME.search(r["name"])
        at = _local(f"{m[1]}T{m[2]}:{m[3]}:{m[4]}") if m else None
        if at and at.date().isoformat() == day:
            found.append((at, r))
    return sorted(found, key=lambda item: item[0])


def _rating(config: dict, name: str) -> str | None:
    """The final rating in an analysis's header; None when it cannot be read or is none of the ratings."""
    from tradingagents.memory.docgraph import _REPORT_HEADER

    try:
        with (Path(config["final_reports_dir"]).expanduser() / name).open(encoding="utf-8") as f:
            head = f.read(2000)
    except (OSError, UnicodeError):
        return None
    rating = next((v for k, v in _REPORT_HEADER.findall(head) if k == "Rating"), "").strip().strip("*").strip()
    return rating if rating.lower() in _LEANS else None


def _analyses(config: dict, reports_today: list[tuple[datetime, dict]]) -> dict:
    """Each listing's newest analysis of the day, and how many lean each way."""
    newest = {r["ticker"]: (at, r["name"]) for at, r in reports_today if r["type"] == "research" and not r["is_dir"]}
    rows = [{"symbol": _symbol(ticker), "at": _hm(at), "rating": _rating(config, name), "report": name}
            for ticker, (at, name) in sorted(newest.items())]
    leans = [_LEANS[r["rating"].lower()] if r["rating"] else "unknown" for r in rows]
    return {"rows": rows, **{k: leans.count(k) for k in ("buy", "hold", "sell", "unknown")}}


def _collected(config: dict, day: str) -> list[tuple[datetime, str]]:
    """When each listing of the collections run on ``day`` was written, with the listing."""
    from tradingagents import collect

    path = collect.db_path(config)
    if not path.is_file():
        return []
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=0.5)
    try:
        # ``at`` is this machine's time: a day of margin, then told apart in Hanoi
        # a put-through record holds a floor, not a listing
        rows = conn.execute("SELECT at, symbol FROM collect_runs WHERE status = 'ok' AND kind != 'put_through' "
                            "AND substr(COALESCE(detail, ''), 1, ?) != ? AND at >= date(?, '-1 day')",
                            (len(collect.ANALYSIS), collect.ANALYSIS, day)).fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        conn.close()
    return [(at, symbol) for at, symbol in ((_local(a), s) for a, s in rows) if at.date().isoformat() == day]


def _activity(config: dict, history: list[dict], reports_today: list[tuple[datetime, dict]], scans: dict,
              day: str, phase: str, fast=None) -> list[dict]:
    """What happened on ``day``, newest first. A run from the page shows once: not again as the report
    it wrote or the collection it made. A failed ranking writes its debate report without naming it as its
    report, only in its error: that one is not shown either."""
    events: list[tuple[str, dict]] = []     # (HH:MM:SS to sort by, item)

    def add(at: datetime, kind: str, **more) -> None:
        if at.date().isoformat() == day:
            events.append((at.strftime("%H:%M:%S"), {"at": _hm(at), "kind": kind, **more}))

    windows = []
    for run in history:
        began, ended = _local(run["began"]), _local(run["ended"]) if run["ended"] else None
        what = {"command": run["command"], "symbol": _symbol(run["ticker"])}
        if run["command"] == "collect":
            windows.append((began, ended))
        if ended and run["status"] == "error":
            add(ended, "run_error", **what, error=run["error"])
        elif ended:
            add(ended, "run_done", **what, rating=run["rating"], report=run["report"])
        add(began, "run_start", **what)
    own = {run["report"] for run in history}
    failed_rankings = [run["error"] or "" for run in history if run["command"] == "rank" and run["status"] == "error"]
    for at, r in reports_today:
        if r["name"] not in own and not any(r["name"] in error for error in failed_rankings):
            add(at, "report", type=r["type"], symbol=_symbol(r["ticker"]), report=r["name"])
    # one line for the collections run elsewhere, at the last of them
    elsewhere = [(at, s) for at, s in _collected(config, day)
                 if not any(began <= at and (ended is None or at <= ended) for began, ended in windows)]
    if elsewhere:
        add(max(at for at, _ in elsewhere), "collect", symbols=len({s for _, s in elsewhere}))
    events += [(a["at"], {"at": a["at"], "kind": "alert", "alert": a})
               for a in _marked(scans.get("alerts") or [], scans, phase, fast)]
    return [item for _, item in sorted(events, key=lambda e: e[0], reverse=True)]


def tasks(config: dict, basket: str, loop, now: datetime, runner=None) -> dict:
    """The tasks screen: the state of each of the eight tasks, the day's activity and its analyses."""
    day = now.date().isoformat()
    state = loop.state if loop is not None else None
    fast = _today_fast(state, day)
    scan = scan_status(loop, now, state)
    phase = _phase(now, scan.get("no_session", False))
    tcbs = _tcbs(now)
    history = runner.history if runner is not None else []
    allowed = collect_gate(loop, now, state)[0]
    last_collect = _last_collect(config)

    def task(task_id: str, state_: str, at: datetime | None = None, error: str | None = None, **more) -> dict:
        return {"id": task_id, "state": state_, "at": at.isoformat(timespec="seconds") if at else None,
                "error": error or None, **more}

    def command(task_id: str) -> dict:
        mine = [r for r in history if r["command"] == task_id]
        last = mine[-1] if mine else {}
        running = last.get("status") == "running"
        if runner is None:
            state_ = "off"
        elif running:
            state_ = "running"
        elif task_id in ("morning", "evening", "rank") and not tcbs["signed_in"]:
            state_ = "blocked"
        else:
            state_ = "waiting" if task_id == "collect" and not allowed else "ready"
        at = _local(last["began"] if running else last["ended"]) if last else None
        if task_id == "collect" and not running and last_collect:
            at = _local(last_collect["at"])
        error = last.get("error")
        # a collection made since, from here or elsewhere, has overtaken the failed run
        if task_id == "collect" and error and last_collect and _local(last_collect["at"]) > _local(last["ended"]):
            error = None
        more = {"symbol": _symbol(last.get("ticker"))} if task_id == "research" else {}
        return task(task_id, state_, at, error, **more)

    if not scan["running"]:
        scan_state = "off"
    elif (scan["red"] and scan["in_session"]) or not tcbs["signed_in"]:
        scan_state = "blocked"
    else:
        scan_state = "running" if scan["in_session"] else "ready"
    expires = datetime.fromisoformat(tcbs["expires_at"]) if tcbs["expires_at"] else None
    docgraph = _docgraph(config)
    scans = daily.read_day(config, basket, day).get("scans") or {}
    reports_today = _reports_of(config, day)
    return {
        "tasks": [
            task("scan", scan_state, state.last_ok if state else None, scan.get("error"), phase=phase,
                 last_ok=scan.get("last_ok"), failures=scan.get("failures", 0)),
            *(command(c) for c in ("morning", "evening", "collect", "research", "rank")),
            task("tcbs", "ready" if tcbs["signed_in"] else "blocked", expires, expired=tcbs["expired"]),
            task("docgraph", "ready" if docgraph["configured"] else "off"),
        ],
        "activity": _activity(config, history, reports_today, scans, day, phase, fast),
        "analyses": _analyses(config, reports_today),
        "rounds": {"debate": config.get("max_debate_rounds", 1), "risk": config.get("max_risk_discuss_rounds", 1)},
        "collect_allowed": allowed,
    }


def _candle(points: list, t: str) -> dict:
    """One candle from ``[time, price]`` points (no volume is known for them)."""
    prices = [p[1] for p in points]
    return {"t": t, "o": prices[0], "h": max(prices), "l": min(prices), "c": prices[-1], "v": 0.0}


def chart(config: dict, basket: str, symbol: str, loop, now: datetime, tf: str = "day",
          days: int | None = None, *, state: LoopState | None = None) -> dict | None:
    """Everything the chart of one listing draws: daily candles from ``market.db``, today's line (scan
    points, else the collected minutes), the plan's levels, real and paper trades and the day's alerts.
    A listing neither held nor in the latest ranking has no levels and nothing of the plan, and is
    ``None`` without candles. Only ``tf="day"`` is built."""
    from tradingagents import collect

    symbol = symbol.upper()
    day = now.date().isoformat()
    recent = _recent(config, basket, day)
    ranking = _ranking(config, basket)
    state = state if state is not None else (loop.state if loop is not None else None)
    fast = _today_fast(state, day)
    acc = account(config, basket, loop, now, state=state, days=recent, ranking=ranking)
    slow_state = dataclasses.replace(state, fast=None) if state is not None else None
    slow_acc = account(config, basket, loop, now, state=slow_state, days=recent, ranking=ranking)
    row = next((r for r in acc.get("rows") or [] if r["symbol"] == symbol), None)
    bars = collect.daily_bars(collect.db_path(config), [symbol])
    outside = row is None and symbol not in {p["symbol"] for p in ranking.get("picks") or []}
    if outside and not bars:
        return None
    scans = dict(recent).get(day, {}).get("scans") or {}
    phase = _phase(now, getattr(state, "no_session", None) == day)
    tile = next(t for t in _tiles(config, recent, acc, ranking, day, phase, symbol if outside else None,
                                  fast=fast, now=now, slow_acc=slow_acc)
                if t["symbol"] == symbol)
    del tile["points"]
    if outside:     # an old review of it may be on record
        tile.update(dict.fromkeys(("stop", "plan_stop", "session_stop", "take_profit", "review", "target")))
    pick = next((p for p in ranking.get("picks") or [] if p["symbol"] == symbol), None)

    # Prefer bars_1m for today when collect has already run (spec 4b / section 8).
    bars_today, bars_day = _bars(config, [symbol], day)
    scan_line = [[p["at"], p["prices"][symbol]] for p in scans.get("points") or [] if symbol in (p.get("prices") or {})]
    if bars_day == day and bars_today.get(symbol):
        line, source = bars_today[symbol], "bars"
    elif scan_line:
        line, source = scan_line, "scan"
    else:
        line, source = [], "scan"
    fast_reading = _fast_reading(fast, symbol, phase)
    candle_line = [*line, [_fast_at(fast_reading.read_at)[11:16], fast_reading.price]] if fast_reading else line
    if not candle_line and tile.get("price") is not None and phase == "open" and \
            (fast_reading is not None or tile.get("kind") in ("live", "last")):
        candle_line = [[_hm(now), tile["price"]]]
    today = {"candle": _candle(candle_line, day), "points": scan_line, "source": source} if candle_line else None
    if today:
        candle, price = today["candle"], tile.get("price")
        scan_prices = [point[1] for point in scan_line]
        if scan_prices:
            candle.update(h=max(candle["h"], *scan_prices), l=min(candle["l"], *scan_prices))
        if fast is not None and symbol in fast.range:
            low, high = fast.range[symbol]
            candle.update(h=max(candle["h"], high), l=min(candle["l"], low))
        if price is not None:
            candle.update(c=price, h=max(candle["h"], price), l=min(candle["l"], price))

    candles = [{"t": b["day"], "o": b["open"], "h": b["high"], "l": b["low"], "c": b["close"], "v": b["volume"]}
               for b in bars if not (today and b["day"] == day)]
    if days:
        candles = candles[-days:]

    levels = {"entry_zone": tile["zone"], "stop": tile["stop"], "take_profit": tile["take_profit"],
              "cost": tile["cost"]}

    real = []
    for d, body in recent[-120:]:
        for m in executions.kept(body):
            if (m.get("symbol") or "").upper() != symbol:
                continue
            at = m.get("time") or ""
            real.append({"day": at[:10] or d, "time": at[11:16], "side": "buy" if m["side"] == "O" else m["side"],
                         "price": m["price"], "shares": m["shares"], "odd": m["side"] == "O"})
    held_paper = paper.load(config, basket) or {}
    sim = [{"day": t["day"], "time": t.get("time") or "", "side": t["side"], "price": t["price"], "shares": t["shares"]}
           for t in held_paper.get("trades") or [] if (t.get("symbol") or "").upper() == symbol]

    alerts = [{k: a.get(k) for k in ("at", "level", "kind", "message", "active", "holds")}
              for a in _marked([a for a in scans.get("alerts") or [] if a.get("symbol") == symbol], scans, phase, fast)
              if a.get("symbol") == symbol]
    last = candles[-1]["t"] if candles else None
    return {"symbol": symbol, "tf": tf, "day": day, "now": now.isoformat(timespec="seconds"), "tile": tile,
            "plan_reason": (pick or {}).get("reason") or None, "candles": candles, "today": today, "levels": levels,
            "real_trades": real, "paper_trades": sim, "alerts": alerts, "held": row is not None,
            "as_of": day if today else last, "kind": tile["kind"]}
