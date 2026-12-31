"""What each screen shows, from the records and the scan loop's latest reading."""

import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from tradingagents import collect, daily, rank
from tradingagents.ui import views
from tradingagents.ui.scanloop import LoopState

DAY = "2026-11-09"
IN_SESSION = datetime(2026, 11, 9, 10, 0, tzinfo=rank.HANOI)
AFTER = datetime(2026, 11, 9, 16, 0, tzinfo=rank.HANOI)


def _records(config):
    for day, closes, prices in (("2026-11-05", {"VNINDEX": 1740.73, "VN30": 1865.23}, {"TCB": 21_950, "HDB": 22_450}),
                                ("2026-11-06", {"VNINDEX": 1725.36, "VN30": 1846.39}, {"TCB": 21_650, "HDB": 22_500})):
        daily.write_day(config, "VN30", day, "evening", {
            "breadth": {"above_ma50": 0.33, "above_ma200": 0.23, "up_20d": 0.53, "foreign_net": -0.057},
            "closes": closes, "rerank": [],
            "plan": {"ranked_on": "2026-11-03", "exposure_pct": 30.0, "triggers": {"1": None, "cut": None}},
            "account": {"cash": 403_969.0, "positions": {
                "TCB": {"shares": 433.0, "price": prices["TCB"], "cost": 22_909.0},
                "HDB": {"shares": 5.0, "price": prices["HDB"], "cost": 21_806.0}}},
            "holdings_review": {"positions": [{"symbol": "TCB", "stop": 20_350.0}]}})
    for day in ("2026-11-05", "2026-11-06"):
        daily.update_top(config, "VN30", day, "evening", lambda body, d=day: {**body, "written_at": f"{d}T15:30:00+07:00"})
    daily.write_day(config, "VN30", "2026-11-06", "morning", {
        "world": [{"name": "Bitcoin", "symbol": "BTC-USD", "kind": "price", "close": 75_942.0, "change": -0.0555,
                   "change_5": -0.0193, "change_20": -0.0682, "date": "2026-11-05"}]})
    folder = rank.rankings_dir(config)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "VN30_2026-11-03_075537.json").write_text(json.dumps({
        "as_of": "2026-11-03", "stance": {"stance": "defensive", "exposure_pct": 30.0, "target_pct": 90.0},
        "picks": [{"symbol": "HDB", "entry_zone": "21.600-22.000", "stop": "20.700"},
                  {"symbol": "GAS", "entry_zone": "75.500-77.500", "stop": "73.000"}]}))


def _live(config):
    daily.write_top(config, "VN30", DAY, "scans", {
        "runs": 2, "last_at": "09:58", "replan": [],
        "indices": {"VNINDEX": {"last": 1730.0, "prev": 1725.36, "change": 0.0027, "date": DAY}},
        "width": {"listings": 30, "up": 0.4, "down": 0.5, "foreign_net": 0.01},
        "alerts": [{"at": "09:56", "level": "watch", "symbol": "TCB", "kind": "to_sell", "message": "cần bán"},
                   {"at": "09:58", "level": "info", "symbol": "HDB", "kind": "in_zone", "message": "trong vùng mua"}],
        "points": [{"at": "09:56", "prices": {"TCB": 21_700, "HDB": 22_400}},
                   {"at": "09:58", "prices": {"TCB": 21_750, "HDB": 22_450}}]})
    book = {"accounts": [{"accountNo": "1", "error": None, "cash": 403_969.0, "holdings": [
        {"symbol": "TCB", "stock": True, "quantity": 433.0, "available": 433.0, "settling": 0.0,
         "avgPrice": 22_909.0, "currentPrice": 21_700.0}]}]}
    result = SimpleNamespace(day=DAY, quotes={"TCB": {"price": 21_750.0, "ref": 21_650.0}})
    state = LoopState(last_try=IN_SESSION, last_ok=IN_SESSION, book=book, book_at=IN_SESSION, result=result)
    return SimpleNamespace(state=state, every=views.EVERY, in_session=lambda now, st=None: True,
                           stale=lambda now, st=None: False)


@pytest.fixture
def config(tmp_path):
    return {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}


@pytest.mark.unit
def test_after_the_close_the_screens_read_the_evening(config):
    _records(config)
    o = views.overview(config, "VN30", None, AFTER)
    vni = o["indices"]["VNINDEX"]
    assert (vni["last"], vni["prev"], vni["kind"], vni["as_of"]) == (1725.36, 1740.73, "close", "2026-11-06")
    assert vni["change"] == pytest.approx(1725.36 / 1740.73 - 1)
    assert o["plan"]["stance"] == "defensive" and o["plan"]["exposure_pct"] == 30.0
    assert o["world"][0]["name"] == "Bitcoin" and o["breadth"]["above_ma50"] == 0.33
    assert o["scan"] == {"running": False}
    a = o["account"]
    assert a["source"] == "close" and a["as_of"] == "2026-11-06"
    assert a["unrealized"] == pytest.approx((21_650 - 22_909) * 433 + (22_500 - 21_806) * 5)
    assert a["day"] == pytest.approx((21_650 - 21_950) * 433 + (22_500 - 22_450) * 5)
    tiles = {t["symbol"]: t for t in o["tiles"]}
    assert list(tiles) == ["TCB", "HDB", "GAS"] and tiles["HDB"]["zone"] == [21_600, 22_000]
    assert tiles["TCB"]["stop"] == 20_350 and tiles["GAS"]["held"] is False


@pytest.mark.unit
def test_in_the_session_the_screens_read_the_scan(config):
    _records(config)
    loop = _live(config)
    o = views.overview(config, "VN30", loop, IN_SESSION)
    assert o["indices"]["VNINDEX"]["kind"] == "live" and o["indices"]["VNINDEX"]["last"] == 1730.0
    assert [a["symbol"] for a in o["alerts"]] == ["HDB", "TCB"]                         # newest first
    assert o["width"]["up"] == 0.4
    tiles = {t["symbol"]: t for t in o["tiles"]}
    assert tiles["TCB"]["points"] == [["09:56", 21_700], ["09:58", 21_750]] and tiles["TCB"]["kind"] == "live"
    assert tiles["TCB"]["alert"] is True and tiles["HDB"]["alert"] is False             # info is not worth a frame
    a = views.account(config, "VN30", loop, IN_SESSION)
    [tcb] = a["rows"]
    assert a["source"] == "live" and tcb["price"] == 21_750 and tcb["ref"] == 21_650 and tcb["available"] == 433
    assert tcb["day"] == pytest.approx(100 * 433) and tcb["stop"] == 20_350
    assert o["scan"]["running"] is True and o["scan"]["next_at"] == "10:02"


@pytest.mark.unit
def test_what_if_goes_through_the_account(config):
    _records(config)
    a = views.account(config, "VN30", None, AFTER, moves={"all_pct": None, "pct": {}, "price": {"TCB": 21_000}})
    tcb = next(r for r in a["rows"] if r["symbol"] == "TCB")
    assert tcb["unrealized"] == pytest.approx((21_000 - 22_909) * 433) and a["change"] == pytest.approx(-650 * 433)


@pytest.mark.unit
def test_after_the_session_the_tiles_read_the_collected_minutes(config):
    _records(config)
    conn = collect.connect(config)
    conn.executemany("INSERT INTO bars_1m (symbol, ts, day, open, high, low, close, volume) VALUES (?,?,?,?,?,?,?,?)",
                     [("TCB", "2026-11-06 09:15", "2026-11-06", 21_650, 21_650, 21_650, 21_650, 100),
                      ("TCB", "2026-11-06 09:16", "2026-11-06", 21_700, 21_700, 21_700, 21_700, 100)])
    conn.commit()
    conn.close()
    tiles = {t["symbol"]: t for t in views.overview(config, "VN30", None, AFTER)["tiles"]}
    assert tiles["TCB"]["points"] == [["09:15", 21_650], ["09:16", 21_700]] and tiles["TCB"]["kind"] == "close"


@pytest.mark.unit
def test_empty_records_say_what_to_run(config):
    o = views.overview(config, "VN30", None, AFTER)
    assert o["indices"] == {} and o["plan"] is None and o["tiles"] == [] and o["alerts"] == []
    assert "tradingagents evening" in o["account"]["message"]
    assert o["tcbs"] == {"signed_in": False, "expires_at": None, "seconds_left": None, "expired": False}


@pytest.mark.unit
def test_the_status_reads_the_sign_in_and_the_last_collect(config, monkeypatch):
    from tradingagents.dataflows.vendors import tcbs

    monkeypatch.setattr(tcbs, "token_claims", lambda: {"exp": AFTER.timestamp() + 1800})
    monkeypatch.setattr(tcbs, "signed_in", lambda: True)
    conn = collect.connect(config)
    conn.execute("INSERT INTO collect_runs (symbol, day, kind, status, rows, requests, detail, at) "
                 "VALUES ('TCB', '2026-11-06', 'bars', 'ok', 10, 1, '', '2026-11-06T16:34:18')")
    conn.commit()
    conn.close()
    s = views.status({**config, "docgraph_url": "http://127.0.0.1:8088"}, None, AFTER)
    assert s["tcbs"]["signed_in"] is True and s["tcbs"]["seconds_left"] == 1800
    assert s["docgraph"] == {"configured": True, "url": "http://127.0.0.1:8088"}
    assert s["collect"] == {"day": "2026-11-06", "at": "2026-11-06T16:34:18"}


