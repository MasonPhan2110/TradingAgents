"""Acceptance tests of the fast beat's journal writing, driven through ``ScanLoop`` with a fake clock."""

from datetime import datetime, timedelta
from pathlib import Path
from threading import Thread
from types import SimpleNamespace

from tradingagents import daily, market_stream, rank, scan
from tradingagents.ui import fastlog
from tradingagents.ui.scanloop import ScanLoop

NOW = datetime(2026, 11, 9, 10, 0, tzinfo=rank.HANOI)
DAY = NOW.date().isoformat()


class Market:
    """A clock, the websocket's latest price and index value, and a loop that has done one slow scan."""

    def __init__(self, tmp_path, watch=None, price=21_000):
        self.now, self.price, self.index = NOW, price, 1_200
        self.watch = watch
        self.levels = {"TCB": {"stop": 20_000}}
        self.config = {"results_dir": str(tmp_path), "warehouse_path": str(tmp_path / "warehouse.db"),
                       "market_db_path": str(tmp_path / "market.db")}
        daily.write_top(self.config, "VN30", DAY, "scans", {"runs": 1, "alerts": []})   # the slow scan's record
        self.loop = self.new_loop()
        self.loop.scan_once(self.now)

    def new_loop(self):
        def run(*_args, **_kwargs):
            basis = scan.Basis(self.watch, {"TCB": {"shares": 100, "cost": 21_000}}, 0, self.levels, ["TCB"],
                               {"VNINDEX": 1_200, "VN30": 1_300}, {})
            return SimpleNamespace(day=DAY, at=self.now.strftime("%H:%M"), indices={}, quotes={}, basis=basis,
                                   alerts=[])

        def read_live(*_args, **_kwargs):
            stamp = {"day": DAY, "age": 0, "board_at": self.now.isoformat()}
            row = {**stamp, "symbol": "TCB", "price": self.price, "reference": 20_500, "ceiling": 23_000,
                   "floor": 18_000}
            return {"TCB": row}, {"VNINDEX": {**stamp, "value": self.index, "change": self.index - 1_200}}

        return ScanLoop(self.config, now=lambda: self.now, run=run, matches=lambda: [],
                        read_book=lambda: {"accounts": [], "derivatives": {}}, read_live=read_live)

    def beat(self, seconds=5):
        self.now += timedelta(seconds=seconds)
        assert self.loop.fast_tick()

    def alerts(self):
        return (daily.read_day(self.config, "VN30", DAY).get("scans") or {}).get("alerts", [])

    def files(self):
        paths = (daily._path(self.config, "VN30", DAY), Path(self.config["warehouse_path"]))
        return {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in paths if p.exists()}


def _found(market, symbol, kind):
    basis = market.loop.state.fast.basis
    table = {"TCB": {"price": market.price, "ref": 20_500, "ceil": 23_000, "floor": 18_000}}
    indices = {"VNINDEX": {"last": market.index, "change": market.index / 1_200 - 1}}
    found = scan.evaluate(basis.watch, basis.held, table, indices, {}, basis.levels, market.now, market.price * 100)[1]
    return next(a for a in found if (a.symbol, a.kind) == (symbol, kind))


def test_stop_and_index_level_are_recorded_with_the_scans_level_and_message(tmp_path):
    rule = rank.PriceRule(index="VNINDEX", direction="below", level=1_190)
    watch = rank.Watch("VN30", DAY, DAY, None, [rank.Trigger("cut", "-> 10%", "below 1190", rule)], 100, [])
    market = Market(tmp_path, watch)
    market.price, market.index = 20_000, 1_185
    market.beat()

    for symbol, kind in (("TCB", "stop"), ("VNINDEX", "cross_cut")):
        expected = _found(market, symbol, kind)
        held = market.loop.state.fast.alerts[(symbol, kind)]
        assert (held.level, held.message) == (expected.level, expected.message)
        assert [a for a in market.alerts() if (a["symbol"], a["kind"]) == (symbol, kind)] == [
            {"at": "10:00", "level": expected.level, "symbol": symbol, "kind": kind, "message": expected.message}]


def test_24_beats_without_a_new_alert_write_nothing(tmp_path):
    market = Market(tmp_path)
    market.price = 20_000
    market.beat()
    before = market.files()
    for _ in range(24):
        market.beat()
    assert market.files() == before


def test_restart_in_the_same_day_does_not_record_again(tmp_path):
    market = Market(tmp_path)
    market.price = 20_000
    market.beat()
    recorded = market.alerts()
    market.loop = market.new_loop()
    market.now += timedelta(minutes=10)
    market.loop.scan_once(market.now)
    market.beat()
    assert market.alerts() == recorded


