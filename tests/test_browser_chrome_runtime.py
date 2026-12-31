import uuid
from threading import Lock
from types import SimpleNamespace

import pytest

from helpers.errors import RepairableException
from plugins._browser.api import ws_chrome
from plugins._browser.helpers import chrome_runtime as runtime


@pytest.fixture
def sessions(monkeypatch):
    monkeypatch.setattr(runtime, "_sessions", {})
    monkeypatch.setattr(runtime, "fail_pending_browser_ops_for_sid", lambda *_args, **_kwargs: None)
    yield


@pytest.mark.asyncio
async def test_chrome_uses_current_core_policy_and_scope(sessions, monkeypatch):
    agent = object()
    session = runtime.ChromeBrowserSession("extension-sidebar", "chat", str(uuid.uuid4()))
    runtime.attach_chrome(session)
    monkeypatch.setattr(runtime, "get_browser_config", lambda _agent: {"runtime_backend": "chrome_extension"})
    policy_checks = []
    monkeypatch.setattr(runtime, "ensure_tool_allowed", lambda *args, **kwargs: policy_checks.append((args, kwargs)))
    browser = runtime.ChromeExtensionBrowserRuntime("chat", agent)
    calls = []

    async def send(sid, payload):
        calls.append((sid, payload))
        return {"document": "visible page"}

    monkeypatch.setattr(browser, "_send_browser_op", send)
    result = await browser.call("content", session.share_id)
    assert result == {"document": "visible page"}
    assert calls[0][0] == session.sid
    assert calls[0][1]["chrome_share_id"] == session.share_id
    assert calls[0][1]["context_id"] == "chat"
    assert policy_checks[0][0] == (agent, "browser")
    assert policy_checks[0][1]["action"] == "content"

    def deny(*_args, **_kwargs):
        raise RepairableException("Browser tool disabled")

    monkeypatch.setattr(runtime, "ensure_tool_allowed", deny)
    with pytest.raises(RepairableException, match="Browser tool disabled"):
        await browser.call("reload", session.share_id)
    with pytest.raises(RepairableException, match="unavailable"):
        await browser.call("evaluate", session.share_id, "0")
    assert len(calls) == 1

    monkeypatch.setattr(runtime, "ensure_tool_allowed", lambda *_args, **_kwargs: None)
    runtime.detach_chrome(session.sid)
    with pytest.raises(RepairableException, match="Share this tab"):
        await browser.call("content", session.share_id)
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_batch_does_not_follow_replaced_share(sessions, monkeypatch):
    first = runtime.ChromeBrowserSession("first", "chat", str(uuid.uuid4()))
    second = runtime.ChromeBrowserSession("second", "chat", str(uuid.uuid4()))
    runtime.attach_chrome(first)
    browser = runtime.ChromeExtensionBrowserRuntime("chat", object())
    monkeypatch.setattr(runtime, "chrome_browser_allowed", lambda *_args: None)
    sent = []

    async def replace_share(sid, payload):
        sent.append((sid, payload["action"]))
        runtime.attach_chrome(second)
        return {}

    monkeypatch.setattr(browser, "_send_browser_op", replace_share)
    results = await browser.call("multi", [{"action": "state"}, {"action": "reload"}])
    assert sent == [("first", "state")]
    assert all(not result["ok"] for result in results)


@pytest.mark.asyncio
async def test_chrome_ws_requires_session_and_retires_stale_shares(sessions, monkeypatch):
    assert ws_chrome.WsChrome.requires_auth()
    assert ws_chrome.WsChrome.requires_csrf()
    monkeypatch.setattr(ws_chrome.AgentContext, "get", lambda context: SimpleNamespace(agent0=object()) if context == "chat" else None)
    monkeypatch.setattr(runtime, "get_browser_config", lambda _agent: {"runtime_backend": "chrome_extension"})
    monkeypatch.setattr(runtime, "saved_tool_access_allows_browser", lambda _agent: False)
    handler = ws_chrome.WsChrome(None, Lock())
    first = {"context_id": "chat", "chrome_share_id": str(uuid.uuid4())}
    second = {"context_id": "chat", "chrome_share_id": str(uuid.uuid4())}
    assert not (await handler.process("chrome_browser_attach", first, "first"))["attached"]
    assert runtime.chrome_session("chat") is None
    monkeypatch.setattr(runtime, "saved_tool_access_allows_browser", lambda _agent: True)
    assert await handler.process("chrome_browser_attach", first, "first") == {"attached": True}
    assert await handler.process("chrome_browser_attach", second, "second") == {"attached": True}
    stale = await handler.process("chrome_browser_result", {**first, "op_id": "op"}, "first")
    assert isinstance(stale, ws_chrome.WsResult)
    assert stale.as_result(handler_id="chrome", fallback_correlation_id=None)["error"]["code"] == "STALE_SHARE"
    await handler.on_disconnect("first")
    assert runtime.chrome_session("chat").sid == "second"
    await handler.on_disconnect("second")
    assert runtime.chrome_session("chat") is None
