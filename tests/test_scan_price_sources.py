"""The scan's prices: the websocket's stored state while fresh, REST otherwise (t420, AC-22 to AC-29)."""

import json
import sqlite3
from datetime import datetime, timedelta

import pytest

from tests.test_daily import _closes, _plan
from tests.test_rank import _book
from tradingagents import daily, market_stream, rank, scan
from tradingagents.dataflows.vendors import tcbs
from tradingagents.ui import scanloop

pytestmark = pytest.mark.unit

DAY = "2026-11-04"
NOW = datetime(2026, 11, 4, 10, 0, tzinfo=rank.HANOI)


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setattr(rank, "hanoi_now", lambda: NOW)
    return {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}


def _members(config, *symbols):
    """A plan holding HDB, ranked over a basket of ``symbols``."""
    _plan(config, as_of="2026-11-03", cut_level=1650)
    [(path, body)] = rank.load_rankings(config, "VN30")
    body["basket"] = list(symbols)
    path.write_text(json.dumps(body))


def _row(symbol, price=21_800, age=0, **kw):
    at = (NOW - timedelta(seconds=age)).isoformat()
    return {"symbol": symbol, "day": DAY, "price": price, "reference": 21_000, "ceiling": 22_450,
            "floor": 19_550, "volume_total": 500_000, "foreign_buy": 1_000, "foreign_sell": 3_000,
            "bid1_price": 21_750, "bid1_volume": 100, "ask1_price": 21_850, "ask1_volume": 200,
            "record_at": at, "board_at": at, **kw}


def _store(config, *rows):
    market_stream.Store(config).write(latest=list(rows))


class Rest:
    """TCBS's quote endpoint: records each request."""

    def __init__(self, monkeypatch, basket=(), others=(), price=20_000, fail_basket=False, fail_all=False):
        self.calls, self.basket, self.others = [], list(basket), list(others)
        self.price, self.fail_basket, self.fail_all = price, fail_basket, fail_all
        monkeypatch.setattr(tcbs, "_get", self.get)

    def _quote(self, symbol):
        return {"symbol": symbol, "matchPrice": self.price, "refPrice": 21_000, "ceilPrice": 22_450,
                "floorPrice": 19_550, "high": 21_900, "low": 19_900, "totalVol": 1_000,
                "buyForeignQtty": 500, "sellForeignQtty": 100}

    def get(self, path, params=None):
        params = params or {}
        kind = "basket" if "index" in params else params.get("tickers")
        self.calls.append(kind)
        if self.fail_all or (kind == "basket" and self.fail_basket):
            raise OSError("REST is down")
        symbols = self.basket if kind == "basket" else [s for s in [kind] if s in self.basket + self.others]
        return {"data": [self._quote(s) for s in symbols], "tradingDate": DAY}


def _scan(config, book=None, **kw):
    bars = _closes([1700, 1700], start="2026-11-03")
    return scan.run(config, "VN30", book, index_bars=lambda c, t: bars, **kw)


def _by_symbol(result):
    return {r["symbol"]: r for r in result.rows}


def test_fresh_listings_are_priced_from_the_stream_unscaled_and_without_a_request(config, monkeypatch):
    _members(config, "HDB", "FPT")
    _store(config, _row("HDB"), _row("FPT", price=None))
    rest = Rest(monkeypatch)

    result = _scan(config, _book(0, FPT=10))

    assert rest.calls == []                                                       # AC-23
    q = result.quotes["HDB"]
    assert (q["price"], q["ref"], q["ceil"], q["floor"], q["volume"]) == (21_800, 21_000, 22_450, 19_550, 500_000)
    assert (q["foreign_buy"], q["foreign_sell"], q["source"]) == (1_000, 3_000, "websocket")
    assert q["bids"][0] == {"price": 21_750, "volume": 100} and q["asks"][0] == {"price": 21_850, "volume": 200}
    assert result.quotes["FPT"]["price"] == 21_000                                # no match yet: the reference
    assert _by_symbol(result)["HDB"]["low"] is None and _by_symbol(result)["HDB"]["high"] is None


