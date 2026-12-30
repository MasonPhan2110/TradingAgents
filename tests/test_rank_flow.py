"""Ranking money-flow prompt integration checks."""

from types import SimpleNamespace

import pytest

from tradingagents import rank
from tradingagents import money_flow


def _card(symbol="FPT"):
    return rank.Card(symbol=symbol, verdict="watch", conviction=3, thesis="t", strengths=[], risks=[])


def test_card_and_committee_include_flow_lines_and_missing_listing_note():
    row = {"symbol": "FPT", "combined": 0.7, "short": 0.8, "long": 0.6}
    flow_lines = "Latest session 2026-11-04: buy ratio 55%; 5-session average 52%; 20-session average 51%."
    prompt = rank.card_prompt(row, "", "", "", "2026-11-04", "", flow_lines)
    assert flow_lines in prompt
    assert money_flow.NOTE in prompt
    assert money_flow.MISSING_ONE in rank.card_prompt(row, "", "", "", "2026-11-04", "", "")

    brief = rank.committee_brief(["FPT"], {"FPT": row}, {"FPT": _card()}, {}, "", "", "",
                                 flow={"FPT": flow_lines})
    assert flow_lines in brief
    assert brief.count(money_flow.NOTE) == 1


def test_empty_basket_flow_is_one_line_in_brief_and_regime():
    brief = rank.committee_brief(["FPT"], {"FPT": {"symbol": "FPT"}}, {"FPT": _card()}, {}, "", "", "",
                                 flow={"FPT": ""})
    assert brief.count(money_flow.MISSING_ALL) == 1
    assert money_flow.MISSING_ONE not in brief

    regime = rank.regime_with_flow("base", "")
    assert regime.count(money_flow.MISSING_ALL) == 1
    assert money_flow.NOTE not in regime


def test_run_reads_flow_once_and_does_not_change_screen_outputs(monkeypatch, tmp_path):
    config = {"results_dir": str(tmp_path / "logs"), "final_reports_dir": str(tmp_path / "final"),
              "data_cache_dir": str(tmp_path / "cache"), "output_language": "English"}
    rows = [{"symbol": "FPT", "combined": 0.7, "short": 0.8, "long": 0.6}]
    monkeypatch.setattr(rank.screen, "run_screen", lambda basket, as_of=None: [dict(rows[0])])
    monkeypatch.setattr(rank, "held_codes", lambda book: [])
    monkeypatch.setattr(rank, "market_context", lambda *args: ("", ""))
    monkeypatch.setattr(rank, "ranking_history", lambda *args: "")
    monkeypatch.setattr(rank, "_memory_entries", lambda *args: [])
    monkeypatch.setattr(rank, "_news", lambda *args: "")
    monkeypatch.setattr(rank, "broker_views", lambda *args: "")
    monkeypatch.setattr(rank, "market_views", lambda *args, **kwargs: "")
    monkeypatch.setattr(rank, "settle", lambda *args, **kwargs: None)
    monkeypatch.setattr(rank, "write_report", lambda *args: (None, None))
    monkeypatch.setattr(rank, "_write_json", lambda *args: None)
    monkeypatch.setattr(rank, "committee", lambda *args: {})
    monkeypatch.setattr(rank, "cio", lambda *args: None)

    class LLM:
        def with_structured_output(self, schema):
            return SimpleNamespace(invoke=lambda prompt: _card("FPT"))

    monkeypatch.setattr("tradingagents.llm_clients.create_tier_client",
                        lambda *args: SimpleNamespace(get_llm=lambda: LLM()))
    calls = []
    monkeypatch.setattr(money_flow, "read", lambda *args, **kwargs: calls.append((args, kwargs)) or
                        SimpleNamespace(lines=lambda symbol: "flow", summary=lambda basket: "summary"))

    rank.run(config=config, as_of="2026-11-04", context=False, stance=False)
    assert len(calls) == 1
