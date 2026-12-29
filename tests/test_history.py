import pytest

from helpers import history
from helpers.history import output_langchain
from langchain_core.messages import AIMessage, HumanMessage


def test_output_langchain_omits_leading_assistant_messages():
    messages = output_langchain(
        [
            {"ai": True, "content": "Welcome"},
            {"ai": False, "content": "Hello"},
            {"ai": True, "content": "Hi"},
        ]
    )

    assert messages == [HumanMessage("Hello"), AIMessage("Hi")]


def test_restored_message_reuses_saved_tokens_and_summary(monkeypatch):
    data = {
        "_cls": "Message", "ai": False, "content": "original content",
        "id": "message", "sequence": 2, "metadata": {"custom": True},
        "summary": "saved summary", "tokens": 42,
    }

    def recount(_text):
        pytest.fail("Restoring a saved count must not tokenize the message again")

    monkeypatch.setattr(history.tokens, "approximate_tokens", recount)
    restored = history.Message.from_dict(data, history=None)

    assert restored.to_dict() == data
    assert restored.get_tokens() == 42
    assert restored.output()[0]["content"] == "saved summary"


@pytest.mark.parametrize("saved", [{}, {"tokens": 0}, {"tokens": None}])
def test_restored_message_without_token_count_recounts_using_summary(monkeypatch, saved):
    counted = []

    def count(text):
        counted.append(text)
        return 7

    monkeypatch.setattr(history.tokens, "approximate_tokens", count)
    restored = history.Message.from_dict(
        {"ai": False, "content": "original", "summary": "summary", **saved},
        history=None,
    )

    assert restored.tokens == saved.get("tokens", 0)
    assert restored.get_tokens() == 7
    assert counted == ["user: original", "user: summary"]
    assert restored.get_tokens() == 7
    assert len(counted) == 2


