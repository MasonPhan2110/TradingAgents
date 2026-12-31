"""``SessionState``: the records of both streams merged into the latest state of each listing and
index. Frames are shaped like the live ones and read by the client's own decoders."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from tradingagents import market_stream
from tradingagents.dataflows.vendors import tcbs_stream as ts

pytestmark = pytest.mark.unit

DAY = "2026-12-29"
T = 1798525860  # 13:31:00 on DAY in Hanoi
NOW = datetime(2026, 12, 29, 6, 31, tzinfo=UTC)  # the same moment, as the client stamps it
BOOK = [f"{side}{level}_{what}" for side in ("bid", "ask") for level in (1, 2, 3) for what in ("price", "volume")]


def _at(seconds=0):
    return NOW + timedelta(seconds=seconds)


def _hanoi(seconds=0):
    return f"2026-12-29T13:31:{seconds:02d}+07:00"


def _board(channel, body, at=0):
    (record,) = ts.decode_board(f"s|{channel}|{json.dumps(body)}", _at(at))
    return record


def _book(channel, prefix, prices, volumes, symbol="FPT", at=0):
    body = {"symbol": symbol}
    for level, (price, volume) in enumerate(zip(prices, volumes, strict=True), 1):
        body[f"{prefix}Price0{level}"], body[f"{prefix}Qtty0{level}"] = price, volume
    return _board(channel, body, at)


def _bid(prices=("99900", "99800", "99700"), volumes=("1000", "2000", "3000"), **kw):
    return _book(1, "bid", prices, volumes, **kw)


def _ask(prices=("100000", "100100", "100200"), volumes=("400", "500", "600"), **kw):
    return _book(2, "offer", prices, volumes, **kw)


def _match(total="1000", price="100000", symbol="FPT", at=0, **kw):
    return _board(6, {"symbol": symbol, "matchPrice": price, "matchQtty": "200", "change": 500.0,
                      "totalVolume": total, "totalValue": "100000000", **kw}, at)


def _foreign(at=0, **kw):
    return _board(3, {"symbol": "FPT", "buyForeignQtty": "8000", "sellForeignQtty": "3000", "room": "-25", **kw}, at)


def _band(at=0, **kw):
    return _board(4, {"symbol": "FPT", "ceilPrice": 106500, "floorPrice": 92700, "refPrice": 99600, **kw}, at)


def _snapshot(*listings, day="29/12/2026", at=0):
    frame = "s|38|" + json.dumps({"data": list(listings), "tradingDate": day})
    return ts.decode_board(frame, _at(at))


FULL = {
    "symbol": "FPT", "ceilPrice": "106500", "floorPrice": "92700", "refPrice": "99600",
    "bidPrice01": "99900", "bidPrice02": "99800", "bidPrice03": "99700",
    "bidQtty01": "1000", "bidQtty02": "2000", "bidQtty03": "3000",
    "offerPrice01": "100000", "offerPrice02": "100100", "offerPrice03": "100200",
    "offerQtty01": "400", "offerQtty02": "500", "offerQtty03": "600",
    "matchPrice": "100000", "matchQtty": "200", "change": 400.0, "totalVolume": "18615600",
    "totalValue": "327544735000", "buyForeignQtty": "8745100", "sellForeignQtty": "3621275", "room": "174112875",
}


def _tick(total=1000, value=1e8, sec=T, price=100_000, symbol="FPT", at=0, **kw):
    body = {"symbol": symbol, "closePrice": price, "closeVol": 200, "change": 600, "totalTrading": total,
            "totalTradingValue": value, "timeSec": str(sec), "buyUpAcc": 700, "sellDownAcc": 300, **kw}
    (record,) = ts.decode_history(f"C001|{symbol}|{json.dumps(body)}", _at(at))
    return record


def _demand(sec=T, code="C002S60", symbol="FPT", at=0, **kw):
    body = {"symbol": symbol, "timeSec": str(sec), "totalBUVolAcc": 900, "totalSDVolAcc": 400, **kw}
    (record,) = ts.decode_history(f"{code}|{symbol}|{json.dumps(body)}", _at(at))
    return record


def _index(number=1, at=0, **kw):
    return _board(8, {"indexNumber": number, "index": 1700.5, "change": -3.5, "changePercent": -0.2,
                      "volume": 5e8, "value": 1.5e13, "increase": 100, "decrease": 200, "notChange": 50,
                      "ceilIncrease": 7, "floorDecrease": 3, **kw}, at)


def _state(*records, symbols=("FPT",)):
    state = market_stream.SessionState(DAY)
    state.follow(symbols, _at())
    for record in records:
        state.apply(record)
    return state


def _dated(*records, **kw):
    """A state that has heard today's date, so that it gives rows."""
    return _state(_demand(totalBUVolAcc=None, totalSDVolAcc=None), *records, **kw)


