"""Calculations from the stored matched tape and put-through rows."""

import pytest

from tradingagents import collect
from tradingagents.dataflows.order_flow import (
    _average_price,
    _build,
    _Data,
    _large_trades,
    _order_book,
    _price_levels,
    _put_through,
    _stored,
)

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


def test_large_trade_side_values_largest_limit_and_build_threshold():
    rows = [
        {"day": "2026-11-06", "time": f"10:0{i}:00", "price": 100_000, "volume": v, "side": side}
        for i, (v, side) in enumerate([(3000, "BU"), (2500, "SD"), (2200, "BU"),
                                      (2100, "SD"), (2050, None), (2010, "BU")])
    ]
    data = _Data(trades=rows)
    large = _large_trades(data, "2026-11-06", 200_000_000)
    assert large["buy_value"] == 721_000_000
    assert large["sell_value"] == 460_000_000
    assert large["unsided_value"] == 205_000_000
    assert len(large["largest"]) == 5
    assert _large_trades(data, "2026-11-06", 250_000_000)["count"] == 1


def test_price_levels_sorts_volume_then_lower_price_on_tie():
    data = _Data(trades=[{"day": "2026-11-06", "price": p, "volume": v, "side": None}
                         for p, v in [(12, 5), (10, 4), (10, 4), (11, 8), (13, 2)]])
    levels = _price_levels(data, "2026-11-06")
    assert [row["price"] for row in levels] == [10, 11, 12]
    assert [row["volume"] for row in levels] == [8, 8, 5]
    assert [row["share_of_volume"] for row in levels] == pytest.approx([8 / 23, 8 / 23, 5 / 23])


def test_calculations_preserve_source_from_rows():
    data = _Data(trades=[{"day": "2026-11-06", "price": 100, "volume": 3,
                          "side": "buy", "source": "rest-trades"}],
                 summaries=[{"day": "2026-11-06", "source": "stream_latest",
                             "bid1_price": 99, "bid1_volume": 4, "ask1_price": 101, "ask1_volume": 2}])
    assert _large_trades(data, "2026-11-06", 200)["source"] == "rest-trades"
    assert _price_levels(data, "2026-11-06")[0]["source"] == "rest-trades"
    assert _average_price(data, "2026-11-06")["source"] == "rest-trades"
    assert _order_book(data, "2026-11-06", True, True)["source"] == "stream_latest"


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


def test_order_book_does_not_treat_unknown_level_volume_as_zero():
    data = _Data(summaries=[{
        "day": "2026-11-06", "source": "board",
        "bid1_volume": 10, "bid2_price": 9, "bid2_volume": None, "bid3_volume": 0,
        "ask1_volume": 10, "ask2_volume": 0, "ask3_volume": 0,
    }])
    book = _order_book(data, "2026-11-06", True, True)
    assert book["imbalance"] is None
    assert book["bids"][1] == {"price": 9, "volume": None}


@pytest.mark.parametrize(("bid", "ask", "expected"), [
    (10, None, 1), (None, 10, -1), (15, 5, 0.5), (None, None, None),
])
def test_order_book_ignores_absent_levels(bid, ask, expected):
    data = _Data(summaries=[{
        "day": "2026-11-06", "source": "board",
        "bid1_price": 10 if bid is not None else 0, "bid1_volume": bid,
        "ask1_price": 11 if ask is not None else None, "ask1_volume": ask,
    }])
    book = _order_book(data, "2026-11-06", True, True)
    assert book["imbalance"] == expected
    assert book["bids"][0]["volume"] == bid
    assert book["asks"][0]["volume"] == ask
    assert book["bids"][1] == book["asks"][1] == {"price": None, "volume": None}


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


def test_stored_reader_loads_only_session_day_trades(tmp_path):
    config = {"market_db_path": str(tmp_path / "market.db")}
    conn = collect.connect(config)
    try:
        with conn:
            for day, seq in (("2026-11-05", 1), ("2026-11-06", 2)):
                conn.execute("INSERT INTO collect_runs VALUES ('FPT', ?, 'ticks', 'ok', 1, 1, '', 'then')", (day,))
                conn.execute("INSERT INTO ticks VALUES ('FPT', ?, ?, '10:00:00', 20, 3, 'BU', NULL, NULL)",
                             (day, seq))
    finally:
        conn.close()
    data = _stored(collect.db_path(config), "FPT", "2026-11-06")
    assert [trade["day"] for trade in data.trades] == ["2026-11-06"]


