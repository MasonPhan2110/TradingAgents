"""The results screen's measuring rules, on made-up closes."""

import os
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from tradingagents.ui import measure
from tradingagents.ui.measure import Prices, level, span, windows

pytestmark = pytest.mark.unit

AS_OF = "2026-10-05"                                                    # a Monday
DAYS = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-10-06", periods=30)]   # the sessions after it


def _bars(closes, days=None):
    """Closes of the sessions after AS_OF, behind one far-off close on AS_OF that nothing may be bought at."""
    days = DAYS[:len(closes)] if days is None else days
    return pd.DataFrame({"Date": pd.to_datetime([AS_OF, *days]), "Close": [1.0, *map(float, closes)]})


def _etf(closes):
    return pd.Series([1.0, *map(float, closes)], index=pd.to_datetime([AS_OF, *DAYS[:len(closes)]]))


def _prices(etf=None, **closes):
    bars = {s: c if isinstance(c, pd.DataFrame) else _bars(c) for s, c in closes.items()}
    return Prices(bars, _etf([100] * 30 if etf is None else etf), {})


def _step(at, sessions=21, before=100, after=110):
    """``before`` up to session ``at``, ``after`` from it on; session 0 is the first after AS_OF."""
    return [before] * at + [after] * (sessions - at)


# --- the ground rules ---------------------------------------------------------------------------

def test_a_span_is_measured_once_its_last_session_has_closed():
    prices = _prices(etf=[200, 200, 200, 200, 200, 202], HDB=[10, 11, 12, 13, 14, 15])
    s = span(prices, "HDB", AS_OF, 5)
    assert (s.start, s.end, s.done) == (DAYS[0], DAYS[5], 5)
    assert (s.ret, s.etf, s.diff) == pytest.approx((.5, .01, .49))

    s = span(_prices(HDB=[10, 11, 12, 13, 14]), "HDB", AS_OF, 5)
    assert (s.start, s.end, s.done, s.ret, s.etf, s.diff) == (DAYS[0], None, 4, None, None, None)
    assert span(_prices(HDB=[10] * 30), "HDB", AS_OF, 5).done == 5       # capped at the horizon


def test_a_span_with_no_session_yet_or_no_bars():
    for prices in (_prices(HDB=[]), _prices()):
        s = span(prices, "HDB", AS_OF, 5)
        assert (s.start, s.end, s.done, s.ret) == (None, None, 0, None)


def test_a_listing_that_skipped_a_session_is_counted_on_its_own_bars():
    days = DAYS[:3] + DAYS[4:7]                                         # no trade on the fourth session
    prices = _prices(etf=[100, 100, 100, 100, 100, 100, 103], HDB=_bars([10, 10, 10, 10, 10, 12], days))
    s = span(prices, "HDB", AS_OF, 5)
    assert (s.end, s.done, s.ret, s.etf) == (DAYS[6], 5, pytest.approx(.2), pytest.approx(.03))


def test_an_etf_that_stops_before_the_exit_leaves_the_return_alone():
    s = span(_prices(etf=[100] * 5, HDB=[10, 10, 10, 10, 10, 11]), "HDB", AS_OF, 5)
    assert (s.ret, s.etf, s.diff) == (pytest.approx(.1), None, None)


def test_windows_merge_only_overlapping_spans():
    items = [("2026-10-06", "2026-11-03", .008), ("2026-10-07", "2026-11-04", .006),
             ("2026-10-27", "2026-11-24", -.013), ("2026-11-17", "2026-12-15", .007)]
    assert windows(items) == pytest.approx([(.008 + .006 - .013) / 3, .007])
    assert windows(items[::-1]) == pytest.approx(windows(items))         # the records come newest first
    assert windows([]) == []


def test_a_window_can_start_on_the_close_the_last_one_ended():
    assert len(windows([("2026-10-06", "2026-10-13", .1), ("2026-10-13", "2026-10-20", .2)])) == 2