def _row(state, symbol="FPT"):
    return {row["symbol"]: row for row in state.latest_rows()}[symbol]


def _indices(state):
    return {row["code"]: row for row in state.index_rows()}


def _pick(row, *names):
    return tuple(row[name] for name in names)


SHARED = ("price", "change", "volume_total", "value_total")


def test_a_row_has_the_tables_columns():
    state = _dated(_index())

    assert set(_row(state)) == {
        "symbol", "day", *SHARED, "ceiling", "floor", "reference", *BOOK, "foreign_buy", "foreign_sell",
        "foreign_room", "buy_total", "sell_total", "record_at", "board_at", "history_at"}
    assert set(_indices(state)["VNINDEX"]) == {
        "code", "day", "value", "change", "change_percent", "volume_total", "value_total", "advances",
        "declines", "unchanged", "ceilings", "floors", "record_at", "board_at"}
    assert _row(state)["day"] == _indices(state)["VNINDEX"]["day"] == DAY


def test_the_snapshot_gives_band_match_book_totals_foreign_and_room():
    state = _state(*_snapshot(FULL), symbols=("FPT", "VCB"))

    assert state.dated_today
    (row,) = state.latest_rows()  # VCB was asked for and is absent
    assert _pick(row, "symbol", "ceiling", "floor", "reference") == ("FPT", 106500, 92700, 99600)
    assert _pick(row, *SHARED) == (100000, 400, 18615600, 327544735000)
    assert _pick(row, *BOOK) == (99900, 1000, 99800, 2000, 99700, 3000, 100000, 400, 100100, 500, 100200, 600)
    assert _pick(row, "foreign_buy", "foreign_sell", "foreign_room") == (8745100, 3621275, 174112875)
    assert _pick(row, "buy_total", "sell_total") == (None, None)


def test_a_snapshot_of_another_day_is_ignored():
    state = _state(*_snapshot(FULL, day="28/12/2026"))

    assert not state.dated_today
    assert _dated(*_snapshot(FULL, day="28/12/2026")).latest_rows()[0]["ceiling"] is None


def test_a_snapshot_listing_without_a_book_keeps_the_book_known():
    row = _row(_dated(_bid(), *_snapshot({"symbol": "FPT", "ceilPrice": "106500"})))

    assert _pick(row, "ceiling", "bid1_price", "bid1_volume") == (106500, 99900, 1000)


@pytest.mark.parametrize("record, fields", [
    (_bid(), {"bid1_price": 99900, "bid1_volume": 1000, "bid2_price": 99800, "bid2_volume": 2000,
              "bid3_price": 99700, "bid3_volume": 3000}),
    (_ask(), {"ask1_price": 100000, "ask1_volume": 400, "ask2_price": 100100, "ask2_volume": 500,
              "ask3_price": 100200, "ask3_volume": 600}),
    (_foreign(), {"foreign_buy": 8000, "foreign_sell": 3000, "foreign_room": -25}),
    (_band(), {"ceiling": 106500, "floor": 92700, "reference": 99600}),
    (_match(), {"price": 100000, "change": 500, "volume_total": 1000, "value_total": 100000000}),
    (_tick(), {"price": 100000, "change": 600, "volume_total": 1000, "value_total": 1e8,
               "buy_total": 700, "sell_total": 300}),
    (_demand(), {"buy_total": 900, "sell_total": 400}),
])
def test_each_record_updates_only_its_own_fields(record, fields):
    row = _row(_state(_demand(totalBUVolAcc=None, totalSDVolAcc=None), record))

    market = [name for name in row if name not in ("symbol", "day", "record_at", "board_at", "history_at")]
    assert {name: row[name] for name in market if row[name] is not None} == fields


