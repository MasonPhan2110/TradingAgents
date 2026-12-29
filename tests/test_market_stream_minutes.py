"""``SessionState``'s minute series: which minute a record belongs to, what a finished minute holds and
what a lost connection leaves empty."""

from datetime import datetime, timedelta

import pytest

from tests.test_market_stream_state import (
    DAY,
    NOW,
    _ask,
    _bid,
    _demand,
    _foreign,
    _index,
    _match,
    _snapshot,
    _tick,
)
from tradingagents import market_stream, rank

pytestmark = pytest.mark.unit

BOTH = ("board", "history")
HISTORY_COLUMNS = ("volume", "buy_volume", "sell_volume", "buy_total", "sell_total")
BOARD_COLUMNS = ("imbalance", "foreign_buy", "foreign_sell")


def _when(clock):
    """``"13:31"`` or ``"13:31:05"`` on DAY in Hanoi."""
    return datetime.fromisoformat(f"{DAY}T{clock}").replace(tzinfo=rank.HANOI)


def _off(clock):
    """Seconds from 13:31:00, what the record helpers take as the time of receipt."""
    return (_when(clock) - NOW).total_seconds()


def _sec(clock):
    return int(_when(clock).timestamp())


def _pick(row, *names):
    return tuple(row[name] for name in names)


class Feed:
    """A state whose streams are signed in at ``start`` and then give a sign of life every 10 s."""

    def __init__(self, start="13:30:00", symbols=("FPT",), streams=BOTH, date=True):
        self.state = market_stream.SessionState(DAY)
        self.clock = _when(start)
        self.live = set()
        self.state.follow(symbols, self.clock)
        for stream in streams:
            self.sign_in(stream)
        if date:  # today's date, without any figure
            self.state.apply(_snapshot({"symbol": "FPT"}, at=_off(start))[0])

    def sign_in(self, stream):
        self.live.add(stream)
        self.state.signed_in(stream, self.clock)
        self.state.alive(stream, self.clock)

    def lose(self, stream):
        self.live.discard(stream)
        self.state.lost(stream, self.clock)

    def until(self, clock):
        target = _when(clock)
        while self.clock < target:
            self.clock = min(target, self.clock + timedelta(seconds=10))
            for stream in self.live:
                self.state.alive(stream, self.clock)

    def tick(self, clock, total, volume=200, received=None, **kw):
        sec = _sec(clock)
        self.state.apply(_tick(total=total, sec=sec, closeVol=volume, at=_off(received or clock), **kw))

    def demand(self, minute, received=None, **kw):
        at = _off(received) if received else _off(minute) + 60
        self.state.apply(_demand(sec=_sec(minute), at=at, **kw))

    def end(self, *minutes):
        """The loop finishing each minute 10 s after it ends, and what it would store."""
        rows, index_rows = {}, {}
        for minute in minutes:
            ended = _when(minute) + timedelta(seconds=70)
            self.until(ended.strftime("%H:%M:%S"))
            self.state.end_minute(minute)
            new, new_index = self.state.take_minutes()
            rows.update({(row["symbol"], row["time"]): row for row in new})
            index_rows.update({(row["code"], row["time"]): row for row in new_index})
        self.index_rows = index_rows
        return rows

    def row(self, minute):
        return self.end(minute)[("FPT", minute)]


def test_a_row_has_the_tables_columns():
    feed = Feed()
    feed.state.apply(_index(at=_off("13:30:05")))

    row = feed.row("13:31")

    assert set(row) == {"symbol", "day", "time", "price", "volume", "volume_total", "buy_volume", "sell_volume",
                        "buy_total", "sell_total", "imbalance", "foreign_buy", "foreign_sell"}
    assert _pick(row, "symbol", "day", "time") == ("FPT", DAY, "13:31")
    assert set(feed.index_rows[("VNINDEX", "13:31")]) == {
        "code", "day", "time", "value", "change", "volume_total", "value_total", "advances", "declines",
        "unchanged", "ceilings", "floors"}


