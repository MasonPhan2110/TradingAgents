"""The point-in-time backtest: each session of market.db traded with what was known at 08:30."""

import json
import math
import os
import sqlite3
import time
from datetime import datetime

import pandas as pd
import pytest

from tradingagents import guard, paper, rank
from tradingagents.ui import backtest

CAPITAL = 300_000_000
DAYS = ["2026-11-02", "2026-11-03", "2026-11-04"]


@pytest.fixture(autouse=True)
def _hanoi_machine(monkeypatch):
    """The times in these tests are Hanoi's; ranking names and files are read in the machine's zone."""
    if not hasattr(time, "tzset"):              # Windows
        yield
        return
    with monkeypatch.context() as m:
        m.setenv("TZ", "Asia/Ho_Chi_Minh")
        time.tzset()
        yield
    time.tzset()


def _db(path, rows):
    """rows: (symbol, day, close); one flat bar of the morning each, in VND as collect stores them."""
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE IF NOT EXISTS bars_1m "
                "(symbol TEXT, ts TEXT, day TEXT, open REAL, high REAL, low REAL, close REAL, volume INT)")
    con.executemany("INSERT INTO bars_1m VALUES (?,?,?,?,?,?,?,?)",
                    [(s, f"{d} 09:15", d, c, c, c, c, 1_000_000) for s, d, c in rows])
    con.commit()
    con.close()


@pytest.fixture
def config(tmp_path):
    (tmp_path / "results").mkdir()
    _db(tmp_path / "market.db", [("HDB", d, 22_000) for d in DAYS] + [("TCB", d, 30_000) for d in DAYS])
    return {"results_dir": str(tmp_path / "results"), "market_db_path": str(tmp_path / "market.db")}


def _ranking(config, name, symbol="HDB", rule=None, breadth_rules=()):
    """A ranking saved as VN30_<name>.json, 10% of the capital in ``symbol``, one tranche."""
    directory = rank.rankings_dir(config)
    directory.mkdir(parents=True, exist_ok=True)
    stance = {"stance": "neutral", "exposure_pct": 30.0, "reduce_if": "none", "reduce_rule": None,
              "reduce_to_pct": None, "rationale": "test",
              "tranches": [{"pct": 20.0, "trigger": "t", "rule": rule, "breadth_rules": list(breadth_rules)}]}
    pick = {"rank": 1, "symbol": symbol, "weight_pct": 10.0, "action": "buy", "buy_on": 0,
            "entry_zone": "20,000-32,000", "stop": "19,000", "thesis": "test"}
    path = directory / f"VN30_{name}.json"
    path.write_text(json.dumps({"as_of": name[:10], "stance": stance, "picks": [pick]}), encoding="utf-8")
    if "_" in name:                             # written when its name says, in this machine's zone
        _written(path, datetime.strptime(name, "%Y-%m-%d_%H%M%S"))
    return path


def _written(path, moment):
    os.utime(path, (moment.timestamp(), moment.timestamp()))


def _bars(closes):
    """An index_bars fake from {day: close}; every code gets the same."""
    frame = pd.DataFrame({"Date": pd.to_datetime(list(closes)), "Close": list(closes.values())})
    return lambda code, as_of: frame[frame["Date"] <= as_of]


VN30 = _bars({"2026-11-02": 1000.0, "2026-11-03": 1010.0, "2026-11-04": 1020.0})


def _at(day, hour, minute=0):
    return datetime.fromisoformat(f"{day}T{hour:02d}:{minute:02d}:00").replace(tzinfo=rank.HANOI)


def _run(config, index_bars=VN30):
    return backtest.run(config, "VN30", CAPITAL, index_bars=index_bars)


@pytest.mark.unit
def test_an_evening_plan_is_not_traded_that_morning(config):
    _ranking(config, "2026-11-02_231142")
    out = _run(config)
    assert [d["day"] for d in out["days"]] == ["2026-11-03", "2026-11-04"]
    assert [(t["day"], t["time"], t["symbol"], t["side"], t["price"]) for t in out["trades"]][0] == (
        "2026-11-03", "09:15", "HDB", "buy", 22_000)
    assert set(out["trades"][0]) == {"day", "time", "symbol", "side", "shares", "price"}


@pytest.mark.unit
def test_a_plan_saved_after_midnight_counts_that_morning(config):
    early = _ranking(config, "2026-11-03_000256")
    late = _ranking(config, "2026-11-03_124317", symbol="TCB")
    assert rank.watch(config, "VN30", "2026-11-03", now=_at("2026-11-03", 8, 30)).ranking == early.name
    assert rank.watch(config, "VN30", "2026-11-04", now=_at("2026-11-04", 8, 30)).ranking == late.name