@pytest.mark.unit
def test_a_scan_s_price_is_no_close_once_the_evening_is_written(config):
    _records(config)
    _live(config)       # writes today's scans, whose points the tiles then read
    daily.write_day(config, "VN30", DAY, "evening", {"closes": {"VNINDEX": 1730.0}, "account": {"cash": 1.0, "positions": {}}})
    tiles = {t["symbol"]: t for t in views.overview(config, "VN30", None, AFTER)["tiles"]}
    assert tiles["HDB"]["points"] and tiles["HDB"]["kind"] == "last"         # a scan price is no close


@pytest.mark.unit
def test_the_evening_s_price_is_the_close_not_the_last_scan_s(config):
    _records(config)
    loop = _live(config)        # the last scan: TCB 21,750, HDB 22,450
    daily.write_day(config, "VN30", DAY, "evening", {"closes": {}, "account": {"cash": 1.0, "positions": {
        "TCB": {"shares": 433.0, "price": 21_600.0, "cost": 22_909.0}}}})
    for reading in (None, loop):
        tcb, hdb = _tile(config, "TCB", reading), _tile(config, "HDB", reading)
        assert (tcb["price"], tcb["ref"], tcb["kind"], tcb["as_of"]) == (21_600, 21_650, "close", DAY)
        assert (hdb["price"], hdb["kind"], hdb["as_of"]) == (22_450, "last", f"{DAY} 09:58")
    for symbol, price in (("TCB", 21_600), ("HDB", 22_450)):
        data = views.chart(config, "VN30", symbol, None, AFTER)
        assert data["kind"] == data["tile"]["kind"] and data["today"]["candle"]["c"] == price


@pytest.mark.unit
def test_a_record_s_price_keeps_the_record_s_date(config):
    _records(config)
    conn = collect.connect(config)
    conn.execute("INSERT INTO bars_1m (symbol, ts, day, open, high, low, close, volume) "
                 "VALUES ('TCB','2026-11-05 09:15','2026-11-05',1,1,1,21000,1)")
    conn.commit()
    conn.close()
    t = _tile(config, "TCB")
    assert (t["price"], t["kind"], t["as_of"]) == (21_650, "close", "2026-11-06")


LATE = datetime(2026, 11, 9, 15, 30, tzinfo=rank.HANOI)


class _Once:
    """A loop whose ``state`` is a new object at every read."""

    every = views.EVERY

    def __init__(self, config):
        self.reads, self.config, self.seen = 0, config, []

    @property
    def state(self):
        self.reads += 1
        base = _live(self.config).state
        return LoopState(last_try=base.last_try, last_ok=IN_SESSION.replace(minute=self.reads), book=base.book,
                         book_at=base.book_at, result=base.result)

    def in_session(self, now, st=None):
        self.seen.append(st)
        return True

    def stale(self, now, st=None):
        self.seen.append(st)
        return False


@pytest.mark.unit
def test_a_screen_reads_the_loop_state_once(config):
    _records(config)
    loop = _Once(config)
    o = views.overview(config, "VN30", loop, IN_SESSION)
    assert loop.reads == 1 and o["scan"]["last_ok"] == "10:01" and o["account"]["source"] == "live"
    assert all(st.last_ok.minute == 1 for st in loop.seen)
    loop = _Once(config)
    views.status(config, loop, IN_SESSION)
    assert loop.reads == 1


@pytest.mark.unit
def test_recent_keeps_the_last_days_up_to_the_day(config):
    for d in ("2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-09"):
        daily.write_top(config, "VN30", d, "note", d)
    days = views._recent(config, "VN30", "2026-11-05", keep=3)
    assert [d for d, _ in days] == ["2026-11-03", "2026-11-04", "2026-11-05"]
    assert views._recent(config, "VN30", "2026-11-09")[-1][0] == "2026-11-09"


@pytest.mark.unit
def test_after_the_close_the_days_trades_count(config):
    _records(config)
    daily.write_top(config, "VN30", "2026-11-06", "executions", {"trades": [
        {"symbol": "TCB", "side": "buy", "shares": 33, "price": 21_500, "trade_id": "a"}]})
    a = views.account(config, "VN30", None, AFTER)
    tcb = next(r for r in a["rows"] if r["symbol"] == "TCB")
    assert tcb["day"] == pytest.approx((21_650 - 21_950) * 400 + (21_650 - 21_500) * 33)
    assert a["ref_as_of"] == "2026-11-05" and a["as_of"] == "2026-11-06"
    assert views.overview(config, "VN30", None, AFTER)["indices"]["VNINDEX"]["prev_as_of"] == "2026-11-05"


@pytest.mark.unit
def test_zones_keep_only_levels_near_the_price():
    ranking = {"picks": [{"symbol": "HDB", "entry_zone": "khi VN30 về 1.850, 21.600-22.000"},
                         {"symbol": "GAS"}]}
    assert views._zones(ranking, {"HDB": 22_000})["HDB"] == [21_600, 22_000]
    assert "GAS" not in views._zones(ranking, {"GAS": 75_000})


@pytest.mark.unit
def test_after_three_the_scan_is_the_last_level_not_live(config):
    _records(config)
    _live(config)
    o = views.overview(config, "VN30", None, LATE)
    assert o["indices"]["VNINDEX"]["kind"] == "last"
    tiles = {t["symbol"]: t for t in o["tiles"]}
    assert tiles["HDB"]["kind"] == "last" and tiles["HDB"]["as_of"] == f"{DAY} 09:58"


@pytest.mark.unit
def test_a_zero_reference_is_no_number(config):
    _records(config)
    loop = _live(config)
    loop.state.result.quotes["TCB"] = {"price": 21_750.0, "ref": 0}
    [tcb] = views.account(config, "VN30", loop, IN_SESSION)["rows"]
    assert tcb["ref"] is None and tcb["day"] is None


@pytest.mark.unit
def test_an_expired_token_is_not_a_sign_in(config, monkeypatch):
    from tradingagents.dataflows.vendors import tcbs

    monkeypatch.setattr(tcbs, "token_claims", lambda: {"exp": AFTER.timestamp() - 60})
    monkeypatch.setattr(tcbs, "signed_in", lambda: True)
    t = views.status(config, None, AFTER)["tcbs"]
    assert t["expired"] is True and t["signed_in"] is False and t["seconds_left"] == 0


@pytest.mark.unit
def test_an_index_with_an_older_bar_is_a_close_of_that_day(config):
    _records(config)
    daily.write_top(config, "VN30", DAY, "scans", {
        "last_at": "09:04", "indices": {"VNINDEX": {"last": 1725.36, "prev": 1740.73, "change": -0.0088, "date": "2026-11-06"}}})
    vni = views.overview(config, "VN30", None, IN_SESSION)["indices"]["VNINDEX"]
    assert vni["kind"] == "close" and vni["as_of"] == "2026-11-06" and vni["change"] == -0.0088


@pytest.mark.unit
def test_a_held_tile_without_scan_points_after_the_evening_fallback_says_close(config):
    _records(config)
    daily.write_top(config, "VN30", DAY, "scans", {
        "last_at": "09:58", "points": [{"at": "09:58", "prices": {"GAS": 76_000}}]})
    tiles = {t["symbol"]: t for t in views.overview(config, "VN30", None, IN_SESSION)["tiles"]}
    assert tiles["TCB"]["kind"] == "close" and tiles["TCB"]["as_of"] == "2026-11-06" and tiles["TCB"]["price"] == 21_650
    assert tiles["GAS"]["kind"] == "live" and tiles["GAS"]["as_of"] == f"{DAY} 09:58"


@pytest.mark.unit
def test_a_held_tile_with_points_takes_the_last_point_not_the_evening_price(config):
    _records(config)
    _live(config)
    tiles = {t["symbol"]: t for t in views.overview(config, "VN30", None, IN_SESSION)["tiles"]}
    assert tiles["TCB"]["kind"] == "live" and tiles["TCB"]["price"] == 21_750 and tiles["TCB"]["ref"] is None


@pytest.mark.unit
def test_after_the_close_with_the_evening_written_the_account_is_the_evening(config):
    _records(config)
    loop = _live(config)
    daily.write_day(config, "VN30", DAY, "evening", {"closes": {}, "account": {"cash": 5.0, "positions": {
        "TCB": {"shares": 433.0, "price": 21_600.0, "cost": 22_909.0}}}})
    a = views.account(config, "VN30", loop, LATE)
    assert a["source"] == "close" and a["as_of"] == DAY and a["rows"][0]["price"] == 21_600


