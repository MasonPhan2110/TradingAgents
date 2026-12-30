from datetime import datetime, timedelta
from io import StringIO

import pytest

from tradingagents import market_stream, rank


pytestmark = pytest.mark.unit


def test_scan_state_reads_latest_and_minutes_in_one_read_shape(tmp_path):
    db = tmp_path / "market.db"
    store = market_stream.Store({"market_db_path": str(db)})
    now = datetime(2026, 12, 29, 13, 31, tzinfo=rank.HANOI)
    store.write(latest=[
        {"symbol": "FPT", "day": "2026-12-29", "price": None, "reference": 100_000,
         "ceiling": 107_000, "floor": 93_000, "record_at": now.isoformat(), "board_at": now.isoformat()},
        {"symbol": "VCB", "day": "2026-12-29", "price": 90_000, "reference": 100_000,
         "ceiling": 107_000, "floor": 93_000,
         "record_at": (now - timedelta(seconds=61)).isoformat(),
         "board_at": (now - timedelta(seconds=61)).isoformat()},
    ], minutes=[{"symbol": "FPT", "day": "2026-12-29", "time": "13:30", "buy_volume": 10,
                  "sell_volume": 20}])

    latest, minutes = market_stream.scan_state(db, "2026-12-29", now=now, symbols=("FPT", "VCB"), since="13:00")

    assert latest["FPT"]["age"] == 0
    assert latest["VCB"]["age"] == 61
    assert minutes["FPT"][0]["time"] == "13:30"


def test_terminal_uses_one_dash_when_websocket_has_no_day_range(monkeypatch):
    from cli import main

    from rich.console import Console

    output = StringIO()
    monkeypatch.setattr(main, "console", Console(file=output, force_terminal=False, color_system=None))
    result = type("ScanResult", (), {
        "day": "2026-12-29", "at": "13:31", "indices": {}, "width": {},
        "rows": [{"symbol": "FPT", "role": "giữ", "price": 100_000, "change": 0,
                  "low": None, "high": None, "stop": None, "take_profit": None, "zone": [], "profit": None}],
        "alerts": [], "replan": [], "executions_added": None, "news": [], "review": None,
    })()

    main._print_scan(result)

    text = output.getvalue()
    assert " - " in text
    assert "--" not in text

