import asyncio
from html.parser import HTMLParser

import pytest

from plugins._telegram_integration.helpers import draft_stream, handler, sandbox
from plugins._telegram_integration.helpers import telegram_client as tc
from plugins._telegram_integration.helpers.constants import (
    CTX_TG_BOT,
    CTX_TG_CHAT_ID,
    CTX_TG_REPLY_TO,
    CTX_TG_STREAM_ENABLED,
)

KEYBOARD = [[{"text": "More", "callback_data": "more"}]]


class Message(HTMLParser):
    """What a Telegram user sees of one message."""

    def __init__(self, text, parse_mode=None, reply_markup=None, **kwargs):
        super().__init__()
        self.text = self.code = ""
        self.keyboard = reply_markup
        self.open_tags = []
        self.valid = True
        if parse_mode == "HTML":
            self.feed(text)
            self.close()
        else:
            self.text = text
        self.valid = self.valid and not self.open_tags and 0 < len(self.text) <= 4096

    def handle_starttag(self, tag, attrs):
        self.open_tags.append(tag)

    def handle_endtag(self, tag):
        self.valid = self.valid and bool(self.open_tags) and self.open_tags.pop() == tag

    def handle_data(self, data):
        self.text += data
        if "pre" in self.open_tags:
            self.code += data


class FakeChat:
    """Stand-in for the Telegram worker that rejects what Telegram rejects."""

    def __init__(self):
        self.sent = {}

    @property
    def messages(self):
        return list(self.sent.values())

    async def rpc(self, payload):
        kwargs = {"parse_mode": payload.get("parse_mode"), **payload["kwargs"]}
        message_id = kwargs.pop("message_id", len(self.sent) + 1)
        message = Message(**kwargs)
        if message.valid:
            self.sent[message_id] = message
        if payload["action"] == "raw":
            return {"ok": message.valid, "result": {"message_id": message_id}}
        return {"message_id": message_id} if message.valid else {"telegram_bad_request": True}


class FakeContext:
    def __init__(self, streaming):
        self.data = {
            CTX_TG_BOT: "main",
            CTX_TG_CHAT_ID: 123,
            CTX_TG_REPLY_TO: 456,
            CTX_TG_STREAM_ENABLED: streaming,
        }

    def get_data(self, key):
        return self.data.get(key)


@pytest.fixture
def chat(monkeypatch):
    chat = FakeChat()
    instance = type("Instance", (), {"bot": sandbox.Bot("token")})
    monkeypatch.setattr(handler.scopes, "authorized_bot", lambda context: instance)
    monkeypatch.setattr(sandbox, "rpc", chat.rpc)
    monkeypatch.setattr(tc, "rpc", chat.rpc)
    monkeypatch.setattr(draft_stream, "MIN_RESPONSE_UPDATE_SECONDS", 0)
    return chat


async def _stream(context, text):
    for end in range(500, len(text), 500):
        await draft_stream.update_response(context, text[:end])


def _answer(context, text, keyboard=None):
    async def run():
        await _stream(context, text)
        return await handler.send_telegram_reply(context, text, keyboard=keyboard)

    return asyncio.run(run())


@pytest.mark.parametrize("streaming", [True, False])
def test_long_answer_arrives_complete(chat, streaming):
    answer = "\n".join(f"Line {n}:" + " some more words" * 6 for n in range(120))

    assert _answer(FakeContext(streaming), answer, KEYBOARD) is None

    assert "\n".join(message.text for message in chat.messages) == answer
    assert [bool(message.keyboard) for message in chat.messages] == [False] * (len(chat.messages) - 1) + [True]


@pytest.mark.parametrize("streaming", [True, False])
def test_long_code_block_stays_code_in_every_message(chat, streaming):
    code = "\n".join(f"if (a[{n}] < b && c > {n}) swap(&a[{n}], &c);" for n in range(200))

    assert _answer(FakeContext(streaming), f"The function:\n\n```c\n{code}\n```\nDone.") is None

    assert "\n".join(message.code for message in chat.messages) == code
    assert chat.messages[0].text.startswith("The function:")
    assert chat.messages[-1].text.endswith("Done.")


@pytest.mark.parametrize("streaming", [True, False])
def test_long_intermediate_update_arrives_complete(chat, streaming):
    context = FakeContext(streaming)
    update = "\n".join(f"Step {n}:" + " checked another file" * 5 for n in range(90))

    async def run():
        await _stream(context, update)
        return await draft_stream.send_intermediate_response(context, update)

    assert asyncio.run(run()) is True
    assert "\n".join(message.text for message in chat.messages) == update


def test_answer_has_no_gap_when_a_message_cannot_be_sent(chat, monkeypatch):
    answer = "\n".join(f"Line {n}:" + " some more words" * 6 for n in range(120))
    calls = []

    async def rpc(payload):
        calls.append(payload)
        if len(calls) == 2:
            raise RuntimeError("Telegram transport failed (TimeoutError)")
        return await chat.rpc(payload)

    monkeypatch.setattr(sandbox, "rpc", rpc)

    _answer(FakeContext(streaming=False), answer)

    assert answer.startswith("\n".join(message.text for message in chat.messages))


def test_split_keeps_code_whole_at_every_cut_position():
    code = "\n".join(f"line {n}" for n in range(400))
    for padding in range(3800):
        parts = tc.split_markdown(f"{'x' * padding}\n```py\n{code}\n```")
        messages = [Message(tc.md_to_telegram_html(part), "HTML") for part in parts]
        assert all(message.valid for message in messages), padding
        assert "\n".join(message.code for message in messages if message.code) == code, padding
