"""Contract tests for Agent.call_utility_model native message-list passthrough."""

import asyncio
from types import SimpleNamespace

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from agent import Agent


class _FakeContext:
    def __init__(self):
        self._data = {}

    def get_data(self, key, default=None):
        return self._data.get(key, default)


class _FakeUtilityModel:
    def __init__(self):
        self.kwargs = None

    async def unified_call(self, **kwargs):
        self.kwargs = kwargs
        return "ok", ""


def _make_agent():
    agent = object.__new__(Agent)
    agent.__dict__["config"] = SimpleNamespace(profile="")
    agent.__dict__["context"] = _FakeContext()
    agent.__dict__["rate_limiter_callback"] = None
    return agent


def test_call_utility_model_messages_forwards_list_unchanged():
    agent = _make_agent()
    model = _FakeUtilityModel()
    agent.get_utility_model = lambda: model

    messages = [
        SystemMessage(content="main system prompt"),
        HumanMessage(content="hello"),
        AIMessage(content="hi there"),
        HumanMessage(content="summarize this"),
    ]

    result = asyncio.run(
        agent.call_utility_model(messages=messages, background=True)
    )

    assert result == "ok"
    assert model.kwargs is not None
    assert model.kwargs["messages"] is messages
    assert "system_message" not in model.kwargs
    assert "user_message" not in model.kwargs
    assert model.kwargs.get("rate_limiter_callback") is None


def test_call_utility_model_system_message_callers_unaffected():
    agent = _make_agent()
    model = _FakeUtilityModel()
    agent.get_utility_model = lambda: model

    result = asyncio.run(
        agent.call_utility_model(system="sys", message="usr", background=True)
    )

    assert result == "ok"
    assert model.kwargs is not None
    assert model.kwargs["system_message"] == "sys"
    assert model.kwargs["user_message"] == "usr"
    assert model.kwargs.get("messages") is None
