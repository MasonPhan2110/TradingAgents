"""The tables of the day's data in market.db, how a result is stored, and reading it back by date."""

import hashlib
import sqlite3

import pytest

from tradingagents import collect

# market.db as it was made before these tables.
OLD_SCHEMA = """
CREATE TABLE bars_1m (
    symbol TEXT, ts TEXT, day TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL,
    PRIMARY KEY (symbol, ts));
CREATE INDEX bars_1m_day ON bars_1m (day, symbol);
CREATE TABLE ticks (
    symbol TEXT, day TEXT, seq INTEGER, time TEXT, price REAL, volume REAL, side TEXT,
    buy_total REAL, sell_total REAL,
    PRIMARY KEY (symbol, day, seq));
CREATE TABLE collect_runs (
    symbol TEXT, day TEXT, kind TEXT, status TEXT, rows INTEGER, requests INTEGER, detail TEXT, at TEXT,
    PRIMARY KEY (symbol, day, kind));
"""
OLD_TABLES = ("bars_1m", "ticks", "collect_runs")
NEW_COLUMNS = {
    "flow_15m": ("symbol day investor_group time buy_volume sell_volume buy_total sell_total buy_ratio "
                 "sell_ratio buy_sell_ratio", "symbol day investor_group time"),
    "flow_ratio_1d": ("symbol day investor_group buy_ratio sell_ratio buy_sell_ratio source",
                      "symbol day investor_group"),
    "day_summary": ("symbol day reference open high low close average volume value foreign_buy foreign_sell "
                    "foreign_room bid1_price bid1_volume bid2_price bid2_volume bid3_price bid3_volume "
                    "ask1_price ask1_volume ask2_price ask2_volume ask3_price ask3_volume", "symbol day"),
    "put_through": ("floor day seq symbol price volume value time accumulated_value", "floor day seq"),
}
READERS = (collect.flow_windows, collect.flow_days, collect.day_summaries, collect.put_through_deals)
DAYS = ("2026-11-03", "2026-11-04", "2026-11-05")


@pytest.fixture
def config(tmp_path):
    return {"results_dir": str(tmp_path)}


@pytest.fixture
def conn(config):
    made = collect.connect(config)
    yield made
    made.close()


def _insert(conn, table, **values):
    with conn:
        conn.execute(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                     list(values.values()))


def _window(conn, day, time="09:15:00", buy=300.0, sell=100.0, group="all", symbol="HDB"):
    _insert(conn, "flow_15m", symbol=symbol, day=day, investor_group=group, time=time,
            buy_volume=buy, sell_volume=sell)


def _ratio(conn, day, group="all", symbol="HDB", buy=0.6, sell=0.4):
    _insert(conn, "flow_ratio_1d", symbol=symbol, day=day, investor_group=group, buy_ratio=buy,
            sell_ratio=sell, buy_sell_ratio=1.5, source="bsa-month")


def _run_record(conn, symbol, day, kind, status):
    _insert(conn, "collect_runs", symbol=symbol, day=day, kind=kind, status=status)


def _deal(conn, day, seq=0, floor="HOSE", symbol="HDB"):
    _insert(conn, "put_through", floor=floor, day=day, seq=seq, symbol=symbol, price=21_800.0, volume=10.0)


def _everything(conn):
    for day in DAYS:
        _window(conn, day)
        _insert(conn, "day_summary", symbol="HDB", day=day, close=21_800.0, foreign_room=0.0)
        _deal(conn, day)


def _dump(path, tables):
    conn = sqlite3.connect(path)
    try:
        schema = conn.execute("SELECT name, sql FROM sqlite_master WHERE tbl_name IN ({}) AND sql IS NOT NULL "
                              "ORDER BY name".format(",".join("?" * len(tables))), tables).fetchall()
        return schema, [conn.execute(f"SELECT * FROM {t}").fetchall() for t in tables]
    finally:
        conn.close()


def _old_db(config):
    path = collect.db_path(config)
    conn = sqlite3.connect(path)
    conn.executescript(OLD_SCHEMA)
    with conn:
        conn.execute("INSERT INTO bars_1m VALUES ('HDB', '2026-11-04 09:15', '2026-11-04', 1, 2, 1, 2, 100)")
        conn.execute("INSERT INTO ticks VALUES ('HDB', '2026-11-04', 0, '09:15:00', 2, 100, 'BU', 100, 0)")
        conn.execute("INSERT INTO collect_runs VALUES ('HDB', '2026-11-04', 'ticks', 'ok', 1, 1, '', 'then')")
    conn.close()
    return path


