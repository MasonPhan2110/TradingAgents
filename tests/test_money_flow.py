from datetime import datetime

from tradingagents import collect
from tradingagents import money_flow
from tradingagents.dataflows import order_flow


def _db(config):
    conn = collect.connect(config)
    for day, buy, sell in (("2026-11-03", 600, 400), ("2026-11-04", 300, 100), ("2026-11-05", 900, 100)):
        conn.execute(
            "INSERT INTO flow_15m(symbol, day, investor_group, time, buy_volume, sell_volume) VALUES (?, ?, 'all', '09:15', ?, ?)",
            ("FPT", day, buy, sell),
        )
        conn.execute(
            "INSERT INTO flow_15m(symbol, day, investor_group, time, buy_volume, sell_volume) VALUES (?, ?, 'shark', '09:15', ?, ?)",
            ("FPT", day, buy, sell),
        )
        conn.execute(
            "INSERT INTO flow_ratio_1d(symbol, day, investor_group, buy_ratio, sell_ratio, buy_sell_ratio, source) VALUES (?, ?, 'all', ?, ?, 1, 'test')",
            ("FPT", day, buy / (buy + sell), sell / (buy + sell)),
        )
        conn.execute(
            "INSERT INTO day_summary(symbol, day, close, foreign_buy, foreign_sell, foreign_room) VALUES (?, ?, 100, 50, 20, 0)",
            ("FPT", day),
        )
    conn.commit()
    conn.close()


def test_read_uses_closed_data_before_as_of_and_renders_required_figures(tmp_path):
    config = {"results_dir": str(tmp_path)}
    _db(config)

    flow = money_flow.read(config, ["FPT"], "2026-11-04", now=datetime(2026, 11, 6, 10))

    lines = flow.lines("FPT")
    assert "2026-11-04" in lines
    assert "2026-11-05" not in lines
    assert "buy ratio" in lines
    assert "shark" in lines
    assert "foreign" in lines.lower()
    assert "room" in lines
    assert len(lines.splitlines()) <= 4
    assert len(lines) <= 600


def test_read_summary_only_counts_listings_with_the_basket_latest_session(tmp_path):
    config = {"results_dir": str(tmp_path)}
    _db(config)

    flow = money_flow.read(config, ["FPT", "VCB"], "2026-11-04", now=datetime(2026, 11, 6, 10))

    summary = flow.summary(["FPT", "VCB"])
    assert "1/2" in summary
    assert "FPT" in summary


def test_read_matches_order_flow_for_the_same_stored_session(tmp_path):
    config = {"results_dir": str(tmp_path)}
    _db(config)

    actual = money_flow.read(config, ["FPT"], "2026-11-04", now=datetime(2026, 11, 6, 10)).results["FPT"]
    expected = order_flow.build("FPT", "2026-11-04", config=config, now=datetime(2026, 11, 6, 10), fetch=False)

    assert actual["day"] == expected["session_day"]
    assert actual["active"] == expected["active"]
    assert actual["groups"] == expected["groups"]
    assert actual["foreign"] == expected["foreign"]


def test_read_excludes_todays_open_session_and_rejects_flow_older_than_ten_days(tmp_path):
    config = {"results_dir": str(tmp_path)}
    _db(config)

    open_flow = money_flow.read(config, ["FPT"], "2026-11-05", now=datetime(2026, 11, 5, 10))
    old_flow = money_flow.read(config, ["FPT"], "2026-11-16", now=datetime(2026, 11, 17, 10))

    assert open_flow.results["FPT"]["day"] == "2026-11-04"
    assert old_flow.has("FPT") is False
