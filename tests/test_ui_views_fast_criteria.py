"""The screens against the acceptance criteria, mostly through a real scan loop, its fast beat and a fake clock."""

from dataclasses import replace
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from tests.test_ui_views import DAY, IN_SESSION, _live, _records
from tradingagents import daily, rank, scan
from tradingagents.ui import fastbeat, scanloop, views
from tradingagents.ui.held_alerts import Held

CLOSE = datetime(2026, 11, 9, 15, 0, tzinfo=rank.HANOI)


@pytest.fixture
def config(tmp_path):
    return {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}


class _World:
    """A real ``ScanLoop`` over fake scan, account and stream store."""

    def __init__(self, config, *, review_take_profit=None):
        _records(config)
        base = _live(config).state
        self.config, self.clock = config, IN_SESSION
        self.price, self.index = 21_750, 1_730.0
        self.book, self.book_fails = base.book, False
        self.loop = scanloop.ScanLoop(config, "VN30", now=lambda: self.clock, run=self.run,
                                      read_book=self.read_book, matches=lambda *a: [], read_live=self.read_live,
                                      index_dates=lambda day: [day])

    def read_book(self):
        if self.book_fails:
            raise RuntimeError("expired")
        return self.book

    def run(self, config, basket, portfolio, capture=None):
        at = self.clock.isoformat()
        basis = scan.Basis(None, {"TCB": {"shares": 433.0}} if portfolio is not None else {}, 403_969.0, {},
                           ["TCB"], {"VNINDEX": 1725.36, "VN30": 1846.39},
                           {"TCB": at, "VNINDEX": at, "VN30": at})
        return SimpleNamespace(day=DAY, at=self.clock.strftime("%H:%M"), basis=basis, alerts=[],
                               quotes={"TCB": {"price": 21_750.0, "ref": 21_650.0, "source": "websocket"}},
                               indices={"VNINDEX": {"last": 1730.0, "prev": 1725.36, "change": 0.0027, "date": DAY}})

    def read_live(self, db, symbols, now=None, timeout=0.5):
        stamp = now.isoformat()
        row = {"day": DAY, "age": 1, "board_at": stamp, "price": self.price, "reference": 21_650,
               "ceiling": 23_150, "floor": 20_150}
        index = {"day": DAY, "age": 1, "board_at": stamp, "value": self.index, "change": 1.0}
        return {"TCB": row}, {"VNINDEX": index, "VN30": {**index, "value": self.index + 100}}

    def scan(self):
        self.loop.scan_once(self.clock)

    def beat(self, seconds=5):
        self.clock += timedelta(seconds=seconds)
        assert self.loop.fast_tick()

    def overview(self):
        return views.overview(self.config, "VN30", self.loop, self.clock)

    def tile(self):
        return next(t for t in self.overview()["tiles"] if t["symbol"] == "TCB")

    def row(self):
        return next(r for r in views.account(self.config, "VN30", self.loop, self.clock)["rows"] if r["symbol"] == "TCB")


@pytest.mark.unit
def test_ac1_a_price_and_an_index_change_reach_the_screens_after_one_beat(config):
    world = _World(config)
    world.scan()
    world.price, world.index = 21_900, 1_742.0
    world.beat()
    overview = world.overview()
    assert world.tile()["price"] == 21_900
    assert views.chart(config, "VN30", "TCB", world.loop, world.clock)["tile"]["price"] == 21_900
    assert overview["indices"]["VNINDEX"]["last"] == 1_742.0
    assert overview["indices"]["VN30"]["last"] == 1_842.0
    assert overview["indices"]["VNINDEX"]["change"] == pytest.approx(1_742.0 / 1725.36 - 1)


@pytest.mark.unit
def test_ac19_a_price_of_the_evening_record_never_takes_the_beat_s_time(config):
    """Without the account all day the rows are the last evening's: their price was not read at 10:00."""
    world = _World(config)
    world.book_fails = True
    world.scan()
    world.price = 21_900
    world.beat()
    row, tile = world.row(), world.tile()
    assert (row["price"], row["as_of"]) != (21_650, f"{DAY} 10:00"), "an old close carries the beat's time"
    assert row["price"] == tile["price"], "one answer, one price per listing"


@pytest.mark.unit
def test_ac19_a_price_over_sixty_seconds_old_keeps_its_read_time(config):
    world = _World(config)
    world.scan()
    world.price = 21_900
    world.beat()
    world.clock += timedelta(seconds=61)
    tile = world.tile()
    chart = views.chart(config, "VN30", "TCB", world.loop, world.clock)["tile"]
    assert (tile["price"], tile["as_of"], tile["served"]) == (21_900, f"{DAY} 10:00", False)
    assert chart["as_of"] == tile["as_of"]


