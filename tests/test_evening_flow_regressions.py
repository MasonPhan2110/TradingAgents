from tests.test_evening_flow_criteria import (
    DAY,
    MORNING,
    _collected,
    _config,
    _db,
    _latest,
    _record,
)


def test_unknown_collect_window_falls_back_to_complete_websocket_totals(tmp_path):
    config = _config(tmp_path)
    conn = _db(config)
    _collected(conn, "TCB", 1_000_000, 400_000, foreign=(100, 50))
    conn.execute("INSERT INTO flow_15m(symbol, day, investor_group, time, buy_volume, sell_volume) "
                 "VALUES (?, ?, 'all', ?, ?, ?)", ("TCB", DAY, "09:30", None, 9_000_000))
    _latest(conn, "TCB", totals=(4_000_000, 1_000_000), foreign=(200, 100))
    conn.commit()
    conn.close()

    item = _record(config, ["TCB"])['items']["TCB"]

    assert item["active_net"] == 3_000_000
    assert item["sources"] == ("collect", "websocket")


def test_unknown_collect_window_without_websocket_is_not_valued(tmp_path):
    config = _config(tmp_path)
    conn = _db(config)
    _collected(conn, "TCB", 1_000_000, 400_000)
    conn.execute("INSERT INTO flow_15m(symbol, day, investor_group, time, buy_volume, sell_volume) "
                 "VALUES (?, ?, 'all', ?, ?, ?)", ("TCB", DAY, "09:30", None, 9_000_000))
    conn.commit()
    conn.close()

    item = _record(config, ["TCB"])['items']["TCB"]

    assert item["active_net"] is None
    assert item["sources"] == ()


def test_open_session_sources_are_json_lists_in_the_evening_journal(tmp_path, monkeypatch):
    from tests.test_daily import _evening, _plan
    from tradingagents import daily, rank

    monkeypatch.setattr(rank, "hanoi_now", lambda: MORNING)
    config = _config(tmp_path)
    _plan(config)
    conn = _db(config)
    _collected(conn, "HDB", 2_000_000, 1_000_000)
    conn.commit()
    conn.close()

    _evening(config, DAY)
    record = daily.read_day(config, "VN30", DAY)["evening"]["flow"]

    assert record["items"]["HDB"]["sources"] == []