@pytest.mark.unit
def test_after_the_close_without_the_evening_the_book_is_the_last_reading(config):
    _records(config)
    loop = _live(config)
    a = views.account(config, "VN30", loop, LATE)
    assert a["source"] == "last" and a["rows"][0]["price"] == 21_750
    tiles = {t["symbol"]: t for t in views.overview(config, "VN30", loop, LATE)["tiles"]}
    assert tiles["TCB"]["kind"] == "last" and tiles["TCB"]["price"] == 21_750 and tiles["TCB"]["ref"] == 21_650


@pytest.mark.unit
def test_a_token_expiry_that_is_not_a_number_is_missing(config, monkeypatch):
    from tradingagents.dataflows.vendors import tcbs

    monkeypatch.setattr(tcbs, "token_claims", lambda: {"exp": "soon"})
    monkeypatch.setattr(tcbs, "signed_in", lambda: True)
    t = views.status(config, None, AFTER)["tcbs"]
    assert t == {"signed_in": True, "expires_at": None, "seconds_left": None, "expired": False}


def _make_bars_db(path):
    """Create a test market.db with known bars_1m rows for 2 symbols across 2 days."""
    import sqlite3

    from tradingagents.collect import SCHEMA
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    # TCB: 2 days, 3 bars each day
    for day, bars in [
        ("2026-10-15", [(21000, 21200, 20900, 21100, 1000), (21100, 21300, 21000, 21200, 2000), (21200, 21250, 21050, 21150, 1500)]),
        ("2026-10-16", [(21200, 21400, 21100, 21300, 3000), (21300, 21350, 21200, 21250, 2500), (21250, 21500, 21200, 21450, 4000)]),
    ]:
        for i, (o, h, lo, c, v) in enumerate(bars):
            ts = f"{day}T09:{15 + i}:00"
            conn.execute("INSERT INTO bars_1m VALUES (?,?,?,?,?,?,?,?)", ("TCB", ts, day, o, h, lo, c, v))
    # HDB: 1 day only
    conn.execute("INSERT INTO bars_1m VALUES (?,?,?,?,?,?,?,?)", ("HDB", "2026-10-15T09:15:00", "2026-10-15", 22000, 22100, 21900, 22050, 500))
    conn.commit()
    conn.close()
    return path


@pytest.mark.unit
def test_daily_bars_aggregates_1m_to_daily():
    import os
    import tempfile

    from tradingagents.collect import daily_bars
    db = _make_bars_db(os.path.join(tempfile.mkdtemp(), "market.db"))
    rows = daily_bars(db, ["TCB", "HDB"])
    tcb = [r for r in rows if r["symbol"] == "TCB"]
    assert len(tcb) == 2
    d1 = tcb[0]  # 2026-10-15
    assert d1["day"] == "2026-10-15"
    assert d1["open"] == 21000    # first bar's open
    assert d1["high"] == 21300    # max high across bars
    assert d1["low"] == 20900     # min low across bars
    assert d1["close"] == 21150   # last bar's close
    assert d1["volume"] == 4500   # sum of volumes
    d2 = tcb[1]  # 2026-10-16
    assert d2["open"] == 21200
    assert d2["close"] == 21450
    hdb = [r for r in rows if r["symbol"] == "HDB"]
    assert len(hdb) == 1 and hdb[0]["open"] == 22000


@pytest.mark.unit
def test_daily_bars_empty_when_no_db():
    from tradingagents.collect import daily_bars
    assert daily_bars("/nonexistent/market.db", ["TCB"]) == []


@pytest.mark.unit
def test_daily_bars_empty_symbols():
    from tradingagents.collect import daily_bars
    assert daily_bars("/any/path", []) == []


# --- chart ---------------------------------------------------------------------------------------

def _chart_records(config, bars=True):
    _records(config)
    daily.write_top(config, "VN30", "2026-11-04", "executions", {"trades": [
        {"symbol": "TCB", "side": "buy", "shares": 400, "price": 22_900.0, "time": "2026-11-04T09:54:11"},
        {"symbol": "TCB", "side": "O", "shares": 33, "price": 22_950.0, "time": "2026-11-04T10:30:00"},
        {"symbol": "HDB", "side": "sell", "shares": 5, "price": 22_000.0, "time": "2026-11-04T11:00:00"}]})
    daily.write_top(config, "VN30", DAY, "scans", {
        "runs": 1, "last_at": "09:58", "replan": [],
        "alerts": [{"at": "09:56", "level": "watch", "symbol": "TCB", "kind": "to_sell", "message": "cần bán"},
                   {"at": "09:58", "level": "info", "symbol": "HDB", "kind": "in_zone", "message": "trong vùng"}],
        "points": [{"at": "09:56", "prices": {"TCB": 21_700, "HDB": 22_400}},
                   {"at": "09:58", "prices": {"TCB": 21_750, "HDB": 22_450}}]})
    from tradingagents import paper
    paper.save(config, "VN30", {"trades": [
        {"day": "2026-11-05", "symbol": "HDB", "side": "buy", "shares": 100, "price": 22_000.0, "time": "09:20"},
        {"day": "2026-11-05", "symbol": "TCB", "side": "buy", "shares": 10, "price": 21_900.0, "time": "09:30"}]})
    if bars:
        conn = collect.connect(config)
        conn.executemany("INSERT INTO bars_1m (symbol, ts, day, open, high, low, close, volume) VALUES (?,?,?,?,?,?,?,?)",
                         [("TCB", "2026-11-05 09:15", "2026-11-05", 21_900, 22_000, 21_800, 21_950, 100),
                          ("TCB", "2026-11-05 09:16", "2026-11-05", 21_950, 22_100, 21_900, 22_050, 200)])
        conn.commit()
        conn.close()


@pytest.fixture
def config_with_bars(config):
    _chart_records(config)
    return config


@pytest.mark.unit
def test_chart_daily_returns_candles_and_levels(config_with_bars):
    data = views.chart(config_with_bars, "VN30", "TCB", loop=None, now=AFTER)
    assert data["symbol"] == "TCB" and data["tf"] == "day" and data["held"] is True
    assert data["candles"] == [{"t": "2026-11-05", "o": 21_900, "h": 22_100, "l": 21_800, "c": 22_050, "v": 300}]
    assert data["levels"]["stop"] == 20_350 and data["levels"]["entry_zone"] is None
    assert data["levels"]["cost"] == 22_909.0
    assert [a["kind"] for a in data["alerts"]] == ["to_sell"]


@pytest.mark.unit
def test_chart_planned_symbol_has_entry_zone(config_with_bars):
    data = views.chart(config_with_bars, "VN30", "GAS", loop=None, now=AFTER)
    assert data["held"] is False and data["levels"]["entry_zone"] == [75_500, 77_500]
    assert views.chart(config_with_bars, "VN30", "HDB", loop=None, now=AFTER)["levels"]["entry_zone"] == [21_600, 22_000]


@pytest.mark.unit
def test_chart_unknown_symbol_returns_none(config_with_bars):
    assert views.chart(config_with_bars, "VN30", "FPT", loop=None, now=AFTER) is None


@pytest.mark.unit
@pytest.mark.parametrize("now", [AFTER, IN_SESSION])
def test_a_listing_outside_the_plan_has_a_chart_once_it_has_candles(config_with_bars, now):
    conn = collect.connect(config_with_bars)
    conn.execute("INSERT INTO bars_1m (symbol, ts, day, open, high, low, close, volume) "
                 "VALUES ('FPT', '2026-11-05 09:15', '2026-11-05', 90000, 91000, 89000, 90500, 100)")
    conn.commit()
    conn.close()
    # sold since: a review of it is still on record, and is not a level in force
    daily.update_top(config_with_bars, "VN30", "2026-11-05", "evening", lambda ev: {**ev, "holdings_review": {
        "positions": [{"symbol": "FPT", "action": "sell", "stop": 88_000.0, "take_profit": 99_000.0}]}})
    daily.update_top(config_with_bars, "VN30", "2026-11-06", "evening", lambda ev: {**ev, "holdings_review": None})
    data = views.chart(config_with_bars, "VN30", "fpt", loop=None, now=now)
    assert data["candles"] == [{"t": "2026-11-05", "o": 90_000, "h": 91_000, "l": 89_000, "c": 90_500, "v": 100}]
    assert data["levels"] == {"entry_zone": None, "stop": None, "take_profit": None, "cost": None}
    assert (data["held"], data["plan_reason"], data["today"], data["as_of"]) == (False, None, None, "2026-11-05")
    tile = data["tile"]
    assert (tile["symbol"], tile["held"], tile["price"], tile["kind"]) == ("FPT", False, 90_500, "close")
    assert {k: tile[k] for k in ("action", "buy_on", "zone", "stop", "plan_stop", "session_stop", "take_profit", "review",
                                 "todo", "target", "waiting_for", "order")} == dict.fromkeys(
        ("action", "buy_on", "zone", "stop", "plan_stop", "session_stop", "take_profit", "review", "todo", "target",
         "waiting_for", "order"))