def test_level_needs_ten_windows():
    assert level([]) == "none"
    assert level([.01, .012] * 4 + [.01]) == "few"                       # nine
    assert level([.01, .012] * 5) == "useful"
    assert level([-.01, -.012] * 5) == "useless"
    # 2.55 and 2.85 standard errors from zero: the bar is 2.8
    assert [level([a + .01, a - .01] * 5) for a in (.0085, .0095, -.0085, -.0095)] == ["few", "useful", "few", "useless"]
    assert level([.05, -.05] * 5) == "few"


def test_level_of_values_that_never_vary():
    assert [level([v] * 10) for v in (.01, -.01, 0.0)] == ["useful", "useless", "few"]


# --- question 1: the picks ------------------------------------------------------------------------

def _ranking(picks, basket=None, as_of=AS_OF, time="100000", **more):
    body = {"as_of": as_of, "basket": basket or [s for s, _ in picks],
            "picks": [{"rank": i, "symbol": s, "weight_pct": w, "buy_on": 0} for i, (s, w) in enumerate(picks, 1)]}
    return Path(f"VN30_{as_of}_{time}.json"), {**body, **more}


def test_plans_keep_the_last_ranking_of_each_day_newest_first():
    rankings = [_ranking([("HDB", 100)], time="090000"), _ranking([("HPG", 100)], time="150000"),
                _ranking([("VIC", 100)], as_of="2026-10-12")]
    assert [p.stem for p, _ in measure.plans(rankings)] == ["VN30_2026-10-12_100000", "VN30_2026-10-05_150000"]


def test_picks_are_weighted_and_compared_with_the_etf_and_the_basket():
    prices = _prices(etf=[100] * 5 + [101] * 16, HDB=_step(5), HPG=_step(5, after=100), VIC=_step(5, after=80))
    [r] = measure.picks([_ranking([("HDB", 60), ("HPG", 20)], ["HDB", "HPG", "VIC"], lesson="Giữ kỷ luật.")], prices)
    assert (r["id"], r["as_of"], r["start"], r["lesson"]) == ("VN30_2026-10-05_100000", AS_OF, DAYS[0], "Giữ kỷ luật.")
    assert r["h5"] == {"done": 5, "picks": pytest.approx(.075), "basket": pytest.approx(-.1 / 3),
                       "etf": pytest.approx(.01), "diff": pytest.approx(.065), "beat": 2, "of": 2, "end": DAYS[5]}
    assert (r["h20"]["done"], r["h20"]["end"]) == (20, DAYS[20])
    assert r["rows"] == [{"rank": 1, "symbol": "HDB", "weight": 60, "r5": pytest.approx(.1), "r20": pytest.approx(.1)},
                         {"rank": 2, "symbol": "HPG", "weight": 20, "r5": 0, "r20": 0}]


def test_picks_waiting_for_their_sessions_carry_no_figures():
    [r] = measure.picks([_ranking([("HDB", 100)])], _prices(HDB=_step(5, 6)))
    assert r["h5"]["picks"] == pytest.approx(.1) and r["lesson"] is None
    assert r["h20"] == {"done": 5, "picks": None, "basket": None, "etf": None, "diff": None, "beat": None,
                        "of": None, "end": None}
    assert r["rows"][0]["r20"] is None


def test_a_pick_without_prices_leaves_the_ranking_unmeasured():
    [r] = measure.picks([_ranking([("HDB", 60), ("HPG", 40)])], _prices(HDB=_step(5)))
    assert r["h5"]["picks"] is None and r["h5"]["diff"] is None
    assert r["h5"]["done"] == 5                                          # not "waiting": the sessions have passed
    assert [row["r5"] for row in r["rows"]] == [pytest.approx(.1), None]


def test_the_basket_s_mean_needs_half_of_its_listings():
    prices = _prices(HDB=_step(5), HPG=_step(5, after=100))
    [r] = measure.picks([_ranking([("HDB", 100)], ["HDB", "HPG", "VIC", "TCB"])], prices)
    assert r["h5"]["basket"] == pytest.approx(.05) and r["h5"]["beat"] == 1
    [r] = measure.picks([_ranking([("HDB", 100)], ["HDB", "HPG", "VIC", "TCB", "SSI"])], prices)
    assert r["h5"]["basket"] is None and r["h5"]["beat"] is None
    assert r["h5"]["picks"] == pytest.approx(.1) and r["h5"]["of"] == 1


