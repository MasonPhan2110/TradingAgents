"""The stream's tables in market.db: written in short transactions, read with the age of the data,
and harmless to what ``collect`` keeps in the same file."""

import sqlite3
import tarfile
import threading
import time
from datetime import UTC, datetime, timedelta

import pytest

from tests.test_collect import DAY, Tcbs, _rows, _run, _ticks, config  # noqa: F401
from tradingagents import collect, market_stream, rank, upkeep

pytestmark = pytest.mark.unit

TODAY = "2026-11-04"
NOW = datetime(2026, 11, 4, 13, 32, tzinfo=rank.HANOI)
TABLES = ("stream_latest", "stream_index_latest", "stream_1m", "stream_index_1m")
OLD_TABLES = ("bars_1m", "ticks", "collect_runs", "flow_15m", "flow_ratio_1d", "day_summary", "put_through")


def _at(seconds_ago):
    return (NOW - timedelta(seconds=seconds_ago)).isoformat()


def _latest(symbol="FPT", board=1, history=1, record=1, **kw):
    ago = lambda s: None if s is None else _at(s)  # noqa: E731
    return {"symbol": symbol, "day": TODAY, "price": 100_000, "buy_total": 700, "sell_total": 300,
            "record_at": ago(record), "board_at": ago(board), "history_at": ago(history), **kw}


def _index(code="VNINDEX", board=1, record=1, **kw):
    return {"code": code, "day": TODAY, "value": 1_700.5, "record_at": _at(record), "board_at": _at(board), **kw}


def _minute(time_="13:31", symbol="FPT", day=TODAY, **kw):
    return {"symbol": symbol, "day": day, "time": time_, "price": 100_000, "volume": 500, **kw}


def _index_minute(time_="13:31", code="VNINDEX", day=TODAY, **kw):
    return {"code": code, "day": day, "time": time_, "value": 1_700.5, **kw}


@pytest.fixture
def store(config):  # noqa: F811
    store = market_stream.Store(config, timeout=0.05)
    yield store
    store.close()


@pytest.fixture
def db(config):  # noqa: F811
    return collect.db_path(config)


def _columns(db, table):
    conn = sqlite3.connect(db)
    try:
        info = conn.execute(f"PRAGMA table_info({table})").fetchall()
    finally:
        conn.close()
    return [r[1] for r in info], [r[1] for r in sorted(info, key=lambda r: r[5]) if r[5]]


def test_the_tables_have_the_contract_s_keys_and_columns(store, db):
    store.write()
    book = [f"{side}{i}_{what}" for side in ("bid", "ask") for i in (1, 2, 3) for what in ("price", "volume")]
    index = ["value", "change", "volume_total", "value_total", "advances", "declines", "unchanged", "ceilings", "floors"]
    expected = {
        "stream_latest": (["symbol"], ["day", "price", "change", "volume_total", "value_total", "ceiling", "floor", "reference"]
                          + book + ["foreign_buy", "foreign_sell", "foreign_room", "buy_total", "sell_total", "record_at", "board_at", "history_at"]),
        "stream_index_latest": (["code"], ["day", "change_percent", *index, "record_at", "board_at"]),
        "stream_1m": (["symbol", "day", "time"], ["price", "volume", "volume_total", "buy_volume", "sell_volume", "buy_total", "sell_total", "imbalance", "foreign_buy", "foreign_sell"]),
        "stream_index_1m": (["code", "day", "time"], index),
    }
    for table, (key, others) in expected.items():
        names, got_key = _columns(db, table)
        assert got_key == key, table
        assert sorted(names) == sorted(key + others), table


def test_writing_again_replaces_the_row_by_its_key(store, db):
    store.write(latest=[_latest(bid1_price=99_900)], indices=[_index()], minutes=[_minute()],
                index_minutes=[_index_minute()])
    store.write(latest=[_latest(price=101_000)], indices=[_index(value=1_701.0)], minutes=[_minute(volume=800)],
                index_minutes=[_index_minute(value=1_702.0)])
    [row] = market_stream.latest(db, now=NOW).values()
    assert row["price"] == 101_000 and row["bid1_price"] is None            # the whole row, not a merge
    assert market_stream.latest_indices(db, now=NOW)["VNINDEX"]["value"] == 1_701.0
    assert [r["volume"] for r in market_stream.minutes(db, "FPT", TODAY)] == [800]
    assert [r["value"] for r in market_stream.index_minutes(db, "VNINDEX", TODAY)] == [1_702.0]