@pytest.mark.parametrize(("changes", "source"), [
    ({"age": 60}, "websocket"),
    ({"age": 61}, "rest"),
    ({"day": "2026-11-03"}, "rest"),
    ({"reference": None}, "rest"),
    ({"ceiling": None}, "rest"),
    ({"floor": None}, "rest"),
    (None, "rest"),                                                               # no row
])
def test_a_listing_not_fresh_comes_from_rest_and_the_others_keep_the_stream(config, monkeypatch, changes, source):
    _members(config, "HDB", "FPT")
    _store(config, _row("FPT"), *([] if changes is None else [_row("HDB", **changes)]))
    rest = Rest(monkeypatch, basket=["HDB", "FPT"])

    result = _scan(config, _book(0, FPT=10))

    assert result.quotes["HDB"]["source"] == source
    assert result.quotes["FPT"]["source"] == "websocket" and result.quotes["FPT"]["price"] == 21_800
    assert rest.calls == ([] if source == "websocket" else ["basket"])


def test_only_a_listing_outside_the_basket_costs_only_its_own_request(config, monkeypatch):
    _members(config, "HDB")
    _store(config, _row("HDB"))
    rest = Rest(monkeypatch, others=["OUT"])

    result = _scan(config, _book(0, OUT=10))

    assert rest.calls == ["OUT"] and result.quotes["OUT"]["source"] == "rest"
    assert result.width["listings"] == 1                                          # OUT is not counted


def test_one_basket_request_plus_one_per_outside_listing(config, monkeypatch):
    _members(config, "HDB", "FPT", "VCB")
    rest = Rest(monkeypatch, basket=["HDB", "FPT", "VCB"], others=["OUT"])

    _scan(config, _book(0, OUT=10, FPT=5))

    assert rest.calls == ["basket", "OUT"]


@pytest.mark.parametrize("state", ["absent", "damaged", "locked"])
def test_an_unreadable_store_leaves_the_scan_to_rest(config, monkeypatch, state):
    _members(config, "HDB")
    holder = None
    if state == "damaged":
        with open(config["market_db_path"], "wb") as f:
            f.write(b"not a database" * 100)
    elif state == "locked":
        _store(config, _row("HDB"))
        holder = sqlite3.connect(config["market_db_path"])
        holder.execute("PRAGMA journal_mode=DELETE")
        holder.execute("BEGIN EXCLUSIVE")
    Rest(monkeypatch, basket=["HDB"])

    result = _scan(config)

    if holder:
        holder.close()
    assert result.quotes["HDB"]["source"] == "rest" and result.quotes["HDB"]["price"] == 20_000


def test_the_fresh_ones_are_evaluated_when_rest_fails(config, monkeypatch):
    _members(config, "HDB", "FPT")
    _store(config, _row("HDB"))
    Rest(monkeypatch, fail_all=True)

    result = _scan(config, _book(0, FPT=10))

    assert _by_symbol(result)["HDB"]["price"] == 21_800
    assert ("FPT", "no_quote") in {(a.symbol, a.kind) for a in result.alerts}


def test_the_scan_fails_as_today_when_nothing_can_be_priced(config, monkeypatch):
    _members(config, "HDB")
    Rest(monkeypatch, fail_all=True)

    with pytest.raises(OSError, match="REST is down"):
        _scan(config)


def test_a_holding_that_left_the_known_basket_is_still_asked_for(config, monkeypatch):
    """The ranking's basket still has OLD, REST's no longer does: today's scan prices it on its own."""
    _members(config, "HDB", "OLD")
    rest = Rest(monkeypatch, basket=["HDB"], others=["OLD"])

    result = _scan(config, _book(0, OLD=10))

    assert _by_symbol(result)["OLD"]["price"] == 20_000
    assert rest.calls == ["basket", "OLD"]


def test_width_counts_the_basket_as_rest_answers_it(config, monkeypatch):
    """OLD left the basket; its stream row is fresh, but REST's answer says who the members are."""
    _members(config, "HDB", "OLD")
    _store(config, _row("OLD"))
    Rest(monkeypatch, basket=["HDB", "NEW"])

    result = _scan(config)

    assert result.width["listings"] == 2                                          # HDB and NEW
    assert result.width["up"] == 0


def test_an_unknown_basket_is_asked_of_rest_and_counts_its_fresh_holdings(config, monkeypatch):
    _store(config, _row("FPT"), _row("OUT"))                                      # no ranking, so no members
    rest = Rest(monkeypatch, basket=["FPT", "VCB"])

    result = _scan(config, _book(0, FPT=10, OUT=10))

    assert rest.calls.count("basket") == 1
    assert result.width["listings"] == 2                                          # FPT and VCB, never OUT


