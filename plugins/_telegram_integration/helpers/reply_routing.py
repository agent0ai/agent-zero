"""Keep forum routing independent of quotes for SDK and raw Bot API sends."""
import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps

from .constants import (
    CTX_TG_BOT_CFG, CTX_TG_CHAT_ID, CTX_TG_FIRST_REPLY, CTX_TG_REPLY_TO, CTX_TG_THREAD_ID,
)

_current = ContextVar("telegram_reply_context", default=None)
_SEND_METHODS = {"sendMessage", "send_message", "send_document", "send_photo", "send_voice", "send_audio", "send_video"}


def forum_topic(message):
    return message.message_thread_id if getattr(message, "is_topic_message", False) else None


def message_target(message):
    return {
        CTX_TG_REPLY_TO: getattr(message, "message_id", None),
        CTX_TG_THREAD_ID: forum_topic(message),
    }


@contextmanager
def use(data):
    token = _current.set(data)
    try:
        yield
    finally:
        _current.reset(token)


def for_response(send):
    @wraps(send)
    async def wrapped(context, *args, **kwargs):
        with use(context.data):
            return await send(context, *args, **kwargs)
    return wrapped


class _FirstReply:
    def __init__(self, message_id):
        self.message_id = message_id
        self.sent = False
        self.lock = asyncio.Lock()


async def deliver(request, payload):
    data = _current.get()
    params = payload.get("kwargs", {})
    if (data is None or payload.get("method") not in _SEND_METHODS
            or params.get("chat_id") != data.get(CTX_TG_CHAT_ID)):
        return await request(payload)

    if thread_id := data.get(CTX_TG_THREAD_ID):
        params["message_thread_id"] = thread_id
    mode = (data.get(CTX_TG_BOT_CFG) or {}).get("reply_to_mode", "auto")
    if mode == "auto":
        return await request(payload)
    params.pop("reply_to_message_id", None)
    params.pop("reply_parameters", None)
    target = data.get(CTX_TG_REPLY_TO)
    if target and mode == "all":
        params["reply_parameters"] = {"message_id": target}
    if target and mode == "first":
        first = data.get(CTX_TG_FIRST_REPLY)
        if first is None or first.message_id != target:
            first = data[CTX_TG_FIRST_REPLY] = _FirstReply(target)
        # A heartbeat and a preview can both reach the worker before either returns.
        async with first.lock:
            if not first.sent:
                params["reply_parameters"] = {"message_id": target}
                result = await request(payload)
                first.sent = bool(result.get("message_id") or result.get("ok"))
                return result
    return await request(payload)
