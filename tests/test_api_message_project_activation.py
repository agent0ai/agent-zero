"""Guard tests for api/api_message.py project activation.

Two defects are guarded here:

1. The new-context path activates the project twice: the same
   ``activate_project`` call is duplicated verbatim (same comment, same
   function via ``activate_project`` and ``projects.activate_project``),
   so every API message with ``project_name`` rewrites the chat file and
   re-marks plugin state dirty two times.
2. When activation fails, the freshly created context is returned without
   cleanup. It never reaches ``context.set_data("lifetime_hours", ...)``,
   so the expired-chat cleanup job (which skips contexts without
   ``lifetime_hours``) never reclaims it: one typo'd project name
   orphans a chat in the UI forever.

The module is loaded against stub dependencies (same convention as
test_mcp_send_message_cleanup.py) so the guard runs without the full
agent-zero dependency stack and without any LLM or service access.
"""

import asyncio
import importlib.util
import sys
import threading
import types
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
API_MESSAGE_PATH = PROJECT_ROOT / "api" / "api_message.py"

STUB_MODULE_NAMES = (
    "agent",
    "api",
    "api.api_message",
    "helpers",
    "helpers.api",
    "helpers.files",
    "helpers.persist_chat",
    "helpers.print_style",
    "helpers.projects",
    "helpers.security",
    "initialize",
)


class _FakeTask:
    async def result(self):
        return "ok"


def _make_stub(name: str) -> types.ModuleType:
    module = types.ModuleType(name)
    module.__path__ = []  # allow "package.module" style imports
    return module


def _install_stubs():
    stubs = {name: _make_stub(name) for name in STUB_MODULE_NAMES}

    stubs["agent"].AgentContext = type("AgentContext", (), {})
    stubs["agent"].AgentContextType = types.SimpleNamespace(USER="user", BACKGROUND="background")
    stubs["agent"].UserMessage = type("UserMessage", (), {"__init__": lambda self, *a, **k: None})

    class _ApiHandler:
        def __init__(self, app=None, thread_lock=None):
            self.app = app
            self.thread_lock = thread_lock

    class _Response:
        def __init__(self, body="", status=200, mimetype=None):
            self.body = body
            self.status = status
            self.mimetype = mimetype

    stubs["helpers.api"].ApiHandler = _ApiHandler
    stubs["helpers.api"].Request = object
    stubs["helpers.api"].Response = _Response

    stubs["helpers.files"].get_abs_path = lambda *parts: str(PROJECT_ROOT / "/".join(parts))
    stubs["helpers.files"].exists = lambda path: False
    stubs["helpers.persist_chat"].remove_chat = lambda chat_id: None
    stubs["helpers.print_style"].PrintStyle = type(
        "PrintStyle",
        (),
        {
            "__init__": lambda self, *a, **k: None,
            "print": lambda self, *a, **k: None,
            "error": staticmethod(lambda *a, **k: None),
        },
    )
    stubs["helpers.projects"].CONTEXT_DATA_KEY_PROJECT = "project"
    stubs["helpers.projects"].activate_project = lambda *a, **k: None
    stubs["helpers.security"].safe_filename = lambda name: name
    stubs["initialize"].initialize_agent = lambda **kwargs: {}

    helpers = stubs["helpers"]
    helpers.api = stubs["helpers.api"]
    helpers.files = stubs["helpers.files"]
    helpers.persist_chat = stubs["helpers.persist_chat"]
    helpers.print_style = stubs["helpers.print_style"]
    helpers.projects = stubs["helpers.projects"]
    helpers.security = stubs["helpers.security"]

    originals = {name: sys.modules.get(name) for name in STUB_MODULE_NAMES}
    sys.modules.update(stubs)
    return originals


