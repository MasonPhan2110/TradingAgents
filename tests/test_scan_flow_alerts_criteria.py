"""Acceptance criteria of the book and foreign alerts, through the real quote readers (t420, stream s6)."""

from datetime import datetime

import pytest

from tests.test_daily import _closes
from tests.test_rank import _book
from tests.test_scan_price_sources import DAY, NOW, Rest, _members, _row, _scan, _store
from tradingagents import daily, rank, scan

pytestmark = pytest.mark.unit

FLOW = ("bid_dry", "foreign_sell")


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setattr(rank, "hanoi_now", lambda: NOW)
    return {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}


def _at_floor(**changes):
    """A REST-shaped row near its floor: 1,000 shares bid against 300,000 offered."""
    row = {"symbol": "HDB", "matchPrice": 19_600, "refPrice": 21_000, "ceilPrice": 22_450, "floorPrice": 19_550,
           "totalVol": 1_000_000, "buyForeignQtty": 0, "sellForeignQtty": 0}
    for level in (1, 2, 3):
        row.update({f"bidPrice0{level}": 19_550, f"bidQtty0{level}": 1_000 if level == 1 else 0,
                    f"offerPrice0{level}": 19_600, f"offerQtty0{level}": 100_000})
    return {**row, **changes}


def _alerts(quote, price=19_600, now=NOW):
    return scan.flow_alerts([{"symbol": "HDB", "price": price, "stop": None}], {"HDB": quote}, DAY, now)


def _flow(result):
    return {(a.symbol, a.kind, a.level) for a in result.alerts if a.kind in FLOW}


# --- the order book as each source gives it (AC-33, AC-34) ---------------------------------------

def test_rest_empty_bid_side_sent_as_zeros_gets_the_no_bids_message():
    empty = {f"bidPrice0{n}": 0 for n in (1, 2, 3)} | {f"bidQtty0{n}": 0 for n in (1, 2, 3)}

    alerts, missing = _alerts(scan._quote(_at_floor(**empty)))

    assert missing is None and [a.kind for a in alerts] == ["bid_dry"]
    assert alerts[0].message.startswith("không còn lệnh mua ở ba giá tốt nhất")


@pytest.mark.parametrize("empty_levels", [(2, 3), (1, 2, 3)])
def test_websocket_empty_levels_are_known_not_missing(config, monkeypatch, empty_levels):
    """``market_stream`` stores an empty level as no price and a volume of 0."""
    _members(config, "HDB")
    book = {}
    for n in (1, 2, 3):
        empty = n in empty_levels
        book |= {f"bid{n}_price": None if empty else 19_550, f"bid{n}_volume": 0 if empty else 1_000,
                 f"ask{n}_price": 19_600, f"ask{n}_volume": 100_000}
    _store(config, _row("HDB", price=19_600, **book))
    Rest(monkeypatch)

    result = _scan(config, _book(0, HDB=10))

    assert ("HDB", "bid_dry", "watch") in _flow(result)


@pytest.mark.parametrize("side", ["bid", "offer"])
def test_rest_side_not_received_is_not_computed(side):
    row = {k: v for k, v in _at_floor().items() if not k.startswith((f"{side}Price", f"{side}Qtty"))}

    alerts, missing = _alerts(scan._quote(row))

    assert alerts == [] and "HDB" in missing


def test_a_price_without_a_volume_leaves_the_side_unknown():
    alerts, missing = _alerts(scan._quote(_at_floor(bidQtty02=None)))

    assert alerts == [] and "HDB" in missing


def test_rest_book_raises_bid_dry_without_another_request(config, monkeypatch):
    _members(config, "HDB")
    rest = Rest(monkeypatch, basket=["HDB"])
    rest._quote = lambda symbol: _at_floor(symbol=symbol)

    result = _scan(config, _book(0, HDB=10))

    assert _flow(result) == {("HDB", "bid_dry", "watch")} and rest.calls == ["basket"]


# --- the limits (AC-33, AC-35) --------------------------------------------------------------------

@pytest.mark.parametrize(("asks", "raised"), [(10_000, True), (9_999, False)])
def test_bid_dry_needs_one_billion_of_asks(asks, raised):
    quote = {"floor": 100_000, "bids": [], "asks": [{"price": 100_000, "volume": asks}]}

    alerts, _ = _alerts(quote, price=100_000)

    assert bool(alerts) is raised


