"""The results screen: loads prices, runs ``measure`` over the records, puts the figures into words and
keeps the outcome in one file. It reads the rankings, the journal and the memory log and changes none of
them; its file is derived and can be deleted at any time."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from statistics import mean
from typing import Annotated

import pandas as pd
from pydantic import (
    AfterValidator,
    BaseModel,
    Field,
    StrictFloat,
    StrictInt,
    StrictStr,
    ValidationError,
)

from tradingagents import collect, rank
from tradingagents.agents.rating import RATINGS_5_TIER
from tradingagents.dataflows.files import write_json
from tradingagents.ui import measure
from tradingagents.ui.measure import HORIZONS, MIN_WINDOWS

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
PACE_SECONDS = 1.2           # between two price requests
ETF = "E1VFVN30"
SHORT, LONG = HORIZONS
UPCOMING = 6                 # results to come that are listed
RUNNING = "Đang tính kết quả."
BUSY = "Đang có lệnh khác chạy. Tính lại khi lệnh đó xong."
FAILED = "Không tính được kết quả. Chi tiết nằm trong log của máy chủ."


class Unavailable(Exception):
    """Nothing can be measured; the message is shown to the user."""


def path(config: dict, basket: str) -> Path:
    return Path(config["results_dir"]).expanduser() / "results" / f"{basket.upper()}.json"


# --- the records ----------------------------------------------------------------------------------

def _iso_day(text: str) -> str:
    if date.fromisoformat(text).isoformat() != text:        # days are compared as text
        raise ValueError("not yyyy-mm-dd")
    return text


def _iso_time(text: str) -> str:
    datetime.fromisoformat(text)
    return text


Day = Annotated[StrictStr, AfterValidator(_iso_day)]
Amount = Annotated[StrictFloat, Field(ge=0, allow_inf_nan=False)]


# What ``measure`` reads of a record, and nothing more.
class _Pick(BaseModel):
    rank: StrictInt
    symbol: StrictStr
    weight_pct: Amount
    buy_on: int | None = None


class _Ranking(BaseModel):
    as_of: Day
    basket: list[StrictStr]
    picks: list[_Pick]
    stance: rank.MarketStance | None = None
    lesson: StrictStr | None = None


class _Position(BaseModel):
    symbol: StrictStr
    action: StrictStr | None = None
    stop: Amount | None = None


class _Review(BaseModel):
    positions: list[_Position] | None = None


class _Part(BaseModel):
    written_at: Annotated[StrictStr, AfterValidator(_iso_time)] | None = None
    holdings_review: _Review | None = None
    breadth: dict[str, StrictFloat | None] | None = None


class _JournalDay(BaseModel):
    morning: _Part | None = None
    evening: _Part | None = None
    morning_runs: list[_Part] | None = None
    evening_runs: list[_Part] | None = None


class _Call(BaseModel):
    date: Day


def _read(file: Path, model: type[BaseModel], skipped: list[str]) -> dict | None:
    """The record as written once it fits ``model``; None, and its name in ``skipped``, when it does not."""
    try:
        body = json.loads(file.read_text(encoding="utf-8"))
        model.model_validate(body)
        return body
    except (OSError, ValueError) as exc:        # pydantic's and json's errors are ValueErrors
        logger.warning("Results: %s skipped: %s", file.name, exc)
        skipped.append(file.name)
        return None


def _rankings(config: dict, basket: str, skipped: list[str]) -> list[tuple[Path, dict]]:
    """The usable rankings, in ``rank.load_rankings``' order."""
    files = sorted(rank.rankings_dir(config).glob(f"{basket.upper()}_*.json"))
    found = [(f, r) for f in files if (r := _read(f, _Ranking, skipped)) is not None]
    return sorted(found, key=lambda pr: (pr[1]["as_of"], pr[0].stat().st_mtime))