# --- the tables -------------------------------------------------------------------

@pytest.mark.unit
def test_an_old_database_gets_the_new_tables_and_keeps_the_old_ones(config):
    path = _old_db(config)
    before = _dump(path, OLD_TABLES)
    collect.connect(config).close()
    collect.connect(config).close()
    assert _dump(path, OLD_TABLES) == before
    conn = sqlite3.connect(path)
    for table, (columns, key) in NEW_COLUMNS.items():
        info = conn.execute(f"PRAGMA table_info({table})").fetchall()
        assert [c[1] for c in info] == columns.split(), table
        assert [c[1] for c in sorted(info, key=lambda c: c[5]) if c[5]] == key.split(), table
    conn.close()


# --- storing a result -------------------------------------------------------------

RANKS = {"ok": 4, "partial": 3, "empty": 2, "undated": 1, "mismatch": 1}


def _writes(volume):
    def write(conn):
        conn.execute("DELETE FROM flow_15m WHERE symbol = 'HDB' AND day = '2026-11-04'")
        conn.execute("INSERT INTO flow_15m (symbol, day, investor_group, time, buy_volume) "
                     "VALUES ('HDB', '2026-11-04', 'all', '09:15:00', ?)", (volume,))
    return write


def _stored(conn):
    return (conn.execute("SELECT buy_volume FROM flow_15m").fetchall(),
            conn.execute("SELECT symbol, day, kind, status, rows, requests, detail FROM collect_runs").fetchall())


def _put(conn, status, volume, requests=4, detail=""):
    return collect._store(conn, "HDB", "2026-11-04", "flow_15m", status, requests, detail, _writes(volume), 1)


@pytest.mark.unit
@pytest.mark.parametrize("new", RANKS)
@pytest.mark.parametrize("old", RANKS)
def test_a_result_replaces_one_no_better_than_it(conn, old, new):
    assert _put(conn, old, 1.0, detail="first") is True
    replaced = RANKS[new] >= RANKS[old]
    assert _put(conn, new, 2.0, requests=5, detail="second") is replaced
    expected = (new, 1, 5, "second") if replaced else (old, 1, 4, "first")
    assert _stored(conn) == ([(2.0 if replaced else 1.0,)], [("HDB", "2026-11-04", "flow_15m", *expected)])
    assert not conn.in_transaction


@pytest.mark.unit
def test_a_result_without_rows_writes_only_the_record(conn):
    assert collect._store(conn, "HOSE", "2026-11-04", "put_through", "empty", 1) is True
    assert _stored(conn) == ([], [("HOSE", "2026-11-04", "put_through", "empty", 0, 1, "")])
    assert conn.execute("SELECT at FROM collect_runs").fetchone()[0]


@pytest.mark.unit
def test_a_write_failing_midway_leaves_what_was_stored(conn):
    _put(conn, "ok", 1.0)
    before = _stored(conn)

    def broken(c):
        _writes(2.0)(c)
        raise RuntimeError("midway")

    with pytest.raises(RuntimeError):
        collect._store(conn, "HDB", "2026-11-04", "flow_15m", "ok", 9, "", broken, 1)
    assert _stored(conn) == before and not conn.in_transaction


@pytest.mark.unit
def test_a_record_failing_takes_the_rows_with_it(conn):
    with conn:
        conn.execute("CREATE TRIGGER no_record BEFORE INSERT ON collect_runs BEGIN SELECT RAISE(ABORT, 'no'); END")
    with pytest.raises(sqlite3.IntegrityError):
        _put(conn, "ok", 1.0)
    assert _stored(conn) == ([], [])


@pytest.mark.unit
def test_a_result_starts_with_nothing_for_the_new_data():
    a, b = collect.Result(), collect.Result()
    assert (a.new_statuses, a.new_rows, a.new_requests) == ({}, {}, 0)
    assert a.new_statuses is not b.new_statuses and a.new_rows is not b.new_rows
    assert collect.NEW_KINDS == ("flow_15m", "day_summary", "put_through", "flow_ratio_1d")


# --- reading ----------------------------------------------------------------------