def test_an_unknown_number_is_null_not_zero(store, db):
    store.write(minutes=[_minute(volume=None)])
    [row] = market_stream.minutes(db, "FPT", TODAY)
    assert row["volume"] is None and row["buy_volume"] is None


def test_a_write_that_fails_stores_nothing_of_it_and_raises(store, db):
    store.write()
    with pytest.raises(sqlite3.Error):
        store.write(latest=[_latest()], minutes=[_minute(price=object())])
    assert market_stream.latest(db, now=NOW) == {}
    store.write(latest=[_latest()])
    assert list(market_stream.latest(db, now=NOW)) == ["FPT"]


def test_no_transaction_stays_open_between_writes(store, db):
    store.write(latest=[_latest()])
    other = sqlite3.connect(db, timeout=0)
    try:
        other.execute("BEGIN EXCLUSIVE")
        other.rollback()
    finally:
        other.close()


@pytest.mark.parametrize("made_before", [False, True])
def test_a_locked_database_fails_the_write_and_the_next_one_succeeds(store, db, config, made_before):  # noqa: F811
    collect.connect(config).close()
    if made_before:
        store.write()
    lock = sqlite3.connect(db)
    lock.execute("BEGIN EXCLUSIVE")
    try:
        with pytest.raises(sqlite3.Error):
            store.write(minutes=[_minute()])
    finally:
        lock.rollback()
        lock.close()
    store.write(minutes=[_minute()])
    assert len(market_stream.minutes(db, "FPT", TODAY)) == 1


def test_a_folder_that_cannot_be_made_is_a_database_error(tmp_path):
    (tmp_path / "file").write_text("")
    store = market_stream.Store({"market_db_path": str(tmp_path / "file" / "market.db")})
    with pytest.raises(sqlite3.Error):
        store.write()


def test_the_journal_mode_is_left_as_it_is(store, db):
    store.write()
    assert _rows({"results_dir": str(db.parent)}, "PRAGMA journal_mode") == [("delete",)]


# --- reading --------------------------------------------------------------------------------------

def test_age_is_since_the_stream_was_alive_not_since_the_last_record(store, db):
    store.write(latest=[_latest(board=2, record=600)], indices=[_index(board=3, record=600)])
    row = market_stream.latest(str(db), now=NOW)["FPT"]
    assert row["age"] == 2 and row["record_age"] == 600
    index = market_stream.latest_indices(db, now=NOW)["VNINDEX"]
    assert index["age"] == 3 and index["record_age"] == 600


def test_a_row_whose_board_is_too_old_or_never_came_is_left_out(store, db):
    store.write(latest=[_latest("FPT", board=60), _latest("HDB", board=61), _latest("VCB", board=None)],
                indices=[_index("VNINDEX", board=60), _index("VN30", board=61)])
    assert list(market_stream.latest(db, now=NOW)) == ["FPT"]
    assert list(market_stream.latest_indices(db, now=NOW)) == ["VNINDEX"]
    assert list(market_stream.latest(db, now=NOW, max_age=90)) == ["FPT", "HDB"]
    assert market_stream.latest(db, now=NOW + timedelta(seconds=61), max_age=60) == {}


def test_a_history_stream_too_old_hides_only_its_totals(store, db):
    store.write(latest=[_latest("FPT", history=61), _latest("HDB", history=None), _latest("VCB", history=60)])
    rows = market_stream.latest(db, now=NOW)
    for symbol in ("FPT", "HDB"):
        assert rows[symbol]["buy_total"] is None and rows[symbol]["sell_total"] is None
        assert rows[symbol]["price"] == 100_000
    assert rows["VCB"]["buy_total"] == 700 and rows["VCB"]["sell_total"] == 300


def test_without_a_limit_the_last_state_comes_back_with_its_ages(store, db):
    store.write(latest=[_latest("FPT", board=3_600, history=3_600), _latest("HDB", board=None, record=None)])
    rows = market_stream.latest(db, now=NOW, max_age=None)
    assert rows["FPT"]["age"] == 3_600 and rows["FPT"]["buy_total"] == 700
    assert rows["HDB"]["age"] is None and rows["HDB"]["record_age"] is None