@pytest.mark.parametrize(("clock", "raised"), [
    ((9, 14), False), ((9, 15), True), ((11, 29), True), ((11, 30), False), ((12, 59), False),
    ((13, 0), True), ((14, 29), True), ((14, 30), False), ((15, 0), False),
])
def test_bid_dry_hours(clock, raised):
    alerts, missing = _alerts(scan._quote(_at_floor()), now=NOW.replace(hour=clock[0], minute=clock[1]))

    assert bool(alerts) is raised and missing is None


def test_nothing_is_raised_for_another_day():
    quote = scan._quote(_at_floor(sellForeignQtty=900_000))

    assert _alerts(quote, now=datetime(2026, 11, 5, 10, 0, tzinfo=rank.HANOI)) == ([], None)


@pytest.mark.parametrize(("sell", "buy", "raised"), [
    (150_000, 0, True), (149_000, 0, False), (250_000, 100_000, True), (250_000, 101_000, False),
])
def test_foreign_sell_is_net_of_buying_and_needs_15_percent(sell, buy, raised):
    quote = {"volume": 1_000_000, "foreign_sell": sell, "foreign_buy": buy}

    alerts, _ = _alerts(quote, price=100_000)

    assert [a.kind for a in alerts] == (["foreign_sell"] if raised else [])


@pytest.mark.parametrize("changes", [{"volume": 0}, {"volume": None}, {"foreign_buy": None}, {"foreign_sell": None}])
def test_foreign_sell_unknown_figures_raise_nothing(changes):
    quote = {"volume": 1_000_000, "foreign_sell": 900_000, "foreign_buy": 0} | changes

    assert _alerts(quote, price=100_000) == ([], None)


def test_the_messages_follow_the_design():
    quote = scan._quote(_at_floor(sellForeignQtty=600_000))

    alerts, _ = _alerts(quote)

    assert [a.message for a in alerts] == [
        "ba giá mua tốt nhất còn 1,000 cổ phiếu, bằng 0.3% ba giá bán tốt nhất (5.9 tỷ đồng); "
        "giá 19,600, giá sàn 19,550.",
        "khối ngoại bán ròng 11.8 tỷ đồng từ đầu phiên, bằng 60.0% khối lượng khớp.",
    ]


# --- inside a scan (AC-36, AC-37, AC-39, AC-46) ---------------------------------------------------

def _quotes(**changes):
    return {"HDB": scan._quote(_at_floor(**({"sellForeignQtty": 600_000} | changes)))}


def test_the_new_alerts_leave_the_old_ones_and_the_rerank_hints_alone(config):
    _members(config, "HDB")
    quote = _quotes()["HDB"]
    old = {k: v for k, v in quote.items() if k not in ("bids", "asks")} | {"foreign_sell": 0}

    before = _scan(config, _book(0, HDB=10), table=lambda: {"HDB": old})
    after = _scan(config, _book(0, HDB=10), table=lambda: {"HDB": quote})

    def existing(result):
        return [(a.symbol, a.kind, a.level, a.message) for a in result.alerts if a.kind not in FLOW]

    assert existing(before) and existing(after) == existing(before)
    assert _flow(after) == {("HDB", "bid_dry", "watch"), ("HDB", "foreign_sell", "watch")}
    assert after.replan == before.replan and after.rows == before.rows
    order = [scan._ORDER[a.level] for a in after.alerts]
    assert order == sorted(order)


def test_new_once_a_day_and_inactive_once_not_raised(config):
    _members(config, "HDB")

    def run(table):
        return _scan(config, _book(0, HDB=10), table=lambda: table)

    first = run(_quotes())
    second = run(_quotes())
    third = run(_quotes(matchPrice=21_000, sellForeignQtty=0))

    assert all(a.new for a in first.alerts if a.kind in FLOW)
    assert not any(a.new for a in second.alerts if a.kind in FLOW)
    assert not _flow(third)
    kept = daily.read_day(config, "VN30", DAY)["scans"]
    assert sorted(a["kind"] for a in kept["alerts"] if a["kind"] in FLOW) == sorted(FLOW)
    assert not any(key.split(":")[1] in FLOW for key in kept["active"])


