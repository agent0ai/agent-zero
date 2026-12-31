from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from threading import RLock
from typing import Any

from helpers.errors import RepairableException
from helpers.tool_policy import ensure_tool_allowed
from plugins._a0_connector.helpers.ws_runtime import fail_pending_browser_ops_for_sid
from plugins._browser.helpers.config import CHROME_EXTENSION_BACKEND, RUNTIME_BACKEND_KEY, get_browser_config
from plugins._browser.helpers.connector_runtime import ConnectorBrowserRuntime
from plugins._browser.helpers.skill_access import saved_tool_access_allows_browser


CHROME_ACTIONS = frozenset({
    "list", "state", "content", "detail", "scroll", "click", "type",
    "navigate", "reload", "set_active",
})
CHROME_TIMEOUT_SECONDS = 12


@dataclass(frozen=True)
class ChromeBrowserSession:
    sid: str
    context_id: str
    share_id: str


_lock = RLock()
_sessions: dict[str, ChromeBrowserSession] = {}


def chrome_session(context_id: str) -> ChromeBrowserSession | None:
    with _lock:
        return _sessions.get(context_id)


def detach_chrome(sid: str) -> None:
    with _lock:
        contexts = [key for key, session in _sessions.items() if session.sid == sid]
        for key in contexts:
            del _sessions[key]
        if contexts:
            fail_pending_browser_ops_for_sid(sid, error="The Chrome tab is no longer shared.")


def attach_chrome(session: ChromeBrowserSession) -> None:
    with _lock:
        if _sessions.get(session.context_id) == session:
            return
        previous = _sessions.get(session.context_id)
        if previous:
            detach_chrome(previous.sid)
        detach_chrome(session.sid)
        _sessions[session.context_id] = session


def chrome_browser_allowed(agent: Any, action: str | None = None, payload: dict | None = None) -> None:
    if get_browser_config(agent).get(RUNTIME_BACKEND_KEY) != CHROME_EXTENSION_BACKEND:
        raise RepairableException("Select Chrome side panel in Browser settings to use a shared Chrome tab.")
    if action is None:
        # A tab can be shared before the agent loads its Browser skill.
        if not saved_tool_access_allows_browser(agent):
            raise RepairableException("Browser access is disabled for this chat.")
    else:
        ensure_tool_allowed(agent, "browser", canonical_id="plugin:_browser:browser", action=action, tool_args=payload)


class ChromeExtensionBrowserRuntime(ConnectorBrowserRuntime):
    def __init__(self, context_id: str, agent: Any):
        super().__init__(context_id, agent)
        # One Browser tool call, including every operation in a batch, owns one share.
        self._session = chrome_session(context_id)

    async def call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        # Shared tabs return page data, never host file artifacts.
        return await self._dispatch(self._payload_for_call(method, *args, **kwargs))

    async def _dispatch(self, payload: dict[str, Any]) -> Any:
        action = payload.get("action")
        if action == "multi":
            chrome_browser_allowed(self.agent, action, payload)
            return await super()._dispatch(payload)
        if not isinstance(action, str) or action not in CHROME_ACTIONS:
            raise RepairableException(
                f"Action {action!r} is unavailable on a shared Chrome tab. "
                "Use list, state, content, detail, scroll, click, type, navigate, reload, or set_active."
            )
        if payload.get("window_id") is not None or payload.get("new_window"):
            raise RepairableException("Chrome can act on the tab shared from the sidebar.")
        if action == "content" and payload.get("payload"):
            raise RepairableException("Read the tab's content and use its element references to choose a target.")
        if action == "click" and (payload.get("modifiers") or payload.get("focus_popup")):
            raise RepairableException("Chrome side panel click uses an element reference without modifiers.")
        chrome_browser_allowed(self.agent, action, payload)
        session = self._session
        if session is None or chrome_session(self.context_id) != session:
            raise RepairableException("Open the Agent Zero sidebar on the Chrome tab and select Share this tab.")
        request = {
            # Keep Chrome operations tied to the exact chat, even for nested calls.
            **payload,
            "context_id": self.context_id,
            "chrome_share_id": session.share_id,
            "deadline_ms": int((time.time() + CHROME_TIMEOUT_SECONDS) * 1000),
        }
        try:
            result = await asyncio.wait_for(self._send_browser_op(session.sid, request), CHROME_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            raise RepairableException("Chrome did not acknowledge the action before its deadline.") from None
        if chrome_session(self.context_id) != session:
            raise RepairableException("The tab was replaced or unshared while Chrome was responding.")
        chrome_browser_allowed(self.agent, action, payload)
        return result