def test_only_the_listings_asked_for_in_any_case(store, db):
    store.write(latest=[_latest("FPT"), _latest("HDB")])
    assert list(market_stream.latest(db, ["fpt", "XXX"], now=NOW)) == ["FPT"]
    assert market_stream.latest(db, [], now=NOW) == {}


def test_the_time_now_is_hanoi_s_and_an_age_is_never_negative(store, db, monkeypatch):
    utc = (NOW - timedelta(seconds=10)).astimezone(UTC).isoformat()
    store.write(latest=[_latest("FPT", board_at=utc, record_at=_at(-5))])
    naive = market_stream.latest(db, now=NOW.replace(tzinfo=None))["FPT"]
    assert naive["age"] == 10 and naive["record_age"] == 0
    monkeypatch.setattr(rank, "hanoi_now", lambda: NOW + timedelta(seconds=20))
    assert market_stream.latest(db)["FPT"]["age"] == 30


def test_minutes_are_those_of_the_listing_and_day_oldest_first(store, db):
    store.write(minutes=[_minute("13:32"), _minute("09:15", volume=0), _minute("13:31", volume=None),
                         _minute(symbol="HDB"), _minute(day="2026-11-03")],
                index_minutes=[_index_minute("13:32"), _index_minute("09:15"), _index_minute(code="VN30"),
                               _index_minute(day="2026-11-03")])
    rows = market_stream.minutes(db, "fpt", TODAY)
    assert [(r["time"], r["volume"]) for r in rows] == [("09:15", 0), ("13:31", None), ("13:32", 500)]
    assert [r["time"] for r in market_stream.index_minutes(db, "vnindex", TODAY)] == ["09:15", "13:32"]


def _everything(db):
    return (market_stream.latest(db, max_age=None), market_stream.latest_indices(db, max_age=None),
            market_stream.minutes(db, "FPT", TODAY), market_stream.index_minutes(db, "VN30", TODAY))


def test_a_missing_file_gives_nothing_and_is_not_made(tmp_path):
    path = tmp_path / "none" / "market.db"
    assert _everything(path) == ({}, {}, [], [])
    assert not path.parent.exists()


def test_a_database_without_the_tables_gives_nothing_and_gains_none(config, db):  # noqa: F811
    collect.connect(config).close()
    assert _everything(db) == ({}, {}, [], [])
    assert not _rows(config, "SELECT name FROM sqlite_master WHERE name LIKE 'stream%'")


def test_an_unknown_listing_gives_nothing(store, db):
    store.write(latest=[_latest()], minutes=[_minute()])
    assert market_stream.latest(db, ["XXX"], now=NOW) == {}
    assert market_stream.minutes(db, "XXX", TODAY) == []
    assert market_stream.index_minutes(db, "XXX", TODAY) == []


@pytest.mark.parametrize("day", ["20261104", "2026-11-31", "today", "", None])
def test_a_day_that_is_not_an_iso_day_is_refused(tmp_path, day):
    for read in (market_stream.minutes, market_stream.index_minutes):
        with pytest.raises(ValueError, match="day must be"):
            read(tmp_path / "market.db", "FPT", day)


def test_a_commit_that_a_reader_blocks_is_rolled_back_and_holds_no_lock(store, db):
    store.write()
    reader, other = sqlite3.connect(db), sqlite3.connect(db, timeout=0)
    try:
        reader.execute("BEGIN")
        reader.execute("SELECT * FROM stream_1m").fetchall()                  # holds a shared lock
        with pytest.raises(sqlite3.Error):
            store.write(minutes=[_minute()])
        other.execute("BEGIN IMMEDIATE")                                      # the failed write kept nothing
        other.rollback()
        reader.rollback()
        assert market_stream.minutes(db, "FPT", TODAY) == []
    finally:
        reader.close()
        other.close()
    store.write(minutes=[_minute()])
    assert len(market_stream.minutes(db, "FPT", TODAY)) == 1


def test_indices_without_a_limit_come_back_with_their_ages(store, db):
    store.write(indices=[_index(board=3_600, record=7_200)])
    row = market_stream.latest_indices(db, now=NOW, max_age=None)["VNINDEX"]
    assert row["age"] == 3_600 and row["record_age"] == 7_200
    assert market_stream.latest_indices(db, now=NOW) == {}