def _journal(config: dict, basket: str, skipped: list[str]) -> list[tuple[str, dict]]:
    """The usable journal days, oldest first."""
    out = []
    for file in sorted(rank.journal_dir(config, basket).glob("*.json")):
        try:
            _iso_day(file.stem)
        except ValueError:
            skipped.append(file.name)
            continue
        if (body := _read(file, _JournalDay, skipped)) is not None:
            out.append((file.stem, body))
    return out


def _calls(config: dict, skipped: list[str]) -> list[dict]:
    """The memory log's entries on Vietnamese listings."""
    from tradingagents.memory import TradingMemoryLog

    file = Path(config.get("memory_log_path") or "").expanduser()
    if not file.is_file():                      # opening the log would make its folder
        return []
    out = []
    try:
        for entry in TradingMemoryLog(config).load_entries():
            if entry["ticker"].upper().endswith(".VN"):
                try:
                    _Call.model_validate(entry)
                    out.append(entry)
                except ValidationError as exc:
                    logger.warning("Results: an entry of %s skipped: %s", file.name, exc)
                    if file.name not in skipped:
                        skipped.append(file.name)
    except (OSError, ValueError) as exc:
        logger.warning("Results: %s skipped: %s", file.name, exc)
        skipped.append(file.name)
    return out


def _symbols(rankings: list[tuple[Path, dict]], days: list[tuple[str, dict]], calls: list[dict]) -> set[str]:
    """Every listing a question asks about."""
    out = {s for _, r in rankings for s in [*r["basket"], *(p["symbol"] for p in r["picks"])]}
    for _, _, positions in measure._reviews(days):
        out |= set(positions)
    return out | {e["ticker"].upper().removesuffix(".VN") for e in calls if e["rating"] in RATINGS_5_TIER}


# --- the prices -----------------------------------------------------------------------------------

# Both walk one key from its end: the primary keys (symbol, day, seq) and (symbol, ts).
TAPE_CLOSE = "SELECT price FROM ticks WHERE symbol = ? AND day = ? AND price > 0 ORDER BY seq DESC LIMIT 1"
BAR_CLOSE = "SELECT close FROM bars_1m WHERE symbol = ? AND ts > ? AND ts < ? || '~' AND close > 0 ORDER BY ts DESC LIMIT 1"


def _closed(bars: pd.DataFrame | None, now: datetime) -> pd.DataFrame | None:
    """The final closes among ``bars``, those without a price left out; None when there are none."""
    bars = rank.closed_bars(bars, now.date().isoformat(), now)
    if bars is None or bars.empty:
        return None
    bars = bars.loc[bars["Close"] > 0, ["Date", "Close"]].reset_index(drop=True)
    return None if bars.empty else bars


def _collected(config: dict, bars: dict[str, pd.DataFrame]) -> dict[str, dict[str, float]]:
    """Each listing's close as it was seen on each day of its bars, VND: the last match of the day's
    tape, which is never rewritten, else the last minute bar, which may have been restated since."""
    db = collect.db_path(config)
    if not db.is_file():
        return {}
    out: dict[str, dict[str, float]] = {}
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
        for symbol, frame in bars.items():
            for day in frame["Date"].dt.strftime("%Y-%m-%d"):
                row = (con.execute(TAPE_CLOSE, (symbol, day)).fetchone()
                       or con.execute(BAR_CLOSE, (symbol, day, day)).fetchone())
                if row:
                    out.setdefault(symbol, {})[day] = row[0]
    return out


