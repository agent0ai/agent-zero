"""A Telegram answer quotes the message it answers, also when later ones are queued."""

import json

from agent import AgentContext
from helpers import message_queue as mq, persist_chat
from initialize import initialize_agent
from plugins._telegram_integration.helpers.constants import CTX_TG_REPLY_TO


def test_queued_messages_are_quoted_in_turn_also_after_a_restart(monkeypatch):
    sent = []
    monkeypatch.setattr(AgentContext, "communicate", lambda self, message: sent.append(message.message))
    context = AgentContext(config=initialize_agent())
    try:
        context.data[CTX_TG_REPLY_TO] = 11  # the answer in flight
        mq.add(context, "second", context_updates={CTX_TG_REPLY_TO: 22})
        mq.add(context, "third", context_updates={CTX_TG_REPLY_TO: 33})
        assert context.data[CTX_TG_REPLY_TO] == 11
        assert "context_updates" not in context.output_data[mq.QUEUE_KEY][0]

        saved = json.loads(persist_chat.export_json_chat(context))
        AgentContext.remove(context.id)
        context = persist_chat._deserialize_context(saved)

        assert mq.send_next(context)
        assert context.data[CTX_TG_REPLY_TO] == 22
        assert mq.send_next(context)
        assert context.data[CTX_TG_REPLY_TO] == 33
        assert sent == ["second", "third"]
    finally:
        AgentContext.remove(context.id)


def test_a_batch_quotes_its_oldest_message(monkeypatch):
    sent = []
    monkeypatch.setattr(AgentContext, "communicate", lambda self, message: sent.append(message.message))
    context = AgentContext(config=initialize_agent())
    try:
        mq.add(context, "from the web UI")
        mq.add(context, "first", context_updates={CTX_TG_REPLY_TO: 21})
        mq.add(context, "second", context_updates={CTX_TG_REPLY_TO: 22})

        assert mq.send_all_aggregated(context) == 3
        assert context.data[CTX_TG_REPLY_TO] == 21
        assert len(sent) == 1
    finally:
        AgentContext.remove(context.id)
