"""An API message activates its project once and leaves no chat when that fails."""

import threading

import pytest

from agent import AgentContext
from api import api_message
from api.api_message import ApiMessage


class _CompletedTask:
    async def result(self):
        return "ok"


def _handler():
    return ApiMessage(app=None, thread_lock=threading.RLock())  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_project_is_activated_once(monkeypatch):
    activated = []

    def activate(context_id, name):
        activated.append(name)

    monkeypatch.setattr(api_message, "activate_project", activate)
    monkeypatch.setattr(api_message.projects, "activate_project", activate)
    monkeypatch.setattr(AgentContext, "communicate", lambda self, msg: _CompletedTask())

    output = await _handler().process(
        {"message": "hello", "project_name": "demo"},
        request=None,  # type: ignore[arg-type]
    )
    AgentContext.remove(output["context_id"])  # type: ignore[index]

    assert activated == ["demo"]


@pytest.mark.asyncio
async def test_failed_activation_leaves_no_chat():
    before = {context.id for context in AgentContext.all()}

    response = await _handler().process(
        {"message": "hello", "project_name": "no-such-project"},
        request=None,  # type: ignore[arg-type]
    )

    assert response.status_code == 500  # type: ignore[union-attr]
    assert {context.id for context in AgentContext.all()} == before