def load_prices(config: dict, symbols: list[str], start: str, now: datetime, fetch: Callable | None = None,
                pace: float = PACE_SECONDS) -> tuple[measure.Prices, list[str]]:
    """The closes known at ``now`` of the ETF and the listings, in VND, and the listings without any.
    ``fetch(code, start, end)`` gives daily bars in thousand VND, vnstock's by default."""
    from tradingagents.dataflows.vendors import vnstock_source

    fetch = fetch or vnstock_source.fetch_bars
    wanted = sorted(set(symbols))
    frames: dict[str, pd.DataFrame] = {}
    for i, code in enumerate([ETF, *(s for s in wanted if s != ETF)]):
        if i:
            time.sleep(pace)
        try:
            frame = _closed(fetch(code, start, now.date().isoformat()), now)
        except Exception as exc:  # noqa: BLE001 — a listing without prices is named, the rest goes on
            logger.warning("Results: no prices of %s: %s", code, exc)
            frame = None
        if frame is not None:
            frames[code] = frame.assign(Close=frame["Close"] * 1000)
        elif code == ETF:
            raise Unavailable("Không tải được giá ETF VN30.")
    bars = {s: frames[s] for s in wanted if s in frames}
    if wanted and not bars:                     # an outage: the last result is worth more than an empty one
        raise Unavailable("Không tải được giá mã nào.")
    prices = measure.Prices(bars, frames[ETF].set_index("Date")["Close"], _collected(config, bars))
    return prices, [s for s in wanted if s not in bars]


def _index_closes(rankings: list[tuple[Path, dict]], start: str, now: datetime,
                  load: Callable | None) -> dict[str, pd.DataFrame]:
    """The closes of the indices the plans' rules name; one that cannot be read is left out, and the
    tranches that need it come out unchecked."""
    from tradingagents.dataflows.vendors import vnstock_source

    # not rank._index_bars: it reads 420 days back, and an older plan would lose its triggers
    load = load or (lambda code, day: vnstock_source.fetch_bars(code, start, day, kind="index"))
    stances = [rank.MarketStance.model_validate(r["stance"]) for _, r in rankings if r.get("stance")]
    out = {}
    for code in sorted({rule.index for s in stances for rule in [s.reduce_rule, *(t.rule for t in s.tranches)] if rule}):
        try:
            bars = _closed(load(code, now.date().isoformat()), now)
        except Exception as exc:  # noqa: BLE001 — its tranches stay unchecked
            logger.warning("Results: index %s unavailable: %s", code, exc)
            continue
        if bars is not None:
            out[code] = bars
    return out


# --- the figures ----------------------------------------------------------------------------------

ADVICE_SIDES = {"add": 1, "hold": 0, "trim": -1, "sell": -1}
RATING_SIDES = dict(zip(RATINGS_5_TIER, (1, 1, 0, -1, -1), strict=True))


def _mean(values: list[float]) -> float | None:
    return mean(values) if values else None


def _tenths(x: float) -> float:
    """A fraction in points of a percent, as shown: words and levels follow the figure on the screen."""
    return round(x * 100, 1)


def _summary(items: list[tuple[str, str, float]], hits_of: int | None = None) -> dict:
    """``(start, end, value)`` of each case measured, a value above 0 speaking for the AI. ``hits_of``: how
    many cases the hits are shown out of, for a question told by its hits."""
    values, separate = [v for _, _, v in items], measure.windows(items)
    average, good, level = _mean(values), sum(v > 0 for v in values), measure.level(separate)
    # The level weighs windows, the screen shows the plain cases: a verdict they do not both give is none.
    side = {"useful": 1, "useless": -1}.get(level)
    if side and (_tenths(average) * side <= 0 or (hits_of is not None and (2 * good - hits_of) * side <= 0)):
        level = "few"
    return {"mean": average, "good": good, "measured": len(values) if hits_of is None else hits_of,
            "windows": len(separate), "level": level}


def _picks(rows: list[dict]) -> dict:
    def over(key: str) -> dict:
        return _summary([(r["start"], r[key]["end"], r[key]["diff"]) for r in rows if r[key]["diff"] is not None])

    return {"h5": over(f"h{SHORT}"), "h20": over(f"h{LONG}"), "rows": rows}


