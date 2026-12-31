"""Acceptance tests of the evening report's "Dòng tiền" entry (AC-16 to AC-21, AC-46)."""

import json
from datetime import datetime

import pytest

from tests.test_daily import ROWS, _evening, _plan
from tests.test_rank import _book
from tradingagents import collect, daily, market_stream, money_flow, rank
from tradingagents.ui import views

DAY = "2026-11-06"
LATER = datetime(2026, 11, 6, 16, 0, tzinfo=rank.HANOI)
MORNING = datetime(2026, 11, 6, 11, 0, tzinfo=rank.HANOI)
NONE_LINE = f"Không có số liệu dòng tiền của ngày {DAY}. Chạy `tradingagents collect` để có."
OPEN_LINE = "Phiên chưa đóng cửa nên chưa có số liệu dòng tiền cả ngày."


def _config(tmp_path):
    return {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}


def _db(config):
    conn = collect.connect(config)
    conn.executescript(market_stream.SCHEMA)
    return conn


def _insert(conn, table, **row):
    conn.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))


def _collected(conn, symbol, buy, sell, close=10_000, foreign=(None, None), day=DAY):
    _insert(conn, "flow_15m", symbol=symbol, day=day, investor_group="all", time="09:15",
            buy_volume=buy, sell_volume=sell)
    _insert(conn, "day_summary", symbol=symbol, day=day, close=close, foreign_buy=foreign[0],
            foreign_sell=foreign[1])


def _latest(conn, symbol, history="14:46", board="14:46", day=DAY, price=10_000,
            totals=(3_000_000, 1_000_000), foreign=(2_000_000, 500_000)):
    _insert(conn, "stream_latest", symbol=symbol, day=day, price=price, buy_total=totals[0],
            sell_total=totals[1], foreign_buy=foreign[0], foreign_sell=foreign[1],
            history_at=f"{day}T{history}:00+07:00", board_at=f"{day}T{board}:00+07:00")


def _minute(conn, symbol, time, day=DAY, price=10_000, totals=(3_000_000, 1_000_000),
            foreign=(2_000_000, 500_000)):
    _insert(conn, "stream_1m", symbol=symbol, day=day, time=time, price=price, buy_total=totals[0],
            sell_total=totals[1], foreign_buy=foreign[0], foreign_sell=foreign[1])


def _record(config, symbols, day=DAY, now=LATER):
    return money_flow.read(config, symbols, day, day_totals=True, now=now).day_record(symbols)


def _line(text, label):
    return next(line for line in text.splitlines() if line.startswith(f"- **{label}**"))


@pytest.mark.unit
def test_each_list_holds_the_three_largest_of_its_own_sign_by_value(tmp_path):
    config = _config(tmp_path)
    conn = _db(config)
    nets = {"AAA": 4, "BBB": 3, "CCC": 2, "DDD": 1, "EEE": -1, "FFF": -2, "GGG": -3, "HHH": -4}
    for symbol, net in nets.items():
        buy, sell = 1_000_000 * (5 + net), 1_000_000 * (5 - net)
        _collected(conn, symbol, buy, sell, foreign=(buy, sell))
    conn.commit()
    conn.close()
    text = daily.flow_markdown(_record(config, list(nets)))

    assert _line(text, "Mua chủ động ròng") == (
        "- **Mua chủ động ròng**: AAA +80.0 tỷ (mua 90%); BBB +60.0 tỷ (mua 80%); CCC +40.0 tỷ (mua 70%)")
    assert _line(text, "Bán chủ động ròng") == (
        "- **Bán chủ động ròng**: HHH -80.0 tỷ (mua 10%); GGG -60.0 tỷ (mua 20%); FFF -40.0 tỷ (mua 30%)")
    assert _line(text, "Khối ngoại mua ròng") == "- **Khối ngoại mua ròng**: AAA +80.0 tỷ; BBB +60.0 tỷ; CCC +40.0 tỷ"
    assert _line(text, "Khối ngoại bán ròng") == "- **Khối ngoại bán ròng**: HHH -80.0 tỷ; GGG -60.0 tỷ; FFF -40.0 tỷ"