def test_session_prices_put_through_history_frames_and_c002s900_change_nothing():
    others = [
        _board(5, {"symbol": "FPT", "high": 1, "low": 1, "avg": 1, "open": 1}, at=5),
        _board(17, {"symbol": "FPT", "price": 1, "vol": 1}, at=5),
        _board(22, {"symbol": "FPT", "matchPrice": "1", "time": "13:31:00"}, at=5),
        _demand(code="C002S900", totalBUVolAcc=10**9, at=5),
    ]
    assert not _state(*others).dated_today
    assert _row(_dated(_match(), *others)) == _row(_dated(_match()))


def test_an_unknown_number_never_erases_a_known_one():
    row = _row(_dated(
        _band(), _band(ceilPrice=None, refPrice=99700),
        _foreign(), _foreign(buyForeignQtty=None),
        _match(), _match(total=None, price=None, change=None),
        _demand(), _demand(sec=T + 60, totalBUVolAcc=None),
    ))

    assert _pick(row, "ceiling", "reference", "foreign_buy") == (106500, 99700, 8000)
    assert _pick(row, "price", "change", "volume_total") == (100000, 500, 1000)
    assert row["buy_total"] == 900


def test_a_bid_or_ask_record_replaces_its_three_levels_whole():
    row = _row(_dated(
        _bid(), _ask(),
        _bid(prices=("99500", None, None), volumes=("10", None, None)),
    ))

    assert _pick(row, *BOOK[:6]) == (99500, 10, None, None, None, None)
    assert _pick(row, "ask1_price", "ask3_volume") == (100000, 600)


@pytest.mark.parametrize("price", [0, -100])
def test_a_price_of_zero_or_less_is_unknown_and_volumes_are_kept(price):
    row = _row(_dated(
        _match(price=price), _band(ceilPrice=price), _bid(prices=(price, "99800", "99700"), volumes=("0", "1", "2")),
        _ask(prices=(price, price, price)),
    ))

    assert _pick(row, "price", "ceiling", "bid1_price", "bid1_volume") == (None, None, None, 0)
    assert _pick(row, "ask1_price", "ask1_volume", "floor") == (None, 400, 92700)
    assert _row(_dated(_tick(price=price)))["price"] is None


def test_the_same_c001_record_twice_changes_nothing():
    once = _row(_state(_tick()))

    assert _row(_state(_tick(), _tick(at=20))) == once
    assert once["record_at"] == _hanoi()


def test_totals_are_the_largest_tcbs_sent_never_sums():
    row = _row(_state(
        _tick(total=1300, value=1.3e8, buyUpAcc=900, sellDownAcc=400),
        _tick(total=1000, value=1.0e8, sec=T - 1, price=99_000, at=1),
    ))

    assert _pick(row, "volume_total", "value_total", "buy_total", "sell_total") == (1300, 1.3e8, 900, 400)
    assert row["price"] == 100000


def test_records_of_one_second_out_of_order_give_the_latest_match_by_value():
    later = _tick(total=1300, value=1.3e8, price=100_100)
    earlier = _tick(total=1300, value=1.2e8, price=100_000, closeVol=300)

    for order in ((earlier, later), (later, earlier)):
        assert _row(_state(*order))["price"] == 100100


def test_an_older_board_total_does_not_lower_it_or_the_price():
    row = _row(_dated(_match(total="2000", price="100100"), _match(total="1500", price="99000")))

    assert _pick(row, "price", "volume_total") == (100100, 2000)


@pytest.mark.parametrize("record", [
    _tick(sec=T - 86400), _tick(sec=""), _demand(sec=T - 86400), _demand(sec=""), _demand(sec=1e20),
])
def test_a_history_record_not_of_today_is_ignored(record):
    state = _state(record)

    assert not state.dated_today
    assert state.latest_rows() == []


def test_the_day_is_the_one_in_hanoi():
    midnight = int(datetime(2026, 12, 28, 17, tzinfo=UTC).timestamp())  # 00:00 of DAY in Hanoi

    assert _state(_tick(sec=midnight)).dated_today
    assert not _state(_tick(sec=midnight - 1)).dated_today


def test_no_rows_before_anything_dated_today_has_arrived():
    state = _state(_bid(), _match(), _band(), _index())

    assert not state.dated_today
    assert state.latest_rows() == state.index_rows() == []

    state.apply(_tick())

    assert state.dated_today
    assert _row(state)["bid1_price"] == 99900  # what came before is kept
    assert list(_indices(state)) == ["VNINDEX"]


