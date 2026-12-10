import asyncio
import threading

import pytest
from starlette.exceptions import HTTPException

from helpers import mcp_server


def _route(path: str, authorization: bytes | None = None):
    calls = []

    def app(name):
        async def handle(scope, receive, send):
            calls.append((name, scope["path"], mcp_server._mcp_project_name.get()))
        return handle

    proxy = object.__new__(mcp_server.DynamicMcpProxy)
    proxy.token, proxy._lock = "tok", threading.Lock()
    proxy.sse_app, proxy.http_app = app("sse"), app("http")
    headers = [(b"authorization", authorization)] if authorization else []
    asyncio.run(proxy({"type": "http", "path": path, "root_path": "/mcp", "headers": headers}, None, None))
    return calls[0]


@pytest.mark.parametrize("path,expected", [
    ("/mcp/t-tok/sse", ("sse", "/mcp/t-tok/sse", None)),
    ("/mcp/t-tok/p-demo/messages/", ("sse", "/mcp/t-tok/messages/", "demo")),
    ("/mcp/t-tok/http", ("http", "/mcp/t-tok/http/", None)),
    # The mounted HTTP app redirects "/http" to a URL that drops the project.
    ("/mcp/t-tok/p-demo/http", ("http", "/mcp/t-tok/http/", "demo")),
])
def test_mcp_proxy_routes_token_paths(path, expected):
    assert _route(path) == expected


@pytest.mark.parametrize("path,expected", [
    ("/mcp/http", ("http", "/mcp/t-tok/http/", None)),
    ("/mcp/p-demo/http/", ("http", "/mcp/t-tok/http/", "demo")),
])
def test_mcp_proxy_accepts_bearer_token_for_streamable_http(path, expected):
    assert _route(path, b"Bearer tok") == expected
    assert _route(path, b"bearer tok") == expected


@pytest.mark.parametrize("path,authorization", [
    ("/mcp/http", None), ("/mcp/http", b"Bearer wrong"), ("/mcp/http", b"Basic tok"), ("/mcp/http", b"Bearer "),
    ("/mcp/sse", b"Bearer tok"), ("/mcp/messages/", b"Bearer tok"), ("/mcp/t-wrong/http", b"Bearer tok"),
])
def test_mcp_proxy_rejects_bearer_without_streamable_http_or_valid_token(path, authorization):
    with pytest.raises(HTTPException) as error:
        _route(path, authorization)
    assert error.value.status_code == 403


@pytest.mark.parametrize("path", [
    "/mcp/t-wrong/sse", "/mcp/x/t-tok/sse", "/mcp/t-tok/other/sse", "/mcp/t-tok/p-a/t-tok/sse", "/mcp/t-tök/sse",
])
def test_mcp_proxy_requires_leading_token(path):
    with pytest.raises(HTTPException) as error:
        _route(path)
    assert error.value.status_code == 403


def test_send_message_schema_hides_the_mcp_context():
    async def schema():
        tool = await mcp_server.mcp_server.get_tool("send_message")
        return tool.parameters["properties"]

    assert set(asyncio.run(schema())) == {"message", "attachments", "chat_id", "persistent_chat"}


def test_relay_progress_reports_status_changes_and_heartbeats(monkeypatch):
    statuses = iter(["Waiting for input", "Thinking", "Thinking", "icon://terminal code - output",
                     "icon://terminal code - output", "icon://terminal code - output", None])
    log = type("Log", (), {"progress": "", "progress_active": False})()
    context = type("Context", (), {"log": log})()
    reports = []

    class Task:
        def is_ready(self):
            log.progress = next(statuses)
            log.progress_active = log.progress != "Waiting for input"
            return log.progress is None

    class Ctx:
        async def report_progress(self, progress, message=None):
            reports.append((progress, message))

    sleep = asyncio.sleep
    monkeypatch.setattr(mcp_server.asyncio, "sleep", lambda _: sleep(0))
    asyncio.run(mcp_server._relay_progress(context, Task(), Ctx(), heartbeat=2))

    assert reports == [(1, "Thinking"), (2, "code - output"), (3, "code - output")]


def test_relay_progress_stops_when_the_client_is_gone(monkeypatch):
    context = type("Context", (), {"log": type("Log", (), {"progress": "Thinking", "progress_active": True})()})()
    checks = []

    class Task:
        def is_ready(self):
            checks.append(1)
            return len(checks) > 5

    class Ctx:
        async def report_progress(self, progress, message=None):
            raise ConnectionError("client closed")

    sleep = asyncio.sleep
    monkeypatch.setattr(mcp_server.asyncio, "sleep", lambda _: sleep(0))
    asyncio.run(mcp_server._relay_progress(context, Task(), Ctx()))

    assert len(checks) == 1