@pytest.mark.unit
def test_an_empty_list_says_nobody(tmp_path):
    config = _config(tmp_path)
    conn = _db(config)
    _collected(conn, "TCB", 2_000_000, 1_000_000, foreign=(2_000_000, 1_000_000))
    conn.commit()
    conn.close()
    text = daily.flow_markdown(_record(config, ["TCB"]))

    assert _line(text, "Bán chủ động ròng").endswith(": không có mã nào")
    assert _line(text, "Khối ngoại bán ròng").endswith(": không có mã nào")


@pytest.mark.unit
def test_a_listing_without_a_close_is_left_out_and_counted_as_without_data(tmp_path):
    config = _config(tmp_path)
    conn = _db(config)
    _collected(conn, "TCB", 2_000_000, 1_000_000)
    _collected(conn, "FPT", 9_000_000, 1_000_000, close=None)
    conn.commit()
    conn.close()
    text = daily.flow_markdown(_record(config, ["TCB", "FPT", "SSI"]))

    assert "Có số liệu cho 1/3 mã." in text and "FPT" not in text


@pytest.mark.unit
def test_the_close_falls_back_to_the_stream_and_then_to_the_last_bar(tmp_path):
    config = _config(tmp_path)
    conn = _db(config)
    for symbol in ("TCB", "FPT"):
        _collected(conn, symbol, 2_000_000, 1_000_000, close=None)
    _latest(conn, "TCB", price=20_000)
    _insert(conn, "bars_1m", symbol="FPT", ts=f"{DAY} 14:45", day=DAY, close=30_000)
    conn.commit()
    conn.close()
    items = _record(config, ["TCB", "FPT"])["items"]

    assert items["TCB"]["close"] == 20_000 and items["FPT"]["close"] == 30_000


@pytest.mark.unit
def test_collect_is_preferred_and_each_kind_falls_back_to_the_websocket(tmp_path):
    config = _config(tmp_path)
    conn = _db(config)
    _collected(conn, "TCB", 2_000_000, 1_000_000)          # no foreign figures stored
    _latest(conn, "TCB", totals=(1, 9), foreign=(700, 200))
    conn.commit()
    conn.close()
    record = _record(config, ["TCB"])

    assert record["items"]["TCB"]["active_net"] == 1_000_000
    assert record["items"]["TCB"]["foreign_net"] == 500
    assert "Nguồn: `collect` 1 mã, websocket 1 mã." in daily.flow_markdown(record)


@pytest.mark.unit
@pytest.mark.parametrize("history,board,active,foreign", [
    ("14:45", "14:45", 2_000_000, 1_500_000),
    ("14:44", "14:45", None, 1_500_000),
    ("14:45", "14:44", 2_000_000, None),
    ("11:00", "11:00", None, None),
])
def test_each_websocket_total_needs_its_own_stream_alive_at_1445(tmp_path, history, board, active, foreign):
    config = _config(tmp_path)
    conn = _db(config)
    _latest(conn, "TCB", history=history, board=board)
    _insert(conn, "bars_1m", symbol="TCB", ts=f"{DAY} 14:45", day=DAY, close=10_000)
    conn.commit()
    conn.close()
    item = _record(config, ["TCB"])["items"]["TCB"]

    assert (item["active_net"], item["foreign_net"]) == (active, foreign)


@pytest.mark.unit
def test_a_past_day_uses_its_own_closing_minutes_and_never_another_days_state(tmp_path):
    config = _config(tmp_path)
    conn = _db(config)
    _latest(conn, "TCB", day="2026-11-09", totals=(9_000_000, 0))
    _minute(conn, "TCB", "14:59")
    _latest(conn, "FPT", day="2026-11-09")
    _minute(conn, "FPT", "11:00")
    conn.commit()
    conn.close()
    record = _record(config, ["TCB", "FPT"], now=datetime(2026, 11, 10, 9, 0, tzinfo=rank.HANOI))

    assert record["items"]["TCB"]["active_net"] == 2_000_000
    assert record["items"]["FPT"]["active_net"] is None and record["items"]["FPT"]["sources"] == ()