# --- question 2: the cash and the tranches ----------------------------------------------------------

ABOVE = {"index": "VNINDEX", "direction": "above", "level": 1800}
BELOW = {"index": "VNINDEX", "direction": "below", "level": 1600}
BREADTH = {"measure": "above_ma50", "direction": "above", "level": 50}


def _plan(tranches=(), picks=(("HDB", 100),), **stance):
    return _ranking(list(picks), stance={
        "stance": "defensive", "exposure_pct": 30, "reduce_if": "x", "rationale": "r",
        "tranches": [{"pct": 20, "trigger": "t", **t} for t in tranches], **stance})


def _index(hit=None, value=1850, sessions=30):
    """The VN-Index at 1,700, except on session ``hit``."""
    return {"VNINDEX": _bars([value if i == hit else 1700 for i in range(sessions)])}


def _measure(plan, closes, index=None, breadth=(), **others):
    [r] = measure.tranches([plan], _prices(HDB=closes, **others), index or {}, list(breadth))
    return r


def test_the_part_held_now_against_buying_it_all():
    r = _measure(_plan([{"rule": ABOVE}]), _step(20), _index())
    assert r == {"id": "VN30_2026-10-05_100000", "as_of": AS_OF, "start": DAYS[0], "end": DAYS[20], "done": 20,
                 "exposure": 30, "plan": pytest.approx(.03), "all_in": pytest.approx(.10), "diff": pytest.approx(-.07),
                 "unchecked": [], "reason": None}


def test_a_tranche_is_bought_at_the_close_after_the_one_that_met_it():
    # Met at session 3's close, on which the listing also jumps: the new money goes in at session 4's 110.
    r = _measure(_plan([{"rule": ABOVE}]), _step(3), _index(3))
    assert r["plan"] == pytest.approx(.03)
    # Worth 1.03 at session 4, half of it in stocks from there; +10% again on the last session.
    r = _measure(_plan([{"rule": ABOVE}]), _step(3, 20) + [121], _index(3))
    assert r["plan"] == pytest.approx(1.03 * 1.05 - 1)
    # A jump on the very session it is bought at is not earned either.
    r = _measure(_plan([{"rule": ABOVE}]), _step(4), _index(3))
    assert r["plan"] == pytest.approx(.03)


def test_the_shares_are_left_alone_between_triggers():
    r = _measure(_plan(), [100, 200] + [400] * 19)
    assert r["plan"] == pytest.approx(.3 * 3)                             # not rebalanced to 30% on the way


def test_the_cut_sells_from_the_next_session():
    plan = _plan(reduce_rule=BELOW, reduce_to_pct=10)
    r = _measure(plan, _step(5, after=90), _index(5, 1500))
    assert r["plan"] == pytest.approx(-.03)                               # the fall of that day is taken in full
    r = _measure(plan, _step(7, after=90), _index(5, 1500))
    assert r["plan"] == pytest.approx(-.01)


def test_a_cut_with_no_level_to_cut_to_trades_nothing():
    closes = [100] * 3 + [200] * 17 + [400]
    assert _measure(_plan(reduce_rule=BELOW), closes, _index(5, 1500))["plan"] == pytest.approx(.3 * 3)


def test_a_tranche_met_too_late_changes_nothing():
    closes = _step(20) + [300] * 9
    for hit in (19, 20, 21, 25):
        r = _measure(_plan([{"rule": ABOVE}]), closes, _index(hit))
        assert (r["plan"], r["unchecked"]) == (pytest.approx(.03), []), hit


def test_a_plan_still_running_is_not_measured():
    r = _measure(_plan([{"rule": ABOVE}]), _step(5, 20), _index())
    assert (r["done"], r["end"], r["plan"], r["all_in"], r["diff"]) == (19, None, None, None, None)


def test_a_pick_without_prices_leaves_the_plan_unmeasured():
    r = _measure(_plan(picks=[("HDB", 50), ("HPG", 50)]), _step(5))
    assert (r["done"], r["plan"], r["all_in"], r["diff"]) == (20, None, None, None)


