"""Guard tests for helpers/mcp_server.py::send_message context cleanup.

send_message creates a fresh AgentContext for every request that does not
continue an existing chat. The error paths must discard that context the
same way the non-persistent success path does (reset -> AgentContext.remove
-> remove_chat), otherwise every failed call leaks a context entry.

The module is loaded against stub dependencies (same convention as
test_skills_runtime.py) so the guard runs without the full agent-zero
dependency stack and without any LLM or service access.
"""

import asyncio
import importlib.util
import sys
import types
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MCP_SERVER_PATH = PROJECT_ROOT / "helpers" / "mcp_server.py"

STUB_MODULE_NAMES = (
    "openai",
    "pydantic",
    "fastmcp",
    "fastmcp.server",
    "fastmcp.server.http",
    "agent",
    "helpers",
    "helpers.persist_chat",
    "helpers.print_style",
    "helpers.settings",
    "helpers.projects",
    "initialize",
    "starlette",
    "starlette.exceptions",
    "starlette.middleware",
    "starlette.responses",
    "starlette.routing",
    "starlette.types",
    "helpers.mcp_server",
)


class _Model:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


def _make_stub(name: str) -> types.ModuleType:
    module = types.ModuleType(name)
    module.__path__ = []  # allow "package.module" style imports
    return module


def _install_stubs():
    stubs = {name: _make_stub(name) for name in STUB_MODULE_NAMES}

    stubs["openai"].BaseModel = _Model
    stubs["pydantic"].Field = lambda *args, **kwargs: None

    class _FastMCP:
        def __init__(self, *args, **kwargs):
            pass

        def tool(self, *args, **kwargs):
            def decorate(func):
                return func

            return decorate

    stubs["fastmcp"].FastMCP = _FastMCP
    stubs["fastmcp"].Context = object
    stubs["fastmcp"].settings = types.SimpleNamespace(debug=False)
    for attr in ("create_sse_app", "create_base_app", "build_resource_metadata_url"):
        setattr(stubs["fastmcp.server.http"], attr, lambda *a, **k: None)

    stubs["agent"].AgentContext = type("AgentContext", (), {})
    stubs["agent"].AgentContextType = types.SimpleNamespace(BACKGROUND="background")
    stubs["agent"].UserMessage = type("UserMessage", (), {})

    stubs["helpers.persist_chat"].remove_chat = lambda chat_id: None
    stubs["helpers.print_style"].PrintStyle = type(
        "PrintStyle",
        (),
        {"__init__": lambda self, *a, **k: None, "print": lambda self, *a, **k: None},
    )
    stubs["helpers.settings"].get_settings = lambda: {}
    stubs["helpers.projects"].CONTEXT_DATA_KEY_PROJECT = "project"
    stubs["helpers.projects"].activate_project = lambda *a, **k: None

    helpers = stubs["helpers"]
    helpers.settings = stubs["helpers.settings"]
    helpers.projects = stubs["helpers.projects"]
    helpers.persist_chat = stubs["helpers.persist_chat"]
    helpers.print_style = stubs["helpers.print_style"]

    stubs["initialize"].initialize_agent = lambda: {}

    class _HTTPException(Exception):
        def __init__(self, status_code=500, detail=""):
            super().__init__(detail)
            self.status_code = status_code
            self.detail = detail

    stubs["starlette.exceptions"].HTTPException = _HTTPException
    stubs["starlette.middleware"].Middleware = lambda *a, **k: None
    stubs["starlette.responses"].PlainTextResponse = type("PlainTextResponse", (), {})
    stubs["starlette.routing"].Mount = type("Mount", (), {})
    for attr in ("ASGIApp", "Receive", "Scope", "Send"):
        setattr(stubs["starlette.types"], attr, object)

    originals = {name: sys.modules.get(name) for name in STUB_MODULE_NAMES}
    sys.modules.update(stubs)
    return originals


def _load_mcp_server_module():
    spec = importlib.util.spec_from_file_location("helpers.mcp_server", MCP_SERVER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def mcp():
    originals = _install_stubs()
    try:
        yield _load_mcp_server_module()
    finally:
        for name, original in originals.items():
            if original is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = original


def test_empty_message_discards_new_context(mcp, monkeypatch):
    created = []
    removed = []
    removed_chats = []

    class FakeAgentContext:
        def __init__(self, config=None, type=None):
            self.id = f"ctx-{len(created)}"
            self.reset_calls = 0
            created.append(self.id)

        def reset(self):
            self.reset_calls += 1

        @staticmethod
        def remove(chat_id):
            removed.append(chat_id)

    monkeypatch.setattr(mcp, "AgentContext", FakeAgentContext)
    monkeypatch.setattr(mcp, "initialize_agent", lambda: {})
    monkeypatch.setattr(mcp, "remove_chat", removed_chats.append)

    result = asyncio.run(
        mcp.send_message(message="", attachments=None, chat_id=None, persistent_chat=None, ctx=None)
    )

    assert result.error == "Message is required"
    assert len(created) == 1
    assert removed == created
    assert removed_chats == created


def test_project_activation_failure_discards_new_context(mcp, monkeypatch):
    removed = []
    removed_chats = []

    class FakeAgentContext:
        def __init__(self, config=None, type=None):
            self.id = "ctx-1"

        def reset(self):
            pass

        @staticmethod
        def remove(chat_id):
            removed.append(chat_id)

    def fail_activation(chat_id, project_name):
        raise RuntimeError("no such project")

    monkeypatch.setattr(mcp, "AgentContext", FakeAgentContext)
    monkeypatch.setattr(mcp, "initialize_agent", lambda: {})
    monkeypatch.setattr(
        mcp,
        "projects",
        types.SimpleNamespace(CONTEXT_DATA_KEY_PROJECT="project", activate_project=fail_activation),
    )
    monkeypatch.setattr(mcp, "remove_chat", removed_chats.append)

    mcp._mcp_project_name.set("proj")
    try:
        result = asyncio.run(
            mcp.send_message(message="hello", attachments=None, chat_id=None, persistent_chat=None, ctx=None)
        )
    finally:
        mcp._mcp_project_name.set(None)

    assert "Failed to activate project" in result.error
    assert removed == ["ctx-1"]
    assert removed_chats == ["ctx-1"]


def test_empty_message_keeps_existing_chat(mcp, monkeypatch):
    removed = []
    existing = _Model(id="ctx-existing")

    class FakeAgentContext:
        @staticmethod
        def get(chat_id):
            return existing if chat_id == "ctx-existing" else None

        @staticmethod
        def remove(chat_id):
            removed.append(chat_id)

    monkeypatch.setattr(mcp, "AgentContext", FakeAgentContext)
    monkeypatch.setattr(mcp, "remove_chat", lambda chat_id: removed.append(chat_id))

    result = asyncio.run(
        mcp.send_message(message="", attachments=None, chat_id="ctx-existing", persistent_chat=None, ctx=None)
    )

    assert result.error == "Message is required"
    assert result.chat_id == "ctx-existing"
    assert removed == []