def _tranches(rows: list[dict]) -> dict:
    known = [r for r in rows if r["diff"] is not None]
    falls, rises = ([r["diff"] for r in known if r["all_in"] < 0], [r["diff"] for r in known if r["all_in"] > 0])
    return {**_summary([(r["start"], r["end"], r["diff"]) for r in known]),
            "saved": {"mean": _mean(falls), "count": len(falls)},
            "given_up": {"mean": _mean(rises), "count": len(rises)}, "rows": rows}


def _stops(rows: list[dict]) -> dict:
    """``mean`` is the price's own change after the break: below 0, the stops were right."""
    after5 = [b["r5"] for b in rows if b["r5"] is not None]
    after20 = [b["r20"] for b in rows if b["r20"] is not None]
    return {**_summary([(b["day"], b["end20"], -b["r20"]) for b in rows if b["r20"] is not None],
                       hits_of=sum(r != 0 for r in after20)), "mean": _mean(after20),
            "lower5": sum(r < 0 for r in after5), "measured5": len(after5), "mean5": _mean(after5), "rows": rows}


def _graded(lots: dict[str, list[dict]], sides: dict[str, int], ordered: bool = False) -> dict:
    """The groups of advice or ratings, and the summary of those that say to buy or to sell. ``ordered``:
    say of each group whether it did worse than the better one before it, as it should."""
    groups, better, graded = [], None, []
    for key, side in sides.items():
        known = [lot for lot in lots[key] if lot["diff"] is not None]
        diffs = [lot["diff"] for lot in known]
        group = {"key": key, "side": side, "count": len(known), "beat": sum(d > 0 for d in diffs), "mean": _mean(diffs),
                 "right": sum(d * side > 0 for d in diffs) if side and known else None, "order": None, "lots": lots[key]}
        if side:
            graded += [(lot["start"], lot["end"], lot["diff"] * side) for lot in known]
        if ordered:
            if not known:
                group["order"] = "Chưa có lượt"
            elif better is None:
                group["order"] = "Phải cao nhất"
            else:
                gap = _tenths(group["mean"]) - _tenths(better["mean"])
                group["order"] = (f"Ngược, cao hơn {better['key']}" if gap > 0 else f"Ngang {better['key']}" if gap == 0
                                  else "Đúng thứ tự")
        if known:
            better = group
        groups.append(group)
    summary, known = _summary(graded, hits_of=len(graded)), [g for g in groups if g["count"]]
    # Useful ratings rank: not when the best one present did no better than the worst.
    if (ordered and summary["level"] == "useful" and len(known) > 1
            and _tenths(known[0]["mean"]) <= _tenths(known[-1]["mean"])):
        summary["level"] = "few"
    return {**summary, "groups": groups}


# --- the wording ----------------------------------------------------------------------------------

NAMES = {"picks": "mã được chọn", "tranches": "mua theo đợt", "stops": "cắt lỗ",
         "advice": "lời khuyên cho mã đang giữ", "ratings": "kết luận từng mã"}
NOT_DUE = "Chưa có lượt nào tới hạn."


def _dm(day: str) -> str:
    return f"{day[8:10]}/{day[5:7]}"


def _points(x: float) -> str:
    return f"{abs(_tenths(x)):.1f}".replace(".", ",")


def _signed(x: float) -> str:
    return ("+" if _tenths(x) > 0 else "−" if _tenths(x) < 0 else "") + _points(x) + " điểm %"


def _upper(text: str) -> str:
    return text[:1].upper() + text[1:]


def _than(x: float, sessions: int) -> str:
    """"hơn 0,2 điểm % sau 20 phiên"."""
    side = "hơn" if _tenths(x) > 0 else "kém"
    return f"{side} {_points(x)} điểm % sau {sessions} phiên" if _tenths(x) else f"ngang ETF VN30 sau {sessions} phiên"


def _waits(row: dict, missing: set[str]) -> bool:
    """Whether the ranking will be measured by itself: one without picks, or with a pick without prices, never is."""
    return bool(row["rows"]) and not missing & {p["symbol"] for p in row["rows"]}


