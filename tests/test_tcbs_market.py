"""TCBS's supply and demand, trades, board and put-through deals, read from sample answers."""

import logging
from datetime import UTC, date, datetime

import pytest

from tradingagents import collect
from tradingagents.dataflows.errors import (
    NoMarketDataError,
    VendorNotConfiguredError,
    VendorUnavailableError,
)
from tradingagents.dataflows.vendors import tcbs, tcbs_market

pytestmark = pytest.mark.unit

WINDOW_ROW = {"bu": 1000000, "bms": 5000000, "bup": 0.65, "sd": 800000, "sms": 3000000, "sdp": 0.35,
              "bsr": 1.25, "t": "09:15:00", "s": 1640995200000}
DAY_ROW = {"bup": 0.6, "sdp": 0.4, "bsr": 1.5, "t": "09:15"}
MONTH_ROW = {"bup": 0.55, "sdp": 0.45, "bsr": 1.22, "t": "29/12"}
TRADE_ROW = {"p": 98500, "v": 200, "a": "BU", "ba": 5000, "sa": 3000, "hl": True, "t": "09:15:02"}

# name, function, sample answer
TICKER_FUNCTIONS = [
    ("windows", tcbs_market.supply_demand_windows, {"data": [WINDOW_ROW]}),
    ("day", tcbs_market.supply_demand_day, {"data": [DAY_ROW]}),
    ("month", tcbs_market.supply_demand_month, {"data": [MONTH_ROW]}),
    ("trades", tcbs_market.trades, {"total": 1, "data": [TRADE_ROW]}),
]
ALL = pytest.mark.parametrize("function,answer", [f[1:] for f in TICKER_FUNCTIONS],
                              ids=[f[0] for f in TICKER_FUNCTIONS])


