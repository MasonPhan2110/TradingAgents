from datetime import datetime

import pytest

from tradingagents import rank, scan

pytestmark = pytest.mark.unit

DAY = "2026-11-04"
NOW = datetime(2026, 11, 4, 10, 0, tzinfo=rank.HANOI)


def test_stream_quote_applies_the_existing_freshness_and_session_rules():
    row = {"day": DAY, "age": 60, "price": 21_800, "reference": 21_000,
           "ceiling": 22_450, "floor": 19_550, "board_at": NOW.isoformat()}

    quote = scan.stream_quote(row, DAY, NOW)

    assert quote["price"] == 21_800 and quote["source"] == "websocket"
    assert scan.stream_quote({**row, "age": 61}, DAY, NOW) is None
    assert scan.stream_quote({**row, "day": "2026-11-03"}, DAY, NOW) is None
    assert scan.stream_quote({**row, "reference": None}, DAY, NOW) is None


def test_stream_index_uses_previous_close_and_point_change_when_needed():
    row = {"day": DAY, "age": 60, "value": 1_250, "change": 10,
           "change_percent": 0.8, "board_at": NOW.isoformat()}

    current = scan.stream_index(row, 1_240, DAY, NOW)
    inferred = scan.stream_index(row, None, DAY, NOW)

    assert current["last"] == inferred["last"] == 1_250
    assert current["change"] == pytest.approx(1_250 / 1_240 - 1)
    assert inferred["change"] == pytest.approx(1_250 / (1_250 - 10) - 1)


def test_scan_has_a_non_comparing_basis_for_fast_reuse():
    basis = scan.Basis("watch", {"HDB": {"shares": 1}}, 100, {}, ["HDB"], {"VNINDEX": 1_240}, {})
    result = scan.Scan("VN30", DAY, "10:00", {}, {}, [], [], [], basis=basis)

    assert result.basis is basis
    assert "basis=" not in repr(result)