@pytest.mark.unit
def test_ac39_one_push_builds_both_events_from_one_state(config, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from tradingagents.ui import app as ui_app

    world, pushed = _World(config), {}
    world.scan()
    world.beat()

    async def once(version, build, disconnected):
        pushed.update(build())
        yield ""

    class Moving:
        """A loop whose price is different at every read of ``state``."""

        every, reads = world.loop.every, 0
        in_session, stale = world.loop.in_session, world.loop.stale

        @property
        def state(self):
            self.reads += 1
            fast = world.loop.state.fast
            reading = replace(fast.readings["TCB"], price=21_000 + self.reads)
            return replace(world.loop.state, fast=replace(fast, readings={"TCB": reading}))

    monkeypatch.setattr(ui_app, "sse_stream", once)
    client = TestClient(ui_app.create_app(config, "VN30", loop=Moving(), now=lambda: world.clock),
                        base_url="http://127.0.0.1")
    assert client.get("/api/events?symbol=TCB").status_code == 200
    tile = next(t for t in pushed["tiles"] if t["symbol"] == "TCB")
    assert pushed["_chart"]["tile"]["price"] == tile["price"]


def _with_fast(config, *, price, buys_held=None):
    """The slow scan read HDB (a pick to buy, not held) at 22,450 with 23,000 of cash; the beat read ``price``."""
    _records(config)
    loop = _live(config)
    loop.state.book["accounts"][0]["cash"] = 23_000.0
    scans = daily.read_day(config, "VN30", DAY)["scans"]
    daily.write_top(config, "VN30", DAY, "scans",
                    {**scans, "ranking": "VN30_2026-11-03_075537.json", "targets": {"HDB": 20.0}})
    fast = replace(fastbeat.FastState.empty(DAY), buys_held=buys_held or {},
                   readings={"HDB": fastbeat.Reading(price, 22_500, 24_000, 21_000, IN_SESSION, "websocket")})
    return loop, replace(loop.state, fast=fast)


def _hdb(config, loop, state):
    return next(t for t in views.overview(config, "VN30", loop, IN_SESSION, state=state)["tiles"] if t["symbol"] == "HDB")


@pytest.mark.unit
def test_ac30_a_fast_price_alone_does_not_change_what_is_due(config):
    loop, state = _with_fast(config, price=23_500)       # one share now costs more than the cash
    assert _hdb(config, loop, replace(state, fast=None))["todo"] == "buy"
    assert _hdb(config, loop, state)["todo"] == "buy"


@pytest.mark.unit
def test_a_buy_held_back_by_the_stop_says_it_waits_for_the_stop(config):
    """Stream s6 and D9: the price is above the stop again, the two calm minutes are not over."""
    held = Held("watch", "HDB", "buy_under_stop", "dưới", IN_SESSION, holds=False, last_read=IN_SESSION)
    loop, state = _with_fast(config, price=22_450, buys_held={("HDB", "buy_under_stop"): held})
    tile = _hdb(config, loop, state)
    assert (tile["todo"], tile["waiting_for"]) == ("wait", {"kind": "stop"})


@pytest.mark.unit
def test_a_held_alert_not_yet_written_marks_the_tile_and_the_tasks_activity(config):
    _records(config)
    loop = _live(config)
    held = Held("action", "HDB", "stop", "chạm cắt lỗ", IN_SESSION, last_read=IN_SESSION)
    state = replace(loop.state, fast=replace(fastbeat.FastState.empty(DAY), alerts={("HDB", "stop"): held}))
    assert _hdb(config, loop, state)["alert"] is True
    loop.state = state
    activity = views.tasks(config, "VN30", loop, IN_SESSION)["activity"]
    assert any(e["kind"] == "alert" and e["alert"]["kind"] == "stop" for e in activity)


@pytest.mark.unit
def test_ac39_the_level_shown_active_is_the_held_one(config):
    """The journal holds the watch level; the action level is held but its write has not happened."""
    _records(config)
    loop = _live(config)
    held = Held("action", "TCB", "to_sell", "gấp", IN_SESSION, last_read=IN_SESSION)
    state = replace(loop.state, fast=replace(fastbeat.FastState.empty(DAY), alerts={("TCB", "to_sell"): held}))
    alerts = views.overview(config, "VN30", loop, IN_SESSION, state=state)["alerts"]
    assert [a["level"] for a in alerts if a["kind"] == "to_sell" and a["active"]] == ["action"]


@pytest.mark.unit
def test_ac45_after_the_close_the_screens_keep_the_last_price_read(config):
    world = _World(config)
    world.clock = CLOSE - timedelta(minutes=1)
    world.scan()
    world.price, world.index = 21_900, 1_742.0
    world.beat()
    world.clock = CLOSE + timedelta(minutes=1)
    overview, tile = world.overview(), world.tile()
    assert (tile["price"], tile["kind"], tile["as_of"]) == (21_900, "last", f"{DAY} 14:59")
    assert world.row()["price"] == 21_900
    assert overview["indices"]["VNINDEX"]["last"] == 1_742.0
    assert overview["price"] == {"kind": "last", "at": "14:59"}


@pytest.mark.unit
def test_ac48_the_fast_beat_is_not_said_to_run_at_lunch(config):
    world = _World(config)
    world.scan()
    world.beat()
    world.clock = IN_SESSION.replace(hour=12)
    assert views.scan_status(world.loop, world.clock)["fast"]["running"] is False


@pytest.mark.unit
def test_ac39_a_removed_alert_is_not_active_though_the_last_scan_listed_it(config):
    world = _World(config)
    daily.write_top(config, "VN30", DAY, "scans", {**daily.read_day(config, "VN30", DAY)["scans"],
                                                   "active": ["TCB:to_sell:watch"]})
    world.scan()
    world.beat()
    assert not world.loop.state.fast.alerts
    alert = next(a for a in world.overview()["alerts"] if a["kind"] == "to_sell")
    assert alert["active"] is False


@pytest.mark.unit
def test_ac48_the_time_of_the_last_good_reading_stands_still_when_nothing_is_read(config):
    """A store without the stream tables reads as two empty answers: no reading came of it."""
    world = _World(config)
    world.scan()
    world.beat()
    world.loop._read_live = lambda *a, **k: ({}, {})
    world.beat(300)
    assert views.scan_status(world.loop, world.clock)["fast"]["at"] == "10:00"


@pytest.mark.unit
def test_ac45_the_evening_record_s_close_replaces_the_last_price_read(config):
    world = _World(config)
    world.clock = CLOSE - timedelta(minutes=1)
    world.scan()
    world.price = 21_900
    world.beat()
    daily.write_day(config, "VN30", DAY, "evening", {
        "closes": {"VNINDEX": 1750.0, "VN30": 1860.0},
        "account": {"cash": 403_969.0, "positions": {"TCB": {"shares": 433.0, "price": 22_000, "cost": 22_909.0}}}})
    daily.update_top(config, "VN30", DAY, "evening",
                     lambda body: {**body, "written_at": f"{DAY}T15:30:00+07:00"})
    world.clock = CLOSE + timedelta(minutes=45)
    tile, row = world.tile(), world.row()
    assert (row["price"], tile["price"], tile["kind"]) == (22_000, 22_000, "close")


@pytest.mark.unit
@pytest.mark.parametrize("cash", [403_969.0, 23_000.0])
def test_ac30_a_held_back_buy_changes_nothing_of_a_listing_not_due_to_be_bought(config, cash):
    """HDB waits for cash (23,000) or is due otherwise; only a due buy may turn into "waits for the stop"."""
    held = Held("watch", "HDB", "buy_under_stop", "dưới", IN_SESSION, last_read=IN_SESSION)
    loop, state = _with_fast(config, price=22_450, buys_held={("HDB", "buy_under_stop"): held})
    state.book["accounts"][0]["cash"] = 1_000.0 if cash < 100_000 else cash
    before = _hdb(config, loop, replace(state, fast=None))
    if before["todo"] == "buy":
        return
    after = _hdb(config, loop, state)
    assert (after["todo"], after["waiting_for"]) == (before["todo"], before["waiting_for"])


@pytest.mark.unit
def test_ac39_an_alert_not_yet_written_has_the_time_form_of_the_journal(config):
    _records(config)
    loop = _live(config)
    held = Held("action", "HDB", "stop", "chạm cắt lỗ", IN_SESSION, last_read=IN_SESSION)
    state = replace(loop.state, fast=replace(fastbeat.FastState.empty(DAY), alerts={("HDB", "stop"): held}))
    alerts = views.overview(config, "VN30", loop, IN_SESSION, state=state)["alerts"]
    assert [(a["kind"], a["at"]) for a in alerts] == [("stop", "10:00"), ("in_zone", "09:58"), ("to_sell", "09:56")]


@pytest.mark.unit
def test_ac39_a_held_info_alert_does_not_frame_the_tile(config):
    """Without the fast state an ``info`` alert leaves ``alert`` false; holding the same one must too."""
    _records(config)
    loop = _live(config)
    held = Held("info", "HDB", "in_zone", "trong vùng mua", IN_SESSION, last_read=IN_SESSION)
    state = replace(loop.state, fast=replace(fastbeat.FastState.empty(DAY), alerts={("HDB", "in_zone"): held}))
    assert _hdb(config, loop, replace(state, fast=None))["alert"] is False
    assert _hdb(config, loop, state)["alert"] is False


@pytest.mark.unit
def test_an_index_on_the_fallback_keeps_the_newest_value_read(config):
    """A listing on the fallback keeps the newest price known; an index does too (AC-18, stream s6 task)."""
    world = _World(config)
    world.scan()
    world.index = 1_742.0
    world.beat()
    world.loop._read_live = lambda *a, **k: ({}, {})
    world.beat()
    index = world.overview()["indices"]["VNINDEX"]
    assert (index["last"], index["served"]) == (1_742.0, False)