class Get:
    """A fake ``get`` that records each request; an exception among the answers is raised."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, path, params):
        self.calls.append((path, dict(params)))
        answer = self.answers[min(len(self.calls), len(self.answers)) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer


def trade_pages(count, total=True):
    """``count`` trades as TCBS serves them: newest first, 100 to a page. ``v`` is the age rank."""
    rows = [{**TRADE_ROW, "v": volume} for volume in range(count, 0, -1)]
    pages = [{"data": rows[i:i + 100], **({"total": count} if total else {})} for i in range(0, count, 100)]
    return [*pages, {"data": [], **({"total": count} if total else {})}]


# --- requests -----------------------------------------------------------------------

@ALL
def test_without_get_the_request_goes_through_tcbs_get(function, answer, monkeypatch):
    fake = Get(answer)
    monkeypatch.setattr(tcbs, "_get", fake)
    assert function("FPT")
    assert len(fake.calls) == 1


@ALL
def test_with_get_tcbs_get_is_not_called(function, answer, monkeypatch):
    other, fake = Get({}), Get(answer)
    monkeypatch.setattr(tcbs, "_get", other)
    assert function("FPT", get=fake)
    assert (len(fake.calls), other.calls) == (1, [])


@ALL
def test_a_paced_client_s_call_works_as_get(function, answer):
    fake = Get(answer)
    client = collect.Client(rate=5, get=fake, sleep=lambda s: None, clock=lambda: 0.0)
    assert function("FPT", get=client.call)
    assert client.requests == 1


def test_the_pages_of_trades_are_paced_by_the_client():
    waits = []
    client = collect.Client(rate=5, get=Get(*trade_pages(250)), sleep=waits.append, clock=lambda: 0.0)
    assert len(tcbs_market.trades("FPT", get=client.call)) == 250
    assert client.requests == 3
    assert waits == [pytest.approx(0.2)] * 2


@ALL
@pytest.mark.parametrize("ticker", ["FPT", "fpt", "FPT.VN"])
def test_every_spelling_requests_the_same_code(function, answer, ticker):
    fake = Get(answer)
    function(ticker, get=fake)
    assert fake.calls[0][0].startswith("/nyx/v1/intraday/FPT/")


@ALL
@pytest.mark.parametrize("ticker", ["AAPL.US", "", "VNINDEX", "VN30F1M", "41I1GB000"])
def test_a_ticker_that_is_no_listed_share_sends_no_request(function, answer, ticker):
    fake = Get(answer)
    with pytest.raises(NoMarketDataError):
        function(ticker, get=fake)
    assert fake.calls == []


@ALL
@pytest.mark.parametrize("error", [VendorNotConfiguredError("sign in"), VendorUnavailableError("busy"),
                                   collect.Refused("gone")], ids=["config", "unavailable", "refused"])
def test_errors_from_get_reach_the_caller(function, answer, error):
    with pytest.raises(type(error)) as caught:
        function("FPT", get=Get(error))
    assert caught.value is error


@pytest.mark.parametrize("error", [VendorNotConfiguredError("sign in"), VendorUnavailableError("busy"),
                                   collect.Refused("gone")], ids=["config", "unavailable", "refused"])
def test_a_later_page_that_fails_gives_no_partial_list(error):
    fake = Get(trade_pages(250)[0], error)
    with pytest.raises(type(error)) as caught:
        tcbs_market.trades("FPT", get=fake)
    assert caught.value is error


@ALL
@pytest.mark.parametrize("body", [{}, {"data": []}, {"data": None}, {"data": "x"}, {"data": {"a": 1}},
                                  {"data": [1, "x", None]}])
def test_no_usable_row_is_no_data_naming_the_ticker(function, answer, body):
    with pytest.raises(NoMarketDataError) as caught:
        function("fpt.vn", get=Get(body))
    assert caught.value.symbol == "fpt.vn"


@ALL
def test_a_row_that_is_not_an_object_is_skipped(function, answer):
    mixed = {**answer, "data": [None, "x", *answer["data"], 3]}
    assert len(function("FPT", get=Get(mixed, {"data": []}))) == 1


# --- supply and demand --------------------------------------------------------------

def test_windows_send_the_window_and_group():
    fake = Get({"data": [WINDOW_ROW]})
    tcbs_market.supply_demand_windows("TCB", 60, "shark", get=fake)
    tcbs_market.supply_demand_windows("TCB", get=fake)
    path = "/nyx/v1/intraday/TCB/bsa-ext"
    assert fake.calls == [(path, {"timeWindow": 60, "tWindow": 15, "type": "shark"}),
                          (path, {"timeWindow": 15, "tWindow": 15, "type": "all"})]


def test_day_and_month_send_their_parameters():
    fake = Get({"data": [DAY_ROW]})
    tcbs_market.supply_demand_day("TCB", "Wolf", get=fake)
    fake.answers = [{"data": [MONTH_ROW]}]
    tcbs_market.supply_demand_month("TCB", "SHEEP", get=fake)
    assert fake.calls == [("/nyx/v1/intraday/TCB/bsa", {"type": "wolf"}),
                          ("/nyx/v1/intraday/TCB/bsa-month", {"timeWindow": "1M", "type": "sheep"})]


@pytest.mark.parametrize("function", [tcbs_market.supply_demand_windows, tcbs_market.supply_demand_day,
                                      tcbs_market.supply_demand_month])
def test_an_unknown_group_is_refused_before_any_request(function):
    fake = Get({})
    with pytest.raises(ValueError, match="sheep, wolf, shark, all"):
        function("FPT", group="whale", get=fake)
    assert fake.calls == []


def test_an_unknown_window_is_refused_before_any_request():
    fake = Get({})
    with pytest.raises(ValueError, match="15, 60"):
        tcbs_market.supply_demand_windows("FPT", 30, get=fake)
    assert fake.calls == []


def test_a_window_row_is_read_into_named_fields():
    # The volumes, totals and ratios come from ``bu`` and ``sd``: ``bms`` and ``sms`` roll.
    rows = tcbs_market.supply_demand_windows("FPT", get=Get({"data": [WINDOW_ROW]}))
    assert rows == [{"time": "09:15:00", "at": "2022-01-01T07:00:00+07:00", "buy_volume": 1000000.0,
                     "sell_volume": 800000.0, "buy_total": 1000000.0, "sell_total": 800000.0,
                     "buy_ratio": pytest.approx(10 / 18), "sell_ratio": pytest.approx(8 / 18),
                     "buy_sell_ratio": 1.25}]
    assert all(type(rows[0][k]) is float for k in ("buy_volume", "sell_volume", "buy_total", "sell_total"))


@pytest.mark.parametrize("stamp,at", [
    (1640995200, "2022-01-01T07:00:00+07:00"),
    ("1640995200000", "2022-01-01T07:00:00+07:00"),
    (None, None), ("", None), ("abc", None), (float("nan"), None), (float("inf"), None),
    (10 ** 400, None), (10 ** 20, None),
])
def test_the_stamp_is_read_as_milliseconds_or_seconds(stamp, at):
    rows = tcbs_market.supply_demand_windows("FPT", get=Get({"data": [{**WINDOW_ROW, "s": stamp}]}))
    assert rows[0]["at"] == at


def test_a_missing_or_unreadable_number_is_none():
    row = {"bu": "", "bms": "x", "bup": float("nan"), "sd": [1], "sms": float("inf")}
    rows = tcbs_market.supply_demand_windows("FPT", get=Get({"data": [row]}))
    assert set(rows[0].values()) == {None}


def test_a_day_row_has_a_time_with_seconds_and_its_ratios():
    rows = tcbs_market.supply_demand_day("FPT", get=Get({"data": [DAY_ROW]}))
    assert rows == [{"time": "09:15:00", "buy_ratio": 0.6, "sell_ratio": 0.4, "buy_sell_ratio": 1.5}]


def test_intraday_rows_are_oldest_first_and_untimed_rows_last():
    data = [{"t": "10:00", "bup": 1}, {"bup": 2}, {"t": "09:15:00", "bup": 3}, {"t": "x", "bup": 4}]
    rows = tcbs_market.supply_demand_day("FPT", get=Get({"data": data}))
    assert [(r["time"], r["buy_ratio"]) for r in rows] == [
        ("09:15:00", 3.0), ("10:00:00", 1.0), (None, 2.0), (None, 4.0)]


def test_month_dates_take_the_latest_year_not_after_today():
    data = [{**MONTH_ROW, "t": t} for t in ("05/01", "29/12")]
    rows = tcbs_market.supply_demand_month("FPT", today=date(2027, 1, 5), get=Get({"data": data}))
    assert rows == [
        {"date": "2026-12-29", "buy_ratio": 0.55, "sell_ratio": 0.45, "buy_sell_ratio": 1.22},
        {"date": "2027-01-05", "buy_ratio": 0.55, "sell_ratio": 0.45, "buy_sell_ratio": 1.22},
    ]


def test_a_leap_day_takes_the_year_that_has_it():
    rows = tcbs_market.supply_demand_month("FPT", today=date(2029, 1, 10),
                                           get=Get({"data": [{**MONTH_ROW, "t": "29/02"}]}))
    assert rows[0]["date"] == "2028-02-29"


def test_today_is_hanoi_s_date_by_default(monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            # 20:00 UTC on 4 January is already 5 January in Hanoi.
            return datetime(2027, 1, 4, 20, 0, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(tcbs_market, "datetime", Clock)
    rows = tcbs_market.supply_demand_month("FPT", get=Get({"data": [{**MONTH_ROW, "t": "05/01"}]}))
    assert rows[0]["date"] == "2027-01-05"


@pytest.mark.parametrize("text", ["32/01", "abc", None, "29/02"])
def test_a_month_row_without_a_real_date_is_dropped_with_a_warning(text, caplog):
    data = [{**MONTH_ROW, "t": text}, {**MONTH_ROW, "t": "01/03"}]
    with caplog.at_level(logging.WARNING):
        rows = tcbs_market.supply_demand_month("FPT", today=date(2027, 3, 10), get=Get({"data": data}))
    assert [r["date"] for r in rows] == ["2027-03-01"]
    assert len(caplog.records) == 1


def test_a_month_of_unreadable_dates_is_no_data():
    with pytest.raises(NoMarketDataError):
        tcbs_market.supply_demand_month("FPT", get=Get({"data": [{**MONTH_ROW, "t": "abc"}]}))


def test_windows_are_oldest_first_and_an_untimed_one_last():
    data = [{"t": "10:00", "bu": 1, "sd": 0}, {"bu": 2, "sd": 0}, {"t": "09:15:00", "bu": 3, "sd": 0}]
    rows = tcbs_market.supply_demand_windows("FPT", get=Get({"data": data}))
    assert [(r["time"], r["buy_volume"]) for r in rows] == [
        ("09:15:00", 3.0), ("10:00:00", 1.0), (None, 2.0)]


# --- trades -------------------------------------------------------------------------

@pytest.mark.parametrize("count,requests", [(250, 3), (100, 1), (200, 2)])
def test_trades_reads_pages_until_the_total_and_returns_oldest_first(count, requests):
    fake = Get(*trade_pages(count))
    rows = tcbs_market.trades("FPT", get=fake)
    assert [r["volume"] for r in rows] == [float(v) for v in range(1, count + 1)]
    assert fake.calls == [("/nyx/v1/intraday/FPT/his/paging", {"page": p, "size": 100})
                          for p in range(requests)]


@pytest.mark.parametrize("count,requests", [(250, 3), (40, 1), (200, 3)])
def test_without_a_total_a_short_or_empty_page_is_the_last(count, requests):
    fake = Get(*trade_pages(count, total=False))
    assert len(tcbs_market.trades("FPT", get=fake)) == count
    assert len(fake.calls) == requests


def test_an_empty_page_before_the_total_warns_with_both_counts(caplog):
    first = {**trade_pages(100)[0], "total": 250}
    with caplog.at_level(logging.WARNING):
        rows = tcbs_market.trades("FPT", get=Get(first, {}))
    assert len(rows) == 100
    assert "100" in caplog.text and "250" in caplog.text


def test_skipped_rows_still_count_towards_the_total(caplog):
    fake = Get({"total": 2, "data": [TRADE_ROW, None]})
    with caplog.at_level(logging.WARNING):
        assert len(tcbs_market.trades("FPT", get=fake)) == 1
    assert (len(fake.calls), caplog.records) == (1, [])


def test_trades_of_one_second_keep_tcbs_s_order_reversed():
    data = [{**TRADE_ROW, "v": 3}, {**TRADE_ROW, "v": 2}, {**TRADE_ROW, "v": 1}]
    rows = tcbs_market.trades("FPT", get=Get({"total": 3, "data": data}))
    assert [r["volume"] for r in rows] == [1.0, 2.0, 3.0]


def test_a_trade_row_is_read_into_named_fields():
    rows = tcbs_market.trades("FPT", get=Get({"total": 1, "data": [TRADE_ROW]}))
    assert rows == [{"time": "09:15:02", "price": 98500.0, "volume": 200.0, "side": "buy",
                     "buy_total": 5000.0, "sell_total": 3000.0, "highlight": True}]


@pytest.mark.parametrize("text,side", [
    ("BU", "buy"), ("Buy up", "buy"), ("buy UP", "buy"), ("SD", "sell"), ("Sell down", "sell"),
    ("sd", "sell"), ("", None), (None, None), ("ATO", None),
])
def test_the_side_of_a_trade(text, side):
    rows = tcbs_market.trades("FPT", get=Get({"total": 1, "data": [{**TRADE_ROW, "a": text}]}))
    assert rows[0]["side"] == side


@pytest.mark.parametrize("value,highlight", [(True, True), (False, False), (None, False), ("false", False)])
def test_highlight_is_a_boolean(value, highlight):
    rows = tcbs_market.trades("FPT", get=Get({"total": 1, "data": [{**TRADE_ROW, "hl": value}]}))
    assert rows[0]["highlight"] is highlight


def test_a_trade_with_nothing_readable_is_none_not_zero():
    rows = tcbs_market.trades("FPT", get=Get({"total": 1, "data": [{"p": "x", "v": ""}]}))
    assert rows == [{"time": None, "price": None, "volume": None, "side": None,
                     "buy_total": None, "sell_total": None, "highlight": False}]


# --- what the module says -----------------------------------------------------------

def test_the_docstrings_state_what_is_not_published_or_covered():
    module = " ".join(tcbs_market.__doc__.split())
    assert "does not publish the thresholds" in module
    assert "not verified" in module
    doc = " ".join(tcbs_market.trades.__doc__.split())
    for said in ("current day only", "undated", "repeat or be missed", "paced"):
        assert said in doc


@pytest.mark.parametrize("point,state", [
    ("``bup`` and ``sdp`` are fractions", "seen"), ("add up to 1", "seen"),
    ("``bsr`` is buying over selling", "seen"), ("``timeWindow=60``", "seen"),
    ("``s`` is in seconds", "seen"), ("same clock time as ``t``", "seen"),
    ("``bms`` and ``sms`` are sums over the last", "seen"),
    ("the board's quantities, ``room`` and put-through ``vol``", "seen"),
    ("the board's total value", "seen"), ("``vol`` equals ``val``", "seen"),
    ("``tickers`` takes codes joined by commas", "seen"), ("``a`` reads", "seen"),
    ("newest first", "seen"), ("time format of put-through ``time``", "seen"),
    ("``tradingDate``", "not verified"), ("order book", "not verified"),
])
def test_each_point_of_the_live_check_is_marked_seen_or_not(point, state):
    # A point is one item of the dated list; what the run could not show says so in its item.
    module = tcbs_market.__doc__
    assert "Live check of 2026-12-29" in module and "HTTP 401" not in module
    items = [" ".join(item.split()) for item in module.split("\n- ")[1:]]
    matching = [item for item in items if point in item]
    assert matching
    assert all(("not verified" in item) == (state == "not verified") for item in matching)


@pytest.mark.parametrize("function", [
    tcbs_market.supply_demand_windows, tcbs_market.supply_demand_day,
    tcbs_market.supply_demand_month, tcbs_market.trades, tcbs_market.board,
    tcbs_market.put_through,
])
def test_each_function_says_what_was_seen_and_when(function):
    doc = " ".join(function.__doc__.split())
    assert "Seen live on 2026-12-29" in doc


# --- the board and put-through deals ------------------------------------------------

BOARD_ROW = {
    "symbol": "FPT", "matchPrice": 98500, "matchQtty": 200, "change": -500, "changePercent": -0.51,
    "refPrice": 99000, "ceilPrice": 105900, "floorPrice": 92100, "open": 99000, "high": 99500,
    "low": 98000, "avg": 98700, "totalVol": 1200000, "totalVal": 118440000000,
    "buyForeignQtty": 30000, "sellForeignQtty": 40000, "room": "84",
    **{f"bidPrice0{i}": 98500 - 100 * i for i in (1, 2, 3)},
    **{f"bidQtty0{i}": 1000 * i for i in (1, 2, 3)},
    **{f"offerPrice0{i}": 98500 + 100 * i for i in (1, 2, 3)},
    **{f"offerQtty0{i}": 2000 * i for i in (1, 2, 3)},
}
BOARD = {"tradingDate": "29/10/2024", "data": [BOARD_ROW]}
ADVERT_ROW = {"symbol": "FPT", "price": 98500, "vol": 20000, "time": "20:00:03", "status": "A"}
MATCH_ROW = {"symbol": "VNM", "price": 68000, "vol": 10000, "val": 680000000,
             "time": "20231220-02:16:13.588", "accumulatedValue": 1360000000}
PUT_THROUGH = {"buyAdv": [ADVERT_ROW], "sellAdv": [ADVERT_ROW], "match": [MATCH_ROW]}

MARKET_FUNCTIONS = pytest.mark.parametrize(
    "function,answer", [(tcbs_market.board, BOARD), (tcbs_market.put_through, PUT_THROUGH)],
    ids=["board", "put_through"])


def board_row(**changes):
    return tcbs_market.board(get=Get({"data": [{**BOARD_ROW, **changes}]}))["rows"][0]


@MARKET_FUNCTIONS
def test_market_requests_go_through_tcbs_get_looked_up_at_call_time(function, answer, monkeypatch):
    fake = Get(answer)
    monkeypatch.setattr(tcbs, "_get", fake)
    assert function()
    assert len(fake.calls) == 1


@MARKET_FUNCTIONS
def test_market_functions_with_get_do_not_call_tcbs_get(function, answer, monkeypatch):
    other, fake = Get({}), Get(answer)
    monkeypatch.setattr(tcbs, "_get", other)
    assert function(get=fake)
    assert (len(fake.calls), other.calls) == (1, [])


@MARKET_FUNCTIONS
def test_a_paced_client_s_call_works_for_market_functions(function, answer):
    client = collect.Client(rate=5, get=Get(answer), sleep=lambda s: None, clock=lambda: 0.0)
    assert function(get=client.call)
    assert client.requests == 1


@MARKET_FUNCTIONS
@pytest.mark.parametrize(
    "error",
    [VendorNotConfiguredError("sign in"), VendorUnavailableError("busy"), collect.Refused("gone")],
    ids=["config", "unavailable", "refused"])
def test_errors_from_get_reach_the_market_caller(function, answer, error):
    with pytest.raises(type(error)) as caught:
        function(get=Get(error))
    assert caught.value is error


def test_board_sends_one_request_with_only_the_index():
    fake = Get(BOARD)
    tcbs_market.board("VN30", get=fake)
    assert fake.calls == [("/tartarus/v1/tickerCommons", {"index": 2})]


@pytest.mark.parametrize("name,key,index", [
    ("vn30", "VN30", 2), ("vn-all_share", "VNALLSHARE", 12),
    ("hnx", "HNX", 3), (" Hose ", "HOSE", 1),
])
def test_basket_names_are_those_of_list_symbols(name, key, index):
    fake = Get(BOARD)
    assert tcbs_market.board(name, get=fake)["basket"] == key
    assert fake.calls[0][1] == {"index": index}


def test_an_unknown_basket_is_refused_before_any_request():
    fake = Get({})
    with pytest.raises(ValueError, match="HOSE, VN30, HNX, HNX30"):
        tcbs_market.board("SP500", get=fake)
    assert fake.calls == []


def test_a_board_row_is_read_into_named_fields():
    def levels(*pairs):
        return [{"price": p, "volume": v} for p, v in pairs]

    board = tcbs_market.board(get=Get(BOARD))
    assert board == {"basket": "VN30", "trading_date": "2024-10-29", "rows": [{
        "symbol": "FPT", "price": 98500.0, "match_volume": 200.0, "change": -500.0,
        "change_percent": -0.51, "reference": 99000.0, "ceiling": 105900.0, "floor": 92100.0,
        "open": 99000.0, "high": 99500.0, "low": 98000.0, "average": 98700.0,
        "volume": 1200000.0, "value": 118440000000.0, "foreign_buy": 30000.0,
        "foreign_sell": 40000.0, "foreign_room": 84.0,
        "bids": levels((98400.0, 1000.0), (98300.0, 2000.0), (98200.0, 3000.0)),
        "asks": levels((98600.0, 2000.0), (98700.0, 4000.0), (98800.0, 6000.0)),
    }]}


def test_board_rows_are_sorted_by_symbol():
    data = [{**BOARD_ROW, "symbol": s} for s in ("VNM", "acb", "FPT")]
    rows = tcbs_market.board(get=Get({"data": data}))["rows"]
    assert [r["symbol"] for r in rows] == ["ACB", "FPT", "VNM"]


@pytest.mark.parametrize("price,volume,level", [
    (0, 500, {"price": None, "volume": 500.0}),
    ("ATO", 500, {"price": None, "volume": 500.0}),
    ("ATC", "700", {"price": None, "volume": 700.0}),
    (0, 0, {"price": None, "volume": None}),
    (None, None, {"price": None, "volume": None}),
    ("", "", {"price": None, "volume": None}),
])
def test_a_level_without_a_price_or_missing(price, volume, level):
    row = board_row(bidPrice02=price, bidQtty02=volume, offerPrice02=price, offerQtty02=volume)
    for side in ("bids", "asks"):
        assert len(row[side]) == 3
        assert row[side][1] == level


def test_levels_that_tcbs_leaves_out_are_still_three():
    rows = tcbs_market.board(get=Get({"data": [{"symbol": "FPT"}]}))["rows"]
    assert rows[0]["bids"] == rows[0]["asks"] == [{"price": None, "volume": None}] * 3


@pytest.mark.parametrize("room,expected", [
    ("84", 84.0), ("0", 0.0), (0, 0.0), ("", None), (None, None), ("x", None),
])
def test_foreign_room_is_a_number(room, expected):
    value = board_row(room=room)["foreign_room"]
    assert value == expected and type(value) is type(expected)


@pytest.mark.parametrize("text,expected", [
    ("29/10/2024", "2024-10-29"), (None, None), ("", None),
    ("2024-10-29", None), ("32/01/2024", None),
])
def test_the_trading_date_is_iso_or_none(text, expected):
    board = tcbs_market.board(get=Get({"tradingDate": text, "data": [BOARD_ROW]}))
    assert board["trading_date"] == expected


def test_prices_of_zero_are_none_but_volumes_and_values_stay_zero():
    zeros = dict.fromkeys(("matchPrice", "open", "high", "low", "avg", "matchQtty", "totalVol",
                           "totalVal", "buyForeignQtty", "sellForeignQtty", "change"), 0)
    row = board_row(**zeros)
    assert [row[k] for k in ("price", "open", "high", "low", "average")] == [None] * 5
    assert [row[k] for k in ("match_volume", "volume", "value", "foreign_buy", "foreign_sell",
                             "change")] == [0.0] * 6


def test_an_unreadable_board_number_is_none():
    row = board_row(matchPrice="x", totalVol="", totalVal=float("nan"), refPrice=[1], change=None)
    assert [row[k] for k in ("price", "volume", "value", "reference", "change")] == [None] * 5


def test_every_number_a_board_row_leaves_out_is_none_not_zero():
    board = tcbs_market.board(get=Get({"data": [{"symbol": "FPT"}]}))
    row = board["rows"][0]
    assert board["trading_date"] is None
    assert {k for k, v in row.items() if v is not None} == {"symbol", "bids", "asks"}


def test_board_rows_that_are_no_object_or_have_no_symbol_are_skipped():
    data = [None, "x", {"matchPrice": 1}, {"symbol": ""}, BOARD_ROW]
    rows = tcbs_market.board(get=Get({"data": data}))["rows"]
    assert [r["symbol"] for r in rows] == ["FPT"]


@pytest.mark.parametrize("body", [
    {}, {"data": []}, {"data": None}, {"data": "x"}, {"data": {"a": 1}},
    {"data": [1, None, {"matchPrice": 1}]},
])
def test_a_board_without_a_usable_row_is_no_data_naming_the_basket(body):
    with pytest.raises(NoMarketDataError) as caught:
        tcbs_market.board("vn-30", get=Get(body))
    assert caught.value.symbol == "vn-30"


@pytest.mark.parametrize("name,floor,number", [
    ("HOSE", "HOSE", 1), ("hnx", "HNX", 2), ("UpCom", "UPCOM", 3),
])
def test_put_through_sends_the_floor_number(name, floor, number):
    fake = Get(PUT_THROUGH)
    assert tcbs_market.put_through(name, get=fake)["floor"] == floor
    assert fake.calls == [("/tartarus/v1/putThroughSnaps", {"floor": number})]


@pytest.mark.parametrize("name", ["VN30", "", "1"])
def test_an_unknown_floor_is_refused_before_any_request(name):
    fake = Get({})
    with pytest.raises(ValueError, match="HOSE, HNX, UPCOM"):
        tcbs_market.put_through(name, get=fake)
    assert fake.calls == []


def test_put_through_rows_are_read_into_named_fields():
    advert = {"symbol": "FPT", "price": 98500.0, "volume": 20000.0, "time": "20:00:03",
              "status": "A"}
    assert tcbs_market.put_through(get=Get(PUT_THROUGH)) == {
        "floor": "HOSE", "buy_adverts": [advert], "sell_adverts": [advert],
        "matches": [{"symbol": "VNM", "price": 68000.0, "volume": 10000.0, "value": 680000000.0,
                     "time": "20231220-02:16:13.588", "accumulated_value": 1360000000.0}],
    }


def test_put_through_keeps_tcbs_s_order():
    data = [{**ADVERT_ROW, "symbol": s} for s in ("VNM", "ACB", "FPT")]
    rows = tcbs_market.put_through(get=Get({"buyAdv": data}))["buy_adverts"]
    assert [r["symbol"] for r in rows] == ["VNM", "ACB", "FPT"]


def test_put_through_missing_fields_are_none():
    deals = tcbs_market.put_through(get=Get({"buyAdv": [{"symbol": "FPT", "price": "x"}],
                                             "match": [{"symbol": "FPT", "vol": ""}]}))
    assert deals["buy_adverts"] == [
        {"symbol": "FPT", "price": None, "volume": None, "time": None, "status": None}]
    assert deals["matches"] == [{"symbol": "FPT", "price": None, "volume": None, "value": None,
                                 "time": None, "accumulated_value": None}]


def test_put_through_skips_rows_that_are_no_object_or_have_no_symbol():
    data = [None, "x", {"price": 1}, ADVERT_ROW]
    deals = tcbs_market.put_through(get=Get({"sellAdv": data}))
    assert [r["symbol"] for r in deals["sell_adverts"]] == ["FPT"]


@pytest.mark.parametrize("body", [
    {"buyAdv": [], "sellAdv": [], "match": []}, {"match": []},
    {"buyAdv": [None], "sellAdv": None},
])
def test_no_deals_yet_is_three_empty_lists(body):
    assert tcbs_market.put_through(get=Get(body)) == {
        "floor": "HOSE", "buy_adverts": [], "sell_adverts": [], "matches": []}


@pytest.mark.parametrize("body", [{}, {"data": []}, {"buyAdv": None, "sellAdv": "x", "match": {}}])
def test_put_through_without_any_list_is_no_data_naming_the_floor(body):
    with pytest.raises(NoMarketDataError) as caught:
        tcbs_market.put_through("hnx", get=Get(body))
    assert caught.value.symbol == "hnx"
