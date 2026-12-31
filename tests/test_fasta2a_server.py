from __future__ import annotations

import asyncio
import importlib
import json
import sys
import types
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_fasta2a_server(monkeypatch):
    settings_stub = types.ModuleType("helpers.settings")
    settings_stub.get_settings = lambda: {
        "a2a_server_enabled": True,
        "mcp_server_token": "test-token",
    }
    monkeypatch.setitem(sys.modules, "helpers.settings", settings_stub)

    projects_stub = types.ModuleType("helpers.projects")
    projects_stub.activate_project = lambda *args, **kwargs: None
    monkeypatch.setitem(sys.modules, "helpers.projects", projects_stub)

    print_style_stub = types.ModuleType("helpers.print_style")

    class _PrintStyle:
        def __init__(self, *args, **kwargs):
            pass

        def print(self, *args, **kwargs):
            pass

    print_style_stub.PrintStyle = _PrintStyle
    monkeypatch.setitem(sys.modules, "helpers.print_style", print_style_stub)

    starlette_stub = types.ModuleType("starlette")
    starlette_responses_stub = types.ModuleType("starlette.responses")

    class _Response:
        def __init__(self, content=b"", media_type=None, *args, **kwargs):
            self.body = content if isinstance(content, bytes) else str(content).encode()
            self.media_type = media_type

    starlette_responses_stub.Response = starlette_responses_stub.JSONResponse = _Response
    starlette_requests_stub = types.ModuleType("starlette.requests")
    starlette_requests_stub.Request = object
    monkeypatch.setitem(sys.modules, "starlette", starlette_stub)
    monkeypatch.setitem(sys.modules, "starlette.responses", starlette_responses_stub)
    monkeypatch.setitem(sys.modules, "starlette.requests", starlette_requests_stub)

    agent_stub = types.ModuleType("agent")
    agent_stub.AgentContext = type(
        "AgentContext",
        (),
        {"remove": staticmethod(lambda *args, **kwargs: None)},
    )
    agent_stub.Agent = object
    agent_stub.UserMessage = lambda **kwargs: types.SimpleNamespace(**kwargs)
    agent_stub.AgentContextType = types.SimpleNamespace(BACKGROUND="background")
    monkeypatch.setitem(sys.modules, "agent", agent_stub)

    initialize_stub = types.ModuleType("initialize")
    initialize_stub.initialize_agent = lambda: {}
    monkeypatch.setitem(sys.modules, "initialize", initialize_stub)

    persist_chat_stub = types.ModuleType("helpers.persist_chat")
    persist_chat_stub.export_json_chat = persist_chat_stub.load_json_chats = lambda *args, **kwargs: None
    persist_chat_stub.remove_chat = lambda *args, **kwargs: None
    monkeypatch.setitem(sys.modules, "helpers.persist_chat", persist_chat_stub)

    sys.modules.pop("helpers.fasta2a_server", None)
    return importlib.import_module("helpers.fasta2a_server")


def test_a2a_proxy_uses_agent_zero_fast_a2a_wrapper(monkeypatch):
    module = _load_fasta2a_server(monkeypatch)
    proxy = object.__new__(module.DynamicA2AProxy)
    proxy.token = ""

    proxy._configure()

    assert isinstance(proxy.app, module.AgentZeroFastA2A)


def test_a2a_token_check_handles_missing_and_non_ascii_tokens(monkeypatch):
    module = _load_fasta2a_server(monkeypatch)

    assert module._token_matches("test-token", "test-token")
    assert not module._token_matches(None, "test-token")
    assert not module._token_matches("tëst-token", "test-token")


def test_a2a_request_receive_delivers_chunked_body_once(monkeypatch):
    module = _load_fasta2a_server(monkeypatch)
    messages = iter([
        {"type": "http.request", "body": b'{"params": {"mess', "more_body": True},
        {"type": "http.request", "body": b'age": {"text": "hi"}}}', "more_body": False},
        {"type": "http.disconnect"},
    ])

    async def receive():
        return next(messages)

    async def read_all():
        wrapped = module._request_receive(receive, "demo")
        return await wrapped(), await wrapped()

    first, second = asyncio.run(read_all())
    assert first["more_body"] is False
    assert json.loads(first["body"])["params"]["message"] == {"text": "hi", "metadata": {"project": "demo"}}
    assert second == {"type": "http.disconnect"}


def test_a2a_request_receive_fills_optional_output_modes(monkeypatch):
    module = _load_fasta2a_server(monkeypatch)

    async def rewrite(body):
        messages = iter([{"type": "http.request", "body": body, "more_body": False}])

        async def receive():
            return next(messages)

        return (await module._request_receive(receive, None)())["body"]

    filled = json.loads(asyncio.run(rewrite(b'{"params": {"message": {}, "configuration": {}}}')))
    kept = json.loads(asyncio.run(rewrite(b'{"params": {"configuration": {"acceptedOutputModes": ["application/json"]}}}')))
    assert filled["params"] == {"message": {}, "configuration": {"acceptedOutputModes": ["text/plain"]}}
    assert kept["params"]["configuration"]["acceptedOutputModes"] == ["application/json"]
    assert asyncio.run(rewrite(b"{not json")) == b"{not json"