@pytest.mark.unit
def test_chart_trades_are_filtered_and_separate(config_with_bars):
    data = views.chart(config_with_bars, "VN30", "TCB", loop=None, now=AFTER)
    assert data["real_trades"] == [
        {"day": "2026-11-04", "time": "09:54", "side": "buy", "price": 22_900.0, "shares": 400, "odd": False},
        {"day": "2026-11-04", "time": "10:30", "side": "buy", "price": 22_950.0, "shares": 33, "odd": True}]
    assert data["paper_trades"] == [
        {"day": "2026-11-05", "time": "09:30", "side": "buy", "price": 21_900.0, "shares": 10}]


@pytest.mark.unit
def test_chart_today_from_scan_points(config_with_bars):
    data = views.chart(config_with_bars, "VN30", "TCB", loop=None, now=IN_SESSION)
    t = data["today"]
    assert t["source"] == "scan" and t["points"] == [["09:56", 21_700], ["09:58", 21_750]]
    assert (t["candle"]["o"], t["candle"]["h"], t["candle"]["l"], t["candle"]["c"]) == (21_700, 21_750, 21_700, 21_750)
    assert data["kind"] == "live"


@pytest.mark.unit
def test_chart_no_db_still_returns_levels_and_alerts(config):
    _chart_records(config, bars=False)
    data = views.chart(config, "VN30", "TCB", loop=None, now=AFTER)
    assert data["candles"] == [] and data["levels"]["stop"] == 20_350 and len(data["alerts"]) == 1


@pytest.mark.unit
def test_chart_odd_lot_marker_is_a_buy_flagged_odd(config_with_bars):
    data = views.chart(config_with_bars, "VN30", "TCB", loop=None, now=AFTER)
    odds = [t for t in data["real_trades"] if t["odd"]]
    assert len(odds) == 1 and odds[0]["side"] == "buy" and odds[0]["shares"] == 33
    assert all(t["side"] in ("buy", "sell") for t in data["real_trades"])


@pytest.mark.unit
def test_chart_paper_only_symbol(config_with_bars):
    from tradingagents import paper
    paper.save(config_with_bars, "VN30", {"trades": [
        {"day": "2026-11-05", "symbol": "GAS", "side": "buy", "shares": 100, "price": 76_000.0, "time": "09:40"}]})
    data = views.chart(config_with_bars, "VN30", "GAS", loop=None, now=AFTER)
    assert data["real_trades"] == []
    assert [t["shares"] for t in data["paper_trades"]] == [100]


@pytest.mark.unit
def test_chart_without_the_market_db_has_no_candles_but_levels(config):
    _chart_records(config, bars=False)
    data = views.chart(config, "VN30", "GAS", loop=None, now=AFTER)
    assert data["candles"] == [] and data["levels"]["entry_zone"] == [75_500, 77_500]


# --- tile pick fields --------------------------------------------------------


@pytest.mark.unit
def test_tiles_carry_pick_action_and_buy_on(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "m.db")}
    ranking = {"picks": [
        {"symbol": "TCB", "action": "hold", "buy_on": 0, "entry_zone": "24,000-24,500",
         "stop": "23,000", "weight_pct": 30, "rank": 1, "reason": ""},
        {"symbol": "MBB", "action": "buy", "buy_on": 1, "entry_zone": "18,500-19,000",
         "stop": "17,500", "weight_pct": 20, "rank": 2, "reason": ""},
    ]}
    acc = {"source": None, "rows": [
        {"symbol": "TCB", "price": 25000, "ref": 25200, "cost": 24000,
         "weight": 0.3, "stop": 23000, "shares": 400, "available": 400, "settling": 0}
    ]}
    tiles = views._tiles(config, [], acc, ranking, "2026-11-12", "open")
    tcb = next(t for t in tiles if t["symbol"] == "TCB")
    assert tcb["action"] == "hold"
    assert tcb["buy_on"] == 0
    mbb = next(t for t in tiles if t["symbol"] == "MBB")
    assert mbb["action"] == "buy"
    assert mbb["buy_on"] == 1
    assert mbb["entry_zone"] is not None and len(mbb["entry_zone"]) == 2


@pytest.mark.unit
def test_tiles_no_ranking_gives_null_pick_fields(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "m.db")}
    acc = {"source": None, "rows": [
        {"symbol": "TCB", "price": 25000, "ref": 25200, "cost": 24000,
         "weight": 0.3, "stop": 23000, "shares": 400, "available": 400, "settling": 0}
    ]}
    tiles = views._tiles(config, [], acc, {}, "2026-11-12", "open")
    tcb = next(t for t in tiles if t["symbol"] == "TCB")
    assert tcb["action"] is None
    assert tcb["buy_on"] is None
    assert tcb["entry_zone"] is None


# --- what the two screens read --------------------------------------------------------------------

RANKED = "2026-11-04"
PLANNED, REPLANNED = f"VN30_{RANKED}_080000.json", f"VN30_{RANKED}_160000.json"


def _pick(symbol, action="add", buy_on=0, stop="20.700", weight=100):
    return {"symbol": symbol, "action": action, "buy_on": buy_on, "stop": stop, "weight_pct": weight, "rank": 1,
            "entry_zone": "21.600-22.000", "reason": f"vì {symbol}"}


def _planned(config, *picks, tranches=(), name=PLANNED):
    """A later ranking than ``_records``'s, with a stance."""
    folder = rank.rankings_dir(config)
    (folder / name).write_text(json.dumps({
        "as_of": RANKED, "picks": list(picks),
        "stance": {"stance": "neutral", "exposure_pct": 30.0, "tranches": list(tranches),
                   "reduce_if": "gãy đáy", "rationale": "-"}}))


def _record(config, day, part, **changes):
    daily.update_top(config, "VN30", day, part, lambda body: {**(body or {}), **changes})


def _tile(config, symbol, loop=None, now=AFTER):
    return next(t for t in views.overview(config, "VN30", loop, now)["tiles"] if t["symbol"] == symbol)


@pytest.mark.unit
def test_a_holding_outside_the_plan_is_due_for_sale(config):
    _records(config)
    _planned(config, _pick("HDB", "hold"))
    _record(config, "2026-11-06", "evening",
            holdings_review={"positions": [{"symbol": "TCB", "action": "hold", "stop": 20_350.0}]})
    t = _tile(config, "TCB")
    assert t["todo"] == "sell" and t["review"] == {"action": "hold", "day": "2026-11-06"}
    assert t["shares"] == 433 and t["value"] == 433 * 21_650 and t["available"] is None
    assert t["unrealized"] == pytest.approx((21_650 - 22_909) * 433)
    assert t["unrealized_pct"] == pytest.approx(21_650 / 22_909 - 1)
    assert t["day"] == pytest.approx(-300 * 433) and t["at_stop"] == pytest.approx((20_350 - 22_909) * 433)


@pytest.mark.unit
def test_without_a_stance_nothing_is_due(config):
    _records(config)
    (rank.rankings_dir(config) / f"VN30_{RANKED}_080000.json").write_text(json.dumps(
        {"as_of": RANKED, "picks": [_pick("HDB")]}))
    for symbol in ("TCB", "HDB"):
        t = _tile(config, symbol)
        assert t["todo"] is None and t["target"] is None and t["waiting_for"] is None


@pytest.mark.unit
def test_an_unheld_pick_shows_the_plan_s_stop(config):
    _records(config)
    t = _tile(config, "GAS")
    assert t["stop"] == 73_000 and t["session_stop"] == 73_000 and t["shares"] is None and t["value"] is None


@pytest.mark.unit
def test_the_day_s_targets_come_from_the_scan_then_the_evening_then_the_plan(config):
    _records(config)
    _planned(config, _pick("HDB"))
    assert _tile(config, "HDB")["target"] == pytest.approx(0.30)        # rank.allocate
    plan = {"ranked_on": RANKED, "triggers": {"cut": None}, "holdings": {"HDB": 20.0}}
    _record(config, "2026-11-06", "evening", plan=plan)
    assert _tile(config, "HDB")["target"] == pytest.approx(0.20)
    daily.write_top(config, "VN30", DAY, "scans", {"ranked_on": "2026-11-03", "targets": {"HDB": 10.0}, "met": []})
    assert _tile(config, "HDB")["target"] == pytest.approx(0.20)        # another ranking's scan
    daily.write_top(config, "VN30", DAY, "scans", {"ranked_on": RANKED, "targets": {"HDB": 10.0}, "met": []})
    t = _tile(config, "HDB")
    assert t["target"] == pytest.approx(0.10) and t["todo"] == "buy"