@pytest.mark.unit
def test_a_pass_that_ran_past_midnight_is_dated_by_the_day_it_was_saved(config):
    path = _ranking(config, "2026-11-02_000256")          # ranked as of 11-02, written at 00:02 on 11-03
    written = datetime(2026, 11, 3, 0, 2, 56).timestamp()
    os.utime(path, (written, written))
    assert rank.watch(config, "VN30", "2026-11-02", now=_at("2026-11-02", 8, 30)) is None
    assert rank.watch(config, "VN30", "2026-11-03", now=_at("2026-11-03", 8, 30)).ranking == path.name


@pytest.mark.unit
def test_a_ranking_without_a_time_in_its_name_waits_for_the_next_day(config):
    _ranking(config, "2026-11-03")
    assert rank.watch(config, "VN30", "2026-11-03", now=_at("2026-11-03", 8, 30)) is None
    assert rank.watch(config, "VN30", "2026-11-04", now=_at("2026-11-04", 8, 30)) is not None


@pytest.mark.unit
def test_breadth_of_the_day_is_not_read_before_its_close(config):
    _ranking(config, "2026-11-02_231142",
             breadth_rules=[{"measure": "above_ma50", "direction": "above", "level": 50, "sessions": 1}])
    history = [("2026-11-03", {"above_ma50": 0.6})]
    morning = rank.watch(config, "VN30", "2026-11-03", breadth=history, now=_at("2026-11-03", 8, 30))
    assert morning.triggers[0].hit is None and morning.triggers[0].breadth_now is None
    closed = rank.watch(config, "VN30", "2026-11-03", breadth=history, now=_at("2026-11-03", 15))
    assert closed.triggers[0].hit == "2026-11-03"


@pytest.mark.unit
def test_watch_last_close_is_the_previous_session_with_now(config):
    _ranking(config, "2026-11-02_231142", rule={"index": "VN30", "direction": "above", "level": 1005, "sessions": 1})
    t = rank.watch(config, "VN30", "2026-11-03", index_bars=VN30, breadth=[], now=_at("2026-11-03", 8, 30)).triggers[0]
    assert (t.last_close, t.hit) == (1000.0, None)


@pytest.mark.unit
def test_watch_and_place_without_now_are_unchanged(config, monkeypatch):
    path = _ranking(config, "2026-11-03_124317", rule={"index": "VN30", "direction": "above",
                                                       "level": 1005, "sessions": 1})
    monkeypatch.setattr(rank, "hanoi_now", lambda: _at("2026-11-03", 10))
    w = rank.watch(config, "VN30", "2026-11-03", index_bars=VN30, breadth=[])
    # The ranking's time of day is not looked at, and the last close is the live bar.
    assert w.ranking == path.name and (w.triggers[0].last_close, w.triggers[0].hit) == (1010.0, None)
    paper.start(config, "VN30", CAPITAL, day="2026-11-03")
    assert paper.place(config, "VN30", w, "2026-11-03", price={"HDB": 22_000}.get)
    assert paper.load(config, "VN30")["pending"][0]["after"] == "10:00"
    paper.start(config, "VN30", CAPITAL, day="2026-11-03", replace=True)
    paper.place(config, "VN30", w, "2026-11-03", price={"HDB": 22_000}.get, now=_at("2026-11-03", 8, 30))
    assert "after" not in paper.load(config, "VN30")["pending"][0]


@pytest.mark.unit
def test_the_shared_clock_is_never_replaced(config, monkeypatch):
    _ranking(config, "2026-11-02_231142", rule={"index": "VN30", "direction": "above", "level": 2000, "sessions": 1})

    def clock():
        return _at("2026-12-01", 20)

    monkeypatch.setattr(rank, "hanoi_now", clock)
    seen = []

    def index_bars(code, as_of):
        seen.append(rank.hanoi_now)
        return VN30(code, as_of)

    _run(config, index_bars)
    assert seen and all(c is clock for c in seen) and rank.hanoi_now is clock


def _tree(root):
    return {str(p.relative_to(root)): p.read_bytes() if p.is_file() else None for p in root.rglob("*")}


@pytest.mark.unit
def test_nothing_is_written_under_results_dir(config, tmp_path):
    _ranking(config, "2026-11-02_231142")
    paper.start(config, "VN30", 1_000_000, day="2026-11-01")
    before = _tree(tmp_path)
    assert _run(config)["trades"]
    assert _tree(tmp_path) == before