def test_a_new_session_starts_empty():
    _dated(_match(), _index())

    state = market_stream.SessionState("2026-12-30")
    state.follow(["FPT"], _at())

    assert not state.dated_today
    state.apply(_tick())  # the earlier day's
    assert state.latest_rows() == state.index_rows() == []


def test_listings_not_followed_are_ignored():
    state = _state(_tick(symbol="VCB"), *_snapshot({**FULL, "symbol": "VCB"}), _bid(symbol="VCB"))

    assert not state.dated_today
    assert state.latest_rows() == []


def test_listings_followed_later_are_added_and_one_not_heard_of_has_no_row():
    state = _state(_tick())
    state.follow(["vcb", "FPT", "HPG"], _at(60))
    state.apply(_tick(symbol="VCB"))

    assert [row["symbol"] for row in state.latest_rows()] == ["FPT", "VCB"]


def test_the_two_indices_and_no_other():
    state = _dated(_index(1), _index(2, ceilIncrease=None, floorDecrease=None), _index(5))

    rows = _indices(state)
    assert list(rows) == ["VNINDEX", "VN30"]
    assert _pick(rows["VNINDEX"], "value", "change", "change_percent", "volume_total", "value_total") == (
        1700.5, -3.5, -0.2, 5e8, 1.5e13)
    assert _pick(rows["VNINDEX"], "advances", "declines", "unchanged", "ceilings", "floors") == (100, 200, 50, 7, 3)
    assert _pick(rows["VN30"], "ceilings", "floors", "advances") == (None, None, 100)
    assert rows["VN30"]["record_at"] == _hanoi()


def test_an_index_keeps_what_is_known_and_its_totals_do_not_go_down():
    row = _indices(_dated(_index(), _index(index=1701, volume=4e8, value=None, increase=None)))["VNINDEX"]

    assert _pick(row, "value", "volume_total", "value_total", "advances") == (1701, 5e8, 1.5e13, 100)


@pytest.mark.parametrize("board, history, price", [("2000", 1000, 100_500), ("1000", 2000, 99_000),
                                                   ("1000", 1000, 100_500)])
def test_shared_columns_come_from_the_stream_with_the_larger_total_and_the_board_on_a_tie(board, history, price):
    row = _row(_state(_match(total=board, price="100500"), _tick(total=history, price=99_000)))

    assert row["price"] == price
    assert row["volume_total"] == max(int(board), history)
    assert row["change"] == (500 if price == 100_500 else 600)
    assert row["buy_total"] == 700


def test_record_at_and_the_streams_last_signs_of_life_are_in_hanoi_time():
    state = _state(_tick(), _bid(at=2), _index(at=2))
    state.alive("board", _at(10))
    state.alive("history", _at(20))

    assert _pick(_row(state), "record_at", "board_at", "history_at") == (_hanoi(2), _hanoi(10), _hanoi(20))
    assert _indices(state)["VNINDEX"]["board_at"] == _hanoi(10)


def _both():
    state = _state(_match(total="2000", price="100500"), _bid(), _tick(total=1000, price=99_000), _index())
    state.alive("board", _at(1))
    state.alive("history", _at(1))
    return state


def test_a_lost_stream_keeps_its_values_and_stops_feeding_the_shared_columns():
    state = _both()
    before = _row(state)

    state.lost("history", _at(5))
    assert _row(state) == before

    state = _both()
    state.lost("board", _at(5))
    row = _row(state)
    assert _pick(row, "price", "volume_total", "bid1_price", "board_at") == (99000, 1000, 99900, _hanoi(1))
    assert state.index_rows() == []


def test_with_both_streams_lost_there_is_no_row():
    state = _both()
    state.lost("board", _at(5))
    state.lost("history", _at(5))

    assert state.latest_rows() == state.index_rows() == []


def test_a_lost_board_stays_as_it_was_while_history_has_sent_nothing_of_the_listing():
    state = _dated(_match(), _bid())
    before = _row(state)

    state.lost("board", _at(5))

    assert _pick(_row(state), *SHARED, "bid1_price") == _pick(before, *SHARED, "bid1_price")


def test_signing_in_again_clears_that_streams_fields_only():
    state = _both()
    state.lost("board", _at(5))
    state.signed_in("board", _at(30))

    row = _row(state)
    assert _pick(row, *BOOK) == (None,) * 12
    assert _pick(row, "price", "volume_total", "buy_total") == (99000, 1000, 700)
    (index,) = state.index_rows()
    assert _pick(index, "value", "volume_total", "advances") == (None, None, None)

    state.apply(_match(total="500", price="98000", at=31))  # a total may be lower on a new connection
    state.lost("history", _at(32))
    assert _pick(_row(state), "price", "volume_total") == (98000, 500)


