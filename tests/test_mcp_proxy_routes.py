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