def test_a_pick_that_did_not_trade_on_the_first_session_is_bought_at_its_first_close():
    late = _bars([50] * 19 + [55], DAYS[1:21])
    r = _measure(_plan(picks=[("HDB", 50), ("HPG", 50)]), [100] * 21, HPG=late)
    assert (r["start"], r["all_in"], r["plan"]) == (DAYS[0], pytest.approx(.05), pytest.approx(.015))


def test_a_pick_that_first_trades_after_the_span_is_not_priced_from_there():
    late = _bars([50] * 5, DAYS[24:29])
    r = _measure(_plan(picks=[("HDB", 50), ("HPG", 50)]), [100] * 21, HPG=late)
    assert (r["done"], r["plan"], r["all_in"]) == (20, None, None)


def _evenings(share=.4, skip=(), **at):
    return [(d, {"above_ma50": at.get(f"s{i}", share)}) for i, d in enumerate(DAYS[:21]) if i not in skip]


def test_a_breadth_tranche_is_read_from_the_evenings():
    plan = _plan([{"breadth_rules": [BREADTH]}])
    closes = _step(20)
    assert _measure(plan, closes, breadth=_evenings(s3=.6))["plan"] == pytest.approx(.05)
    both = _plan([{"rule": ABOVE, "breadth_rules": [BREADTH]}])
    r = _measure(both, _step(6), _index(3), _evenings(s5=.6))              # the last condition decides the day
    assert (r["plan"], r["unchecked"]) == (pytest.approx(.03), [])


def test_a_tranche_not_met_and_not_fully_checked_is_named():
    closes, breadth = _step(20), {"breadth_rules": [BREADTH]}

    def unchecked(tranche, index=None, evenings=()):
        return _measure(_plan([{"rule": ABOVE}, tranche]), closes, index or _index(), evenings)["unchecked"]

    assert unchecked({}) == ["2"]                                         # words only
    assert unchecked(breadth, evenings=_evenings()) == []                 # every evening read, never met
    assert unchecked(breadth, evenings=_evenings(skip=[7])) == ["2"]
    assert unchecked(breadth, evenings=_evenings(s7=None)) == ["2"]       # an evening without this measure
    assert unchecked(breadth, evenings=_evenings(skip=[7], s9=.6)) == ["2"]   # met, but perhaps earlier
    assert unchecked(breadth, evenings=_evenings(skip=[12], s9=.6)) == []     # the gap comes after the hit
    vn30 = {"rule": {**ABOVE, "index": "VN30"}}
    assert unchecked(vn30) == ["2"]                                       # no bars of that index
    assert unchecked(vn30, {**_index(), "VN30": _index(sessions=10)["VNINDEX"]}) == ["2"]   # they stop midway


def test_a_hit_after_a_gap_still_trades_and_is_named():
    plan = _plan([{"breadth_rules": [BREADTH]}])
    # Breadth was over half on session 2 too, but that evening was not recorded: bought at session 10.
    r = _measure(plan, _step(11), breadth=_evenings(skip=[2], s9=.6))
    assert (r["plan"], r["unchecked"]) == (pytest.approx(.05), ["1"])
    r = _measure(plan, _step(10), breadth=_evenings(skip=[2], s9=.6))
    assert (r["plan"], r["unchecked"]) == (pytest.approx(.03), ["1"])
    run = _plan([{"breadth_rules": [{**BREADTH, "sessions": 3}]}])
    r = _measure(run, _step(20), breadth=_evenings(skip=[5], s4=.6, s6=.6, s7=.6))
    assert (r["plan"], r["unchecked"]) == (pytest.approx(.05), ["1"])
    index = _index(9)["VNINDEX"]
    r = _measure(_plan([{"rule": ABOVE}]), _step(20), {"VNINDEX": index[index["Date"] != DAYS[2]]})
    assert (r["plan"], r["unchecked"]) == (pytest.approx(.05), ["1"])


def test_a_weekend_evening_stands_for_friday_and_is_acted_on_on_monday():
    saturday = ("2026-10-10", {"above_ma50": .6})                         # sessions 3 and 4: Friday 9 and Monday 12
    plan, closes = _plan([{"breadth_rules": [BREADTH]}]), _step(5)
    r = _measure(plan, closes, breadth=sorted([*_evenings(skip=[3]), saturday], key=lambda e: e[0]))
    assert (r["plan"], r["unchecked"]) == (pytest.approx(.05), [])
    r = _measure(plan, closes, breadth=sorted([*_evenings(skip=[2, 3]), saturday], key=lambda e: e[0]))
    assert r["unchecked"] == ["1"]                                        # it does not stand for Thursday


