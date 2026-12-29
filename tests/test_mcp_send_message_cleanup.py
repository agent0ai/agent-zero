"""A send_message call that cannot be answered leaves no chat behind."""

import asyncio

from agent import AgentContext
from helpers import mcp_server

send_message = getattr(mcp_server.send_message, "fn", mcp_server.send_message)


def _send(**kwargs):
    before = {context.id for context in AgentContext.all()}
    result = asyncio.run(send_message(**kwargs))
    return result, {context.id for context in AgentContext.all()} - before


def test_empty_message_creates_no_chat():
    result, left = _send(message="")
    assert result.error == "Message is required"
    assert not left


def test_failed_project_activation_removes_the_chat():
    token = mcp_server._mcp_project_name.set("no-such-project")
    try:
        result, left = _send(message="hello")
    finally:
        mcp_server._mcp_project_name.reset(token)
    assert result.error.startswith("Failed to activate project")
    assert not left


def test_failed_run_removes_a_one_off_chat_and_keeps_a_persistent_one(monkeypatch):
    async def fail(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(mcp_server, "_run_chat", fail)

    result, left = _send(message="hello")
    assert result.error == "boom"
    assert not left

    result, left = _send(message="hello", persistent_chat=True)
    try:
        assert result.error == "boom"
        assert left == {result.chat_id}
    finally:
        for chat_id in left:
            AgentContext.remove(chat_id)