@pytest.mark.unit
def test_a_day_of_windows_is_summed_and_its_ratios_computed(config, conn):
    _window(conn, "2026-11-04", "09:15:00", 300.0, 100.0)
    _window(conn, "2026-11-04", "09:30:00", 0.0, 100.0)
    _ratio(conn, "2026-11-04")          # also has the month's ratio: the windows win
    _ratio(conn, "2026-11-03")
    _ratio(conn, "2026-11-04", "shark")
    assert collect.flow_days(collect.db_path(config), "hdb", "2026-11-04") == [
        {"day": "2026-11-03", "investor_group": "all", "buy_volume": None, "sell_volume": None,
         "buy_ratio": 0.6, "sell_ratio": 0.4, "source": "bsa-month"},
        {"day": "2026-11-04", "investor_group": "all", "buy_volume": 300.0, "sell_volume": 200.0,
         "buy_ratio": 0.6, "sell_ratio": 0.4, "source": "bsa-ext"},
        {"day": "2026-11-04", "investor_group": "shark", "buy_volume": None, "sell_volume": None,
         "buy_ratio": 0.6, "sell_ratio": 0.4, "source": "bsa-month"},
    ]


@pytest.mark.unit
@pytest.mark.parametrize("windows, volumes", [
    ([(0.0, 0.0)], (0.0, 0.0)),
    ([(None, None)], (None, None)),
    ([(300.0, 100.0), (None, 100.0)], (None, 200.0)),   # one unknown window: the day's sum is unknown
])
def test_without_volume_there_are_no_ratios(config, conn, windows, volumes):
    for i, (buy, sell) in enumerate(windows):
        _window(conn, "2026-11-04", f"09:{15 + 15 * i}:00", buy, sell)
    (day,) = collect.flow_days(collect.db_path(config), "HDB", "2026-11-04")
    assert (day["buy_volume"], day["sell_volume"]) == volumes
    assert day["buy_ratio"] is None and day["sell_ratio"] is None


@pytest.mark.unit
@pytest.mark.parametrize("read", READERS)
def test_nothing_after_until_and_days_keeps_the_latest(config, conn, read):
    _everything(conn)
    path = collect.db_path(config)
    assert [r["day"] for r in read(path, "HDB", "2026-11-04")] == ["2026-11-03", "2026-11-04"]
    assert [r["day"] for r in read(str(path), "hdb", "2026-11-04", days=1)] == ["2026-11-04"]
    assert read(path, "HDB", "2026-11-04", days=0) == []
    assert read(path, "HDB", "2026-11-04", days=-1) == []
    assert read(path, "FPT", "2026-11-05") == []


@pytest.mark.unit
def test_rows_come_back_whole_and_oldest_first(config, conn):
    _window(conn, "2026-11-04", "09:30:00")
    _window(conn, "2026-11-04", "09:15:00", group="shark")
    _window(conn, "2026-11-03", "14:45:00")
    _insert(conn, "day_summary", symbol="HDB", day="2026-11-04", foreign_room=0.0)
    _deal(conn, "2026-11-04", 1)
    _deal(conn, "2026-11-04", 0, "UPCOM")
    _deal(conn, "2026-11-04", 0)
    _deal(conn, "2026-11-04", 2, symbol="FPT")
    path = collect.db_path(config)
    windows = collect.flow_windows(path, "HDB", "2026-11-04")
    assert [(r["day"], r["time"]) for r in windows] == [
        ("2026-11-03", "14:45:00"), ("2026-11-04", "09:15:00"), ("2026-11-04", "09:30:00")]
    assert list(windows[0]) == NEW_COLUMNS["flow_15m"][0].split()
    (summary,) = collect.day_summaries(path, "HDB", "2026-11-04")
    assert list(summary) == NEW_COLUMNS["day_summary"][0].split()
    assert summary["foreign_room"] == 0.0 and summary["foreign_buy"] is None
    deals = collect.put_through_deals(path, "HDB", "2026-11-04")
    assert [(r["floor"], r["seq"]) for r in deals] == [("HOSE", 0), ("HOSE", 1), ("UPCOM", 0)]
    assert list(deals[0]) == NEW_COLUMNS["put_through"][0].split()


