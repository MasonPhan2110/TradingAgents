"""Flow alerts in the live scan (t420, AC-33 to AC-37)."""

from datetime import datetime

import pytest

from tradingagents import rank, scan


DAY = "2026-11-04"
OPEN = datetime(2026, 11, 4, 10, 0, tzinfo=rank.HANOI)


def _quote(*, source="rest", price=102, floor=100, bids=None, asks=None,
           volume=100_000_000, foreign_buy=0, foreign_sell=0):
    return {"source": source, "price": price, "floor": floor, "bids": bids, "asks": asks,
            "volume": volume, "foreign_buy": foreign_buy, "foreign_sell": foreign_sell}


def _book(bid_volume=10, ask_volume=100):
    return ([{"price": 101, "volume": bid_volume}] * 3,
            [{"price": 102, "volume": ask_volume}] * 3)


@pytest.mark.unit
@pytest.mark.parametrize("source", ["rest", "websocket"])
def test_bid_dry_requires_the_floor_price_book_ratio_and_ask_value(source):
    bids, asks = _book(20_000_000, 100_000_000)
    alerts, missing = scan.flow_alerts(
        [{"symbol": "AAA", "price": 102, "stop": 90}],
        {"AAA": _quote(source=source, bids=bids, asks=asks)}, DAY, OPEN)

    assert {(a.symbol, a.kind, a.level) for a in alerts} == {("AAA", "bid_dry", "watch")}
    assert missing is None


@pytest.mark.unit
@pytest.mark.parametrize(
    ("price", "bid_volume", "ask_volume", "expected"),
    [(102.01, 20_000_000, 100_000_000, False), (102, 20_000_001, 100_000_000, False),
     (102, 20_000_000, 99_000_000, False), (101.99, 20_000_000, 100_000_000, True)],
)
def test_bid_dry_boundaries(price, bid_volume, ask_volume, expected):
    bids, asks = _book(bid_volume, ask_volume)
    alerts, _ = scan.flow_alerts(
        [{"symbol": "AAA", "price": price, "stop": 90}],
        {"AAA": _quote(price=price, bids=bids, asks=asks)}, DAY, OPEN)
    assert any(a.kind == "bid_dry" for a in alerts) is expected


@pytest.mark.unit
def test_bid_dry_empty_bid_side_is_distinct_from_unknown_and_only_runs_in_continuous_hours():
    _bids, asks = _book(0, 100_000_000)
    row = [{"symbol": "AAA", "price": 102, "stop": 90}]
    empty, missing = scan.flow_alerts(row, {"AAA": _quote(bids=[], asks=asks)}, DAY, OPEN)
    unknown, missing_unknown = scan.flow_alerts(row, {"AAA": _quote(bids=None, asks=asks)}, DAY, OPEN)
    lunch, _ = scan.flow_alerts(row, {"AAA": _quote(bids=[], asks=asks)}, DAY,
                                datetime(2026, 11, 4, 12, 0, tzinfo=rank.HANOI))
    assert any(a.kind == "bid_dry" for a in empty) and missing is None
    assert not unknown and "AAA" in missing_unknown
    assert not lunch


@pytest.mark.unit
@pytest.mark.parametrize("source", ["rest", "websocket"])
def test_foreign_sell_uses_both_percentage_and_value_thresholds(source):
    quote = _quote(source=source, price=666_667, volume=100_000,
                   foreign_buy=0, foreign_sell=15_000)
    alerts, _ = scan.flow_alerts([{"symbol": "AAA", "price": 666_667, "stop": 600_000}],
                                 {"AAA": quote}, DAY, OPEN)
    assert {(a.kind, a.level) for a in alerts} == {("foreign_sell", "watch")}

    for volume, sell, price in [(100_000, 14_999, 666_667), (100_000, 15_000, 666_000)]:
        alerts, _ = scan.flow_alerts(
            [{"symbol": "AAA", "price": price, "stop": 90_000}],
            {"AAA": _quote(source=source, price=price, volume=volume,
                            foreign_buy=0, foreign_sell=sell)}, DAY, OPEN)
        assert not any(a.kind == "foreign_sell" for a in alerts)


@pytest.mark.unit
def test_flow_alerts_ignore_unknown_foreign_and_do_not_change_replan():
    alerts, missing = scan.flow_alerts(
        [{"symbol": "AAA", "price": 102, "stop": 90}],
        {"AAA": _quote(bids=None, asks=None, foreign_buy=None, foreign_sell=None)}, DAY, OPEN)
    assert alerts == [] and missing == "Thiếu số liệu: chưa xét được bên mua gần sàn của AAA."


@pytest.mark.unit
def test_rest_book_keeps_empty_levels_but_rejects_a_level_without_volume():
    row = {"bidPrice01": 100, "bidQtty01": 0, "offerPrice01": 101, "offerQtty01": 10}
    assert scan._rest_side(row, "bid")[0] == {"price": 100, "volume": 0}
    row["bidPrice02"] = 99
    assert scan._rest_side(row, "bid") is None
