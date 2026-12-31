import sqlite3

from tradingagents import daily, money_flow


def _db(tmp_path):
    path = tmp_path / "market.db"
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE flow_15m (symbol TEXT, day TEXT, investor_group TEXT, time TEXT, buy_volume REAL, sell_volume REAL);
        CREATE TABLE day_summary (symbol TEXT, day TEXT, close REAL, foreign_buy REAL, foreign_sell REAL);
        CREATE TABLE stream_latest (symbol TEXT, day TEXT, price REAL, buy_total REAL, sell_total REAL,
            foreign_buy REAL, foreign_sell REAL, history_at TEXT, board_at TEXT);
        CREATE TABLE stream_1m (symbol TEXT, day TEXT, time TEXT, price REAL, buy_total REAL, sell_total REAL,
            foreign_buy REAL, foreign_sell REAL);
        CREATE TABLE bars_1m (symbol TEXT, day TEXT, time TEXT, close REAL);
    """)
    conn.executemany("INSERT INTO flow_15m VALUES (?, ?, 'all', '09:15', ?, ?)", [
        ("TCB", "2026-11-06", 1_000_000, 400_000),
    ])
    conn.executemany("INSERT INTO day_summary VALUES (?, ?, ?, ?, ?)", [
        ("TCB", "2026-11-06", 100_000, 500_000, 200_000),
        ("FPT", "2026-11-06", 200_000, None, None),
    ])
    conn.execute("INSERT INTO stream_latest VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 ("FPT", "2026-11-06", 200_000, 900_000, 1_200_000, 800_000, 1_000_000,
                  "2026-11-06T14:46:00+07:00", "2026-11-06T14:46:00+07:00"))
    conn.commit()
    conn.close()
    return {"market_db_path": str(path), "results_dir": str(tmp_path)}


def test_day_record_uses_collect_then_websocket_and_separates_buy_sell(tmp_path):
    flow = money_flow.read(_db(tmp_path), ["TCB", "FPT", "SSI"], "2026-11-06",
                           day_totals=True, now=money_flow.datetime.fromisoformat("2026-11-06T16:00:00+07:00"))
    record = flow.day_record(["TCB", "FPT", "SSI"])
    text = daily.flow_markdown(record)

    assert record["count"] == 2
    assert "Nguồn: `collect` 1 mã, websocket 1 mã." in text
    assert "Mua chủ động ròng**: TCB +60.0 tỷ" in text
    assert "Bán chủ động ròng**: FPT -60.0 tỷ" in text
    assert "Khối ngoại mua ròng**: TCB +30.0 tỷ" in text
    assert "Khối ngoại bán ròng**: FPT -40.0 tỷ" in text


def test_flow_markdown_has_exact_missing_and_open_session_states():
    assert daily.flow_markdown({"day": "2026-11-06", "open": True}) == (
        "Phiên chưa đóng cửa nên chưa có số liệu dòng tiền cả ngày.")
    assert daily.flow_markdown({"day": "2026-11-06", "count": 0, "total": 3, "items": {}}) == (
        "Không có số liệu dòng tiền của ngày 2026-11-06. Chạy `tradingagents collect` để có.")


def test_flow_markdown_marks_a_wholly_unknown_kind_as_missing():
    text = daily.flow_markdown({
        "day": "2026-11-06", "count": 2, "total": 2, "has_source": True,
        "sources": {"collect": 2}, "items": {
            "TCB": {"close": 100, "foreign_net": 1},
            "FPT": {"close": 100, "foreign_net": -1},
        },
    })
    assert "Mua chủ động ròng**: không có số liệu" in text
    assert "Bán chủ động ròng**: không có số liệu" in text


def test_evening_parts_keeps_old_record_and_places_flow_after_summary():
    result = daily.Evening("VN30", "2026-11-06", {}, None)
    entries = daily.evening_parts(result)[0][2]
    assert [entry[0] for entry in entries] == ["Tổng kết", "Dòng tiền"]