def test_supply_and_demand_fills_the_minute_its_time_starts():  # AC-8
    feed = Feed()
    feed.until("13:32:00")
    feed.state.apply(_demand(sec=1798525860, at=_off("13:32:00"), totalBUVol=300, totalSDVol=100))

    rows = feed.end("13:31", "13:32")

    assert _pick(rows[("FPT", "13:31")], "buy_volume", "sell_volume") == (300, 100)
    assert _pick(rows[("FPT", "13:32")], "buy_volume", "sell_volume") == (0, 0)


def test_volume_is_the_rise_of_the_total_the_first_match_included():  # AC-9
    feed = Feed()
    feed.tick("13:31:05", total=1000, volume=200)
    feed.tick("13:31:40", total=1300, volume=300)

    assert _pick(feed.row("13:31"), "volume", "volume_total") == (500, 1300)


def test_matches_of_one_second_that_share_a_total_count_once_each():
    volumes = [100, 200, 300, 400, 500, 600, 700, 800, 900, 1000, 100, 200, 300, 400, 500, 1000]
    assert sum(volumes) == 8000
    feed = Feed(symbols=("FPT", "VCB"))
    feed.tick("13:30:20", total=3_953_800, symbol="VCB")
    for number, volume in enumerate(volumes):
        feed.tick("13:31:07", total=3_961_800, volume=volume, symbol="VCB", buyUpAcc=number)

    assert feed.end("13:30", "13:31")[("VCB", "13:31")]["volume"] == 8000


def test_an_exact_duplicate_is_not_counted_twice():
    feed = Feed()
    for _ in range(2):
        feed.tick("13:31:05", total=1000, volume=200)
        feed.tick("13:31:05", total=1000, volume=300)

    assert feed.row("13:31")["volume"] == 500


def test_an_auction_of_many_matches_in_one_second_with_a_book_at_price_zero():
    feed = Feed(start="14:29:00")
    for number in range(50):
        feed.tick("14:45:00", total=20_000 + 100 * 50, volume=100, buyUpAcc=number)
    feed.state.apply(_bid(prices=("0", "99800", "99700"), at=_off("14:45:01")))
    feed.state.apply(_ask(prices=("0", "100100", "100200"), at=_off("14:45:01")))

    row = feed.row("14:45")

    assert _pick(row, "price", "volume", "volume_total") == (100000, 5000, 25000)
    assert row["imbalance"] == pytest.approx((6000 - 1500) / 7500)


def test_quiet_minutes_of_the_closing_auction_have_rows_with_volume_zero():  # AC-11
    feed = Feed(start="14:28:00")
    feed.tick("14:29:30", total=1000, price=99_000)
    minutes = [f"14:{minute}" for minute in range(29, 45)]

    rows = feed.end(*minutes)

    assert [_pick(rows[("FPT", minute)], "price", "volume", "buy_volume", "sell_volume", "volume_total")
            for minute in minutes[1:]] == [(99000, 0, 0, 0, 1000)] * 15


def test_the_opening_auction_has_quiet_rows_without_a_price_until_it_matches():  # AC-11
    feed = Feed(start="08:59:00")
    quiet = [f"09:{minute:02d}" for minute in range(15)]

    rows = feed.end(*quiet)

    assert [_pick(rows[("FPT", minute)], "price", "volume", "buy_volume", "sell_volume", "volume_total")
            for minute in quiet] == [(None, 0, 0, 0, None)] * 15

    feed.tick("09:15:00", total=5000, volume=5000)  # the auction's match

    assert _pick(feed.row("09:15"), "price", "volume", "volume_total") == (100000, 5000, 5000)


@pytest.mark.parametrize(("sent", "expected"), [
    ({"totalBUVol": 300}, (300, 0)),
    ({"totalSDVol": 100}, (0, 100)),
    ({}, (0, 0)),
])
def test_a_missing_side_of_supply_and_demand_is_zero(sent, expected):  # AC-10
    feed = Feed()
    feed.tick("13:31:05", total=1000)
    feed.demand("13:31", **sent)

    assert _pick(feed.row("13:31"), "buy_volume", "sell_volume") == expected


def test_volume_without_supply_and_demand_is_unknown_until_the_record_comes():  # AC-10
    feed = Feed()
    feed.tick("13:31:05", total=1000)
    row = feed.row("13:31")
    assert _pick(row, "volume", "buy_volume", "sell_volume") == (200, None, None)

    feed.demand("13:31", received="13:32:20", totalBUVol=200)
    rows, _ = feed.state.take_minutes()

    (changed,) = rows
    assert _pick(changed, "time", "buy_volume", "sell_volume") == ("13:31", 200, 0)


