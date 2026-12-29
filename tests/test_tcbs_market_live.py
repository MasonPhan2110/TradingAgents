"""TCBS answers shaped like those seen live on 2026-12-29, and the board read by listings."""

import pytest

from tradingagents.dataflows.errors import NoMarketDataError
from tradingagents.dataflows.vendors import tcbs_market

pytestmark = pytest.mark.unit


def minute(t, s, bu, sd, bms, sms, **changes):
    """A ``bsa-ext`` row: one minute's volumes, and TCBS's rolling ``bms`` and ``sms``."""
    return {"bu": bu, "bms": bms, "bup": 0.5, "sd": sd, "sms": sms, "sdp": 0.5, "bsr": 1.0, "t": t, "s": s, **changes}


# HDB, 2026-12-29: 09:15, 09:16, 09:29, then 09:30, 09:31. ``bms`` falls, as it did live.
MINUTES = [
    minute("09:15", 1798510500, 73900, 0, 73900, 0),
    minute("09:16", 1798510560, 225200, 500, 299100, 500),
    minute("09:29", 1798511340, 900, 4500, 300000, 5000),
    minute("09:30", 1798511400, 200, 21500, 226300, 26500),
    minute("09:31", 1798511460, 0, 7000, 1100, 33000),
]


def windows(rows, window=15):
    return tcbs_market.supply_demand_windows("HDB", window, get=lambda path, params: {"ticker": "HDB", "data": rows})


def test_the_minutes_become_windows_with_running_totals():
    first, second = windows(MINUTES)
    assert first == {
        "time": "09:15:00", "at": "2026-12-29T09:15:00+07:00", "buy_volume": 300000.0, "sell_volume": 5000.0,
        "buy_total": 300000.0, "sell_total": 5000.0, "buy_ratio": pytest.approx(300000 / 305000),
        "sell_ratio": pytest.approx(5000 / 305000), "buy_sell_ratio": 60.0}
    assert second == {
        "time": "09:30:00", "at": "2026-12-29T09:30:00+07:00", "buy_volume": 200.0, "sell_volume": 28500.0,
        "buy_total": 300200.0, "sell_total": 33500.0, "buy_ratio": pytest.approx(200 / 28700),
        "sell_ratio": pytest.approx(28500 / 28700), "buy_sell_ratio": pytest.approx(200 / 28500)}


def test_the_order_tcbs_sends_the_minutes_in_does_not_matter():
    assert windows(MINUTES[::-1]) == windows(MINUTES)


def test_windows_of_an_hour_start_on_the_hour():
    rows = windows([*MINUTES, minute("10:00", 1798513200, 100, 100, 100, 100)], 60)
    assert [(r["time"], r["buy_volume"], r["buy_total"]) for r in rows] == [
        ("09:00:00", 300200.0, 300200.0), ("10:00:00", 100.0, 300300.0)]
    assert rows[0]["at"] == "2026-12-29T09:00:00+07:00"


def test_a_window_without_active_trades_has_no_ratios():
    (row,) = windows([minute("14:45", 1798530300, 0, 0, 0, 0)])
    assert (row["buy_volume"], row["sell_volume"]) == (0.0, 0.0)
    assert [row[k] for k in ("buy_ratio", "sell_ratio", "buy_sell_ratio")] == [None] * 3


def test_an_unreadable_volume_leaves_its_window_and_later_totals_unknown():
    rows = windows([MINUTES[0], {**MINUTES[3], "bu": None}, minute("09:45", 1798512300, 100, 100, 1, 1)])
    assert [r["buy_volume"] for r in rows] == [73900.0, None, 100.0]
    assert [r["buy_total"] for r in rows] == [73900.0, None, None]
    assert [r["sell_total"] for r in rows] == [0.0, 21500.0, 21600.0]
    assert rows[1]["buy_ratio"] is None


def test_the_minutes_of_another_day_stay_in_their_own_window():
    yesterday = {**MINUTES[0], "s": MINUTES[0]["s"] - 86400}
    rows = windows([MINUTES[1], yesterday])
    assert [(r["at"][:10], r["buy_total"]) for r in rows] == [("2026-12-28", 73900.0), ("2026-12-29", 225200.0)]


def test_a_row_without_a_stamp_keeps_no_date():
    rows = windows([MINUTES[0], {**MINUTES[1], "s": None}])
    assert sorted((r["at"] or "") for r in rows) == ["", "2026-12-29T09:15:00+07:00"]


def test_ratios_of_zero_and_zero_are_unknown():
    row = {"bup": 0.0, "sdp": 0.0, "bsr": None, "t": "25/12"}
    (got,) = tcbs_market.supply_demand_month("SHS", get=lambda path, params: {"data": [row]})
    assert [got[k] for k in ("buy_ratio", "sell_ratio", "buy_sell_ratio")] == [None] * 3


# --- the board by listings -----------------------------------------------------------

