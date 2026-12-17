import asyncio
from datetime import datetime, timedelta
import itertools
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from langchain_core.documents import Document

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent import LoopData
from helpers.history import History
from plugins._memory.extensions.python.message_loop_prompts_after import _50_recall_memories as recall_module
from plugins._memory.helpers import episodes
from plugins._memory.helpers.memory import Memory
from plugins._memory.helpers.native_store import NativeStore
from plugins._memory.tools.memory import MemoryTool

LONG = "worked on the release notes and checked every link " * 8


class FakeDb:
    memory_subdir = "test"

    def __init__(self):
        self.docs = []
        self.fail = False

    async def insert_text(self, text, metadata):
        if self.fail:
            raise RuntimeError("store unavailable")
        self.docs.append((text, metadata))

    def list_documents(self, _filter):
        return []


class FakeAgent:
    def __init__(self, number=0, chat="chat-1"):
        self.number = number
        self.data = {}
        self.history = History(agent=self)
        self.logs = []
        self.context = SimpleNamespace(id=chat, log=SimpleNamespace(log=self._log))
        self.summaries = []
        self.release = None
        self.summarizing = threading.Event()

    def _log(self, **entry):
        self.logs.append(entry)
        return SimpleNamespace(update=entry.update)

    @property
    def warnings(self):
        return [entry for entry in self.logs if entry["type"] == "warning"]

    def get_data(self, key):
        return self.data.get(key)

    def set_data(self, key, value):
        self.data[key] = value

    def read_prompt(self, name, **kwargs):
        return kwargs.get("content", name)

    async def call_utility_model(self, system, message, background=False):
        self.summarizing.set()
        if self.release:
            await asyncio.to_thread(self.release.wait, 5)
        self.summaries.append(message)
        return f"summary {len(self.summaries)}"

    def say(self, ai, text=LONG):
        return self.history.add_message(ai, text)

    def start_turn(self, text=LONG):
        episodes.start_turn(self, LoopData(user_message=self.say(False, text)))

    def step(self, final=False):
        episodes.memorize(self, final)
        return self.get_data(episodes.DATA_NAME_TASK)


@pytest.fixture
def db(monkeypatch):
    db = FakeDb()

    async def get(_agent):
        return db

    clock = itertools.count(1)
    monkeypatch.setattr(Memory, "get", staticmethod(get))
    monkeypatch.setattr(episodes, "now", lambda: f"2026-12-02T09:{next(clock):02d}:00")
    # a config saved before episodes existed: the new keys are missing
    monkeypatch.setattr(episodes.plugins, "get_plugin_config", lambda *_args: {"memory_memorize_enabled": True})
    return db


def test_each_response_gives_one_episode_with_its_messages_and_span(db):
    agent = FakeAgent()
    for _ in range(4):
        agent.say(True)  # a chat that existed before the upgrade

    agent.start_turn()
    agent.say(True)
    agent.step(final=True).result_sync(5)
    agent.start_turn()
    agent.say(True)
    agent.step(final=True).result_sync(5)

    assert db.docs == [
        ("summary 1", {"area": "episodes", "level": 0, "start": "2026-12-02T09:01:00",
                       "end": "2026-12-02T09:02:00", "chat": "chat-1", "seq": [5, 6]}),
        ("summary 2", {"area": "episodes", "level": 0, "start": "2026-12-02T09:03:00",
                       "end": "2026-12-02T09:04:00", "chat": "chat-1", "seq": [7, 8]}),
    ]
    assert agent.data[episodes.DATA_NAME_SEQ] == 8


def test_a_turn_of_30_messages_gives_two_episodes_while_it_runs_and_one_at_the_response(db):
    agent = FakeAgent()
    agent.start_turn()
    for _ in range(14):
        agent.say(True)
        agent.say(False)
        task = agent.step()
        if task:
            task.result_sync(5)
    assert len(db.docs) == 2

    agent.say(True)
    agent.step(final=True).result_sync(5)

    assert [metadata["seq"] for _, metadata in db.docs] == [[1, 13], [14, 25], [26, 30]]
    assert [metadata["start"] for _, metadata in db.docs][1:] == [metadata["end"] for _, metadata in db.docs][:-1]