def test_a_late_evening_does_not_stand_for_the_span_s_last_session():
    late = (DAYS[22], {"above_ma50": .4})
    r = _measure(_plan([{"breadth_rules": [BREADTH]}]), _step(20, 25), breadth=[*_evenings(skip=[20]), late])
    assert r["unchecked"] == ["1"]


def test_a_trigger_met_while_the_only_pick_was_halted_is_acted_on_at_its_next_close():
    halted = _bars([100] * 4 + [110] * 17, DAYS[:3] + DAYS[4:22])         # no trade on session 3
    r = _measure(_plan([{"rule": ABOVE}]), halted, _index(3))
    assert (r["plan"], r["unchecked"]) == (pytest.approx(.05), [])
    evenings = [(d, {"above_ma50": .4}) for d in DAYS[:22] if d != DAYS[3]]
    r = _measure(_plan([{"breadth_rules": [BREADTH]}]), halted, breadth=evenings)
    assert r["unchecked"] == ["1"]                                        # the market traded that day


def test_a_cut_that_could_not_be_checked_is_named_when_it_has_a_level():
    def unchecked(index=None, **stance):
        return _measure(_plan(**stance), _step(20), _index() if index is None else index)["unchecked"]

    assert unchecked(reduce_to_pct=10) == ["cut"]                         # words only
    assert unchecked(reduce_to_pct=10, reduce_rule=BELOW) == []
    assert unchecked({}, reduce_to_pct=10, reduce_rule=BELOW) == ["cut"]
    assert unchecked(_index(sessions=10), reduce_to_pct=10, reduce_rule=BELOW) == ["cut"]
    assert unchecked() == [] and unchecked({}, reduce_rule=BELOW) == []


def test_a_ranking_without_a_stance_has_no_plan_to_measure():
    [r] = measure.tranches([_ranking([("HDB", 100)])], _prices(HDB=_step(5)), {}, [])
    assert r["reason"] == "no_stance" and r["unchecked"] == []
    assert [r[k] for k in ("exposure", "plan", "all_in", "diff")] == [None] * 4


# --- question 3: the stops --------------------------------------------------------------------------

def _review(day, clock, part="morning", action="hold", symbol="HDB", written=None, **levels):
    """A journal day whose ``part`` was written at ``clock``, Hanoi time; None leaves the time out."""
    body = {"holdings_review": {"positions": [{"symbol": symbol, "action": action, **levels}]}}
    if clock:
        body["written_at"] = f"{written or day}T{clock}:00+07:00"
    return day, {part: body}


def _saved(tmp_path, day, clock, stop, symbol="HDB", as_of=None):
    """A ranking file saved on ``day`` at ``clock``, Hanoi time; its name is on this machine's clock."""
    at = datetime.fromisoformat(f"{day}T{clock}:00+07:00")
    path = tmp_path / f"VN30_{at.astimezone():%Y-%m-%d_%H%M%S}.json"
    path.write_text("{}", encoding="utf-8")
    os.utime(path, (at.timestamp(),) * 2)
    return path, {"as_of": as_of or day, "basket": [symbol], "picks": [
        {"rank": 1, "symbol": symbol, "weight_pct": 100, "stop": stop}]}


def _breaches(closes, days=(), rankings=(), raw=None):
    prices = _prices(HDB=closes)
    prices.raw.update({"HDB": raw or {}})
    return measure.stops(list(rankings), list(days), prices)


def test_a_stop_is_broken_once_until_the_price_closes_back_above_it():
    closes = [21_000, 19_900, 19_800, 19_700, 20_100, 19_600] + [19_404] * 20
    new, old = _breaches(closes, [_review(AS_OF, "15:30", "evening", stop=20_000)])
    assert old == {"day": DAYS[1], "symbol": "HDB", "stop": 20_000, "close": 19_900, "done": 20,
                   "r5": pytest.approx(19_404 / 19_900 - 1), "end5": DAYS[6],
                   "r20": pytest.approx(19_404 / 19_900 - 1), "end20": DAYS[21]}
    assert (new["day"], new["close"], new["r5"], new["done"]) == (DAYS[5], 19_600, pytest.approx(-.01), 20)