def _picks_answer(picks: dict, missing: set[str]) -> str:
    short, long, rows = picks["h5"], picks["h20"], picks["rows"]
    if long["measured"]:
        said = _upper(_than(long["mean"], LONG))
        if short["mean"] is not None and _tenths(long["mean"]) * _tenths(short["mean"]) < 0:
            return f"{said}, nhưng {_than(short['mean'], SHORT)}."
        return f"{said}, {long['good']}/{long['measured']} bản hơn."
    if short["measured"]:
        return f"{_upper(_than(short['mean'], SHORT))}, chưa bản nào đủ {LONG} phiên."
    if not rows:
        return "Chưa có bản xếp hạng nào."
    return _waiting([(r["as_of"], r["h20"]["done"]) for r in rows if _waits(r, missing)])


def _waiting(rankings: list[tuple[str, int]]) -> str:
    """The newest ranking still waiting among ``(as_of, sessions done)``."""
    day, done = next(((d, n) for d, n in rankings if n < LONG), (None, 0))
    return f"Bản {_dm(day)} đang chờ, mới qua {done} phiên." if day else "Chưa đo được bản nào."


def _tranches_answer(tranches: dict, waiting: set[str]) -> str:
    """``waiting``: the ids of the rankings whose picks all have prices."""
    if not tranches["measured"]:
        rows = [r for r in tranches["rows"] if r["reason"] is None]
        if rows:
            return _waiting([(r["as_of"], r["done"]) for r in rows if r["id"] in waiting])
        return "Chưa bản nào có kế hoạch theo đợt." if tranches["rows"] else "Chưa có bản xếp hạng nào."
    said = []
    for key, more, less, market in (("saved", "đỡ lỗ", "lỗ thêm", "giảm"), ("given_up", "lãi thêm", "bớt lãi", "tăng")):
        diff = tranches[key]["mean"]
        if diff is not None:
            what = more if _tenths(diff) > 0 else less if _tenths(diff) < 0 else "không khác"
            said.append(f"{what} khi các mã {market} giá")
    if said:
        return _upper(", ".join(said)) + "."
    diff = tranches["mean"]
    if not _tenths(diff):
        return "Không khác mua hết ngay từ đầu."
    return f"{'Hơn' if diff > 0 else 'Kém'} {_points(diff)} điểm % so với mua hết ngay từ đầu."


def _stops_answer(stops: dict) -> str:
    if not stops["rows"]:
        return "Chưa có lần nào thủng mức cắt lỗ."
    if stops["mean"] is None:
        return NOT_DUE
    right, wrong = stops["good"], stops["measured"] - stops["good"]
    if not stops["measured"]:
        return f"Sau {LONG} phiên, giá bằng lúc thủng."
    if right == wrong:
        return "Một nửa cắt đúng, một nửa bán hụt."
    return "Phần lớn các lần, giá " + ("còn giảm tiếp" if right > wrong else "hồi lại") + " sau khi thủng."


def _advice_answer(advice: dict) -> str:
    if not advice["measured"]:
        return "Mới có lượt Giữ, không chấm đúng hay sai." if any(g["count"] for g in advice["groups"]) else NOT_DUE
    said = []
    for side, name in ((-1, "bán"), (1, "mua thêm")):
        groups = [g for g in advice["groups"] if g["side"] == side and g["count"]]
        if groups:
            said.append(f"{name} đúng {sum(g['right'] for g in groups)}/{sum(g['count'] for g in groups)} lượt")
    return "Lời khuyên " + ", ".join(said) + "."