def test_build_wires_stored_tape_figures_and_filters_put_through_rows(tmp_path):
    config = {"market_db_path": str(tmp_path / "market.db")}
    conn = collect.connect(config)
    try:
        with conn:
            conn.execute("INSERT INTO collect_runs VALUES ('FPT', '2026-11-06', 'ticks', 'ok', 1, 1, '', 'then')")
            trades = [(1, 100_000, 3000, "BU"), (2, 100_000, 2500, "SD"),
                      (3, 99_000, 10, None)]
            for seq, price, volume, side in trades:
                conn.execute("INSERT INTO ticks VALUES ('FPT', '2026-11-06', ?, '10:00:00', ?, ?, ?, NULL, NULL)",
                             (seq, price, volume, side))
            conn.execute("INSERT INTO put_through VALUES ('HOSE', '2026-11-06', 1, 'FPT', 100000, 3, 300000, '10:00:00', NULL)")
            conn.execute("INSERT INTO put_through VALUES ('HNX', '2026-11-06', 1, 'ABC', 200000, 9, 1800000, '10:01:00', NULL)")
            conn.execute("INSERT INTO put_through VALUES ('HOSE', '2026-11-05', 1, 'FPT', 300000, 7, 2100000, '10:02:00', NULL)")
            for floor, status in (("HOSE", "ok"), ("HNX", "empty"), ("UPCOM", "empty")):
                conn.execute("INSERT INTO collect_runs VALUES (?, '2026-11-06', 'put_through', ?, 0, 1, '', 'then')",
                             (floor, status))
    finally:
        conn.close()
    result, error = _build("FPT", "2026-11-06", config=config,
                           now=__import__("datetime").datetime(2026, 11, 7, 12))
    assert error is None
    assert result["large_trades"]["count"] == 2
    assert result["large_trades"]["sell_value"] == 250_000_000
    assert result["price_levels"]["levels"][0]["price"] == 100_000
    assert result["average_price"]["source"] == "ticks"
    assert result["put_through"]["count"] == 1
    assert result["put_through"]["volume"] == 3
    assert result["put_through"]["value"] == 300_000
    assert result["put_through"]["largest"][0]["price"] == 100_000
    custom, custom_error = _build("FPT", "2026-11-06", config=config,
                                  now=__import__("datetime").datetime(2026, 11, 7, 12),
                                  large_trade_value=260_000_000)
    assert custom_error is None
    assert custom["large_trades"]["threshold"] == 260_000_000
    assert custom["large_trades"]["count"] == 1


def test_build_with_no_tape_figures_marks_all_five_parts_missing(tmp_path):
    config = {"market_db_path": str(tmp_path / "market.db")}
    conn = collect.connect(config)
    conn.close()
    result, error = _build("FPT", "2026-11-06", config=config,
                           now=__import__("datetime").datetime(2026, 11, 7, 12))
    assert error is not None
    assert all("missing" in result[part] for part in
               ("large_trades", "price_levels", "average_price", "order_book", "put_through"))


def test_build_with_only_ticks_returns_figures_without_vendor_error(tmp_path):
    config = {"market_db_path": str(tmp_path / "market.db")}
    conn = collect.connect(config)
    try:
        with conn:
            conn.execute("INSERT INTO collect_runs VALUES ('FPT', '2026-11-06', 'ticks', 'ok', 1, 1, '', 'then')")
            conn.execute("INSERT INTO ticks VALUES ('FPT', '2026-11-06', 1, '10:00:00', 100000, 3000, 'BU', NULL, NULL)")
    finally:
        conn.close()
    result, error = _build("FPT", "2026-11-06", config=config,
                           now=__import__("datetime").datetime(2026, 11, 7, 12))
    assert error is None
    assert result["large_trades"]["count"] == 1
    assert result["price_levels"]["levels"][0]["volume"] == 3000
    assert result["average_price"]["price"] == 100000
    assert "missing" in result["put_through"]


def test_build_with_only_put_through_deals_returns_figures_without_vendor_error(tmp_path):
    config = {"market_db_path": str(tmp_path / "market.db")}
    conn = collect.connect(config)
    try:
        with conn:
            conn.execute("INSERT INTO put_through VALUES ('HOSE', '2026-11-06', 1, 'FPT', 100000, 3, 300000, '10:00:00', NULL)")
    finally:
        conn.close()
    result, error = _build("FPT", "2026-11-06", config=config,
                           now=__import__("datetime").datetime(2026, 11, 7, 12))
    assert result["put_through"]["count"] == 1
    assert error is None


def test_build_with_only_proven_zero_put_through_returns_figures_without_vendor_error(tmp_path):
    config = {"market_db_path": str(tmp_path / "market.db")}
    conn = collect.connect(config)
    try:
        with conn:
            conn.execute("INSERT INTO collect_runs VALUES ('FPT', '2026-11-06', 'ticks', 'ok', 0, 1, '', 'then')")
            for floor, status in (("HOSE", "empty"), ("HNX", "ok"), ("UPCOM", "empty")):
                conn.execute("INSERT INTO collect_runs VALUES (?, '2026-11-06', 'put_through', ?, 0, 1, '', 'then')",
                             (floor, status))
    finally:
        conn.close()
    result, error = _build("FPT", "2026-11-06", config=config,
                           now=__import__("datetime").datetime(2026, 11, 7, 12))
    assert result["put_through"]["count"] == 0
    assert error is None


def test_build_never_uses_day_summary_book_as_live_order_book(tmp_path):
    config = {"market_db_path": str(tmp_path / "market.db")}
    conn = collect.connect(config)
    try:
        with conn:
            conn.execute("INSERT INTO day_summary (symbol, day, average, bid1_price, bid1_volume, ask1_price, ask1_volume) VALUES ('FPT', '2026-11-06', 100, 99, 10, 101, 20)")
    finally:
        conn.close()
    after_close, _ = _build("FPT", "2026-11-06", config=config,
                            now=__import__("datetime").datetime(2026, 11, 6, 15, 1), fetch=False)
    past_in_session, _ = _build("FPT", "2026-11-06", config=config,
                               now=__import__("datetime").datetime(2026, 11, 7, 10, 0), fetch=False)
    live_in_session, _ = _build("FPT", "2026-11-06", config=config,
                               now=__import__("datetime").datetime(2026, 11, 6, 10, 0), fetch=False)
    assert "missing" in after_close["order_book"]
    assert "missing" in past_in_session["order_book"]
    assert "missing" in live_in_session["order_book"]
