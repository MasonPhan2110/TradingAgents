from datetime import datetime

import pytest

from tradingagents.dataflows import order_flow
from tradingagents.dataflows.errors import VendorUnavailableError


@pytest.mark.parametrize(("clock", "bar_days"), [
    ("2026-11-07T10:30:00+07:00", ["2026-11-06"]),
    ("2026-11-09T08:30:00+07:00", ["2026-11-06"]),
    ("2026-11-06T10:30:00+07:00", ["2026-11-05"]),
])
def test_served_bar_days_remain_known_when_board_fails(monkeypatch, tmp_path, clock, bar_days):
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    clock_dt = datetime.fromisoformat(clock)
    today = clock[:10]
    data = order_flow._Data(sessions=["2026-11-02"])
    monkeypatch.setattr(order_flow, "_stored", lambda *args: data)
    monkeypatch.setattr(collect, "bars_page", lambda *args: [
        ("FPT", f"{day} 14:59", day, 1, 1, 1, 1, 100) for day in bar_days
    ])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: (_ for _ in ()).throw(
        VendorUnavailableError("offline")))

    flow = order_flow.build("FPT.VN", today,
                            config={"market_db_path": str(tmp_path / "missing.db"), "results_dir": str(tmp_path)},
                            now=clock_dt, get=lambda *args: {})

    assert flow["session_day"] == max(bar_days)
    assert set(bar_days).issubset(data.sessions)


def test_all_served_bar_days_count_in_closed_session_ranges(monkeypatch, tmp_path):
    from tradingagents import collect
    from tradingagents.dataflows.vendors import tcbs_market

    data = order_flow._Data(sessions=["2026-11-02"], ratios=[
        {"symbol": "FPT", "day": "2026-11-02", "investor_group": "all", "buy_ratio": 0.5,
         "source": "bsa-month"},
        {"symbol": "FPT", "day": "2026-11-05", "investor_group": "all", "buy_ratio": 0.6,
         "source": "bsa-month"},
    ])
    monkeypatch.setattr(order_flow, "_stored", lambda *args: data)
    monkeypatch.setattr(collect, "bars_page", lambda *args: [
        ("FPT", f"{day} 14:59", day, 1, 1, 1, 1, 100)
        for day in ("2026-11-05", "2026-11-06")
    ])
    monkeypatch.setattr(tcbs_market, "board", lambda **kwargs: (_ for _ in ()).throw(
        VendorUnavailableError("offline")))

    flow = order_flow.build("FPT.VN", "2026-11-06",
                            config={"market_db_path": str(tmp_path / "missing.db"), "results_dir": str(tmp_path)},
                            now=datetime.fromisoformat("2026-11-06T15:00:00+07:00"), get=lambda *args: {})

    avg = flow["active"]["avg_5"]
    assert (avg["wanted"], avg["missing"]) == (5, 1)
    assert (avg["sessions"], avg["first_day"], avg["last_day"]) == (2, "2026-11-02", "2026-11-05")