def _ratings_answer(ratings: dict) -> str:
    known = [g for g in ratings["groups"] if g["count"]]
    if not known:
        return NOT_DUE
    best, worst = known[0], known[-1]
    if best is worst:
        return f"Mới có lượt {best['key']}, chưa so được thứ tự."
    top, bottom = _tenths(best["mean"]), _tenths(worst["mean"])
    if bottom > top:
        return f"Thứ tự bị ngược: mã {worst['key']} lại hơn mã {best['key']}."
    steps = [(a["key"], b["key"], _tenths(b["mean"]) - _tenths(a["mean"])) for a, b in pairwise(known)]
    for better, group, gap in steps:
        if gap > 0:
            return f"Thứ tự chưa đúng: {better} đang kém hơn {group}."
    for better, group, gap in steps:
        if gap == 0:
            return f"Chưa rõ thứ tự: {group} ngang {better}."
    if top > 0 > bottom:
        return "Đúng thứ tự: kết luận càng tốt thì mã càng hơn VN30."
    good, measured = ratings["good"], ratings["measured"]
    return f"Đúng thứ tự, {'và' if good * 2 > measured else 'nhưng mới'} đúng {good}/{measured} lượt."


def _questions(picks: dict, tranches: dict, stops: dict, advice: dict, ratings: dict, missing: set[str]) -> list[dict]:
    """The summary's five lines."""
    def versions(s: dict) -> tuple[str, str]:
        return _signed(s["mean"]), f"{s['measured']} bản, {s['windows']} đợt tách biệt"

    def graded(s: dict) -> tuple[str, str]:
        return (f"{s['good']}/{s['measured']} đúng",
                f"{s['measured']} lượt mua, bán trong {sum(g['count'] for g in s['groups'])} lượt")

    def broken(s: dict) -> tuple[str, str]:
        settled = sum(b["r20"] is not None for b in s["rows"])
        unchanged = settled - s["measured"]
        return (f"{s['good']}/{s['measured']} cắt đúng" if s["measured"] else "—",
                f"{settled} lần, " + (f"{unchanged} lần không đổi" if unchanged else f"sau {LONG} phiên"))

    waiting = {r["id"] for r in picks["rows"] if _waits(r, missing)}
    lines = {"picks": (picks["h20"], _picks_answer(picks, missing), versions),
             "tranches": (tranches, _tranches_answer(tranches, waiting), versions),
             "stops": (stops, _stops_answer(stops), broken),
             "advice": (advice, _advice_answer(advice), graded),
             "ratings": (ratings, _ratings_answer(ratings), graded)}
    out = []
    for key, (summary, answer, figures) in lines.items():
        value, count = figures(summary) if summary["level"] != "none" else ("—", "0 bản" if key in ("picks", "tranches") else "0 lượt")
        out.append({"id": key, "answer": answer, "value": value, "count": count, "level": summary["level"]})
    return out


def _headline(levels: dict[str, str], rows: list[dict], first: str | None, any_figure: bool,
              scarce: bool = True) -> tuple[str, str]:
    """The title and the line under it. ``first``: the day the first result is expected; ``scarce``:
    no question that has figures has windows enough."""
    useful, useless = ([NAMES[k] for k, v in levels.items() if v == wanted] for wanted in ("useful", "useless"))

    def names(group: list[str]) -> str:
        return " và ".join(filter(None, [", ".join(group[:-1]), group[-1]]))

    concluded = len(useful) + len(useless)
    if concluded:
        title = (f"{names(useful)} của AI đáng tin" + (f", {names(useless)} thì không" if useless else "") if useful
                 else f"{names(useless)} của AI không đáng tin")
        if concluded == len(levels):
            return _upper(title), "Cả 5 câu đã đủ bằng chứng."
        left = {1: "Một", 2: "Hai", 3: "Ba", 4: "Bốn"}[len(levels) - concluded]
        return _upper(title), f"{concluded} trong 5 câu đã đủ bằng chứng. {left} câu còn lại vẫn cần thêm lượt đo."
    if any_figure:
        measured = sum(v != "none" for v in levels.values())
        few = "còn ít lượt đo" if scarce else "chưa đủ rõ để kết luận"
        have = "Cả 5 câu" if measured == len(levels) else f"{measured} trong 5 câu"
        lead = f"{have} đã có số nhưng {few}." if measured else f"Mới có số sau {SHORT} phiên."
        return ("Chưa đủ bằng chứng để biết AI có đáng tin không",
                f"{lead} Chưa có lý do để tin kế hoạch hơn, hay kém hơn, trước đây.")
    if not rows:
        sub = "Chưa có bản xếp hạng nào."
    elif len(rows) == 1:
        sub = f"Mới có một bản xếp hạng, ngày {_dm(rows[0]['as_of'])}."
    else:
        sub = f"Đã có {len(rows)} bản xếp hạng, mới nhất ngày {_dm(rows[0]['as_of'])}."
    if first:                                   # not "today": the text is read on later days too
        sub += f" Kết quả đầu tiên dự kiến có sau khi đóng cửa ngày {_dm(first)}."
    return "Chưa có kết quả nào để biết AI đúng hay sai", sub