@pytest.mark.unit
@pytest.mark.parametrize("until", ["04/11/2026", "20261104", "2026-11-4", "2026-11-04T15:00", "", None])
def test_until_must_be_an_iso_day(tmp_path, until):
    for read in READERS:
        with pytest.raises(ValueError):
            read(tmp_path / "none.db", "HDB", until)
    if until is not None:
        with pytest.raises(ValueError):
            collect.flow_coverage(tmp_path / "none.db", until)


def _all_reads(path):
    return [read(path, "HDB", "2026-11-05") for read in READERS] + [collect.flow_coverage(path)]


@pytest.mark.unit
def test_a_missing_file_is_empty_and_not_made(tmp_path):
    assert _all_reads(tmp_path / "none" / "market.db") == [[]] * 5
    assert list(tmp_path.iterdir()) == []


@pytest.mark.unit
def test_an_old_database_is_empty_and_not_changed(config, tmp_path):
    path = _old_db(config)
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    assert _all_reads(path) == [[]] * 5
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.unit
def test_reading_leaves_the_file_as_it_was(tmp_path):
    config = {"results_dir": str(tmp_path / "a ?#%b")}  # characters a URI would misread
    conn = collect.connect(config)
    _everything(conn)
    conn.close()
    path = collect.db_path(config)
    before = path.read_bytes()
    assert all(_all_reads(path))
    assert path.read_bytes() == before
    assert list(path.parent.iterdir()) == [path] and list(tmp_path.iterdir()) == [path.parent]


@pytest.mark.unit
def test_the_file_is_opened_read_only(config, conn):
    path = collect.db_path(config)
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        collect._read(path, "DELETE FROM flow_15m", {})


@pytest.mark.unit
@pytest.mark.parametrize("read", [*READERS, collect.flow_coverage])
def test_each_reading_function_says_when_the_last_day_is_known(read):
    doc = " ".join(read.__doc__.split())
    assert "``until``'s own data is known only after its close" in doc
    assert "passes the day before" in doc


@pytest.mark.unit
def test_only_a_missing_table_is_forgiven(tmp_path):
    path = tmp_path / "market.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE flow_15m (other TEXT)")
    conn.close()
    with pytest.raises(sqlite3.OperationalError):
        collect.flow_windows(path, "HDB", "2026-11-04")
    path.write_bytes(b"not a database" * 100)
    with pytest.raises(sqlite3.DatabaseError):
        collect.flow_windows(path, "HDB", "2026-11-04")


# --- coverage ---------------------------------------------------------------------

def _covered(day, flow=0, summary=0, floors=0, deals=0, ratio=0):
    return {"day": day, "flow_symbols": flow, "summary_symbols": summary, "put_through_floors": floors,
            "put_through_deals": deals, "ratio_symbols": ratio}


@pytest.mark.unit
def test_coverage_tells_no_deals_from_not_collected(config, conn):
    _ratio(conn, "2026-11-02")                                      # only the month's ratios
    _ratio(conn, "2026-11-02", "shark")
    _ratio(conn, "2026-11-02", symbol="FPT")
    _window(conn, "2026-11-03", "09:15:00")
    _window(conn, "2026-11-03", "09:30:00")
    _insert(conn, "day_summary", symbol="HDB", day="2026-11-03")
    for floor in ("HOSE", "HNX", "UPCOM"):
        _run_record(conn, floor, "2026-11-04", "put_through", "empty")
    _run_record(conn, "HOSE", "2026-11-05", "put_through", "ok")
    _run_record(conn, "HNX", "2026-11-05", "put_through", "mismatch")
    _run_record(conn, "UPCOM", "2026-11-05", "put_through", "undated")
    _deal(conn, "2026-11-05", 0)
    _deal(conn, "2026-11-05", 1, symbol="FPT")
    _run_record(conn, "HDB", "2026-11-06", "ticks", "ok")           # not the new data
    path = collect.db_path(config)
    expected = [
        _covered("2026-11-05", floors=1, deals=2),
        _covered("2026-11-04", floors=3),
        _covered("2026-11-03", flow=1, summary=1),
        _covered("2026-11-02", ratio=2),
    ]
    assert collect.flow_coverage(path) == expected
    assert collect.flow_coverage(path, "2026-11-04") == expected[1:]
    assert collect.flow_coverage(str(path), days=1) == expected[:1]
    assert collect.flow_coverage(path, days=0) == []
    assert collect.flow_coverage(path, days=None) == expected
