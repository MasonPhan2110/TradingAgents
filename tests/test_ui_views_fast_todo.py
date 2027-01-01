from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

from tests.test_ui_views import DAY, IN_SESSION, _pick, _planned, _record, _records
from tradingagents.ui import fastbeat, views
from tradingagents.ui.scanloop import LoopState


def _scenario(config):
    _records(config)
    _planned(config, _pick("HDB", stop="20.700", weight=100))
    _record(config, DAY, "scans", ranked_on="2026-11-04", targets={"HDB": 100.0}, met=[],
            points=[{"at": "09:58", "prices": {"HDB": 20_500.0}}])


def _tile(config, state=None):
    loop = None if state is None else SimpleNamespace(
        state=state, every=views.EVERY, in_session=lambda now, st=None: True,
        stale=lambda now, st=None: False)
    return next(t for t in views.overview(config, "VN30", loop, IN_SESSION)["tiles"] if t["symbol"] == "HDB")


def test_buy_under_stop_uses_todays_scan_point_when_account_is_yesterday_fallback(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    _scenario(config)

    tile = _tile(config)

    assert tile["price"] == 20_500.0
    assert tile["todo"] == "wait"
    assert tile["waiting_for"] == {"kind": "stop"}
    assert tile["waiting_for"] == {"kind": "stop"}


def test_buy_under_stop_uses_slow_scan_price_when_fast_listing_is_on_fallback(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    _scenario(config)
    stale = IN_SESSION - timedelta(seconds=61)
    reading = fastbeat.Reading(22_500.0, 22_000.0, 23_000.0, 20_000.0, stale, "websocket")
    fast = replace(fastbeat.FastState.empty(DAY),
                   readings={"HDB": reading}, basis=type("Basis", (), {"symbols": ["HDB"], "held": {}, "watch": None})())
    state = LoopState(last_try=IN_SESSION, last_ok=IN_SESSION, fast=fast)

    tile = _tile(config, state)

    assert tile["served"] is False
    assert tile["todo"] == "wait"
    assert tile["waiting_for"] == {"kind": "stop"}


def test_fallback_uses_scan_point_when_account_row_price_is_missing(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    _scenario(config)
    _record(config, "2026-11-06", "evening", account={"cash": 403_969.0, "positions": {
        "HDB": {"shares": 5.0, "price": None, "cost": 21_806.0}}})

    tile = _tile(config)

    assert tile["price"] == 20_500.0
    assert tile["plan_stop"] == 20_700.0
