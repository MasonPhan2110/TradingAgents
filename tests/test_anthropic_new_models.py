"""Claude models newer than the installed langchain-anthropic.

langchain keeps a fixed list of the models that reject a forced tool call and of
each model's output cap. A newer model got a forced ``tool_choice`` (a 400) and
4,096 output tokens, so both are decided here by version.
"""

import pytest
from pydantic import BaseModel

from tradingagents.llm_clients.anthropic_client import AnthropicClient


class _Pick(BaseModel):
    symbol: str


def _llm(model, **kwargs):
    return AnthropicClient(model=model, api_key="x", **kwargs).get_llm()


@pytest.mark.unit
@pytest.mark.parametrize("model", [
    "claude-opus-5-5", "claude-opus-5-6", "claude-opus-6", "claude-sonnet-5-5", "claude-sonnet-5-6",
    "claude-fable-5-1", "claude-fable-5-2", "claude-mythos-5-1", "claude-mythos-5-2",
])
def test_a_model_that_rejects_forced_tools_gets_native_structured_output(model):
    bound = _llm(model).with_structured_output(_Pick).first.kwargs
    assert "tool_choice" not in bound
    assert bound["output_config"]["format"]["type"] == "json_schema"


@pytest.mark.unit
@pytest.mark.parametrize("model", ["claude-opus-5", "claude-opus-4-8", "claude-sonnet-5", "claude-fable-5",
                                   "claude-haiku-4-5", "claude-sonnet-4-20250514"])
def test_an_older_model_keeps_the_forced_tool_call(model):
    bound = _llm(model).with_structured_output(_Pick).first.kwargs
    assert bound["tool_choice"] == {"type": "tool", "name": "_Pick"}


@pytest.mark.unit
@pytest.mark.parametrize("model", ["claude-opus-5-5", "claude-opus-5-6", "claude-sonnet-5-6", "claude-fable-5-2"])
def test_a_claude_5_model_gets_its_full_output_cap(model):
    assert _llm(model).max_tokens == 128_000
    assert _llm(model, max_tokens=2000).max_tokens == 2000