@pytest.mark.unit
def test_totals_of_a_stream_alive_after_1445_count_though_the_last_minute_was_lost(tmp_path):
    config = _config(tmp_path)
    conn = _db(config)
    _minute(conn, "TCB", "14:48")
    _minute(conn, "TCB", "14:59", price=None, totals=(None, None), foreign=(None, None))  # a lost minute
    conn.commit()
    conn.close()
    item = _record(config, ["TCB"], now=datetime(2026, 11, 10, 9, 0, tzinfo=rank.HANOI))["items"]["TCB"]

    assert item["active_net"] == 2_000_000


@pytest.mark.unit
@pytest.mark.parametrize("source", ["collect", "websocket"])
def test_a_single_source_is_named_in_the_words_of_the_design(tmp_path, source):
    config = _config(tmp_path)
    conn = _db(config)
    if source == "collect":
        _collected(conn, "TCB", 2_000_000, 1_000_000)
        expected = "Nguồn: `collect`. Có số liệu cho 1/1 mã."
    else:
        _latest(conn, "TCB")
        expected = "Nguồn: websocket (số cuối phiên). Có số liệu cho 1/1 mã."
    conn.commit()
    conn.close()

    assert daily.flow_markdown(_record(config, ["TCB"])).splitlines()[0] == expected


@pytest.mark.unit
def test_figures_with_no_close_anywhere_never_leave_the_source_line_empty(tmp_path):
    config = _config(tmp_path)
    conn = _db(config)
    _collected(conn, "TCB", 2_000_000, 1_000_000, close=None)
    conn.commit()
    conn.close()

    assert "Nguồn: ." not in daily.flow_markdown(_record(config, ["TCB"]))


@pytest.mark.unit
@pytest.mark.parametrize("state", ["absent", "empty", "damaged"])
def test_no_source_gives_one_line_naming_the_day(tmp_path, state):
    config = _config(tmp_path)
    if state == "empty":
        _db(config).close()
    elif state == "damaged":
        (tmp_path / "market.db").write_bytes(b"not a database" * 100)

    assert daily.flow_markdown(_record(config, ["TCB"])) == NONE_LINE


@pytest.mark.unit
@pytest.mark.parametrize("state", ["absent", "stored", "damaged"])
def test_before_1500_the_entry_says_the_session_is_not_closed(tmp_path, state):
    config = _config(tmp_path)
    if state == "stored":
        conn = _db(config)
        _collected(conn, "TCB", 2_000_000, 1_000_000)
        conn.commit()
        conn.close()
    elif state == "damaged":
        (tmp_path / "market.db").write_bytes(b"not a database" * 100)

    assert daily.flow_markdown(_record(config, ["TCB"], now=MORNING)) == OPEN_LINE


@pytest.mark.unit
def test_the_evening_keeps_the_figures_and_writes_them_for_the_basket_and_holdings(tmp_path, monkeypatch):
    monkeypatch.setattr(rank, "hanoi_now", lambda: LATER)
    config = {**_config(tmp_path / "logs"), "final_reports_dir": str(tmp_path / "final")}
    _plan(config)
    conn = _db(config)
    for symbol in ("HDB", "HPG", "TCB"):                   # TCB is held, outside the basket's rows
        _collected(conn, symbol, 2_000_000, 1_000_000, foreign=(100_000, 900_000))
    conn.commit()
    conn.close()

    result = _evening(config, DAY, rows=ROWS, book=_book(10_000_000, TCB=433),
                      prices={"HDB": 21_800, "TCB": 21_400})

    kept = daily.read_day(config, "VN30", DAY)["evening"]["flow"]
    assert kept == json.loads(json.dumps(result.flow))
    assert set(kept["items"]) == {"HDB", "HPG", "TCB"} and kept["sources"]["collect"] == 3
    parts = daily.evening_parts(result)
    assert parts[0][0] == "I. Phiên hôm nay"
    assert [entry[0] for entry in parts[0][2]] == ["Tổng kết", "Dòng tiền"]
    report_dir, page = daily.write_report(config, "evening", "VN30", DAY, parts)
    markdown = "\n".join(p.read_text() for p in report_dir.rglob("*.md"))
    assert "Có số liệu cho 3/3 mã." in markdown and "Dòng tiền" in page.read_text()