def _sessions_after(day: str, n: int) -> str:
    """The ``n``-th session after ``day``, Monday to Friday but for 1 January.
    shortcut: other holidays (Tết) are not known, so a date may come early; use an exchange calendar if that matters."""
    at = date.fromisoformat(day)
    while n:
        at += timedelta(days=1)
        n -= at.weekday() < 5 and (at.month, at.day) != (1, 1)
    return at.isoformat()


def _due(row: dict, day: str, done: int, horizon: int, closes_to: str) -> str | None:
    """The day a waiting span ends; None when it has ended, or when no price will ever start it."""
    if done >= horizon:
        return None
    if row["start"] is not None:
        return _sessions_after(closes_to, horizon - done)
    return _sessions_after(day, horizon + 1) if day >= closes_to else None      # its first session only starts it


def _upcoming(rows: list[dict], breaks: list[dict], closes_to: str, missing: set[str]) -> list[dict]:
    """The rankings and breaks to be measured next and the day it is expected, soonest first."""
    out = [(_due(r, r["as_of"], r[f"h{n}"]["done"], n, closes_to), f"Bản {_dm(r['as_of'])}, sau {n} phiên")
           for r in rows if _waits(r, missing) for n in HORIZONS]
    out += [(_due({"start": b["day"]}, b["day"], b["done"], n, closes_to),
             f"{b['symbol']} thủng {_dm(b['day'])}, sau {n} phiên") for b in breaks for n in HORIZONS]
    known = sorted((u for u in out if u[0]), key=lambda u: u[0])        # stable: rankings first on a day
    return [{"date": day, "label": label} for day, label in known[:UPCOMING]]


def _first_result(upcoming: list[dict], groups: list[dict], closes_to: str, missing: set[str]) -> str | None:
    """The day the first figure of any question is expected, the graded advice and ratings among them."""
    lots = [lot for g in groups if g["side"] for lot in g["lots"] if lot["symbol"] not in missing]
    due = [_due(lot, lot["day"], lot["done"], SHORT, closes_to) for lot in lots]
    return min([*(d for d in due if d), *(u["date"] for u in upcoming)], default=None)


# --- the whole ------------------------------------------------------------------------------------