def test_a_break_still_waiting_for_its_sessions():
    [b] = _breaches([21_000, 19_900] + [19_701] * 5, [_review(AS_OF, "15:30", "evening", stop=20_000)])
    assert (b["done"], b["r5"], b["end5"], b["r20"], b["end20"]) == (5, pytest.approx(-.01), DAYS[6], None, None)
    [b] = _breaches([21_000, 19_900, 19_800], [_review(AS_OF, "15:30", "evening", stop=20_000)])
    assert (b["done"], b["r5"], b["end5"]) == (1, None, None)


def test_a_close_on_the_stop_neither_breaks_it_nor_recovers_it():
    days = [_review(AS_OF, "15:30", "evening", stop=20_350)]
    assert _breaches([21_000, 20_350, 20_350 - 1e-9], days) == []         # float noise is not a break either
    assert [b["day"] for b in _breaches([20_300, 20_350, 20_300], days)] == [DAYS[0]]


@pytest.mark.parametrize(("clock", "part", "first"), [
    ("07:54", "morning", 2), ("09:00", "morning", 3), ("09:26", "morning", 3), ("15:30", "evening", 3), (None, "morning", 3)])
def test_a_review_counts_from_the_first_session_opening_after_it_was_written(clock, part, first):
    [b] = _breaches([19_000] * 6, [_review(DAYS[2], clock, part, stop=20_000)])
    assert b["day"] == DAYS[first]


def test_a_review_written_days_after_its_own_day_counts_from_then():
    [b] = _breaches([19_000] * 6, [_review(DAYS[0], "10:00", "evening", stop=20_000, written=DAYS[3])])
    assert b["day"] == DAYS[4]


def test_a_morning_run_again_in_the_session_does_not_hide_the_one_before_the_open():
    day, first = _review(DAYS[1], "07:54", stop=20_000)
    again = _review(DAYS[1], "10:00", stop=18_000)[1]
    [b] = _breaches([19_000] * 5, [(day, {**again, "morning_runs": [first["morning"]]})])
    assert (b["day"], b["stop"]) == (DAYS[1], 20_000)


def test_a_ranking_counts_once_it_was_saved_before_the_open(tmp_path):
    def first(clock):
        return _breaches([19_000] * 6, rankings=[_saved(tmp_path, DAYS[2], clock, "20.000")])[0]["day"]

    assert (first("07:54"), first("12:43")) == (DAYS[2], DAYS[3])
    # Two of the same day: the first is in force until the second one exists.
    pair = [_saved(tmp_path, DAYS[2], "07:30", "20.000"), _saved(tmp_path, DAYS[2], "16:00", "18.000")]
    [b] = _breaches([19_000] * 6, rankings=pair)
    assert (b["day"], b["stop"]) == (DAYS[2], 20_000)


def test_the_review_s_stop_goes_before_the_plan_s(tmp_path):
    plan = [_saved(tmp_path, AS_OF, "10:00", "Đóng cửa dưới 20.000, hoặc VN-Index dưới 1.600")]
    closes = [21_000, 19_500, 18_500]
    assert [(b["day"], b["stop"]) for b in _breaches(closes, rankings=plan)] == [(DAYS[1], 20_000)]
    review = [_review(AS_OF, "15:30", "evening", stop=19_000)]
    assert [(b["day"], b["stop"]) for b in _breaches(closes, review, plan)] == [(DAYS[2], 19_000)]
    for other in ({"stop": None}, {"symbol": "HPG", "stop": 19_000}):      # none of its own: the plan's
        assert _breaches(closes, [_review(AS_OF, "15:30", "evening", **other)], plan)[0]["stop"] == 20_000


