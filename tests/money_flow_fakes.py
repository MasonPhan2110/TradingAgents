"""Small market.db builders shared by money-flow tests in later streams."""

from tradingagents import collect


def make_market_db(config, symbols=("FPT",), days=("2026-11-03", "2026-11-04", "2026-11-05")):
    """Create a deterministic store containing active flow, shark flow and foreign figures."""
    conn = collect.connect(config)
    for symbol in symbols:
        for index, day in enumerate(days):
            buy, sell = 600 + index * 100, 400 - index * 50
            conn.execute("INSERT INTO flow_15m(symbol, day, investor_group, time, buy_volume, sell_volume) VALUES (?, ?, 'all', '09:15', ?, ?)",
                         (symbol, day, buy, sell))
            conn.execute("INSERT INTO flow_15m(symbol, day, investor_group, time, buy_volume, sell_volume) VALUES (?, ?, 'shark', '09:15', ?, ?)",
                         (symbol, day, buy, sell))
            conn.execute("INSERT INTO flow_ratio_1d(symbol, day, investor_group, buy_ratio, sell_ratio, buy_sell_ratio, source) VALUES (?, ?, 'all', ?, ?, 1, 'fake')",
                         (symbol, day, buy / (buy + sell), sell / (buy + sell)))
            conn.execute("INSERT INTO day_summary(symbol, day, close, foreign_buy, foreign_sell, foreign_room) VALUES (?, ?, ?, 50, 20, 0)",
                         (symbol, day, 100 + index))
    conn.commit()
    conn.close()
    return collect.db_path(config)