def test_take_minutes_gives_only_new_or_changed_rows():  # AC-7
    feed = Feed()
    feed.tick("13:31:05", total=1000)
    feed.end("13:31")
    assert feed.state.take_minutes() == ([], [])

    feed.tick("13:31:50", total=1100, volume=100, received="13:32:12")
    rows, _ = feed.state.take_minutes()

    assert [_pick(row, "time", "volume", "volume_total") for row in rows] == [("13:31", 300, 1100)]
    feed.tick("13:31:50", total=1100, volume=100, received="13:32:13")  # the same record again
    assert feed.state.take_minutes() == ([], [])


def test_a_match_outside_the_trading_minutes_updates_totals_without_a_row():
    feed = Feed(start="11:28:00")
    feed.tick("11:30:01", total=5000)
    rows = feed.end("11:29", "11:30", "12:00")
    assert list(rows) == [("FPT", "11:29")]
    assert _pick(rows[("FPT", "11:29")], "volume", "volume_total") == (0, None)

    assert _pick(feed.row("13:00"), "volume", "volume_total", "price") == (0, 5000, 100000)


@pytest.mark.parametrize("minute", ["08:59", "11:30", "12:59", "15:00"])
def test_no_rows_outside_the_session_or_over_lunch(minute):  # AC-13
    feed = Feed(start="08:00:00")

    assert feed.end(minute) == {}


def test_no_rows_before_anything_dated_today():  # AC-13
    feed = Feed(date=False)
    feed.state.apply(_bid(at=_off("13:30:05")))
    feed.state.apply(_index(at=_off("13:30:05")))

    assert feed.end("13:31") == {} and feed.index_rows == {}

    feed.state.apply(_snapshot({"symbol": "FPT"}, at=_off("13:32:12"))[0])
    rows, index_rows = feed.state.take_minutes()
    assert [row["time"] for row in rows] == ["13:31"]
    assert [row["time"] for row in index_rows] == ["13:31"]


def test_a_minute_holds_the_board_as_it_was_at_its_end():  # AC-12
    feed = Feed()
    feed.state.apply(_match(total="1000", price="100000", at=_off("13:31:10")))
    feed.state.apply(_bid(volumes=("1000", "1000", "1000"), at=_off("13:31:10")))
    feed.state.apply(_ask(volumes=("500", "300", "200"), at=_off("13:31:10")))
    feed.state.apply(_foreign(at=_off("13:31:10")))
    feed.state.apply(_index(at=_off("13:31:10")))
    # Received in the next minute, applied before the loop ends this one.
    feed.state.apply(_match(total="2000", price="101000", at=_off("13:32:00")))
    feed.state.apply(_bid(volumes=("1", "1", "1"), at=_off("13:32:00")))
    feed.state.apply(_foreign(buyForeignQtty="9000", at=_off("13:32:01")))
    feed.state.apply(_index(index=1800.0, at=_off("13:32:01")))

    row = feed.row("13:31")

    assert _pick(row, "price", "volume_total", "foreign_buy", "foreign_sell") == (100000, 1000, 8000, 3000)
    assert row["imbalance"] == pytest.approx((3000 - 1000) / 4000)
    assert feed.index_rows[("VNINDEX", "13:31")]["value"] == 1700.5
    assert _pick(feed.row("13:32"), "price", "foreign_buy") == (101000, 9000)


def test_a_minute_holds_history_records_stamped_up_to_its_end():  # AC-12
    feed = Feed()
    feed.tick("13:31:59", total=1000, price=99_000)
    feed.tick("13:32:00", total=1500, price=99_500)
    feed.demand("13:31", totalBUVolAcc=700, totalSDVolAcc=300)
    feed.demand("13:32", totalBUVolAcc=900, totalSDVolAcc=400)

    row = feed.row("13:31")

    assert _pick(row, "price", "volume_total", "buy_total", "sell_total") == (99000, 1000, 700, 300)