def test_a_running_recording_makes_the_interval_check_skip_and_the_response_wait(db):
    agent = FakeAgent()
    agent.release = threading.Event()
    agent.start_turn()
    for _ in range(6):
        agent.say(True)
        agent.say(False)
    running = agent.step()
    assert agent.summarizing.wait(5)
    # the block is logged when recording starts, not when it ends between later steps
    assert [entry["heading"] for entry in agent.logs] == ["Memorizing episode..."]
    for _ in range(8):
        agent.say(True)
        agent.say(False)
        assert agent.step() is running
    final = agent.step(final=True)
    assert final is not running and not db.docs

    agent.release.set()
    final.result_sync(5)

    assert [metadata["seq"] for _, metadata in db.docs] == [[1, 13], [14, 29]]


def test_a_short_stretch_goes_through_the_writer_too(db):
    # The writer is the one that can tell a short question about the past from a short piece of work.
    agent = FakeAgent()
    agent.start_turn("What is 17 + 25?")
    agent.say(True, "The sum is 42.")
    agent.step(final=True).result_sync(5)

    assert agent.summaries == ["user: What is 17 + 25?\nassistant: The sum is 42."]
    assert [text for text, _ in db.docs] == ["summary 1"]


@pytest.mark.parametrize("answer", ["-", " `-`\n"])
def test_a_turn_that_only_looked_back_stores_no_episode_and_is_not_recorded_later(db, answer):
    agent = FakeAgent()

    async def writer(system, message, background=False):
        agent.summaries.append(message)
        return answer if len(agent.summaries) == 1 else "summary"

    agent.call_utility_model = writer
    agent.start_turn("what did we do last week? " * 30)
    agent.say(True)
    agent.step(final=True).result_sync(5)
    assert db.docs == [] and agent.data[episodes.DATA_NAME_SEQ] == 2

    agent.start_turn("and now the real work " * 40)
    agent.say(True)
    agent.step(final=True).result_sync(5)

    assert [(text, meta["seq"]) for text, meta in db.docs] == [("summary", [3, 4])]
    assert "last week" not in agent.summaries[1]


def test_a_failed_insert_leaves_the_marker_for_the_next_episode(db):
    agent = FakeAgent()
    agent.start_turn()
    agent.say(True)
    db.fail = True
    agent.step(final=True).result_sync(5)

    assert agent.data[episodes.DATA_NAME_SEQ] == 0 and len(agent.warnings) == 1
    db.fail = False
    agent.start_turn()
    agent.say(True)
    agent.step(final=True).result_sync(5)

    assert [(metadata["seq"], metadata["start"]) for _, metadata in db.docs] == [([1, 4], "2026-12-02T09:01:00")]


def test_a_chat_keeps_recording_after_its_history_is_rebuilt(db):
    agent = FakeAgent()
    agent.start_turn()
    agent.say(True)
    agent.step(final=True).result_sync(5)

    agent.history = History(agent=agent)  # what compaction does: sequences start over, agent data stays
    agent.say(False, "## Context compacted")
    agent.start_turn()
    agent.say(True)
    agent.step(final=True).result_sync(5)

    assert [metadata["seq"] for _, metadata in db.docs] == [[1, 2], [2, 3]]


def test_a_clock_that_steps_back_cannot_put_the_start_after_the_end(db, monkeypatch):
    agent = FakeAgent()
    agent.start_turn()
    agent.say(True)
    monkeypatch.setattr(episodes, "now", lambda: "2026-12-02T08:30:00")
    agent.step(final=True).result_sync(5)

    assert [(metadata["start"], metadata["end"]) for _, metadata in db.docs] == [("2026-12-02T08:30:00", "2026-12-02T08:30:00")]