@pytest.mark.unit
def test_a_met_tranche_of_the_evening_makes_its_pick_due(config):
    _records(config)
    _planned(config, _pick("GAS", "buy", buy_on=1), tranches=[{"pct": 20, "trigger": "vượt đỉnh"}])
    assert _tile(config, "GAS")["todo"] == "wait"
    _record(config, "2026-11-06", "evening",
            plan={"ranked_on": RANKED, "triggers": {"1": "2026-11-06", "cut": None}, "holdings": {"GAS": 20.0}})
    t = _tile(config, "GAS")
    assert t["todo"] == "buy" and t["waiting_for"] is None


@pytest.mark.unit
def test_a_ranking_that_cannot_be_read_has_no_targets(config):
    _records(config)
    _planned(config, {"symbol": "HDB"})
    t = _tile(config, "HDB")
    assert t["target"] is None and t["todo"] is None


@pytest.mark.unit
def test_a_buy_without_cash_waits(config):
    _records(config)
    _planned(config, _pick("HDB"))
    _record(config, "2026-11-06", "evening", account={"cash": 12_000.0, "positions": {
        "HDB": {"shares": 5.0, "price": 29_750.0, "cost": 21_806.0},
        "TCB": {"shares": 433.0, "price": 21_650.0, "cost": 22_909.0}}})
    t = _tile(config, "HDB")
    assert t["todo"] == "wait" and t["waiting_for"] == {"kind": "cash"}


@pytest.mark.unit
@pytest.mark.parametrize("stop", ["21.650", "22.000"])     # TCB is at 21,650: at the plan's stop, or under it
def test_a_buy_under_the_plan_s_stop_waits_for_it(config, stop):
    _records(config)
    _planned(config, _pick("TCB", stop=stop, weight=100))
    _record(config, "2026-11-06", "evening",
            plan={"ranked_on": RANKED, "triggers": {}, "holdings": {"TCB": 100.0}},
            account={"cash": 5_000_000.0, "positions": {"TCB": {"shares": 100.0, "price": 21_650.0, "cost": 22_909.0},
                                                        "HDB": {"shares": 500.0, "price": 29_750.0, "cost": 21_806.0}}})
    _record(config, DAY, "morning", guard=[{"symbol": "TCB", "side": "buy", "shares": 100}], ranking=PLANNED)
    t = _tile(config, "TCB")
    assert (t["todo"], t["waiting_for"], t["order"]) == ("wait", {"kind": "stop"}, None)


@pytest.mark.unit
def test_a_waiting_pick_carries_its_breadth_rules(config):
    _records(config)
    rule = {"measure": "above_ma50", "direction": "above", "level": 40.0, "sessions": 3}
    _planned(config, _pick("GAS", "buy", buy_on=1),
             tranches=[{"pct": 20, "trigger": "độ rộng hồi", "breadth_rules": [rule]}])
    w = _tile(config, "GAS")["waiting_for"]
    assert w == {"kind": "tranche", "tranche": 1, "price": None, "breadth": [rule], "text": "độ rộng hồi"}


@pytest.mark.unit
def test_the_order_is_this_morning_s_and_on_the_same_side(config):
    _records(config)
    _planned(config, _pick("HDB"))
    guard = lambda side, shares: [{"symbol": "HDB", "side": side, "shares": shares}]  # noqa: E731
    _record(config, "2026-11-06", "morning", guard=guard("buy", 10))        # yesterday's
    assert _tile(config, "HDB")["order"] is None
    for side, shares, expected in (("sell", 10, None), ("buy", 0, None), ("buy", 10, {"side": "buy", "shares": 10})):
        _record(config, DAY, "morning", guard=guard(side, shares), ranking=PLANNED)
        assert _tile(config, "HDB")["order"] == expected


# --- one ranking, one plan ------------------------------------------------------------------------

@pytest.mark.unit
def test_an_order_of_another_ranking_s_morning_is_not_shown(config):
    _records(config)
    _planned(config, _pick("HDB"))
    order = [{"symbol": "HDB", "side": "buy", "shares": 10}]
    for ranking in ("VN30_2026-11-03_075537.json", None):          # the plan before; a record that names none
        _record(config, DAY, "morning", guard=order, ranking=ranking)
        assert _tile(config, "HDB")["order"] is None
    _record(config, DAY, "morning", guard=order, ranking=PLANNED)
    assert _tile(config, "HDB")["order"] == {"side": "buy", "shares": 10}


@pytest.mark.unit
def test_two_rankings_of_one_date_do_not_share_their_targets(config):
    _records(config)
    _planned(config, _pick("HDB"), name=PLANNED)
    _planned(config, _pick("HDB"), name=REPLANNED)
    scans = {"ranked_on": RANKED, "targets": {"HDB": 0.0}, "met": []}
    evening = {"ranked_on": RANKED, "triggers": {"cut": None}, "holdings": {"HDB": 0.0}}
    for older in ({"ranking": PLANNED}, {}):                        # the first ranking's; a record from before the name
        daily.write_top(config, "VN30", DAY, "scans", {**scans, **older})
        _record(config, "2026-11-06", "evening", plan={**evening, **older})
        t = _tile(config, "HDB")
        assert t["target"] == pytest.approx(0.30) and t["todo"] == "buy", older
    _record(config, "2026-11-06", "evening", plan={**evening, "holdings": {"HDB": 20.0}, "ranking": REPLANNED})
    assert _tile(config, "HDB")["target"] == pytest.approx(0.20)
    daily.write_top(config, "VN30", DAY, "scans", {**scans, "targets": {"HDB": 10.0}, "ranking": REPLANNED})
    assert _tile(config, "HDB")["target"] == pytest.approx(0.10)


@pytest.mark.unit
def test_the_plan_s_figures_are_never_the_old_plan_s(config):
    _records(config)
    _planned(config, _pick("HDB"), name=PLANNED)
    _planned(config, _pick("HDB"), name=REPLANNED)
    plan = {"ranked_on": RANKED, "exposure_pct": 60.0, "triggers": {"1": "2026-11-06"}, "holdings": {}}
    daily.write_top(config, "VN30", DAY, "scans", {"ranked_on": RANKED, "ranking": PLANNED, "replan": ["cũ, từ lần quét"]})
    for older in ({"ranking": PLANNED}, {}):
        _record(config, "2026-11-06", "evening", plan={**plan, **older}, rerank=["cũ"])
        o = views.overview(config, "VN30", None, AFTER)
        assert (o["plan"]["exposure_pct"], o["plan"]["triggers"], o["rerank"]) == (30.0, {}, []), older
    _record(config, "2026-11-06", "evening", plan={**plan, "ranking": REPLANNED}, rerank=["mới"])
    o = views.overview(config, "VN30", None, AFTER)
    assert (o["plan"]["exposure_pct"], o["plan"]["triggers"], o["rerank"]) == (60.0, {"1": "2026-11-06"}, ["mới"])


@pytest.mark.unit
def test_an_early_evening_run_gives_no_re_rank_signal(config):
    _records(config)
    _record(config, "2026-11-06", "evening", rerank=["chạy sớm"])
    assert views.overview(config, "VN30", None, _at(8, 30))["rerank"] == ["chạy sớm"]
    _record(config, "2026-11-06", "evening", written_at="2026-11-06T14:40:00+07:00")
    assert views.overview(config, "VN30", None, _at(8, 30))["rerank"] == []


# --- a past day's evening written before its close ------------------------------------------------

@pytest.mark.unit
def test_a_past_day_s_early_evening_keeps_its_holdings_but_is_no_close(config):
    _records(config)
    _record(config, "2026-11-06", "evening", written_at="2026-11-06T14:40:00+07:00")
    o = views.overview(config, "VN30", None, _at(8, 30))
    assert o["price"] == {"kind": "close", "at": "2026-11-05"}
    assert (o["account"]["source"], o["account"]["as_of"]) == ("last", "2026-11-06T14:40")
    assert o["account"]["ref_as_of"] == "2026-11-05"
    held = {t["symbol"]: t for t in o["tiles"] if t["held"]}
    assert set(held) == {"TCB", "HDB"} and held["TCB"]["price"] == 21_650
    assert {(t["kind"], t["as_of"]) for t in held.values()} == {("last", "2026-11-06 14:40")}
    tile = views.chart(config, "VN30", "TCB", None, _at(8, 30))["tile"]
    assert (tile["kind"], tile["as_of"]) == ("last", "2026-11-06 14:40")


@pytest.mark.unit
def test_today_s_scan_wins_over_a_past_day_s_early_evening(config):
    _records(config)
    _live(config)
    _record(config, "2026-11-06", "evening", written_at="2026-11-06T14:40:00+07:00")
    t = _tile(config, "TCB", now=IN_SESSION)                                  # no loop: the account is the record's
    assert (t["price"], t["kind"], t["as_of"]) == (21_750, "live", f"{DAY} 09:58")