@pytest.mark.parametrize(("bid", "ask", "expected"), [
    (("1", "2", "3"), None, None),
    (None, ("1", "2", "3"), None),
    (("0", "0", "0"), ("0", "0", "0"), None),
    ((None, None, None), (None, None, None), None),
    (("1", "2", "3"), (None, None, None), 1),
    (("0", "0", "0"), ("1", "2", "3"), -1),
])
def test_imbalance_needs_both_sides_and_one_of_them_not_empty(bid, ask, expected):  # AC-12
    feed = Feed()
    if bid:
        feed.state.apply(_bid(volumes=bid, at=_off("13:31:10")))
    if ask:
        feed.state.apply(_ask(volumes=ask, at=_off("13:31:10")))

    assert feed.row("13:31")["imbalance"] == expected


def test_the_shared_columns_come_from_the_stream_with_the_larger_total():
    feed = Feed()
    feed.state.apply(_match(total="1000", price="100000", at=_off("13:31:10")))
    feed.tick("13:31:20", total=1200, price=100_500)

    assert _pick(feed.row("13:31"), "price", "volume_total") == (100500, 1200)


def test_after_a_reconnect_what_was_traded_meanwhile_is_in_no_minute():  # AC-15
    feed = Feed(start="10:00:00")
    feed.tick("10:04:10", total=1000)
    feed.until("10:05:30")
    feed.lose("history")
    before = feed.end("10:05", "10:06", "10:07")
    feed.until("10:08:30")
    feed.sign_in("history")
    feed.tick("10:09:05", total=5100, volume=100)

    rows = {**before, **feed.end("10:08", "10:09")}

    assert [rows[("FPT", minute)]["volume"] for minute in ("10:05", "10:08", "10:09")] == [None, None, 100]
    for minute in ("10:05", "10:06", "10:07"):
        assert _pick(rows[("FPT", minute)], *HISTORY_COLUMNS, "price", "volume_total") == (None,) * 7
    assert _pick(rows[("FPT", "10:08")], *HISTORY_COLUMNS, "volume_total") == (None,) * 6
    assert _pick(rows[("FPT", "10:09")], "volume_total", "price") == (5100, 100000)


def test_without_history_the_board_still_fills_its_columns():  # AC-14
    feed = Feed(streams=("board",))
    feed.state.apply(_match(total="1000", price="100000", at=_off("13:31:10")))
    feed.state.apply(_bid(at=_off("13:31:10")))
    feed.state.apply(_ask(at=_off("13:31:10")))
    feed.state.apply(_index(at=_off("13:31:10")))

    row = feed.row("13:31")

    assert _pick(row, "price", "volume_total") == (100000, 1000)
    assert row["imbalance"] is not None
    assert _pick(row, *HISTORY_COLUMNS) == (None,) * 5
    assert ("VNINDEX", "13:31") in feed.index_rows


def test_without_the_board_there_are_no_board_columns_and_no_index_rows():  # AC-14
    feed = Feed()
    feed.state.apply(_bid(at=_off("13:30:10")))
    feed.state.apply(_ask(at=_off("13:30:10")))
    feed.state.apply(_foreign(at=_off("13:30:10")))
    feed.state.apply(_match(total="9000", price="1", at=_off("13:30:10")))
    feed.state.apply(_index(at=_off("13:30:10")))
    feed.until("13:31:30")
    feed.lose("board")
    feed.tick("13:31:40", total=1000, price=99_000)

    row = feed.row("13:31")

    assert _pick(row, *BOARD_COLUMNS) == (None,) * 3
    assert _pick(row, "price", "volume_total", "volume") == (99000, 1000, 200)
    assert feed.index_rows == {}


def test_with_neither_stream_alive_there_is_no_row():  # AC-14
    feed = Feed()
    feed.until("13:31:30")
    feed.lose("board")
    feed.lose("history")

    assert feed.end("13:31") == {} and feed.index_rows == {}


def test_a_silence_of_over_30_seconds_is_a_gap_without_any_loss_being_told():  # AC-14
    feed = Feed()
    feed.tick("13:31:05", total=1000)
    feed.until("13:31:10")
    feed.clock = _when("13:31:41")  # the machine slept
    for stream in BOTH:
        feed.state.alive(stream, feed.clock)

    row = feed.row("13:31")

    assert _pick(row, "volume", "buy_volume", "sell_volume") == (None,) * 3
    assert row["volume_total"] == 1000


