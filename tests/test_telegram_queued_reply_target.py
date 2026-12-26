from helpers import message_queue as mq
from plugins._telegram_integration.helpers.constants import CTX_TG_REPLY_TO
from plugins._telegram_integration.helpers.handler import note_incoming_reply_target


class _Context:
    def __init__(self):
        self.data = {CTX_TG_REPLY_TO: 11}
        self.output_data = {}
        self.communicated = None

    def get_data(self, key, recursive=True):
        return self.data.get(key)

    def set_data(self, key, value, recursive=True):
        self.data[key] = value

    def set_output_data(self, key, value, recursive=True):
        self.output_data[key] = value

    def communicate(self, message):
        self.communicated = message


def test_message_queued_during_a_run_keeps_the_inflight_reply_target():
    context = _Context()
    item = {}

    note_incoming_reply_target(context, 22, running=True, queue_item=item)

    assert context.data[CTX_TG_REPLY_TO] == 11
    assert item["context_updates"][CTX_TG_REPLY_TO] == 22


def test_message_that_starts_a_run_becomes_the_reply_target():
    context = _Context()

    note_incoming_reply_target(context, 22, running=False)

    assert context.data[CTX_TG_REPLY_TO] == 22


def test_sending_a_queued_message_restores_its_reply_target(monkeypatch):
    context = _Context()
    monkeypatch.setattr(mq, "log_user_message", lambda *args, **kwargs: None)

    mq.send_message(
        context,
        {
            "text": "And goodbye",
            "attachments": [],
            "context_updates": {CTX_TG_REPLY_TO: 22},
        },
    )

    assert context.data[CTX_TG_REPLY_TO] == 22


def test_aggregated_queue_quotes_the_oldest_stored_reply_target(monkeypatch):
    context = _Context()
    monkeypatch.setattr(mq, "log_user_message", lambda *args, **kwargs: None)
    context.set_data(mq.QUEUE_KEY, [
        {"id": "a", "seq": 1, "text": "first", "attachments": [], "context_updates": {CTX_TG_REPLY_TO: 21}},
        {"id": "b", "seq": 2, "text": "second", "attachments": [], "context_updates": {CTX_TG_REPLY_TO: 22}},
    ])

    assert mq.send_all_aggregated(context) == 2
    assert context.data[CTX_TG_REPLY_TO] == 21