def _failing_writes(monkeypatch):
    failing = [True]
    real = daily.update_top

    def update_top(*args):
        if failing[0]:
            raise OSError("disk full")
        real(*args)

    monkeypatch.setattr(fastlog.daily, "update_top", update_top)
    return failing


def test_an_alert_removed_before_the_retry_succeeds_is_still_recorded_once(tmp_path, monkeypatch):
    market = Market(tmp_path)
    failing = _failing_writes(monkeypatch)
    market.price = 20_000
    market.beat()
    assert ("TCB", "stop") in market.loop.state.fast.alerts
    market.price = 21_000
    for _ in range(30):
        market.beat()
    assert ("TCB", "stop") not in market.loop.state.fast.alerts

    failing[0] = False
    market.beat()
    assert [(a["kind"], a["at"]) for a in market.alerts() if a["kind"] == "stop"] == [("stop", "10:00")]
    before = market.files()
    for _ in range(24):
        market.beat()
    assert market.files() == before


def test_beats_after_a_removed_unwritten_alert_write_nothing(tmp_path, monkeypatch):
    market = Market(tmp_path)
    failing = _failing_writes(monkeypatch)
    market.price = 20_000
    market.beat()
    market.price = 21_000
    for _ in range(30):
        market.beat()
    failing[0] = False
    market.beat()
    before = market.files()
    for _ in range(24):
        market.beat()
    assert market.files() == before


def test_a_level_raised_before_the_retry_succeeds_keeps_each_levels_own_message(tmp_path, monkeypatch):
    market = Market(tmp_path, price=20_500)
    failing = _failing_writes(monkeypatch)
    market.price = 21_200                   # +3.4%: watch
    market.beat()
    watch = _found(market, "TCB", "move")
    market.price = 21_600                   # +5.4%: action
    market.beat()
    action = _found(market, "TCB", "move")

    failing[0] = False
    market.beat()
    assert {a["level"]: a["message"] for a in market.alerts() if a["kind"] == "move"} == {
        "watch": watch.message, "action": action.message}


def test_a_fast_write_and_a_scan_write_at_the_same_time_lose_and_double_nothing(tmp_path):
    market = Market(tmp_path)
    market.price = 20_000

    def scan_writes():
        for number in range(20):
            def merge(old, number=number):
                body = old or {"runs": 0, "alerts": []}
                body["runs"] += 1
                body.setdefault("points", []).append(number)
                if not any(a["kind"] == "stop" for a in body["alerts"]):
                    body["alerts"].append({"at": "10:00", "level": "watch", "symbol": "TCB", "kind": "stop",
                                           "message": "from the scan"})
                return body

            daily.update_top(market.config, "VN30", DAY, "scans", merge)

    other = Thread(target=scan_writes)
    other.start()
    market.beat()
    other.join()
    scans = daily.read_day(market.config, "VN30", DAY)["scans"]
    assert scans["runs"] == 21 and scans["points"] == list(range(20))
    assert [a["kind"] for a in scans["alerts"]].count("stop") == 1


def test_journal_mark_after_a_later_write_starts_from_the_mtime_then_in_force(tmp_path):
    market = Market(tmp_path)
    market.price = 20_000
    market.beat()
    daily.write_top(market.config, "VN30", DAY, "other", 1)      # another writer, seen by the screens
    seen = market.loop._journal_mtime()
    market.price = 21_600                                        # a second new alert
    market.beat()
    assert market.loop.journal_mark == (seen, market.loop._journal_mtime())


def test_a_failed_write_does_not_leave_the_journal_marked_as_being_written(tmp_path, monkeypatch):
    market = Market(tmp_path)
    _failing_writes(monkeypatch)
    market.price = 20_000
    market.beat()
    assert market.loop.journal_mark[1] is not None or market.loop.journal_mark == (None, None)


def test_24_beats_over_a_real_market_db_leave_it_the_journal_and_the_warehouse_unchanged(tmp_path):
    market = Market(tmp_path)
    at = (NOW + timedelta(seconds=5)).isoformat()
    store = market_stream.Store(market.config)
    store.write(latest=[{"symbol": "TCB", "day": DAY, "price": 20_000, "reference": 20_500, "ceiling": 23_000,
                         "floor": 18_000, "board_at": at, "record_at": at}])
    store._conn.close()
    path = Path(market.config["market_db_path"])
    market.loop._read_live = market_stream.live_state
    market.beat()
    assert [a["kind"] for a in market.alerts()].count("stop") == 1

    before = market.files(), path.stat().st_mtime_ns, path.read_bytes()
    for _ in range(24):
        market.beat()
    assert (market.files(), path.stat().st_mtime_ns, path.read_bytes()) == before