class Board:
    """Answers ``tickers`` as TCBS did: the known codes only, and no ``data`` when none is."""

    def __init__(self, *known, dates=("29/12/2026",)):
        self.known, self.dates, self.calls = known, list(dates), []

    def __call__(self, path, params):
        self.calls.append((path, dict(params)))
        asked = params["tickers"].split(",")
        answer = {"tradingDate": self.dates[min(len(self.calls), len(self.dates)) - 1]}
        rows = [{"symbol": code, "totalVol": 100.0} for code in asked if code in self.known]
        return {**answer, "data": rows} if rows else answer


def test_the_listings_asked_are_read_in_one_request():
    get = Board("HDB", "FPT", "VNM")
    board = tcbs_market.board(tickers=["HDB", "FPT"], get=get)
    assert get.calls == [("/tartarus/v1/tickerCommons", {"tickers": "HDB,FPT"})]
    assert (board["basket"], board["trading_date"]) == (None, "2026-12-29")
    assert [r["symbol"] for r in board["rows"]] == ["FPT", "HDB"]
    basket = tcbs_market.board("VN30", get=lambda path, params: {"data": [{"symbol": "FPT"}]})
    assert board.keys() == basket.keys() and board["rows"][0].keys() == basket["rows"][0].keys()


def test_listings_are_spelled_once_and_what_is_no_listed_share_is_left_out():
    get = Board("HDB", "FPT")
    tcbs_market.board(tickers=["hdb.VN", "HDB", "VNINDEX", "AAPL.US", "fpt", "ZZZ"], get=get)
    assert get.calls[0][1] == {"tickers": "HDB,FPT,ZZZ"}


def test_a_row_for_a_listing_not_asked_is_dropped():
    answer = {"data": [{"symbol": "FPT"}, {"symbol": "VNM"}]}
    board = tcbs_market.board(tickers=["FPT"], get=lambda path, params: answer)
    assert [r["symbol"] for r in board["rows"]] == ["FPT"]


def test_an_empty_list_is_refused_before_any_request():
    get = Board()
    with pytest.raises(ValueError):
        tcbs_market.board(tickers=[], get=get)
    assert get.calls == []


def test_no_usable_listing_is_no_data_without_a_request():
    get = Board()
    with pytest.raises(NoMarketDataError):
        tcbs_market.board(tickers=["VNINDEX"], get=get)
    assert get.calls == []


def test_listings_tcbs_does_not_know_are_no_data():
    with pytest.raises(NoMarketDataError):
        tcbs_market.board(tickers=["ZZZ"], get=Board())


def test_many_listings_are_asked_in_parts_and_merged(monkeypatch):
    monkeypatch.setattr(tcbs_market, "BOARD_TICKERS", 2)
    get = Board("AAA", "BBB", "CCC")
    board = tcbs_market.board(tickers=["CCC", "BBB", "AAA"], get=get)
    assert [c[1]["tickers"] for c in get.calls] == ["CCC,BBB", "AAA"]
    assert [r["symbol"] for r in board["rows"]] == ["AAA", "BBB", "CCC"]
    assert board["trading_date"] == "2026-12-29"


def test_parts_of_different_days_have_no_trading_date(monkeypatch):
    monkeypatch.setattr(tcbs_market, "BOARD_TICKERS", 1)
    get = Board("AAA", "BBB", dates=("29/12/2026", "30/12/2026"))
    assert tcbs_market.board(tickers=["AAA", "BBB"], get=get)["trading_date"] is None


def test_only_the_listings_tcbs_knows_have_a_row():
    board = tcbs_market.board(tickers=["HDB", "ZZZ", "FPT"], get=Board("HDB", "FPT", "VNM"))
    assert [r["symbol"] for r in board["rows"]] == ["FPT", "HDB"]


def test_a_part_without_known_listings_does_not_lose_the_others(monkeypatch):
    monkeypatch.setattr(tcbs_market, "BOARD_TICKERS", 1)
    board = tcbs_market.board(tickers=["ZZZ", "FPT"], get=Board("FPT"))
    assert [r["symbol"] for r in board["rows"]] == ["FPT"]
    assert board["trading_date"] == "2026-12-29"


def test_the_basket_is_ignored_when_listings_are_given():
    board = tcbs_market.board("no-such-basket", tickers=["FPT"], get=Board("FPT"))
    assert board["basket"] is None


@pytest.mark.parametrize("said", [
    "``totalVol`` equalled the sum of the day's minute bars",
    "``HH:MM:SS`` of Hanoi for a match, with no date",
    "The board's ``tradingDate`` (``dd/MM/yyyy``) was the session's date",
    "``s`` is in seconds, carries the session's date",
])
def test_what_the_dating_rules_rest_on_is_stated(said):
    assert said in " ".join(tcbs_market.__doc__.split())


def test_thirty_listings_take_one_request():
    codes = [f"A{i:02d}" for i in range(30)]
    get = Board(*codes)
    assert len(tcbs_market.board(tickers=codes, get=get)["rows"]) == 30
    assert len(get.calls) == 1