def test_the_docstrings_tell_a_lost_minute_from_a_quiet_one():
    doc = " ".join(market_stream.minutes.__doc__.split())
    assert "quiet minute" in doc and "``volume`` 0" in doc and "absent" in doc
    assert "never filled in" in market_stream.index_minutes.__doc__


def test_another_database_error_is_raised(tmp_path):
    path = tmp_path / "market.db"
    path.write_bytes(b"not a database, " * 100)
    with pytest.raises(sqlite3.DatabaseError):
        market_stream.minutes(path, "FPT", TODAY)


# --- beside collect -------------------------------------------------------------------------------

def _dump(path, tables=OLD_TABLES):
    """The schema and rows of ``tables``, without the times a pass stamps on its records."""
    conn = sqlite3.connect(path)
    try:
        out = {}
        for table in tables:
            schema = conn.execute("SELECT sql FROM sqlite_master WHERE tbl_name = ? ORDER BY name", (table,)).fetchall()
            names = [r[1] for r in conn.execute(f"PRAGMA table_info({table})") if r[1] != "at"]
            out[table] = schema, sorted(conn.execute(f"SELECT {', '.join(names)} FROM {table}").fetchall(), key=repr)
        return out
    finally:
        conn.close()


def _tcbs():
    tcbs = Tcbs({"HDB": DAY}, _ticks(2, 125))
    second = int(datetime(2026, 11, 4, 9, 15, tzinfo=rank.HANOI).timestamp())
    for group in ("sheep", "wolf", "shark", "all"):
        tcbs.flow["HDB", group] = [{"t": "09:15", "s": second, "bu": 60, "sd": 40}]
    return tcbs


def test_a_database_made_before_keeps_its_tables_and_rows(config, db, store):  # noqa: F811
    _run(config, _tcbs())
    before = _dump(db)
    assert before["ticks"][1]
    store.write(latest=[_latest()], indices=[_index()], minutes=[_minute()], index_minutes=[_index_minute()])
    assert _dump(db) == before
    collect.connect(config).close()
    assert _dump(db) == before and len(market_stream.minutes(db, "FPT", TODAY)) == 1


def test_collect_and_backup_work_while_the_stream_writes(config, db, tmp_path):  # noqa: F811
    alone = {"results_dir": str(tmp_path / "alone")}
    _run(alone, _tcbs())
    collect.connect(config).close()

    stop, written, errors = threading.Event(), [], []

    def write():
        store = market_stream.Store(config)
        try:
            while not stop.is_set():
                try:
                    store.write(latest=[_latest()], indices=[_index()], index_minutes=[_index_minute()],
                                minutes=[_minute(f"{9 + len(written) // 60 % 6:02d}:{len(written) % 60:02d}")])
                    written.append(1)
                except sqlite3.OperationalError:
                    pass                                                     # locked: try again
                except Exception as exc:  # noqa: BLE001 — shown by the assert below
                    errors.append(exc)
                    return
                stop.wait(0.005)
        finally:
            store.close()

    def wait_for_writes(more):
        target, deadline = len(written) + more, time.monotonic() + 5
        while len(written) < target and not errors and time.monotonic() < deadline:
            time.sleep(0.005)
        assert len(written) >= target and not errors

    writer = threading.Thread(target=write, daemon=True)
    writer.start()
    try:
        wait_for_writes(3)
        result = _run(config, _tcbs())
        assert result.statuses == {"ok": ["HDB"]} and not result.stopped
        wait_for_writes(3)
        archive = upkeep.backup(config, tmp_path / "backup")
        assert collect.flow_windows(db, "HDB", TODAY)
        assert collect.flow_coverage(db)
        assert collect.daily_bars(db, ["HDB"])
        collect.flow_days(db, "HDB", TODAY)
        collect.day_summaries(db, "HDB", TODAY)
        collect.put_through_deals(db, "HDB", TODAY)
        assert collect.status(config)
        wait_for_writes(3)
    finally:
        stop.set()
        writer.join(10)

    assert _dump(db) == _dump(collect.db_path(alone))
    copy = tmp_path / "copy.db"
    with tarfile.open(archive) as tar:
        copy.write_bytes(tar.extractfile("data/market.db").read())
    conn = sqlite3.connect(copy)
    try:
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        for table in TABLES:
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], table
    finally:
        conn.close()
