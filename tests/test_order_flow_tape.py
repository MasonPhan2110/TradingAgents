"""Calculations from the stored matched tape and put-through rows."""

import pytest

from tradingagents import collect
from tradingagents.dataflows.order_flow import _Data, _average_price, _large_trades, _order_book, _price_levels, _put_through, _stored


TRADES = [
    {"day": "2026-11-06", "price": 10_000, "volume": 20_000, "side": "BU"},
    {"day": "2026-11-06", "price": 10_000, "volume": 10_000, "side": "SD"},
    {"day": "2026-11-06", "price": 20_000, "volume": 10_001, "side": None},
]


def test_large_trades_uses_strict_value_threshold_and_counts_unsided_value():
    data = _Data(trades=TRADES + [{"day": "2026-11-06", "price": 10_000, "volume": 20_000, "side": "BU"}])
    large = _large_trades(data, "2026-11-06", 200_000_000)
    assert large["count"] == 1
    assert large["value"] == 200_020_000
    assert large["unsided_value"] == 200_020_000
    assert large["buy_value"] == large["sell_value"] == 0
    assert large["share_of_value"] == pytest.approx(200_020_000 / 700_020_000)


def test_large_trade_threshold_excludes_exact_value_and_includes_one_hundred_over():
    data = _Data(trades=[
        {"day": "2026-11-06", "price": 10_000, "volume": 20_000, "side": "BU"},
        {"day": "2026-11-06", "price": 100, "volume": 2_000_001, "side": "SD"},
    ])
    large = _large_trades(data, "2026-11-06", 200_000_000)
    assert large["count"] == 1
    assert large["value"] == 200_000_100
    assert large["share_of_value"] == pytest.approx(200_000_100 / 400_000_100)


def test_price_levels_sorts_volume_then_lower_price_on_tie():
    data = _Data(trades=[{"day": "2026-11-06", "price": p, "volume": v, "side": None} for p, v in
                         [(12, 5), (10, 8), (11, 8), (13, 2)]])
    assert [row["price"] for row in _price_levels(data, "2026-11-06")] == [10, 11, 12]


def test_average_price_uses_weighted_trade_average_then_summary_fallback():
    data = _Data(trades=TRADES)
    assert _average_price(data, "2026-11-06")["price"] == pytest.approx(500_020_000 / 40_001)
    data.trades = []
    data.summaries = [{"day": "2026-11-06", "average": 17_500, "source": "day_summary"}]
    assert _average_price(data, "2026-11-06") == {
        "day": "2026-11-06", "price": 17_500, "source": "day_summary"}
    data.summaries = [{"day": "2026-11-06", "average": 17_500, "source": "board"}]
    assert _average_price(data, "2026-11-06")["source"] == "board"


def test_order_book_requires_live_session_data_and_computes_imbalance():
    levels = {"bid1_price": 10, "bid1_volume": 8, "bid2_price": 9, "bid2_volume": 2,
              "bid3_price": 8, "bid3_volume": 0, "ask1_price": 11, "ask1_volume": 5,
              "ask2_price": 12, "ask2_volume": 5, "ask3_price": 13, "ask3_volume": 0}
    data = _Data(summaries=[{"day": "2026-11-06", **levels, "source": "board"}])
    assert _order_book(data, "2026-11-06", True, True)["imbalance"] == pytest.approx(0)
    assert "missing" in _order_book(data, "2026-11-06", False, True)
    assert "missing" in _order_book(data, "2026-11-06", True, False)
    data.summaries[0].update({key: 0 for key in levels if key.endswith("_volume")})
    assert _order_book(data, "2026-11-06", True, True)["imbalance"] is None
    data.summaries[0].update({"bid1_volume": 10, "ask1_volume": 0})
    assert _order_book(data, "2026-11-06", True, True)["imbalance"] == 1
    data.summaries[0].update({"bid1_volume": 0, "ask1_volume": 10})
    assert _order_book(data, "2026-11-06", True, True)["imbalance"] == -1


def test_put_through_zero_requires_all_floor_statuses_and_deal_values_stay_unknown():
    data = _Data(put_through=[{"day": "2026-11-06", "price": None, "volume": 10, "value": None}],
                 floor_statuses={"HOSE": "empty", "HNX": "ok", "UPCOM": "empty"})
    deal = _put_through(data, "2026-11-06")
    assert deal["count"] == 1 and deal["volume"] == 10 and deal["value"] is None
    data.put_through = []
    assert _put_through(data, "2026-11-06")["count"] == 0
    del data.floor_statuses["UPCOM"]
    assert "missing" in _put_through(data, "2026-11-06")
    data.put_through = [{"day": "2026-11-05", "price": 10, "volume": 1, "value": 10}]
    assert _put_through(data, "2026-11-06")["missing"]


def test_stored_reader_loads_tape_and_floor_coverage_read_only(tmp_path):
    config = {"market_db_path": str(tmp_path / "market.db")}
    conn = collect.connect(config)
    try:
        with conn:
            conn.execute("INSERT INTO collect_runs VALUES ('FPT', '2026-11-06', 'ticks', 'ok', 1, 1, '', 'then')")
            conn.execute("INSERT INTO ticks VALUES ('FPT', '2026-11-06', 1, '10:00:00', 20, 3, 'BU', NULL, NULL)")
            for floor, status in (("HOSE", "ok"), ("HNX", "empty"), ("UPCOM", "empty")):
                conn.execute("INSERT INTO collect_runs VALUES (?, '2026-11-06', 'put_through', ?, 0, 1, '', 'then')",
                             (floor, status))
    finally:
        conn.close()
    data = _stored(collect.db_path(config), "FPT", "2026-11-06")
    assert data.trades == [{"day": "2026-11-06", "time": "10:00:00", "price": 20.0, "volume": 3.0,
                            "side": "BU", "source": "ticks"}]
    assert data.floor_statuses == {"HOSE": "ok", "HNX": "empty", "UPCOM": "empty"}
