from datetime import datetime
import sqlite3
import time

import pytest

from tradingagents import collect
from tradingagents.dataflows import order_flow


DAY = "2026-11-06"


def _fake_rest(monkeypatch):
    def populate(data, code, client, config, now, today, bare_symbol=False):
        data.sessions = [today]
        data.windows = [
            {"symbol": code, "day": today, "investor_group": "all", "time": today + " 10:00",
             "buy_volume": 100, "sell_volume": 50, "source": "bsa-ext"}
        ]
        data.items.append(collect.Item(code, today, "flow_15m", "ok", "checked", [
            (code, today, "all", today + " 10:00", 100, 50, None, None, None, None, None)
        ], 1))

    monkeypatch.setattr(order_flow, "_populate_rest", populate)


def test_closed_live_analysis_saves_data_for_next_day_past_run(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "market.db"), "results_dir": str(tmp_path)}
    _fake_rest(monkeypatch)

    live = order_flow.build("FPT.VN", DAY, config=config,
        now=datetime.fromisoformat(DAY + "T16:00:00+07:00"), get=lambda *args: {})
    assert live["active"]["day"]["buy_volume"] == 100

    past = order_flow.build("FPT.VN", DAY, config=config,
        now=datetime.fromisoformat("2026-11-09T10:00:00+07:00"),
        get=lambda *args: pytest.fail("past runs must not fetch"))
    assert past["active"]["day"] == live["active"]["day"]
    assert past["intraday"]["windows"] == live["intraday"]["windows"]
    with sqlite3.connect(config["market_db_path"]) as conn:
        assert conn.execute("SELECT detail FROM collect_runs WHERE symbol='FPT' AND day=? AND kind='flow_15m'",
                            (DAY,)).fetchone()[0].startswith("analysis")


def test_in_session_analysis_does_not_create_or_write_database(monkeypatch, tmp_path):
    config = {"market_db_path": str(tmp_path / "not-created.db"), "results_dir": str(tmp_path)}
    _fake_rest(monkeypatch)
    monkeypatch.setattr(collect, "keep", lambda *args, **kwargs: pytest.fail("in-session save"))

    order_flow.build("FPT.VN", DAY, config=config,
        now=datetime.fromisoformat(DAY + "T10:00:00+07:00"), get=lambda *args: {})
    assert not (tmp_path / "not-created.db").exists()


@pytest.mark.parametrize("lock_mode", ["IMMEDIATE", "EXCLUSIVE"])
def test_locked_database_keeps_rest_result_and_waits_no_more_than_five_seconds(
        monkeypatch, tmp_path, caplog, lock_mode):
    path = tmp_path / "market.db"
    config = {"market_db_path": str(path), "results_dir": str(tmp_path)}
    collect.connect(config).close()
    locker = sqlite3.connect(path, timeout=0)
    locker.execute(f"BEGIN {lock_mode}")
    _fake_rest(monkeypatch)

    try:
        started = time.monotonic()
        flow = order_flow.build("FPT.VN", DAY, config=config,
            now=datetime.fromisoformat(DAY + "T16:00:00+07:00"), get=lambda *args: {})
        elapsed = time.monotonic() - started
    finally:
        locker.rollback()
        locker.close()

    assert flow["active"]["day"]["buy_volume"] == 100
    assert elapsed < 5
    assert "Could not " in caplog.text