def test_a_subordinate_records_its_own_chat(db):
    # a subordinate is the top agent of its own chat: same recording, its own marker and chat id
    subordinate = FakeAgent(number=1, chat="child-1")
    subordinate.start_turn("hash the string")
    subordinate.say(True)
    subordinate.step(final=True).result_sync(5)

    assert [(metadata["chat"], metadata["seq"]) for _, metadata in db.docs] == [("child-1", [1, 2])]
    assert subordinate.data[episodes.DATA_NAME_SEQ] == 2
    # its requests reach the writer as the superior's, not the user's
    assert "superior agent: hash the string" in subordinate.summaries[0]

    agent = FakeAgent()
    agent.start_turn("hash the string")
    agent.say(True)
    agent.step(final=True).result_sync(5)
    assert "user: hash the string" in agent.summaries[0]


def test_disabled_episodes_record_nothing(db, monkeypatch):
    monkeypatch.setattr(episodes.plugins, "get_plugin_config", lambda *_args: {"memory_episodes_enabled": False})
    agent = FakeAgent()
    agent.start_turn()
    agent.say(True)
    assert agent.step(final=True) is None

    assert db.docs == [] and agent.data == {}


def test_work_done_while_episodes_are_off_is_not_recorded_once_they_are_back_on(db, monkeypatch):
    agent = FakeAgent()
    agent.start_turn()
    agent.say(True)
    agent.step(final=True).result_sync(5)

    on = episodes.plugins.get_plugin_config
    monkeypatch.setattr(episodes.plugins, "get_plugin_config", lambda *_args: {"memory_episodes_enabled": False})
    agent.start_turn()
    agent.say(True)
    agent.step(final=True)
    assert len(db.docs) == 1

    monkeypatch.setattr(episodes.plugins, "get_plugin_config", on)
    agent.start_turn()
    agent.say(True)
    agent.step(final=True).result_sync(5)

    assert [metadata["seq"] for _, metadata in db.docs] == [[1, 2], [5, 6]]
    assert db.docs[1][1]["start"] > db.docs[0][1]["end"]


@pytest.mark.asyncio
async def test_load_without_query_lists_matches_of_a_date_filter_newest_first(tmp_path, monkeypatch):
    model = SimpleNamespace(embed_documents=lambda texts: [[1., 0.] for _ in texts])
    store = NativeStore(tmp_path, model, ["fixture", "test"], "test", None)
    store.initialize()
    store.put([
        Document(page_content=text, metadata={"id": text, "area": area, "timestamp": "2026-12-09T10:00:00+01:00", **span})
        for text, area, span in [
            ("dec 1", "episodes", {"start": "2026-12-01T09:00:00", "end": "2026-12-01T09:30:00"}),
            ("dec 2 morning", "episodes", {"start": "2026-12-02T09:00:00", "end": "2026-12-02T09:30:00"}),
            ("dec 4 into dec 5", "episodes", {"start": "2026-12-04T23:50:00", "end": "2026-12-05T00:10:00"}),
            ("dec 5", "episodes", {"start": "2026-12-05T08:00:00", "end": "2026-12-05T08:10:00"}),
            ("a fact", "main", {}),
        ]
    ])
    model.embed_documents = lambda _texts: pytest.fail("listing must not embed")
    errors = []
    monkeypatch.setattr("plugins._memory.helpers.memory.PrintStyle.error", lambda *args: errors.append(args))

    async def get(_agent):
        return Memory(store, "test")

    monkeypatch.setattr(Memory, "get", staticmethod(get))
    agent = SimpleNamespace(read_prompt=lambda _name, **kwargs: "nothing found")
    tool = MemoryTool(agent=agent, name="memory", method=None, args={}, message="", loop_data=None)

    by_date = await tool.execute(action="load", filter="end>='2026-12-02' and start<'2026-12-05'")
    newest = await tool.execute(action="load", query="", filter="area=='episodes'", limit=1)

    assert [line for line in by_date.message.splitlines() if line.startswith("Content: ")] == [
        "Content: dec 4 into dec 5", "Content: dec 2 morning"]
    assert "start: 2026-12-02T09:00:00" in by_date.message
    assert "Content: dec 5" in newest.message and newest.message.count("Content: ") == 1
    assert errors == []


