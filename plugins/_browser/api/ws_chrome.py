from __future__ import annotations

import uuid

from agent import AgentContext
from helpers.errors import RepairableException
from helpers.ws import WsHandler
from helpers.ws_manager import WsResult
from plugins._a0_connector.helpers.ws_runtime import resolve_pending_browser_op
from plugins._browser.helpers.chrome_runtime import (
    ChromeBrowserSession,
    attach_chrome,
    chrome_browser_allowed,
    chrome_session,
    detach_chrome,
)


class WsChrome(WsHandler):
    """Browser-only Web UI link. Inherits session authentication and CSRF."""

    async def on_disconnect(self, sid: str) -> None:
        detach_chrome(sid)

    async def process(self, event: str, data: dict, sid: str) -> dict | WsResult | None:
        if event == "chrome_browser_detach":
            detach_chrome(sid)
            return {"attached": False}
        if event not in {"chrome_browser_attach", "chrome_browser_result"}:
            return None

        context_id = data.get("context_id")
        share_id = data.get("chrome_share_id")
        if not isinstance(context_id, str) or not context_id or len(context_id) > 160:
            return WsResult.error(code="INVALID_CONTEXT", message="Select an Agent Zero chat.")
        try:
            if not isinstance(share_id, str) or str(uuid.UUID(share_id, version=4)) != share_id:
                raise ValueError
        except ValueError:
            return WsResult.error(code="INVALID_SHARE", message="Share the Chrome tab again.")

        session = ChromeBrowserSession(sid, context_id, share_id)
        context = AgentContext.get(context_id)
        if context is None:
            return WsResult.error(code="CONTEXT_NOT_FOUND", message="Select an existing Agent Zero chat.")

        if event == "chrome_browser_attach":
            try:
                chrome_browser_allowed(context.agent0)
            except RepairableException as error:
                return {"attached": False, "reason": str(error)}
            attach_chrome(session)
            return {"attached": True}

        op_id = data.get("op_id")
        if chrome_session(context_id) != session or not isinstance(op_id, str) or len(op_id) > 64:
            return WsResult.error(code="STALE_SHARE", message="The Chrome tab share has changed.")
        if not resolve_pending_browser_op(op_id, sid=sid, payload=data):
            return WsResult.error(code="UNKNOWN_OPERATION", message="The Chrome operation has already ended.")
        return {"accepted": True}