def test_signing_in_again_to_history_clears_its_totals_and_forgets_what_it_saw():
    state = _both()
    state.lost("history", _at(5))
    state.signed_in("history", _at(30))

    row = _row(state)
    assert _pick(row, "buy_total", "sell_total", "price", "bid1_price") == (None, None, 100500, 99900)

    state.apply(_tick(total=1000, price=99_000, at=31))
    assert _row(state)["buy_total"] == 700


def test_a_listing_cleared_in_both_streams_is_written_as_unknown_not_left_as_it_was():
    state = _both()
    for stream in ("board", "history"):
        state.lost(stream, _at(5))
        state.signed_in(stream, _at(10))

    row = _row(state)
    assert _pick(row, *SHARED, *BOOK, "buy_total") == (None,) * 17


@pytest.mark.parametrize("record", [
    _bid(symbol="VCB"), _ask(symbol="VCB"), _match(symbol="VCB", total="9000", price="1"), _tick(symbol="VCB"),
    _demand(symbol="VCB", totalBUVolAcc=5000), _board(3, {"symbol": "VCB", "buyForeignQtty": "1"}),
    _board(4, {"symbol": "VCB", "ceilPrice": 1}), *_snapshot({**FULL, "symbol": "VCB"}),
])
def test_a_record_of_one_listing_leaves_the_others_alone(record):
    state = _dated(_bid(), _match(), _band(), _foreign(), symbols=("FPT", "VCB"))
    before = _row(state)

    state.apply(record)

    assert _row(state) == before


def test_a_history_record_with_unknown_numbers_erases_nothing():
    row = _row(_state(_tick(), _tick(total=None, value=None, price=None, sec=T + 1, change=None,
                                     buyUpAcc=None, sellDownAcc=None)))

    assert _pick(row, *SHARED, "buy_total", "sell_total") == (100000, 600, 1000, 1e8, 700, 300)


def test_snapshot_prices_of_zero_or_less_are_unknown():
    state = _state(*_snapshot({**FULL, "ceilPrice": "0", "floorPrice": "-1", "refPrice": "0",
                               "matchPrice": "0", "bidPrice01": "0", "offerPrice01": "-5"}))

    row = _row(state)
    assert _pick(row, "ceiling", "floor", "reference", "price", "bid1_price", "ask1_price") == (None,) * 6
    assert _pick(row, "bid1_volume", "ask1_volume", "volume_total") == (1000, 400, 18615600)


def test_a_late_supply_and_demand_record_or_snapshot_never_lowers_a_total():
    demand = _row(_state(_demand(sec=T + 60), _demand(sec=T, totalBUVolAcc=100, totalSDVolAcc=50)))
    assert _pick(demand, "buy_total", "sell_total") == (900, 400)

    board = _row(_state(_match(total="2000", price="100500"), *_snapshot({**FULL, "totalVolume": "1500"})))
    assert _pick(board, "volume_total", "price") == (2000, 100500)


def test_a_cleared_listing_is_stored_as_unknown(tmp_path):
    state = _both()
    store = market_stream.Store({"market_db_path": str(tmp_path / "market.db")})
    store.write(latest=state.latest_rows())

    state.signed_in("board", _at(10))
    store.write(latest=state.latest_rows(), indices=state.index_rows())
    store.close()

    row = market_stream.latest(store.path, max_age=None, now=_at(60))["FPT"]
    assert _pick(row, "bid1_price", "bid1_volume") == (None, None)
    assert market_stream.latest_indices(store.path, max_age=None, now=_at(60))["VNINDEX"]["value"] is None


def test_rows_go_into_the_tables(tmp_path):
    state = _both()
    store = market_stream.Store({"market_db_path": str(tmp_path / "market.db")})
    store.write(latest=state.latest_rows(), indices=state.index_rows())
    store.close()

    assert market_stream.latest(store.path, max_age=None, now=_at(60))["FPT"]["bid1_price"] == 99900
    assert market_stream.latest_indices(store.path, max_age=None, now=_at(60))["VNINDEX"]["advances"] == 100
