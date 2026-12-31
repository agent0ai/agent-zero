import asyncio
from types import SimpleNamespace

import pytest

from plugins._telegram_integration.helpers import draft_stream, handler, sandbox
from plugins._telegram_integration.helpers.constants import CTX_TG_BOT_CFG, CTX_TG_REPLY_TO, CTX_TG_THREAD_ID
from tests.test_telegram_long_answers import FakeContext, KEYBOARD


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["off", "first", "all", None])
async def test_forum_reply_sequence(monkeypatch, tmp_path, mode):
    context = FakeContext(streaming=True)
    context.data[CTX_TG_BOT_CFG] = {"reply_to_mode": mode} if mode else {}
    context.data[CTX_TG_THREAD_ID] = 17
    bot = SimpleNamespace(bot=sandbox.Bot("token"))
    monkeypatch.setattr(handler.scopes, "authorized_bot", lambda ctx: bot)
    sends = []

    async def deliver(payload):
        if payload["method"] == "editMessageText":
            return {"ok": True}
        sends.append(payload["kwargs"])
        message = {"message_id": len(sends)}
        return {"ok": True, "result": message} if payload["action"] == "raw" else message

    monkeypatch.setattr(sandbox.worker, "acall", deliver)
    attachment = tmp_path / "report.txt"
    attachment.write_text("report")
    await draft_stream.update_response(context, "Working")
    assert await draft_stream.send_intermediate_response(context, "Update")
    assert await draft_stream.send_intermediate_response(context, "Follow-up")
    answer = "line of text\n" * 400
    assert await handler.send_telegram_reply(context, answer, [str(attachment)], KEYBOARD) is None
    assert len(sends) == 5  # preview, follow-up, document, and two parts of the answer
    assert all(message.get("message_thread_id") == 17 for message in sends)
    quoted = [message.get("reply_to_message_id") or
              (message.get("reply_parameters") or {}).get("message_id") for message in sends]
    if mode == "off":
        assert all("reply_to_message_id" not in message and "reply_parameters" not in message for message in sends)
    elif mode == "first":
        assert quoted == [456, None, None, None, None]
    elif mode == "all":
        assert quoted == [456] * 5
    else:
        assert quoted == [456, None, 456, 456, 456]

    # A later, self-initiated answer still belongs to the topic.
    context.data.pop(CTX_TG_REPLY_TO, None)
    assert await handler.send_telegram_reply(context, "Scheduled update") is None
    assert sends[-1]["message_thread_id"] == 17
    assert not sends[-1].get("reply_to_message_id") and not sends[-1].get("reply_parameters")


@pytest.mark.asyncio
async def test_first_successful_send_gets_the_quote(monkeypatch):
    context = FakeContext(streaming=False)
    context.data[CTX_TG_BOT_CFG] = {"reply_to_mode": "first"}
    monkeypatch.setattr(handler.scopes, "authorized_bot", lambda ctx: SimpleNamespace(bot=sandbox.Bot("token")))
    attempts = []

    async def deliver(payload):
        await asyncio.sleep(0)
        attempts.append(payload["kwargs"].get("reply_parameters"))
        if len(attempts) == 1:
            return {"telegram_bad_request": True}  # send_text retries in plain text
        return {"message_id": len(attempts)}

    monkeypatch.setattr(sandbox.worker, "acall", deliver)
    await asyncio.gather(handler.send_telegram_reply(context, "One"), handler.send_telegram_reply(context, "Two"))
    assert attempts == [{"message_id": 456}, {"message_id": 456}, None]