def test_a_stop_in_words_or_no_stop_is_not_measured(tmp_path):
    plan = [_saved(tmp_path, AS_OF, "10:00", "Thủng MA50 hoặc VN-Index dưới 1.600")]
    assert _breaches([21_000, 10_500], rankings=plan) == []
    assert _breaches([21_000, 10_500], [_review(AS_OF, "15:30", "evening", stop=None)]) == []
    assert _breaches([21_000, 10_500]) == []


def test_a_stop_follows_the_listing_s_adjusted_prices(tmp_path):
    # Collected at 60,000 and restated to 54,000 since a dividend: the stop of 58,000 is now 52,200.
    raw = {DAYS[0]: 60_000}
    for days, rankings in (([_review(DAYS[0], "15:30", "evening", stop=58_000)], []),
                           ([], [_saved(tmp_path, DAYS[0], "16:00", "58.000")])):
        assert _breaches([54_000, 53_000, 52_200], days, rankings, raw) == []
        # The dividend came between the two: the break is told in its own day's VND.
        [b] = _breaches([54_000, 53_000, 52_000], days, rankings, {**raw, DAYS[2]: 52_000})
        assert (b["day"], b["stop"], b["close"]) == (DAYS[2], 52_200, 52_000)
        # It came after the break: the stop and the close are the ones seen that day.
        [b] = _breaches([54_000, 51_300], days, rankings, {**raw, DAYS[1]: 57_000})
        assert (b["day"], b["stop"], b["close"]) == (DAYS[1], 58_000, 57_000)


def test_the_scale_is_the_last_one_collected_by_the_day_the_stop_was_written():
    days = [_review(DAYS[2], "15:30", "evening", stop=58_000)]
    closes = [54_000, 54_000, 54_000, 53_000]
    assert _breaches(closes, days, raw={DAYS[1]: 60_000}) == []
    for raw in ({}, {DAYS[3]: 60_000}):                                   # nothing by then: the stop as written
        assert [b["day"] for b in _breaches(closes, days, raw=raw)] == [DAYS[3]]


def test_a_stop_written_before_the_open_is_in_the_scale_of_the_close_before(tmp_path):
    # DAYS[2] is the ex-date: what is written that morning still speaks of the 60,000 of the day before.
    raw = dict(zip(DAYS, [60_000, 60_000, 54_000, 54_000], strict=False))
    for day, clock in ((DAYS[2], "07:54"), (DAYS[1], "15:30")):
        assert _breaches([54_000] * 4, [_review(day, clock, stop=58_000)], raw=raw) == []
        assert _breaches([54_000] * 4, rankings=[_saved(tmp_path, day, clock, "58.000")], raw=raw) == []
    # From the open on, it speaks of the new prices.
    for days, rankings in (([_review(DAYS[2], "09:00", stop=54_500)], []),
                           ([], [_saved(tmp_path, DAYS[2], "12:43", "54.500")])):
        [b] = _breaches([54_000] * 4, days, rankings, raw)
        assert (b["day"], b["stop"]) == (DAYS[3], 54_500)


def test_a_break_ends_above_its_stop_even_while_the_listing_has_none():
    def evening(day, **levels):
        return _review(day, "15:30", "evening", **levels)

    days = [evening(AS_OF, stop=20_000), evening(DAYS[0], symbol="HPG"), evening(DAYS[4], stop=24_000)]
    found = _breaches([19_900, 25_000, 25_000, 25_000, 25_000, 23_900], days)
    assert [(b["day"], b["stop"]) for b in found] == [(DAYS[5], 24_000), (DAYS[0], 20_000)]
    # Being left out alone does not end it, and a fall while there is no stop is not a break.
    days = [evening(AS_OF, stop=20_000), evening(DAYS[0], symbol="HPG"), evening(DAYS[1], stop=20_000)]
    assert [b["day"] for b in _breaches([19_900, 19_800, 19_700], days)] == [DAYS[0]]
    assert [b["day"] for b in _breaches([21_000, 19_800, 19_700], days)] == [DAYS[2]]


def test_a_plan_s_level_is_looked_for_near_the_price_of_the_day_it_was_written(tmp_path):
    # Restated to a third of what it was: 58,000 is far from today's 19,000 but was near the price then.
    plan = [_saved(tmp_path, DAYS[0], "16:00", "58.000")]
    [b] = _breaches([20_000, 19_000], rankings=plan, raw={DAYS[0]: 60_000, DAYS[1]: 57_000})
    assert (b["stop"], b["close"]) == (58_000, 57_000)