@pytest.mark.unit
def test_a_held_listing_without_bars_keeps_its_last_price(config, tmp_path):
    _db(tmp_path / "market.db", [("TCB", "2026-11-05", 30_000)])      # no HDB that session
    _ranking(config, "2026-11-02_231142")
    before, after = _run(config)["days"][-2:]
    assert after["day"] == "2026-11-05" and after["equity"] == before["equity"]
    assert after["positions"] == before["positions"] and after["positions"][0]["price"] == 22_000


@pytest.mark.unit
def test_the_vn30_is_set_from_the_close_before_the_first_session(config):
    _ranking(config, "2026-11-02_231142")
    out = _run(config)
    assert out["vn30"] is True
    assert [d["vn30"] for d in out["days"]] == [round(CAPITAL * 1.01), round(CAPITAL * 1.02)]
    gap = _run(config, _bars({"2026-11-02": 1000.0, "2026-11-04": 1020.0}))
    assert [d["vn30"] for d in gap["days"]] == [None, round(CAPITAL * 1.02)]


def _no_index(code, as_of):
    raise RuntimeError("down")


@pytest.mark.unit
@pytest.mark.parametrize("index_bars", [_no_index, _bars({"2026-11-03": 1010.0})])
def test_missing_vn30_is_null_not_zero(config, index_bars):
    _ranking(config, "2026-11-02_231142")
    out = _run(config, index_bars)
    assert out["vn30"] is False and [d["vn30"] for d in out["days"]] == [None, None]


@pytest.mark.unit
def test_no_database_and_no_plan_have_reasons(config):
    empty = {"reason": "no_plan", "capital": CAPITAL, "vn30": False, "days": [], "trades": [], "unchecked": []}
    assert _run(config) == empty
    missing = {**config, "market_db_path": config["market_db_path"] + ".none"}
    assert _run(missing) == {**empty, "reason": "no_data"}
    assert not os.path.exists(missing["market_db_path"])


@pytest.mark.unit
def test_index_bars_are_fetched_once_per_code(config):
    _ranking(config, "2026-11-02_231142",
             rule={"index": "VNINDEX", "direction": "above", "level": 2000, "sessions": 1})
    asked = []

    def index_bars(code, as_of):
        asked.append((code, as_of))
        return VN30(code, as_of)

    _run(config, index_bars)
    assert sorted(asked) == [("VN30", "2026-11-04"), ("VNINDEX", "2026-11-04")]


@pytest.fixture
def client(config, tmp_path):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from tradingagents.ui.app import create_app

    return TestClient(create_app(config, "VN30", loop=None, dist=tmp_path / "no-build"), base_url="http://127.0.0.1")


@pytest.mark.unit
def test_backtest_route_checks_capital(client, monkeypatch):
    ran = []
    monkeypatch.setattr(backtest, "run", lambda config, basket, capital: ran.append(capital) or {"capital": capital})
    bad = [9_999_999, 10**12, "abc", True, None, math.nan, 3e8]
    for body in [json.dumps({"capital": c}) for c in bad] + ["", "[]", "{", "{}"]:
        assert client.post("/api/backtest", content=body).status_code == 400, body
    assert client.post("/api/backtest", json={"capital": 10_000_000}).json() == {"capital": 10_000_000}
    assert client.post("/api/backtest", json={"capital": 999_999_999_999}).status_code == 200
    assert ran == [10_000_000, 999_999_999_999]
    cross = client.post("/api/backtest", json={"capital": CAPITAL}, headers={"Origin": "https://evil.example"})
    assert cross.status_code == 403


@pytest.mark.unit
def test_replay_routes_are_gone(client):
    assert client.get("/api/replay").status_code == 404
    for action in ("start", "pause", "resume", "speed", "seek", "stop"):
        assert client.post(f"/api/replay/{action}", json={}).status_code in (404, 405)


@pytest.mark.unit
def test_minute_bars_are_read_in_vnd(tmp_path):
    _db(tmp_path / "m.db", [("HDB", "2026-11-02", 22_300)])
    con = sqlite3.connect(tmp_path / "m.db")
    assert [(m["time"], m["close"]) for m in backtest._minutes(con, "HDB", "2026-11-02")] == [("09:15", 22_300)]
    assert backtest._minutes(con, "FPT", "2026-11-02") is None
    con.close()