@pytest.mark.unit
def test_a_long_entry_moves_part_one_into_a_folder_that_stays_readable(tmp_path):
    result = daily.Evening("VN30", DAY, {}, None)
    result.flow = {"day": DAY, "has_source": True, "count": 3, "total": 3, "sources": {"collect": 3},
                   "items": {s: {"close": 10_000, "active_net": n, "active_buy": 5_000_000 + n,
                                 "active_sell": 5_000_000, "foreign_net": -n}
                             for s, n in (("AAA", 1_000_000), ("BBB", 2_000_000), ("CCC", -1_000_000))}}
    parts = daily.evening_parts(result)
    parts[0][2][1] = ("Dòng tiền", "flow.md", parts[0][2][1][2] + "\n" + "x" * daily._INLINE_THRESHOLD)
    report_dir, page = daily.write_report(
        {"results_dir": str(tmp_path), "final_reports_dir": str(tmp_path / "final")}, "evening", "VN30", DAY, parts)

    assert "(1_day/flow.md)" in (report_dir / "_index.md").read_text()
    assert "Mua chủ động ròng" in (report_dir / "1_day" / "flow.md").read_text()
    assert "Mua chủ động ròng" in page.read_text()


@pytest.mark.unit
def test_an_evening_before_1500_and_one_with_no_data_finish_with_one_line(tmp_path, monkeypatch):
    config = _config(tmp_path)
    _plan(config)
    for now, expected in ((MORNING, OPEN_LINE), (LATER, NONE_LINE)):
        monkeypatch.setattr(rank, "hanoi_now", lambda now=now: now)
        result = _evening(config, DAY)
        assert daily.evening_parts(result)[0][2][1][2] == expected
        assert daily.read_day(config, "VN30", DAY)["evening"]["breadth"]


@pytest.mark.unit
def test_an_evening_before_1500_with_a_stored_market_db_finishes_and_is_journalled(tmp_path, monkeypatch):
    monkeypatch.setattr(rank, "hanoi_now", lambda: MORNING)
    config = _config(tmp_path)
    _plan(config)
    conn = _db(config)
    _collected(conn, "HDB", 2_000_000, 1_000_000)          # an ordinary store, read during the session
    conn.commit()
    conn.close()

    result = _evening(config, DAY)

    assert daily.evening_parts(result)[0][2][1][2] == OPEN_LINE
    assert daily.read_day(config, "VN30", DAY)["evening"]["breadth"]


@pytest.mark.unit
def test_a_failing_read_leaves_the_evening_to_finish(tmp_path, monkeypatch):
    def fail(*_args, **_kwargs):
        raise RuntimeError("unexpected value")

    monkeypatch.setattr(money_flow, "read", fail)
    config = _config(tmp_path)
    _plan(config)
    result = _evening(config, DAY, book=_book(10_000_000, TCB=433), prices={"HDB": 21_800, "TCB": 21_400})

    assert daily.evening_parts(result)[0][2][1][2] == NONE_LINE
    assert daily.read_day(config, "VN30", DAY)["evening"]["orders"]


@pytest.mark.unit
@pytest.mark.parametrize("table", ["flow_15m", "day_summary", "stream_latest", "stream_1m", "bars_1m"])
def test_an_absent_table_does_not_stop_the_read(tmp_path, table):
    config = _config(tmp_path)
    conn = _db(config)
    _collected(conn, "TCB", 2_000_000, 1_000_000)
    _latest(conn, "TCB")
    conn.execute(f"DROP TABLE {table}")
    conn.commit()
    conn.close()

    assert daily.flow_markdown(_record(config, ["TCB"]))


@pytest.mark.unit
def test_a_journal_without_flow_is_still_read_by_the_overview(tmp_path):
    config = _config(tmp_path)
    _plan(config)
    daily.write_day(config, "VN30", DAY, "evening", {"breadth": {}, "closes": {}})

    overview = views.overview(config, "VN30", None, LATER)

    assert overview["tiles"]
    assert "flow" not in daily.read_day(config, "VN30", DAY)["evening"]
    assert daily.flow_markdown(daily.Evening("VN30", DAY, {}, None).flow)
