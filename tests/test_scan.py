"""The session: a live bar is not a close, paper orders do not reach back, and the scan's alerts."""

from datetime import datetime

import pandas as pd
import pytest

from tests.test_daily import _closes, _plan, _world
from tests.test_rank import _book
from tradingagents import daily, paper, rank, scan, warehouse

MORNING = datetime(2026, 11, 4, 9, 50, tzinfo=rank.HANOI)
LATE = datetime(2026, 11, 4, 14, 20, tzinfo=rank.HANOI)
EVENING = datetime(2026, 11, 4, 15, 30, tzinfo=rank.HANOI)


@pytest.mark.unit
def test_today_s_bar_is_not_a_close_until_15_00():
    assert rank.session_open("2026-11-04", MORNING) and not rank.session_open("2026-11-04", EVENING)
    assert not rank.session_closed("2026-11-04", MORNING) and rank.session_closed("2026-11-04", EVENING)
    assert rank.session_closed("2026-11-03", MORNING)
    bars = _closes([1700, 1600], start="2026-11-03")
    assert len(rank.closed_bars(bars, "2026-11-04", MORNING)) == 1 and len(rank.closed_bars(bars, "2026-11-04", EVENING)) == 2


@pytest.mark.unit
def test_a_live_price_past_the_cut_does_not_trigger_it(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    _plan(config, as_of="2026-11-03", cut_level=1650)
    bars = _closes([1700, 1600], start="2026-11-03")
    monkeypatch.setattr(rank, "hanoi_now", lambda: MORNING)
    w = rank.watch(config, "VN30", "2026-11-04", index_bars=lambda c, t: bars, breadth=[])
    cut = next(t for t in w.triggers if t.label == "cut")
    assert cut.hit is None and cut.last_close == 1600 and w.exposure_pct == 30          # the live price still shows
    monkeypatch.setattr(rank, "hanoi_now", lambda: EVENING)
    assert next(t for t in rank.watch(config, "VN30", "2026-11-04", index_bars=lambda c, t: bars, breadth=[]).triggers
                if t.label == "cut").hit == "2026-11-04"


@pytest.mark.unit
def test_paper_orders_in_the_session_keep_the_morning_s_and_never_fill_earlier(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    _plan(config, as_of="2026-11-03")
    paper.start(config, "VN30", 10_000_000, day="2026-11-03")
    w = rank.watch(config, "VN30", "2026-11-04", index_bars=lambda c, t: _closes([1700], start="2026-11-03"), breadth=[])
    monkeypatch.setattr(rank, "hanoi_now", lambda: MORNING)
    [d] = paper.place(config, "VN30", w, "2026-11-04", price={"HDB": 21_800}.get)
    [order] = paper.load(config, "VN30")["pending"]
    assert order["after"] == "09:50" and d.ok                                           # first placed in the session
    assert paper.place(config, "VN30", w, "2026-11-04", price={"HDB": 20_000}.get) == []  # placed once
    assert paper.load(config, "VN30")["pending"] == [order]
    minutes = [{"time": "09:15", "open": 21_000, "high": 21_000, "low": 21_000, "close": 21_000, "volume": 90_000},
               {"time": "10:00", "open": 21_700, "high": 21_800, "low": 21_700, "close": 21_800, "volume": 90_000}]
    assert paper.fill_minutes(order, minutes)[2] == "10:00"                             # 09:15 is gone
    monkeypatch.setattr(rank, "hanoi_now", lambda: EVENING)
    assert paper.place(config, "VN30", w, "2026-11-04", price={"HDB": 21_800}.get) == []  # after the close: too late


@pytest.mark.unit
def test_a_stop_is_not_acted_on_at_a_live_price(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    _plan(config, as_of="2026-11-03")
    paper.start(config, "VN30", 10_000_000, day="2026-10-20")
    state = paper.load(config, "VN30")
    state["lots"] = [{"symbol": "HDB", "shares": 40, "price": 21_800, "day": "2026-10-21"}]
    paper.save(config, "VN30", state)
    w = rank.watch(config, "VN30", "2026-11-04", index_bars=lambda c, t: _closes([1700], start="2026-11-03"), breadth=[])
    monkeypatch.setattr(rank, "hanoi_now", lambda: MORNING)
    decisions = paper.place(config, "VN30", w, "2026-11-04", price={"HDB": 20_500}.get)  # under 20,700, but live
    assert all(d.proposal.side != "sell" for d in decisions)


def _q(price, ref=None, **kw):
    return {"price": price, "ref": ref or price, "ceil": (ref or price) * 1.07, "floor": (ref or price) * 0.93,
            "low": price, "high": price, "volume": 1000, "foreign_buy": 0, "foreign_sell": 0, **kw}


def _watch(config, monkeypatch, now=MORNING, close=1700):
    _plan(config, as_of="2026-11-03", cut_level=1650)
    monkeypatch.setattr(rank, "hanoi_now", lambda: now)
    bars = _closes([1700, close], start="2026-11-03")
    return rank.watch(config, "VN30", "2026-11-04", index_bars=lambda c, t: bars, breadth=[]), bars


def _kinds(alerts):
    return {(a.symbol, a.kind, a.level) for a in alerts}


@pytest.mark.unit
def test_a_holding_s_levels_raise_alerts(tmp_path, monkeypatch):
    w, _b = _watch({"results_dir": str(tmp_path)}, monkeypatch)
    held = {"TCB": {"shares": 100, "cost": 22_000}, "MSN": {"shares": 5, "cost": 60_000}, "GAS": {"shares": 3, "cost": 70_000},
            "VIC": {"shares": 1, "cost": 200_000}}
    levels = {"TCB": {"action": "trim", "stop": 20_350}, "MSN": {"action": "hold", "stop": 60_000, "take_profit": 70_000},
              "GAS": {"action": "hold", "stop": 74_500}}
    table = {"TCB": _q(20_300, 21_000), "MSN": _q(70_200), "GAS": _q(75_000), "VIC": _q(190_000, 200_000), "HDB": _q(21_800)}
    index = {"VNINDEX": {"last": 1700, "prev": 1700, "change": 0.0}}
    _r, alerts, replan = scan.evaluate(w, held, table, index, {}, levels, MORNING, 10_000_000)
    kinds = _kinds(alerts)
    assert ("TCB", "stop", "watch") in kinds                                             # a close rule: not yet a sale
    assert ("MSN", "take_profit", "action") in kinds and ("GAS", "near_stop", "watch") in kinds
    assert ("VIC", "move", "action") in kinds and ("HDB", "in_zone", "info") in kinds
    assert ("VIC", "to_sell", "watch") in kinds and replan == []                         # VIC is not in the plan
    assert alerts[0].level == "action"                                                   # the urgent first
    _r, late, _p = scan.evaluate(w, held, table, index, {}, levels, LATE, 10_000_000)
    assert ("TCB", "stop", "action") in _kinds(late)                                     # near the closing auction


HOLD, ADD, LATER = ({"symbol": "X", "action": a, "buy_on": k} for a, k in (("hold", 0), ("add", 0), ("buy", 2)))


@pytest.mark.unit
@pytest.mark.parametrize(("pick", "review", "kw", "expected"), [
    (None, {"action": "hold"}, {"share": 60.0}, "sell"),                       # held, not in the plan
    (None, None, {"share": 3.0, "planned": False}, None),                      # no plan: nothing is due
    (None, {"action": "sell"}, {"share": 3.0, "planned": False}, "sell"),
    (HOLD, {"action": "sell"}, {"share": 5.0, "target": 5.0}, "sell"),
    (HOLD, None, {"share": 9.0, "target": 5.0}, "trim"),                       # as rank.rebalance does
    (HOLD, None, {"share": 1.0, "target": 5.0}, None),                         # a hold buys no more
    (ADD, None, {"share": 1.0, "target": 5.0}, "buy"),
    (ADD, None, {"share": 4.6, "target": 5.0}, None),
    (ADD, None, {"share": 1.0, "target": 5.0, "cash": 12_000, "price": 29_750}, "wait"),
    (LATER, None, {"held": False, "share": 0.0, "target": 0.0}, "wait"),
    (LATER, None, {"held": False, "share": 0.0, "target": 6.0, "met": {2}}, "buy"),
    (LATER, None, {"share": 9.0, "target": 0.0}, "wait"),                      # its tranche has not come: left as it is
    (ADD, None, {"share": None, "target": None}, None),
])
def test_what_is_due_for_a_listing(pick, review, kw, expected):
    args = {"held": True, "share": None, "target": None, "met": set(), "planned": True, **kw}
    assert scan.todo(pick, review, **args) == expected


@pytest.mark.unit
def test_the_evening_s_review_is_newer_than_the_morning_s():
    review = lambda stop: {"holdings_review": {"positions": [{"symbol": "tcb", "stop": stop}]}}  # noqa: E731
    days = [("2026-12-01", {"morning": review(19_700), "evening": review(20_350)})]
    assert daily.latest_review(days, "2026-12-01") == ("2026-12-01", {"TCB": {"symbol": "tcb", "stop": 20_350}})
    assert daily.latest_review(days, "2026-12-01", before_evening=True)[1]["TCB"]["stop"] == 19_700
    assert daily.latest_review([], "2026-12-01") == (None, {})


@pytest.mark.unit
def test_a_level_comes_from_the_review_then_from_the_plan_near_the_price():
    pick = {"stop": "1.700 điểm, 20.700"}
    assert scan.stop_of({"stop": 20_350}, pick, 21_000) == 20_350
    assert scan.stop_of(None, {"stop": "90.000, 20.700"}, 21_000) == 20_700
    assert scan.stop_of(None, {"stop": "90.000, 20.700"}, None) == 90_000
    assert scan.stop_of(None, None, 21_000) is None


@pytest.mark.unit
def test_todo_agrees_with_the_morning_orders(tmp_path, monkeypatch):
    w, _b = _watch({"results_dir": str(tmp_path)}, monkeypatch)
    w.picks = [{"symbol": s, "action": a, "buy_on": k, "rank": i} for i, (s, a, k) in enumerate((
        ("HLD", "hold", 0), ("ADD", "add", 0), ("LOW", "hold", 0),
        ("MET", "buy", 1), ("MTR", "add", 1),              # tranche 1 has come: a new pick, and one held over its share
        ("UNM", "buy", 2), ("UNH", "add", 2)), 1)]         # tranche 2 has not: a new pick, and one held
    w.triggers = [rank.Trigger("1", "+20%", "a", None, hit="2026-11-03"), rank.Trigger("2", "+20%", "b", None),
                  rank.Trigger("cut", "", "c", None)]
    w.holdings = {"HLD": 5.0, "ADD": 20.0, "LOW": 30.0, "MET": 10.0, "MTR": 2.0}
    book = _book(500_000, HLD=300, ADD=10, LOW=10, OUT=100, MTR=100, UNH=50)
    price = dict.fromkeys(("HLD", "ADD", "LOW", "OUT", "MET", "MTR", "UNM", "UNH"), 1_000).get
    plan = rank.rebalance(w, book, price)
    picks = {p["symbol"]: p for p in w.picks}
    due = {o.symbol: scan.todo(picks.get(o.symbol), None, held=bool(o.held), share=o.held_pct,
                               target=o.target_pct, met=scan._met(w), planned=True) for o in plan.orders}
    for o in plan.orders:
        assert {"sell": "sell", "trim": "sell", "buy": "buy", "wait": "", None: ""}[due[o.symbol]] == o.side, o.symbol
    assert due == {"HLD": "trim", "ADD": "buy", "LOW": None, "OUT": "sell", "MET": "buy", "MTR": "trim",
                   "UNM": "wait", "UNH": "wait"}


@pytest.mark.unit
def test_a_hold_over_its_share_is_due(tmp_path, monkeypatch):
    w, _b = _watch({"results_dir": str(tmp_path)}, monkeypatch)
    w.picks[0]["action"] = "hold"
    held = {"HDB": {"shares": 100, "cost": 21_000}}
    _r, alerts, _p = scan.evaluate(w, held, {"HDB": _q(21_800)}, {}, {}, {}, MORNING, 5_000_000)   # 43.6% held, 30% planned
    assert ("HDB", "to_sell", "watch") in _kinds(alerts)


@pytest.mark.unit
def test_a_scan_records_what_still_holds(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    w, bars = _watch(config, monkeypatch)
    book = _book(1_000_000, HDB=10)
    def run(price):
        scan.run(config, "VN30", book, table=lambda: {"HDB": _q(price)}, index_bars=lambda c, t: bars)
        return daily.read_day(config, "VN30", "2026-11-04")["scans"]

    assert any(k.startswith("HDB:stop:") for k in run(20_500)["active"])      # under the plan's stop of 20,700
    run(21_800)                                                               # then back over it
    body = daily.read_day(config, "VN30", "2026-11-04")["scans"]
    assert any(a["kind"] == "stop" for a in body["alerts"])
    assert not any(k.startswith("HDB:stop:") for k in body["active"])
    assert body["targets"] == w.holdings and body["met"] == [] and body["ranked_on"] == "2026-11-03"
    [name] = [p.name for p, _ in rank.load_rankings(config, "VN30")]
    assert body["ranking"] == name


@pytest.mark.unit
def test_the_morning_and_the_evening_name_their_ranking(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    _w, bars = _watch(config, monkeypatch, now=EVENING)
    [name] = [p.name for p, _ in rank.load_rankings(config, "VN30")]
    args = {"today": "2026-11-04", "index_bars": lambda c, t: bars, "price": {"HDB": 21_800}.get, "holdings": False}
    daily.morning(config, "VN30", _book(1_000_000), news=False, world_closes=_world, **args)
    daily.evening(config, "VN30", _book(1_000_000), rows=[{"symbol": "HDB", "above_ma50": 0.1}], **args)
    body = daily.read_day(config, "VN30", "2026-11-04")
    assert body["morning"]["ranking"] == body["evening"]["plan"]["ranking"] == name


@pytest.mark.unit
def test_the_market_and_the_plan_s_levels_call_for_a_look(tmp_path, monkeypatch):
    w, _b = _watch({"results_dir": str(tmp_path)}, monkeypatch)
    held = {s: {"shares": 10, "cost": 100} for s in ("A", "B", "C")}
    levels = {s: {"stop": 90} for s in held}
    table = {s: _q(85, 100) for s in held}
    index = {"VNINDEX": {"last": 1640, "prev": 1700, "change": -0.035}}
    _r, alerts, replan = scan.evaluate(w, held, table, index, {"up": 0.05}, levels, MORNING, 10_000)
    assert ("VNINDEX", "cross_cut", "action") in _kinds(alerts) and ("VNINDEX", "fall", "action") in _kinds(alerts)
    assert any("ngưỡng giảm tỷ trọng" in r for r in replan) and any("3 mã đang giữ" in r for r in replan)
    assert any("diện rộng" in r for r in replan)


@pytest.mark.unit
def test_a_scan_marks_what_is_new_and_records_it(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    w, bars = _watch(config, monkeypatch)
    book = _book(1_000_000, TCB=100)
    fills = [{"account": "x", "trade_id": "t", "symbol": "TCB", "side": "sell", "order_shares": 100, "shares": 100, "price": 21_000}]
    run = lambda: scan.run(config, "VN30", book, table=lambda: {"TCB": _q(21_000), "HDB": _q(21_800)},  # noqa: E731
                           index_bars=lambda c, t: bars, capture=lambda: fills)
    first = run()
    assert first.day == "2026-11-04" and first.at == "09:50" and first.executions_added == 1
    assert ("TCB", "to_sell", "watch") in _kinds(first.alerts) and all(a.new for a in first.alerts)
    second = run()
    assert not any(a.new for a in second.alerts) and second.executions_added == 0
    body = daily.read_day(config, "VN30", "2026-11-04")["scans"]
    assert body["runs"] == 2 and len(body["alerts"]) == len(first.alerts)
    assert warehouse.query(config, "SELECT COUNT(*) FROM scan_alerts")[1][0][0] == len(first.alerts)
    assert first.width["up"] == 0 and pd.notna(first.indices["VN30"]["last"])


@pytest.mark.unit
def test_the_evening_does_not_fill_the_paper_account_before_the_close(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    _plan(config, as_of="2026-11-03")
    paper.start(config, "VN30", 10_000_000, day="2026-11-03")
    monkeypatch.setattr(rank, "hanoi_now", lambda: MORNING)
    bars = _closes([1700, 1700], start="2026-11-03")
    result = daily.evening(config, "VN30", None, today="2026-11-04", index_bars=lambda c, t: bars,
                           rows=[{"symbol": "HDB", "above_ma50": 0.1}], holdings=False,
                           paper_minutes=lambda c, d: pytest.fail("no fill before the close"))
    assert result.paper is None and paper.load(config, "VN30")["equity"] == []


@pytest.mark.unit
def test_the_scan_command(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    import cli.main
    from cli.main import app

    config = {"results_dir": str(tmp_path)}
    _w, bars = _watch(config, monkeypatch)
    monkeypatch.setattr("tradingagents.dataflows.config.get_config", lambda: config)
    monkeypatch.setattr(rank, "_index_bars", lambda c, t: bars)
    monkeypatch.setattr(scan, "quotes", lambda basket, symbols: {"HDB": _q(21_800)})
    monkeypatch.setattr(cli.main.console, "width", 200)
    out = CliRunner().invoke(app, ["scan", "VN30"]).output
    assert "Quét 2026-11-04 09:50" in out and "HDB" in out and "trong vùng mua 21,600-22,000" in out
    assert "MỚI" in out


@pytest.mark.unit
def test_a_scan_keeps_its_prices_its_quotes_and_the_index_s_date(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    _w, bars = _watch(config, monkeypatch)
    book = _book(1_000_000, TCB=100, HDB=10)
    table = lambda: {"TCB": _q(21_000, 21_200), "ZZZ": _q(50_000), "HDB": {**_q(21_800), "price": None}}  # noqa: E731
    first = scan.run(config, "VN30", book, table=table, index_bars=lambda c, t: bars)
    scan.run(config, "VN30", book, table=table, index_bars=lambda c, t: bars)
    points = daily.read_day(config, "VN30", "2026-11-04")["scans"]["points"]
    assert len(points) == 1 and points[0] == {"at": "09:50", "prices": {"TCB": 21_000}}   # ZZZ: neither held nor planned
    assert first.quotes["TCB"]["price"] == 21_000 and first.quotes["TCB"]["ref"] == 21_200
    assert "ZZZ" not in first.quotes
    assert "HDB" in first.quotes and "HDB" not in points[0]["prices"]
    assert first.indices["VN30"]["date"] == "2026-11-04"


@pytest.mark.unit
def test_a_scan_does_not_drop_what_another_writer_added_meanwhile(tmp_path):
    config = {"results_dir": str(tmp_path)}
    daily.write_top(config, "VN30", "2026-11-04", "scans", {"runs": 1, "alerts": ["a"]})
    daily.update_top(config, "VN30", "2026-11-04", "scans",
                     lambda kept: {**kept, "runs": kept["runs"] + 1, "alerts": kept["alerts"] + ["b"]})
    assert daily.read_day(config, "VN30", "2026-11-04")["scans"] == {"runs": 2, "alerts": ["a", "b"]}


def _points(config):
    return daily.read_day(config, "VN30", "2026-11-04")["scans"]["points"]


@pytest.mark.unit
def test_a_slow_scan_merging_late_leaves_the_points_in_order(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    _w, bars = _watch(config, monkeypatch)
    book = _book(1_000_000, TCB=100)
    table = lambda: {"TCB": _q(21_000)}  # noqa: E731
    for hour, minute in ((13, 16), (13, 14)):
        monkeypatch.setattr(rank, "hanoi_now", lambda h=hour, m=minute: datetime(2026, 11, 4, h, m, tzinfo=rank.HANOI))
        scan.run(config, "VN30", book, table=table, index_bars=lambda c, t: bars)
    scans = daily.read_day(config, "VN30", "2026-11-04")["scans"]
    assert [p["at"] for p in scans["points"]] == ["13:14", "13:16"]
    assert scans["last_at"] == "13:16" and scans["runs"] == 2
    assert [a["at"] for a in scans["alerts"]] == sorted(a["at"] for a in scans["alerts"])


@pytest.mark.unit
def test_an_empty_point_does_not_overwrite_a_priced_one_of_the_same_minute(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    _w, bars = _watch(config, monkeypatch)
    book = _book(1_000_000, TCB=100)
    scan.run(config, "VN30", book, table=lambda: {"TCB": _q(21_000)}, index_bars=lambda c, t: bars)
    scan.run(config, "VN30", book, table=lambda: {}, index_bars=lambda c, t: bars)
    assert _points(config) == [{"at": "09:50", "prices": {"TCB": 21_000}}]


@pytest.mark.unit
def test_index_levels_compare_the_last_bar_with_the_one_before_it():
    """Before today's bar exists the last bar is an older day: its change is its own, not zero."""
    bars = _closes([1700, 1734], start="2026-11-02")
    out = scan.index_levels("2026-11-04", bars=lambda c, t: bars)
    assert out["VN30"]["date"] == "2026-11-03" and out["VN30"]["prev"] == 1700
    assert out["VN30"]["change"] == pytest.approx(1734 / 1700 - 1)
