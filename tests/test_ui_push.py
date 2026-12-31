from dataclasses import replace

import pytest

from tests.test_ui_views_fast_criteria import _World
from tradingagents import rank
from tradingagents.ui import views


@pytest.mark.unit
def test_signature_changes_for_fast_revision_and_served_source(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    world = _World(config)
    world.scan()
    first = views.signature(config, "VN30", world.loop, world.clock)
    world.beat()
    second = views.signature(config, "VN30", world.loop, world.clock)
    assert second != first
    assert second[1] > first[1]
    assert second[2][0]


@pytest.mark.unit
def test_signature_ignores_the_mtime_of_a_fast_alert_write(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    world = _World(config)
    world.scan()
    before = views.signature(config, "VN30", world.loop, world.clock)
    journal = rank.journal_dir(config, "VN30") / f"{world.clock.date().isoformat()}.json"
    mtime = journal.stat().st_mtime_ns
    world.loop.journal_mark = (mtime, mtime + 1)
    after = views.signature(config, "VN30", world.loop, world.clock)
    assert after == before


@pytest.mark.unit
def test_unchanged_journal_and_ranking_files_are_not_read_again(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    world = _World(config)
    calls = {"journal": 0, "ranking": 0}
    original_day, original_rank = views.daily.read_day, views.rank.load_rankings

    def read_day(*args, **kwargs):
        calls["journal"] += 1
        return original_day(*args, **kwargs)

    def load_rankings(*args, **kwargs):
        calls["ranking"] += 1
        return original_rank(*args, **kwargs)

    monkeypatch.setattr(views.daily, "read_day", read_day)
    monkeypatch.setattr(views.rank, "load_rankings", load_rankings)
    views.overview(config, "VN30", world.loop, world.clock)
    first = calls.copy()
    views.overview(config, "VN30", world.loop, world.clock)
    assert calls == first


@pytest.mark.unit
def test_today_candle_keeps_fast_high_low_and_closes_at_current_price(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    world = _World(config)
    world.scan()
    world.price = 22_100
    world.beat()
    world.price = 21_500
    world.beat()
    candle = views.chart(config, "VN30", "TCB", world.loop, world.clock)["today"]["candle"]
    assert candle["c"] == 21_500
    assert candle["h"] >= 22_100
    assert candle["l"] <= 21_500


@pytest.mark.unit
def test_today_candle_includes_fast_range_when_minutes_are_the_source(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    world = _World(config)
    world.scan()
    world.price = 22_100
    world.beat()
    state = world.loop.state
    state = replace(state, fast=replace(state.fast, range={"TCB": (21_400, 22_100)}))
    data = views.chart(config, "VN30", "TCB", world.loop, world.clock, state=state)
    assert data["today"]["source"] in {"scan", "bars"}
    assert data["today"]["candle"]["h"] >= 22_100
    assert data["today"]["candle"]["l"] <= 21_400