def days_ago(days, minute=0):
    return (datetime.now() - timedelta(days=days, minutes=minute)).isoformat(timespec="seconds")


def chat(id, parent=""):
    # a chat that began two days ago, as a subordinate of `parent` when given
    return SimpleNamespace(id=id, created_at=datetime.now().astimezone() - timedelta(days=2),
                           get_output_data=lambda _key: parent)


def episode(key, age, level=0):
    # each record covers ten minutes; a higher minute offset means older
    return Document(page_content=key, metadata={
        "id": key, "area": "episodes", "level": level, "start": days_ago(age, 10), "end": days_ago(age), "chat": "chat-1"})


@pytest.fixture
def timeline(tmp_path, monkeypatch):
    """A real store with fake embeddings."""
    model = SimpleNamespace(embed_documents=lambda texts: [[0.6, 0.8] for _ in texts])
    store = NativeStore(tmp_path, model, ["fixture", "test"], "test", None)
    store.initialize()
    memory = Memory(store, "test")
    puts = []
    put = store.put
    store.put = lambda docs, **kwargs: (puts.append((len(docs), sorted(kwargs.get("delete_ids", ())))), put(docs, **kwargs))[1]

    async def get(_agent):
        return memory

    monkeypatch.setattr(Memory, "get", staticmethod(get))
    monkeypatch.setattr(episodes.plugins, "get_plugin_config", lambda *_args: {"memory_episodes_detail_days": 10})
    memory.puts = puts
    memory.areas = lambda: sorted((doc.metadata["level"], doc.page_content) for doc in store.get_all_docs().values())
    return memory


def test_five_old_records_become_one_fold_in_one_transaction(timeline):
    old = [episode(f"a{i}", 20 + i) for i in range(5)]
    timeline.db.put(old + [episode("a recent", 3)])
    timeline.puts.clear()
    agent = FakeAgent()

    asyncio.run(episodes.fold(agent))

    assert timeline.puts == [(1, ["a0", "a1", "a2", "a3", "a4"])]
    assert timeline.areas() == [(0, "a recent"), (1, "summary 1")]
    fold = next(doc for doc in timeline.db.get_all_docs().values() if doc.metadata["level"] == 1)
    assert {key: fold.metadata.get(key) for key in ("area", "start", "end", "chat", "seq")} == {
        "area": "episodes", "start": old[4].metadata["start"], "end": old[0].metadata["end"], "chat": None, "seq": None}
    assert fold.metadata["timestamp"] > fold.metadata["end"]
    assert [line for line in agent.summaries[0].splitlines() if line in {doc.page_content for doc in old}] == ["a4", "a3", "a2", "a1", "a0"]


def test_folds_take_the_oldest_five_so_their_spans_never_overlap(timeline):
    timeline.db.put([episode(f"a{i:02d}", 20 + i) for i in range(11)])
    agent = FakeAgent()

    for _ in range(3):
        asyncio.run(episodes.fold(agent))

    spans = sorted((doc.metadata["start"], doc.metadata["end"]) for doc in timeline.db.get_all_docs().values()
                   if doc.metadata["level"] == 1)
    assert timeline.areas() == [(0, "a00"), (1, "summary 1"), (1, "summary 2")]
    assert spans[0][1] < spans[1][0]
    assert [line for line in agent.summaries[0].splitlines() if line.startswith("a")] == ["a10", "a09", "a08", "a07", "a06"]


