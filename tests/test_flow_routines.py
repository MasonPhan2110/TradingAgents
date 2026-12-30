"""Cross-routine missing-flow smoke checks for t420 (AC-46)."""

import pytest

from tradingagents import daily, money_flow, rank


@pytest.mark.unit
def test_rank_prompt_keeps_running_with_missing_flow():
    row = {"symbol": "FPT", "combined": 0.5}
    prompt = rank.card_prompt(row, "", "", "", "2026-11-04", "", "")
    assert money_flow.MISSING_ONE in prompt


@pytest.mark.unit
def test_evening_renderer_keeps_running_without_flow_source():
    assert "Chạy `tradingagents collect`" in daily.flow_markdown({"day": "2026-11-04"})