@pytest.mark.unit
def test_an_early_evening_is_no_reference_for_the_next_day_s_result(config):
    _records(config)
    _record(config, "2026-11-06", "evening", written_at="2026-11-06T14:40:00+07:00")
    daily.write_top(config, "VN30", "2026-11-06", "executions", {"trades": [
        {"symbol": "TCB", "side": "buy", "shares": 33, "price": 21_500, "trade_id": "a"}]})
    daily.write_day(config, "VN30", DAY, "evening", {"closes": {}, "account": {"cash": 5.0, "positions": {
        "TCB": {"shares": 433.0, "price": 21_600.0, "cost": 22_909.0}}}})
    a = views.account(config, "VN30", None, AFTER)
    [tcb] = a["rows"]
    assert a["ref_as_of"] == "2026-11-05" and tcb["ref"] == 21_950
    assert tcb["day"] == pytest.approx((21_600 - 21_950) * 400 + (21_600 - 21_500) * 33)     # what was bought since then


@pytest.mark.unit
def test_the_screens_read_the_review_the_scan_reads(config):
    from tradingagents import scan

    _records(config)
    for day in ("2026-11-05", "2026-11-06"):
        _record(config, day, "evening", holdings_review=None)
    _record(config, "2026-10-01", "evening", holdings_review={"positions": [{"symbol": "TCB", "action": "hold", "stop": 19_000}]})
    for n in range(12, 32):                                                   # twenty days without a review
        daily.write_top(config, "VN30", f"2026-10-{n}", "note", n)
    stop = scan.latest_levels(config, "VN30", DAY)["TCB"]["stop"]
    assert stop == 19_000 and _tile(config, "TCB")["stop"] == stop
    assert views.account(config, "VN30", None, AFTER)["rows"][0]["stop"] == stop
    assert views.chart(config, "VN30", "TCB", None, AFTER)["levels"]["stop"] == stop


@pytest.mark.unit
def test_an_alert_that_no_longer_holds_is_not_active(config):
    _records(config)
    loop = _live(config)
    active = lambda now: {a["symbol"]: a["active"] for a in views.overview(config, "VN30", loop, now)["alerts"]}  # noqa: E731
    assert active(IN_SESSION) == {"HDB": True, "TCB": True}                  # a journal without ``active``
    _record(config, DAY, "scans", active=["HDB:in_zone:info"])
    assert active(IN_SESSION) == {"HDB": True, "TCB": False}
    assert [a["active"] for a in views.chart(config, "VN30", "TCB", loop, IN_SESSION)["alerts"]] == [False]
    assert active(AFTER) == {"HDB": False, "TCB": False}


@pytest.mark.unit
def test_the_overview_dates_the_breadth(config):
    assert views.overview(config, "VN30", None, AFTER)["breadth_on"] is None
    _records(config)
    assert views.overview(config, "VN30", None, AFTER)["breadth_on"] == "2026-11-06"


@pytest.mark.unit
def test_a_tile_keeps_the_plan_s_stop_beside_the_one_in_force(config):
    _records(config)
    _planned(config, _pick("TCB"))
    t = _tile(config, "TCB")
    assert (t["stop"], t["plan_stop"]) == (20_350, 20_700)
    assert _tile(config, "HDB")["plan_stop"] is None                        # held, not in the plan


@pytest.mark.unit
def test_the_overview_says_the_phase_the_prices_and_the_fills(config):
    _records(config)
    loop = _live(config)
    daily.write_top(config, "VN30", DAY, "executions", {"trades": [
        {"symbol": "TCB", "side": "buy", "shares": 100, "price": 21_700, "trade_id": "a"}]})
    o = views.overview(config, "VN30", loop, IN_SESSION)
    assert (o["phase"], o["price"], o["fills_today"]) == ("open", {"kind": "live", "at": "09:58"}, 1)


@pytest.mark.unit
def test_an_evening_without_the_account_keeps_the_holdings(config):
    _records(config)
    loop = _live(config)
    _evening(config, DAY, "15:10")
    a = views.account(config, "VN30", None, AFTER)
    assert a["source"] == "close" and a["as_of"] == "2026-11-06" and a["ref_as_of"] == "2026-11-05"
    assert [r["symbol"] for r in a["rows"]] == ["TCB", "HDB"]
    assert views.overview(config, "VN30", None, AFTER)["price"] == {"kind": "close", "at": DAY}
    today = views.account(config, "VN30", loop, AFTER)                      # today's book still wins
    assert today["source"] == "last" and today["as_of"].startswith(DAY)


@pytest.mark.unit
def test_an_early_evening_run_is_no_close(config):
    _records(config)
    _live(config)
    daily.write_day(config, "VN30", DAY, "evening", {"closes": {"VNINDEX": 9.0}, "account": {"cash": 1.0, "positions": {}}})
    _record(config, DAY, "evening", written_at=f"{DAY}T14:40:00+07:00")
    o = views.overview(config, "VN30", None, AFTER)
    assert o["price"] == {"kind": "last", "at": "09:58"} and o["account"]["as_of"] == "2026-11-06"
    assert o["indices"]["VNINDEX"]["kind"] == "last" and o["indices"]["VNINDEX"]["last"] == 1730.0
    assert not [t for t in o["tiles"] if t["kind"] == "close" and str(t["as_of"]).startswith(DAY)]


@pytest.mark.unit
def test_a_price_from_today_s_book_is_never_a_close(config):
    _records(config)
    loop = _live(config)
    expected = ("last", 21_750, f"{DAY} 10:00")
    t = _tile(config, "TCB", loop)                                           # with scan points
    assert (t["kind"], t["price"], t["as_of"]) == expected
    data = views.chart(config, "VN30", "TCB", loop, AFTER)
    assert data["kind"] == data["tile"]["kind"] == "last"
    daily.write_top(config, "VN30", DAY, "scans", {})                        # and without
    t = _tile(config, "TCB", loop)
    assert (t["kind"], t["price"], t["as_of"]) == expected


@pytest.mark.unit
def test_the_close_is_judged_by_the_session_s_stop(config):
    _records(config)
    _record(config, DAY, "morning", holdings_review={"positions": [{"symbol": "TCB", "stop": 19_700}]})
    daily.write_day(config, "VN30", DAY, "evening", {
        "closes": {}, "holdings_review": {"positions": [{"symbol": "TCB", "stop": 20_900, "take_profit": 25_000}]}})
    t = _tile(config, "TCB")
    assert (t["session_stop"], t["stop"], t["take_profit"]) == (19_700, 20_900, 25_000)
    levels = views.chart(config, "VN30", "TCB", None, AFTER)["levels"]
    assert (levels["stop"], levels["take_profit"]) == (20_900, 25_000)
    assert views.account(config, "VN30", None, AFTER)["rows"][0]["stop"] == 20_900


@pytest.mark.unit
def test_the_chart_carries_the_same_tile(config):
    _chart_records(config)
    _planned(config, _pick("HDB"))
    for symbol in ("TCB", "HDB"):
        tile = _tile(config, symbol)
        tile.pop("points")
        data = views.chart(config, "VN30", symbol, None, AFTER)
        assert data["tile"] == tile and data["day"] == DAY
        assert data["now"] == views.overview(config, "VN30", None, AFTER)["now"]     # one clock for both screens
        assert data["plan_reason"] == ("vì HDB" if symbol == "HDB" else None)


@pytest.mark.unit
def test_status_names_the_model_and_the_host(config):
    s = views.status({**config, "llm_provider": "openai", "deep_think_llm": "d", "quick_think_llm": "q"}, None, AFTER)
    assert s["llm"] == {"provider": "openai", "deep": "d", "quick": "q"} and s["host"] == views.HOST


def _at(hour, minute=0, day=9):
    return datetime(2026, 11, day, hour, minute, tzinfo=rank.HANOI)


@pytest.mark.unit
@pytest.mark.parametrize(("now", "phase"), [
    (_at(8, 59), "before"), (_at(9), "open"), (_at(14, 59), "open"), (_at(15), "after"),
    (_at(10, day=8), "none"),          # a Sunday
])
def test_status_says_the_phase_of_the_day(config, now, phase):
    s = views.status(config, None, now)
    assert s["phase"] == phase and s["day"] == now.date().isoformat()


@pytest.mark.unit
def test_status_price_follows_the_day(config):
    assert views.status(config, None, _at(8, 30))["price"] is None
    _records(config)
    assert views.status(config, None, _at(8, 30))["price"] == {"kind": "close", "at": "2026-11-06"}
    _live(config)
    assert views.status(config, None, _at(10))["price"] == {"kind": "live", "at": "09:58"}
    assert views.status(config, None, _at(15, 20))["price"] == {"kind": "last", "at": "09:58"}
    _evening(config, DAY, "15:10")
    assert views.status(config, None, _at(16))["price"] == {"kind": "close", "at": DAY}


def _evening(config, day, clock, written=None):
    """An evening record filed under ``day`` and written at ``clock`` of ``written`` (that day by default)."""
    daily.write_day(config, "VN30", day, "evening", {"closes": {"VNINDEX": 1730.0}})
    daily.update_top(config, "VN30", day, "evening",
                     lambda body: {**body, "written_at": f"{written or day}T{clock}:00+07:00"})