def test_too_few_old_records_or_too_young_folds_change_nothing(timeline):
    # four old episodes, and five first folds older than 10 days but not yet 50
    timeline.db.put([episode(f"a{i}", 20 + i) for i in range(4)] + [episode(f"b{i}", 20 + i, level=1) for i in range(5)])
    timeline.puts.clear()
    agent = FakeAgent()

    asyncio.run(episodes.fold(agent))

    assert timeline.puts == [] and agent.summaries == []


def test_old_folds_fold_again_once_they_are_five_times_older(timeline):
    timeline.db.put([episode(f"b{i}", 60 + i, level=1) for i in range(5)])

    asyncio.run(episodes.fold(FakeAgent()))

    assert timeline.areas() == [(2, "summary 1")]


def test_one_recording_triggers_at_most_one_fold(timeline):
    timeline.db.put([episode(f"a{i}", 20 + i) for i in range(10)])
    agent = FakeAgent()
    agent.start_turn("What is 17 + 25?")
    agent.say(True, "The sum is 42.")

    agent.step(final=True).result_sync(5)

    assert [level for level, _ in timeline.areas()] == [0] * 6 + [1]
    assert [entry["heading"] for entry in agent.logs] == ["Episode memorized, 5 old episodes folded into one"]


def test_a_crash_before_the_transaction_leaves_all_five_in_place(timeline):
    timeline.db.put([episode(f"a{i}", 20 + i) for i in range(5)])
    before = timeline.areas()
    agent = FakeAgent()

    async def crash(**_kwargs):
        raise RuntimeError("model unavailable")

    agent.call_utility_model = crash
    with pytest.raises(RuntimeError):
        asyncio.run(episodes.fold(agent))
    assert timeline.areas() == before

    del agent.call_utility_model
    asyncio.run(episodes.fold(agent))
    assert timeline.areas() == [(1, "summary 1")]


def test_a_record_forgotten_while_the_summary_is_written_does_not_come_back_in_a_fold(timeline):
    timeline.db.put([episode(f"a{i}", 20 + i) for i in range(5)])
    agent = FakeAgent()

    async def forget(**_kwargs):
        timeline.db._delete(["a2"])
        return "summary with a2 in it"

    agent.call_utility_model = forget
    asyncio.run(episodes.fold(agent))

    assert timeline.areas() == [(0, "a0"), (0, "a1"), (0, "a3"), (0, "a4")]


def test_a_memory_scope_runs_one_fold_at_a_time(timeline):
    timeline.db.put([episode(f"a{i}", 20 + i) for i in range(10)])
    timeline.puts.clear()
    agent = FakeAgent()
    agent.release = threading.Event()

    async def two_folds():
        first = asyncio.create_task(episodes.fold(agent))
        await asyncio.to_thread(agent.summarizing.wait, 5)
        await episodes.fold(agent)
        assert timeline.puts == []
        agent.release.set()
        await first

    asyncio.run(two_folds())

    assert len(timeline.puts) == 1 and len(agent.summaries) == 1