@pytest.mark.unit
def test_settling_a_ranking_keeps_the_time_it_was_saved(config):
    path = _ranking(config, "2026-11-02_000256")          # written at 00:02 on 11-03
    path.write_text(json.dumps({**json.loads(path.read_text()), "basket": ["HDB"]}), encoding="utf-8")
    written = datetime(2026, 11, 3, 0, 2, 56).timestamp()
    os.utime(path, (written, written))
    bars = pd.DataFrame({"Date": pd.bdate_range("2026-11-02", periods=rank.HOLDING + 5)}).assign(Close=22.0, Open=22.0)
    closes = pd.Series(1.0, index=bars["Date"])
    assert rank.settle(config, "VN30", today="2027-03-01", load=lambda *a: {"HDB": {"bars": bars}},
                       benchmark=lambda *a: closes) == 1
    assert json.loads(path.read_text())["outcome"] and path.stat().st_mtime == written
    assert rank.watch(config, "VN30", "2026-11-02", now=_at("2026-11-02", 8, 30)) is None


@pytest.mark.unit
def test_the_close_of_a_session_is_its_last_bar(tmp_path):
    con = sqlite3.connect(tmp_path / "m.db")
    con.execute("CREATE TABLE bars_1m (symbol TEXT, ts TEXT, day TEXT, close REAL)")
    con.executemany("INSERT INTO bars_1m VALUES ('HDB',?,'2026-11-02',?)",
                    [("2026-11-02 14:45", 22_200), ("2026-11-02 09:15", 22_000)])
    assert backtest._closes(con, "2026-11-02") == {"HDB": 22_200}
    con.close()


@pytest.mark.unit
def test_the_kill_switch_does_not_stop_a_simulation(config):
    _ranking(config, "2026-11-02_231142")
    config["risk_kill_switch"] = True
    assert _run(config)["trades"]
    assert config["risk_kill_switch"] is True and guard.killed(config)


@pytest.mark.unit
def test_a_session_without_a_plan_places_nothing_and_still_marks_the_account(config, tmp_path):
    # HDB has no bars on 11-03, so that day's order expires and a plan on 11-04 would order again.
    config["market_db_path"] = str(tmp_path / "gap.db")
    _db(tmp_path / "gap.db", [("HDB", "2026-11-02", 22_000), ("TCB", "2026-11-03", 30_000),
                              ("HDB", "2026-11-04", 22_000)])
    _ranking(config, "2026-11-02_231142")
    assert [t["day"] for t in _run(config)["trades"]] == ["2026-11-04"]
    path = _ranking(config, "2026-11-03_120000")          # the latest ranking has no stance
    path.write_text(json.dumps({"as_of": "2026-11-03", "picks": []}), encoding="utf-8")
    _written(path, datetime(2026, 11, 3, 12))
    out = _run(config)
    assert out["trades"] == [] and [(d["day"], d["equity"]) for d in out["days"]] == [
        ("2026-11-03", CAPITAL), ("2026-11-04", CAPITAL)]


@pytest.mark.unit
def test_a_ranking_made_for_a_past_date_waits_until_it_was_written(config):
    path = _ranking(config, "2026-11-10_100000")          # --as-of 11-10, run weeks later
    _written(path, datetime(2026, 12, 1, 10))
    assert rank.watch(config, "VN30", "2026-11-11", now=_at("2026-11-11", 8, 30)) is None
    assert rank.watch(config, "VN30", "2026-12-02", now=_at("2026-12-02", 8, 30)).ranking == path.name


@pytest.mark.unit
def test_the_time_in_a_name_is_this_machines_read_in_hanoi(config, monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    try:
        _ranking(config, "2026-11-03_010000")             # 08:00 in Hanoi
        _ranking(config, "2026-11-03_020000", symbol="TCB")    # 09:00 in Hanoi
        got = rank.watch(config, "VN30", "2026-11-03", now=_at("2026-11-03", 8, 30))
        assert got.ranking == "VN30_2026-11-03_010000.json"
    finally:
        monkeypatch.undo()
        time.tzset()


def _vnindex_down(code, as_of):
    if code == "VNINDEX":
        raise RuntimeError("down")
    return VN30(code, as_of)


@pytest.mark.unit
@pytest.mark.parametrize("index_bars, unchecked", [
    (_vnindex_down, ["VNINDEX"]),
    (lambda code, as_of: VN30(code, as_of) if code == "VN30" else VN30(code, "2000-01-01"), ["VNINDEX"]),
    (VN30, []),
    (_no_index, ["VNINDEX"]),                             # the benchmark alone is not a condition
])
def test_an_index_the_plans_rules_could_not_read_is_named(config, index_bars, unchecked):
    _ranking(config, "2026-11-02_231142",
             rule={"index": "VNINDEX", "direction": "above", "level": 2000, "sessions": 1})
    assert _run(config, index_bars)["unchecked"] == unchecked