def test_only_new_watch_alerts_do_not_ring_the_bell(config, monkeypatch):
    from typer.testing import CliRunner

    import cli.main

    _members(config, "HDB")
    quote = _quotes(matchPrice=20_900, floorPrice=20_600,sellForeignQtty=600_000)
    monkeypatch.setattr("tradingagents.dataflows.config.get_config", lambda: config)
    monkeypatch.setattr(rank, "_index_bars", lambda c, t: _closes([1700, 1700], start="2026-11-03"))
    monkeypatch.setattr(scan, "quotes", lambda basket, symbols: quote)
    rung = []
    monkeypatch.setattr(cli.main.console, "bell", lambda: rung.append(True))

    out = CliRunner().invoke(cli.main.app, ["scan", "VN30"])

    assert out.exit_code == 0, out.output
    kept = daily.read_day(config, "VN30", DAY)["scans"]["alerts"]
    assert {a["kind"] for a in kept} >= set(FLOW) and all(a["level"] != "action" for a in kept)
    assert rung == []


def test_a_bad_value_in_the_book_does_not_stop_the_scan(config):
    _members(config, "HDB")
    quote = _quotes()["HDB"] | {"asks": [{"price": "x", "volume": "y"}]}

    result = _scan(config, _book(0, HDB=10), table=lambda: {"HDB": quote})

    assert result.rows[0]["price"] == 19_600 and any(a.kind == "floor" for a in result.alerts)
    assert daily.read_day(config, "VN30", DAY)["scans"]["runs"] == 1


# --- the stored state as the websocket writes it (AC-34, AC-35), and picks awaiting a tranche (D5) -

def _stored(config, monkeypatch, **changes):
    _members(config, "HDB")
    _store(config, _row("HDB", **({"price": 19_600} | changes)))
    Rest(monkeypatch)
    return _scan(config, _book(0, HDB=10))


def test_websocket_foreign_sell_through_the_store(config, monkeypatch):
    result = _stored(config, monkeypatch, volume_total=1_000_000, foreign_buy=0, foreign_sell=600_000)

    assert result.quotes["HDB"]["source"] == "websocket"
    assert ("HDB", "foreign_sell", "watch") in _flow(result)


def test_websocket_side_not_received_is_not_computed(config, monkeypatch):
    result = _stored(config, monkeypatch, bid1_price=None, bid1_volume=None, ask1_volume=100_000)

    assert result.quotes["HDB"]["bids"] is None
    assert not any(kind == "bid_dry" for _symbol, kind, _level in _flow(result))


@pytest.mark.parametrize(("price", "raised"), [(100_000, True), (99_999, False)])
def test_foreign_sell_at_exactly_ten_billion(price, raised):
    alerts, _ = _alerts({"volume": 500_000, "foreign_sell": 100_000, "foreign_buy": 0}, price=price)

    assert bool(alerts) is raised


def test_a_pick_waiting_for_its_tranche_gets_the_alerts():
    rows = [{"symbol": "HDB", "role": "chờ đợt 2", "price": 19_600, "stop": None}]

    alerts, _ = scan.flow_alerts(rows, _quotes(), DAY, NOW)

    assert {a.kind for a in alerts} == set(FLOW)


@pytest.mark.parametrize("column", ["volume_total", "floor", "foreign_sell"])
def test_an_unexpected_stored_value_does_not_stop_the_scan(config, monkeypatch, column):
    result = _stored(config, monkeypatch, **{column: "damaged"})

    assert result.rows[0]["symbol"] == "HDB"
    assert daily.read_day(config, "VN30", DAY)["scans"]["runs"] == 1


@pytest.mark.parametrize("column", ["floor", "ceiling", "reference", "price"])
def test_a_damaged_price_field_falls_back_to_rest_and_keeps_the_floor_alert(config, monkeypatch, column):
    """As with no stored data (AC-46): the listing is near its floor at REST, so the existing alert must stay."""
    _members(config, "HDB")
    _store(config, _row("HDB", **({"price": 19_600} | {column: "damaged"})))
    Rest(monkeypatch, basket=["HDB"], price=19_600)

    result = _scan(config, _book(0, HDB=10))

    assert result.quotes["HDB"]["source"] == "rest"
    assert any(a.kind == "floor" and a.level == "action" for a in result.alerts)