@pytest.mark.unit
def test_status_an_early_evening_run_is_not_todays_close(config):
    _records(config)
    _evening(config, DAY, "09:30")
    assert views.status(config, None, _at(10))["price"] == {"kind": "close", "at": "2026-11-06"}
    _live(config)
    assert views.status(config, None, _at(10))["price"] == {"kind": "live", "at": "09:58"}
    assert views.status(config, None, _at(16))["price"] == {"kind": "last", "at": "09:58"}
    assert views.status(config, None, _at(16, day=10))["price"] == {"kind": "close", "at": "2026-11-06"}


@pytest.mark.unit
def test_status_todays_record_is_no_close_before_15h(config):
    _records(config)
    _live(config)
    _evening(config, DAY, "15:10")
    assert views.status(config, None, _at(10))["price"] == {"kind": "live", "at": "09:58"}


@pytest.mark.unit
def test_status_skips_a_weekend_dated_record(config):
    _records(config)
    _evening(config, "2026-11-08", "16:00")     # a Sunday
    assert views.status(config, None, _at(8, 30))["price"] == {"kind": "close", "at": "2026-11-06"}


@pytest.mark.unit
def test_status_takes_an_unstamped_past_record(config):
    daily.write_top(config, "VN30", "2026-11-06", "evening", {"closes": {"VNINDEX": 1725.36}})
    assert views.status(config, None, _at(8, 30))["price"] == {"kind": "close", "at": "2026-11-06"}


@pytest.mark.unit
def test_status_ignores_points_without_prices_and_a_holidays_scan(config):
    _records(config)
    daily.write_top(config, "VN30", DAY, "scans", {"last_at": "09:04", "points": [{"at": "09:04", "prices": {}}]})
    assert views.status(config, None, _at(9, 5))["price"] == {"kind": "close", "at": "2026-11-06"}
    loop = _live(config)
    loop.state.no_session = DAY
    s = views.status(config, loop, _at(10))
    assert s["phase"] == "none" and s["price"] == {"kind": "close", "at": "2026-11-06"}


@pytest.mark.unit
def test_status_carries_the_kill_switch_and_the_run(config, monkeypatch):
    run = {"status": "running", "command": "research", "ticker": "HPG"}
    s = views.status(config, None, _at(10), runner=SimpleNamespace(status=lambda: run))
    assert s["kill"] is False and s["run"] == run
    monkeypatch.setattr(views.guard, "killed", lambda _config: True)
    s = views.status(config, None, _at(10))
    assert s["kill"] is True and s["run"] is None


def _clock(hour, minute, day=9):
    """A Hanoi time as the runner, the collection and the report names keep it: naive, this machine's."""
    return datetime(2026, 11, day, hour, minute, tzinfo=rank.HANOI).astimezone().replace(tzinfo=None)


def _run(command, began, ended=None, status="done", **more):
    return {"id": 1, "command": command, "ticker": None, "began": began.isoformat(), "error": None, "report": None,
            "rating": None, "status": "running" if ended is None else status,
            "ended": ended.isoformat() if ended else None, **more}


def _report(config, ticker, when, rating="Buy"):
    folder = Path(config["final_reports_dir"])
    folder.mkdir(exist_ok=True)
    name = f"{ticker}_{when:%Y-%m-%d_%H-%M-%S}.md"
    (folder / name).write_text(f"# Report\n\n- Analysis date: {DAY}\n- Rating: {rating}\n", encoding="utf-8")
    return name


def _collected(config, *ats):
    conn = collect.connect(config)
    with conn:
        for i, at in enumerate(ats):
            conn.execute("INSERT INTO collect_runs VALUES (?, ?, 'bars', 'ok', 1, 1, '', ?)",
                         (f"S{i}", DAY, at.isoformat()))
    conn.close()


@pytest.fixture
def tasks_config(config, tmp_path, monkeypatch):
    from tradingagents.dataflows.vendors import tcbs

    monkeypatch.setattr(tcbs, "signed_in", lambda: True)
    monkeypatch.setattr(tcbs, "token_claims", lambda: {})
    return {**config, "final_reports_dir": str(tmp_path / "final"), "max_debate_rounds": 2,
            "max_risk_discuss_rounds": 1, "docgraph_url": ""}


def _by_id(out):
    return {t["id"]: t for t in out["tasks"]}


IDLE = SimpleNamespace(history=[])


@pytest.mark.unit
def test_tasks_ready(tasks_config):
    _collected(tasks_config, _clock(8, 5))
    out = views.tasks(tasks_config, "VN30", _live(tasks_config), AFTER, IDLE)
    t = _by_id(out)
    assert list(t) == ["scan", "morning", "evening", "collect", "research", "rank", "tcbs", "docgraph"]
    assert [t[i]["state"] for i in ("morning", "evening", "collect", "research", "rank", "tcbs")] == ["ready"] * 6
    assert t["docgraph"]["state"] == "off"
    assert (t["scan"]["phase"], t["scan"]["last_ok"], t["scan"]["failures"]) == ("after", "10:00", 0)
    assert t["scan"]["at"] == IN_SESSION.isoformat(timespec="seconds")
    assert t["collect"]["at"] == "2026-11-09T08:05:00+07:00"
    assert out["rounds"] == {"debate": 2, "risk": 1} and out["collect_allowed"] is True
    assert out["activity"][-1]["kind"] == "collect" and out["analyses"]["rows"] == []


@pytest.mark.unit
def test_tasks_without_a_loop_or_a_runner_are_off(tasks_config):
    out = views.tasks(tasks_config, "VN30", None, AFTER, None)
    assert [t["state"] for t in out["tasks"][:6]] == ["off"] * 6 and out["activity"] == []


@pytest.mark.unit
def test_the_tasks_say_what_runs_and_what_failed(tasks_config):
    runner = SimpleNamespace(history=[
        _run("morning", _clock(8, 0), _clock(8, 4), status="error", error="hết hạn mức"),
        _run("research", _clock(9, 0), _clock(9, 9), ticker="HPG.VN"),
        _run("evening", _clock(15, 50))])
    t = _by_id(views.tasks(tasks_config, "VN30", None, AFTER, runner))
    assert (t["morning"]["state"], t["morning"]["error"]) == ("ready", "hết hạn mức")
    assert t["morning"]["at"] == "2026-11-09T08:04:00+07:00"
    assert (t["evening"]["state"], t["evening"]["at"], t["evening"]["error"]) == (
        "running", "2026-11-09T15:50:00+07:00", None)
    assert (t["research"]["symbol"], t["research"]["at"]) == ("HPG", "2026-11-09T09:09:00+07:00")


@pytest.mark.unit
def test_tasks_blocked_without_tcbs(tasks_config, monkeypatch):
    from tradingagents.dataflows.vendors import tcbs

    monkeypatch.setattr(tcbs, "signed_in", lambda: False)
    t = _by_id(views.tasks(tasks_config, "VN30", _live(tasks_config), IN_SESSION, IDLE))
    assert [t[i]["state"] for i in ("scan", "morning", "evening", "tcbs")] == ["blocked"] * 4
    assert t["research"]["state"] == "ready"


@pytest.mark.unit
def test_a_red_scan_is_blocked_and_a_healthy_one_runs_in_the_session(tasks_config):
    loop = _live(tasks_config)
    assert _by_id(views.tasks(tasks_config, "VN30", loop, IN_SESSION, IDLE))["scan"]["state"] == "running"
    loop.state = LoopState(failures=3, error="TCBS 500", last_try=IN_SESSION)
    scan = _by_id(views.tasks(tasks_config, "VN30", loop, IN_SESSION, IDLE))["scan"]
    assert (scan["state"], scan["error"], scan["failures"]) == ("blocked", "TCBS 500", 3)
    loop.in_session = lambda now, st=None: False        # nothing scans now, so nothing would clear the count
    assert _by_id(views.tasks(tasks_config, "VN30", loop, AFTER, IDLE))["scan"]["state"] == "ready"


@pytest.mark.unit
def test_collect_waits_in_session(tasks_config):
    out = views.tasks(tasks_config, "VN30", None, IN_SESSION, IDLE)
    assert _by_id(out)["collect"]["state"] == "waiting" and out["collect_allowed"] is False


@pytest.mark.unit
@pytest.mark.parametrize("now,holiday", [(IN_SESSION, DAY), (datetime(2026, 11, 7, 10, 0, tzinfo=rank.HANOI), None)])
def test_collect_allowed_on_a_holiday(tasks_config, now, holiday):
    loop = _live(tasks_config)
    loop.state = LoopState(no_session=holiday)
    out = views.tasks(tasks_config, "VN30", loop, now, IDLE)
    assert _by_id(out)["collect"]["state"] == "ready" and out["collect_allowed"] is True