@pytest.mark.asyncio
async def test_recall_returns_the_same_facts_with_episodes_present(timeline, monkeypatch):
    # a config saved before the upgrade: no episodes setting, and the retired solutions keys
    monkeypatch.setattr(recall_module.plugins, "get_plugin_config", lambda *_args: {
        "memory_recall_history_len": 10000, "memory_recall_query_prep": False, "memory_recall_post_filter": False,
        "memory_recall_memories_max_search": 12, "memory_recall_memories_max_result": 5,
        "memory_recall_solutions_max_search": 8, "memory_recall_solutions_max_result": 3,
        "memory_recall_similarity_threshold": 0.7,
    })
    embedded = []

    async def embed(query):
        embedded.append(query)
        return [1., 0.]

    timeline.db.embedding_function.aembed_query = embed
    agent = SimpleNamespace(
        read_prompt=lambda _name, **_kwargs: "prompt",
        parse_prompt=lambda _name, **kwargs: next(iter(kwargs.values())),
        history=SimpleNamespace(output_text=lambda: "ai: a greeting", all_messages=lambda: [SimpleNamespace(sequence=7)]),
        context=chat("chat-2"),
    )
    asked = SimpleNamespace(content={"user_message": "what did we do about the release?"}, output_text=lambda: "user: {}")
    chats = {}
    monkeypatch.setattr(episodes, "AgentContext", SimpleNamespace(get=chats.get, all=lambda: list(chats.values())))

    async def recall():
        return await recall_module.RecallMemories(agent=agent).search_memories(
            log_item=SimpleNamespace(update=lambda **_kwargs: None), loop_data=LoopData(user_message=asked))

    # facts sit at cosine 0.6 to the query, every episode at 1.0
    timeline.db.put([Document(page_content=f"fact {i}", metadata={"id": f"fact{i}", "area": area})
                     for i, area in enumerate(["main", "fragments", "main"])])
    before = await recall()
    timeline.db.put([episode(f"a{i:02d}", i) for i in range(30)])
    after = await recall()

    assert sorted(before["memories"].split("\n\n")) == ["fact 0", "fact 1", "fact 2"] and "episodes" not in before
    assert sorted(after["memories"].split("\n\n")) == ["fact 0", "fact 1", "fact 2"]
    recalled = after["episodes"].split("\n\n")
    assert len(recalled) == 3 and all(" to " in entry.splitlines()[0] and entry.splitlines()[1].startswith("a") for entry in recalled)

    # the chat that wrote the thirty gets none of them back, only what is folded
    agent.context.id = "chat-1"
    timeline.db.put([Document(page_content="a fold", metadata={
        "id": "fold", "area": "episodes", "level": 1, "start": days_ago(40), "end": days_ago(30)})])
    # nor of those whose messages its history still holds (from sequence 7 on), only the older one
    timeline.db.put([Document(page_content=text, metadata={**episode(text, 1).metadata, "seq": seq})
                     for text, seq in [("a kept", [7, 9]), ("a dropped", [3, 6])]])
    own = await recall()
    assert sorted(entry.splitlines()[1] for entry in own["episodes"].split("\n\n")) == ["a dropped", "a fold"]
    # the search is for the request itself, without the history around it
    assert embedded == ["what did we do about the release?"] * 3

    asked.content = {"attachments": ["a.png"]}
    assert await recall() == {} and len(embedded) == 3


def test_recall_skips_what_superiors_and_subordinates_wrote_since_the_chat_began(monkeypatch):
    # the same work told from the other side: the chat holds it as its assignment or as the result it got
    chats = {id: chat(id, parent) for parent, ids in {"": ["top"], "top": ["mid", "sibling"], "mid": ["below"]}.items() for id in ids}
    monkeypatch.setattr(episodes, "AgentContext", SimpleNamespace(get=chats.get, all=lambda: list(chats.values())))
    agent = SimpleNamespace(context=chats["mid"], history=SimpleNamespace(all_messages=lambda: [SimpleNamespace(sequence=7)]))

    def recalled(writer, age, level=0, seq=(1, 2)):
        return episodes.recall_filter(agent)({**episode("a", age, level).metadata, "chat": writer, "seq": list(seq)})

    assert episodes.lineage(chats["mid"]) == {"top", "below"}
    assert episodes.lineage(chats["top"]) == {"mid", "sibling", "below"}
    assert not recalled("top", 1) and not recalled("below", 1)
    assert recalled("top", 3)  # written before this chat began: context it never saw
    assert recalled("sibling", 1) and recalled("elsewhere", 1)
    assert recalled("top", 1, level=1)  # folded
    assert not recalled("mid", 1, seq=(7, 9)) and recalled("mid", 1, seq=(3, 6))  # its own, by what its history holds


def test_the_episode_message_states_the_task_after_the_stretch():
    # A weaker utility model continues the conversation unless the task is the last thing it reads.
    template = (Path(episodes.__file__).parents[1] / "prompts" / "memory.episode.msg.md").read_text()

    assert template.index("{{content}}") < template.index("# Task")
