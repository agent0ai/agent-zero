import asyncio
import threading

import pytest
from starlette.exceptions import HTTPException

from helpers import mcp_server


def _route(path: str):
    calls = []

    def app(name):
        async def handle(scope, receive, send):
            calls.append((name, scope["path"], mcp_server._mcp_project_name.get()))
        return handle

    proxy = object.__new__(mcp_server.DynamicMcpProxy)
    proxy.token, proxy._lock = "tok", threading.Lock()
    proxy.sse_app, proxy.http_app = app("sse"), app("http")
    asyncio.run(proxy({"type": "http", "path": path, "root_path": "/mcp"}, None, None))
    return calls[0]


@pytest.mark.parametrize("path,expected", [
    ("/mcp/t-tok/sse", ("sse", "/mcp/t-tok/sse", None)),
    ("/mcp/t-tok/p-demo/messages/", ("sse", "/mcp/t-tok/messages/", "demo")),
    ("/mcp/t-tok/http", ("http", "/mcp/t-tok/http", None)),
])
def test_mcp_proxy_routes_token_paths(path, expected):
    assert _route(path) == expected


@pytest.mark.parametrize("path", [
    "/mcp/t-wrong/sse", "/mcp/x/t-tok/sse", "/mcp/t-tok/other/sse", "/mcp/t-tok/p-a/t-tok/sse", "/mcp/t-tök/sse",
])
def test_mcp_proxy_requires_leading_token(path):
    with pytest.raises(HTTPException) as error:
        _route(path)
    assert error.value.status_code == 403