@pytest.mark.unit
def test_activity_names_a_run_once(tasks_config):
    name = _report(tasks_config, "HPG.VN", _clock(10, 6))
    _collected(tasks_config, _clock(11, 2))
    runner = SimpleNamespace(history=[
        _run("research", _clock(10, 0), _clock(10, 6), ticker="HPG.VN", report=name, rating="Buy"),
        _run("collect", _clock(11, 0), _clock(11, 5), status="error", error="TCBS từ chối")])
    daily.write_top(tasks_config, "VN30", DAY, "scans", {
        "alerts": [{"at": "10:30", "level": "watch", "symbol": "TCB", "kind": "to_sell", "message": "cần bán"}]})
    out = views.tasks(tasks_config, "VN30", None, AFTER, runner)["activity"]
    assert [(a["at"], a["kind"]) for a in out] == [
        ("11:05", "run_error"), ("11:00", "run_start"), ("10:30", "alert"), ("10:06", "run_done"),
        ("10:00", "run_start")]
    assert (out[3]["command"], out[3]["symbol"], out[3]["rating"]) == ("research", "HPG", "Buy")
    assert out[0]["error"] == "TCBS từ chối"
    assert out[2]["alert"] == {"at": "10:30", "level": "watch", "symbol": "TCB", "kind": "to_sell",
                               "message": "cần bán", "active": False}


@pytest.mark.unit
def test_activity_includes_terminal_reports(tasks_config):
    name = _report(tasks_config, "FPT.VN", _clock(13, 15))
    _report(tasks_config, "VCB.VN", _clock(13, 0, day=6))                       # another day's
    _collected(tasks_config, _clock(15, 10), _clock(15, 12))
    out = views.tasks(tasks_config, "VN30", None, AFTER, IDLE)["activity"]
    assert out == [{"at": "15:12", "kind": "collect", "symbols": 2},
                   {"at": "13:15", "kind": "report", "type": "research", "symbol": "FPT", "report": name}]


@pytest.mark.unit
def test_leans_count_the_newest_analysis(tasks_config):
    _report(tasks_config, "HPG.VN", _clock(9, 0), "Sell")
    newest = _report(tasks_config, "HPG.VN", _clock(10, 0), "Overweight")
    _report(tasks_config, "FPT.VN", _clock(9, 30), "**Hold**")
    _report(tasks_config, "VCB.VN", _clock(9, 40), "Underweight")
    a = views.tasks(tasks_config, "VN30", None, AFTER, IDLE)["analyses"]
    assert [(r["symbol"], r["rating"]) for r in a["rows"]] == [
        ("FPT", "Hold"), ("HPG", "Overweight"), ("VCB", "Underweight")]
    assert a["rows"][1] == {"symbol": "HPG", "at": "10:00", "rating": "Overweight", "report": newest}
    assert (a["buy"], a["hold"], a["sell"], a["unknown"]) == (1, 1, 1, 0)


@pytest.mark.unit
def test_a_broken_report_is_unknown(tasks_config):
    name = _report(tasks_config, "HPG.VN", _clock(9, 0))
    (Path(tasks_config["final_reports_dir"]) / name).write_bytes(b"\xff\xfe not text")
    _report(tasks_config, "FPT.VN", _clock(9, 30), "REVIEW")
    a = views.tasks(tasks_config, "VN30", None, AFTER, IDLE)["analyses"]
    assert [r["rating"] for r in a["rows"]] == [None, None] and a["unknown"] == 2


@pytest.mark.unit
@pytest.mark.parametrize("collected,error", [((10, 59), "TCBS từ chối"), ((11, 5), "TCBS từ chối"), ((14, 0), None)])
def test_a_later_collection_clears_the_failed_run(tasks_config, collected, error):
    _collected(tasks_config, _clock(*collected))
    runner = SimpleNamespace(history=[_run("collect", _clock(11, 0), _clock(11, 5), status="error",
                                           error="TCBS từ chối")])
    assert _by_id(views.tasks(tasks_config, "VN30", None, AFTER, runner))["collect"]["error"] == error


@pytest.mark.unit
def test_the_collect_gate_reads_the_snapshot_it_is_given(tasks_config):
    loop = _live(tasks_config)
    assert views.collect_gate(loop, IN_SESSION, LoopState(no_session=DAY)) == (True, True)
    assert views.collect_gate(loop, IN_SESSION) == (False, False)


@pytest.mark.unit
@pytest.mark.parametrize("now", [IN_SESSION, AFTER])
def test_a_ranking_never_waits_for_the_session_to_end(tasks_config, now):
    t = _by_id(views.tasks(tasks_config, "VN30", None, now, IDLE))["rank"]
    assert t == {"id": "rank", "state": "ready", "at": None, "error": None}


@pytest.mark.unit
def test_a_ranking_is_blocked_without_tcbs_unless_it_runs(tasks_config, monkeypatch):
    from tradingagents.dataflows.vendors import tcbs

    monkeypatch.setattr(tcbs, "signed_in", lambda: False)
    assert _by_id(views.tasks(tasks_config, "VN30", None, IN_SESSION, IDLE))["rank"]["state"] == "blocked"
    runner = SimpleNamespace(history=[_run("rank", _clock(9, 0))])
    assert _by_id(views.tasks(tasks_config, "VN30", None, IN_SESSION, runner))["rank"]["state"] == "running"


@pytest.mark.unit
def test_the_ranking_task_tells_its_latest_run(tasks_config):
    failed = _run("rank", _clock(9, 0), _clock(9, 30), status="error", error="model is down")
    done = _run("rank", _clock(10, 0), _clock(10, 30))
    going = _run("rank", _clock(11, 0))

    def rank_task(*history):
        t = _by_id(views.tasks(tasks_config, "VN30", None, AFTER, SimpleNamespace(history=list(history))))["rank"]
        return t["state"], t["at"], t["error"]

    assert rank_task(failed) == ("ready", "2026-11-09T09:30:00+07:00", "model is down")
    assert rank_task(failed, done) == ("ready", "2026-11-09T10:30:00+07:00", None)
    assert rank_task(failed, going) == ("running", "2026-11-09T11:00:00+07:00", None)


@pytest.mark.unit
def test_another_commands_failure_is_not_the_rankings(tasks_config):
    runner = SimpleNamespace(history=[
        _run("morning", _clock(8, 0), _clock(8, 4), status="error", error="hết hạn mức")])
    t = _by_id(views.tasks(tasks_config, "VN30", None, AFTER, runner))["rank"]
    assert (t["at"], t["error"]) == (None, None)


@pytest.mark.unit
def test_a_ranking_from_the_page_is_not_shown_again_as_its_report(tasks_config):
    name = _report(tasks_config, "VN30", _clock(10, 30))
    runner = SimpleNamespace(history=[_run("rank", _clock(10, 0), _clock(10, 30), report=name)])
    out = views.tasks(tasks_config, "VN30", None, AFTER, runner)["activity"]
    assert [a["kind"] for a in out] == ["run_done", "run_start"]


@pytest.mark.unit
@pytest.mark.parametrize("command,status", [("rank", "error"), ("rank", "running"), ("morning", "error")])
def test_a_ranking_report_written_elsewhere_still_shows(tasks_config, command, status):
    name = _report(tasks_config, "VN30", _clock(10, 15))        # while the page's run was going
    ended = None if status == "running" else _clock(10, 30)
    # only a failed ranking that names the report hides it
    error = f"lỗi {name}" if command != "rank" else "Báo cáo tranh luận: VN30_2026-11-09_10-29-00.md"
    runner = SimpleNamespace(history=[
        _run(command, _clock(10, 0), ended, status=status, error=None if ended is None else error)])
    out = views.tasks(tasks_config, "VN30", None, AFTER, runner)["activity"]
    assert [(a["type"], a["report"]) for a in out if a["kind"] == "report"] == [("ranking", name)]


@pytest.mark.unit
def test_a_ranking_report_written_elsewhere_shows_beside_a_successful_run(tasks_config):
    elsewhere = _report(tasks_config, "VN30", _clock(10, 15))
    own = _report(tasks_config, "VN30", _clock(10, 30))
    runner = SimpleNamespace(history=[_run("rank", _clock(10, 0), _clock(10, 30), report=own)])
    out = views.tasks(tasks_config, "VN30", None, AFTER, runner)["activity"]
    assert [a["report"] for a in out if a["kind"] == "report"] == [elsewhere]


@pytest.mark.unit
def test_put_through_floors_are_not_counted_as_listings(tasks_config):
    conn = collect.connect(tasks_config)
    records = [(s, kind) for s in ("HDB", "FPT") for kind in ("bars", "ticks", "flow_15m", "day_summary")]
    records += [(floor, "put_through") for floor in ("HOSE", "HNX", "UPCOM")]
    with conn:
        for i, (symbol, kind) in enumerate(records):
            conn.execute("INSERT INTO collect_runs VALUES (?, ?, ?, 'ok', 1, 1, '', ?)",
                         (symbol, DAY, kind, _clock(15, 10 + i).isoformat()))
    conn.close()
    out = views.tasks(tasks_config, "VN30", None, AFTER, IDLE)["activity"]
    assert [(a["kind"], a["symbols"]) for a in out] == [("collect", 2)]
    assert views.status(tasks_config, None, AFTER)["collect"]["day"] == DAY