def compute(config: dict, basket: str, now: datetime, fetch: Callable | None = None,
            index_bars: Callable | None = None, pace: float = PACE_SECONDS) -> dict:
    """The five questions measured on the records and the closes known at ``now``. Writes nothing.
    ``fetch`` is as in ``load_prices``; ``index_bars(code, day)`` gives an index's daily bars."""
    skipped: list[str] = []
    rankings, days = _rankings(config, basket, skipped), _journal(config, basket, skipped)
    calls = _calls(config, skipped)
    first = min([*(r["as_of"] for _, r in rankings), *(d for d, _ in days), *(e["date"] for e in calls)],
                default=now.date().isoformat())
    start = (date.fromisoformat(first) - timedelta(days=10)).isoformat()
    prices, missing = load_prices(config, sorted(_symbols(rankings, days, calls)), start, now, fetch, pace)
    indices = _index_closes(rankings, start, now, index_bars)
    breadth = [(d, b["evening"]["breadth"]) for d, b in days if (b.get("evening") or {}).get("breadth")]

    picks = _picks(measure.picks(rankings, prices))
    tranches = _tranches(measure.tranches(rankings, prices, indices, breadth))
    stops = _stops(measure.stops(rankings, days, prices))
    advice = _graded(measure.advice(days, prices), ADVICE_SIDES)
    ratings = _graded(measure.ratings(calls, prices), RATING_SIDES, ordered=True)

    closes_to, gone = prices.etf.index[-1].strftime("%Y-%m-%d"), set(missing)
    questions = _questions(picks, tranches, stops, advice, ratings, gone)
    upcoming = _upcoming(picks["rows"], stops["rows"], closes_to, gone)
    any_figure = any(q["level"] != "none" for q in questions) or bool(picks["h5"]["measured"] or stops["measured5"])
    most = max(s["windows"] for s in (picks["h20"], tranches, stops, advice, ratings))
    first_due = _first_result(upcoming, [*advice["groups"], *ratings["groups"]], closes_to, gone)
    title, sub = _headline({q["id"]: q["level"] for q in questions}, picks["rows"], first_due, any_figure,
                           scarce=most < MIN_WINDOWS)
    return {"schema_version": SCHEMA_VERSION, "computed_at": now.isoformat(timespec="seconds"), "closes_to": closes_to,
            "title": title, "sub": sub, "missing": missing, "skipped": skipped, "questions": questions, "picks": picks,
            "tranches": tranches, "stops": stops, "advice": advice, "ratings": ratings, "upcoming": upcoming}


# --- the job --------------------------------------------------------------------------------------

class Results:
    """The saved result and the one background run that replaces it. Whether it runs is kept in memory
    only, so a server stopped midway comes back idle with the last result."""

    def __init__(self, config: dict, basket: str, now: Callable[[], datetime], busy: Callable[[], bool],
                 compute: Callable = compute) -> None:
        self.config, self.basket, self.now, self.busy, self.compute = config, basket, now, busy, compute
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._started_at: str | None = None     # None: not running
        self._error: dict | None = None

    def _saved(self) -> dict | None:
        try:
            body = json.loads(path(self.config, self.basket).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            logger.warning("Saved results unreadable: %s", exc)
            return None
        return body if isinstance(body, dict) and body.get("schema_version") == SCHEMA_VERSION else None

    def view(self) -> dict:
        with self._lock:
            started, error = self._started_at, self._error
        return {"running": started is not None, "started_at": started, "blocked": BUSY if self.busy() else None,
                "error": error, "result": self._saved()}

    def start(self) -> dict:
        """Compute again in the background; RuntimeError, with the reason, while that or a command runs."""
        with self._lock:
            if self._started_at is not None:
                raise RuntimeError(RUNNING)
            if self.busy():
                raise RuntimeError(BUSY)
            self._started_at, self._error = self._stamp(), None
        self._thread = threading.Thread(target=self._run, daemon=True)
        try:
            self._thread.start()
        except RuntimeError:                    # no thread to be had: not left "running"
            logger.exception("The results' thread did not start")
            with self._lock:
                self._started_at, self._error = None, {"at": self._stamp(), "message": FAILED}
        return self.view()

    def _stamp(self) -> str:
        return self.now().isoformat(timespec="seconds")

    def _run(self) -> None:
        error = None
        try:
            result = self.compute(self.config, self.basket, self.now())
            write_json(path(self.config, self.basket), result, allow_nan=False)
        except (Exception, SystemExit) as exc:  # noqa: BLE001 — a library that exits must not leave it "running"
            logger.exception("Computing the results failed")
            error = {"at": self._stamp(), "message": str(exc) if isinstance(exc, Unavailable) else FAILED}
        with self._lock:
            self._started_at, self._error = None, error