def test_breaks_of_every_listing_come_newest_first():
    prices = _prices(HDB=[19_000] * 3, HPG=[21_000, 19_000, 19_000])
    days = [(AS_OF, {"evening": {"written_at": f"{AS_OF}T15:30:00+07:00", "holdings_review": {"positions": [
        {"symbol": s, "action": "hold", "stop": 20_000} for s in ("HPG", "HDB", "VIC")]}}})]   # VIC has no prices
    assert [(b["day"], b["symbol"]) for b in measure.stops([], days, prices)] == [(DAYS[1], "HPG"), (DAYS[0], "HDB")]


# --- questions 4 and 5: the advice and the ratings -----------------------------------------------------

def _advised(*actions):
    """A morning and an evening saying each day's (morning, evening) actions on HDB; None leaves it out."""
    return [(day, {part: {"holdings_review": {"positions": [{"symbol": "HDB", "action": a}] if a else []}}
                   for part, a in zip(("morning", "evening"), pair, strict=True)})
            for day, pair in zip(DAYS, actions, strict=False)]


def _said(lots):
    return {action: [lot["day"] for lot in found] for action, found in lots.items()}


def test_the_same_advice_in_a_row_is_one_lot_from_its_first_day():
    lots = measure.advice(_advised(*[("hold", "hold")] * 3), _prices(etf=[100] * 6 + [102] * 9, HDB=_step(6, 15)))
    assert _said(lots) == {"add": [], "hold": [DAYS[0]], "trim": [], "sell": []}
    assert lots["hold"] == [{"day": DAYS[0], "symbol": "HDB", "start": DAYS[1], "end": DAYS[6], "done": 5,
                             "ret": pytest.approx(.1), "etf": pytest.approx(.02), "diff": pytest.approx(.08)}]


def test_advice_that_changes_and_comes_back_is_a_new_lot():
    prices = _prices(HDB=[10] * 5)
    lots = measure.advice(_advised(("sell", "sell"), ("hold", "hold"), ("sell", "sell")), prices)
    assert _said(lots) == {"add": [], "hold": [DAYS[1]], "trim": [], "sell": [DAYS[2], DAYS[0]]}
    assert (lots["sell"][0]["done"], lots["sell"][0]["ret"], lots["sell"][0]["end"]) == (1, None, None)
    assert _said(measure.advice(_advised(("trim", "add")), prices)) == {
        "add": [DAYS[0]], "hold": [], "trim": [DAYS[0]], "sell": []}


def test_a_listing_left_out_of_a_report_keeps_its_lot():
    days = _advised(("hold", None), (None, "hold"), ("??", "hold"))      # nor does an action nobody knows end it
    assert _said(measure.advice([*days, (DAYS[3], {})], _prices(HDB=[10] * 5))) == {
        "add": [], "hold": [DAYS[0]], "trim": [], "sell": []}


def test_ratings_take_vietnamese_listings_and_the_last_entry_of_a_day():
    def entry(day, ticker, rating, pending=False):
        return {"date": day, "ticker": ticker, "rating": rating, "pending": pending, "alpha": "+99.0%"}

    entries = [entry(DAYS[0], "HDB.VN", "Buy"), entry(DAYS[0], "HPG.VN", "Sell"), entry(DAYS[0], "NVDA", "Buy"),
               entry(DAYS[0], "HDB.VN", "Overweight"), entry(DAYS[3], "HDB.VN", "Overweight", pending=True),
               entry(DAYS[1], "HDB.VN", "N/A")]
    lots = measure.ratings(entries, _prices(HDB=_step(6, 8), HPG=[10] * 8))
    assert _said(lots) == {"Buy": [], "Overweight": [DAYS[3], DAYS[0]], "Hold": [], "Underweight": [], "Sell": [DAYS[0]]}
    waiting, measured = lots["Overweight"]
    assert (waiting["done"], waiting["ret"]) == (3, None)
    assert (measured["symbol"], measured["diff"]) == ("HDB", pytest.approx(.1))    # measured anew, not the log's figure