@pytest.fixture
def compact_history(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from plugins._model_config.helpers import model_config

    agent = SimpleNamespace(
        read_prompt=lambda name, **kwargs: str(kwargs),
        parse_prompt=lambda name, summary: summary,
        call_utility_model=AsyncMock(return_value="Short handoff"),
    )
    monkeypatch.setattr(history, "get_chat_model_config", lambda current: {"ctx_length": 20000, "ctx_history": 0.5})
    monkeypatch.setattr(model_config, "get_utility_model_config", lambda current: {"ctx_length": 20000})
    return history.History(agent)


@pytest.mark.asyncio
async def test_active_compaction_sizes_by_tokens_and_preserves_tail(compact_history):
    hist = compact_history
    for i, size in enumerate([500, 2200, 2100, 2200, 800, 900, 900, 400]):
        hist.add_message(bool(i % 2), f"step {i}", tokens=size)
    original = list(hist.current.messages)
    assert not await hist.compress()  # exactly at the budget
    hist.add_message(False, "latest", tokens=100)
    assert await hist.compress()
    hist.agent.call_utility_model.assert_awaited_once()
    assert hist.current.messages[0] is original[0]
    assert hist.current.messages[1].content == "Short handoff"
    assert hist.current.messages[2:-1] == original[4:]
    assert hist.current.messages[-1].content == "latest"
    assert not await hist.compress()


@pytest.mark.asyncio
async def test_completed_topics_batch_and_roundtrip(compact_history):
    hist = compact_history
    for topic in range(20):
        hist.new_topic()
        for step in range(5):
            hist.add_message(bool(step % 2), f"topic {topic} step {step}", tokens=105)
    original = hist.all_messages()
    assert await hist.compress()
    hist.agent.call_utility_model.assert_awaited_once()
    assert len(hist.bulks) == 1 and len(hist.bulks[0].records) == 15
    assert hist.all_messages() == original
    assert hist.output()[0]["content"] == "Short handoff"
    assert hist.output()[1]["content"] == "topic 15 step 0"
    restored = history.deserialize_history(hist.serialize(), hist.agent)
    assert restored.output() == hist.output()
    assert not await restored.compress()


@pytest.mark.asyncio
async def test_small_utility_window_compresses_until_topics_fit_their_share(compact_history, monkeypatch):
    hist = compact_history
    from plugins._model_config.helpers import model_config

    monkeypatch.setattr(model_config, "get_utility_model_config", lambda current: {"ctx_length": 6200, "ctx_input": 0.5})
    for i in range(10):
        hist.add_message(False, f"request {i}", tokens=1000)
        hist.new_topic()
    hist.add_message(False, "new", tokens=200)
    assert await hist.compress()
    assert hist.agent.call_utility_model.await_count == 3
    assert [len(bulk.records) for bulk in hist.bulks] == [3, 3, 2]
    assert len(hist.topics) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("utility_window", [6000, 20000])
async def test_newest_topic_keeps_request_and_response(compact_history, monkeypatch, utility_window):
    hist = compact_history
    from plugins._model_config.helpers import model_config

    monkeypatch.setattr(model_config, "get_utility_model_config", lambda current: {"ctx_length": utility_window, "ctx_input": 1})
    for name, size in (("old", 1100), ("newest", 900)):
        for step in range(5):
            hist.add_message(bool(step % 2), f"{name} {step}", tokens=size)
        hist.new_topic()
    hist.add_message(False, "follow-up", tokens=200)
    assert await hist.compress()
    assert [len(bulk.records) for bulk in hist.bulks] == [1]
    assert [m["content"] for m in hist.output()] == [
        "Short handoff", "newest 0", "Short handoff", "newest 4", "follow-up",
    ]


@pytest.mark.asyncio
async def test_single_exchange_topic_is_handed_off_whole(compact_history):
    hist = compact_history
    hist.add_message(False, "request", tokens=5000)
    hist.add_message(True, "response", tokens=5000)
    hist.new_topic()
    hist.add_message(False, "follow-up", tokens=200)
    assert await hist.compress()
    assert not hist.topics
    assert len(hist.bulks) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("closed", [True, False])
async def test_blank_handoff_is_requested_once_more(compact_history, closed):
    hist = compact_history
    for i in range(11):
        hist.add_message(bool(i % 2), str(i), tokens=1000)
    if closed:
        hist.new_topic()
    hist.agent.call_utility_model.side_effect = ["", *["Short handoff"] * 3]
    assert await hist.compress()
    first, second = hist.agent.call_utility_model.await_args_list[:2]
    assert first == second
    assert "Short handoff" in [m["content"] for m in hist.output()]


def test_summary_message_ends_with_the_task():
    from helpers import files

    record = 'ai: {"tool_name": "code_execution_tool", "tool_args": {"runtime": "terminal"}}'
    message = files.read_prompt_file("fw.topic_summary.msg.md", ["prompts"], content=record)
    records, task = message.split("</records>")
    assert record in records
    assert "do not continue it" in task


@pytest.mark.asyncio
@pytest.mark.parametrize("summary", ["  ", "bloat " * 10000])
@pytest.mark.parametrize("closed", [True, False])
async def test_reject_useless_handoff_without_rewriting(compact_history, summary, closed):
    hist = compact_history
    for i in range(11):
        hist.add_message(bool(i % 2), str(i), tokens=1000)
    if closed:
        hist.new_topic()
    hist.agent.call_utility_model.return_value = summary
    before = hist.serialize()
    assert not await hist.compress()
    assert hist.serialize() == before


@pytest.mark.asyncio
async def test_archive_merge_leaves_recent_summaries_and_singletons_alone(compact_history):
    hist = compact_history
    for i in range(4):
        bulk = history.Bulk(hist)
        bulk.summary = f"topic {i} " * 100
        hist.bulks.append(bulk)
    original = list(hist.bulks)
    assert await hist.compress_bulks()
    hist.agent.call_utility_model.assert_awaited_once()
    assert hist.bulks[0].records == original[:3]
    assert hist.bulks[1] is original[-1]
    hist.bulks = hist.bulks[:1]
    assert not await hist.compress_bulks()
    hist.agent.call_utility_model.assert_awaited_once()
