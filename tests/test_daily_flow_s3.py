import pytest

from tests.test_daily import _metrics
from tradingagents import daily


class _Book:
    cash = 1_000
    positions = [type("Position", (), {"ticker": "TCB.VN", "quantity": 100, "average_price": 20_000})()]


class _Flow:
    empty = False

    def has(self, symbol):
        return symbol == "TCB"

    def lines(self, symbol):
        return "Latest session 2026-11-03: buy ratio 60.00%."


@pytest.mark.unit
def test_holding_inputs_adds_flow_lines_and_reads_once_when_not_supplied(monkeypatch, tmp_path):
    calls = []

    def read(config, symbols, day, **kwargs):
        calls.append((symbols, day, kwargs))
        return _Flow()

    monkeypatch.setattr("tradingagents.money_flow.read", read)
    holdings = daily.holding_inputs({"results_dir": str(tmp_path)}, _Book(), None, None,
                                    "2026-11-03", {}, _metrics)

    assert calls == [(["TCB"], "2026-11-03", {})]
    assert holdings[0]["flow"] == "Latest session 2026-11-03: buy ratio 60.00%."
    assert "Latest session 2026-11-03" in daily._holding_block(holdings[0])


@pytest.mark.unit
def test_holding_inputs_continues_when_flow_read_fails(monkeypatch, tmp_path):
    def read(*_args, **_kwargs):
        raise OSError("database is locked")

    monkeypatch.setattr("tradingagents.money_flow.read", read)
    holdings = daily.holding_inputs({"results_dir": str(tmp_path)}, _Book(), None, None,
                                    "2026-11-03", {}, _metrics)

    assert holdings[0]["flow"] == ""


@pytest.mark.unit
def test_review_holdings_reports_missing_flow_once():
    holding = {"symbol": "TCB", "shares": 100, "cost": 20_000, "price": 21_000, "profit": 0.05,
               "weight": None, "plan": "hold", "screen": "s", "levels": "", "brokers": "",
               "prior": "", "recalled": "", "news": [], "flow": ""}
    prompt = []

    class LLM:
        pass

    def ask(_llm, text, *_args):
        prompt.append(text)
        return None

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(daily, "ask_model", ask)
    try:
        daily.review_holdings(LLM(), [holding], "2026-11-03", 1_000, 10_000)
    finally:
        monkeypatch.undo()
    assert prompt[0].count("Money flow data is unavailable") == 1
    assert "supporting evidence" not in prompt[0]


@pytest.mark.unit
def test_review_holdings_says_flow_is_supporting_evidence_when_present():
    holding = {"symbol": "TCB", "shares": 100, "cost": 20_000, "price": 21_000, "profit": 0.05,
               "weight": None, "plan": "hold", "screen": "s", "levels": "", "brokers": "",
               "prior": "", "recalled": "", "news": [], "flow": "Latest session 2026-11-03: buy ratio 60%."}
    prompt = []

    def ask(_llm, text, *_args):
        prompt.append(text)
        return None

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(daily, "ask_model", ask)
    try:
        daily.review_holdings(object(), [holding], "2026-11-03", 1_000, 10_000)
    finally:
        monkeypatch.undo()
    assert "supporting evidence" in prompt[0]
    assert "not a reason to change a verdict or leave the plan" in prompt[0]
