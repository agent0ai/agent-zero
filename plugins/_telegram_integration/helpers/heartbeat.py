from __future__ import annotations

import asyncio
import re
import time
from contextlib import suppress

from agent import AgentContext
from helpers.print_style import PrintStyle
from plugins._telegram_integration.helpers import telegram_client as tc
from plugins._telegram_integration.helpers import scopes
from plugins._telegram_integration.helpers.constants import (
    CTX_TG_CHAT_ID,
)


HEARTBEAT_INTERVAL_SECONDS = 180


# Chat contexts can be rebuilt during a turn; runtime tasks cannot be persisted.
# Run hooks for a given chat share the AgentContext background event loop.
_heartbeats: dict[tuple[asyncio.AbstractEventLoop, str], tuple[asyncio.Task, asyncio.Event]] = {}


async def start(context: AgentContext) -> None:
    key = (asyncio.get_running_loop(), context.id)
    active = _heartbeats.get(key)
    if active and not active[0].done():
        return

    stop_event = asyncio.Event()
    task = asyncio.create_task(_heartbeat_loop(context, stop_event, time.monotonic()))
    _heartbeats[key] = (task, stop_event)

    def forget_finished(finished: asyncio.Task) -> None:
        current = _heartbeats.get(key)
        if current and current[0] is finished:
            del _heartbeats[key]

    task.add_done_callback(forget_finished)


async def stop(context: AgentContext) -> None:
    key = (asyncio.get_running_loop(), context.id)
    active = _heartbeats.pop(key, None)
    if not active:
        return

    task, stop_event = active
    stop_event.set()
    if not task.done():
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


async def _heartbeat_loop(
    context: AgentContext,
    stop_event: asyncio.Event,
    started_at: float,
) -> None:
    try:
        while True:
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=HEARTBEAT_INTERVAL_SECONDS)
                return
            except asyncio.TimeoutError:
                await _send_heartbeat(context, time.monotonic() - started_at)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        PrintStyle.debug(f"Telegram heartbeat stopped: {exc}")


async def _send_heartbeat(context: AgentContext, elapsed_seconds: float) -> bool:
    chat_id = context.data.get(CTX_TG_CHAT_ID)
    bot = scopes.authorized_bot(context)
    if not bot or not chat_id:
        return False

    text = heartbeat_text(elapsed_seconds, _current_reason(context))
    sent_id = await tc.raw_send_text(
        bot.bot.token,
        int(chat_id),
        text,
        parse_mode=None,
    )
    return bool(sent_id)


def heartbeat_text(elapsed_seconds: float, reason: str = "") -> str:
    minutes = max(1, int(round(elapsed_seconds / 60)))
    detail = reason or "working on your request"
    return f"Still working... ({minutes} min elapsed - {detail})"


def _current_reason(context: AgentContext) -> str:
    progress = str(getattr(getattr(context, "log", None), "progress", "") or "")
    progress = _clean_progress(progress)
    if not progress or progress.lower() == "waiting for input":
        return "working on your request"
    return progress


def _clean_progress(text: str) -> str:
    value = re.sub(r"icon://[a-zA-Z0-9_]+(?:\[[^\]]*\])?\s*", "", text)
    value = re.sub(r"\s+", " ", value).strip()
    if len(value) > 80:
        value = f"{value[:77].rstrip()}..."
    return value
