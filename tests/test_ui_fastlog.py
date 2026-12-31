from datetime import datetime

import pytest

from tradingagents import daily, rank
from tradingagents.ui import fastbeat, fastlog, held_alerts
from tradingagents.ui.scanloop import LoopState, ScanLoop

NOW = datetime(2026, 11, 9, 10, 0, tzinfo=rank.HANOI)


def _state(*, unwritten=None, recorded=()):
    alert = held_alerts.Held("watch", "TCB", "stop", "giá 19,000 dưới mức cắt lỗ 20,000.", NOW)
    return fastbeat.FastState.empty(NOW.date().isoformat(), recorded=recorded).__class__(
        NOW.date().isoformat(), 1, None, {}, {}, {("TCB", "stop"): alert}, {}, {}, None,
        frozenset(recorded), unwritten or {("TCB", "stop", "watch"): NOW},
    )


def test_record_adds_one_fast_alert_without_touching_scan_fields(tmp_path):
    config = {"results_dir": str(tmp_path), "warehouse_path": str(tmp_path / "warehouse.db")}
    daily.write_top(config, "VN30", NOW.date().isoformat(), "scans", {
        "runs": 4, "points": [{"at": "10:00", "prices": {"TCB": 19_500}}],
        "last_at": "10:00", "active": ["old"], "alerts": [],
    })

    updated = fastlog.record(config, "VN30", _state(), NOW)

    record = daily.read_day(config, "VN30", NOW.date().isoformat())["scans"]
    assert record["runs"] == 4
    assert record["points"] == [{"at": "10:00", "prices": {"TCB": 19_500}}]
    assert record["last_at"] == "10:00" and record["active"] == ["old"]
    assert record["alerts"] == [{"at": "10:00", "level": "watch", "symbol": "TCB",
                                  "kind": "stop", "message": "giá 19,000 dưới mức cắt lỗ 20,000."}]
    assert updated.unwritten == {}
    assert updated.recorded == frozenset({("TCB", "stop", "watch")})


def test_record_deduplicates_existing_alert_and_retries_after_failure(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path), "warehouse_path": str(tmp_path / "warehouse.db")}
    day = NOW.date().isoformat()
    calls = []
    real = daily.update_top

    def fail_once(*args, **kwargs):
        if not calls:
            calls.append(True)
            raise OSError("journal locked")
        return real(*args, **kwargs)

    monkeypatch.setattr(fastlog.daily, "update_top", fail_once)
    state = _state()
    with pytest.raises(OSError, match="journal locked"):
        fastlog.record(config, "VN30", state, NOW)
    updated = fastlog.record(config, "VN30", state, NOW)
    assert updated.unwritten == {}
    assert daily.read_day(config, "VN30", day)["scans"]["alerts"]
    again = fastlog.record(config, "VN30", updated, NOW)
    assert again.recorded == updated.recorded
    assert len(daily.read_day(config, "VN30", day)["scans"]["alerts"]) == 1


def test_record_keeps_alert_first_seen_when_other_writer_already_recorded_it(tmp_path):
    config = {"results_dir": str(tmp_path), "warehouse_path": str(tmp_path / "warehouse.db")}
    day = NOW.date().isoformat()
    daily.write_top(config, "VN30", day, "scans", {"runs": 1, "alerts": [{
        "at": "09:58", "level": "watch", "symbol": "TCB", "kind": "stop", "message": "slow",
    }]})
    updated = fastlog.record(config, "VN30", _state(), NOW)
    assert updated.unwritten == {}
    assert daily.read_day(config, "VN30", day)["scans"]["alerts"][0]["at"] == "09:58"


def test_scanloop_publishes_fast_state_before_recording_and_marks_journal(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path), "warehouse_path": str(tmp_path / "warehouse.db")}
    loop = ScanLoop(config, now=lambda: NOW, read_book=lambda: {}, matches=lambda: [])
    state = _state()
    loop.state = LoopState(fast=state)
    seen = []

    def record(_config, _basket, received, _now):
        seen.append(loop.state.fast is received)
        return fastlog.replace(received, unwritten={})

    monkeypatch.setattr(fastlog, "record", record)
    monkeypatch.setattr(loop, "_journal_mtime", lambda: 11)
    loop._record_fast_alerts(state, NOW)

    assert seen == [True]
    assert loop.state.fast.unwritten == {}
    assert loop.journal_mark[1] is not None