def _load_api_message_module():
    spec = importlib.util.spec_from_file_location("api.api_message", API_MESSAGE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def api_message():
    originals = _install_stubs()
    try:
        yield _load_api_message_module()
    finally:
        for name, original in originals.items():
            if original is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = original


def _make_fake_agent_context(created, removed, reset_calls):
    class FakeAgentContext:
        def __init__(self, config=None, type=None):
            self.id = f"ctx-{len(created)}"
            created.append(self.id)
            self.data = {}
            self.log = types.SimpleNamespace(log=lambda **kwargs: None)
            self.last_message = None

        def reset(self):
            reset_calls.append(self.id)

        def set_data(self, key, value):
            self.data[key] = value

        def get_data(self, key, default=None):
            return self.data.get(key, default)

        def communicate(self, message):
            return _FakeTask()

        @staticmethod
        def use(ctx_id):
            return None

        @staticmethod
        def remove(ctx_id):
            removed.append(ctx_id)

    return FakeAgentContext


def test_project_activated_exactly_once(api_message, monkeypatch):
    created, removed, reset_calls = [], [], []
    activations = []

    def record_activation(chat_id, project_name):
        activations.append(project_name)

    monkeypatch.setattr(api_message, "AgentContext", _make_fake_agent_context(created, removed, reset_calls))
    monkeypatch.setattr(api_message, "initialize_agent", lambda **kwargs: {})
    monkeypatch.setattr(api_message, "activate_project", record_activation)
    monkeypatch.setattr(
        api_message,
        "projects",
        types.SimpleNamespace(CONTEXT_DATA_KEY_PROJECT="project", activate_project=record_activation),
    )

    handler = api_message.ApiMessage(app=None, thread_lock=threading.RLock())
    output = asyncio.run(handler.process({"message": "hi", "project_name": "proj"}, request=None))

    assert output["context_id"] in created
    assert activations == ["proj"]


def test_failed_activation_discards_new_context(api_message, monkeypatch):
    created, removed, reset_calls, removed_chats = [], [], [], []

    def fail_activation(chat_id, project_name):
        raise RuntimeError("no such project")

    monkeypatch.setattr(api_message, "AgentContext", _make_fake_agent_context(created, removed, reset_calls))
    monkeypatch.setattr(api_message, "initialize_agent", lambda **kwargs: {})
    monkeypatch.setattr(api_message, "activate_project", fail_activation)
    monkeypatch.setattr(
        api_message,
        "projects",
        types.SimpleNamespace(CONTEXT_DATA_KEY_PROJECT="project", activate_project=fail_activation),
    )
    monkeypatch.setattr(
        api_message,
        "persist_chat",
        types.SimpleNamespace(remove_chat=removed_chats.append),
        raising=False,
    )

    handler = api_message.ApiMessage(app=None, thread_lock=threading.RLock())
    response = asyncio.run(handler.process({"message": "hi", "project_name": "missing"}, request=None))

    assert response.status == 500
    assert "Failed to activate project" in response.body
    assert created == ["ctx-0"]
    assert reset_calls == created
    assert removed == created
    assert removed_chats == created


def test_successful_message_keeps_context(api_message, monkeypatch):
    created, removed, reset_calls, removed_chats = [], [], [], []

    monkeypatch.setattr(api_message, "AgentContext", _make_fake_agent_context(created, removed, reset_calls))
    monkeypatch.setattr(api_message, "initialize_agent", lambda **kwargs: {})
    monkeypatch.setattr(
        api_message,
        "activate_project",
        lambda chat_id, project_name: None,
    )
    monkeypatch.setattr(
        api_message,
        "projects",
        types.SimpleNamespace(CONTEXT_DATA_KEY_PROJECT="project", activate_project=lambda *a, **k: None),
    )
    monkeypatch.setattr(
        api_message,
        "persist_chat",
        types.SimpleNamespace(remove_chat=removed_chats.append),
        raising=False,
    )

    handler = api_message.ApiMessage(app=None, thread_lock=threading.RLock())
    output = asyncio.run(handler.process({"message": "hi"}, request=None))

    assert output["response"] == "ok"
    assert output["context_id"] == "ctx-0"
    assert reset_calls == []
    assert removed == []
    assert removed_chats == []