def test_a_silence_of_30_seconds_is_no_gap():
    feed = Feed()
    feed.until("13:31:10")
    feed.clock = _when("13:31:40")
    for stream in BOTH:
        feed.state.alive(stream, feed.clock)

    assert feed.row("13:31")["volume"] == 0


def test_a_row_stored_before_the_silence_was_known_is_corrected():
    feed = Feed()
    feed.state.apply(_index(at=_off("13:31:10")))
    feed.until("13:31:55")
    feed.live.clear()  # nothing more comes
    first = feed.row("13:31")
    assert first["volume"] == 0

    for stream in BOTH:  # the client gives the connection up 31 s after its last frame
        feed.state.lost(stream, _when("13:32:26"))
    rows, index_rows = feed.state.take_minutes()

    (row,), (index,) = rows, index_rows
    assert _pick(row, "time", "price", "volume", "volume_total", "imbalance") == ("13:31", None, None, None, None)
    assert _pick(index, "time", "value") == ("13:31", None)


def test_a_loss_told_late_dates_back_to_the_last_sign_of_life():
    feed = Feed()
    feed.until("13:31:40")
    feed.live.discard("history")
    feed.until("13:32:15")
    feed.state.lost("history", feed.clock)

    assert _pick(feed.row("13:31"), "volume", "buy_total") == (None, None)


def test_a_minute_not_covered_from_its_start_has_no_minute_figures():  # AC-14
    feed = Feed(start="13:31:05")
    feed.tick("13:31:10", total=1000)

    row = feed.row("13:31")

    assert _pick(row, "volume", "buy_volume", "sell_volume", "volume_total") == (None, None, None, 1000)
    assert feed.row("13:32")["volume"] == 0


def test_a_listing_followed_during_a_minute_is_complete_from_the_next():
    feed = Feed()
    feed.until("13:31:20")
    feed.state.follow(["VCB"], feed.clock)

    rows = feed.end("13:31", "13:32")

    assert rows[("VCB", "13:31")]["volume"] is None
    assert rows[("VCB", "13:32")]["volume"] == 0


def test_a_minute_ended_before_the_state_was_created_has_no_row():
    feed = Feed(start="14:00:00")
    feed.tick("13:59:30", total=1000)

    assert list(feed.end("13:59", "14:00")) == [("FPT", "14:00")]


def test_the_first_and_last_trading_minutes_of_each_half_have_rows():  # AC-13
    feed = Feed(start="08:59:00")
    minutes = ["08:59", "09:00", "11:29", "11:30", "12:59", "13:00", "14:59", "15:00"]

    rows = feed.end(*minutes)

    assert [minute for _, minute in rows] == ["09:00", "11:29", "13:00", "14:59"]
    assert _pick(rows[("FPT", "09:00")], "volume", "buy_volume", "sell_volume") == (0, 0, 0)


@pytest.mark.parametrize("told", [True, False])
def test_a_reconnect_within_one_minute_leaves_its_volume_unknown(told):  # AC-14, AC-15
    feed = Feed()
    feed.tick("13:31:05", total=1000)
    feed.until("13:31:20")
    if told:
        feed.lose("history")
        feed.until("13:31:25")
    feed.sign_in("history")
    feed.tick("13:31:30", total=5100, volume=100)

    rows = feed.end("13:31", "13:32")

    assert _pick(rows[("FPT", "13:31")], "volume", "buy_volume", "sell_volume") == (None,) * 3
    assert _pick(rows[("FPT", "13:31")], "volume_total", "price") == (5100, 100000)
    assert rows[("FPT", "13:32")]["volume"] == 0


def test_rows_go_into_the_tables(tmp_path):
    feed = Feed()
    feed.state.apply(_index(at=_off("13:31:10")))
    feed.tick("13:31:05", total=1000)
    feed.until("13:32:10")
    feed.state.end_minute("13:31")
    rows, index_rows = feed.state.take_minutes()
    store = market_stream.Store({"market_db_path": str(tmp_path / "market.db")})
    store.write(minutes=rows, index_minutes=index_rows)
    store.close()

    assert market_stream.minutes(store.path, "FPT", DAY)[0]["volume"] == 200
    assert market_stream.index_minutes(store.path, "VNINDEX", DAY)[0]["value"] == 1700.5