def test_the_basket_rest_answered_is_remembered(config, monkeypatch):
    _members(config, "HDB")
    Rest(monkeypatch, basket=["HDB", "NEW"])

    _scan(config)

    assert daily.read_day(config, "VN30", DAY)["scans"]["basket"] == ["HDB", "NEW"]


@pytest.mark.parametrize(("clock", "day"), [
    (NOW.replace(hour=8, minute=59), None),                                       # before the open
    (NOW.replace(hour=15, minute=0), None),                                       # the close is final
    (NOW, "2026-11-03"),                                                          # an earlier day is scanned
])
def test_the_stream_is_used_only_in_todays_open_session(config, monkeypatch, clock, day):
    _members(config, "HDB")
    monkeypatch.setattr(rank, "hanoi_now", lambda: clock)
    at = clock.isoformat()
    _store(config, _row("HDB", day=day or DAY, record_at=at, board_at=at))
    rest = Rest(monkeypatch, basket=["HDB"])

    result = _scan(config, day=day)

    assert rest.calls == ["basket"]
    assert result.width["listings"] == 1 and result.width["up"] == 0              # REST's 20,000, not the stream's
    assert all(q["source"] == "rest" for q in result.quotes.values())


def test_the_remembered_basket_spares_the_next_scan_its_request(config, monkeypatch):
    _members(config, "HDB")
    rest = Rest(monkeypatch, basket=["HDB", "NEW"])
    _scan(config)
    _store(config, _row("HDB"), _row("NEW"))

    result = _scan(config)

    assert rest.calls == ["basket"]                                               # the first scan's only
    assert result.width["listings"] == 2 and result.width["up"] == 1


def test_scan_state_without_a_minute_table_has_no_minutes(config):
    _store(config, _row("HDB"))
    conn = sqlite3.connect(config["market_db_path"])
    conn.execute("DROP TABLE stream_1m")
    conn.commit()
    conn.close()

    latest, minutes = market_stream.scan_state(config["market_db_path"], DAY, now=NOW, symbols=["HDB"],
                                               since="09:15")

    assert list(latest) == ["HDB"] and minutes == {}


def test_a_given_table_is_used_as_it_is(config, monkeypatch):
    _members(config, "HDB")
    _store(config, _row("HDB"))
    rest = Rest(monkeypatch)

    quote = {"price": 20_900, "ref": 21_000, "volume": 1, "foreign_buy": 0, "foreign_sell": 0}   # no book, no source

    result = _scan(config, table=lambda: {"HDB": quote})

    assert result.quotes["HDB"]["price"] == 20_900 and rest.calls == []


@pytest.mark.parametrize("count", [1, 35])
def test_the_stream_is_read_in_at_most_three_queries(config, monkeypatch, count):
    symbols = [f"A{i:02}" for i in range(count)]
    _members(config, "HDB", *symbols)
    _store(config, _row("HDB"), *[_row(s) for s in symbols])
    Rest(monkeypatch)
    statements, connect = [], sqlite3.connect

    def traced(*args, **kwargs):
        conn = connect(*args, **kwargs)
        if "market.db" in str(args[0]):
            conn.set_trace_callback(statements.append)
        return conn

    monkeypatch.setattr(sqlite3, "connect", traced)

    _scan(config)

    assert 1 <= len(statements) <= 3


@pytest.mark.parametrize("source", ["websocket", "rest"])
def test_the_points_the_account_and_the_holiday_check_work_with_either_source(config, monkeypatch, source):
    _members(config, "HDB")
    if source == "websocket":
        _store(config, _row("HDB"))
    Rest(monkeypatch, basket=["HDB"])
    price = 21_800 if source == "websocket" else 20_000

    result = _scan(config, _book(1_000_000, HDB=10), capture=lambda *a, **k: [])

    assert daily.read_day(config, "VN30", DAY)["scans"]["points"] == [{"at": "10:00", "prices": {"HDB": price}}]
    assert _by_symbol(result)["HDB"]["price"] == price
    assert result.quotes["HDB"]["volume"] and not scanloop._no_session(result, DAY)
